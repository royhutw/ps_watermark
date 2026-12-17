# CUPS PostScript 半色調浮水印（最上層疊印）— 開發規範（給 GitHub Copilot）

> 本檔是專案的最高準則。開始任何工作前，請完整閱讀本檔與 `config/watermark.json`。
> 與使用者當下的口頭指示衝突時，以使用者指示為準，但必須先回報衝突點。

---

## 0. 專案目標

在 Linux CUPS 上開發一支 **Python CUPS filter**。Windows 電腦透過這台 CUPS 列印（Windows 驅動程式選項 `PostScript Passthrough: Disable`）時，filter 會把以下資訊以**半色調網點浮水印**疊印在每一頁內容的**最上層**：

- 列印當下的日期時間（**須顯示時區名**，見 3.9）
- `ComputerName\UserID`

最終輸出送往網路上的 HP PostScript 印表機。

浮水印樣式（旋轉角度、置中或貼滿整頁、字型大小、深淺度、網點參數）全部由 `config/watermark.json` 控制，**不得寫死在程式裡**。

### 範本涵蓋範圍

來源（8 種）：AutoCAD、PDF、Word、Excel、PowerPoint、Text、HTML（瀏覽器）、JPEG
色彩模式（3 種）：彩色（color）、灰階（gray）、黑白（mono）
共 24 份，皆為 Windows 驅動程式從 CUPS Queue 端取得的原始 PS 輸出。

命名規範：`samples/<來源>_<色彩模式>.ps`
例：`word_color.ps`、`excel_gray.ps`、`autocad_mono.ps`
來源代號：`autocad` `pdf` `word` `excel` `powerpoint` `text` `html` `jpeg`
色彩代號：`color` `gray` `mono`

---

## 1. 核心工作原則（嚴格遵守）

1. **一次只做一個階段。** 完成該階段的程式、Dry-Run 轉圖與階段報告後**立刻停止**，等使用者看圖驗收。禁止自動進入下一階段，禁止「順便」做後續階段的事。
2. **Dry-Run 輸出規範。** 每次 Dry-Run 必須建立新資料夾 `<web_root>/YYYYMMDD_HHMMSS/`（執行當下的本機時間），**不可覆蓋或刪除任何舊資料夾**。
3. **不使用實體印表機。** 開發與測試期間，禁止對真實 HP 印表機送出任何列印任務。測試只用 `samples/*.ps`、Dry-Run 轉圖、以及 Device URI 為 `file:///dev/null`（或專用測試檔案）的測試 Queue。
4. **範本全覆蓋。** 任何修改都必須對 24 份範本全部重跑，不可只測單一檔案就宣告完成。
5. **疊印在最上層。** 浮水印必須畫在每頁內容全部完成之後、該頁輸出（`showpage`）之前（見 3.1），不得畫在檔案開頭或 Prolog。
6. **範圍限制。** 只能讀寫：專案目錄、`<web_root>`。任何需要 `sudo`、修改 `/etc/cups`、`/usr/lib/cups`、系統服務的動作，一律**先列出完整指令與理由，等使用者同意**後才可執行，且修改前先備份原檔。
7. **不改動 `samples/`。** 範本是唯讀的基準資料，不可修改、移動、刪除。
8. **不確定就回報，不要猜。** 尤其是 PS 結構判讀與 CUPS metadata 來源。找不到預期的結構時，回報並停止，不可自行發明規則。
9. **只用 Python 標準函式庫**（filter 將以 CUPS 的 `lp` 帳號執行，沒有 venv，也不保證能裝套件）。轉圖等開發工具（Ghostscript `gs`）可作為外部指令呼叫，但 filter 的核心注入邏輯不得依賴它。

---

## 2. 專案目錄

```
ps_watermark/
├─ COPILOT_GUIDE.md          本檔
├─ config/
│  └─ watermark.json         浮水印樣式與輸出設定（見附錄 A）
├─ samples/                  Windows 原始 PS 範本（唯讀）
├─ src/
│  ├─ ps_inspect.py          PS 結構分析（階段一）
│  ├─ dryrun.py              PS → 圖檔 轉圖與 Web 目錄輸出
│  ├─ wm_config.py           讀取與驗證 watermark.json
│  ├─ timefmt.py             日期時間與時區名格式化（見 3.9）
│  ├─ wm_ps.py               產生浮水印 PS 片段
│  ├─ injector.py            將片段注入每頁最上層
│  ├─ metadata.py            ComputerName / UserID / 時間擷取（階段四）
│  └─ wmfilter               CUPS filter 進入點（無副檔名，可執行）
├─ tests/                    自動化測試與模擬資料
├─ reports/                  各階段報告（markdown）
└─ logs/                     除錯日誌
```

