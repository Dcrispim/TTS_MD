"""Palette, fonts and metrics of the canvas cards (light theme of docs/card-maker/imgs)."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from PIL import ImageFont

from tts_md.visual.canvas.graph import TONES


@dataclass(frozen=True)
class Tone:
    fg: str
    bg: str


@dataclass(frozen=True)
class Palette:
    bg: str = "#f5f6f8"
    surface: str = "#ffffff"
    area: str = "#eceff3"
    border: str = "#dde1e6"
    text: str = "#1a1d21"
    muted: str = "#6b7280"
    accent: str = "#1f6f8b"
    chip_bg: str = "#e6eef3"
    edge: str = "#8a94a0"
    tones: dict[str, Tone] = field(
        default_factory=lambda: {
            "neutral": Tone("#4b5563", "#eceff3"),
            "info": Tone("#1f6f8b", "#e1f0f5"),
            "success": Tone("#2f7d4f", "#e2f3e8"),
            "warning": Tone("#b45309", "#fdefd9"),
            "danger": Tone("#b42318", "#fde3e0"),
        }
    )

    @classmethod
    def from_dict(cls, data: Any) -> Palette:
        if not data:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("video.canvas.palette must be a mapping")
        base = cls()
        tones = dict(base.tones)
        for name, value in (data.get("tones") or {}).items():
            if name not in TONES or not isinstance(value, dict):
                raise ValueError(f"video.canvas.palette.tones.{name}: expected one of {TONES}")
            tones[name] = Tone(value.get("fg", tones[name].fg), value.get("bg", tones[name].bg))
        fields = {k: v for k, v in data.items() if k != "tones"}
        unknown = set(fields) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"video.canvas.palette: unknown keys {sorted(unknown)}")
        return cls(**fields, tones=tones)


DARK = Palette(
    bg="#0a0a0a",
    surface="#171717",
    area="#121212",
    border="#2a2a2a",
    text="#fafafa",
    muted="#a1a1a1",
    accent="#4fb3d4",
    chip_bg="#262626",
    edge="#6b6b6b",
    tones={
        "neutral": Tone("#d4d4d4", "#262626"),
        "info": Tone("#7cc8e3", "#12313b"),
        "success": Tone("#7ed4a1", "#14301f"),
        "warning": Tone("#f5b56b", "#3a2610"),
        "danger": Tone("#f59a8f", "#3d1713"),
    },
)
PALETTES = {"light": Palette(), "dark": DARK}


@dataclass(frozen=True)
class FontSet:
    """One font file per role; the same files feed Pillow (measure) and resvg (draw)."""

    sans: str
    bold: str
    mono: str

    @property
    def files(self) -> list[str]:
        return list(dict.fromkeys([self.sans, self.bold, self.mono]))


@lru_cache(maxsize=None)
def fc_match(pattern: str) -> tuple[str, str]:
    """(file, family) for a fontconfig pattern."""
    binary = shutil.which("fc-match")
    if binary is None:
        raise RuntimeError("fc-match not found: the canvas mode needs fontconfig to pick fonts")
    out = subprocess.run(
        [binary, "-f", "%{file}\n%{family[0]}", pattern],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return out[0], out[1]


@lru_cache(maxsize=None)
def default_fonts() -> FontSet:
    return FontSet(
        sans=fc_match("sans-serif")[0],
        bold=fc_match("sans-serif:bold")[0],
        mono=fc_match("monospace")[0],
    )


@lru_cache(maxsize=None)
def family(path: str) -> str:
    """Family name to write in the SVG for a font file."""
    return fc_match(path)[1]


@lru_cache(maxsize=None)
def pil_font(path: str, size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size=size)


def text_width(path: str, size: float, text: str, spacing: float = 0.0) -> float:
    if not text:
        return 0.0
    return pil_font(path, size).getlength(text) + spacing * len(text)


@dataclass(frozen=True)
class Metrics:
    """Card geometry in world units (1 unit = 1 px at zoom 1×)."""

    card_width: float = 360.0
    pad: float = 20.0
    radius: float = 10.0
    eyebrow_size: float = 12.0
    eyebrow_spacing: float = 1.2
    title_size: float = 20.0
    title_line: float = 26.0
    body_size: float = 16.0
    body_line: float = 24.0
    chip_size: float = 14.0
    badge_size: float = 11.0
    gap: float = 8.0
    max_lines: int = 12
    area_title_size: float = 22.0
    area_pad: float = 24.0
    edge_label_size: float = 13.0
