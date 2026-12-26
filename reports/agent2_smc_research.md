# Agent 2 Report: Smart Money Concepts (SMC) Research & Quantifiable Strategy Specifications for Taiwan Index Futures (TXF)

**Prepared by:** Agent 2 (SMC Research & Strategy Extraction Specialist)  
**Target Market & Data:** Taiwan Index Futures (TXF / 台指期) — Daily K (日K) + Weekly K (週K) OHLCV & Volume (Monday–Friday bars; zero sub-minute tick data required)  
**Downstream Consumer:** Agent 3 (Python Strategy Implementation & Head-to-Head Backtesting Engine)

---

## 1. Sources Consulted & Methodological Synthesis

A systematic survey of reputable SMC/ICT practitioners, Pine Script indicator architectures, open-source Python implementations, and 2025–2026 empirical SMC validation literature was conducted. Below are the concrete sources synthesized into this specification:

| # | Source / Trader / Platform | URL | Core Concepts Extracted |
|---|---|---|---|
| 1 | **LuxAlgo** — *Smart Money Concepts (SMC)* & *Price Action Concepts™* (Pine Script Library) | https://www.luxalgo.com/library/indicator/smart-money-concepts-smc/ <br> https://www.luxalgo.com/library/indicator/luxalgo-price-action-concepts/ | Automated dual-layer structure (Internal vs. Swing BOS/CHoCH), volatility-filtered Order Blocks (ATR / cumulative mean range), FVG auto-thresholding, EQH/EQL tolerance, Premium/Discount zones, MTF Highs/Lows, volume-weighted OB mitigation. |
| 2 | **LuxAlgo Concept Library** — *Breaker Block*, *Inversion FVG (IFVG)*, *Optimal Trade Entry (OTE)*, *ICT Unicorn* | https://www.luxalgo.com/library/concept/breaker-block/ <br> https://www.luxalgo.com/library/concept/inversion-fvg/ <br> https://www.luxalgo.com/library/concept/optimal-trade-entry/ <br> https://www.luxalgo.com/library/concept/unicorn/ | Canonical ICT mathematical definitions: strict liquidity-raid Breaker vs. Mitigation Block; body-close violation for IFVG polarity flip; OTE `0.618–0.705–0.786` leg formula; Unicorn = Breaker Block ∩ FVG intersection after sweep + displacement. |
| 3 | **TTrades (TTFM)** & **ProEA Lab** — *TTrades Fractal Model (C1–C4, CISD)* & *Easy Daily Bias* | https://proea.app/en/blog/ttrades-fractal-model <br> https://www.youtube.com/watch?v=-KKuZb5Z5aU <br> https://grasp.study/courses/812e8c30-92e9-46a7-a21c-078a9ba72783/modules/598a33d4-2e0e-4c97-a2e0-7750aa08a12f/lessons/193b7bb7-4fba-4093-8013-b0fe9ca97ce3 | Mechanical 4-candle fractal sequence (`C1` liquidity range, `C2` sweep & close back inside `C1`, `C3`/`C4` expansion); **CISD** (Change in State of Delivery = close through opening price of opposing candle run); Protected Swings; `50%` wick-respect rule; PWH/PWL & PDH/PDL draws on liquidity. |
| 4 | **ICT / Backtrex** — *ICT Breaker Block*, *ICT Turtle Soup*, & *ICT OTE (0.705)* Quantitative Guides | https://backtrex.com/en/blog/ict-breaker-block-trading-guide <br> https://backtrex.com/en/blog/ict-turtle-soup-reversal-strategy <br> https://backtrex.com/en/blog/ict-ote-fibonacci-0705-level-setup-guide | Exact 20-bar high/low Turtle Soup raid + inverse BOS/FVG rules; Breaker Block body-traversal confirmation, 5–20 bar freshness window & 50-bar expiration; OTE `0.705` sweet spot + `-0.272` Fib extension target; anti-repainting `close[1]` enforcement. |
| 5 | **Flux Charts** & **Arjo / DodgysDD Community** — *Inversion Fair Value Gaps (IFVG)* & *ICT Turtle Soup* | https://www.fluxcharts.com/articles/inversion-fair-value-gaps-ifvg-explained <br> https://www.fluxcharts.com/articles/ict-turtle-soup-strategy-explained-how-to-identify-and-trade-it | Liquidity grab followed by close-through invalidation of opposing FVG (IFVG) as reversal trigger; stop placed beyond IFVG far edge; 1:2R baseline & HTF bias filtering. |
| 6 | **Marketcalls (Rajandran R)** — *Smart Money Concepts Python: BOS, CHoCH and FVG Code* (Feb 2026) | https://www.marketcalls.in/python/smart-money-concepts-smc-structures-and-fvg-a-python-tutorial.html | Bar-by-bar Python algorithm for `USE_BODY_BREAK=True` structure breaks, multi-bar confirmation, dynamic FVG mitigation tracking, OTE overlay, and **crucial Asian equity index caveat**: overnight open gaps on daily charts generate noisy FVGs unless filtered by structure and volume. |
| 7 | **joshyattridge / `smartmoneyconcepts`** (PyPI / GitHub Python Library) | https://github.com/joshyattridge/smart-money-concepts <br> https://github.com/joshyattridge/smart-money-concepts/blob/master/README.md | Standardized Python OHLCV indicator formulas: `swing_highs_lows`, `bos_choch(close_break=True)`, `fvg`, `ob` (`OBVolume = vol[t] + vol[t-1] + vol[t-2]`, volume strength ratio), `liquidity(range_percent=0.01)`, and `previous_high_low(time_frame="1W")`. |
| 8 | **Algorier** — *Smart Money Concepts Trading Strategy: A Systematic Guide to SMC* (Dec 2026) | https://algorier.com/blog/smart-money-concepts-trading-strategy/ | Formal **Concept Definition Matrix** (Inputs, Reference, Detection, Availability, Persistence, Invalidation, Priority); non-repainting pivot delay rules; empirical caution citing Tangirala (2026) and Babayans (2026) on testing SMC components cleanly against baselines and avoiding redundant stacked filters. |
| 9 | **FXNX, Velotrade, Trader Mayne (TradeZella), FMZQuant** — *Order Block / Breaker / OTE Playbooks* | https://fxnx.com/en/blog/ict-breaker-blocks-master-art-trading-failed-order-blocks <br> https://velotrade.com/blog/order-block <br> https://www.tradezella.com/strategies/structure-ote <br> https://medium.com/@FMZQuant/multi-structure-price-resonance-quantitative-strategy-order-block-and-fair-value-gap-convergence-853a1d8e1685 | Mean Threshold (50% OB/Breaker body entry), SL placement beyond liquidity sweep wick (never inside block), OB + FVG resonance, and volume-anomaly confirmation during OB/displacement creation. |

---

## 2. Core SMC Building Blocks Quantified for TXF Weekly + Daily OHLCV

To eliminate lookahead bias and subjective chart reading, **all five strategies in Section 3 share the following unified mathematical primitives**. Agent 3 should implement these once in a shared `smc_primitives.py` module.

### 2.1 Strict Non-Repainting & Multi-Timeframe Alignment Rules

1. **Weekly Bar Resampling & Lag (`W-FRI`)**:
   - Resample TXF Daily OHLCV into completed Weekly bars (`Open = first`, `High = max`, `Low = min`, `Close = last`, `Volume = sum`).
   - **Zero-Lookahead Rule**: For any Daily bar $d$ belonging to calendar week $w$, all Weekly features (Weekly BOS/CHoCH bias, Weekly Swing High/Low, Weekly Equilibrium, PWH/PWL) **MUST come strictly from completed week $w-1$ or earlier**. Never reference week $w$'s developing High, Low, Close, or Volume.
