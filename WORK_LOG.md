# WORK_LOG — 任務執行與決策日誌 (`flight-deal-tracker`)

### [2026-12-31 08:38] 專案初始化與需求定案
- **操作目標**：建立 `flight-deal-tracker` 專案目錄與基礎規範檔（`SOP.md`、`HANDOFF.md`、`WORK_LOG.md`）。
- **依據與輸入**：使用者確認 LINE Windows 桌面版環境、兩大目標社群（`馬上飛 高雄+台中出發清艙機票`、`台灣の日韓清艙機票`）、不限單一小編（只要發清艙機票文都收）、每日 00:00 抓取、需安全回抓歷史訊息並分析「越接近出發日是否降價及降幅」，並要求將 Web 部署至 GitHub。
- **關鍵決策與核實結果**：
  - 採用 Windows 原生 UI Automation (`UIAutomationClient`) 讀取 `LcListView`，零私有 API 風險。
  - 採用 SQLite 單檔資料庫＋100% 本機確定性規則解析器＋FastAPI/ECharts 雙模式 Web（GitHub Pages 雲端靜態＋本機即時控制台）。
- **產出與異動檔案**：`SOP.md`、`HANDOFF.md`、`WORK_LOG.md`
- **狀態與確認點**：已完成初始化。

### [2026-12-31 08:48] 完成 Phase 1～4 建置、安全歷史回抓、解析優化、GitHub Pages 部署與排程註冊
- **操作目標**：完成全套抓取、解析、降價分析、Web 報表、GitHub Pages 上線與每日 00:00 Windows 排程設定。
- **依據與輸入**：針對兩大社群實測安全歷史回抓（涵蓋 `2026-12-05 ～ 2026-12-30`），並稽核 8 則初始待檢視與 6 則極端票價（`再+1500` 加價區塊與 `🔸雙人房` 機酒誤判）。
- **關鍵決策與核實結果**：
  - 修正加價區塊加總、機+酒判定、`1//07` 雙斜線、`早鳥價` 與 `北陸/東北/瀨戶內海` 地區對應後，重新解析 216 篇歷史貼文達 **216/216 (100.0%) 成功、0 待檢視**。
  - 實測 566 筆純機票（$3,500 ～ $29,500）、95 組同航線同出發日跨日追蹤：**48.4% 班次隨出發逼近降價，降價班次平均降幅 -15.7%（平均省 NT$2,394，中位數 -14.0%，最大單班降幅 -40.2% / NT$9,501）**。
  - 同航線標準化指數（排除航線價差）：31-60天 `116.1%` → 22-30天 `104.5%` → 15-21天 `97.6%` → 8-14天 `93.3%` → 4-7天 `85.0%` → 0-3天 `84.9%`。
  - `.gitignore` 錨定 `/data/` 與 `/logs/`，確保本機 SQLite 與原始日誌不上傳 GitHub，僅推送乾淨的 `docs/data/dashboard.json`。
  - FastAPI 端點煙霧測試（`/api/status`、`/api/dashboard`、`/`、`/app.js`）全數 `200 OK`。
  - GitHub Pages 啟用完成：`https://s3214888.github.io/flight-deal-tracker/`（`main` / `/docs`，HTTPS 強制開啟）。
  - Windows 工作排程器 `FlightDealTracker_DailyCrawl` 註冊完成（`State: Ready`，每日 `00:00` 執行 `run_daily.py` 自動抓取並 `git push`）。
- **產出與異動檔案**：
  - `config.py`, `db.py`, `parser.py`, `uia_reader.ps1`, `collector.py`, `exporter.py`, `run_daily.py`, `app.py`
  - `docs/index.html`, `docs/styles.css`, `docs/app.js`, `docs/data/dashboard.json`
  - `scripts/register_task.ps1`, `scripts/start_web.bat`, `tests/test_parser.py`, `README.md`, `.gitignore`
- **狀態與確認點**：全數完成並通過實測驗證。

