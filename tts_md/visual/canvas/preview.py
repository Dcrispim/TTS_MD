"""`--canvas-preview` and the pre-synthesis check of the canvas mode.

The check builds the world and a timeline over *synthetic* timings (one second per line), so
every camera/pointer/highlight tag is resolved before any audio exists: tags that address
nothing are errors, here and in `--video`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from tts_md.models import VideoConfig
from tts_md.visual.canvas.diagram import esc, fmt, svg_document
from tts_md.visual.canvas.theme import default_fonts, family
from tts_md.visual.canvas.timeline import CanvasTimeline, build_canvas_timeline
from tts_md.visual.canvas.world import World, build_world
from tts_md.visual.cues import CueExtraction

PREVIEW_MAX_SIDE = 3200
ID_COLOR = "#d6249f"
CAMERA_COLOR = "#2563eb"


@dataclass
class CanvasCheck:
    world: World
    timeline: CanvasTimeline
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def check_canvas(
    extraction: CueExtraction, cfg: VideoConfig, images: Mapping[str, object]
) -> CanvasCheck:
    world, warnings = build_world(extraction, cfg, images)
    lines = extraction.markdown.splitlines()
    spans = {n: (float(n - 1), float(n)) for n in range(1, len(lines) + 1) if lines[n - 1].strip()}
    timeline = build_canvas_timeline(
        extraction.cues, spans, lines, cfg, float(len(lines)), world
    )
    warnings += [f"line {w.line_no}: {w.message}" for w in timeline.warnings
                 if "visible for only" not in w.message]
    errors = [f"line {w.line_no}: {w.message}" for w in timeline.errors]
    return CanvasCheck(world, timeline, list(dict.fromkeys(warnings)), errors)


def render_preview(check: CanvasCheck, output: Path, *, cameras: bool = True) -> Path:
    import resvg_py

    world = check.world
    x, y, w, h = world.bounds
    margin = 80.0
    box = (x - margin, y - margin, w + 2 * margin, h + 2 * margin)
    scale = min(1.0, PREVIEW_MAX_SIDE / max(box[2], box[3]))
    size = (max(1, round(box[2] * scale)), max(1, round(box[3] * scale)))
    label_px = 15 / scale if scale < 1 else 15.0

    body = "".join(e.svg + _frame_content(world, e) for e in world.elements)
    overlay: list[str] = []
    mono = esc(family(default_fonts().mono))
    for anchor in world.anchors:
        ax, ay, _, _ = anchor.bbox
        overlay.append(_tag(ax, ay - label_px * 0.2, anchor.path, ID_COLOR, label_px, mono))
    if cameras:
        for index, step in enumerate(check.timeline.plan, start=1):
            vx, vy, vw, vh = step.view.box(world.aspect)
            overlay.append(
                f'<rect x="{fmt(vx)}" y="{fmt(vy)}" width="{fmt(vw)}" height="{fmt(vh)}" '
                f'fill="none" stroke="{CAMERA_COLOR}" stroke-width="{fmt(2 / scale)}" '
                f'stroke-dasharray="{fmt(10 / scale)} {fmt(6 / scale)}"/>'
            )
            overlay.append(_tag(vx + vw, vy + vh, f"{index} {step.label} · L{step.line_no}",
                                CAMERA_COLOR, label_px, mono, anchor_end=True))
    svg = svg_document(body + "".join(overlay), box, size, world.palette.bg)
    fonts = default_fonts()
    data = resvg_py.svg_to_bytes(svg_string=svg, skip_system_fonts=True, font_files=fonts.files)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(bytes(data))
    return output


def _frame_content(world: World, element) -> str:
    if element.kind != "frame" or world.track_renderer is None:
        return ""
    frame = world.frame(element.owner)
    return world.track_renderer.svg(frame) if frame is not None else ""


def _tag(x, y, text, color, px, font, anchor_end: bool = False) -> str:
    width = len(text) * px * 0.62 + px
    height = px * 1.5
    left = x - width if anchor_end else x
    top = y - height
    return (
        f'<rect x="{fmt(left)}" y="{fmt(top)}" width="{fmt(width)}" height="{fmt(height)}" '
        f'rx="{fmt(px * 0.3)}" fill="{color}"/>'
        f'<text x="{fmt(left + px / 2)}" y="{fmt(top + px * 1.08)}" font-family="{font}" '
        f'font-size="{fmt(px)}" fill="#ffffff">{esc(text)}</text>'
    )


def summary(check: CanvasCheck) -> str:
    """Text for the author (the Claude): area tree, track, camera plan, problems."""
    world = check.world
    out = ["areas and cards:"]
    for anchor in sorted(world.anchors, key=lambda a: a.path):
        depth = anchor.path.count("/")
        _, _, w, h = anchor.bbox
        out.append(f"  {'  ' * depth}{anchor.id} [{anchor.kind}] {round(w)}x{round(h)}")
    out.append("camera plan:")
    if not check.timeline.plan:
        out.append("  (no camera tags: the whole video stays on @all)")
    for index, step in enumerate(check.timeline.plan, start=1):
        scale = world.frame_size[0] / step.view.w
        out.append(f"  {index}. line {step.line_no}: {step.label} (scale {scale:.2f}x)")
    for error in check.errors:
        out.append(f"error: {error}")
    for warning in check.warnings:
        out.append(f"warning: {warning}")
    return "\n".join(out)


__all__ = ["CanvasCheck", "check_canvas", "render_preview", "summary"]