2. **Causal Swing Point Confirmation (Non-Repainting Fractals)**:
   - A Swing High at bar $k$ with lookback $L$ and confirmation right-bars $R$ satisfies:
     $$H_k = \max(H_{k-L}, \dots, H_{k+R}) \quad \text{and} \quad H_k > H_{k-j}\ (1\le j\le L),\ H_k \ge H_{k+j}\ (1\le j\le R)$$
   - A Swing Low at bar $k$ satisfies:
     $$L_k = \min(L_{k-L}, \dots, L_{k+R}) \quad \text{and} \quad L_k < L_{k-j}\ (1\le j\le L),\ L_k \le L_{k+j}\ (1\le j\le R)$$
   - **Availability Timestamp**: Swing point $k$ **only enters the active state at the close of bar $k + R$**. It must NEVER be referenced on bars $k, \dots, k + R - 1$.
   - **Default Fractal Sizes for TXF**:
     - **Weekly Swing (`W_SWING`)**: $L_W = 2, R_W = 2$ (confirmed 2 completed weeks later; captures intermediate 1–3 month Taiwan index swings).
     - **Daily Swing (`D_SWING`)**: $L_D = 3, R_D = 3$ (confirmed 3 trading days later; captures 1–3 week daily legs).
     - **Daily Minor / Internal Swing (`D_INT`)**: $L_{\text{int}} = 2, R_{\text{int}} = 2$ (for fast MSS / CISD / Breaker detection).
3. **Volatility & Volume Baselines (Daily)**:
   - True Range: $TR_t = \max(H_t - L_t,\ |H_t - C_{t-1}|,\ |L_t - C_{t-1}|)$.
   - Daily ATR: $ATR_{14,t} = \text{Wilder/EMA}_{14}(TR)_t$.
   - Candle Body: $Body_t = |C_t - O_t|$, Candle Range: $Range_t = H_t - L_t$.
   - Relative Volume: $RVOL_t = \frac{V_t}{\text{SMA}_{20}(V)_t}$ (using strictly $V_{t-19 \dots t}$ or shifted $\text{SMA}_{20}(V)_{t-1}$ — standard: $\text{SMA}_{20}(V)_t$ includes bar $t$ at bar $t$ close, which is causal for bar $t$ close decisions; alternatively $\text{SMA}_{20}(V)_{t-1}$ avoids bar $t$ inflating its own mean — **specify $\overline{V}_{20,t} = \frac{1}{20}\sum_{j=1}^{20} V_{t-j}$** so $RVOL_t = V_t / \overline{V}_{20,t}$ is cleanly standardized against the prior 20 sessions).

---

### 2.2 Multi-Timeframe (MTF) Weekly Bias & Dealing Range Primitives

On completed Weekly bars $w$:
- Maintain `last_W_SH` (most recent confirmed Weekly Swing High) and `last_W_SL` (most recent confirmed Weekly Swing Low), along with `W_trend` $\in \{+1\text{ (Bullish)},\ -1\text{ (Bearish)},\ 0\text{ (Neutral)}\}$.
- **Body-Close Structure Break (`USE_BODY_BREAK = True`)**:
  - **Bullish Break**: $C_w > \text{last\_W\_SH}$. If previous `W_trend == +1` $\rightarrow$ **Weekly Bullish BOS**; if `W_trend == -1` or `0` $\rightarrow$ **Weekly Bullish CHoCH**. Set `W_trend = +1`.
  - **Bearish Break**: $C_w < \text{last\_W\_SL}$. If previous `W_trend == -1` $\rightarrow$ **Weekly Bearish BOS**; if `W_trend == +1` or `0` $\rightarrow$ **Weekly Bearish CHoCH**. Set `W_trend = -1`.
