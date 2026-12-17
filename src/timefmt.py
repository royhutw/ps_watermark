#!/usr/bin/env python3
from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def warning(message: str) -> None:
    print(f"WARNING: {message}", file=sys.stderr)


def system_timezone_name() -> str:
    zone_file = Path("/etc/timezone")
    try:
        if zone_file.is_file():
            name = zone_file.read_text(encoding="utf-8").strip()
            if name:
                return name
    except OSError:
        pass
    localtime = Path("/etc/localtime")
    try:
        if localtime.is_symlink():
            target = str(localtime.resolve())
            marker = "/zoneinfo/"
            if marker in target:
                return target.split(marker, 1)[1]
    except OSError:
        pass
    return ""


def offset_text(dt: datetime) -> str:
    offset = dt.utcoffset()
    if offset is None:
        return "UTC+00:00"
    total = int(offset.total_seconds())
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    return f"UTC{sign}{hours:02d}:{minutes:02d}"


def timezone_text(dt: datetime, cfg: dict) -> str:
    display = cfg["timezone"]["display"]
    abbrev = dt.tzname() or ""
    offset = offset_text(dt)
    numeric_abbrev = not abbrev or not re.match(r"[A-Za-z]+$", abbrev)
    if numeric_abbrev:
        abbrev = offset
        if display == "abbrev":
            print("INFO: timezone abbreviation is numeric; using UTC offset", file=sys.stderr)
    if display == "iana":
        return cfg["timezone"]["iana_name"]
    if display == "offset":
        return offset
    if display == "abbrev_offset":
        return f"{abbrev} {offset}"
    return abbrev or offset


def format_datetime(dt: datetime, cfg: dict) -> str:
    timestamp = dt.strftime(cfg["timestamp_format"])
    return f"{timestamp} {timezone_text(dt, cfg)}"


def now_for_config(cfg: dict) -> tuple[datetime, str]:
    source = cfg["timezone"]["source"]
    iana_name = system_timezone_name() if source == "system" else cfg["timezone"]["name"]
    if not iana_name:
        iana_name = "UTC"
        warning("could not determine system IANA timezone; using UTC")
    try:
        tz = ZoneInfo(iana_name)
    except (ZoneInfoNotFoundError, OSError):
        warning(f"IANA timezone unavailable: {iana_name}; using system local timezone fallback")
        tz = datetime.now().astimezone().tzinfo
        iana_name = "UTC"
    now = datetime.now(tz)
    cfg["timezone"]["iana_name"] = iana_name
    return now, iana_name
