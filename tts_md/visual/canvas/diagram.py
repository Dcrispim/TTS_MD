"""The resolver contract: what every scene resolver returns to the rest of the canvas mode.

A resolver turns the text of the ```canvas fence into a `Diagram`: SVG elements in world
units, each with its bounding box (so the renderer can cull what is off camera), the anchors
the camera and the pointer address (`id -> bbox`), and the paths of the edges.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from html import escape
from typing import Protocol

from tts_md.visual.canvas.graph import GraphWarning
from tts_md.visual.canvas.theme import FontSet, Metrics, Palette

BBox = tuple[float, float, float, float]  # x, y, w, h


@dataclass
class Element:
    svg: str
    bbox: BBox
    owner: str | None = None  # id of the card/area this element belongs to
    kind: str = "card"  # area | card | edge | label | frame


@dataclass
class Anchor:
    id: str
    path: str  # slash path, e.g. front/auth/login
    kind: str  # area | card | frame
    bbox: BBox


@dataclass
class Diagram:
    width: float
    height: float
    elements: list[Element] = field(default_factory=list)
    anchors: dict[str, Anchor] = field(default_factory=dict)
    edges: dict[tuple[str, str], list[tuple[float, float]]] = field(default_factory=dict)
    warnings: list[GraphWarning] = field(default_factory=list)


@dataclass(frozen=True)
class ResolveContext:
    palette: Palette
    metrics: Metrics
    fonts: FontSet
    images: Mapping[str, object] = field(default_factory=dict)  # ref -> ImageSource


class Resolver(Protocol):
    def __call__(self, lines: list[str], first_line_no: int, ctx: ResolveContext) -> Diagram: ...


def esc(text: str) -> str:
    return escape(text, quote=True)


def fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def svg_document(
    body: str,
    viewbox: BBox,
    size: tuple[int, int],
    background: str,
) -> str:
    x, y, w, h = viewbox
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{size[0]}" height="{size[1]}" viewBox="{fmt(x)} {fmt(y)} {fmt(w)} {fmt(h)}" '
        f'preserveAspectRatio="xMidYMid meet">'
        f'<rect x="{fmt(x - w)}" y="{fmt(y - h)}" width="{fmt(3 * w)}" height="{fmt(3 * h)}" '
        f'fill="{background}"/>{body}</svg>'
    )


def intersects(a: BBox, b: BBox) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def union(boxes: list[BBox]) -> BBox:
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    return (x0, y0, x1 - x0, y1 - y0)
