from tts_md.obsidian import clean_line, link_text, normalize_obsidian


def test_frontmatter_becomes_blank_lines():
    md = '---\ntipo: roteiro\nprojeto: "[[brain]]"\n---\n# Titulo\nTexto.\n'
    out = normalize_obsidian(md)
    assert out.splitlines() == ["", "", "", "", "# Titulo", "Texto."]


def test_frontmatter_closed_with_dots():
    assert normalize_obsidian("---\na: 1\n...\nTexto").splitlines() == ["", "", "", "Texto"]


def test_unclosed_frontmatter_is_kept():
    md = "---\nSo um separador\n"
    assert normalize_obsidian(md) == md


def test_rule_not_on_first_line_is_kept():
    md = "Texto\n---\na: 1\n---\n"
    assert normalize_obsidian(md) == md


def test_line_count_and_endings_preserved():
    md = "---\r\na: 1\r\n---\r\nVeja [[Nota]]\r\n"
    out = normalize_obsidian(md)
    assert out == "\r\n\r\n\r\nVeja Nota\r\n"


def test_wikilinks():
    assert clean_line("Veja [[Camadas de contexto]] agora") == "Veja Camadas de contexto agora"
    assert clean_line("e [[Timeline|a timeline]].") == "e a timeline."
    assert link_text("05-conceitos/eu/Eu.md#Preferencias", None) == "Eu"
    assert link_text("Nota^abc123", None) == "Nota"
    assert link_text("#Secao", None) == "Secao"
    assert link_text("#^bloco", None) == "bloco"


def test_embeds_are_kept_for_video():
    line = "Olhe ![[camadas-01.png|5s]] e [[Nota]]"
    assert clean_line(line) == "Olhe ![[camadas-01.png|5s]] e Nota"


def test_tags_removed():
    assert clean_line("Texto #tag/sub no meio #fim") == "Texto no meio"
    assert clean_line("#obsidian") == ""
    assert clean_line("- item #tag") == "- item"


def test_not_tags():
    for line in ("# Titulo", "## Secao", "Issue #123", "Em C# isso", "url http://x.y/#frag"):
        assert clean_line(line) == line


def test_inline_code_untouched():
    line = "Use `[[Nota]]` e `#tag` assim"
    assert clean_line(line) == line


def test_fenced_code_untouched():
    md = "```md\n[[Nota]] #tag\n```\n[[Nota]]\n"
    assert normalize_obsidian(md) == "```md\n[[Nota]] #tag\n```\nNota\n"


def test_indent_kept():
    assert clean_line("    - [[Nota|x]] #t") == "    - x"
