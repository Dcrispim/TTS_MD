"""Sintaxe do Obsidian que nao deve ser falada.

Roda sobre o Markdown inteiro, antes das tags de video e dos parsers de linha:

- frontmatter YAML (`---` na linha 1 ate o proximo `---`/`...`): linhas viram vazias;
- `[[Nota]]` -> "Nota"; `[[Nota|texto]]` -> "texto"; `[[pasta/Nota#Secao]]` -> "Nota";
- `#tag` no meio do texto: removida.

O numero de linhas nunca muda (cues do --video, avisos e --stream usam `line_no`).
Embeds `![[img.png]]` ficam intactos: sao as tags de imagem do --video. Blocos de
codigo cercados e codigo inline (`...`) tambem ficam intactos.
"""

from __future__ import annotations

import re

from tts_md.parsers.codeblock import CodeBlockParser

FRONTMATTER_OPEN = "---"
FRONTMATTER_CLOSE = ("---", "...")

# [[alvo]] ou [[alvo|texto]], sem o "!" de embed antes.
WIKILINK_RE = re.compile(r"(?<!!)\[\[([^\[\]|]*)(?:\|([^\[\]]*))?\]\]")
# Tag do Obsidian: precedida de inicio/espaco, com pelo menos uma letra
# ("#123" e "C#" continuam falados; "# Titulo" e "## x" nao casam).
TAG_RE = re.compile(r"(?<!\S)#(?=[\w/-]*[^\W\d_])[\w/-]+")
INLINE_CODE_RE = re.compile(r"(`+)(.+?)\1")
SPACES_RE = re.compile(r"[ \t]{2,}")


def normalize_obsidian(markdown: str) -> str:
    lines = markdown.splitlines(keepends=True)
    if not lines:
        return markdown

    out: list[str] = []
    start = _frontmatter_end(lines)
    for raw in lines[:start]:
        out.append(_ending(raw))

    in_code = False
    for raw in lines[start:]:
        body = raw.rstrip("\r\n")
        ending = raw[len(body):]
        if CodeBlockParser.FENCE_RE.match(body):
            in_code = not in_code
            out.append(raw)
            continue
        if in_code:
            out.append(raw)
            continue
        out.append(clean_line(body) + ending)
    return "".join(out)


def clean_line(line: str) -> str:
    """Limpa links e tags fora de codigo inline."""
    parts: list[str] = []
    pos = 0
    for match in INLINE_CODE_RE.finditer(line):
        parts.append(_clean_text(line[pos : match.start()]))
        parts.append(match.group(0))
        pos = match.end()
    parts.append(_clean_text(line[pos:]))
    cleaned = "".join(parts)
    if cleaned == line:
        return line
    indent = cleaned[: len(cleaned) - len(cleaned.lstrip())]
    return indent + SPACES_RE.sub(" ", cleaned.lstrip()).rstrip()


def link_text(target: str, alias: str | None) -> str:
    if alias is not None and alias.strip():
        return alias.strip()
    target = target.strip()
    note, _, anchor = target.partition("#")
    note = note.split("^", 1)[0].rsplit("/", 1)[-1]
    if note.lower().endswith(".md"):
        note = note[:-3]
    if note:
        return note
    # [[#Secao]] ou [[#^bloco]]: so a ancora.
    return anchor.lstrip("^").strip()


def _clean_text(text: str) -> str:
    text = WIKILINK_RE.sub(lambda m: link_text(m.group(1), m.group(2)), text)
    return TAG_RE.sub("", text)


def _frontmatter_end(lines: list[str]) -> int:
    """Indice da primeira linha depois do frontmatter (0 se nao houver)."""
    if lines[0].rstrip() != FRONTMATTER_OPEN:
        return 0
    for index in range(1, len(lines)):
        if lines[index].rstrip() in FRONTMATTER_CLOSE:
            return index + 1
    # Sem fechamento nao e' frontmatter: le o arquivo como esta.
    return 0


def _ending(raw: str) -> str:
    return raw[len(raw.rstrip("\r\n")):]
