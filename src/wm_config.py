#!/usr/bin/env python3
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any


DEFAULTS = {
    "text_template": "{timestamp} {timezone}  {computer_name}\\{user_id}",
    "timestamp_format": "%Y-%m-%d %H:%M:%S",
    "timezone": {"source": "system", "name": "", "display": "abbrev"},
    "defaults": {"computer_name": "UNKNOWN-PC", "user_id": "unknown"},
    "non_ascii_fallback": "_",
    "layout": "tile",
    "angle": -30,
    "font_name": "Helvetica-Bold",
    "font_size": 14,
    "strength": 0.15,
    "dot_gray": 0,
    "page_size": "auto",
    "center": {"offset_x": 0, "offset_y": 0},
    "tile": {"spacing_x": 240, "spacing_y": 150, "offset_x": 0, "offset_y": 0},
    "halftone": {"frequency_lpi": 45, "dot_angle": 45, "dot_shape": "round"},
    "injection": {"position": "top", "on_missing_showpage": "warn_and_use_page_trailer"},
    "on_error": "passthrough",
    "output": {"web_root": "/var/www/html/dryrun", "image_format": "png", "dpi": 150, "zoom_dpi": 600},
}


def warning(message: str) -> None:
    print(f"WARNING: {message}", file=sys.stderr)


def load_config(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"configuration file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        raise ValueError("watermark configuration must be a JSON object")

    known = set(DEFAULTS)
    for key in raw:
        if key not in known:
            warning(f"unknown top-level configuration field ignored: {key}")

    cfg = dict(DEFAULTS)
    cfg.update(raw)
    cfg["timezone"] = {**DEFAULTS["timezone"], **raw.get("timezone", {})}
    cfg["defaults"] = {**DEFAULTS["defaults"], **raw.get("defaults", {})}
    cfg["center"] = {**DEFAULTS["center"], **raw.get("center", {})}
    cfg["tile"] = {**DEFAULTS["tile"], **raw.get("tile", {})}
    cfg["halftone"] = {**DEFAULTS["halftone"], **raw.get("halftone", {})}
    cfg["injection"] = {**DEFAULTS["injection"], **raw.get("injection", {})}
    cfg["output"] = {**DEFAULTS["output"], **raw.get("output", {})}

    if cfg["layout"] not in ("center", "tile"):
        raise ValueError("layout must be center or tile")
    if cfg["halftone"]["dot_shape"] != "round":
        raise ValueError("halftone.dot_shape must be round")
    if cfg["injection"]["position"] != "top":
        raise ValueError("injection.position must be top")
    if cfg["on_error"] not in ("passthrough", "reject"):
        raise ValueError("on_error must be passthrough or reject")
    if cfg["timezone"]["source"] not in ("system", "fixed"):
        raise ValueError("timezone.source must be system or fixed")
    if cfg["timezone"]["display"] not in ("abbrev", "iana", "offset", "abbrev_offset"):
        raise ValueError("timezone.display is invalid")
    if cfg["timezone"]["source"] == "fixed" and not cfg["timezone"]["name"]:
        raise ValueError("timezone.name is required for fixed timezone")
    if cfg["page_size"] not in ("auto", "A4", "Letter") and not isinstance(cfg["page_size"], str):
        raise ValueError("page_size is invalid")
    if "%Z" in cfg["timestamp_format"]:
        warning("timestamp_format contains %Z; timezone is supplied by the template and will not be duplicated")

    for name in ("font_size", "angle", "strength", "dot_gray"):
        if not isinstance(cfg[name], (int, float)) or isinstance(cfg[name], bool):
            raise ValueError(f"{name} must be a number")
    cfg["font_size"] = float(cfg["font_size"])
    cfg["angle"] = float(cfg["angle"])
    cfg["dot_gray"] = float(cfg["dot_gray"])
    if not 0 <= cfg["dot_gray"] <= 1:
        raise ValueError("dot_gray must be 0.0 through 1.0")

    strength = float(cfg["strength"])
    if strength < 0 or strength > 0.75:
        warning(f"strength {strength:g} is outside 0.0..0.75; clamped")
    cfg["strength"] = min(0.75, max(0.0, strength))

    freq = float(cfg["halftone"]["frequency_lpi"])
    if freq <= 0:
        raise ValueError("halftone.frequency_lpi must be positive")
    cfg["halftone"]["frequency_lpi"] = freq
    cfg["halftone"]["dot_angle"] = float(cfg["halftone"]["dot_angle"])

    for section, keys in (
        ("center", ("offset_x", "offset_y")),
        ("tile", ("offset_x", "offset_y", "spacing_x", "spacing_y")),
    ):
        for key in keys:
            value = cfg[section][key]
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"{section}.{key} must be a number")
            cfg[section][key] = float(value)
    if cfg["tile"]["spacing_x"] <= 0 or cfg["tile"]["spacing_y"] <= 0:
        raise ValueError("tile spacing must be positive")

    return cfg
