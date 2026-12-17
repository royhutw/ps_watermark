#!/usr/bin/env python3
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable


@dataclass
class InjectionResult:
    data: bytes
    page_count: int
    injection_count: int
    output_aliases: list[str]
    fallback_page_trailer_count: int
    warnings: list[str]


def strip_ps_comment(line: bytes, state: dict | None = None) -> bytes:
    if state is None:
        state = {"string_depth": 0, "escaped": False, "hex_string": False, "ascii85": False}
    code = bytearray()
    index = 0
    while index < len(line):
        ch = line[index]
        if state["string_depth"]:
            code.append(32)
            if state["escaped"]:
                state["escaped"] = False
            elif ch == 92:
                state["escaped"] = True
            elif ch == 40:
                state["string_depth"] += 1
            elif ch == 41:
                state["string_depth"] -= 1
            index += 1
            continue
        if state["ascii85"]:
            code.append(32)
            if ch == 126 and index + 1 < len(line) and line[index + 1] == 62:
                code.append(32)
                state["ascii85"] = False
                index += 2
                continue
            index += 1
            continue
        if state["hex_string"]:
            code.append(32)
            if ch == 62:
                state["hex_string"] = False
            index += 1
            continue
        if ch == 37:
            break
        if ch == 40:
            state["string_depth"] = 1
            code.append(32)
        elif ch == 60 and index + 1 < len(line) and line[index + 1] == 126:
            state["ascii85"] = True
            code.extend(b"  ")
            index += 1
        elif ch == 60 and index + 1 < len(line) and line[index + 1] != 60:
            state["hex_string"] = True
            code.append(32)
        elif ch == 60 and index + 1 < len(line) and line[index + 1] == 60:
            code.extend(b"<<")
            index += 1
        else:
            code.append(ch)
        index += 1
    return bytes(code)


def split_line_ending(line: bytes) -> tuple[bytes, bytes]:
    if line.endswith(b"\r\n"):
        return line[:-2], b"\r\n"
    if line.endswith(b"\n") or line.endswith(b"\r"):
        return line[:-1], line[-1:]
    return line, b""


def nested_marker_state(line: bytes, state: dict[str, bool]) -> bool:
    lower = line.lower()
    for marker, key in (
        (b"%%begindocument", "document"),
        (b"%%beginbinary", "binary"),
        (b"%%begindata", "data"),
    ):
        if marker in lower:
            state[key] = True
    for marker, key in (
        (b"%%enddocument", "document"),
        (b"%%endbinary", "binary"),
        (b"%%enddata", "data"),
    ):
        if marker in lower:
            state[key] = False
    return any(state.values())


def parse_aliases(data: bytes) -> set[bytes]:
    aliases = set()
    lexical_state = {"string_depth": 0, "escaped": False, "hex_string": False, "ascii85": False}
    prolog = []
    for line in data.splitlines(keepends=True):
        if line.startswith(b"%%Page:"):
            break
        prolog.append(strip_ps_comment(line, lexical_state))
    code = b"\n".join(prolog)
    for match in re.finditer(rb"/([^\s%/]+)/showpage\b", code):
        aliases.add(match.group(1))
    for match in re.finditer(rb"/([^\s%/]+)/copypage\b", code):
        aliases.add(match.group(1))
    return aliases


def page_bbox_map(data: bytes) -> list[tuple[bytes, tuple[float, float]]]:
    pages = []
    current = None
    for raw_line in data.splitlines(keepends=True):
        line = raw_line.splitlines()[0] if raw_line else raw_line
        if line.startswith(b"%%Page:"):
            current = line
            continue
        if current is not None and line.startswith(b"%%PageBoundingBox:"):
            try:
                values = line.split()[1:]
                x1, y1, x2, y2 = (float(value) for value in values[:4])
                pages.append((current, (x2 - x1, y2 - y1)))
            except (ValueError, StopIteration):
                pass
    return pages


def document_page_bbox(data: bytes) -> tuple[float, float]:
    match = re.search(rb"^%%BoundingBox:\s*\S+\s+\S+\s+(\S+)\s+(\S+)", data, re.M)
    if match:
        try:
            return float(match.group(1)), float(match.group(2))
        except ValueError:
            pass
    for match in re.finditer(rb"^%%PageBoundingBox:\s*\S+\s+\S+\s+(\S+)\s+(\S+)", data, re.M):
        try:
            return float(match.group(1)), float(match.group(2))
        except ValueError:
            pass
    return 595.0, 842.0


def inject(data: bytes, fragment_factory) -> InjectionResult:
    if b"%%Page:" not in data:
        return InjectionResult(data, 0, 0, [], 0, ["no DSC %%Page: declarations"])

    aliases = parse_aliases(data)
    lines = data.splitlines(keepends=True)
    page_starts = [i for i, line in enumerate(lines) if line.startswith(b"%%Page:")]
    page_end_lines = page_starts[1:] + [len(lines)]
    injection_lines: dict[int, tuple[int, str, bool]] = {}
    warnings = []
    bbox_pages = page_bbox_map(data)

    for page_index, (start, end) in enumerate(zip(page_starts, page_end_lines)):
        page_lines = lines[start:end]
        trailer_offset = next(
            (offset for offset, line in enumerate(page_lines) if line.startswith(b"%%PageTrailer")),
            None,
        )
        scan_end = trailer_offset if trailer_offset is not None else len(page_lines)
        scan_start = max(0, scan_end - 64)
        nested = {"document": False, "binary": False, "data": False}
        candidates = []

        for offset, raw_line in enumerate(page_lines[:scan_end]):
            nested_now = nested_marker_state(raw_line, nested)
            if nested_now or offset < scan_start:
                continue
            code = strip_ps_comment(raw_line).strip().lower()
            if not code:
                continue
            output_match = re.search(rb"(?<!/)\b(showpage|copypage)\b", code)
            if output_match:
                candidates.append((start + offset, output_match.group(1).decode("ascii")))
                continue
            for alias in sorted(aliases, key=len, reverse=True):
                if re.search(rb"(?<!/)\b" + re.escape(alias.lower()) + rb"\b", code):
                    candidates.append((start + offset, alias.decode("latin-1")))
                    break

        if candidates:
            line_index, label = candidates[-1]
            injection_lines[line_index] = (page_index, label, False)
        elif trailer_offset is not None:
            injection_lines[start + trailer_offset] = (page_index, "%%PageTrailer", True)
            warnings.append(f"missing showpage/copypage in page {page_index + 1}; used %%PageTrailer")
        else:
            warnings.append(f"no showpage/copypage or %%PageTrailer in page {page_index + 1}")

    output = []
    output_aliases = []
    fallbacks = 0
    for line_index, raw_line in enumerate(lines):
        insertion = injection_lines.get(line_index)
        if insertion is None:
            output.append(raw_line)
            continue
        page_index, label, is_fallback = insertion
        if bbox_pages and page_index < len(bbox_pages):
            width, height = bbox_pages[page_index][1]
        else:
            width, height = document_page_bbox(data)
        fragment_bytes = fragment_factory(width, height).encode("ascii", "replace")
        newline = b"\r\n" if raw_line.endswith(b"\r\n") else b"\n"
        output.append(fragment_bytes.replace(b"\n", newline))
        output.append(raw_line)
        if is_fallback:
            fallbacks += 1
        else:
            output_aliases.append(f"{label}@line{line_index + 1}")

    return InjectionResult(
        data=b"".join(output),
        page_count=len(page_starts),
        injection_count=len(injection_lines),
        output_aliases=output_aliases,
        fallback_page_trailer_count=fallbacks,
        warnings=warnings,
    )
