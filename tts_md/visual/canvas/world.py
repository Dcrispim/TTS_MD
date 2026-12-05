"""The world: the resolved diagram (plus the automatic track) and how tags address it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from tts_md.models import VideoConfig
from tts_md.visual.canvas.camera import View, fit
from tts_md.visual.canvas.diagram import Anchor, BBox, Diagram, Element, ResolveContext, union
from tts_md.visual.canvas.theme import Metrics, Palette, default_fonts, PALETTES
from tts_md.visual.canvas.track import (
    TRACK_GAP,
    TRACK_SCALE,
    Track,
    TrackFrame,
    TrackRenderer,
    build_track,
    track_elements,
)
from tts_md.visual.cues import CameraCue, CanvasCue, CodeCue, Cue, CueExtraction, Point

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
    track: Track | None = None
    track_renderer: TrackRenderer | None = None
    palette: Palette = field(default_factory=Palette)

    def __post_init__(self) -> None:
        if not self.elements:
            self.elements = list(self.diagram.elements)
        if not self.anchors:
            self.anchors = list(self.diagram.anchors.values())

    # --- track ------------------------------------------------------------------------------

    def frame(self, frame_id: str) -> TrackFrame | None:
        if self.track is None:
            return None
        return next((f for f in self.track.frames if f.id == frame_id), None)

    def frame_for(self, cue: Cue) -> Anchor | None:
        """Anchor of the track frame a cue opens (None for later images of the same group)."""
        if self.track is None:
            return None
        frame = self.track.by_cue.get(id(cue))
        return None if frame is None else self.anchor(frame.id if self._unique(frame.id)
                                                      else f"trilha/{frame.id}")

    def _unique(self, ident: str) -> bool:
        return sum(1 for a in self.anchors if a.id == ident) == 1

    def fit_frame(self, anchor: Anchor) -> View:
        """A track frame fills the screen exactly, like the slide it replaces."""
        x, y, w, h = anchor.bbox
        return View(x + w / 2, y + h / 2, w)

    def code_has_lines(self, frame_id: str, last: int) -> bool:
        frame = self.frame(frame_id)
        return frame is not None and frame.code is not None and last <= len(frame.code.lines)

    def image_point(
        self, ref: str | None, point: Point, focus: Anchor | None = None
    ) -> tuple[float, float] | None:
        """World position of a pointer given in pixels of a track image."""
        if self.track is None or self.track_renderer is None:
            return None
        frame = None
        if focus is not None and focus.kind == "frame":
            frame = self.frame(focus.id)
            if frame is not None and ref is not None and ref not in frame.refs:
                frame = None
        if frame is None and ref is not None:
            frame = next((f for f in reversed(self.track.frames) if ref in f.refs), None)
        if frame is None:
            return None
        return self.track_renderer.image_point(frame, ref, point)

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


@dataclass
class CanvasSource:
    cue: CanvasCue
    warnings: list[str]


def canvas_cue(extraction: CueExtraction) -> CanvasCue | None:
    """The ```canvas fence of the document (None in slide mode)."""
    fences = [c for c in extraction.cues if isinstance(c, CanvasCue)]
    if len(fences) > 1:
        lines = ", ".join(str(c.line_no) for c in fences)
        raise ValueError(f"only one ```canvas fence per document is allowed (lines {lines})")
    return fences[0] if fences else None


def resolve_context(cfg: VideoConfig, images: Mapping[str, object]) -> ResolveContext:
    canvas = cfg.canvas
    palette = (
        Palette.from_dict(canvas.palette) if isinstance(canvas.palette, dict)
        else PALETTES[canvas.palette]
    )
    metrics = Metrics(card_width=canvas.card_width, max_lines=canvas.max_card_lines)
    return ResolveContext(palette, metrics, default_fonts(), images)


def build_world(
    extraction: CueExtraction,
    cfg: VideoConfig,
    images: Mapping[str, object],
) -> tuple[World, list[str]]:
    """Resolve the scene and lay out the track. Raises on a fatal scene error."""
    from tts_md.visual.canvas import get_resolver

    fence = canvas_cue(extraction)
    if fence is None:
        raise ValueError("the document has no ```canvas fence")
    ctx = resolve_context(cfg, images)
    diagram = get_resolver(fence.resolver)(fence.lines, fence.line_no + 1, ctx)
    warnings = [f"line {w.line_no}: {w.message}" for w in diagram.warnings]

    size = tuple(cfg.size)
    origin = (0.0, diagram.height + TRACK_GAP)
    frame = (size[0] * TRACK_SCALE, size[1] * TRACK_SCALE)
    track = build_track(extraction.cues, origin, frame)
    elements = list(diagram.elements)
    anchors = list(diagram.anchors.values())
    renderer = None
    if track.frames:
        extra, extra_anchors = track_elements(track, ctx.palette.surface, ctx.palette.border)
        elements += extra
        anchors += extra_anchors
        renderer = TrackRenderer(cfg, images, ctx.palette.surface)
    world = World(
        diagram, size, max_scale=cfg.canvas.max_scale, elements=elements, anchors=anchors,
        track=track if track.frames else None, track_renderer=renderer, palette=ctx.palette,
    )
    return world, warnings
