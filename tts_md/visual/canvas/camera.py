"""Camera views, framing and the smooth zoom-and-pan interpolation (van Wijk & Nuij, the same
math as d3.interpolateZoom)."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from tts_md.visual.canvas.diagram import BBox

RHO = math.sqrt(2)
EPSILON = 1e-12


@dataclass(frozen=True)
class View:
    """Camera: center (cx, cy) and visible width `w` in world units (height follows the frame
    aspect)."""

    cx: float
    cy: float
    w: float

    def box(self, aspect: float) -> BBox:
        h = self.w / aspect
        return (self.cx - self.w / 2, self.cy - h / 2, self.w, h)

    def scale(self, frame_width: int) -> float:
        return frame_width / self.w

    def to_screen(self, x: float, y: float, size: tuple[int, int]) -> tuple[float, float]:
        aspect = size[0] / size[1]
        bx, by, bw, _ = self.box(aspect)
        s = size[0] / bw
        return ((x - bx) * s, (y - by) * s)


def fit(box: BBox, aspect: float, margin: float = 1.12, pad: float = 40.0,
        min_width: float = 0.0) -> View:
    """Smallest view that shows `box` whole, with a margin, never narrower than `min_width`."""
    x, y, w, h = box
    width = max((w + 2 * pad) * margin, (h + 2 * pad) * margin * aspect, min_width, 1.0)
    return View(x + w / 2, y + h / 2, width)


def keep_inside(view: View, box: BBox, aspect: float, margin: float) -> View:
    """Pan `view` the least needed so `box` sits inside the safe area: the screen minus
    `margin` (fraction of the frame width/height) on every side. Zoom never changes; on an
    axis where the box is bigger than the safe area (a deliberate xN zoom) that axis stays."""
    if margin <= 0:
        return view
    vx, vy, vw, vh = view.box(aspect)
    x, y, w, h = box

    def shift(lo: float, size: float, start: float, span: float) -> float:
        safe_lo, safe_hi = start + span * margin, start + span * (1 - margin)
        if size > safe_hi - safe_lo:
            return 0.0
        if lo < safe_lo:
            return lo - safe_lo
        if lo + size > safe_hi:
            return lo + size - safe_hi
        return 0.0

    dx, dy = shift(x, w, vx, vw), shift(y, h, vy, vh)
    if dx == 0.0 and dy == 0.0:
        return view
    return View(view.cx + dx, view.cy + dy, view.w)


def ease(t: float) -> float:
    """Cubic ease-in-out."""
    t = min(max(t, 0.0), 1.0)
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def interpolate(a: View, b: View) -> tuple[Callable[[float], View], float]:
    """(path(t) for t in [0, 1], S) — S is the path length used to pick the travel time."""
    ux0, uy0, w0 = a.cx, a.cy, a.w
    ux1, uy1, w1 = b.cx, b.cy, b.w
    dx, dy = ux1 - ux0, uy1 - uy0
    d2 = dx * dx + dy * dy
    rho2, rho4 = RHO * RHO, RHO**4

    if d2 < EPSILON:
        s_len = math.log(w1 / w0) / RHO

        def path(t: float) -> View:
            return View(ux0 + t * dx, uy0 + t * dy, w0 * math.exp(RHO * t * s_len))

        return path, abs(s_len)

    d1 = math.sqrt(d2)
    b0 = (w1 * w1 - w0 * w0 + rho4 * d2) / (2 * w0 * rho2 * d1)
    b1 = (w1 * w1 - w0 * w0 - rho4 * d2) / (2 * w1 * rho2 * d1)
    r0 = math.log(math.sqrt(b0 * b0 + 1) - b0)
    r1 = math.log(math.sqrt(b1 * b1 + 1) - b1)
    s_len = (r1 - r0) / RHO

    def path(t: float) -> View:
        s = t * s_len
        cosh_r0 = math.cosh(r0)
        u = w0 / (rho2 * d1) * (cosh_r0 * math.tanh(RHO * s + r0) - math.sinh(r0))
        return View(ux0 + u * dx, uy0 + u * dy, w0 * cosh_r0 / math.cosh(RHO * s + r0))

    return path, abs(s_len)


def natural_travel(a: View, b: View, low: float, high: float, per_unit: float = 0.55) -> float:
    """Travel time from the path length, clamped to [low, high]."""
    _, length = interpolate(a, b)
    if length < 1e-6:
        return 0.0
    return min(max(length * per_unit, low), high)


@dataclass
class Move:
    start: float
    end: float
    source: View
    target: View

    def __post_init__(self) -> None:
        self._path, _ = interpolate(self.source, self.target)

    def at(self, t: float) -> View:
        if self.end <= self.start:
            return self.target
        progress = (t - self.start) / (self.end - self.start)
        if progress <= 0:
            return self.source
        if progress >= 1:
            return self.target
        return self._path(ease(progress))
