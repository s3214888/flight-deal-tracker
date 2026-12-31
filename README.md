# ✈️ 清艙機票雷達 (Flight Deal Tracker)

每日自動於 Windows 桌上型電腦透過原生 UI Automation 讀取已開啟的 LINE 社群清艙機票文字貼文，解析為結構化 SQLite 資料庫，並同步產出靜態報表部署至 **GitHub Pages**，隨時查詢最新促銷、各航線歷史價格趨勢，以及「越接近出發日是否降價與降價幅度」分析。

## 追蹤社群
1. `台灣の日韓清艙機票`
2. `馬上飛 高雄+台中出發清艙機票`

## 核心功能
- **零侵入安全抓取**：直接透過 Windows `UIAutomationClient` 讀取 LINE 桌面版聊天視窗（不逆向私有協定、不模擬複製、不動剪貼簿）。
- **安全歷史回抓**：支援溫和向上捲動回溯過去數週歷史貼文，完成後自動捲回底部並還原滑鼠游標。
- **三類商品自動分流**：自動區分 `純機票`、`機+酒` 與 `團體現金一口價`，避免跟團高價汙染機票趨勢線。
- **距出發日降價分析**：
  - 同航線・同出發日「跨日實際降價追蹤榜」與逐次報價軌跡圖
  - 同航線標準化價格指數（消除沖繩 vs 北海道航線價差干擾，看 D-3 / D-7 / D-14 / D-30 的真實折價幅度）
- **雙模式 Web 報表**：
  - **GitHub Pages 雲端報表**：手機電腦隨時免開機查閱，每日 `00:00` 自動 `git push` 更新。
  - **本機即時控制台**：執行 `scripts\start_web.bat` 開啟 `http://127.0.0.1:8765`，支援一鍵立即抓取、安全歷史回抓與手動同步 GitHub。

## 常用指令
```powershell
# 執行每日完整流程（抓取最新 -> 匯出 JSON -> 推送 GitHub）
python run_daily.py

# 執行安全歷史回抓（例：回溯過去 30 天，最多 18 輪捲動，並同步 GitHub）
python run_daily.py --mode backfill --target-days 30 --max-rounds 18

# 啟動本機 Web 控制台
python app.py

# 註冊每日 00:00 Windows 工作排程器
powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1
```
