# 階段三效能改善報告

- 本次 Dry-Run 目錄：`/var/www/html/dryrun/20261217_093313`
- 變更的檔案：
  - `src/wm_config.py`
  - `src/timefmt.py`
  - `src/wm_ps.py`
  - `src/injector.py`
  - `src/dryrun.py`
  - `tests/test_phase2.py`
  - `reports/stage3_report.md`
- 本階段完成事項：
  - [x] 讀取並驗證 `watermark.json`
  - [x] 實作時區 aware 日期時間與四種顯示模式
  - [x] 實作純黑半色調浮水印片段
  - [x] 實作位元組級每頁注入
  - [x] 新增並列 Dry-Run 預覽
  - [x] 將逐點展開的圓點改成緊湊 PostScript for 迴圈

## 24 份範本處理狀態

- 本次實際處理：`10` 份現有範本；完整 24 份尚未齊全。
- 成功：`excel_color.ps`；頁數 1；注入 1；PageTrailer fallback 0；PS 844,448 → 856,015 bytes （浮水印增加 1.4%）；無警告
- 成功：`jpeg_color.ps`；頁數 1；注入 1；PageTrailer fallback 0；PS 1,922,965 → 1,934,532 bytes （浮水印增加 0.6%）；無警告
- 成功：`pdf_color.ps`；頁數 2；注入 2；PageTrailer fallback 0；PS 10,321,187 → 10,344,321 bytes （浮水印增加 0.2%）；無警告
- 成功：`pdf_gray.ps`；頁數 2；注入 2；PageTrailer fallback 0；PS 2,123,849 → 2,146,983 bytes （浮水印增加 1.1%）；無警告
- 成功：`png_color.ps`；頁數 1；注入 1；PageTrailer fallback 0；PS 8,389,709 → 8,401,276 bytes （浮水印增加 0.1%）；無警告
- 成功：`powerpoint_color.ps`；頁數 2；注入 2；PageTrailer fallback 0；PS 27,402,830 → 27,425,964 bytes （浮水印增加 0.1%）；無警告
- 成功：`powerpoint_gray.ps`；頁數 1；注入 1；PageTrailer fallback 0；PS 2,715,496 → 2,727,063 bytes （浮水印增加 0.4%）；無警告
- 成功：`powerpoint_mono.ps`；頁數 1；注入 1；PageTrailer fallback 0；PS 2,715,495 → 2,727,062 bytes （浮水印增加 0.4%）；無警告
- 成功：`text.ps`；頁數 1；注入 1；PageTrailer fallback 0；PS 335,628 → 347,195 bytes （浮水印增加 3.4%）；無警告
- 成功：`word_color.ps`；頁數 2；注入 2；PageTrailer fallback 0；PS 5,064,413 → 5,087,547 bytes （浮水印增加 0.5%）；無警告

## 發現的問題與風險
- 使用假 metadata：`UNKNOWN-PC\unknown`。
- 本階段未接 CUPS 或真實印表機。
- 目前樣本缺少 16 份完整規格檔，因此不能宣告 24 份全量驗收。
- 緊湊迴圈將浮水印片段由約 29.5 MB 降至約 11 KB；圓點數不變，Ghostscript 仍需繪製原有網點。
- 圖片可讀性與網點效果需由使用者逐張看圖判定。

## 需要使用者決策的事項
- 驗收浮水印位置、網點深淺、橫向頁面與文字可讀性。
- 圖片視覺與 CUPS filter 實際效能仍待驗收。

## 停止
- 已停止，等待驗收。
- 下一階段：階段四 CUPS Filter 整合（尚未開始）。