Web 預覽根目錄：`/var/www/html/dryrun`（以 `watermark.json` 的 `output.web_root` 為準）。

> 前置條件（使用者負責）：該目錄需對開發帳號可寫入，例如
> `sudo mkdir -p /var/www/html/dryrun && sudo chown $USER /var/www/html/dryrun`
> 若階段一遇到權限錯誤，請回報，不要自行 `sudo`。

---

## 3. 技術準則（所有階段都必須遵守）

### 3.1 注入點：每頁輸出（`showpage`）之前

- 浮水印注入在**每一頁**內容全部畫完之後、該頁輸出的 `showpage` 之前，使浮水印蓋在最上層。**不是**檔案開頭的 Prolog，也不是檔案結尾。
- 以每個 `%%Page:` 到下一個 `%%Page:`（或 `%%Trailer`）為一頁範圍。尋找順序：
  1. 頁面範圍內每個**實際執行**的 `showpage`（或 `copypage`）；插在其前面。需排除 `/showpage` 的定義、註解、字串，以及巢狀區段內的出現。一頁內有多次輸出時，每次都注入，並在報告列出。
  2. 找不到時，改插在該頁的 `%%PageTrailer` 之前，標示 WARNING（依 `injection.on_missing_showpage`）。
  3. 仍找不到，或檔案完全沒有 DSC 頁面註解（`%%Page:`），視為錯誤，依 `on_error` 處理（見 3.7）。
- Windows 驅動程式結尾常見 `pagesave restore showpage` 之類的序列。注入點應放在頁面層級的 `restore` **之前**（仍在該頁的 `save` 內）。Copilot 須實測確認 `save/restore` 與 `gsave/grestore` 平衡（Ghostscript 不得出現 `unmatchedmark`、`invalidrestore`、堆疊錯誤），並把結論寫進階段二報告。
- 解析時必須**忽略巢狀內容**：`%%BeginDocument` … `%%EndDocument`（內嵌的 EPS 也可能含 `%%Page:`、`showpage`）、`%%BeginBinary`/`%%EndBinary`、`%%BeginData`/`%%EndData`，以及任何二進位資料區段。
- **禁止**重新定義 `showpage`、設定 `/EndPage` 或其他全域掛鉤來達成注入（可能被驅動程式覆蓋或殘留狀態），一律以文字插入片段。

### 3.2 檔案處理：以位元組處理，保留原樣

- 一律以**二進位（bytes）**讀寫，需要逐行處理時用 `latin-1` 解碼，**禁止** UTF-8 解碼、禁止換行字元轉換（保留 CRLF/LF 原貌）。
- Windows 驅動程式常在 `%!PS-Adobe` 之前放 **PJL 標頭**（`\x1b%-12345X@PJL ...`）與結尾的 UEL。必須原封不動保留。
- 注入以外的位元組，輸出必須與輸入逐位元組相同（測試需涵蓋：移除注入片段後等於原檔）。

### 3.3 浮水印繪製：隔離狀態，不干擾文件

- 浮水印整段包在 `gsave … grestore` 內，不得殘留任何圖形狀態、字型、座標變換、clip。
- 注入點在頁面結尾，文件可能遺留**作用中的 clip path、座標變換、虛線、overprint 等狀態**。浮水印區段開頭必須先重設：`initclip`、座標基準（`initmatrix` 或等價做法）、`[] 0 setdash`、`0 setgray`；Level 2 以上的算子（如 `setoverprint`）需用 `systemdict /name known` 保護。實際的重設清單由 Copilot 於階段二實測決定並記錄。
- 頁面尺寸在 PS 端以 `currentpagedevice /PageSize get` 取得（或讀 DSC `%%PageBoundingBox`），**不得寫死 A4**。`page_size: "auto"` 時以實際頁面為準，取不到才退回 A4（595 × 842 pt）。
- 必須測試**橫向頁面**（Excel、PowerPoint、AutoCAD 常見）與頁面有旋轉/縮放設定的情況。座標基準（是否使用 `initmatrix`）由 Copilot 以實測決定，並寫進階段二報告。
- `tile` 模式的格點範圍要**大於頁面**（旋轉後四角仍要被覆蓋）。

