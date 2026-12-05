"""The automatic track: loose images and visible code blocks of the narration become
screen-sized frames in a row below the diagram (area `trilha`).

Images on the same text line share a frame (the slide mode's group). A frame's content is
rendered by the slide renderer itself, so groups, code highlight and pointer pixels behave
as in the slide mode.
"""

from __future__ import annotations

import base64
import io
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import PurePath

from tts_md.models import CaptionsConfig, VideoConfig
from tts_md.visual.canvas.diagram import Anchor, BBox, Element, esc, fmt
from tts_md.visual.cues import CodeCue, Cue, ImageCue, Point
from tts_md.visual.render import FrameRenderer, pointer_to_frame
from tts_md.visual.timeline import CodeView, ScreenState

TRACK = "trilha"
TRACK_GAP = 200.0
FRAME_GAP = 80.0
TRACK_SCALE = 0.5  # a frame takes half its pixel size in the world, next to ~360-unit cards


@dataclass
class TrackFrame:
    id: str
    box: BBox
    images: list[ImageCue] = field(default_factory=list)
    code: CodeCue | None = None

    @property
    def refs(self) -> tuple[str, ...]:
        return tuple(cue.ref for cue in self.images)


@dataclass
class Track:
    frames: list[TrackFrame] = field(default_factory=list)
    by_cue: dict[int, TrackFrame] = field(default_factory=dict)  # id(cue) -> frame (first cue)

    @property
    def box(self) -> BBox | None:
        if not self.frames:
            return None
        x0 = min(f.box[0] for f in self.frames)
        y0 = min(f.box[1] for f in self.frames)
        x1 = max(f.box[0] + f.box[2] for f in self.frames)
        y1 = max(f.box[1] + f.box[3] for f in self.frames)
        return (x0, y0, x1 - x0, y1 - y0)


def build_track(cues: list[Cue], origin: tuple[float, float], size: tuple[int, int]) -> Track:
    track = Track()
    ids: set[str] = set()
    code_count = 0
    groups: list[list[ImageCue]] = []
    order: list[tuple[str, object]] = []
    for cue in cues:
        if isinstance(cue, ImageCue):
            if groups and order and order[-1][0] == "img" and groups[-1][0].line_no == cue.line_no:
                groups[-1].append(cue)
            else:
                groups.append([cue])
                order.append(("img", groups[-1]))
        elif isinstance(cue, CodeCue) and not cue.hide:
            order.append(("code", cue))

    x, y = origin
    known: dict[tuple[str, ...], TrackFrame] = {}
    for kind, item in order:
        if kind == "img":
            refs = tuple(c.ref for c in item)
            frame = known.get(refs)
            if frame is None:
                frame = TrackFrame(_unique(PurePath(refs[0]).stem or "img", ids),
                                   (x, y, *size), images=list(item))
                known[refs] = frame
                track.frames.append(frame)
                x += size[0] + FRAME_GAP
            track.by_cue[id(item[0])] = frame
        else:
            code_count += 1
            frame = TrackFrame(_unique(f"code{code_count}", ids), (x, y, *size), code=item)
            track.frames.append(frame)
            track.by_cue[id(item)] = frame
            x += size[0] + FRAME_GAP
    return track


def _unique(base: str, used: set[str]) -> str:
    name, n = base, 2
    while name in used:
        name, n = f"{base}-{n}", n + 1
    used.add(name)
    return name


class TrackRenderer:
    """Rasterizes frame contents with the slide renderer and maps image pointers."""

    def __init__(self, cfg: VideoConfig, images: Mapping[str, object], surface: str) -> None:
        frame_cfg = replace(cfg, background=surface, cover=None,
                            captions=CaptionsConfig(enabled=False))
        self.renderer = FrameRenderer(frame_cfg, images)
        self._cache: dict[tuple, str] = {}

    @property
    def warnings(self) -> list[str]:
        return self.renderer.warnings

    def svg(self, frame: TrackFrame, focus=None, highlight=None) -> str:
        key = (frame.id, focus, highlight)
        if key not in self._cache:
            if frame.code is not None:
                state = ScreenState(0, 0, code=CodeView(frame.code, focus=focus, highlight=highlight))
            else:
                state = ScreenState(0, 0, images=list(frame.images))
            image = self.renderer.render(state)
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            href = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
            x, y, w, h = frame.box
            self._cache[key] = (
                f'<image x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" '
                f'xlink:href="{esc(href)}"/>'
            )
        return self._cache[key]

    def image_point(self, frame: TrackFrame, ref: str | None, point: Point) -> tuple[float, float] | None:
        if not frame.images:
            return None
        cue = next((c for c in frame.images if c.ref == ref), None) if ref else frame.images[-1]
        if cue is None:
            return None
        placements = self.renderer.layout(frame.images, "bottom")
        placement = next(p for p in placements if p.ref == cue.ref)
        px, py = pointer_to_frame(point, placement)
        scale = frame.box[2] / self.renderer.size[0]
        return frame.box[0] + px * scale, frame.box[1] + py * scale


def track_elements(track: Track, surface: str, border: str) -> tuple[list[Element], list[Anchor]]:
    elements: list[Element] = []
    anchors: list[Anchor] = []
    for frame in track.frames:
        x, y, w, h = frame.box
        border_svg = (
            f'<rect x="{fmt(x - 1)}" y="{fmt(y - 1)}" width="{fmt(w + 2)}" height="{fmt(h + 2)}" '
            f'rx="6" fill="{surface}" stroke="{border}" stroke-width="2"/>'
        )
        elements.append(Element(border_svg, frame.box, owner=frame.id, kind="frame"))
        anchors.append(Anchor(frame.id, f"{TRACK}/{frame.id}", "frame", frame.box))
    box = track.box
    if box is not None:
        anchors.append(Anchor(TRACK, TRACK, "area", box))
    return elements, anchors
