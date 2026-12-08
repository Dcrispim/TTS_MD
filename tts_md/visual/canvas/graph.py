"""Graph model shared by the flowchart resolver's parser, layout and drawing stages."""

from __future__ import annotations

from dataclasses import dataclass, field

TONES = ("neutral", "info", "success", "warning", "danger")
BADGE_TONES = {
    "manual": "warning",
    "automático": "success",
    "automatico": "success",
    "auto": "success",
    "erro": "danger",
    "error": "danger",
    "info": "info",
}


@dataclass
class Node:
    id: str
    title: str = ""
    description: str = ""
    eyebrow: str | None = None
    badge: str | None = None
    image: str | None = None
    tone: str | None = None
    shape: str = "rect"
    parent: str | None = None
    line_no: int = 0

    @property
    def badge_tone(self) -> str:
        if self.tone:
            return self.tone
        return BADGE_TONES.get((self.badge or "").strip().lower(), "neutral")


@dataclass
class Area:
    id: str
    title: str
    parent: str | None = None
    children: list[str] = field(default_factory=list)
    nodes: list[str] = field(default_factory=list)
    line_no: int = 0


@dataclass
class Edge:
    source: str
    target: str
    label: str = ""
    style: str = "solid"  # solid | dotted | thick
    arrow: bool = True
    line_no: int = 0


@dataclass
class GraphWarning:
    line_no: int
    message: str


@dataclass
class Graph:
    direction: str = "TB"
    nodes: dict[str, Node] = field(default_factory=dict)
    areas: dict[str, Area] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    warnings: list[GraphWarning] = field(default_factory=list)

    def roots(self) -> list[str]:
        return [a.id for a in self.areas.values() if a.parent is None]

    def free_nodes(self) -> list[str]:
        return [n.id for n in self.nodes.values() if n.parent is None]

    def path_of(self, item_id: str) -> str:
        """Full slash path of an area or node (`front/auth/login`)."""
        parts = [item_id]
        parent = (
            self.nodes[item_id].parent if item_id in self.nodes else self.areas[item_id].parent
        )
        while parent is not None:
            parts.append(parent)
            parent = self.areas[parent].parent
        return "/".join(reversed(parts))
