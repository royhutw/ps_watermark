#!/usr/bin/env python3
from __future__ import annotations

import html
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from injector import inject
from dev_timing import DevelopmentTimingLog
from timefmt import now_for_config, timezone_text
from wm_config import load_config
from wm_ps import build_watermark_ps


def sample_label(path: Path) -> str:
    return path.stem


def run_ghostscript(
    input_ps: Path,
    output_png: Path,
    dpi: int,
    first_page: int | None = None,
    *,
    timing_log: DevelopmentTimingLog | None = None,
    job_id: str | None = None,
    phase: str = "ghostscript",
) -> tuple[bool, str]:
    output_png.parent.mkdir(parents=True, exist_ok=True)
    pattern = str(output_png.parent / f"{output_png.stem}_%03d.png")
    cmd = [
        "gs", "-dBATCH", "-dNOPAUSE", "-dSAFER",
        "-dTextAlphaBits=4", "-dGraphicsAlphaBits=4",
        "-sDEVICE=png16m", f"-r{dpi}", f"-sOutputFile={pattern}",
    ]
    if first_page is not None:
        cmd.extend(["-dFirstPage=1", "-dLastPage=1"])
    cmd.append(str(input_ps))
    if timing_log is not None:
        timing_log.record("phase_started", job_id=job_id, phase=phase)
    started_ns = time.perf_counter_ns()
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=900)
        if proc.returncode != 0:
            message = proc.stderr.decode("utf-8", "replace").strip()
            prohibited = ("unmatchedmark", "invalidrestore", "stack:")
            warnings = [token for token in prohibited if token.lower() in message.lower()]
            detail = message[-4000:]
            if warnings:
                detail = "Ghostscript state warning: " + ", ".join(warnings) + "\n" + detail
            if timing_log is not None:
                timing_log.record(
                    "phase_completed",
                    job_id=job_id,
                    phase=phase,
                    elapsed_ns=time.perf_counter_ns() - started_ns,
                    status="failed",
                    details={"error": detail, "outputs": [str(path) for path in sorted(output_png.parent.glob(f"{output_png.stem}_*.png"))]},
                )
            return False, detail
        if timing_log is not None:
            timing_log.record(
                "phase_completed",
                job_id=job_id,
                phase=phase,
                elapsed_ns=time.perf_counter_ns() - started_ns,
                status="success",
                details={"outputs": [str(path) for path in sorted(output_png.parent.glob(f"{output_png.stem}_*.png"))]},
            )
        return True, ""
    except (OSError, subprocess.SubprocessError) as exc:
        if timing_log is not None:
            timing_log.record(
                "phase_completed",
                job_id=job_id,
                phase=phase,
                elapsed_ns=time.perf_counter_ns() - started_ns,
                status="failed",
                details={"error": str(exc)},
            )
        return False, str(exc)


def make_watermark_text(cfg: dict) -> str:
    now, iana = now_for_config(cfg)
    timestamp = now.strftime(cfg["timestamp_format"])
    timezone_name = timezone_text(now, cfg)
    template = cfg["text_template"]
    text = template.format(
        timestamp=timestamp,
        timezone=timezone_name,
        computer_name=cfg["defaults"]["computer_name"],
        user_id=cfg["defaults"]["user_id"],
    )
    return text