- **Weekly Dealing Range & Premium / Discount (Equilibrium 50%)**:
  - Define the active Weekly dealing range $[W_{\text{low}}, W_{\text{high}}]$ using the most recent confirmed Weekly swing low and swing high (fallback before two swings confirm: rolling 12-week low/high):
    $$W_{\text{eq}} = \frac{W_{\text{high}} + W_{\text{low}}}{2}, \qquad W_{\text{pos}}(P) = \frac{P - W_{\text{low}}}{W_{\text{high}} - W_{\text{low}}}$$
  - **Weekly Discount**: $W_{\text{pos}}(P) \le 0.50$ (preferred for Longs; relaxed trend-following band: $\le 0.65$ so strong TXF uptrends aren't completely skipped).
  - **Weekly Premium**: $W_{\text{pos}}(P) \ge 0.50$ (preferred for Shorts; relaxed trend-following band: $\ge 0.35$).
- **Previous Week High / Low (PWH / PWL)**:
  - For all Daily bars in week $w$: $PWH_w = H_{w-1}$, $PWL_w = L_{w-1}$, $PWO_w = O_{w-1}$, $PWC_w = C_{w-1}$.
- **Weekly Candle Momentum / Secondary Alignment (Optional Tie-Breaker)**:
  - Weekly Directional Bias (`W_bias`):
    - **Bullish (`+1`)** if `W_trend == +1` (or if `W_trend == 0` and $C_{w-1} > \text{EMA}_{20}(C_W)_{w-1}$).
    - **Bearish (`-1`)** if `W_trend == -1` (or if `W_trend == 0` and $C_{w-1} < \text{EMA}_{20}(C_W)_{w-1}$).

---

### 2.3 Daily K Entry Trigger Primitives (OHLCV + Volume)

#### A. Displacement Candle (`DISP`)
A Daily candle $t$ qualifies as institutional displacement if:
- **Bullish Displacement**: $C_t > O_t$, $Body_t \ge \alpha_{\text{body}} \cdot ATR_{14,t}$ (default $\alpha_{\text{body}} = 0.80$), $\frac{Body_t}{Range_t} \ge 0.55$, and $RVOL_t \ge 1.15$.
- **Bearish Displacement**: $C_t < O_t$, $Body_t \ge \alpha_{\text{body}} \cdot ATR_{14,t}$ (default $\alpha_{\text{body}} = 0.80$), $\frac{Body_t}{Range_t} \ge 0.55$, and $RVOL_t \ge 1.15$.

#### B. Fair Value Gap (`FVG`) — Gap-Filtered for TXF Daily
Evaluated at the close of candle $t$ (forming the 3-candle sequence $t-2, t-1, t$):
- **Bullish FVG**:
  $$L_t > H_{t-2} \quad \text{and} \quad C_{t-1} > O_{t-1} \quad \text{and} \quad (L_t - H_{t-2}) \ge \theta_{\text{fvg}} \cdot ATR_{14,t}$$
  Zone: $[FVG_{\text{bot}}, FVG_{\text{top}}] = [H_{t-2},\ L_t]$, Consequent Encroachment (midpoint): $CE = \frac{FVG_{\text{top}} + FVG_{\text{bot}}}{2}$.
- **Bearish FVG**:
  $$H_t < L_{t-2} \quad \text{and} \quad C_{t-1} < O_{t-1} \quad \text{and} \quad (L_{t-2} - H_t) \ge \theta_{\text{fvg}} \cdot ATR_{14,t}$$
  Zone: $[FVG_{\text{bot}}, FVG_{\text{top}}] = [H_t,\ L_{t-2}]$.
- **TXF Gap Noise Filter**: Default $\theta_{\text{fvg}} = 0.25$ (filters tiny 5–20 pt noise gaps) and **Volume Confirmation** on the middle impulse candle $t-1$: $RVOL_{t-1} \ge 1.10$ (separates institutional displacement FVGs from thin overnight open gaps).
- **Mitigation / Invalidation**: A Bullish FVG is **fully mitigated/invalidated** once a subsequent Daily bar closes below $FVG_{\text{bot}}$ ($C_\tau < FVG_{\text{bot}}$) — at which point it flips into a **Bearish IFVG**! Mirror for Bearish FVG ($C_\tau > FVG_{\text{top}}$ $\rightarrow$ **Bullish IFVG**).

#### C. Volume-Confirmed Order Block (`OB`)
Triggered only when a **Daily BOS or CHoCH** occurs on bar $t_{\text{brk}}$ (using body-close break of confirmed `D_SWING` or `D_INT`):
- **Bullish OB**: Search backwards from $t_{\text{brk}} - 1$ to the origin swing low $t_{\text{SL}}$ (max lookback 10 bars) for the **last bearish candle** ($C_k < O_k$) before the impulsive rally. (If no bearish candle exists in that leg, use the lowest-low candle in $[t_{\text{SL}}, t_{\text{brk}}-1]$).
  - **Zone Bounds (LuxAlgo Volatility-Filtered)**: If $Range_k \le 2.0 \cdot ATR_{14,k}$, use full candle $[L_k, H_k]$; if $Range_k > 2.0 \cdot ATR_{14,k}$ (outlier spike), clip to candle body $[\min(O_k, C_k), \max(O_k, C_k)]$.
  - **Mean Threshold**: $OB_{\text{mid}} = \frac{OB_{\text{top}} + OB_{\text{bot}}}{2}$.
  - **Volume Confirmation** (adapted from `smartmoneyconcepts` `OBVolume` & LuxAlgo PAC): Require the impulse/OB cluster volume to exceed baseline, i.e. $\max(RVOL_k, RVOL_{k+1}, RVOL_{t_{\text{brk}}}) \ge 1.20$ OR 3-bar average $\frac{V_k + V_{k+1} + V_{k+2}}{3 \cdot \overline{V}_{20,k}} \ge 1.15$.
  - **Mitigation / Expiration**: Unmitigated until touched; invalidated if any subsequent bar closes below $OB_{\text{bot}}$ ($C_\tau < OB_{\text{bot}}$) or after `max_zone_age` bars (default 25 trading days).
- **Bearish OB**: Exact mirror — last bullish candle ($C_k > O_k$) prior to bearish BOS/CHoCH; invalidated if $C_\tau > OB_{\text{top}}$.

#### D. Liquidity Sweep (`SWEEP`)
Given a reference liquidity level $P_{\text{liq}}$ (such as PWL/PWH, confirmed `D_SWING` low/high, or rolling 20-day low/high excluding today):
- **Bullish Sell-Side Liquidity (SSL) Sweep** on Daily bar $t$:
  $$L_t < P_{\text{liq}} - 0.05 \cdot ATR_{14,t} \quad \text{and} \quad L_t \ge P_{\text{liq}} - 1.50 \cdot ATR_{14,t} \quad \text{and} \quad C_t > P_{\text{liq}}$$
  *(Must visibly pierce below resting stops, avoid an extreme crash breakout $>1.5\text{ ATR}$, and close cleanly back inside above $P_{\text{liq}}$.)*
- **Bearish Buy-Side Liquidity (BSL) Sweep** on Daily bar $t$:
  $$H_t > P_{\text{liq}} + 0.05 \cdot ATR_{14,t} \quad \text{and} \quad H_t \le P_{\text{liq}} + 1.50 \cdot ATR_{14,t} \quad \text{and} \quad C_t < P_{\text{liq}}$$
- **Volume Confirmation**: Sweep rejection candle (or the sweep + next bar) exhibits elevated volume ($RVOL_t \ge 1.15$) indicating active absorption/stop-run participation.

#### E. Change in State of Delivery (`CISD` — TTrades Mechanical Formula)
- **Bullish CISD** after a liquidity sweep low at bar $t_{\text{sw}}$:
  1. Identify the contiguous run of down-close candles ($C_j < O_j$) ending at or immediately leading into $t_{\text{sw}}$ (if $t_{\text{sw}}$ itself is a down-close candle, include it; if $t_{\text{sw}}$ is an up-close rejection candle, take the contiguous down-close run immediately preceding it, up to 5 bars back). Let $k_0$ be the **first** candle of that down-close run, and define $CISD_{\text{level}} = O_{k_0}$ (the open of the series).
  2. **Trigger**: Within 1 to 5 Daily bars after $t_{\text{sw}}$, the first Daily bar $t$ that **closes strictly above** $CISD_{\text{level}}$ ($C_t > O_{k_0}$) while never closing below $L_{t_{\text{sw}}}$ confirms a **Bullish CISD**.
- **Bearish CISD** after a liquidity sweep high at bar $t_{\text{sw}}$:
  1. Identify the contiguous run of up-close candles ($C_j > O_j$) leading into $t_{\text{sw}}$; set $CISD_{\text{level}} = O_{k_0}$.
  2. **Trigger**: Within 1 to 5 Daily bars, the first Daily bar $t$ that **closes strictly below** $CISD_{\text{level}}$ ($C_t < O_{k_0}$) without closing above $H_{t_{\text{sw}}}$ confirms a **Bearish CISD**.

#### F. Breaker Block (`BB`)
- **Bullish Breaker Block**:
  1. Price creates a Daily Swing Low $SL_1$, rallies to a Swing High $SH_1$ (forming a **Bearish OB** / last up-close candle cluster around $SH_1$ or down-close origin candles), then sells off **below $SL_1$** (liquidity raid: $L < SL_1$).
  2. Price then reverses impulsively and **closes above $SH_1$** (Bullish MSS/CHoCH) while closing completely above the top of the prior Bearish OB (or the last up-close candle before the raid). That broken supply zone $[BB_{\text{bot}}, BB_{\text{top}}]$ flips polarity into a **Bullish Breaker Block** (support).
- **Bearish Breaker Block**: Exact mirror — sweeps $SH_1$ ($H > SH_1$), then reverses and closes below $SL_1$ (Bearish MSS/CHoCH), flipping the violated Bullish OB at $SL_1$ into overhead resistance.

#### G. Optimal Trade Entry (`OTE`)
Given a confirmed Daily impulse leg with height $R_{\text{leg}} = H_1 - L_0 \ge 2.0 \cdot ATR_{14}$:
- **Bullish OTE** (anchored from swing low $L_0$ to displacement high $H_1$):
  $$OTE_{0.618} = H_1 - 0.618 \cdot R_{\text{leg}}, \quad OTE_{0.705} = H_1 - 0.705 \cdot R_{\text{leg}}, \quad OTE_{0.786} = H_1 - 0.786 \cdot R_{\text{leg}}$$
  Extension Target: $EXT_{-0.272} = H_1 + 0.272 \cdot R_{\text{leg}}$.
- **Bearish OTE** (anchored from swing high $H_0$ to displacement low $L_1$):
  $$OTE_{0.618} = L_1 + 0.618 \cdot R_{\text{leg}}, \quad OTE_{0.705} = L_1 + 0.705 \cdot R_{\text{leg}}, \quad OTE_{0.786} = L_1 + 0.786 \cdot R_{\text{leg}}$$
  Extension Target: $EXT_{-0.272} = L_1 - 0.272 \cdot R_{\text{leg}}$.

---

### 2.4 Standardized Backtest Execution & Intrabar Assumptions for Agent 3

To make the head-to-head comparison across all 5 strategies strictly fair:
- **Position Limit**: Max 1 open TXF position at a time per strategy (no pyramiding).
- **Signal-Bar Market Entries**: If entry is triggered at bar $t$ close (e.g., Sweep close, CISD close, IFVG close), fill at **bar $t+1$ Open** ($P_{\text{entry}} = O_{t+1}$). Skip trade if $O_{t+1}$ already gaps past the Stop-Loss or past 50% of the distance to TP1 (prevents distorted R:R from overnight gaps).
- **Limit-Order Retest Entries** (OB, Breaker/Unicorn, OTE): Pending limit order at $P_{\text{limit}}$ is active from bar $t_{\text{confirm}}+1$ for up to `max_wait_bars`.
  - Long limit fills on bar $\tau$ if $L_\tau \le P_{\text{limit}}$: fill price $= \min(O_\tau, P_{\text{limit}})$ (realistic gap-down price improvement). If $O_\tau \le SL$, **do not fill** (zone violated at open $\rightarrow$ cancel setup).
  - Short limit fills on bar $\tau$ if $H_\tau \ge P_{\text{limit}}$: fill price $= \max(O_\tau, P_{\text{limit}})$. If $O_\tau \ge SL$, cancel setup.
- **Conservative Intrabar Tie-Breaker**: If both $SL$ and $TP$ are touched inside the same Daily bar $\tau$, **assume $SL$ is hit first** (worst-case fill), unless $O_\tau$ opens beyond $TP$ (gap-through TP) or beyond $SL$ (gap-through SL fills at $O_\tau$).
- **Minimum Risk Floor**: Enforce minimum stop distance $R_{\min} = \max(0.50 \cdot ATR_{14},\ 30\text{ index pts})$ and maximum stop distance $R_{\max} = 3.50 \cdot ATR_{14}$ to filter degenerate micro-stops or blow-off volatility bars.
- **Transaction Costs (TXF)**: Agent 3 should model realistic TAIFEX TXF costs (e.g., 2 index points round-trip slippage + commission/tax equivalent, ~NT\$400–600 per large TXF contract round-trip) consistently across all strategies.

---

## 3. Five Concrete, Fully Quantifiable SMC Strategies for Head-to-Head Backtesting

The five strategies below span the full spectrum of modern SMC/ICT trading — from trend continuation to liquidity-trap reversal, fractal delivery confirmation, structural role-flip, and deep retracement inversion — while remaining 100% deterministic on TXF Daily + Weekly OHLCV data.

| ID | Strategy Name | Core Archetype | Primary Inspiration | Entry Mechanism |
|---|---|---|---|---|
| **S1** | `MTF_VolOB_FVG` | Trend Continuation (Pullback) | LuxAlgo SMC + ICT Displacement | Limit retest of Volume-Confirmed OB + FVG overlap |
| **S2** | `ICT_TurtleSoup_Sweep` | Liquidity-Trap Reversal | ICT Turtle Soup + Volume Absorption | Market (`t+1 Open`) after PWL/PWH or 20D SSL/BSL sweep & reclaim |
| **S3** | `TTrades_WeeklyDaily_CISD` | MTF Fractal Reversal / Continuation | TTrades Fractal Model (`C1–C2–C3` + `CISD`) | Market (`t+1 Open`) on Daily CISD close after Weekly/Daily sweep |
| **S4** | `ICT_Unicorn_BreakerFVG` | Structural Role-Flip (Breaker) | ICT Unicorn Model + Backtrex Breaker | Limit retest of Breaker Block ∩ FVG overlap after sweep + MSS |
| **S5** | `MTF_OTE_IFVG_Shift` | Deep Retracement + Imbalance Flip | ICT OTE (`0.618–0.786`) + Arjo/DodgysDD IFVG | Market (`t+1 Open`) on Daily IFVG flip or rejection inside OTE zone |

---

### Strategy 1 (`S1`): Weekly-Biased Volume Order Block + FVG Displacement Retest (`MTF_VolOB_FVG`)

**Hypothesis:** Institutional impulses on TXF leave behind high-volume Order Blocks paired with Fair Value Gaps in the direction of the completed Weekly structure. When Daily price retraces into an unmitigated OB/FVG zone on contracting volume, resuming with the Weekly trend yields high reward-to-risk continuation trades.

1. **Weekly Bias Filter (Completed Week $w-1$)**:
   - **Longs allowed** iff `W_bias == +1` (latest confirmed Weekly BOS/CHoCH is bullish; fallback before first break: $C_{w-1} > \text{EMA}_{20}(C_W)_{w-1}$) **AND** Daily signal close is not overbought in Weekly range: $W_{\text{pos}}(C_t) \le 0.70$ (strict variant: $\le 0.50$ Discount).
   - **Shorts allowed** iff `W_bias == -1` **AND** $W_{\text{pos}}(C_t) \ge 0.30$ (strict variant: $\ge 0.50$ Premium).
2. **Daily Setup & Entry Trigger**:
   - **Step A (BOS/CHoCH + Displacement)**: On Daily bar $t$, price closes beyond the latest confirmed Daily swing (`D_INT`, $L=2, R=2$) in the Weekly bias direction:
     - Long: $C_t > \text{last\_D\_SH}$ (Bullish BOS/CHoCH).
     - Short: $C_t < \text{last\_D\_SL}$ (Bearish BOS/CHoCH).
   - **Step B (FVG + Volume Confirmation)**: Within bars $[t-2, t]$, at least one valid **FVG** forms in the bias direction (gap size $\ge 0.25 \cdot ATR_{14,t}$) **AND** displacement volume passes: $\max(RVOL_{t-1}, RVOL_t) \ge 1.20$.
   - **Step C (Order Block Identification)**: Identify the Bullish/Bearish **OB** candle $k$ (last opposing candle within 8 bars prior to the break) using the LuxAlgo volatility-clipped bounds $[OB_{\text{bot}}, OB_{\text{top}}]$.
   - **Step D (Limit Entry Zone)**:
     - Long Limit Entry $P_{\text{entry}}$:
       - If the FVG overlaps or touches the OB, place limit at $\max(OB_{\text{top}},\ FVG_{\text{bot}})$ (top of OB / bottom of FVG confluence) or $OB_{\text{top}}$; specifically set $P_{\text{entry}} = OB_{\text{top}}$ (conservative: $OB_{\text{mid}}$). Default: **$OB_{\text{top}}$ for Longs / $OB_{\text{bot}}$ for Shorts** (higher fill rate on Daily TXF).
     - **Low-Volume Pullback Check (Optional Filter A/B)**: Optionally verify pullback bar prior to fill had $V_{\tau-1} < V_{t_{\text{brk}}}$ (retracement volume weaker than impulse volume).
3. **Stop-Loss Placement**:
   - **Long**: $SL = OB_{\text{bot}} - 0.25 \cdot ATR_{14, t}$ (below OB low + volatility buffer).
   - **Short**: $SL = OB_{\text{top}} + 0.25 \cdot ATR_{14, t}$ (above OB high + volatility buffer).
   - Reject setup if $|P_{\text{entry}} - SL| < R_{\min}$ or $> R_{\max}$.
4. **Take-Profit Rules**:
   - Let $R = |P_{\text{entry}} - SL|$.
   - **Primary Option (Fixed R:R — baseline)**: Single exit at **$TP = 2.5R$** (test grid: `2.0R`, `2.5R`, `3.0R`).
   - **Structural Liquidity Target Option (Scaled)**: Take 50% at $TP_1 = 1.5R$ (move SL to breakeven $P_{\text{entry}}$), remaining 50% at nearest unmitigated external liquidity (`max(last_D_SH, PWH)` for Longs; `min(last_D_SL, PWL)` for Shorts, capped/floored at $3.0R$ if closer than $2.0R$).
5. **Trade Management / Expiration / Invalidation**:
   - **Pending Limit Expiration**: Cancel unfilled OB limit order after `max_wait = 15` trading days, OR immediately if `W_bias` flips, OR if price rallies $> 2.0R$ away from $OB_{\text{top}}$ before retesting (missed move).
   - **Max Holding Period**: Force exit at bar close after `max_hold = 20` trading days (1 trading month / TXF contract rollover horizon).
   - **Early Invalidation**: Exit at next open if a completed Weekly bar triggers an opposing Weekly CHoCH.

---

### Strategy 2 (`S2`): ICT Turtle Soup — Weekly & 20-Day Liquidity Sweep + Volume Absorption (`ICT_TurtleSoup_Sweep`)

**Hypothesis:** Breakout stops cluster tightly above Previous Week High (`PWH`) / 20-day high (`BSL`) and below Previous Week Low (`PWL`) / 20-day low (`SSL`). When TXF spikes beyond these levels on elevated volume but fails to close outside—reclaiming back inside the range—trapped breakout participants fuel a sharp mean-reverting expansion toward opposing liquidity.

1. **Weekly Bias & Context Filter (Completed Week $w-1$)**:
   - **Two testable modes** (Agent 3 runs baseline Trend-Aligned mode and compares against Counter-Trend/Range mode):
     - **Baseline (HTF-Aligned / Zone-Filtered)**:
       - **Long Sweep**: Allowed if `W_bias == +1` **OR** price is in deep Weekly Discount ($W_{\text{pos}}(L_t) \le 0.35$).
       - **Short Sweep**: Allowed if `W_bias == -1` **OR** price is in deep Weekly Premium ($W_{\text{pos}}(H_t) \ge 0.65$).
2. **Daily Setup & Entry Trigger**:
   - Define Liquidity Pools on Daily bar $t$ (strictly prior bars, zero lookahead):
     - $SSL_t = \min\big(PWL_w,\ \min(L_{t-20}, \dots, L_{t-1})\big)$ — or check either **20-day low** $L^{(20)}_{t-1} = \min(L_{t-20 \dots t-1})$ OR **$PWL_w$** (explicitly: trigger if bar $t$ sweeps $L^{(20)}_{t-1}$ OR sweeps $PWL_w$ provided the prior bar $t-1$ closed above that level).
     - $BSL_t$: exact mirror using $H^{(20)}_{t-1} = \max(H_{t-20 \dots t-1})$ or $PWH_w$.
   - **Long Entry Condition (at bar $t$ close)**:
     1. **Prior Inside State**: $C_{t-1} \ge P_{\text{SSL}}$ (price was not already broken down below the pool).
     2. **Liquidity Raid**: $L_t \le P_{\text{SSL}} - 0.05 \cdot ATR_{14,t}$ **AND** $L_t \ge P_{\text{SSL}} - 1.50 \cdot ATR_{14,t}$ (clean stop run, not a limit-down crash).
     3. **Reclaim Close**: $C_t > P_{\text{SSL}}$ **AND** lower-wick rejection quality: $\frac{C_t - L_t}{H_t - L_t} \ge 0.45$ (closes in upper 55% of bar's range).
     4. **Volume Absorption Confirmation**: $RVOL_t \ge 1.20$ (above-average volume confirming institutional absorption of stopped-out longs).
     5. **Execution**: Enter Long at **bar $t+1$ Open**.
   - **Short Entry Condition (at bar $t$ close)**:
     1. $C_{t-1} \le P_{\text{BSL}}$.
     2. $H_t \ge P_{\text{BSL}} + 0.05 \cdot ATR_{14,t}$ **AND** $H_t \le P_{\text{BSL}} + 1.50 \cdot ATR_{14,t}$.
     3. $C_t < P_{\text{BSL}}$ **AND** $\frac{H_t - C_t}{H_t - L_t} \ge 0.45$ (closes in lower 55% of bar's range).
     4. $RVOL_t \ge 1.20$.
     5. **Execution**: Enter Short at **bar $t+1$ Open**.
3. **Stop-Loss Placement**:
   - **Long**: $SL = L_t - 0.15 \cdot ATR_{14,t}$ (strictly beyond the sweep wick low).
   - **Short**: $SL = H_t + 0.15 \cdot ATR_{14,t}$ (strictly beyond the sweep wick high).
   - Guardrail: Skip trade if $O_{t+1} \le SL$ (Long) or $O_{t+1} \ge SL$ (Short), or if $|O_{t+1} - SL| > 2.5 \cdot ATR_{14,t}$.
4. **Take-Profit Rules**:
   - Let $R = |P_{\text{entry}} - SL|$.
   - **Baseline Fixed R:R**: $TP = 2.0R$ (test grid: `1.5R`, `2.0R`, `2.5R`, `3.0R`).
   - **Opposing Liquidity Target Option**:
     - Long TP = $\max\big(P_{\text{entry}} + 1.8R,\ \min(PWH_w \text{ or } H^{(20)}_{t-1},\ P_{\text{entry}} + 3.5R)\big)$ — aims for the opposing range liquidity pool while guaranteeing at least `1.8R` minimum expectancy.
     - Optional partial: 50% off at $1.0R$ (or 50% midpoint of 20-day range), move SL to breakeven, trail remainder to opposing liquidity.
5. **Trade Management / Max Holding / Invalidation**:
   - **Max Holding Period**: `max_hold = 12` trading days (Turtle Soup reversals are fast expansions; stalled trades lose edge).
   - **Failure Invalidation**: If a Daily candle closes back below $P_{\text{SSL}}$ (for Longs) or above $P_{\text{BSL}}$ (for Shorts) within the first 3 days after entry without hitting SL, optionally exit at next open (early thesis-failure cut; Agent 3 can toggle `early_reclaim_fail=True/False`).

---

### Strategy 3 (`S3`): TTrades Weekly–Daily Fractal Model (`C2` Sweep + Daily `CISD`) (`TTrades_WeeklyDaily_CISD`)

**Hypothesis:** Directly adapts TTrades' mechanical Fractal Model (`C1–C2–C3` + `CISD`) to the Weekly–Daily timeframe pair. A sweep of a key Weekly/Daily liquidity point (`C1` low/high) is NOT traded blindly on the sweep bar alone; instead, the trader waits for a **Daily Change in State of Delivery (`CISD`)** — a Daily body close back through the opening price of the opposing candle series — confirming that institutional order flow has genuinely shifted before riding the `C3`/`C4` expansion.

1. **Weekly Bias & POI Filter (Completed Week $w-1 = C_1$)**:
   - Completed Week $w-1$ defines `C1` with liquidity boundaries $PWH_w = H_{w-1}$ and $PWL_w = L_{w-1}$.
   - **Directional Filter**:
     - **Longs**: Allowed when `W_bias == +1` **OR** when Week $w-1$ closed inside/rejected an unmitigated Weekly Bullish FVG / Weekly Discount ($W_{\text{pos}}(C_{w-1}) \le 0.50$).
     - **Shorts**: Allowed when `W_bias == -1` **OR** when Week $w-1$ closed inside/rejected an unmitigated Weekly Bearish FVG / Weekly Premium ($W_{\text{pos}}(C_{w-1}) \ge 0.50$).
2. **Daily Setup & Entry Trigger (`C2` Sweep $\rightarrow$ Daily `CISD` Close)**:
   - **Step A (Liquidity Sweep / Protected Swing Anchor on bar $t_{\text{sw}}$)**:
     - **Bullish Sweep**: A Daily bar $t_{\text{sw}}$ sweeps **either** $PWL_w$ ($L_{t_{\text{sw}}} < PWL_w$) **or** the latest confirmed Daily swing low `last_D_SL` ($L_{t_{\text{sw}}} < \text{last\_D\_SL}$). Record the protected swing low $P_{\text{prot}} = L_{t_{\text{sw}}}$.
     - **Bearish Sweep**: Mirror — sweeps $PWH_w$ or `last_D_SH`. Record $P_{\text{prot}} = H_{t_{\text{sw}}}$.
   - **Step B (CISD Level Calculation)**:
     - **Bullish**: Find the contiguous sequence of down-close Daily candles ($C_j < O_j$) immediately forming the sweep into $t_{\text{sw}}$ (walk backwards from $t_{\text{sw}}$ while $C_j < O_j$; if $t_{\text{sw}}$ is itself up-close, start walking backwards from $t_{\text{sw}}-1$, max 5 bars). Let $k_0$ be the **first** candle of that bearish delivery run. Set $CISD_{\text{lvl}} = O_{k_0}$. *(Fallback if no bearish candle in last 3 bars: $CISD_{\text{lvl}} = H_{t_{\text{sw}}-1}$.)*
     - **Bearish**: Mirror using contiguous up-close candles ($C_j > O_j$); set $CISD_{\text{lvl}} = O_{k_0}$.
   - **Step C (Daily CISD Confirmation Trigger on bar $t \in [t_{\text{sw}}, t_{\text{sw}} + 4]$)**:
     - **Long Trigger**: First Daily bar $t$ (same day as sweep or within 4 bars after) where:
       1. $C_t > CISD_{\text{lvl}}$ (strict body close above opening price of down-close delivery run).
       2. Minimum low between $t_{\text{sw}}$ and $t$ holds protected low: $\min(L_{t_{\text{sw}} \dots t}) = P_{\text{prot}}$ (or update $P_{\text{prot}}$ if bar $t_{\text{sw}}+1$ made a slightly lower wick before closing above $CISD_{\text{lvl}}$).
       3. **Volume Confirmation**: $RVOL_t \ge 1.10$ (CISD close backed by above-average participation).
       4. **TTrades 50% Wick Filter (Continuation Quality)**: On the sweep bar $t_{\text{sw}}$, if a massive lower wick formed ($> 1.5 \cdot ATR_{14}$), require $C_t$ to hold above the 50% midpoint of the sweep bar's lower wick.
     - **Short Trigger**: Exact mirror ($C_t < CISD_{\text{lvl}}$, $RVOL_t \ge 1.10$).
     - **Execution**: Enter at **bar $t+1$ Open**.
3. **Stop-Loss Placement**:
   - **Long**: $SL = P_{\text{prot}} - 0.15 \cdot ATR_{14,t}$ (below the protected swing low).
   - **Short**: $SL = P_{\text{prot}} + 0.15 \cdot ATR_{14,t}$ (above the protected swing high).
4. **Take-Profit Rules**:
   - Let $R = |P_{\text{entry}} - SL|$.
   - **Baseline Target**: $TP = 2.0R$ (TTrades explicitly specifies "Target 2R minimum" from protected swing).
   - **C1-Range / Liquidity Draw Option**:
     - Long Primary Target: $PWH_w$ (far side of C1 Weekly candle) if $(PWH_w - P_{\text{entry}}) \ge 1.8R$; otherwise next unmitigated Daily Swing High or fixed $2.5R$.
     - Short Primary Target: $PWL_w$ if $(P_{\text{entry}} - PWL_w) \ge 1.8R$; otherwise next unmitigated Daily Swing Low or fixed $2.5R$.
   - **Trailing / C4 Expansion Option**: Take 50% at $1.5R$, move SL to breakeven, trail remainder using 3-day lowest low (Long) / 3-day highest high (Short) to capture multi-day `C3–C4` expansion runs.
5. **Trade Management / Max Holding / Invalidation**:
   - **CISD Setup Window**: If CISD does not trigger within 4 Daily bars of $t_{\text{sw}}$, discard the sweep setup.
   - **Max Holding Period**: `max_hold = 15` trading days.
   - **Protected Swing Rule**: Never widen stop; if a subsequent Daily bar closes past the 50% midpoint of the CISD confirmation candle's body against the trade AND $RVOL > 1.3$, optionally tighten SL to break-even/half-risk.

---

### Strategy 4 (`S4`): ICT Unicorn — Volume-Confirmed Breaker Block + FVG Overlap (`ICT_Unicorn_BreakerFVG`)

**Hypothesis:** When an Order Block fails after a liquidity sweep and gets impulsively overrun with displacement + high volume, trapped counter-trend traders create a potent role-flip zone (Breaker Block). Requiring an overlapping or contiguous Fair Value Gap (ICT "Unicorn" confluence) isolates the highest-conviction structural shifts on TXF Daily charts.

1. **Weekly Bias Filter (Completed Week $w-1$)**:
   - **Longs**: `W_bias == +1` **OR** Weekly price is in Discount ($W_{\text{pos}}(C_{w-1}) \le 0.45$, allowing Unicorn setups to catch major Weekly bottoms early).
   - **Shorts**: `W_bias == -1` **OR** Weekly price is in Premium ($W_{\text{pos}}(C_{w-1}) \ge 0.55$).
2. **Daily Setup & Entry Trigger**:
   - **Step A (Liquidity Raid + Prior Swing Sequence — Bullish Unicorn)**:
     1. Identify two recent confirmed internal/swing points: a Swing Low $SL_1$ followed by a Swing High $SH_1$ (using `D_INT`, $L=2, R=2$).
     2. **Stop Run**: Price sells off below $SL_1$ ($L_{\text{raid}} < SL_1$), creating a lower low $SL_2$ (liquidity raid).
     3. **Failed Zone (Breaker Candidate)**: Identify the last up-close candle (or swing-high candle cluster, max 2 bars) at $SH_1$ — OR equivalently the **Bearish Order Block** that initiated the down-leg from $SH_1$ into $SL_2$. Define its zone $[BB_{\text{bot}}, BB_{\text{top}}]$ (using full candle range clipped to body if $> 2.0 \cdot ATR_{14}$).
   - **Step B (Displacement MSS + Breaker Activation on bar $t_{\text{mss}}$)**:
     1. Within 12 bars of $SL_2$, a Daily bar $t_{\text{mss}}$ **closes strictly above $SH_1$** ($C_{t_{\text{mss}}} > SH_1$) AND **closes above $BB_{\text{top}}$** ($C_{t_{\text{mss}}} > BB_{\text{top}}$).
     2. **Volume & Displacement Check**: At least one candle in the reversal leg $[t_{SL_2}, t_{\text{mss}}]$ satisfies $Body \ge 0.75 \cdot ATR_{14}$ AND $RVOL \ge 1.20$.
   - **Step C (Unicorn FVG Overlap)**:
     1. The reversal leg $[t_{SL_2}, t_{\text{mss}}+1]$ creates at least one valid **Bullish FVG** $[FVG_{\text{bot}}, FVG_{\text{top}}]$ (gap size $\ge 0.20 \cdot ATR_{14}$).
     2. **Overlap / Proximity Rule**:
        - **Strict Unicorn**: $[BB_{\text{bot}}, BB_{\text{top}}] \cap [FVG_{\text{bot}}, FVG_{\text{top}}] \neq \emptyset$. Set Unicorn Zone $[U_{\text{bot}}, U_{\text{top}}] = [\max(BB_{\text{bot}}, FVG_{\text{bot}}),\ \min(BB_{\text{top}}, FVG_{\text{top}})]$, and place Limit Buy at $U_{\text{top}}$ (or midpoint $\frac{U_{\text{bot}}+U_{\text{top}}}{2}$).
        - **Relaxed Breaker+FVG Fallback** (configurable flag `strict_overlap=False` to compare trade count vs. win rate): If FVG does not strictly intersect BB but sits within $0.50 \cdot ATR_{14}$ of BB, place Limit Buy at $BB_{\text{top}}$ (or Breaker 50% Mean Threshold $\frac{BB_{\text{bot}}+BB_{\text{top}}}{2}$).
   - **Bearish Unicorn**: Exact mirror — sweeps $SH_1$ ($H_{\text{raid}} > SH_1$), reverses and closes below $SL_1$ & below the prior Bullish OB at $SL_1$ ($C_{t_{\text{mss}}} < BB_{\text{bot}}$) with Bearish FVG overlap; Limit Sell at $U_{\text{bot}}$ (or $BB_{\text{bot}}$).
3. **Stop-Loss Placement**:
   - **Two testable stop conventions** (per FXNX & LuxAlgo):
     - **Baseline (Tight Breaker Invalidation)**: Long $SL = \min(BB_{\text{bot}}, FVG_{\text{bot}}) - 0.25 \cdot ATR_{14}$; Short $SL = \max(BB_{\text{top}}, FVG_{\text{top}}) + 0.25 \cdot ATR_{14}$.
     - **Conservative (Beyond Raid Extreme)**: Long $SL = SL_2 - 0.15 \cdot ATR_{14}$; Short $SL = SH_2 + 0.15 \cdot ATR_{14}$ (only if distance $\le 3.0 \cdot ATR_{14}$).
4. **Take-Profit Rules**:
   - Let $R = |P_{\text{entry}} - SL|$.
   - **Baseline**: **$TP = 2.5R$** (Backtrex 36-month index backtest achieved optimal PF around 1:2.3–1:3.0R on NQ/NAS100).
   - **Scaled Option**: 50% at $2.0R$ (move SL to BE), 50% at $3.5R$ or next major Daily Swing High/Low.
5. **Trade Management / Expiration / Invalidation**:
   - **Breaker Freshness Expiration** (per Backtrex empirical rule): Cancel unfilled limit order after `max_wait = 20` trading days (stale breakers lose institutional relevance after ~20–50 bars), OR immediately if price closes completely back through the breaker before a clean entry (`C < BB_bot` for Longs / `C > BB_top` for Shorts).
   - **Max Holding Period**: `max_hold = 20` trading days.

---

### Strategy 5 (`S5`): Weekly Structure + Daily OTE (`0.618–0.786`) + IFVG / Rejection Confirmation (`MTF_OTE_IFVG`)

**Hypothesis:** Combining ICT's deep-discount retracement band (**Optimal Trade Entry: `0.618–0.786`, midpoint `0.705`**) with **Inversion Fair Value Gap (IFVG)** / confirmation-close timing eliminates catching falling knives on blind Fibonacci limits while capturing the tight-stop, high-R:R institutional re-accumulation leg aligned with Weekly market structure.

1. **Weekly Bias Filter (Completed Week $w-1$)**:
   - **Longs**: `W_bias == +1` (strictly trade WITH confirmed Weekly uptrend).
   - **Shorts**: `W_bias == -1` (strictly trade WITH confirmed Weekly downtrend).
2. **Daily Setup & Entry Trigger**:
   - **Step A (Identify Confirmed Daily Impulse Leg)**:
     - **Long**: After a Daily Bullish BOS or CHoCH (`D_SWING`, $L=3, R=3$, or `D_INT` $L=2, R=2$), anchor $L_0$ at the origin Swing Low and $H_1$ at the confirmed post-break Swing High.
     - Require legitimate displacement leg: $R_{\text{leg}} = H_1 - L_0 \ge 2.0 \cdot ATR_{14}$ AND max volume during the leg $[L_0 \to H_1]$ satisfies $\max(RVOL) \ge 1.20$.
     - Compute OTE Band:
       $$OTE_{0.618} = H_1 - 0.618 \cdot R_{\text{leg}}, \qquad OTE_{0.705} = H_1 - 0.705 \cdot R_{\text{leg}}, \qquad OTE_{0.786} = H_1 - 0.786 \cdot R_{\text{leg}}$$
     - **Short**: Mirror from Swing High $H_0$ down to confirmed Swing Low $L_1$ ($R_{\text{leg}} = H_0 - L_1 \ge 2.0 \cdot ATR_{14}$).
   - **Step B (Retracement Into OTE Band)**:
     - Price must pull back into the OTE zone without breaking leg origin $L_0$ (Long) or $H_0$ (Short):
       - **Long**: On bar $t$ (or within last 3 bars $[t-3, t]$), $\min(L_{t-3 \dots t}) \le OTE_{0.618}$ **AND** $\min(L_{t-3 \dots t}) > L_0$ (strictly inside Discount & above invalidation origin).
       - **Short**: $\max(H_{t-3 \dots t}) \ge OTE_{0.618}$ **AND** $\max(H_{t-3 \dots t}) < H_0$.
   - **Step C (Entry Confirmation — Two Testable Modes)**:
     - **Mode A (Confirmation Entry — Primary: IFVG Flip OR Bullish Rejection Engulfing)**:
       - **Long Trigger** on Daily bar $t$ (after touching OTE band):
         - **(i) Bullish IFVG**: An opposing **Bearish FVG** formed during the pullback from $H_1$ is violated by bar $t$'s close ($C_t > \text{BearFVG}_{\text{top}}$), **OR**
         - **(ii) Rejection Confirmation Close**: $C_t > O_t$, $C_t > H_{t-1}$ (closes above prior day's high — micro-MSS/engulfing), AND $C_t \ge OTE_{0.786}$, backed by volume $RVOL_t \ge 1.05$.
       - Enter Long at **bar $t+1$ Open**.
       - **Short Trigger**: Exact mirror (Bullish pullback FVG closed below $\rightarrow$ Bearish IFVG, OR bearish close $C_t < O_t$ and $C_t < L_{t-1}$ with $RVOL_t \ge 1.05$).
     - **Mode B (Pure Limit OTE at `0.705` — Benchmark Variant)**:
       - Place resting Limit Buy at $OTE_{0.705}$ (or Limit Sell at bearish $OTE_{0.705}$) immediately after $H_1$/$L_1$ confirms, requiring an unmitigated Daily OB or FVG to overlap $[OTE_{0.786}, OTE_{0.618}]$. *(Agent 3 can compare Mode A Confirmation vs. Mode B Limit `0.705` directly!)*
3. **Stop-Loss Placement**:
   - **Long**: $SL = \min(L_{\text{pullback}},\ OTE_{0.786}) - 0.20 \cdot ATR_{14,t}$, capped no deeper than $L_0 - 0.15 \cdot ATR_{14,t}$ (structural leg origin invalidation).
   - **Short**: $SL = \max(H_{\text{pullback}},\ OTE_{0.786}) + 0.20 \cdot ATR_{14,t}$, capped no higher than $H_0 + 0.15 \cdot ATR_{14,t}$.
4. **Take-Profit Rules**:
   - **ICT Canonical Fib Targets**:
     - **TP1 (50% Partial)**: Old impulse extreme ($H_1$ for Longs / $L_1$ for Shorts), move SL to breakeven.
     - **TP2 (50% Final)**: ICT Fibonacci `-0.272` extension ($EXT_{-0.272} = H_1 + 0.272 \cdot R_{\text{leg}}$ for Longs; $L_1 - 0.272 \cdot R_{\text{leg}}$ for Shorts).
   - **Fixed R:R Comparison Target**: Single exit at **$TP = 2.5R$** (test grid: `2.0R`, `2.5R`, `3.0R`) so Agent 3 can isolate entry edge vs. exit design.
5. **Trade Management / Max Holding / Invalidation**:
   - **Leg Expiration**: If price breaks above $H_1$ (Long) or below $L_1$ (Short) *before* retracing to $OTE_{0.618}$, cancel the old OTE anchor and wait for the new leg's swing extreme to confirm. Expire pending leg after `max_wait = 25` trading days.
   - **Origin Invalidation**: If any bar closes below $L_0$ (Long) or above $H_0$ (Short), immediately invalidate the OTE setup.
   - **Max Holding Period**: `max_hold = 25` trading days (swing-level trend continuation target).

---

## 4. Implementation Blueprint & Parameter Sensitivity Matrix for Agent 3

### 4.1 Recommended Head-to-Head Evaluation Protocol

Drawing on the quantitative SMC testing methodology in Algorier (2026), Marketcalls (2026), and Backtrex (2026), Agent 3 should evaluate all 5 strategies under an identical harness:
1. **Shared Baselines**: Compare all 5 SMC strategies against (a) **TXF Buy & Hold** and (b) a **Simple Weekly-Trend Moving Average Baseline** (e.g., Weekly Close > 20W EMA) to verify whether the SMC entry triggers add true timing/risk-adjusted alpha (Sharpe, Calmar, Profit Factor, Max Drawdown) beyond the Weekly trend filter alone.
2. **Ablation Check (Volume & Weekly Filter Value-Add)**: For the top 2 strategies, run an ablation test toggling:
   - `use_weekly_bias = True vs. False`
   - `use_volume_filter = True vs. False`
   This directly quantifies whether Weekly MTF structure and TXF Volume confirmation genuinely improve expectancy and drawdown.
3. **Out-of-Sample / Walk-Forward Split**: Reserve the most recent ~25–30% of the TXF dataset as strict out-of-sample (OOS) validation and report In-Sample vs. OOS metrics side-by-side to guard against backtest overfitting.

### 4.2 Compact Parameter Summary Table (Defaults & Sensitivity Grid)

| Strategy | Weekly Bias | Daily Core Trigger | Volume Filter (`RVOL`) | Stop-Loss Formula | Default TP | Sensitivity Grid for Agent 3 |
|---|---|---|---|---|---|---|
| **S1: `MTF_VolOB_FVG`** | `W_bias` + $W_{\text{pos}} \le 0.70 / \ge 0.30$ | `D_INT` BOS/CHoCH + FVG ($\ge 0.25$ ATR) + OB limit retest | $\max(RVOL_{t-1,t}) \ge 1.20$ | Beyond OB extreme $\pm 0.25\text{ ATR}$ | `2.5R` (or `1.5R` / Liquidity) | `RVOL`: `[1.0, 1.2, 1.4]`; `TP_R`: `[2.0, 2.5, 3.0]`; `entry`: `[OB_edge, OB_mid]` |
| **S2: `ICT_TurtleSoup_Sweep`** | `W_bias` or Extreme $W_{\text{pos}}$ ($\le 0.35 / \ge 0.65$) | Sweep of `PWL/PWH` or `20D Low/High` + Close back inside + wick $\ge 45\%$ | $RVOL_t \ge 1.20$ | Beyond sweep wick $\pm 0.15\text{ ATR}$ | `2.0R` (or Opposing Liq) | `lookback`: `[10, 20]`; `RVOL`: `[1.0, 1.2, 1.5]`; `TP_R`: `[1.5, 2.0, 2.5]` |
| **S3: `TTrades_WeeklyDaily_CISD`** | `W_bias` or Weekly Discount/Premium | Sweep of `PWL/PWH` or `D_SWING` + Daily `CISD` body close within 4 bars | $RVOL_t \ge 1.10$ | Beyond protected sweep $\pm 0.15\text{ ATR}$ | `2.0R` (or `C1` far side / trail) | `cisd_window`: `[3, 4, 5]`; `RVOL`: `[1.0, 1.1, 1.3]`; `TP_R`: `[2.0, 2.5, 3.0]` |
| **S4: `ICT_Unicorn_BreakerFVG`** | `W_bias` or Discount/Premium ($\le 0.45 / \ge 0.55$) | Raid $SL_1$/$SH_1$ + Displacement MSS + Breaker Block ∩ FVG limit retest | Leg $\max(RVOL) \ge 1.20$ | Beyond Breaker/FVG $\pm 0.25\text{ ATR}$ | `2.5R` (or `2.0R` / `3.5R` split) | `strict_overlap`: `[True, False]`; `TP_R`: `[2.0, 2.5, 3.0]`; `max_wait`: `[15, 20]` |
| **S5: `MTF_OTE_IFVG`** | Strict `W_bias` (`+1` / `-1`) | Confirmed leg ($\ge 2$ ATR) $\rightarrow$ retrace into `[0.618, 0.786]` + IFVG flip or rejection close | Leg $\ge 1.20$; confirm $\ge 1.05$ | Beyond pullback/0.786 $\pm 0.20\text{ ATR}$ (cap $L_0$/$H_0$) | `TP1=H1/L1`, `TP2=-0.272` (or `2.5R`) | `mode`: `[Confirm_IFVG, Limit_0.705]`; `leg_atr`: `[1.5, 2.0]`; `TP_R`: `[2.0, 2.5, 3.0]` |

### 4.3 Critical Pitfalls for Agent 3 to Avoid in Python Code

1. **No Future-Peek in Pivots**: Never use `scipy.signal.argrelextrema` or centered rolling windows directly on the signal index without shifting availability forward by `+R` bars.
2. **No In-Progress Weekly Data**: Map Daily date `d` to Weekly data using `merge_asof(..., direction='backward', allow_exact_matches=False)` on Friday week-end timestamps (or `weekly_df.shift(1)` indexed by week start Monday).
3. **Handle TXF Overnight Gaps Realistically**: Always check `Open` against `SL`, `TP`, and `Limit` prices before checking `High`/`Low` on each Daily bar.
4. **Track Minimum Trade Count**: Report total trades, long/short breakdown, win rate, profit factor, average R, Sharpe ratio, max drawdown (in points and %), and annualized return across each strategy so Agent 4/5 can judge both statistical significance and practical tradability.
