#!/usr/bin/env python3
from __future__ import annotations

import math


def ps_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def ascii_text(text: str, fallback: str = "_") -> str:
    return "".join(ch if ord(ch) < 128 else fallback for ch in text)


def build_watermark_ps(cfg: dict, text: str, width: float, height: float) -> str:
    text = ascii_text(text, cfg.get("non_ascii_fallback", "_"))
    escaped = ps_escape(text)
    font = cfg["font_name"]
    font_size = float(cfg["font_size"])
    strength = float(cfg["strength"])
    angle = float(cfg["angle"])
    dot_gray = float(cfg["dot_gray"])
    freq = float(cfg["halftone"]["frequency_lpi"])
    dot_angle = float(cfg["halftone"]["dot_angle"])

    dot_spacing = 72.0 / freq
    radius = dot_spacing * math.sqrt(strength / math.pi) if strength > 0 else 0

    width = float(width)
    height = float(height)
    cx = width / 2.0
    cy = height / 2.0

    ps = [
        "%%BeginWatermark",
        "gsave",
        "initclip",
        "initmatrix",
        "[] 0 setdash",
        f"{dot_gray:.6f} setgray",
        "systemdict /setoverprint known { false setoverprint } if",
        f"{cx:.3f} {cy:.3f} translate",
        f"{angle:.3f} rotate",
        f"/{font} findfont {font_size:.3f} scalefont setfont",
    ]

    if cfg["layout"] == "center":
        ox = float(cfg["center"]["offset_x"])
        oy = float(cfg["center"]["offset_y"])
        ps.append(f"{ox:.3f} {oy:.3f} moveto ({escaped}) true charpath")
    else:
        sx = float(cfg["tile"]["spacing_x"])
        sy = float(cfg["tile"]["spacing_y"])
        ox = float(cfg["tile"]["offset_x"])
        oy = float(cfg["tile"]["offset_y"])
        x_start = -width
        x_end = 2 * width
        y_start = -height
        y_end = 2 * height
        y = y_start + oy
        row = 0
        while y <= y_end:
            x = x_start + ox + (0.5 * sx if row % 2 else 0)
            while x <= x_end:
                ps.append(f"{x:.3f} {y:.3f} moveto ({escaped}) true charpath")
                x += sx
            y += sy
            row += 1

    ps.append("clip")
    ps.append("newpath")

    if strength > 0 and radius > 0:
        rad = dot_angle * math.pi / 180.0
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        ps.extend([
            "12 dict begin",
            f"/dotStep {dot_spacing:.6f} def",
            f"/dotRadius {radius:.6f} def",
            f"/dotCos {cos_a:.9f} def",
            f"/dotSin {sin_a:.9f} def",
            f"-{width:.3f} dotStep {width:.3f} {{",
            "/dotX exch def",
            f"-{height:.3f} dotStep {height:.3f} {{",
            "/dotY exch def",
            "dotX dotCos mul dotY dotSin mul sub",
            "dotX dotSin mul dotY dotCos mul add",
            "dotRadius 0 360 arc fill",
            "} for",
            "} for",
            "end",
        ])

    ps.append("grestore")
    ps.append("%%EndWatermark")
    return "\n".join(ps) + "\n"
