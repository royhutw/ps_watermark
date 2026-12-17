# 階段二完成報告

- 本次 Dry-Run 目錄：`/var/www/html/dryrun/20261216_123013`
- 變更的檔案：
  - `src/wm_config.py`
  - `src/timefmt.py`
  - `src/wm_ps.py`
  - `src/injector.py`
  - `src/dryrun.py`
  - `tests/test_phase2.py`
  - `reports/stage2_report.md`
- 本階段完成事項：
  - [x] 讀取並驗證 `watermark.json`
  - [x] 實作時區 aware 日期時間與四種顯示模式
  - [x] 實作純黑半色調浮水印片段
  - [x] 實作位元組級每頁注入
  - [x] 新增階段二並列 Dry-Run 預覽
  - [ ] 10/10 完整轉圖（環境記憶體終止，僅 Excel 成功）

## 24 份範本處理狀態

- 本次實際有效完成：`1/10` 份（`excel_color.ps`）；完整 24 份仍未齊全。
- 成功：`excel_color.ps`；頁數 1；注入 1；實際注入點為 `/LH/showpage` 別名；150 dpi 與 600 dpi 圖片已產生。
- 未完成：`jpeg_color.ps`、`pdf_color.ps`、`pdf_gray.ps`、`png_color.ps`、`powerpoint_color.ps`、`powerpoint_gray.ps`、`powerpoint_mono.ps`、`text.ps`、`word_color.ps`；重跑時在 Excel 轉圖成功後遭系統記憶體終止。

## 發現的問題與風險
- 使用假 metadata：`UNKNOWN-PC\unknown`。
- 本階段未接 CUPS 或真實印表機。
- 目前樣本缺少 16 份完整規格檔，因此不能宣告 24 份全量驗收。
- 圖片可讀性與網點效果需由使用者逐張看圖判定。
- 本環境可用記憶體約 1.8 GiB，注入後大型 PS 在後續多份轉圖時遭終止；未自動安裝套件或調整系統設定。

## 需要使用者決策的事項
- 驗收浮水印位置、網點深淺、橫向頁面與文字可讀性。
- 若需要參數調整，進入階段三；目前未自動調整。

## 停止
- 已停止，等待驗收。
- 下一階段：階段三依驗收結果微調（尚未開始）。
