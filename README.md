# 台指期（TXF）5-Agent SMC 自動化分析儀表板

> **自動排程（台灣時間 UTC+8｜離峰防塞車＋雙保險防漏跑）**
> - **週一～週五 05:17（備援 06:43）**：Daily Mode（`Agent 1 [日/週/4H] → Regime Router → Agent 4 → Agent 5`，沿用本週鎖定 SOP）
> - **每週六 05:23（備援 06:47）**：Weekly Calibration Mode（`Agent 1 + Agent 2 [@LunTrading & @InnerCircleTrader] → Agent 3 7年回測 → Regime Router → Agent 4 → Agent 5`）

## 🧭 今日盤勢狀態路由器（Regime Router）

| 維度 / 路由決策 | 今日即時判定 |
|---|---|
| **今日盤勢分類** | **`R4_BEAR_DEFENSIVE_OOD`** — **週空頭＋極端高波動／深折價（最高警戒防守態）** |
| **四維體檢指標** | 方向：`週空頭 (BEAR)` ｜ 波動：`極端高波動 OOD (4.38%, 第 97.5 百分位)` ｜ 位階：`深度折價區 (W_pos=0.312)` ｜ 效率：`箱型震盪 (ER_20=0.123 < 0.25)` |
| **今日期望值首選策略** | **Daily S3 (多日 CISD) 優先 ＞ 嚴格空間鎖定之 Daily S2（4H 僅觀察）** |
| **建議策略權重配比** | `S3 CISD [0.50R] ｜ S2 TurtleSoup [0.25R] ｜ M1_4H [0.00R 僅觀察]` |
| **單筆總風險上限** | **`≤ 0.50%（保守 0.25%）`** |
| **7 年量化路由依據** | 2022 熊市與 2026 高波動年 S3 (-0.84R / +4.17R) 皆大幅擊敗 S2 (-2.94R / -3.00R)；且 S2 於深折價區放空歷史淨虧 (-0.08R)、M1_4H 全期空單淨虧 (-0.45R)、ATR% ≥ 4.0% 屬 100% 樣本外極端波動。強制降倉至 ≤ 0.50%，優先等待反彈至溢價區並由 S3 多日實體 CISD 確認，4H 僅作結構微調觀察不單獨空。 |

---

## 最新裁判摘要（更新於 `2027-01-01 09:56 UTC+8`）

| 項目 | 數值 / 結論 |
|---|---|
| **執行模式** | 每日盤前模式（輕量版：Agent 1 [日/週/4H] → Agent 4 → Agent 5，沿用本週鎖定 SOP） |
| **⚖️ 裁判最終裁決（Agent 5）** | **觀望**（信心度：`92%`） |
| **週 K 大方向（`2026-12-25`）** | **`BEARISH`**（`W_pos = 0.3116`） |
| **最後完整日收盤（`2026-12-31`）** | **`38,875`**（`ATR_14 = 1,702.6` / `ATR% = 4.38%`） |
| **關鍵流動性池** | `PWH 40,074` ／ `PWL 37,272` ／ `20D 34,815–42,587` |
| **本週勝出主力 SOP（日/週）** | `S2_ICT_TurtleSoup_Sweep`（主）＋ `S3_TTrades_WeeklyDaily_CISD`（次） |
| **4H 輔助模組（`M1_4H 3.0R`）** | `NO_ACTIVE_4H_SETUP`（週空頭僅供觀察，不單獨配置 4H 空單）（最新 4H：`2027-01-01 03:00` 收 `38,339`） |
| **完整裁判報告** | 👉 **[閱讀最新完整報告 (`reports/LATEST_REPORT.md`)](reports/LATEST_REPORT.md)** |

---

## 最新日 K / 週 K / 4H 圖表

### 日 K（含成交量、Stoch、MACD、SMC 區域）
![TXF Daily K](charts/txf_daily.png)

### 週 K（含成交量、Stoch、MACD、週線 FVG）
![TXF Weekly K](charts/txf_weekly.png)

### 4 小時 K（`M1_4H` 輔助觀察模組＋4H OB/FVG）
![TXF 4H K](charts/txf_4h.png)

### 7 年 Python 量化回測績效曲線
![Backtest Equity Curves](charts/backtest_equity_curves.png)

### 7 年多週期實測對比（日 K 主力 vs 4H / 1H / 15m）
![MTF Comparison](charts/mtf_comparison_equity_curves.png)

---

## 歷史歸檔報告

### 每日盤前報告（週一～週五 06:00）
- [2027-01-01](reports/daily/2027-01-01.md)
- [2026-12-31](reports/daily/2026-12-31.md)
- [2026-12-30](reports/daily/2026-12-30.md)
- [2026-12-29](reports/daily/2026-12-29.md)
- [2026-12-28](reports/daily/2026-12-28.md)
- [2026-12-27](reports/daily/2026-12-27.md)
- [2026-12-26](reports/daily/2026-12-26.md)

### 每週策略校準報告（週六 06:00）
- [2026-12-26](reports/weekly/2026-12-26.md)

### 深度量化專題報告
- [Agent 2 `@LunTrading` & `@InnerCircleTrader` 多週期研究](reports/agent2_lun_ict_mtf_research.md)
- [Agent 3 7 年日 K vs 4H/1H/15m 量化回測報告](reports/agent3_mtf_backtest_report.md)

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
