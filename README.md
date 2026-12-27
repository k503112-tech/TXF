# 台指期（TXF）5-Agent SMC 自動化分析儀表板

> **自動排程（台灣時間 UTC+8）**
> - **週一～週五 06:00**：Daily Mode（`Agent 1 → Agent 4 → Agent 5`，沿用本週鎖定 SOP）
> - **每週六 06:00**：Weekly Calibration Mode（`Agent 1 + Agent 2 → Agent 3 7年回測 → Agent 4 → Agent 5`）

## 最新裁判摘要（更新於 `2026-12-27 20:22 UTC+8`）

| 項目 | 數值 / 結論 |
|---|---|
| **執行模式** | 每日盤前模式（輕量版：Agent 1 → 4 → 5，沿用本週鎖定 SOP） |
| **⚖️ 裁判最終裁決（Agent 5）** | **觀望**（信心度：`88%`） |
| **週 K 大方向（`2026-12-25`）** | **`BEARISH`**（`W_pos = 0.2761`） |
| **最後完整日收盤（`2026-12-24`）** | **`38,287`**（`ATR_14 = 1,854.7` / `ATR% = 4.84%`） |
| **關鍵流動性池** | `PWH 40,074` ／ `PWL 37,272` ／ `20D 34,815–42,587` |
| **本週勝出 SOP** | `S2_ICT_TurtleSoup_Sweep`（主）＋ `S3_TTrades_WeeklyDaily_CISD`（次） |
| **完整裁判報告** | 👉 **[閱讀最新完整報告 (`reports/LATEST_REPORT.md`)](reports/LATEST_REPORT.md)** |

---

## 最新日 K / 週 K 圖表

### 日 K（含成交量、Stoch、MACD、SMC 區域）
![TXF Daily K](charts/txf_daily.png)

### 週 K（含成交量、Stoch、MACD、週線 FVG）
![TXF Weekly K](charts/txf_weekly.png)

### 7 年 Python 量化回測績效曲線
![Backtest Equity Curves](charts/backtest_equity_curves.png)

---

## 歷史歸檔報告

### 每日盤前報告（週一～週五 06:00）
- [2026-12-27](reports/daily/2026-12-27.md)
- [2026-12-26](reports/daily/2026-12-26.md)

### 每週策略校準報告（週六 06:00）
- [2026-12-26](reports/weekly/2026-12-26.md)

---

## GitHub Actions 啟用設定（僅需 1 個 Secret）

1. 在此 Repository 前往 **Settings → Secrets and variables → Actions → New repository secret**。
2. 新增 Secret：
   - Name: `GEMINI_API_KEY`
   - Value: 你的 Google AI Studio Gemini API Key（可於 [aistudio.google.com](https://aistudio.google.com/apikey) 申請）
3. （選填）可在 **Variables** 新增 `GEMINI_MODEL`（預設為 `gemini-3.5-flash-lite`，若遇停用亦會自動容錯切換可用模型）。
4. 前往 **Actions** 分頁啟用 Workflows，即可於 **每週一～週五 06:00** 與 **每週六 06:00（台灣時間）** 自動執行並更新本頁！也可隨時點擊 **Run workflow** 手動觸發測試。

---
*免責聲明：本專案為多 Agent 歷史量化回測與技術結構模擬研究，不構成任何投資建議；期貨交易具高槓桿與隔夜跳空風險，請自行審慎評估。*
