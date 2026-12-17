#!/usr/bin/env python3
from __future__ import annotations

import re
import sys
from pathlib import Path


def strip_comment(text: str) -> str:
    in_string = False
    escaped = False
    out = []
    for ch in text:
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_string:
            escaped = True
            out.append(ch)
            continue
        if ch == "(":
            in_string = True
        elif ch == ")" and in_string:
            in_string = False
        if ch == "%" and not in_string:
            break
        out.append(ch)
    return "".join(out)


def in_nested_dsc(line: str, state: dict[str, bool]) -> bool:
    lowered = line.lower()
    for marker, key in (
        ("%%begindocument", "document"),
        ("%%beginbinary", "binary"),
        ("%%begindata", "data"),
    ):
        if marker in lowered:
            state[key] = True
    for marker, key in (
        ("%%enddocument", "document"),
        ("%%endbinary", "binary"),
        ("%%enddata", "data"),
    ):
        if marker in lowered:
            state[key] = False
    return any(state.values())


def page_ranges(lines: list[tuple[int, str]], trailer_line: int | None):
    ranges = []
    starts = [(i, text) for i, text in lines if text.startswith("%%Page:")]
    if not starts:
        return ranges
    for index, (line_no, text) in enumerate(starts):
        end = starts[index + 1][0] if index + 1 < len(starts) else (trailer_line or len(lines) + 1)
        match = re.match(r"%%Page:\s*(\S+)\s*(\S*)", text)
        label = match.group(1) if match else str(index + 1)
        ordinal = match.group(2).strip() if match and match.group(2) else str(index + 1)
        ranges.append((line_no, end, label, ordinal))
    return ranges


def find_orientation(lines: list[tuple[int, str]]) -> str:
    values = []
    for _, text in lines:
        match = re.match(r"%%Orientation:\s*(\S+)", text)
        if match:
            values.append(match.group(1))
    if values:
        unique = list(dict.fromkeys(values))
        return ", ".join(unique)
    return "not declared"


def analyze(path: Path) -> dict:
    data = path.read_bytes()
    text = data.decode("latin-1")
    lines = text.splitlines()
    numbered = list(enumerate(lines, 1))

    head = lines[:100]
    head_text = "\n".join(head)
    esc = b"\x1b%-12345X"
    uel = esc + b""

    adobe_match = re.search(r"%!PS-[^\r\n]+", text)
    creator = [line.split(":", 1)[1].strip() for line in lines if line.startswith("%%Creator:")]
    for_line = [line.split(":", 1)[1].strip() for line in lines if line.startswith("%%For:")]
    title = [line.split(":", 1)[1].strip() for line in lines if line.startswith("%%Title:")]
    pages_match = re.search(r"^%%Pages:\s*(.+)$", text, re.M)
    bounding_match = re.search(r"^%%BoundingBox:\s*(.+)$", text, re.M)
    page_bboxes = [line.split(":", 1)[1].strip() for line in lines if line.startswith("%%PageBoundingBox:")]

    state = {"document": False, "binary": False, "data": False}
    nested_lines = set()
    for line_no, line in numbered:
        if in_nested_dsc(line, state):
            nested_lines.add(line_no)

    trailer_line = next((no for no, line in numbered if line.startswith("%%Trailer")), None)
    ranges = page_ranges(numbered, trailer_line)

    operator_counts = {
        "setgray": len(re.findall(r"\bsetgray\b", text)),
        "setrgbcolor": len(re.findall(r"\bsetrgbcolor\b", text)),
        "setcmykcolor": len(re.findall(r"\bsetcmykcolor\b", text)),
        "setcolorspace": len(re.findall(r"\bsetcolorspace\b", text)),
    }

    page_details = []
    for index, (start, end, label, ordinal) in enumerate(ranges, 1):
        page_lines = [(no, line) for no, line in numbered if start <= no < end]
        output_tokens = []
        restore_before_output = []
        residual_clip = []
        residual_transform = []
        redefined_showpage = False
        endpage = False
        setup_count = 0
        nested_output = 0

        aliases = set(re.findall(r"/([^\s%/]+)\s+/showpage\b", text))
        aliases.update(re.findall(r"/([^\s%/]+)\s+/copypage\b", text))

        nested_state = {"document": False, "binary": False, "data": False}
        for no, line in page_lines:
            if line.strip().startswith("%%BeginPageSetup"):
                setup_count += 1
            nested = in_nested_dsc(line, nested_state)
            code = strip_comment(line)
            if re.search(r"/showpage\b|showpage\s+def", code):
                redefined_showpage = True
            if re.search(r"/EndPage\b", code):
                endpage = True
            if nested:
                nested_output += 1
                continue
            output_match = re.search(r"\b(copypage|showpage)\b", code)
            if output_match:
                output_tokens.append((no, output_match.group(1)))
            for alias in sorted(aliases, key=len, reverse=True):
                if re.search(rf"\b{re.escape(alias)}\b", code):
                    output_tokens.append((no, f"{alias}(showpage alias)"))
                    break
            if output_match or aliases and re.search(
                rf"\b(?:{'|'.join(re.escape(alias) for alias in sorted(aliases, key=len, reverse=True))})\b",
                code,
            ):
                before = [piece for piece_no, piece in page_lines if piece_no < no and piece_no >= start][-20:]
                restore_before_output.append(any(re.search(r"\brestore\b", strip_comment(piece)) for piece in before))
            if re.search(r"\b(?:clip|eoclip|initclip)\b", code):
                residual_clip.append(no)
            if re.search(r"\b(?:concat|rotate|scale|translate|initmatrix)\b", code):
                residual_transform.append(no)

        trailer = next(
            ((no, line) for no, line in page_lines if line.startswith("%%PageTrailer")),
            None,
        )
        page_details.append({
            "number": index,
            "label": label,
            "ordinal": ordinal,
            "outputs": output_tokens,
            "restore_before_output": restore_before_output,
            "clip_lines": residual_clip,
            "transform_lines": residual_transform,
            "redefined_showpage": redefined_showpage,
            "endpage": endpage,
            "setup_count": setup_count,
            "page_trailer": trailer,
            "nested_output_lines": nested_output,
        })

    return {
        "pjl": b"@PJL" in data[:10000] or esc in data[:10000],
        "uel": uel in data[-2000:],
        "adobe": adobe_match.group(0) if adobe_match else "not found",
        "creator": creator,
        "for": for_line,
        "title": title,
        "dsc": bool(re.search(r"^%%", text, re.M)),
        "pages": pages_match.group(1).strip() if pages_match else "not declared",
        "page_count": len(ranges),
        "bounding": bounding_match.group(1).strip() if bounding_match else "not declared",
        "page_bboxes": page_bboxes,
        "orientation": find_orientation(numbered),
        "operator_counts": operator_counts,
        "pages_detail": page_details,
        "begin_binary": len(re.findall(r"^%%BeginBinary", text, re.M)),
        "begin_data": len(re.findall(r"^%%BeginData", text, re.M)),
        "begin_document": len(re.findall(r"^%%BeginDocument", text, re.M)),
        "erasepage": len(re.findall(r"\berasepage\b", text)),
        "pagesave": len(re.findall(r"\bpagesave\b", text)),
        "restore": len(re.findall(r"\brestore\b", text)),
        "gsave": len(re.findall(r"\bgsave\b", text)),
        "grestore": len(re.findall(r"\bgrestore\b", text)),
    }


