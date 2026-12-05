"""Canvas renderer: one SVG per distinct frame (culled to the camera), rasterized by resvg,
with the slide renderer's pointer and captions on top, assembled by the same VFR mp4 step.

Still stretches stay a single frame; only camera moves are sampled at `motion_fps`.
"""

from __future__ import annotations

import io
import math
import os
import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from tts_md.audio.ffmpeg import probe_duration
from tts_md.models import VideoConfig
from tts_md.visual.canvas.camera import View
from tts_md.visual.canvas.diagram import BBox, Element, fmt, intersects, svg_document
from tts_md.visual.canvas.theme import FontSet
from tts_md.visual.canvas.timeline import CanvasTimeline, HighlightMark
from tts_md.visual.canvas.world import World
from tts_md.visual.render import Frame, FrameRenderer, VideoRender, assemble_mp4

CULL_MARGIN = 1.1
DIM_OPACITY = 0.28
HIGHLIGHT_PAD = 8.0


@dataclass(frozen=True)
class FrameJob:
    svg: str
    pointer: tuple[float, float] | None
    caption: str | None
    path: str


# --- SVG of one frame -------------------------------------------------------------------


def frame_svg(
    world: World,
    view: View,
    highlight: HighlightMark | None = None,
    code: dict | None = None,
    extra: str = "",
) -> str:
    box = view.box(world.aspect)
    cull = _expand(box, CULL_MARGIN)
    target = highlight.anchor if highlight is not None else None
    owners = {a.id: a.path for a in world.anchors}
    body: list[str] = []
    for element in world.elements:
        if not intersects(element.bbox, cull):
            continue
        svg = element.svg + _frame_content(world, element, code or {})
        if target is not None and target.kind != "world" and not _belongs(element, target.path, owners):
            svg = f'<g opacity="{DIM_OPACITY}">{svg}</g>'
        body.append(svg)
    if target is not None and target.kind != "world":
        x, y, w, h = target.bbox
        p = HIGHLIGHT_PAD
        body.append(
            f'<rect x="{fmt(x - p)}" y="{fmt(y - p)}" width="{fmt(w + 2 * p)}" '
            f'height="{fmt(h + 2 * p)}" rx="16" fill="none" stroke="{world.palette.accent}" '
            f'stroke-width="5"/>'
        )
    body.append(extra)
    return svg_document("".join(body), box, world.frame_size, world.palette.bg)


def _expand(box: BBox, factor: float) -> BBox:
    x, y, w, h = box
    nw, nh = w * factor, h * factor
    return (x - (nw - w) / 2, y - (nh - h) / 2, nw, nh)


def _belongs(element: Element, path: str, owners: dict[str, str]) -> bool:
    if element.owner is None:
        return False
    if "->" in element.owner:
        ends = element.owner.split("->")
        return any(_under(owners.get(end, end), path) for end in ends)
    return _under(owners.get(element.owner, element.owner), path) or _under(path, owners.get(element.owner, element.owner))


def _under(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent + "/")


def _frame_content(world: World, element: Element, code: dict) -> str:
    if element.kind != "frame" or world.track_renderer is None:
        return ""
    frame = world.frame(element.owner)
    if frame is None:
        return ""
    mark = code.get(frame.id)
    focus = mark.focus if mark else None
    highlight = mark.highlight if mark else None
    return world.track_renderer.svg(frame, focus, highlight)


# --- frame planning -------------------------------------------------------------------


