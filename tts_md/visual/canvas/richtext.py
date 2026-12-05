"""Inline `**bold**` and `` `chip` `` text, measured with Pillow and wrapped to a width."""

from __future__ import annotations

import re
from dataclasses import dataclass

from tts_md.visual.canvas.theme import FontSet, text_width

TOKEN_RE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*")
CHIP_PAD = 5.0


@dataclass
class Seg:
    x: float
    text: str
    style: str  # normal | bold | chip
    width: float


@dataclass(frozen=True)
class Style:
    size: float
    chip_size: float
    base: str = "normal"  # the style of plain text: normal or bold


def runs(text: str, base: str = "normal") -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    pos = 0
    for match in TOKEN_RE.finditer(text):
        if match.start() > pos:
            result.append((text[pos:match.start()], base))
        if match.group(1) is not None:
            result.append((match.group(1), "chip"))
        else:
            result.append((match.group(2), "bold"))
        pos = match.end()
    if pos < len(text):
        result.append((text[pos:], base))
    return result


def font_for(style: str, fonts: FontSet) -> str:
    return {"normal": fonts.sans, "bold": fonts.bold, "chip": fonts.mono}[style]


def measure(text: str, style: str, fonts: FontSet, st: Style) -> float:
    if style == "chip":
        return text_width(fonts.mono, st.chip_size, text) + 2 * CHIP_PAD
    return text_width(font_for(style, fonts), st.size, text)


def wrap(text: str, width: float, fonts: FontSet, st: Style) -> list[list[Seg]]:
    """Wrap rich text; `\\n` forces a line break. Chips never split."""
    lines: list[list[Seg]] = []
    for paragraph in text.split("\n"):
        lines.extend(_wrap_paragraph(paragraph, width, fonts, st))
    return lines


def _words(paragraph: str, base: str) -> list[tuple[str, str, bool]]:
    """(text, style, space_before) atoms."""
    atoms: list[tuple[str, str, bool]] = []
    pending_space = False
    for chunk, style in runs(paragraph, base):
        if style == "chip":
            atoms.append((chunk, style, pending_space))
            pending_space = False
            continue
        parts = re.split(r"(\s+)", chunk)
        for part in parts:
            if not part:
                continue
            if part.isspace():
                pending_space = True
                continue
            atoms.append((part, style, pending_space))
            pending_space = False
    return atoms


def _wrap_paragraph(paragraph: str, width: float, fonts: FontSet, st: Style) -> list[list[Seg]]:
    atoms = _words(paragraph, st.base)
    if not atoms:
        return [[]]
    space = text_width(font_for(st.base, fonts), st.size, " ")
    lines: list[list[Seg]] = [[]]
    x = 0.0
    for text, style, space_before in atoms:
        w = measure(text, style, fonts, st)
        gap = space if space_before and lines[-1] else 0.0
        # glue punctuation right after a chip / bold run (no space): keep it on the line
        if lines[-1] and x + gap + w > width and (space_before or style == "chip"):
            lines.append([])
            x, gap = 0.0, 0.0
        x += gap
        lines[-1].append(Seg(x, text, style, w))
        x += w
    return lines


def line_width(line: list[Seg]) -> float:
    return line[-1].x + line[-1].width if line else 0.0
