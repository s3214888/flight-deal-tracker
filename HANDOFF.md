# HANDOFF — 即時交接檔 (`flight-deal-tracker`)

- **最後更新時間**：2026-12-31 15:15
- **當前階段**：Phase 1～4 全部完成並已部署上線（含 PWA App 安裝、明亮／深色雙主題、AES-256-GCM 親友通行碼加密保護）
- **GitHub Repository**：`https://github.com/s3214888/flight-deal-tracker`
- **GitHub Pages 線上報表**：`https://s3214888.github.io/flight-deal-tracker/`
- **已完成事項**：
  - 建置 Windows UIA 抓取與安全歷史回抓引擎 (`uia_reader.ps1` + `collector.py`)，零滑鼠點擊即可抓取每日最新訊息，安全回抓模式會溫和捲動並自動捲回底部、還原游標。
  - 完成雙社群專用清艙解析引擎 (`parser.py`)，支援純機票／機+酒／團體一口價三類分流與加價區塊 (`再+1500`) 正確加總；以 216 篇真實歷史貼文驗證達 **216/216 (100.0%) 解析成功、0 待檢視**，共產出 **654 筆紀錄（其中 566 筆純機票）**。
  - 建置 SQLite 資料庫 (`data/deals.db`) 與確定性降價分析引擎 (`db.py`)，包含「同航線・同出發日實際降價追蹤榜（95 組）」與「同航線標準化距出發日價格指數」。
  - 建置雙模式 Web 儀表板 (`docs/` + `app.py`)：支援 GitHub Pages 雲端查閱與本機 `http://127.0.0.1:8765` 即時抓取／回抓／推送控制。
  - 已推送至 GitHub 並啟用 GitHub Pages (`/docs`)，並註冊 Windows 工作排程器 `FlightDealTracker_DailyCrawl`（每日 `00:00` 自動抓取並推送更新）。
- **已鎖定不可破壞模組**：
  - `uia_reader.ps1`（LINE `LcListView` UIA 讀取與安全回抓）
  - `parser.py`（216 篇實測 100% 通過之雙社群解析器）
  - `db.py`（SQLite Schema 與距出發日標準化降價演算法）
  - `docs/`（GitHub Pages 雙模式前端）
- **營運注意事項**：
  - 每日 `00:00` 排程執行時，需維持桌機開機、已登入且未鎖屏，並保持「台灣の日韓清艙機票」與「馬上飛 高雄+台中出發清艙機票」兩個獨立聊天視窗開啟。