def markdown_report(samples_dir: Path, report_path: Path) -> list[str]:
    samples = sorted(samples_dir.glob("*.ps"))
    lines = [
        "# 階段一 PS 結構報告",
        "",
        "本報告僅分析目前 `samples/` 中實際存在的檔案。",
        "",
    ]
    for path in samples:
        result = analyze(path)
        lines.extend([
            f"## {path.name}",
            f"- 檔案大小：{path.stat().st_size} bytes",
            f"- PJL 標頭：{'有' if result['pjl'] else '無'}",
            f"- UEL 結尾：{'有' if result['uel'] else '無'}",
            f"- `%!PS-Adobe`：`{result['adobe']}`",
            f"- `%%Creator`：{'; '.join(result['creator']) if result['creator'] else '未宣告'}",
            f"- `%%For`：{'; '.join(result['for']) if result['for'] else '未宣告'}",
            f"- `%%Title`：{'; '.join(result['title']) if result['title'] else '未宣告'}",
            f"- DSC：{'有' if result['dsc'] else '無'}；`%%Pages`：{result['pages']}；實際 `%%Page:`：{result['page_count']}",
            f"- 文件 BoundingBox：{result['bounding']}",
            f"- 頁面 BoundingBox：{'；'.join(result['page_bboxes']) if result['page_bboxes'] else '未宣告'}",
            f"- Orientation：{result['orientation']}",
            "- 色彩算子：" + "、".join(f"`{name}` {count}" for name, count in result["operator_counts"].items()),
            f"- BeginBinary：{result['begin_binary']}；BeginData：{result['begin_data']}；BeginDocument：{result['begin_document']}；erasepage：{result['erasepage']}",
            f"- save/restore：pagesave {result['pagesave']}、restore {result['restore']}；gsave/grestore：{result['gsave']}/{result['grestore']}",
            "- 頁面結尾：",
        ])
        if not result["pages_detail"]:
            lines.append("  - 未找到任何 `%%Page:`，無法依 DSC 劃分頁面。")
        for page in result["pages_detail"]:
            outputs = "；".join(f"{name}@L{line}" for line, name in page["outputs"]) if page["outputs"] else "未找到"
            restore = "有" if any(page["restore_before_output"]) else ("無" if page["restore_before_output"] else "N/A")
            trailer = f"L{page['page_trailer'][0]}" if page["page_trailer"] else "無"
            lines.append(
                "  - "
                f"頁 {page['number']} ({page['label']} {page['ordinal']}): "
                f"showpage/copypage={outputs}; "
                f"輸出前頁面層級 restore={restore}; "
                f"`%%PageTrailer`={trailer}; "
                f"clip線號={page['clip_lines'] or '無'}; "
                f"座標變換線號={page['transform_lines'] or '無'}; "
                f"showpage重新定義={'是' if page['redefined_showpage'] else '否'}; "
                f"/EndPage={'是' if page['endpage'] else '否'}; "
                f"BeginPageSetup={page['setup_count']}"
            )
        lines.append("")

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return [path.name for path in samples]


def main() -> int:
    project = Path(__file__).resolve().parents[1]
    samples = project / "samples"
    report = project / "reports" / "stage1_structure.md"
    names = markdown_report(samples, report)
    print(f"Analyzed {len(names)} samples")
    print(f"Wrote {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
