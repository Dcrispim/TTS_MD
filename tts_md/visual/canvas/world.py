"""The world: the resolved diagram (plus the automatic track) and how tags address it."""

from __future__ import annotations

from dataclasses import dataclass, field

from tts_md.visual.canvas.camera import View, fit
from tts_md.visual.canvas.diagram import Anchor, BBox, Diagram, Element, union
from tts_md.visual.cues import CameraCue, Point

WORLD = "all"


class AddressError(ValueError):
    pass


@dataclass
class World:
    diagram: Diagram
    frame_size: tuple[int, int]
    max_scale: float = 2.0
    elements: list[Element] = field(default_factory=list)
    anchors: list[Anchor] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.elements:
            self.elements = list(self.diagram.elements)
        if not self.anchors:
            self.anchors = list(self.diagram.anchors.values())

    @property
    def aspect(self) -> float:
        return self.frame_size[0] / self.frame_size[1]

    @property
    def bounds(self) -> BBox:
        boxes = [e.bbox for e in self.elements] or [(0.0, 0.0, *self.frame_size)]
        return union(boxes)

    @property
    def world_anchor(self) -> Anchor:
        return Anchor(WORLD, WORLD, "world", self.bounds)

    # --- addressing ----------------------------------------------------------------------

    def anchor(self, name: str) -> Anchor:
        if name == WORLD:
            return self.world_anchor
        if "/" in name:
            exact = [a for a in self.anchors if a.path == name]
            if exact:
                return exact[0]
            suffix = [a for a in self.anchors if a.path.endswith("/" + name)]
            if len(suffix) == 1:
                return suffix[0]
            if len(suffix) > 1:
                raise AddressError(
                    f"{name!r} is ambiguous: " + ", ".join(sorted(a.path for a in suffix))
                )
            raise AddressError(f"no area or card at path {name!r}")
        found = [a for a in self.anchors if a.id == name]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise AddressError(
                f"{name!r} is ambiguous; use the full path: "
                + ", ".join(sorted(a.path for a in found))
            )
        raise AddressError(f"no area or card with id {name!r}{self._suggest(name)}")

    def _suggest(self, name: str) -> str:
        import difflib

        close = difflib.get_close_matches(name, [a.id for a in self.anchors], n=3)
        return f" (did you mean {', '.join(close)}?)" if close else ""

    def local_point(self, anchor: Anchor, point: Point) -> tuple[float, float]:
        x, y, w, h = anchor.bbox
        px = w * point.x / 100 if point.x_percent else point.x
        py = h * point.y / 100 if point.y_percent else point.y
        return (x + px, y + py)

    # --- camera ---------------------------------------------------------------------------

    @property
    def min_view_width(self) -> float:
        return self.frame_size[0] / self.max_scale

    def fit(self, box: BBox) -> View:
        return fit(box, self.aspect, min_width=self.min_view_width)

    def overview(self) -> View:
        return fit(self.bounds, self.aspect)

    def view_for(
        self, cue: CameraCue, focus: Anchor, current: View
    ) -> tuple[View, Anchor, list[str]]:
        """Resolve a camera tag into (target view, new focus, warnings)."""
        warnings: list[str] = []
        if cue.point is not None:
            base = self.anchor(cue.targets[0]) if cue.targets else focus
            if not cue.targets and base.kind == "world":
                warnings.append("coordinates without an area while the focus is the whole world")
            cx, cy = self.local_point(base, cue.point)
            if cue.zoom is not None:
                width = fit(base.bbox, self.aspect).w / cue.zoom
            elif cue.targets:
                width = self.fit(base.bbox).w
            else:
                width = current.w
            return View(cx, cy, width), base, warnings

        anchors = [self.anchor(name) for name in cue.targets]
        if len(anchors) == 1:
            target = anchors[0]
            if target.kind == "world":
                view = self.overview()
            elif cue.zoom is not None:
                base = fit(target.bbox, self.aspect)
                view = View(base.cx, base.cy, base.w / cue.zoom)
            else:
                view = self.fit(target.bbox)
            return view, target, warnings
        box = union([a.bbox for a in anchors])
        focus = Anchor(",".join(cue.targets), ",".join(a.path for a in anchors), "group", box)
        return self.fit(box), focus, warnings