### 3.4 半色調網點：自行繪製，禁止動全域 screen

- **禁止**使用 `setscreen`、`sethalftone`、`setcolorscreen`、`setuserparams` 等會改變 RIP 全域狀態的算子。即使包在 `gsave/grestore`，部分 RIP 仍會殘留狀態。
- 作法：先用字形建立 clip 區域（`newpath … moveto (文字) true charpath clip`），再在 clip 內以**旋轉的點陣格點迴圈**畫實心圓點（`arc fill`）。這是 PostScript Level 1 相容、Ghostscript 與 HP 印表機結果一致的做法。`PatternType 1` 僅作為備選，需先經使用者同意。
- 網點幾何：
  - 網距（pt）= `72 / frequency_lpi`
  - 面積覆蓋率 ≈ `strength`；圓點半徑 `r = 網距 × sqrt(strength / π)`
  - `strength` 需限制在 0.0 ~ 0.75（圓點相接上限約 0.785），超出須 clamp 並記錄 WARNING
- **所有色彩模式一律使用純黑圓點**（`0 setgray`），深淺只靠點徑控制，不使用灰階值。原因：Monochrome 輸出為 1-bit，淺灰會被閾值化成實心黑或消失。`watermark.json` 的 `dot_gray` 預設 0，除非使用者要求，不要改。

### 3.5 PS 字串跳脫（特別注意 `\`）

