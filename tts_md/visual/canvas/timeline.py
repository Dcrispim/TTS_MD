"""Canvas timeline: camera moves, pointer, highlight and captions over a fixed world.

Rules (docs/canvas/SPEC.md):
- the camera *arrives* at the anchor: a move runs [anchor - travel, anchor];
- travel comes from the distance (clamped), `~Ns` forces it, `~0` cuts;
- a move never starts before the previous one ends; without room it is squeezed down to
  `travel_squeeze`, below that it cuts (with a warning);
- `!{clear}` goes back to `@all`; headings do not touch the camera;
- images and visible code blocks send the camera to their frame in the track (cut by default);
- a selected card (camera target or highlight) stays `safe_margin` away from every edge: the
  camera pans (never zooms) until it does.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from tts_md.models import VideoConfig
from tts_md.visual.canvas.camera import Move, View, keep_inside, natural_travel
from tts_md.visual.canvas.diagram import Anchor
from tts_md.visual.canvas.world import AddressError, World
from tts_md.visual.cues import (
    CameraCue,
    ClearCue,
    CodeCue,
    Cue,
    CueWarning,
    HighlightCue,
    ImageCue,
    LinePointerCue,
    Point,
    PointerCue,
)
from tts_md.visual.timeline import _captions, _Caption, _default_chars_per_line, _events

INF = math.inf


@dataclass
class Span:
    start: float
    end: float


@dataclass
class PointerMark(Span):
    x: float = 0.0
    y: float = 0.0


@dataclass
class HighlightMark(Span):
    anchor: Anchor | None = None


@dataclass
class CodeMark(Span):
    """Line focus/highlight of a code frame in the track."""

    frame: str = ""
    focus: tuple[int, int] | None = None
    highlight: tuple[int, int] | None = None


@dataclass
class CameraPlan:
    """The resolved list of camera targets, in text order (used by the preview too)."""

    line_no: int
    view: View
    label: str


@dataclass
class CanvasTimeline:
    total: float
    start_view: View
    moves: list[Move] = field(default_factory=list)
    pointers: list[PointerMark] = field(default_factory=list)
    highlights: list[HighlightMark] = field(default_factory=list)
    code_marks: list[CodeMark] = field(default_factory=list)
    captions: list[_Caption] = field(default_factory=list)
    plan: list[CameraPlan] = field(default_factory=list)
    warnings: list[CueWarning] = field(default_factory=list)
    errors: list[CueWarning] = field(default_factory=list)  # tags that address nothing

    def view_at(self, t: float) -> View:
        view = self.start_view
        for move in self.moves:
            if t < move.start:
                break
            view = move.at(t)
        return view

    def moving_at(self, t: float) -> bool:
        return any(move.start <= t < move.end for move in self.moves)

    def boundaries(self) -> list[float]:
        points = {0.0, self.total}
        spans: list[Span] = [*self.pointers, *self.highlights, *self.code_marks]
        for item in [*self.moves, *spans, *self.captions]:
            for t in (item.start, item.end):
                if 0.0 <= t <= self.total:
                    points.add(t)
        return sorted(points)

    def pointer_at(self, t: float) -> PointerMark | None:
        return next((p for p in self.pointers if p.start <= t < p.end), None)

    def highlight_at(self, t: float) -> HighlightMark | None:
        return next((h for h in self.highlights if h.start <= t < h.end), None)

    def caption_at(self, t: float) -> str | None:
        caption = next((c for c in self.captions if c.start <= t < c.end), None)
        return caption.text if caption else None

    def code_at(self, t: float) -> dict[str, CodeMark]:
        marks: dict[str, CodeMark] = {}
        for mark in self.code_marks:
            if mark.start <= t:
                active = t < mark.end
                marks[mark.frame] = CodeMark(
                    mark.start, mark.end, mark.frame, mark.focus,
                    mark.highlight if active else None,
                )
        return marks


def build_canvas_timeline(
    cues: list[Cue],
    line_spans: dict[int, tuple[float, float]],
    lines: list[str],
    cfg: VideoConfig,
    total_duration: float,
    world: World,
    caption_chars_per_line: int | None = None,
) -> CanvasTimeline:
    total = max(0.0, total_duration)
    canvas = cfg.canvas
    warnings: list[CueWarning] = []
    events = [e for e in _events(cues, line_spans, lines, cfg, total, warnings) if e.cue]
    timeline = CanvasTimeline(total=total, start_view=world.overview(), warnings=warnings)

    view = timeline.start_view
    focus = world.world_anchor
    free_at = 0.0
    pointer: PointerMark | None = None
    highlight: HighlightMark | None = None
    code_frame: str | None = None

    def warn(cue: Cue, message: str) -> None:
        warnings.append(CueWarning(cue.line_no, message))

    def error(cue: Cue, message: str) -> None:
        timeline.errors.append(CueWarning(cue.line_no, message))

    def close(mark: Span | None, t: float) -> None:
        if mark is not None and mark.end > t:
            mark.end = max(mark.start, t)

    for event in events:
        cue = event.cue
        target: View | None = None
        travel: float | None = None
        label = ""

        if isinstance(cue, CameraCue):
            try:
                target, new_focus, notes = world.view_for(cue, focus, view)
            except AddressError as exc:
                error(cue, f"camera: {exc}")
                continue
            for note in notes:
                warn(cue, note)
            if new_focus.kind == "card":
                target = keep_inside(target, new_focus.bbox, world.aspect, canvas.safe_margin)
            focus, travel = new_focus, cue.travel
            label = "@" + ",".join(cue.targets) if cue.targets else "@point"
        elif isinstance(cue, ClearCue):
            target, focus, label = world.overview(), world.world_anchor, "@all"
            close(highlight, event.time)
        elif isinstance(cue, ImageCue) or (isinstance(cue, CodeCue) and not cue.hide):
            frame = world.frame_for(cue)
            if frame is None:
                continue  # an image already in the current group frame
            target, focus = world.fit_frame(frame), frame
            travel = cue.travel if isinstance(cue, ImageCue) else None
            travel = 0.0 if travel is None else travel
            label = frame.id
            if isinstance(cue, CodeCue):
                code_frame = frame.id
        elif isinstance(cue, HighlightCue):
            try:
                anchor = world.anchor(cue.target)
            except AddressError as exc:
                error(cue, f"highlight: {exc}")
                continue
            close(highlight, event.time)
            end = event.anchor + cue.duration if cue.duration is not None else INF
            highlight = HighlightMark(event.time, end, anchor)
            timeline.highlights.append(highlight)
            if anchor.kind != "card":
                continue
            # A highlighted card off (or too close to) the edge: slide the camera in.
            target = keep_inside(view, anchor.bbox, world.aspect, canvas.safe_margin)
            if _same(view, target):
                continue
            label = "*" + cue.target
        elif isinstance(cue, PointerCue):
            try:
                x, y = _pointer_target(world, cue, focus)
            except AddressError as exc:
                error(cue, f"pointer: {exc}")
                continue
            if cue.ref is None and focus.kind == "world":
                warn(cue, "pointer coordinates without an area while the focus is the whole world")
            close(pointer, event.time)
            end = event.anchor + cue.duration if cue.duration is not None else INF
            pointer = PointerMark(event.time, end, x, y)
            timeline.pointers.append(pointer)
            continue
        elif isinstance(cue, LinePointerCue):
            if code_frame is None or focus.id != code_frame:
                warn(cue, "line pointer without a code block on screen; ignored")
                continue
            if not world.code_has_lines(code_frame, cue.end):
                warn(cue, f"lines {cue.start}-{cue.end} outside the code block; ignored")
                continue
            for mark in timeline.code_marks:
                if mark.frame == code_frame:
                    close(mark, event.time)
            end = event.anchor + cue.duration if cue.duration is not None else INF
            timeline.code_marks.append(
                CodeMark(event.time, end, code_frame, (cue.start, cue.end), (cue.start, cue.end))
            )
            continue
        else:
            continue

        timeline.plan.append(CameraPlan(cue.line_no, target, label))
        if _same(view, target):
            continue
        if travel is None:
            travel = natural_travel(view, target, canvas.travel_min, canvas.travel_max)
        arrive = max(event.anchor, free_at)
        if travel <= 0:
            start = end = max(event.time, free_at)
        else:
            start, end = arrive - travel, arrive
            if start < free_at:
                room = arrive - free_at
                if room >= canvas.travel_squeeze:
                    start = free_at
                else:
                    start = end = max(free_at, event.time)
                    warn(cue, f"no time for the camera to travel ({room:.2f}s); cut instead")
            start = max(start, 0.0)
        timeline.moves.append(Move(start, end, view, target))
        close(pointer, start)
        view, free_at = target, end

    for mark in [*timeline.pointers, *timeline.highlights, *timeline.code_marks]:
        mark.end = min(mark.end, total)
    timeline.moves = [m for m in timeline.moves if m.start < total or m.end <= m.start]

    if cfg.captions.enabled:
        width = caption_chars_per_line or _default_chars_per_line(cfg)
        timeline.captions = _captions(line_spans, lines, width, cfg.captions.max_lines)
    return timeline


def _same(a: View, b: View) -> bool:
    return abs(a.cx - b.cx) < 1e-6 and abs(a.cy - b.cy) < 1e-6 and abs(a.w - b.w) < 1e-6


def _pointer_target(world: World, cue: PointerCue, focus: Anchor) -> tuple[float, float]:
    point = Point(cue.x, cue.y, cue.x_percent, cue.y_percent)
    if cue.ref is not None:
        mapped = world.image_point(cue.ref, point)
        if mapped is not None:
            return mapped
        return world.local_point(world.anchor(cue.ref), point)
    mapped = world.image_point(None, point, focus)
    if mapped is not None:
        return mapped
    return world.local_point(focus, point)
