# PostScript 浮水印開發交接

## 1. 專案目標與架構

本專案目標是在 Linux CUPS 上實作 Python filter，對 Windows 傳來的 PostScript 列印工作逐頁疊加浮水印，內容包含列印時間、時區、`ComputerName\UserID`，最後送往網路上的 HP PostScript 印表機。

主要資料流：

```text
Windows PostScript
  → CUPS filter（尚未實作）
  → PJL / DSC metadata 擷取
  → 浮水印 PostScript 產生
  → 每頁注入
  → CUPS / 印表機
```

目前開發用 Dry-Run 流程：

```text
samples/*.ps
  → injector.py 注入
  → Ghostscript 產生基準圖、浮水印圖及 zoom 圖
  → /var/www/html/dryrun/YYYYMMDD_HHMMSS/
```

專案最高規範見 [`COPILOT_GUIDE.md`](./COPILOT_GUIDE.md)，浮水印及輸出設定見 [`config/watermark.json`](./config/watermark.json)。

## 2. 已完成的模組及功能

| 模組或功能 | 狀態 | 驗證情況 |
|---|---|---|
| `src/ps_inspect.py` | 已建立，分析 PJL、DSC、色彩算子及頁尾結構 | 階段一對現有樣本產生結構報告；其 `LH` 別名判讀仍需改善，見已知問題 |
| `src/dryrun.py` | 已建立基準圖及浮水印圖 Dry-Run | 最近一次 10/10 現有樣本轉圖成功 |
| `src/wm_config.py` | 已建立設定載入與驗證 | 單元測試通過 |
| `src/timefmt.py` | 已建立 timezone-aware 日期時間格式化 | 單元測試通過 |
| `src/wm_ps.py` | 已建立純黑網點浮水印；圓點改用緊湊 PostScript 迴圈 | 測試通過；完整 10 份樣本曾成功轉圖 |
| `src/injector.py` | 已建立每頁注入及頁尾 `LH` 別名偵測 | 單元測試及 10 份樣本注入檢查通過 |
| `src/metadata.py` | 已建立 PJL / DSC 候選 metadata 擷取 | 7 項 metadata 測試通過 |
| `src/dev_timing.py` | 已建立開發用 JSONL 計時紀錄 | 2 項計時測試通過 |
| 開發計時 Log | `logs/dryrun_timing.jsonl`，append-only，以 `run_id` 區分執行 | 最新 Dry-Run 有 102 筆紀錄，10/10 job 均有開始與完成事件 |
| 單元測試 | `tests/test_phase2.py`、`tests/test_metadata.py`、`tests/test_dev_timing.py` | 最近一次共 20 項測試通過 |

## 3. 目前開發中的模組與進度

### 階段四：metadata 與 CUPS 整合（部分完成）

- 使用者指定將 `JobAcct1` 作為 username 候選、`JobAcct2/3` 作為 computer name 候選。
- `metadata.py` 已依此規則實作：
  - username：`JobAcct1` → `%%For` → 設定預設值。
  - computer name：`JobAcct2/3`；若兩者不同則回報 warning 並使用預設值。
- 目前 10 份樣本皆解析出 `royhu`、`LABR01`。
- **尚未驗證**不同 Windows 使用者或不同電腦送印時，欄位是否會隨身分變化。
- 尚未建立 `src/wmfilter`，也未將 `metadata.py` 接入實際列印流程。

### 開發計時紀錄

最新測試執行：

- Run ID：`20261217_093313`
- 輸出目錄：`/var/www/html/dryrun/20261217_093313/`
- 預覽網址：http://localhost:8080/dryrun/20261217_093313/
- 10 個樣本均成功，整批耗時約 2660.091 秒（44 分 20 秒）。
- 每個 job 及其注入、基準轉圖、浮水印轉圖、zoom 轉圖耗時都記錄於 [`logs/dryrun_timing.jsonl`](./logs/dryrun_timing.jsonl)。

## 4. 尚未完成的工作

1. **CUPS filter 尚未實作或註冊**；尚未確認 CUPS 版本、實際 filter chain、PPD 支援情況。
2. 尚未在實際 Windows 測試工作中交叉驗證 `JobAcct1/2/3` 的語意。
3. 尚未確認實際 filter 執行環境取得的 argv、IPP 屬性、環境變數與時區。
4. `samples/` 不足 24 份：
   - 符合規格命名的樣本共 8 份。
   - 規格要求的 24 份中缺少 16 份。
   - 另有 `png_color.ps`（不在原定來源清單）及 `text.ps`（缺少色彩模式後綴）。
5. 浮水印位置、內容可讀性、網點視覺效果及 PowerPoint 座標正確性仍待使用者驗收。
6. 尚未測試 `on_error: reject` 與 `passthrough` 在正式 CUPS filter 中的行為。
7. 尚未對實體印表機進行驗收；此項須由使用者主導。

## 5. 重要技術決策與設計限制

- 浮水印必須位於每頁內容之後、輸出頁面之前；目前樣本常用 `/LH/showpage` 別名。
- PS 以 bytes 處理，樣本唯讀；注入以外資料應保持原樣。
- 浮水印使用 `gsave/grestore` 隔離狀態、字形 clip 與純黑圓點網格。
- 禁止 `setscreen`、`sethalftone` 等全域 halftone 修改，也禁止改寫 `showpage` 或使用 `/EndPage` hook。
- 網點迴圈精簡後，單頁浮水印片段由約 29.5 MB 降至約 11 KB；但圓點繪製量沒有降低，Ghostscript 轉圖仍耗時。
- `src/chatgpt/ps_watermark_chatgpt` 可參考其對 PowerPoint `mysetup concat` 座標轉換的觀察，但不應直接複製其固定 `300 420` 座標、`setscreen`、文字模式讀檔或注入位置。既有程式註解與實際插入點曾不一致。
- 每次 Dry-Run 必須使用新的時間資料夾，不覆蓋或刪除舊結果。