`ComputerName\UserID` 含**反斜線**，插入 PS 字串前必須跳脫 `\`、`(`、`)`，並處理換行與控制字元。需有單元測試涵蓋：`PC-01\john`、`DOMAIN\user(1)`、含括號與反斜線的怪名稱。

### 3.6 非 ASCII 字元

預設字型為 `Helvetica-Bold`，沒有中文字形。文字中的非 ASCII 字元依 `non_ascii_fallback`（預設 `_`）替換，並在日誌記錄原字串與替換後字串。程式需預留「中文字型」擴充點（字型名稱與編碼可由設定檔指定），但本專案目前階段**不實作**中文字型。

### 3.6.1 色彩空間

浮水印只使用 `setgray`。不得因為文件使用 RGB/CMYK 而切換色彩空間設定；注入片段結束後色彩空間必須與注入前一致（由 `gsave/grestore` 保證）。

### 3.7 錯誤處理（filter 不可讓列印工作無聲消失）

`watermark.json` 的 `on_error`：

- `"passthrough"`（預設）：注入失敗時原樣輸出原始 PS，並在日誌寫 `ERROR:`
- `"reject"`：注入失敗時以非零狀態結束，讓 CUPS 將工作標記為失敗

兩種模式都必須有清楚的日誌。

### 3.8 已知限制與使用者決策點（最上層疊印）

- 浮水印蓋在最上層，**不會被文件的白底或填色遮蔽**，但會壓在文字、線條與影像上，影響可讀性。這是「最上層」的本質取捨。
- PostScript 沒有真正的透明度，網點是實心黑點。因此**「文件內容仍清楚可讀」是主要驗收項目**，只能靠 `strength`（點徑）、`frequency_lpi`、`font_size`、`tile` 間距調整。
- Monochrome：黑點壓在黑字上看不出來，壓在白底上才可見。密集文字（Word、Text）與細線（AutoCAD、Excel）需特別檢查。
- 若調整參數仍無法兼顧可讀性與浮水印辨識度，Copilot 回報並提出選項（例如降低 `strength` 並加大間距），**由使用者決定**，不可自行更改版面模式或注入位置。
- 殘留風險：注入點之後仍有內容被畫出（例如 `showpage` 之後才繪圖）。階段二報告須以實測確認各範本沒有這種情形。

### 3.9 日期時間與時區名

- 浮水印的日期時間**必須顯示時區名**。文字模板用 `{timezone}` 佔位符，預設模板為 `{timestamp} {timezone}  {computer_name}\\{user_id}`，輸出例：`2026-12-14 09:30:00 CST  PC-01\john`。
- `timestamp_format` 只負責日期時間本體，不要放 `%Z`；若使用者放了，載入設定時給 WARNING（避免時區重複顯示）。
- 時間一律用 **timezone-aware** 的 `datetime.now(tz)` 產生，禁止 naive datetime，避免日光節約時間期間顯示錯誤。
- `timezone.source`：
  - `system`：使用 filter 執行環境的本機時區。以 `zoneinfo` 取得；IANA 名稱取自 `/etc/timezone` 或 `/etc/localtime` 符號連結目標，取不到時退回縮寫。
  - `fixed`：使用 `timezone.name` 指定的 IANA 名稱（例如 `Asia/Taipei`）。
- `timezone.display`：
  - `abbrev` → `CST`、`JST` 等標準時間縮寫（**預設**；日期時間緊接著顯示，使用者決定接受縮寫的歧義）
  - `iana` → `Asia/Taipei`
  - `offset` → `UTC+08:00`
  - `abbrev_offset` → `CST UTC+08:00`
  - 縮寫取自 tzdata（Python `%Z`）。部分時區的 tzdata 沒有字母縮寫而是數字（例如 `+04`），此時自動改用 `UTC+04:00` 格式並寫 `INFO:` 日誌，不可輸出空白或奇怪字串。
- 顯示字串必須為 **ASCII**（受 3.6 字型限制），不使用「台北標準時間」之類的中文時區名。
- 這是 **CUPS 伺服器端**的時間與時區，不是 Windows 客戶端的時區（除非使用者另行要求）。
- CUPS filter 的執行環境（沙箱、環境變數）可能沒有 `TZ`，與登入 shell 不同。階段四必須在**實際 filter 內**驗證時區結果；`system` 不可靠時，建議使用者改用 `fixed`。
- `zoneinfo` 需要 Python ≥ 3.9 與系統 tzdata。缺少時 fallback 到縮寫/UTC 偏移並寫 `WARNING:`，**不可讓 filter 失敗**。

---

## 4. CUPS 整合準則（階段四適用）

### 4.1 角色：Filter，不是 Backend

Python 程式實作為 **CUPS filter**。Backend 只負責傳輸（socket/ipp），不處理內容。請不要把浮水印邏輯寫成 backend。

### 4.2 Filter 介面

- 命令列：`argv[1]` job-id、`argv[2]` user、`argv[3]` title、`argv[4]` copies、`argv[5]` options、`argv[6]` 檔名（省略時從 `stdin` 讀）
- 輸出：結果寫到 `stdout`
- 日誌：寫到 `stderr`，並使用 CUPS 前綴 `DEBUG:` `INFO:` `WARNING:` `ERROR:`（會出現在 CUPS `error_log`）
- 成功回傳 0，失敗回傳非 0
- Filter 以 `lp` 帳號執行，權限有限；除 Dry-Run 外不可寫入 Web 目錄以外的專案外路徑

### 4.2.1 Filter 在處理鏈中的位置（需使用者核准）

Windows 在 `Passthrough: Disable` 下送來的格式通常是 `application/postscript`，CUPS 會經 `pstops` 轉成 `application/vnd.cups-postscript`。Copilot 必須先實測目前 CUPS 版本實際的 filter 鏈（`cupsfilter -m`、`error_log` 的 filter 清單），再提出至少兩種註冊方案（例如：放在 `pstops` 之後的自訂 MIME 轉換 / 以 PPD `*cupsFilter2` 掛接），列出優缺點與需要的 `sudo` 指令，**等使用者核准後才實作**。同時回報 CUPS 版本與是否有 PPD 支援的相容性問題。

### 4.3 ComputerName 與 UserID：不保證拿得到，需實測

- `UserID`：先用 `argv[2]`。
- `ComputerName`：不保證存在。候選來源（Copilot 必須以**真實 Windows 送印的工作**實測，把每個來源實際拿到的值寫入報告）：
  1. IPP 工作屬性 `job-originating-host-name`（以 `argv[1]` 的 job-id 透過 IPP `Get-Job-Attributes` 查詢，例如 `ipptool`）
  2. PS 檔頭 DSC 註解 `%%For:`、`%%Title:`（Windows 驅動程式常寫入使用者資訊，可作備援）
  3. 若經 Samba 送印，可評估 Samba 的 `print command` 是否能帶出客戶端名稱（需實測）
  4. 全部取不到時，使用 `watermark.json` 的 `defaults.computer_name` / `defaults.user_id`
- 階段四第一步是**只觀察不修改**：把 `argv`、環境變數（遮蔽敏感值）、IPP 屬性、PS 檔頭前 100 行 dump 到 `logs/`，交給使用者確認，之後才實作取值邏輯。
- 時間戳記：預設使用 filter 執行當下時間，格式依 `timestamp_format`，並依 3.9 附上時區名。

### 4.4 Dry-Run 開關

Filter 支援 Dry-Run 模式（環境變數 `WM_DRYRUN=1` 或設定檔旗標）：除了正常輸出外，額外將結果以 Ghostscript 轉圖並存到新的 `<web_root>/YYYYMMDD_HHMMSS/`。需確認 `lp` 帳號對 `web_root` 的寫入權限，缺權限時回報，不要自行 `sudo`。

---

## 5. 轉圖準則（Dry-Run）

- 使用 Ghostscript，例如：
  `gs -dBATCH -dNOPAUSE -dSAFER -sDEVICE=png16m -dTextAlphaBits=4 -dGraphicsAlphaBits=4 -r<dpi> -sOutputFile=<名稱>_%03d.png <輸入.ps>`
- 圖檔命名保留範本識別：`<來源>_<色彩模式>_p<頁碼>.png`
- 網點在 150 dpi 預覽下會糊成一片，因此除了整頁預覽，**每個範本另輸出一張局部放大圖**（例如 600 dpi 裁切浮水印區域，檔名加 `_zoom`），以便檢查網點質感。解析度由 `output.dpi` 與 `output.zoom_dpi` 控制。
- 每個 Dry-Run 資料夾內產生 `index.html`：以表格並列「原始基準圖」與「加浮水印圖」，並列出本次使用的 `watermark.json` 快照（存成同資料夾的 `watermark.used.json`）。
- 轉圖失敗的範本不可靜默略過，必須在報告與 `index.html` 中標示失敗與錯誤訊息。

---

## 6. 階段定義

每階段結束時，一律輸出「階段報告」（格式見第 7 節）並停止。

### 階段一：環境確認、範本結構分析、基準轉圖

**目標**：建立專案骨架與轉圖管線，取得未加浮水印的基準圖，並產出各範本 PS 結構報告。

**任務**：
1. 建立專案目錄；確認 `gs`、`python3` 版本（需 ≥ 3.9）、系統 tzdata、`web_root` 可寫入，並回報系統目前的時區設定（IANA 名稱與縮寫）。缺少者回報，不要自行安裝系統套件。
2. 盤點 `samples/`：確認 24 份是否齊全，缺哪幾份列出來。
3. 撰寫 `src/ps_inspect.py`，對每份範本產出**結構報告** `reports/stage1_structure.md`，欄位至少包含：
   - 檔頭是否有 PJL / UEL；`%!PS-Adobe` 版本；`%%Creator`、`%%For`、`%%Title`
   - 是否有 DSC（`%%Pages`、每頁 `%%Page:`、`%%BeginPageSetup`/`%%EndPageSetup`）；頁數
   - 頁面尺寸與方向（`%%BoundingBox`、`PageSize`、`Orientation`）
   - 色彩算子使用統計：`setgray` / `setrgbcolor` / `setcmykcolor` / `setcolorspace`
   - **頁面結尾結構（供最上層注入）**：每頁 `showpage`/`copypage` 的位置與數量、`showpage` 前是否有 `restore`、頁尾是否可能殘留 clip 或座標變換、`showpage` 是否被重新定義、頁面結束處是否使用 `/EndPage`
   - 是否有 `%%BeginBinary` / `%%BeginData` / 內嵌 EPS / `erasepage`
4. 撰寫 `src/dryrun.py`，將 24 份基準轉圖輸出到新的 `<web_root>/YYYYMMDD_HHMMSS/`，並產生 `index.html`。
5. 完成階段報告並**停止**。

**驗收（使用者）**：瀏覽器可開啟該時間資料夾，24 份基準圖都可正常顯示；結構報告已列出每份範本的頁面結尾（`showpage`）結構。

### 階段二：浮水印引擎（讀設定、半色調、最上層注入）

**目標**：實作浮水印產生與注入，支援 `watermark.json` 全部欄位。此階段使用假資料（`defaults` 與目前時間），**不接 CUPS**。

**任務**：
1. `wm_config.py`：讀取並驗證設定檔（欄位型別、範圍、`strength` clamp、未知欄位警告、`timezone` 設定與 IANA 名稱有效性）。`timefmt.py`：依 3.9 產生含時區名的時間字串。
2. `wm_ps.py`：依 3.3～3.6 產生浮水印 PS 片段，支援 `layout: center | tile`、`angle`、`font_name`、`font_size`、`strength`、`halftone.frequency_lpi`、`halftone.dot_angle`、`tile.spacing_x/spacing_y`。
3. `injector.py`：依 3.1、3.2 注入每頁最上層。
4. `tests/`：至少涵蓋跳脫字元、非 ASCII 替換、無 DSC 檔案、含 `%%BeginDocument` 的檔案、位元組保真（移除注入後等於原檔）、時區格式（四種 `display`、數字縮寫（如 `+04`）的 fallback、`fixed` 與 `system`、有日光節約的時區如 `America/New_York` 在夏/冬令日期、tzdata 缺失的 fallback）。
5. 對 24 份範本全部處理並轉圖到新的時間資料夾，`index.html` 並列基準圖與加浮水印圖。
6. 階段報告需列出：每份範本的處理狀態、使用的注入點、座標基準的實測結論、對文件內容可讀性的影響（逐一列出較嚴重的範本）、`save/restore` 平衡檢查結果、遇到的 PS 算子問題。**停止。**

**驗收（使用者）**：浮水印位於內容最上層、呈網點質感；彩色/灰階/黑白三種模式都清楚且黑白不是實心黑塊；橫向頁面位置正確；文件內容完整可讀。

### 階段三：依驗收結果微調

**目標**：依使用者看圖後的回饋修正，每次迭代都是一個新的 Dry-Run 資料夾。

**任務**：
1. 依使用者指出的問題調整程式或 `watermark.json`（網點太深/太淺、間距過密、某來源內容被浮水印壓得難以閱讀、黑白效果不佳……）。
2. 若參數調整仍無法兼顧可讀性與浮水印辨識度，依 3.8 回報並提出選項，等使用者決定。
3. 每次改動都全量重跑 24 份，報告需說明「本次變更點」與「與上一版 Dry-Run 的差異」。**每次迭代後停止。**

### 階段四：整合 CUPS Filter 與 metadata 擷取

**目標**：把引擎接上 CUPS，並從實際的 Windows 送印取得 ComputerName 與 UserID。

**任務（依序，每個小步驟結束都向使用者回報）**：
1. 只觀察：依 4.3 dump 真實 Windows 工作的 argv、環境變數、IPP 屬性、PS 檔頭，不修改任何東西。**停止，等使用者確認可用的來源。**
2. 依使用者確認的來源實作 `metadata.py`（含 fallback 與日誌）。
3. 依 4.2.1 提出 filter 註冊方案，等使用者核准；核准後實作 `src/wmfilter`，並提供使用者需自行執行的安裝/回復指令清單。
4. 建立測試 Queue（Device URI 不指向實體印表機），以 Windows 測試機或 `lp` 模擬送印；啟用 Dry-Run，驗證時間資料夾自動產生且浮水印文字正確。
5. 階段報告需包含：實際拿到的 metadata 值與來源、`error_log` 摘錄、`on_error` 兩種模式的測試結果、在實際 filter 環境中時區名的顯示結果（`system` 是否可靠）。**停止。**

### 階段五：實體印表機驗收（由使用者主導）

Copilot **只負責**提供驗收檢查清單（建議列印的範本、色彩模式、需要放大檢查的項目、HP 韌體相容性觀察重點），**不得自行對實體印表機送印**。

---

## 7. 階段報告格式（每階段結束必須輸出）

```
## 階段 N 完成報告
- 本次 Dry-Run 目錄：<web_root>/YYYYMMDD_HHMMSS/
- 變更的檔案：（列出）
- 本階段完成事項：（對照任務清單逐項勾選）
- 24 份範本處理狀態：（成功 / 警告 / 失敗，各列出檔名與原因）
- 發現的問題與風險：（尤其是浮水印壓住內容的可讀性、PS 算子、權限、CUPS 行為）
- 需要使用者決策的事項：（列點）
- 已停止，等待驗收。下一階段：<名稱>（尚未開始）
```

同時將報告存成 `reports/stageN_report.md`。

---

## 8. 禁止事項速查

- 不得跨階段開發
- 不得覆蓋/刪除舊的日期時間資料夾
- 不得修改 `samples/`
- 不得對實體 HP 印表機送印
- 不得使用 `setscreen` / `sethalftone` 等全域 screen 算子
- 不得用 UTF-8 解碼 PS 檔、不得改換行字元
- 不得把浮水印寫在 Prolog 或檔案開頭（必須在每頁 `showpage` 之前）
- 不得重新定義 `showpage` 或使用 `/EndPage` 掛鉤
- 不得把 filter 寫成 backend
- 不得在未經同意下使用 `sudo` 或修改 `/etc/cups`
- 不得在找不到 DSC 結構時自行猜測注入位置
- 不得略過失敗的範本而不回報

---

## 附錄 A：`config/watermark.json`

```json
{
  "text_template": "{timestamp} {timezone}  {computer_name}\\{user_id}",
  "timestamp_format": "%Y-%m-%d %H:%M:%S",
  "timezone": {
    "source": "system",
    "name": "",
    "display": "abbrev"
  },
  "defaults": {
    "computer_name": "UNKNOWN-PC",
    "user_id": "unknown"
  },
  "non_ascii_fallback": "_",

  "layout": "tile",
  "angle": -30,
  "font_name": "Helvetica-Bold",
  "font_size": 14,
  "strength": 0.15,
  "dot_gray": 0,
  "page_size": "auto",

  "center": {
    "offset_x": 0,
    "offset_y": 0
  },
  "tile": {
    "spacing_x": 240,
    "spacing_y": 150,
    "offset_x": 0,
    "offset_y": 0
  },

  "halftone": {
    "frequency_lpi": 45,
    "dot_angle": 45,
    "dot_shape": "round"
  },

  "injection": {
    "position": "top",
    "on_missing_showpage": "warn_and_use_page_trailer"
  },
  "on_error": "passthrough",

  "output": {
    "web_root": "/var/www/html/dryrun",
    "image_format": "png",
    "dpi": 150,
    "zoom_dpi": 600
  }
}
```

### 欄位說明

| 欄位 | 說明 |
|---|---|
| `text_template` | 浮水印文字；可用 `{timestamp}` `{timezone}` `{computer_name}` `{user_id}`。JSON 中反斜線要寫成 `\\` |
| `timestamp_format` | Python `strftime` 格式，只含日期時間，不要放 `%Z` |
| `timezone.source` | `system`：用執行環境本機時區；`fixed`：用 `timezone.name` |
| `timezone.name` | `source` 為 `fixed` 時的 IANA 時區名，例如 `Asia/Taipei`；`system` 時留空 |
| `timezone.display` | `abbrev`（`CST`、`JST`，預設）、`iana`（`Asia/Taipei`）、`offset`（`UTC+08:00`）、`abbrev_offset`（`CST UTC+08:00`） |
| `defaults` | 取不到 metadata 時的備用值 |
| `non_ascii_fallback` | 非 ASCII 字元的替代字元 |
| `layout` | `center`：頁面中央一組；`tile`：依 `spacing_x/spacing_y`（pt）循環貼滿整頁 |
| `angle` | 旋轉角度（度）。正值逆時針 |
| `font_name` / `font_size` | PS 內建字型與大小（pt）。目前僅支援 ASCII 字形 |
| `strength` | **0.0 = 最淺（無點），約 0.75 = 最深（圓點相接）**。對應網點面積覆蓋率，超出範圍會 clamp |
| `dot_gray` | 網點顏色灰階值，預設 0（純黑）。黑白模式不可調高 |
| `page_size` | `auto`：取實際頁面尺寸；或 `A4`、`Letter` |
| `center` / `tile` 的 `offset_*` | 位置微調（pt） |
| `halftone.frequency_lpi` | 網點線數；網距 = 72 / lpi（pt） |
| `halftone.dot_angle` | 網點排列角度（度） |
| `halftone.dot_shape` | 目前僅支援 `round` |
| `injection.position` | 目前僅支援 `top`（每頁 `showpage` 之前） |
| `injection.on_missing_showpage` | 找不到頁面結尾 `showpage` 時：`warn_and_use_page_trailer`（改插在 `%%PageTrailer` 之前並警告）或 `error`（依 `on_error` 處理） |
| `on_error` | `passthrough`：失敗時原樣輸出；`reject`：失敗時讓工作失敗 |
| `output.dpi` / `zoom_dpi` | 整頁預覽與局部放大圖的解析度 |

---

## 附錄 B：開工指令（貼給 Copilot）

> 請完整閱讀 `COPILOT_GUIDE.md` 與 `config/watermark.json`。嚴格遵守「一次只做一個階段、完成後輸出階段報告並立刻停止」的規則。現在**只執行階段一**。遇到需要 `sudo` 或不確定的情況，先回報，不要自行處理。
