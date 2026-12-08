"""Card template (eyebrow, title + badge, image, description), measured then drawn as SVG.

The inner slots are fixed; the width is `Metrics.card_width` and the height grows with the
text. Visual: the light cards of docs/card-maker/imgs.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps

from tts_md.visual.canvas.diagram import ResolveContext, esc, fmt
from tts_md.visual.canvas.graph import Node
from tts_md.visual.canvas.richtext import CHIP_PAD, Seg, Style, font_for, wrap
from tts_md.visual.canvas.theme import family, text_width

EYEBROW_LINE = 16.0
BADGE_H = 20.0
BADGE_PAD = 8.0
RADIUS = {"round": 18.0, "stadium": 26.0, "circle": 26.0}


@dataclass
class CardLayout:
    width: float
    height: float
    eyebrow_y: float | None = None
    title_y: float = 0.0
    title: list[list[Seg]] = field(default_factory=list)
    badge_w: float = 0.0
    image_y: float | None = None
    image_h: float = 0.0
    image_href: str | None = None
    body_y: float = 0.0
    body: list[list[Seg]] = field(default_factory=list)
    lines: int = 0


def display_title(node: Node) -> str:
    if node.image and node.title == node.id:
        return ""
    return node.title


def measure_card(node: Node, ctx: ResolveContext) -> CardLayout:
    m, fonts = ctx.metrics, ctx.fonts
    inner = m.card_width - 2 * m.pad
    layout = CardLayout(width=m.card_width, height=0.0)
    y = m.pad

    if node.eyebrow:
        layout.eyebrow_y = y
        y += EYEBROW_LINE + m.gap

    if node.badge:
        layout.badge_w = (
            text_width(fonts.mono, m.badge_size, node.badge) + 2 * BADGE_PAD
        )
    title = display_title(node)
    if title:
        room = inner - (layout.badge_w + m.gap if layout.badge_w else 0.0)
        layout.title = wrap(title, room, fonts, Style(m.title_size, m.chip_size, "bold"))
        layout.title_y = y
        y += len(layout.title) * m.title_line
    elif layout.badge_w:
        layout.title_y = y
        y += BADGE_H

    if node.image:
        source = ctx.images.get(node.image)
        if source is not None:
            image = _open(source)
            ratio = image.height / image.width if image.width else 0.75
            layout.image_h = min(inner * ratio, inner * 1.25)
            layout.image_href = _data_uri(image, int(inner * 2))
            if title or layout.badge_w or node.eyebrow:
                y += m.gap
            layout.image_y = y
            y += layout.image_h

    if node.description:
        y += m.gap
        layout.body = wrap(node.description, inner, fonts, Style(m.body_size, m.chip_size))
        layout.body_y = y
        y += len(layout.body) * m.body_line

    layout.height = max(y + m.pad, 2 * m.pad + m.title_line)
    layout.lines = len(layout.title) + len(layout.body)
    return layout


def draw_card(
    node: Node, layout: CardLayout, x: float, y: float, ctx: ResolveContext
) -> str:
    p, m, fonts = ctx.palette, ctx.metrics, ctx.fonts
    inner = layout.width - 2 * m.pad
    radius = RADIUS.get(node.shape, m.radius)
    border, stroke_w = p.border, 1.0
    if node.tone and not node.badge:
        border, stroke_w = p.tones[node.tone].fg, 2.0
    parts = [
        f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(layout.width)}" '
        f'height="{fmt(layout.height)}" rx="{fmt(radius)}" fill="{p.surface}" '
        f'stroke="{border}" stroke-width="{fmt(stroke_w)}"/>'
    ]
    left = x + m.pad

    if layout.eyebrow_y is not None:
        parts.append(
            _text(left, y + layout.eyebrow_y, EYEBROW_LINE, m.eyebrow_size,
                  family(fonts.mono), 400, p.muted, node.eyebrow.upper(),
                  spacing=m.eyebrow_spacing)
        )

    if layout.badge_w:
        tone = p.tones[node.badge_tone]
        bx = x + layout.width - m.pad - layout.badge_w
        by = y + layout.title_y + (m.title_line - BADGE_H) / 2
        parts.append(
            f'<rect x="{fmt(bx)}" y="{fmt(by)}" width="{fmt(layout.badge_w)}" '
            f'height="{fmt(BADGE_H)}" rx="{fmt(BADGE_H / 2)}" fill="{tone.bg}"/>'
        )
        parts.append(
            _text(bx + BADGE_PAD, by, BADGE_H, m.badge_size, family(fonts.mono), 600,
                  tone.fg, node.badge)
        )

    title_color = p.accent if node.tone == "info" else p.text
    parts.extend(
        _rich(layout.title, left, y + layout.title_y, m.title_line, m.title_size, ctx, title_color)
    )

    if layout.image_href is not None:
        parts.append(
            f'<image x="{fmt(left)}" y="{fmt(y + layout.image_y)}" width="{fmt(inner)}" '
            f'height="{fmt(layout.image_h)}" preserveAspectRatio="xMidYMid meet" '
            f'xlink:href="{layout.image_href}"/>'
        )

    parts.extend(
        _rich(layout.body, left, y + layout.body_y, m.body_line, m.body_size, ctx, p.text)
    )
    return "".join(parts)


def _rich(lines, left, top, line_h, size, ctx: ResolveContext, color: str) -> list[str]:
    p, m, fonts = ctx.palette, ctx.metrics, ctx.fonts
    out: list[str] = []
    for index, line in enumerate(lines):
        line_top = top + index * line_h
        for seg in line:
            if seg.style == "chip":
                chip_h = m.chip_size + 8
                cy = line_top + (line_h - chip_h) / 2
                out.append(
                    f'<rect x="{fmt(left + seg.x)}" y="{fmt(cy)}" width="{fmt(seg.width)}" '
                    f'height="{fmt(chip_h)}" rx="4" fill="{p.chip_bg}"/>'
                )
                out.append(
                    _text(left + seg.x + CHIP_PAD, line_top, line_h, m.chip_size,
                          family(fonts.mono), 400, color, seg.text)
                )
            else:
                weight = 700 if seg.style == "bold" else 400
                out.append(
                    _text(left + seg.x, line_top, line_h, size,
                          family(font_for(seg.style, fonts)), weight, color, seg.text)
                )
    return out


def _text(x, top, line_h, size, fam, weight, color, text, spacing: float = 0.0) -> str:
    baseline = top + line_h / 2 + size * 0.35
    extra = f' letter-spacing="{fmt(spacing)}"' if spacing else ""
    return (
        f'<text x="{fmt(x)}" y="{fmt(baseline)}" font-family="{esc(fam)}" '
        f'font-size="{fmt(size)}" font-weight="{weight}" fill="{color}"{extra} '
        f'xml:space="preserve">{esc(text)}</text>'
    )


def _open(source) -> Image.Image:
    data = source.data
    raw = data if isinstance(data, Path) else io.BytesIO(data)
    with Image.open(raw) as opened:
        image = ImageOps.exif_transpose(opened)
        image.load()
    return image


def _data_uri(image: Image.Image, max_side: int) -> str:
    if max(image.size) > max_side:
        scale = max_side / max(image.size)
        image = image.resize(
            (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
            Image.LANCZOS,
        )
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
