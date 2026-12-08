"""Marcador de pausa no texto: `{{pausa:1.0}}` vira 1 s de silencio naquele ponto.

Generico (vale em qualquer Markdown), e e' a forma de um plugin de texto pedir
silencio: o plugin `respiros` poe `{{pausa:1.0}}` depois de reticencias. A engine
corta a linha no marcador antes dos parsers, entao nenhum parser ve o marcador.
"""

from __future__ import annotations

import re

PAUSE_RE = re.compile(r"\{\{\s*pausa\s*:\s*(\d+(?:[.,]\d+)?)\s*\}\}")
MAX_PAUSE = 10.0


def marker(seconds: float) -> str:
    return f"{{{{pausa:{seconds:g}}}}}"


def split_pauses(line: str) -> list[tuple[str, float]]:
    """Linha -> [(trecho, pausa depois dele em segundos)]. Sem marcador: [(linha, 0)]."""
    out: list[tuple[str, float]] = []
    cursor = 0
    for match in PAUSE_RE.finditer(line):
        seconds = min(MAX_PAUSE, float(match.group(1).replace(",", ".")))
        out.append((line[cursor : match.start()], seconds))
        cursor = match.end()
    out.append((line[cursor:], 0.0))
    return out