def main() -> int:
    cfg = load_config(PROJECT / "config" / "watermark.json")
    web_root = Path(cfg["output"]["web_root"])
    if not web_root.is_dir():
        print(f"ERROR: web_root does not exist or is not a directory: {web_root}", file=sys.stderr)
        return 2
    if not os.access(web_root, os.W_OK):
        print(f"ERROR: web_root is not writable: {web_root}", file=sys.stderr)
        return 2

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = web_root / timestamp
    if output_dir.exists():
        print(f"ERROR: timestamp directory already exists: {output_dir}", file=sys.stderr)
        return 2
    output_dir.mkdir(parents=True)
    shutil.copy2(PROJECT / "config" / "watermark.json", output_dir / "watermark.used.json")
    timing_log = DevelopmentTimingLog(PROJECT / "logs" / "dryrun_timing.jsonl", timestamp)
    run_started_ns = time.perf_counter_ns()
    timing_log.record("run_started", details={"output_dir": str(output_dir)})

    dpi = int(cfg["output"]["dpi"])
    zoom_dpi = int(cfg["output"]["zoom_dpi"])
    watermark_text = make_watermark_text(cfg)
    results = []

    for sample in sorted((PROJECT / "samples").glob("*.ps")):
        label = sample_label(sample)
        job_started_ns = time.perf_counter_ns()
        timing_log.record("job_started", job_id=sample.name)
        original = sample.read_bytes()

        def fragment(width: float, height: float) -> str:
            return build_watermark_ps(cfg, watermark_text, width, height)

        inject_started_ns = time.perf_counter_ns()
        timing_log.record("phase_started", job_id=sample.name, phase="inject")
        try:
            injected = inject(original, fragment)
            injected_ok = injected.injection_count == injected.page_count
            injected_ps = output_dir / f"{label}_wm.ps"
            injected_ps.write_bytes(injected.data)
            if injected.injection_count == 0:
                injected_ok = False
            restore_check = ""
            timing_log.record(
                "phase_completed",
                job_id=sample.name,
                phase="inject",
                elapsed_ns=time.perf_counter_ns() - inject_started_ns,
                status="success" if injected_ok else "failed",
                details={
                    "output": str(injected_ps),
                    "source_bytes": len(original),
                    "output_bytes": len(injected.data),
                    "pages": injected.page_count,
                    "injections": injected.injection_count,
                },
            )
        except Exception as exc:
            injected_ok = False
            restore_check = str(exc)
            injected_ps = None
            injected = None
            timing_log.record(
                "phase_completed",
                job_id=sample.name,
                phase="inject",
                elapsed_ns=time.perf_counter_ns() - inject_started_ns,
                status="failed",
                details={"error": restore_check},
            )

        base_ok, base_error = run_ghostscript(
            sample,
            output_dir / f"{label}_base",
            dpi,
            timing_log=timing_log,
            job_id=sample.name,
            phase="baseline_render",
        )
        base_pages = sorted(output_dir.glob(f"{label}_base_*.png"))

        wm_ok = False
        wm_error = ""
        wm_pages = []
        zoom_ok = False
        zoom_error = ""
        zoom_pages = []
        if injected_ps is not None:
            wm_ok, wm_error = run_ghostscript(
                injected_ps,
                output_dir / f"{label}_wm",
                dpi,
                timing_log=timing_log,
                job_id=sample.name,
                phase="watermark_render",
            )
            wm_pages = sorted(output_dir.glob(f"{label}_wm_*.png"))
            zoom_ok, zoom_error = run_ghostscript(
                injected_ps,
                output_dir / f"{label}_wm_zoom",
                zoom_dpi,
                first_page=1,
                timing_log=timing_log,
                job_id=sample.name,
                phase="zoom_render",
            )
            zoom_pages = sorted(output_dir.glob(f"{label}_wm_zoom_*.png"))
        else:
            timing_log.record("phase_skipped", job_id=sample.name, phase="watermark_render", status="failed")
            timing_log.record("phase_skipped", job_id=sample.name, phase="zoom_render", status="failed")

        status = "成功" if base_ok and wm_ok and zoom_ok and injected_ok else "警告/失敗"
        output_files = [str(injected_ps)] if injected_ps is not None else []
        output_files.extend(str(path) for path in base_pages)
        output_files.extend(str(path) for path in wm_pages)
        output_files.extend(str(path) for path in zoom_pages)
        timing_log.record(
            "job_completed",
            job_id=sample.name,
            elapsed_ns=time.perf_counter_ns() - job_started_ns,
            status="success" if status == "成功" else "failed",
            details={
                "injected": injected_ok,
                "baseline_render": base_ok,
                "watermark_render": wm_ok,
                "zoom_render": zoom_ok,
                "outputs": output_files,
            },
        )
        results.append({
            "name": sample.name,
            "label": label,
            "base_ok": base_ok,
            "base_error": base_error,
            "base_pages": [p.name for p in base_pages],
            "wm_ok": wm_ok,
            "wm_error": wm_error,
            "wm_pages": [p.name for p in wm_pages],
            "zoom_ok": zoom_ok,
            "zoom_error": zoom_error,
            "zoom_pages": [p.name for p in zoom_pages],
            "injected_ok": injected_ok,
            "injection_count": injected.injection_count if injected else 0,
            "page_count": injected.page_count if injected else 0,
            "aliases": injected.output_aliases if injected else [],
            "fallbacks": injected.fallback_page_trailer_count if injected else 0,
            "warnings": injected.warnings if injected else [restore_check],
            "source_bytes": len(original),
            "injected_bytes": len(injected.data) if injected else 0,
            "status": status,
        })

    html_lines = [
        "<!doctype html>", "<html><head><meta charset=\"utf-8\">",
        "<title>Stage 3 Performance Dry-Run</title>",
        "<style>body{font-family:sans-serif}table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:8px;vertical-align:top}img{max-width:480px;height:auto}.error{color:#b00020}.warning{color:#9a6500}</style>",
        "</head><body>", "<h1>Stage 3 Performance Dry-Run</h1>",
        f"<p>Generated: {timestamp}</p>",
        f"<p>假資料浮水印：<code>{html.escape(watermark_text)}</code></p>",
        "<table><tr><th>範本</th><th>原始基準</th><th>加浮水印</th><th>600 dpi 放大</th><th>處理狀態</th></tr>",
    ]
    for r in results:
        html_lines.append("<tr>")
        html_lines.append(f"<td>{html.escape(r['name'])}</td>")
        html_lines.append("<td>")
        if r["base_ok"]:
            for name in r["base_pages"]:
                html_lines.append(f'<a href="{name}"><img src="{name}" alt="{name}"></a>')
        else:
            html_lines.append(f'<span class="error">失敗：{html.escape(r["base_error"])}</span>')
        html_lines.append("</td><td>")
        if r["wm_ok"]:
            for name in r["wm_pages"]:
                html_lines.append(f'<a href="{name}"><img src="{name}" alt="{name}"></a>')
        else:
            html_lines.append(f'<span class="error">失敗：{html.escape(r["wm_error"])}</span>')
        html_lines.append("</td><td>")
        if r["zoom_ok"]:
            for name in r["zoom_pages"][:2]:
                html_lines.append(f'<a href="{name}"><img src="{name}" alt="{name}"></a>')
        else:
            html_lines.append(f'<span class="error">失敗：{html.escape(r["zoom_error"])}</span>')
        html_lines.append(f'</td><td class="{"warning" if r["status"] != "成功" else ""}">{r["status"]}<br>')
        html_lines.append(f'頁數：{r["page_count"]}；注入：{r["injection_count"]}<br>')
        if r["aliases"]:
            html_lines.append("注入點：" + html.escape("; ".join(r["aliases"])) + "<br>")
        if r["warnings"]:
            html_lines.append("警告：" + html.escape("; ".join(r["warnings"])))
        html_lines.append("</td></tr>")
    html_lines.extend([
        "</table>", '<p><a href="watermark.used.json">本次使用的 watermark.used.json</a></p>',
        "</body></html>",
    ])
    (output_dir / "index.html").write_text("\n".join(html_lines), encoding="utf-8", newline="\n")

    report = [
        "# 階段三效能改善報告",
        "",
        f"- 本次 Dry-Run 目錄：`{output_dir}`",
        "- 變更的檔案：",
        "  - `src/wm_config.py`",
        "  - `src/timefmt.py`",
        "  - `src/wm_ps.py`",
        "  - `src/injector.py`",
        "  - `src/dryrun.py`",
        "  - `tests/test_phase2.py`",
        "  - `reports/stage3_report.md`",
        "- 本階段完成事項：",
        "  - [x] 讀取並驗證 `watermark.json`",
        "  - [x] 實作時區 aware 日期時間與四種顯示模式",
        "  - [x] 實作純黑半色調浮水印片段",
        "  - [x] 實作位元組級每頁注入",
        "  - [x] 新增並列 Dry-Run 預覽",
        "  - [x] 將逐點展開的圓點改成緊湊 PostScript for 迴圈",
        "",
        "## 24 份範本處理狀態",
        "",
        f"- 本次實際處理：`{len(results)}` 份現有範本；完整 24 份尚未齊全。",
    ]
    for r in results:
        increase = (
            100 * (r["injected_bytes"] / r["source_bytes"] - 1)
            if r["source_bytes"]
            else 0
        )
        report.append(
            f"- {'成功' if r['status'] == '成功' else '警告/失敗'}：`{r['name']}`；"
            f"頁數 {r['page_count']}；注入 {r['injection_count']}；"
            f"PageTrailer fallback {r['fallbacks']}；"
            f"PS {r['source_bytes']:,} → {r['injected_bytes']:,} bytes "
            f"（浮水印增加 {increase:.1f}%）；"
            f"{'; '.join(r['warnings']) if r['warnings'] else '無警告'}"
        )

    report.extend([
        "",
        "## 發現的問題與風險",
        "- 使用假 metadata：`UNKNOWN-PC\\unknown`。",
        "- 本階段未接 CUPS 或真實印表機。",
        "- 目前樣本缺少 16 份完整規格檔，因此不能宣告 24 份全量驗收。",
        "- 緊湊迴圈將浮水印片段由約 29.5 MB 降至約 11 KB；圓點數不變，Ghostscript 仍需繪製原有網點。",
        "- 圖片可讀性與網點效果需由使用者逐張看圖判定。",
        "",
        "## 需要使用者決策的事項",
        "- 驗收浮水印位置、網點深淺、橫向頁面與文字可讀性。",
        "- 圖片視覺與 CUPS filter 實際效能仍待驗收。",
        "",
        "## 停止",
        "- 已停止，等待驗收。",
        "- 下一階段：階段四 CUPS Filter 整合（尚未開始）。",
    ])
    report_path = PROJECT / "reports" / "stage3_report.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8", newline="\n")

    success = sum(1 for r in results if r["status"] == "成功")
    timing_log.record(
        "run_completed",
        elapsed_ns=time.perf_counter_ns() - run_started_ns,
        status="success" if success == len(results) else "failed",
        details={"jobs": len(results), "successful_jobs": success, "output_dir": str(output_dir)},
    )
    print(output_dir)
    print(f"Timing log: {timing_log.path}")
    print(f"Processed {len(results)} samples; success={success}")
    return 0 if success == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