### [2026-12-31 14:42] 新增完整 PWA 支援（支援 Android Chrome / iOS 安裝為獨立 App）與手機版面微調
- **操作目標**：修正 Android Chrome 顯示「無法安裝這個應用程式」問題，補齊標準 PWA Manifest、Service Worker 與高解析 PNG 圖示，並優化手機表格排版。
- **依據與輸入**：使用者回報手機 Chrome「安裝並建立捷徑」顯示無法安裝。
- **關鍵決策與核實結果**：
  - 產製 4 組清晰 PNG App 圖示（`icon-192.png`、`icon-512.png`、`icon-maskable-512.png`、`apple-touch-icon.png`）並目視確認品質。
  - 新增 `docs/manifest.webmanifest`（`display: standalone`、`start_url: ./`、分開宣告 `any` 與 `maskable` 圖示）與 `docs/sw.js`（Network-First 確保每日更新的 `dashboard.json` 不被舊快取卡住）。
  - 於 `docs/index.html` 與 `docs/app.js` 註冊 Service Worker 並加入 `beforeinstallprompt` 自動顯示「📲 安裝成 App」按鈕；於 `docs/styles.css` 修正手機表格欄位不換行錯亂問題。
- **產出與異動檔案**：
  - `docs/manifest.webmanifest`、`docs/sw.js`、`docs/icons/*.png`
  - `docs/index.html`、`docs/app.js`、`docs/styles.css`
- **狀態與確認點**：推送 GitHub Pages 並確認建置完成。

### [2026-12-31 15:05] 新增「☀️ 明亮 / 🌙 深色」雙主題切換與 ECharts 動態配色
- **操作目標**：提供更清爽明亮的日間 UI（預設開啟），並讓使用者一鍵切換明亮／深色介面並記住偏好。
- **依據與輸入**：使用者要求新增較明亮的 UI 介面並支援自行切換。
- **關鍵決策與核實結果**：
  - 於 `docs/styles.css` 以 CSS 變數完整實作 `[data-theme="light"]` 與 `[data-theme="dark"]` 雙主題（含卡片陰影、高對比深藍字色、明亮薄荷綠票價與結論卡）。
  - 於 `docs/app.js` 實作 `getChartPalette()` 與 `applyTheme()`，切換主題時即時重繪所有 ECharts 座標軸、網格與 Tooltip 配色，並同步更新 `<meta name="theme-color">` 與 `localStorage`。
  - 升級 `docs/sw.js` 快取版本至 `v2`，確保已安裝之 PWA 立刻更新至明亮雙主題版。
- **產出與異動檔案**：`docs/index.html`、`docs/styles.css`、`docs/app.js`、`docs/sw.js`
- **狀態與確認點**：推送 GitHub Pages 並驗證完成。

### [2026-12-31 15:15] 啟用 AES-256-GCM 靜態資料加密與親友通行碼登入牆
- **操作目標**：在 GitHub Pages 雲端報表加入親友通行碼保護，並將公開儲存庫上的報表資料全面加密，防止陌生人直接讀取原始 JSON。
- **依據與輸入**：使用者指定通行碼並同意導入靜態加密保護（通行碼僅存於本機 `.env`，嚴禁入版控）。
- **關鍵決策與核實結果**：
  - 於 `exporter.py` 採用 `PBKDF2-HMAC-SHA256 (120,000 iterations) + AES-256-GCM` 加密產出 `docs/data/dashboard.enc.json`，自動移除明文 `docs/data/dashboard.json` 並列入 `.gitignore`。
  - 於 `docs/app.js` 使用瀏覽器原生 `Web Crypto API` 解密；已以 Python ↔ Node.js WebCrypto 實測確認錯誤密碼無法解密、正確密碼可完整還原 654 筆紀錄。
  - 本機 `http://127.0.0.1:8765` 維持免登入直連；GitHub Pages 端需輸入通行碼（支援「記住此裝置」與右上角「🔒 登出」）。
  - 升級 `docs/sw.js` 快取版本至 `v3`；並以全新單一初始提交重建 `main` 分支，徹底清除早期提交紀錄中的明文 `dashboard.json`。
- **產出與異動檔案**：
  - `.env`（本機不入版控）、`.gitignore`、`config.py`、`exporter.py`
  - `docs/index.html`、`docs/styles.css`、`docs/app.js`、`docs/sw.js`、`docs/data/dashboard.enc.json`
- **狀態與確認點**：加密互通實測通過，推送 GitHub Pages 完成。
