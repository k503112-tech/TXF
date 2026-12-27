# Agent 2 Research Report: `@LunTrading` & `@InnerCircleTrader` (ICT) Multi-Timeframe (4H / 1H / 15m) Strategy Fusion for Taiwan Index Futures (TXF)

**Prepared by:** Agent 2 (SMC Research & MTF Strategy Fusion Analyst)  
**Date:** 2026-12-27  
**Target Market:** Taiwan Index Futures (TXF / 台指期近一, Full Session: Day `08:45–13:45` + Night `15:00–05:00` UTC+8)  
**Baseline to Beat (Strict Weekly Bias, 2020–2026 Daily-Only Net of Costs):**
- **`S2_ICT_TurtleSoup_Sweep` (#1):** `N = 77` | Net WR `45.5%` | Avg R:R `1.82` | `E[R] = +0.277` (`IS +0.386 / OOS +0.166`) | Total `+21.35R` | PF `1.52` | MaxDD `4.21R`
- **`S3_TTrades_WeeklyDaily_CISD` (#2):** `N = 57` | Net WR `52.6%` | Avg R:R `1.32` | `E[R] = +0.191` (`IS +0.180 / OOS +0.201`) | Total `+10.86R` | PF `1.46` | MaxDD `3.14R`
- **Live Regime Context (`2026-12-24` settled):** `TXF ≈ 38,287` | `Daily ATR_14 = 1,854.7 pts` (`4.84%` of price, **98.17th 7-year percentile**) | `W_bias = -1 (BEARISH)` | Round-trip base cost `= 0.00025 × P + 2.0 ≈ 11.57 pts`

---

## 1. Deep-Dive Research: `@LunTrading` (交易倫- AT)

### 1.1 Educator Profile & Verified Public Footprint
- **Channel:** [`@LunTrading` (交易倫- AT)](https://www.youtube.com/@LunTrading) — `32.1K` subscribers, `74` public videos.
- **Identity & Background:** **Allen Thee (Allen / 交易倫)**, Malaysia-based Mandarin Chinese trader and educator (traditional/simplified Chinese content; zero language barrier for Taiwanese traders). Self-reported 15 years of trading experience, 6 years of teaching, FTMO \$400K funded trader, and runner-up in a World Trading Tournament.
- **Paid Community Ecosystem:** Runs [倫- 1% 黑卡俱樂部 / 交易倫交易班 7.0](https://www.skool.com/luntrading/about) on Skool (`678` members, \$698/year; twice-weekly live sessions: Tuesday live trading + Friday trade anatomy). Course evolved from v1.0 through v7.0 (latest focus: **流動性框架 Liquidity Framework + 加倉系統 Pyramiding System**), with a January 2027 expansion into **Claude + TradingView Pine Script AI backtesting**.
- **Independent Reviews Checked:** Taiwanese trading blog GoldenLine FX published two detailed multi-month student reviews ([Feb 2026](https://goldenline-fx.com.tw/study-share/trader-ren-review-malaysia-forex-course/) and [Dec 2026 v7.0 update](https://goldenline-fx.com.tw/study-share/luntrading-course-7-0-update-review/)), noting that Allen's material is pragmatic and execution-focused (naked price action + liquidity + momentum), though sprawling across versions and requiring deliberate integration by the trader.

### 1.2 Verified Core Playlists, Videos & Teaching Architecture

| Video / Series (Verified from `@LunTrading/videos`) | Views / Date | Verified Concepts & Chapter Architecture |
|---|---|---|
| **`《ICT交易完整系列 #1–#9》`** (`#1 PD Array`, `#2 流動性 Liquidity`, `#3 Weekly Market Profile`, `#5 ICT Entry Model`, `#9 日內交易止盈策略`) | 6K–120K views (2025–2026) | Structured Mandarin adaptation of canonical ICT: `#1` institutional PD Arrays (`OB`, `FVG`), `#2` retail stop-loss pools as institutional entry points, `#3` Weekly Market Profile rhythm, `#5` full ICT entry model, `#9` **Standard Deviation (StdDev) projections** for systematic intraday take-profit. |
| **`聰明錢交易完整版｜1只影片讓你摸清市場節奏`** (`xwsyfVf2l0k`, 1h32m) | 78K views (Jul 2026) | Verified chapters: `00:04:21` Market Structure & Order Flow -> `00:31:15` Order Block (including V-reversal candle selection nuances) -> `00:49:17` Chart Traps / Stop Hunts -> `01:06:01` Live Strategy Walkthrough. |
| **`流動性完整版課程`** (`yZoSW3DGRGI`, 35m) | 23K views (Aug 2026) | Verified syllabus: 3 order types in markets, where liquidity hides (PDH/PDL, equal highs/lows), 3 liquidity sweep patterns, FVG & opening Gaps, Orderflow, Liquidity Heatmap. |
| **`日內交易 \| 完整版課程`** (`Nud4I0679YI`, 59m) & **`日內交易框架回測實例教學`** (`yR_Za6GpnkY`, 11m) | 24K & 10K views (Oct–Nov 2026) | **Most revealing MTF workflow on the channel.** Verified chapters: MTF trend & EMA (`EMA50`) -> Support/Resistance POI -> 3 key candlestick patterns -> **Fake Breakout (`假突破：你的單是別人的流動性`) at Pivot & Yesterday's High/Low (`PDH/PDL`)** -> **EMA Compression & Release (`EMA 壓縮與釋放`)** -> **Breakout vs. Breakout-Pullback (`破位交易 vs 破位回調`)** comparing SL width and R:R -> **1H Strong Momentum -> 5m/15m Pullback Execution** -> **Skip mid-range consolidation (`震盪結構中間的單勝率低，跳過`)** -> Same-day risk removal & stall-out management. |
| **`5 分鐘時框交易大趨勢`** (`fLN20X1dP48`) & **`【交易解剖】多時框分析原油 1:60++`** | 144K & 4.5K views (2025–2026) | High-asymmetry top-down MTF alignment: HTF direction + LTF (`5m`/`15m`) sniper pullback entry for compressed stops and outsized R-multiples. |
| **`風險管理完整版｜止損、倉位計算、凱利公式`** (`u0GkjP9PH1k`, 46m) | 12K views (Oct 2026) | Structural SL placement outside liquidity pools, fixed-risk position sizing (tighter SL = larger size for same risk), anti-Martingale stance, **A/B/C setup grading** with fractional Kelly sizing. |
| **`適合新手的交易策略｜倫敦破位交易`** & **`如何有效判斷突破/假突破`** | 7.7K & 6.9K views (2026) | Session breakout/fakeout framework (London open sweep/breakout logic) distinguishing true continuation from liquidity traps. |

### 1.3 Distilled LunTrading Core Ruleset (What He Actually Teaches)
Unlike pure ICT purists who ban all indicators, **Allen (`@LunTrading`) teaches a pragmatic SMC + Momentum Hybrid**:
1. **Top-Down Hierarchy:** Establish strong directional momentum on **HTF (`Daily / 4H / 1H`)**; never fight HTF momentum just because a LTF double-top appears (`看到雙頂但趨勢向上，為什麼不做逆勢`).
2. **Confluence Stacking ("越多共識越加分"):** Combine:
   - Directional trend/EMA bias (`1H EMA50` pullback / `動能回流`),
   - Key external liquidity / POI (`PDH/PDL`, `Pivot`, `4H/1H OB`, `FVG`),
   - **Fake Breakout / Liquidity Sweep (`假突破`)** clearing resting retail stops,
   - **Volatility Compression -> Expansion Release (`EMA壓縮與釋放` / Engulfing / Breakout-Pullback)**.
3. **Strict No-Trade Zone:** **Never trade in the middle of a ranging structure** (`震盪結構中間的陷阱`) — wait for the range boundaries (external liquidity) or a clean HTF POI touch.
4. **Asymmetric Risk & Intraday Risk Removal:**
   - Self-reported stats in `Nud4I0679YI` description: Win Rate `< 50%`, Profit Factor `2.9–3.1` *(note: self-reported educator marketing claim, not independently audited)*.
   - **Explicit Intraday Discipline:** *"日內交易是一定要在當天移除風險"* (remove risk same day: if holding overnight because TP hasn't hit, must move SL to breakeven + lock partial profit to cover transaction costs; if trade stalls with no momentum, move to breakeven or close half — `拖太久沒動能的單：保本、出一半`).
   - Uses **Standard Deviation (`ICT #9`)** and opposing liquidity pools for systematic intraday take-profit.

### 1.4 Transparent Evidence-Gap Disclosure (`@LunTrading`)
- **What IS verified:** Full video titles, chapter timestamps, syllabus bullet points, explicit video description rules (e.g., `EMA50`, `Pivot + PDH/PDL fakeout`, `1H -> 5m` flow, `same-day risk removal`, `Standard Deviation TP`), Skool v7.0 module names (`動能回流`, `動能壓縮破壞`, `流動性框架`, `加倉系統`), and third-party student reviews.
- **What is NOT publicly indexed:** Raw YouTube audio transcripts (not exposed via web search/browse) and paywalled Skool v7.0 videos (including exact internal episodes `#4, #6, #7, #8` of the ICT series, exact secondary EMA lengths beyond `EMA50`, exact numerical compression thresholds, and exact pyramiding add-on triggers).
- **Engineering Consequence:** In Strategy **M3** below, LunTrading's verified architectural pillars (`W_bias + 1H EMA50 momentum pullback + 4H/1H OB/FVG/PDL-PDH POI + anti-mid-range-chop filter + 15m sweep & CISD/IFVG confirmation + momentum-stall / same-day risk removal`) are **mathematically standardized** into zero-lookahead Python rules rather than claiming verbatim transcription of paywalled audio.

---

## 2. Deep-Dive Research: `@InnerCircleTrader` (ICT — Michael J. Huddleston)

### 2.1 Channel Footprint & Canonical MTF Curriculum
- **Channel:** [`@InnerCircleTrader`](https://www.youtube.com/@InnerCircleTrader) — `2.3M` subscribers, `927` videos.
- **Core Playlists Relevant to Top-Down MTF (`Weekly/Daily -> 4H/1H -> 15m`):**
  - `2022 ICT Mentorship` (41 videos) — canonical intraday sweep -> MSS -> FVG model.
  - `2016–2017 Core Content Mentorship Months 1–12` — PD Array Matrix, Institutional Order Flow, Power of 3 (AMD), Market Maker Buy/Sell Models (MMBM/MMSM), Weekly Profiles, OTE (`0.618–0.705–0.79`).
  - `2023 / 2024 / 2025 / 2026 Lecture Series` — **Silver Bullet** (1-hour time-based FVG windows), **CISD (Change in State of Delivery)**, **IFVG (Inversion Fair Value Gap, 2024 Lecture 2)**, and macro time windows.

### 2.2 The Four Canonical ICT MTF Models Analyzed for TXF

#### Model A: ICT 2022 Mentorship Model (`Weekly/Daily -> 4H/1H -> 15m`)
1. **HTF Bias & Draw on Liquidity (DOL):** Weekly/Daily chart establishes whether price is drawing toward external Buy-Side Liquidity (BSL: PWH, PDH, old highs) or Sell-Side Liquidity (SSL: PWL, PDL, old lows), and whether current price is in Discount (`<= 50%`) or Premium (`>= 50%`).
2. **HTF Liquidity Raid:** Price sweeps a significant external pool (PWL/PWH, PDL/PDH, 4H swing, or session high/low).
3. **LTF Displacement + Market Structure Shift (`MSS`):** Dropping to `15m` (or `1H` for swing refinement), price reverses violently with large-bodied displacement candles that **close beyond** the most recent short-term swing high/low (`MSS`) and leave behind an unmitigated **Fair Value Gap (`FVG`)**.
4. **Retracement Entry & Risk:** Limit order placed at the near boundary of the `15m` FVG (or `50%` Consequent Encroachment `CE` for tighter risk); SL placed beyond the sweep extreme (never inside the FVG); TP at opposing HTF liquidity (`2.0R–3.0R`).

#### Model B: ICT Power of 3 (`PO3` / `AMD`: Accumulation–Manipulation–Distribution) & Judas Swing
- **Single-Candle Fractal Anatomy:** Every HTF bullish Daily/Session candle ideally forms **`OLHC`** (Open -> **Manipulation / Judas Swing** down below Open -> **Distribution** rally -> Close near High). Every bearish candle forms **`OHLC`**.
- **True Open Anchor:** In US futures/FX, ICT anchors to **00:00 NY Midnight Open** (and `08:30/09:30 NY` equities open). Anything below True Open on a bullish day is intraday discount (ideal buy zone); anything above True Open on a bearish day is intraday premium (ideal sell zone).
- **TXF Dual-Session Adaptation:** TXF does NOT revolve around NY Midnight; it has **two structural opens**:
  1. **TXF Day Session Open (`08:45 UTC+8`)** — institutional TWSE/spot-hedging cash flow; prior Night Session (`15:00–05:00`) serves as the **Accumulation** box whose High/Low (`NSH/NSL`) gets swept in the first 30–90 minutes (`08:45–10:15` Judas Swing).
  2. **TXF Night / US-Overlap Session (`15:00` open, US catalyst `20:30–22:30 UTC+8`)** — prior Day Session (`08:45–13:45`) + Early Night (`15:00–20:00`) form the **Accumulation** range; US macro releases (`20:30`/`21:30`) and US cash open (`21:30`/`22:30`) drive the **Judas Swing** via NQ / SOX / TSM ADR transmission.

#### Model C: ICT Market Maker Buy/Sell Model (`MMBM/MMSM`) + Nested `CISD` / `IFVG`
- **Structure:** Original Consolidation -> Sell-side curve engineering liquidity down into a **HTF PD Array (`4H/1H OB` or `FVG`)** -> **Smart Money Reversal (SMR)** -> Buy-side curve delivering back through opposing liquidity to the Original Consolidation.
- **Why `CISD` & `IFVG` Upgrade the Classic `MSS`:**
  - **CISD (Change in State of Delivery):** Fires the moment a `15m` (or `1H`) candle **closes beyond the opening price of the contiguous opposing candle sequence** that drove price into the sweep/POI. Because it doesn't wait for a distant swing high/low to break, CISD triggers **1–4 bars earlier** than MSS with a tighter stop!
  - **IFVG (Inversion Fair Value Gap, ICT 2024 Lecture 2):** When price sweeps liquidity into a HTF POI and a `15m` candle **closes its body completely through** an opposing `15m` FVG created on the final push, that failed gap flips polarity (failed Bearish FVG -> Bullish support IFVG), providing an immediate confirmation trigger without waiting for a deep pullback.
  - **Canonical ICT Timeframe Pairing Ladder:** `Weekly -> 4H -> 15m` or `Daily -> 1H -> 5m` (specifically: `Daily swing -> 1H CISD`, `4H swing -> 15m CISD`).

#### Model D: ICT Killzones & Silver Bullet — Critical Fit vs. Mismatch Audit for TXF

| ICT Canonical Window | NY Time (`ET`) | Taipei Winter (`EST`, Nov–Mar) | Taipei Summer (`EDT`, Mar–Nov) | TXF Market Status & Microstructure Verdict |
|---|---|---|---|---|
| **Asian Killzone** | `20:00–00:00` | `09:00–13:00` | `08:00–12:00` | **EXCELLENT FIT (Primary Day Session).** Maps directly to TXF Day Session (`08:45–13:45`), carrying ~70–80% of daily contract volume and TWSE cash-market institutional hedging. |
| **London Open KZ** | `02:00–05:00` | `15:00–18:00` | `14:00–17:00` | **PARTIAL / CAUTION.** Overlaps TXF Night Open (`15:00`), but TXF early-night orderbook is noticeably thinner than Day Session; prone to slow drift or fakeouts before US pre-market. |
| **London Silver Bullet** | `03:00–04:00` | `16:00–17:00` | `15:00–16:00` | **WEAK ON TXF.** European FX-centric window; TXF lacks direct European equity index flow. |
| **NY AM Killzone** | `07:00–10:00` | `20:00–23:00` | `19:00–22:00` | **EXCELLENT FIT (Primary Night Session).** Captures US CPI/NFP/PCE (`20:30/21:30`), US cash open (`21:30/22:30`), and TSM ADR / Philadelphia Semiconductor (SOX) / Nasdaq (NQ) volatility transmission into TXF! |
| **NY AM Silver Bullet** | `10:00–11:00` | `23:00–00:00` | `22:00–23:00` | **STRONG FIT.** Peak US morning liquidity & reversal window; clean 15m displacement in TXF Night Session. |
| **NY PM Silver Bullet** | `14:00–15:00` | `03:00–04:00` | `02:00–03:00` | **FAILS / DANGER ZONE ON TXF.** Severe TXF night-session liquidity drought (wide bid-ask spreads, erratic thin prints, low institutional participation) right before the `05:00` hard close! **Must be excluded from 15m entries.** |

**Three Structural TXF Caveats That Break Naive ICT/Forex Copy-Pasting:**
1. **Hard Session Breaks Create Unstoppable Gap Risk:** TXF closes `13:45–15:00` (`1h15m`) and `05:00–08:45` (`3h45m`). Holding a tight `150 pt` `15m` stop across `05:00 -> 08:45` exposes traders to `300–600 pt` opening gaps (`2R–4R` realized loss on a `1R` stop!).
2. **US Daylight Saving Time (DST) Drift:** Taiwan stays on `UTC+8` year-round while NY shifts ±1 hour. Rather than hardcoding narrow 60-minute Silver Bullet windows that drift out of phase, TXF night strategies should use a **DST-tolerant NY Prime window (`20:00–01:00 UTC+8`)** or dynamically convert `America/New_York` timestamps via Python `zoneinfo`.
3. **Holiday & Thin-Night Distortion:** As already observed on `2026-12-28` (`vol = 19,442` vs `20D avg ~111k`), thin night sessions produce noisy wicks that look like sweeps on `15m` without real institutional absorption. Volume/range sanity filters are essential on `15m`.

---

## 3. Mathematical Audit: What Adding 15m / 1H / 4H Actually Improves vs. Hurts

Before coding a single MTF strategy, we must rigorously analyze the expectancy equation net of TXF friction:

$$E[R]_{\text{net}} = p \cdot R_{\text{realized}} - (1 - p) \cdot L_{\text{realized}} - c_R, \qquad c_R = \frac{\text{cost}_{\text{pts}}}{\text{risk}_{\text{pts}}}$$

where at `TXF = 38,000`:
- **Base round-trip cost:** $\text{cost}_{\text{base}} = 0.00025 \times 38{,}000 + 2.0 = \mathbf{11.5\text{ pts}}$ (futures transaction tax + commission + 2 pts normal slippage).
- **Intraday 15m stress cost:** $\text{cost}_{\text{stress}} \approx \mathbf{15.5\text{–}17.5\text{ pts}}$ (accounting for wider night-session spread + market-order slippage on fast displacement closes).

### 3.1 Where MTF (`4H / 1H / 15m`) Mathematically IMPROVES Performance

1. **Stop-Loss Compression & Capital Feasibility (Massive Edge in High-Vol Regimes):**
   - In the current `2026-12` regime (`Daily ATR_14 = 1,855 pts`), our Daily `S2` stop distance (`0.50–2.50 × ATR_14`) averages **`~1,400–2,200 pts`** (NT\$280,000–NT\$440,000 risk per 1 big TXF contract, or NT\$70,000–NT\$110,000 per Mini-TXF `MTX`!). Many accounts literally cannot size `0.5%` risk on a Daily stop without Micro-TXF (`TMF`).
   - Refining execution to **`4H` (`ATR_4H ≈ 550–800 pts`)** cuts SL by **~2.5×** (`~400–750 pts`).
   - Refining execution to **`15m` (`ATR_15m ≈ 120–200 pts`)** cuts SL by **~6×–10×** (`~150–300 pts`), enabling `2.0R–3.0R` profit targets (`+300 to +750 pts`) to complete **within a single session** instead of enduring 5–12 days of overnight macro event risk.
2. **Elimination of Post-Sweep Entry Slippage:**
   - Daily `S2` requires waiting until the full Daily bar closes (`13:45` UTC+8) after a sweep of `PWL/PWH`, then entering at `t+1 Open`. When TXF sweeps `PWH` during the morning and drops `900 pts` by the close, Daily `S2` enters *after* `50%–65%` of the move is already gone (inflating `risk_pts` and shrinking attainable `R:R`).
   - A `4H` reclaim (`M1`) or `15m` CISD/MSS (`M2/M3`) triggers **within 15 minutes to 4 hours of the actual stop hunt**, preserving the initial expansion leg.
3. **Faster Realization & Higher Statistical Turnover:**
   - Daily `S2` generates only `~11 trades/year` (`N=77` in 7 years). MTF `4H/15m` setups generate `3×–8×` more independent trades per year under the same Strict Weekly Bias gate, increasing compounding velocity **if and only if** net `E[R]` remains positive after costs.

### 3.2 Where MTF (`4H / 1H / 15m`) Mathematically HURTS Performance

| Mathematical Drag | Daily Baseline (`S2` / `S3`) | 4H Refinement (`M1`) | 15m Refinement (`M2` / `M3` / `M4`) | Quantified Impact & Mitigation |
|---|---|---|---|---|
| **1. Cost Tax Explosion (`c_R = cost / SL`)** | `SL ≈ 1,200 pts`, `cost = 11.5 pts` -> **`c_R = 0.010R`** (negligible) | `SL ≈ 450 pts`, `cost = 11.5 pts` -> **`c_R = 0.026R`** (manageable) | `SL = 150 pts`, `cost = 15.5 pts` -> **`c_R = 0.103R`**; if `SL = 60 pts` -> **`c_R = 0.258R`** (lethal!) | **Hard SL Floor Mandatory:** Enforce `risk_pts >= max(8 * cost_pts, 0.75 * ATR_15m)` so `c_R <= 0.125R` on every single trade. |
| **2. Break-Even Win Rate Inflation (at `2.0R` TP)** | `(1 + 0.01) / 3 = 33.7%` | `(1 + 0.026) / 3 = 34.2%` | At `c_R = 0.12R`: `(1 + 0.12) / 3 = 37.3%`; at `c_R = 0.25R`: **`41.7%`** | Requires targeting `2.5R` when feasible or filtering out low-volatility micro-stops. |
| **3. Multi-Sweep Micro-Whipsaw (WR Drop)** | Daily close absorbs 2–3 intraday fakeouts; wide SL survives secondary sweeps. | Moderate whipsaw; 4H close still filters most 15m noise. | High whipsaw: a HTF level often sweeps **2–3 times on 15m** before reversing. Tight 15m SL gets tagged on sweep #2 even when the Weekly/Daily thesis wins! | Allow re-entry (up to 1 retry on a fresh sweep) OR require `CISD/IFVG` body-close + `0.15–0.20 × ATR_15m` SL buffer beyond the wick extreme. |
| **4. Limit-Order Adverse Selection (FVG Missed Fills)** | N/A (`S2/S3` use `MARKET_NEXT_OPEN`, 100% fill rate). | N/A (`M1` uses `4H MARKET_NEXT_OPEN`). | **Severe in `M2` (FVG limit retest):** Fastest institutional V-reversals NEVER retrace to the 15m FVG (missed winner!), while weak/failing MSS legs ALWAYS retrace and fill your limit before stopping out (filled loser!). | **Directly test `M2` (limit retest) vs `M3` (CISD/IFVG market next-open)** head-to-head in Agent 3! Cancel unfilled FVG limits if price already moves `1.5R` away. |
| **5. Overnight / Session-Gap Tail Loss (`SL_GAP`)** | Built into Daily ATR stop (~1.0R–1.2R realized loss on gap). | Low–Moderate (4H SL `450–700 pts` absorbs routine gaps). | **Catastrophic if held overnight!** A `350 pt` `08:45` open gap blows straight through a `150 pt` 15m SL -> **`-2.3R` realized loss** (`L_realized > 1.0`)! | **Mandatory Pre-Gap Flatten Rule** (`04:45` UTC+8 for all 15m models; `13:30` for Day-only PO3 `M4`) — directly validates LunTrading's same-day risk-removal discipline! |
| **6. Intraday Data Horizon & Overfitting Trap** | Full 7-year history (`2020–2026`, `1,697` days across COVID crash, 2022 bear, 2024–2026 AI bull/vol). | Shorter intraday history available from free APIs (e.g., months to 1–2 years). | Even shorter on 15m (often 30–180 days on free feeds unless locally archived). | **Strict Judge Rule:** Agent 3 MUST benchmark `M1–M4` against `S2/S3` over the **EXACT SAME overlapping date range** and report sample size `N` honestly; never replace a 7-year SOP with an underpowered (`N < 30`) intraday backtest! |

---

## 4. Unified Zero-Lookahead MTF Architecture & Shared Primitives

All 4 strategies (`M1–M4`) share the following strict, non-repainting engineering rules for Agent 3's Python MTF backtest engine (`mtf_backtest.py`):

### 4.1 Strict Multi-Timeframe Causal Alignment (Zero Leakage)
For any execution bar $b$ (on `4H`, `1H`, or `15m`) with bar-close timestamp $\tau_{\text{close}}(b)$ belonging to TAIFEX trading date $d$ and trading week $w$:
1. **Weekly Context (`w-1` strictly):** `W_bias`, `PWH`, `PWL`, `W_high`, `W_low`, `W_eq`, `W_pos` are pulled **strictly from the last completed Weekly bar whose `week_ending < d`**. Identical to `smc_backtest.py` (`compute_weekly_features`).
   - **Strict Weekly Bias Gate (default ON across M1–M4):** `W_bias == +1` -> **LONG ONLY**; `W_bias == -1` -> **SHORT ONLY** (exact match to winning Daily SOP; test `W_bias OFF` only as an ablation).
2. **Daily Context (`d-1` strictly):** `PDH`, `PDL`, `D_ATR14`, `20D_HIGH`, `20D_LOW` are pulled **strictly from completed Daily bar `d-1`** (the prior settled TAIFEX full trading day). Never use current day $d$'s developing High/Low/Close!
3. **4H & 1H Context:** Any `4H` or `1H` feature (swings, OB, FVG, `EMA50`, `ATR`) referenced at execution bar $b$ MUST satisfy `htf_bar_close_time <= tau_close(b)`.
4. **Causal Fractals:** Swing High/Low at bar $k$ with $(L, R)$ ONLY becomes visible at the close of bar $k + R$:
   - `4H Swing`: $L = 2, R = 2$ (visible 8 hours later)
   - `1H Swing`: $L = 2, R = 2$ (visible 2 hours later)
   - `15m Internal Swing`: $L = 2, R = 2$ (visible 30 minutes later)
5. **Session-Respecting Resampling (TXF `Asia/Taipei`, UTC+8):**
   - **Day Session (`DAY`):** `08:45 <= bar_start < 13:45` (`20 × 15m` bars, `5 × 1H` bars).
   - **Night Session (`NIGHT`):** `15:00 <= bar_start` or `bar_start < 05:00` (`56 × 15m` bars, `14 × 1H` bars).
   - **Active Intraday Entry Windows (Excludes Illiquid Tail):**
     - `DAY_ACTIVE`: `08:45–13:15` (no fresh 15m entries in last 30m before `13:45` close)
     - `NY_PRIME`: `20:00–01:00` (DST-tolerant US macro + US cash open + NY AM Silver Bullet)
     - `NIGHT_DEAD_ZONE (BANNED FOR 15m ENTRIES)`: `01:00–05:00` (thin orderbook + pre-gap danger)
   - **4H Bar Bucketing:** Resample `15m`/`1H` within each session or use exchange-aligned `4H` candles (`08:45–12:45`, `12:45–13:45` [or carry session-aligned blocks], `15:00–19:00`, `19:00–23:00`, `23:00–03:00`, `03:00–05:00`) — **never span a single bar across the `05:00–08:45` gap**. (If Agent 1 sources native `60m`/`240m` bars from cnyes/Yahoo/FinMind, enforce exact timestamp alignment via `merge_asof(..., direction="backward")` on bar-close timestamps!)

### 4.2 Execution, Cost & Gap-Fill Rules
- **Market Entries (`M1`, `M3`, `M4`):** Signal confirmed at bar $t$ close -> fills at bar $t+1$ Open (`MARKET_NEXT_OPEN`).
  - **Gap-Chasing Guard:** Cancel signal if open gap on bar $t+1$ already crosses `SL` OR consumes `> 40%` of the planned `Entry -> TP` distance!
- **Limit Entries (`M2`):** Order placed after bar $t$ close -> active starting bar $t+1$ for up to `max_wait` bars. If bar $k$ opens strictly better than `limit_price` (gap through), fill at `Open_k`; otherwise fill at `limit_price` if `Low_k <= limit_price <= High_k`.
- **Intrabar Tie-Breaking:** If both `SL` and `TP` lie within `[Low_k, High_k]` of the same bar, **ALWAYS assume `SL` hit first** (strictly conservative).
- **Gap Through SL/TP:** If bar $k$ opens past `SL`, fill at `Open_k` (`SL_GAP`, capturing true overnight/session gap loss!).
- **Cost Sensitivity Suite:** Report every strategy under:
  1. **Base TXF Cost:** `cost_pts = 0.00025 * entry_price + 2.0` (identical to Daily engine).
  2. **Intraday Stress Cost:** `cost_pts = 0.00025 * entry_price + 6.0` (+4 pts extra spread/slippage stress test for 15m/1H execution).
- **Universal SL Cost Floor:** Reject any trade where `risk_pts < max(8.0 * cost_pts_base, sl_atr_floor * ATR_exec)` so transaction cost never exceeds `12.5%` of `1R`.
- **Single Position Rule:** Maximum `1` open position per strategy at any time (no overlapping pyramids in baseline head-to-head; pyramiding can be tested separately in Phase 2).

---

## 5. Specifications of the 4 Zero-Lookahead MTF Fusion Strategies (`M1–M4`)

---

### Strategy M1: `WeeklyDaily_4H_RefinedSweep`
**Concept Lineage:** Direct 4H MTF refinement of our `#1` winning Daily strategy `S2_ICT_TurtleSoup_Sweep` (`+21.35R`, PF `1.52`) + `#2` `S3_TTrades_WeeklyDaily_CISD`, fusing ICT Turtle Soup liquidity raids with 4H immediate reclaim OR 1–3 bar 4H CISD confirmation to shrink TXF's `1,855 pt` Daily stop by `~2.5×`.

- **Timeframe Stack:** `Weekly (w-1)` Bias -> `Daily (d-1) + 4H` Liquidity Pools -> **`4H` Execution**.
- **Precomputed 4H Indicators:** `ATR_4H = Wilder_ATR(14)` on 4H bars; causal 4H swings `SH_4H / SL_4H` with $(L=2, R=2)$.
- **Directional Gate:**
  - Long allowed iff `W_bias == +1`.
  - Short allowed iff `W_bias == -1`.
- **Candidate Liquidity Pools (strictly prior/confirmed):**
  - Long (`SSL` pools): `PWL` (`w-1`), `PDL` (`d-1`), `20D_LOW` (`d-1`), and most recent un-swept confirmed `SL_4H`.
  - Short (`BSL` pools): `PWH` (`w-1`), `PDH` (`d-1`), `20D_HIGH` (`d-1`), and most recent un-swept confirmed `SH_4H`.
- **Trigger Logic (evaluated at close of 4H bar $t$):**
  - **Path A — Immediate 4H Sweep & Reclaim (4H Turtle Soup):**
    - *Long:* $C_{t-1} \ge L_{\text{pool}}$, $L_t \le L_{\text{pool}} - 0.10 \cdot ATR_{4H,t}$, $L_t \ge L_{\text{pool}} - 2.00 \cdot ATR_{4H,t}$, $C_t > L_{\text{pool}}$, AND lower-wick rejection $\frac{C_t - L_t}{\max(H_t - L_t, \epsilon)} \ge 0.40$.
    - *Short:* $C_{t-1} \le H_{\text{pool}}$, $H_t \ge H_{\text{pool}} + 0.10 \cdot ATR_{4H,t}$, $H_t \le H_{\text{pool}} + 2.00 \cdot ATR_{4H,t}$, $C_t < H_{\text{pool}}$, AND upper-wick rejection $\frac{H_t - C_t}{\max(H_t - L_t, \epsilon)} \ge 0.40$.
  - **Path B — Delayed 4H CISD Confirmation (if Path A closed outside pool):**
    - When 4H bar $t_{\text{sw}}$ pierces $L_{\text{pool}}$ (`[0.10, 2.00] × ATR_4H`) but closes $\le L_{\text{pool}}$, arm a `3`-bar (`12H`) watch state:
      - Record `p_prot = L_{t_sw}` (updated if subsequent watch bars make a lower wick low without closing `< p_prot - 1.0 * ATR_4H`).
      - Compute `CISD_lvl`: open price $O_{k_0}$ of the first candle in the contiguous down-close run ($C_k < O_k$, max 4 bars) leading into $t_{\text{sw}}$.
      - *Trigger:* First 4H bar $t \in [t_{\text{sw}}+1, t_{\text{sw}}+3]$ with $C_t > CISD_{\text{lvl}}$ AND $C_t > L_{\text{pool}}$.
    - Exact mirror for Short (`BSL` sweep + up-close run `CISD_lvl`, close $< CISD_{\text{lvl}}$ and $< H_{\text{pool}}$).
- **Entry:** `MARKET_NEXT_OPEN` at 4H bar $t+1$ Open (cancel if gap consumes `> 40%` of TP distance).
- **Stop Loss:**
  - Long: `SL = sweep_low - 0.15 * ATR_4H`
  - Short: `SL = sweep_high + 0.15 * ATR_4H`
  - **Valid Risk Band:** `max(0.50 * ATR_4H, 8 * cost_pts_base) <= risk_pts <= 2.50 * ATR_4H`.
- **Take Profit & Exit Rules:**
  - Primary TP: `2.0R` (test parameter grid: `2.0R`, `2.5R`, `3.0R`).
  - Time Stop: `18` 4H bars (~3–4 trading days; exit at bar close if neither SL nor TP hit).
  - Overnight Handling: Allowed (4H structural stop `~400–750 pts` is wide enough to absorb routine TXF session gaps, making M1 the cleanest swing-bridge between Daily and 15m).

---

### Strategy M2: `ICT_2022_1H_15m_MSS_FVG`
**Concept Lineage:** Canonical **`@InnerCircleTrader` 2022 YouTube Mentorship Model** — HTF Bias + HTF Liquidity Sweep -> LTF (`15m`, plus `1H` ablation) Displacement Market Structure Shift (`MSS`) -> Limit Retest of the resulting `FVG`.

- **Timeframe Stack:** `Weekly (w-1)` Bias -> `Daily (d-1) + 4H + 1H` Liquidity Pools -> **`15m` Execution** *(Agent 3 should also run an identical `1H` variant `M2_1H` to test noise vs. frequency!)*.
- **Precomputed 15m Indicators:** `ATR_15m = Wilder_ATR(14)`; causal 15m swings `SH_15m / SL_15m` with $(L=2, R=2)$.
- **Directional & Session Gate:**
  - Strict `W_bias` (`+1` Long only, `-1` Short only).
  - **Active Entry Window:** `08:45–13:15` (`DAY_ACTIVE`) OR `20:00–01:00` (`NY_PRIME`) UTC+8. *(Explicitly excludes the illiquid `01:00–05:00` night tail!)*
- **4-Stage Causal State Machine (evaluated at close of 15m bar $t$):**
  - **Stage 1 — HTF Liquidity Sweep:**
    - *Long:* 15m bar pierces below any active HTF SSL pool (`PWL`, `PDL`, prior session low `NSL`/`DSL`, or most recent un-swept confirmed `4H` or `1H` Swing Low) by `>= 0.15 * ATR_15m`.
    - *Short:* 15m bar pierces above any active HTF BSL pool (`PWH`, `PDH`, prior session high `NSH`/`DSH`, or most recent un-swept confirmed `4H` or `1H` Swing High) by `>= 0.15 * ATR_15m`.
    - Opens an **`8`-bar (`2`-hour)** MSS confirmation window; tracks `sweep_extreme` (lowest low / highest high during the sweep).
  - **Stage 2 — 15m Displacement + Market Structure Shift (`MSS`) + FVG Creation:**
    - Within `1–8` bars of the sweep, a 15m candle $t$ satisfies ALL three:
      1. **Body-Close MSS:** For Long, $C_t > \text{last\_confirmed\_SH}_{15m}$ (where `last_confirmed_SH_15m` was confirmed before or at the sweep). For Short, $C_t < \text{last\_confirmed\_SL}_{15m}$.
      2. **Displacement FVG on the Shift Leg:** On bar $t$ (or bar $t-1$ if the break happened on the 3rd candle of the gap), a same-direction 15m FVG exists:
         - *Bullish FVG:* $L_k > H_{k-2}$, $C_{k-1} > O_{k-1}$, $Body_{k-1} \ge 0.75 \cdot ATR_{15m,k}$, and gap width $(L_k - H_{k-2}) \ge 0.20 \cdot ATR_{15m,k}$. Zone $= [H_{k-2}, L_k]$.
         - *Bearish FVG:* $H_k < L_{k-2}$, $C_{k-1} < O_{k-1}$, $Body_{k-1} \ge 0.75 \cdot ATR_{15m,k}$, and gap width $(L_{k-2} - H_k) \ge 0.20 \cdot ATR_{15m,k}$. Zone $= [H_k, L_{k-2}]$.
      3. **Premium/Discount Sanity Check:** FVG midpoint (`CE`) lies in the discount half (`<= 50%`) of the local `[sweep_extreme, H_t]` displacement leg for Longs (or premium half `>= 50%` for Shorts).
  - **Stage 3 — FVG Limit Retest Order:**
    - Place limit order at **FVG near edge** (`FVG_top` for Long, `FVG_bot` for Short; ablation tests `CE = 0.5 * (FVG_top + FVG_bot)`).
    - **Order Expiration (`max_wait = 12` bars / 3 hours):** Cancel unfilled limit if:
      - `12` bars elapse without fill, OR
      - Price closes beyond `sweep_extreme` (invalidated), OR
      - Price moves `>= 1.5R` in the intended direction *before* filling (anti-stale-limit rule), OR
      - Session approaches hard flatten time (`04:30` UTC+8).
- **Stop Loss:**
  - Long: `SL = sweep_extreme - 0.20 * ATR_15m`
  - Short: `SL = sweep_extreme + 0.20 * ATR_15m`
  - **Valid Risk Band:** `max(0.80 * ATR_15m, 8 * cost_pts_base) <= risk_pts <= 4.00 * ATR_15m`.
- **Take Profit & Gap Guard:**
  - Primary TP: `2.5R` (test grid: `2.0R`, `2.5R`, `3.0R`).
  - Max Hold: `24` 15m bars (6 hours).
  - **Hard Pre-Gap Flatten:** Force close at `04:45` UTC+8 (15 min prior to the 3h45m TXF close) to prevent overnight `SL_GAP` blowups. *(Ablation: also test flattening at `13:30` vs holding across the `13:45–15:00` midday break.)*

---

### Strategy M3: `LunTrading_4H_1H_POI_15m_CISD_IFVG`
**Concept Lineage:** Authentic fusion of **`@LunTrading`'s verified MTF hybrid framework** (`1H強動能 / EMA50動能回流` + `4H/1H POI & PDH/PDL假突破` + `跳過震盪結構中間` + `日內風險移除/拖太久保本平倉`) with **canonical ICT `15m` CISD & IFVG** fast close-through confirmation (eliminating `M2`'s missed-fill adverse selection!).

- **Timeframe Stack:** `Weekly (w-1)` Bias -> `4H/1H` POI & `1H EMA50` Momentum Alignment -> **`15m` Execution**.
- **Precomputed HTF & LTF Features:**
  - `1H`: `EMA50_1H`, `ATR_1H = Wilder_ATR(14)`, active unmitigated `1H OB` & `1H FVG`.
  - `4H`: active unmitigated `4H OB` & `4H FVG`, rolling 4H dealing range `[4H_low, 4H_high]` and position `4H_pos ∈ [0, 1]`.
  - `15m`: `ATR_15m = Wilder_ATR(14)`, rolling 6-bar low/high, active `15m` opposing FVGs.
- **3-Layer Confluence Gate (LunTrading "共識原則" — Zero Mid-Range Chop):**
  1. **HTF Bias + 1H Momentum Flow (`動能回流`):**
     - *Long:* `W_bias == +1` AND `1H_Close >= EMA50_1H - 0.50 * ATR_1H` AND `EMA50_1H` slope is non-negative (`EMA50_1H[h] >= EMA50_1H[h-3]`).
     - *Short:* `W_bias == -1` AND `1H_Close <= EMA50_1H + 0.50 * ATR_1H` AND `EMA50_1H` slope is non-positive (`EMA50_1H[h] <= EMA50_1H[h-3]`).
  2. **HTF POI Touch + Anti-Mid-Range-Chop Filter:**
     - Price on 15m (within the last `4` bars) MUST physically touch/overlap at least ONE valid HTF POI:
       - Unmitigated same-direction **`4H` or `1H` Order Block**, OR
       - Unmitigated same-direction **`4H` or `1H` FVG**, OR
       - **`PDL` / `PDH`** (Yesterday's Low/High) OR **`1H EMA50` band** (`± 0.35 * ATR_1H`).
     - **Reject Mid-Range Chop:** If `0.35 < 4H_pos < 0.65` AND the touch is NOT an unmitigated `4H` OB/FVG, **SKIP** (encodes LunTrading's rule against entering inside mid-range chop).
  3. **Active Session Gate:** `DAY_ACTIVE (08:45–13:15)` OR `NY_PRIME (20:00–01:00)` UTC+8.
- **15m Fast Reversal Trigger (Liquidity Sweep + Earliest of CISD or IFVG):**
  1. **Local Liquidity Sweep inside POI:** 15m bar $t_{\text{sw}}$ sweeps below the prior 6-bar 15m low (or confirmed `SL_15m`) for Longs (or above prior 6-bar 15m high / `SH_15m` for Shorts). Record `p_prot = sweep_extreme`.
  2. **Within `1–6` 15m bars ($t \in [t_{\text{sw}}, t_{\text{sw}}+6]$), trigger fires on the EARLIEST of:**
     - **Trigger A — 15m CISD + Momentum Release:**
       - *Long:* $C_t > O_{k_0}$ (opening price of the first candle in the contiguous down-close run into $t_{\text{sw}}$, max 5 bars) AND strong bullish body $\frac{C_t - O_t}{\max(H_t - L_t, \epsilon)} \ge 0.50$ AND $Body_t \ge 0.50 \cdot ATR_{15m,t}$.
       - *Short:* $C_t < O_{k_0}$ (first up-close candle in run into $t_{\text{sw}}$) AND strong bearish body $\frac{O_t - C_t}{\max(H_t - L_t, \epsilon)} \ge 0.50$ AND $Body_t \ge 0.50 \cdot ATR_{15m,t}$.
     - **Trigger B — 15m IFVG Polarity Flip:**
       - *Long:* Most recent opposing Bearish 15m FVG created within the pullback (`<= 12` bars old) is violated by a full bullish body close strictly above its top boundary ($C_t > \text{BearFVG}_{\text{top}}$).
       - *Short:* Most recent opposing Bullish 15m FVG (`<= 12` bars old) is violated by a full bearish body close strictly below its bottom boundary ($C_t < \text{BullFVG}_{\text{bot}}$).
  - *(Optional Ablation — LunTrading EMA/Range Compression Filter):* Require `mean(Range[t-4:t]) <= 0.90 * ATR_15m[t]` prior to the trigger candle (`壓縮後釋放`). Test ON vs OFF!
- **Entry:** `MARKET_NEXT_OPEN` at 15m bar $t+1$ Open (cancel if open gap consumes `> 40%` of TP distance).
- **Stop Loss:**
  - Long: `SL = p_prot - 0.15 * ATR_15m`
  - Short: `SL = p_prot + 0.15 * ATR_15m`
  - **Valid Risk Band:** `max(0.75 * ATR_15m, 8 * cost_pts_base) <= risk_pts <= 3.50 * ATR_15m`.
- **Take Profit & LunTrading Trade Management:**
  - **Primary TP:** `2.5R` (test grid: `2.0R`, `2.5R`, `3.0R`; ablation: opposing 1H/4H swing liquidity capped in `[1.8R, 3.5R]` OR LunTrading ICT #9 `2.0 × manipulation_leg_range` StdDev projection!).
  - **LunTrading Momentum-Stall & Same-Day Risk Removal (test ON vs OFF as clean ablation):**
    - *Breakeven Lock:* Once trade reaches `MFE >= +1.2R`, move `SL` to `Entry ± cost_pts` (risk-free).
    - *Momentum Stall Exit:* If `12` 15m bars (3 hours) pass after entry and `MFE < +0.75R`, close at market (`TIME_STALL_EXIT`).
    - *Hard Pre-Gap Flatten:* Close all remaining exposure at `04:45` UTC+8 (`SESSION_FLATTEN`).

---

### Strategy M4: `ICT_PO3_Session_Sweep_15m`
**Concept Lineage:** Canonical **`@InnerCircleTrader` Power of 3 (`AMD`: Accumulation–Manipulation–Distribution) & Judas Swing** fused with LunTrading's **Session Fakeout (`假突破昨日/前盤高低點`)** and **100% Same-Day Flatten Discipline**, engineered specifically around TXF's two institutional session opens.

- **Timeframe Stack:** `Weekly (w-1)` Strict Bias -> TXF Prior-Session Range (`Accumulation`) -> **`15m` Judas Swing + Reclaim/CISD (`Distribution`)**.
- **Directional Gate:** Strict `W_bias` (`+1` Long only, `-1` Short only).
- **Two Dedicated TXF Session Windows (Max 1 Trade Per Window):**

  #### Window A — TXF Day Session PO3 (`08:45–13:30` UTC+8)
  - **Accumulation Box:** Prior Night Session (`15:00–05:00`) High `NSH` and Low `NSL`, plus Day Open `O_day = Open(08:45)`. *(Fallback if prior night missing: prior day `PDH/PDL`.)*
  - **Manipulation (Judas Swing Window: `08:45–10:15` UTC+8 — first 6 bars):**
    - *Long (`OLHC` script):* Price trades below `O_day` AND sweeps below `NSL` (or `PDL` if `PDL` is within `0.5 * ATR_1H` of `NSL`) by `[0.15, 2.00] * ATR_15m`.
    - *Short (`OHLC` script):* Price trades above `O_day` AND sweeps above `NSH` (or `PDH`) by `[0.15, 2.00] * ATR_15m`.
  - **Distribution Trigger (Confirmation Window: `08:45–11:15` UTC+8):**
    - 15m bar $t$ **closes strictly back inside** the swept level (`C_t > NSL` for Long / `C_t < NSH` for Short) **AND** satisfies either:
      - Immediate rejection wick `>= 0.40` of bar range, **OR**
      - Within `1–4` bars of the sweep, fires a `15m` **CISD** (closes beyond opening price of the manipulation leg's down-close/up-close run).
  - **Hard Session Flatten:** Exit at `13:30` UTC+8 if neither SL nor TP hit (**0% midday or overnight gap risk**).

  #### Window B — TXF Night / US-Open PO3 (`20:00–01:30` UTC+8)
  - **Accumulation Box:** Prior Day Session (`08:45–13:45`) High/Low (`DSH/DSL`) AND Early Night (`15:00–20:00`) High/Low (`ENH/ENL`). Define combined pre-US liquidity pools: `SSL_preUS = min(DSL, ENL)` (or nearer untouched of `{DSL, ENL}`) and `BSL_preUS = max(DSH, ENH)`. Anchor `O_us = Open(20:00)`.
  - **Manipulation (US Macro / Cash Open Judas Swing Window: `20:00–23:15` UTC+8):**
    - *Long:* Price sweeps below `SSL_preUS` by `[0.15, 2.00] * ATR_15m` (and `Low < O_us`).
    - *Short:* Price sweeps above `BSL_preUS` by `[0.15, 2.00] * ATR_15m` (and `High > O_us`).
  - **Distribution Trigger (Confirmation Window: `20:00–00:30` UTC+8):**
    - Same reclaim + rejection wick (`>= 0.40`) OR `1–4` bar `15m` CISD rule as Window A.
  - **Hard Session Flatten:** Exit at `01:30` UTC+8 — cleanly **avoids the illiquid `02:00–05:00` night desert AND the `05:00–08:45` 3h45m gap**!

- **Entry (Both Windows):** `MARKET_NEXT_OPEN` at 15m bar $t+1$ Open (cancel if open gap consumes `> 40%` of TP distance).
- **Stop Loss:**
  - Long: `SL = judas_low - 0.15 * ATR_15m`
  - Short: `SL = judas_high + 0.15 * ATR_15m`
  - **Valid Risk Band:** `max(0.75 * ATR_15m, 8 * cost_pts_base) <= risk_pts <= 3.50 * ATR_15m`.
- **Take Profit:**
  - Primary TP: `2.0R` (test grid: `2.0R`, `2.5R`, `3.0R`, plus opposing session extreme `NSH/NSL` or `DSH/DSL` if `>= 1.8R`).
- **Reporting Requirement for Agent 3:** Report **Window A (Day)**, **Window B (Night/US)**, and **Combined (A+B)** separately! TXF Day Session and US-driven Night Session often have sharply different PO3 edge profiles.

---

## 6. Head-to-Head Summary Matrix & Agent 3 Verification Protocol

| ID | Strategy Name | Primary Lineage | Timeframe Stack | Entry Type | Avg SL Regime (vs Daily `1,855` ATR) | Overnight Gap Exposure | Expected Trade-Off |
|---|---|---|---|---|---|---|---|
| **Baseline** | `S2_ICT_TurtleSoup_Sweep` | ICT Turtle Soup | `W(w-1)` -> `D` | Daily `t+1 Open` | Wide (`~1,200–2,200 pts`) | Yes (absorbed by wide SL) | Proven 7Y edge (`+21.35R`, PF `1.52`), low turnover (`~11/yr`), painful SL size in 2026 high-vol. |
| **Baseline** | `S3_TTrades_WeeklyDaily_CISD` | TTrades Fractal | `W(w-1)` -> `D` | Daily `t+1 Open` | Wide (`~1,200–2,000 pts`) | Yes (absorbed by wide SL) | High WR (`52.6%`), low DD (`3.14R`), resilient in bear/high-vol years. |
| **M1** | `WeeklyDaily_4H_RefinedSweep` | ICT + S2/S3 4H | `W(w-1)` -> `D(d-1)` -> **`4H`** | `4H t+1 Open` | Medium (`~400–750 pts`) | Yes (moderate; manageable) | **Highest-probability MTF upgrade:** 2.5× tighter SL, low cost drag (`~0.025R`), avoids 15m noise & limit-fill miss. |
| **M2** | `ICT_2022_1H_15m_MSS_FVG` | `@InnerCircleTrader` 2022 | `W(w-1)` -> `D/4H/1H` -> **`15m`** (or `1H`) | `15m FVG Limit` | Tight (`~150–300 pts`) | **Blocked** (`04:45` flatten) | High R:R potential (`2.5R–3.0R`), but directly tests FVG missed-fill adverse selection & `c_R` drag. |
| **M3** | `LunTrading_4H_1H_POI_15m_CISD_IFVG` | `@LunTrading` + ICT CISD/IFVG | `W(w-1)` -> `4H/1H EMA50+POI` -> **`15m`** | `15m t+1 Open` | Tight (`~150–300 pts`) | **Blocked** (`04:45` flatten + stall exit) | Faster confirmation than MSS, zero missed-fill skew, strict anti-chop filter; tests whether LunTrading's momentum-stall & BE rules improve or hurt PF. |
| **M4** | `ICT_PO3_Session_Sweep_15m` | ICT PO3/AMD + Lun Session Fakeout | `W(w-1)` -> `Session H/L` -> **`15m`** | `15m t+1 Open` | Tight (`~150–300 pts`) | **Zero** (`13:30` / `01:30` flatten) | Pure intraday TXF session-open edge; cleanly isolates Day Session (`08:45`) vs US-Open (`20:00`) alpha. |

### Mandatory Validation Protocol for Agent 3 & Agent 5 (Judge)
1. **Apples-to-Apples Overlapping Date Benchmark:** Whatever intraday date span Agent 1 successfully fetches for TXF `15m/1H/4H`, Agent 3 MUST evaluate `S2_Daily` and `S3_Daily` on **that exact same overlapping calendar window** alongside `M1–M4`, while also preserving the full 7-year (`2020–2026`) Daily table for macro context.
2. **Mandatory Metrics Per Strategy:**
   - Trade count `N` (IS / OOS / Full), Fill Rate (critical for `M2` limit orders!), Win Rate (gross & net), Avg Realized `R:R`, **Average `cost_r` (`cost_pts / risk_pts`)**, **Avg SL in points**, **% of exits via `SL_GAP` vs `SL` vs `TP` vs `FLATTEN/TIME_STOP`**, Net `E[R]`, Total Net `R`, Net Profit Factor, Max Drawdown (`R`).
3. **Required Stress & Ablation Tests:**
   - **Cost Stress Test:** Base (`0.025% + 2 pts`) vs Intraday Stress (`0.025% + 6 pts`). Any 15m strategy whose PF collapses below `1.15` under `+4 pts` extra slippage is **structurally fragile** and must be rejected.
   - **Strict `W_bias` Ablation:** Confirm whether `W_bias` filtering improves `M1–M4` as strongly as it improved Daily `S2/S3`.
   - **Trade Management Ablation (M3):** Raw fixed SL/TP vs LunTrading `BE @ +1.2R + 3H Stall Exit` (quantifies whether premature BE/stall exits clip winners or save drawdowns).
   - **Sample-Size Guardrail for Agent 5:** If intraday TXF data spans `< 12` months or yields `N < 30` trades for a strategy, **DO NOT promote it to replace the 7-year validated Daily SOP (`S2`/`S3`)**; at most classify it as an experimental **LTF Execution Refinement / Entry Timing Layer** pending longer OOS accumulation.

---

## 7. Sources Consulted
1. **交易倫- AT (`@LunTrading`)** — YouTube Channel & Video Metadata/Chapters: https://www.youtube.com/@LunTrading/videos
   - `聰明錢交易完整版｜1只影片讓你摸清市場節奏` (`xwsyfVf2l0k`)
   - `流動性完整版課程` (`yZoSW3DGRGI`)
   - `日內交易 | 完整版課程` (`Nud4I0679YI`)
   - `日內交易框架回測實例教學` (`yR_Za6GpnkY`)
   - `風險管理完整版｜止損、倉位計算、凱利公式` (`u0GkjP9PH1k`)
   - `《ICT交易完整系列 #1/#2/#3/#5/#9》` (`E0PF_0XLDGo`, `whJg0lgPbFo`, `7dDW8tF1cZo`, `Q371XdV3apE`)
2. **交易倫 Skool Community (`倫- 1% 黑卡俱樂部`):** https://www.skool.com/luntrading/about
3. **GoldenLine FX Independent Student Reviews of LunTrading (Feb & Dec 2026):**
   - https://goldenline-fx.com.tw/study-share/trader-ren-review-malaysia-forex-course/
   - https://goldenline-fx.com.tw/study-share/luntrading-course-7-0-update-review/
4. **The Inner Circle Trader (`@InnerCircleTrader`)** — YouTube Channel & Playlists (`2022 ICT Mentorship`, `2016–2017 Core Content`, `2023–2026 Lecture Series`): https://www.youtube.com/@InnerCircleTrader/playlists
5. **Canonical ICT Concept & Model References (2025–2026):**
   - ICT Concepts Core List & A–Z Glossary (PO3/AMD, Judas Swing, 2022 Model, Silver Bullet, IFVG, Killzones): https://www.ictkillzone.com/ict-concepts & https://www.ictkillzone.com/ict-inversion-fvg
   - CISD Mechanics & Multi-Timeframe Nesting (`Daily -> 1H CISD`, `4H -> 15m CISD`): https://fxnx.com/en/blog/cisd-vs-choch-delivery-shift-versus-structure-break & https://liquidityscan.io/blog/which-ict-scanner-should-you-use-15-scanners-matched-to-scalping-day-trading-and-swing-trading
   - ICT Inverse FVG (IFVG) Body-Close Polarity Rules: https://xbtfx.com/blog/inverse-fair-value-gap-ifvg/
   - ICT Killzones & DST Mapping: https://www.vantagemarkets.com/academy/ict-trading/