def plan_frames(
    timeline: CanvasTimeline,
    world: World,
    cfg: VideoConfig,
    out_dir: Path,
    start: float = 0.0,
    end: float | None = None,
) -> tuple[list[Frame], list[FrameJob]]:
    end = timeline.total if end is None else end
    fps = cfg.canvas.motion_fps
    points = sorted({start, end, *(t for t in timeline.boundaries() if start < t < end)})
    samples: list[tuple[float, float]] = []  # (time, duration)
    for a, b in zip(points, points[1:]):
        if b <= a:
            continue
        if timeline.moving_at(a):
            n = max(1, math.ceil((b - a) * fps - 1e-9))
            step = (b - a) / n
            samples.extend((a + k * step, step) for k in range(n))
        else:
            samples.append((a, b - a))
    if not samples:
        samples = [(start, max(0.0, end - start))]

    frames: list[Frame] = []
    jobs: list[FrameJob] = []
    paths: dict[tuple, Path] = {}
    previous_key = None
    for t, duration in samples:
        view = timeline.view_at(t)
        mark = timeline.pointer_at(t)
        pointer = view.to_screen(mark.x, mark.y, world.frame_size) if mark else None
        highlight = timeline.highlight_at(t)
        caption = timeline.caption_at(t)
        code = timeline.code_at(t)
        key = (
            round(view.cx, 2), round(view.cy, 2), round(view.w, 2),
            tuple(round(v, 1) for v in pointer) if pointer else None,
            highlight.anchor.path if highlight else None,
            caption,
            tuple(sorted((k, m.focus, m.highlight) for k, m in code.items())),
        )
        if key == previous_key and frames:
            frames[-1].duration += duration
            continue
        previous_key = key
        if key not in paths:
            path = out_dir / f"frame-{len(paths) + 1:05d}.png"
            paths[key] = path
            jobs.append(FrameJob(frame_svg(world, view, highlight, code), pointer, caption, str(path)))
        frames.append(Frame(paths[key], duration))
    return frames, jobs


# --- rasterization (parallel) -----------------------------------------------------------

_WORKER: dict = {}


def _init_worker(cfg: VideoConfig, fonts: list[str]) -> None:
    _WORKER["cfg"] = cfg
    _WORKER["fonts"] = fonts
    _WORKER["overlay"] = FrameRenderer(cfg, {})


def _raster(job: FrameJob) -> list[str]:
    import resvg_py

    cfg: VideoConfig = _WORKER["cfg"]
    overlay: FrameRenderer = _WORKER["overlay"]
    data = resvg_py.svg_to_bytes(
        svg_string=job.svg, skip_system_fonts=True, font_files=_WORKER["fonts"]
    )
    frame = Image.open(io.BytesIO(bytes(data))).convert("RGBA")
    if job.pointer is not None:
        x, y = job.pointer
        if 0 <= x <= frame.width and 0 <= y <= frame.height:
            overlay._draw_pointer(frame, job.pointer)
    if job.caption:
        position = cfg.captions.position
        if position == "auto":
            low = job.pointer is not None and job.pointer[1] > frame.height / 2
            position = "top" if low else "bottom"
        overlay._draw_caption(frame, job.caption, position)
    frame.convert("RGB").save(job.path, compress_level=1)
    return list(overlay.warnings)


def rasterize(jobs: list[FrameJob], cfg: VideoConfig, fonts: FontSet) -> list[str]:
    warnings: list[str] = []
    if not jobs:
        return warnings
    workers = min(len(jobs), max(1, (os.cpu_count() or 2) - 1))
    if workers == 1:
        _init_worker(cfg, fonts.files)
        results = [_raster(job) for job in jobs]
    else:
        chunk = max(1, len(jobs) // (workers * 4))
        with ProcessPoolExecutor(workers, initializer=_init_worker,
                                 initargs=(cfg, fonts.files)) as pool:
            results = list(pool.map(_raster, jobs, chunksize=chunk))
    for items in results:
        for item in items:
            if item not in warnings:
                warnings.append(item)
    return warnings


def render_canvas_video(
    timeline: CanvasTimeline,
    world: World,
    fonts: FontSet,
    audio: Path,
    output: Path,
    cfg: VideoConfig,
    *,
    work_dir: Path | None = None,
    start: float = 0.0,
    end: float | None = None,
) -> VideoRender:
    total = probe_duration(audio)
    base = work_dir if work_dir is not None else output.parent
    base.mkdir(parents=True, exist_ok=True)
    frames_dir = Path(tempfile.mkdtemp(prefix=".canvas-frames-", dir=base))
    try:
        stop = end if end is not None else start + total
        frames, jobs = plan_frames(timeline, world, cfg, frames_dir, start, stop)
        warnings = rasterize(jobs, cfg, fonts)
        if world.track_renderer is not None:
            warnings += [w for w in world.track_renderer.warnings if w not in warnings]
        assemble_mp4(frames, audio, output, cfg.fps, total)
    finally:
        shutil.rmtree(frames_dir, ignore_errors=True)
    return VideoRender(output, len(frames), warnings)