## 6. 安全性要求

- 開發與測試不得對實體 HP 印表機送出工作；只使用 `samples/*.ps`、Ghostscript 和 `file:///dev/null` 或專用測試 Queue。
- 不得未經同意使用 `sudo`、修改 `/etc/cups`、`/usr/lib/cups` 或系統服務。
- `samples/` 是唯讀基準，不得修改、移動或刪除。
- 只讀寫專案目錄與設定的 `output.web_root`。
- Filter 核心只使用 Python 標準函式庫；Ghostscript 僅作為 Dry-Run 外部工具。
- 真正記錄 CUPS argv、環境變數或工作 metadata 時，須避免把敏感值直接寫入 Log。

## 7. 已知問題與待確認項目

- [`reports/stage1_structure.md`](./reports/stage1_structure.md) 的初期結構分析曾漏判以 `LH` 表示的頁面輸出；雖然 injector 後續已修正並驗證樣本每頁注入一次，結構報告本身未必反映這項修正。
- PowerPoint 的 `%%BeginPageSetup` 內有 `mysetup concat`。目前樣本可由 Ghostscript 成功轉圖，但**成功轉圖不等於座標及實際疊印效果已驗收**。
- `metadata.py` 將 `JobAcct` 欄位視為候選，不代表已證實它們在所有工作中都是使用者名稱與電腦名稱。
- 開發計時 Log 在程序遭到 `SIGKILL` 等強制終止時，可能只有 `job_started` 而沒有 `job_completed`；應以缺少完成事件識別未完成 job。
- `dryrun.py` 的 Pylance 曾回報 `iana` 變數未使用；這是既有警告，不是本次計時模組的診斷。
- [`reports/stage4_report.md`](./reports/stage4_report.md) 記錄 metadata 與計時功能的狀態。

## 8. 下一步開發建議

1. 先檢視本文件與最新 Dry-Run 圖片，確認浮水印及 PowerPoint 位置是否可接受。
2. 使用已知使用者與已知電腦，透過測試 Queue 進行 Windows 送印觀察；逐一比對 `JobAcct1/2/3`、`%%For`、IPP `job-originating-host-name`。
3. 由使用者確認 metadata 來源後，再把 `metadata.py` 接入 filter，保留來源標記、fallback 與警告 Log。
4. 在不修改系統的前提下先確認 CUPS 版本與 filter chain；提出至少兩種註冊方案及其所需 sudo 指令，等使用者核准後再動手。
5. 建立非實體印表機測試 Queue，驗證 filter argv、CUPS Log、時區、兩種錯誤模式及 Dry-Run 輸出。
6. 取得其餘 16 份樣本後，再執行完整 24 份測試。
7. 效能若仍需改善，可評估減少被 clip 掉的圓點繪製量；任何影響網點視覺的修改都應另開 Dry-Run 並請使用者驗收。

## 9. 重要檔案及用途

- [`COPILOT_GUIDE.md`](./COPILOT_GUIDE.md)：專案最高開發規範及階段流程。
- [`config/watermark.json`](./config/watermark.json)：浮水印、時區、網點及輸出設定。
- [`src/ps_inspect.py`](./src/ps_inspect.py)：PS/DSC 結構分析。
- [`src/dryrun.py`](./src/dryrun.py)：基準轉圖、注入後轉圖、預覽頁與開發計時。
- [`src/wm_config.py`](./src/wm_config.py)：設定讀取與驗證。
- [`src/timefmt.py`](./src/timefmt.py)：時間與時區格式化。
- [`src/wm_ps.py`](./src/wm_ps.py)：產生浮水印 PostScript。
- [`src/injector.py`](./src/injector.py)：辨識頁面邊界及注入點。
- [`src/metadata.py`](./src/metadata.py)：PJL / DSC metadata 候選擷取。
- [`src/dev_timing.py`](./src/dev_timing.py)：append-only JSONL 計時紀錄。
- [`src/chatgpt/ps_watermark_chatgpt`](./src/chatgpt/ps_watermark_chatgpt)：舊版參考程式；有不符合現行規範的做法。
- [`samples/`](./samples/)：唯讀原始 PostScript 樣本。
- [`tests/`](./tests/)：單元測試。
- [`reports/`](./reports/)：階段與交接報告。
- [`logs/dryrun_timing.jsonl`](./logs/dryrun_timing.jsonl)：Dry-Run job/phase 計時。
- `/var/www/html/dryrun/`：Dry-Run Web 預覽輸出根目錄。

## 10. 接手開發的環境設定

目前環境紀錄：

- Linux；Python `3.13.5`（專案最低要求 Python 3.9）。
- Ghostscript `10.05.1`。
- 系統時區 `Asia/Taipei`，tzdata 可用。
- nginx `1.26.3`；目前預覽 URL 使用 `http://localhost:8080/dryrun/`。
- `/var/www/html/dryrun` 已存在且當前開發帳號可寫。
- 使用標準函式庫，不需建立 venv 或安裝 Python 套件。
- **CUPS 版本、實際測試 Queue 設定與 filter chain 尚未在此開發紀錄中確認。**
- 目前工作目錄未偵測到 Git repository；換機時請確認完整複製專案、設定、報告與必要的 Log，不要假設可從 Git 還原。

常用驗證命令：

```bash
python3 -m unittest -v tests/test_dev_timing.py tests/test_metadata.py tests/test_phase2.py
python3 -m py_compile src/*.py tests/*.py
python3 src/ps_inspect.py
python3 src/dryrun.py
```
