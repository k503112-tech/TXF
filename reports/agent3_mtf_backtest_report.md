# Agent 3 Quantitative MTF Backtest Report: `@LunTrading` & `@InnerCircleTrader` (4H / 1H / 15m) vs. 7-Year Validated Daily TXF SOP

**Prepared by:** Agent 3 (Python Quantitative MTF Backtester)  
**Date:** 2026-12-27  
**Instrument:** Taiwan Index Futures (`TXF`, 台指期近一, Authentic Unadjusted Monthly-Stitched Full Session: Day `08:45–13:45` + Night `15:00–05:00` UTC+8)  
**Evaluation Window (100% Calendar Parity with Daily SOP):**
- **Full Sample:** `2020-01-02` to `2026-12-24 13:45:00` (`6.98` years; `1,696` Daily, `360` Weekly, `10,130` 4H, `32,060` 1H, `128,157` 15m bars)
- **In-Sample (IS):** `2020-01-02` to `2023-12-31` (`3.99` years)
- **Out-of-Sample (OOS):** `2024-01-01` to `2026-12-24` (`2.98` years)
- **Excluded Incomplete Live Session:** `2026-12-24 15:00` – `2026-12-25 04:45` (holiday night session belonging to `2026-12-28`)

**Deliverables & Artifacts:**
- Backtest Engine: [`mtf_backtest.py`](file:///home/antigravity/txf_smc_agents/backtest/mtf_backtest.py)
- Structured JSON Results: [`mtf_backtest_results.json`](file:///home/antigravity/txf_smc_agents/backtest/mtf_backtest_results.json)
- Equity Curve & Cost-Sensitivity Chart: [`mtf_comparison_equity_curves.png`](file:///home/antigravity/txf_smc_agents/charts/mtf_comparison_equity_curves.png)

---

## 1. Executive Verdict (100% Candid, Data-Driven Truth)

> **Bottom Line:** **NO** `4H`, `1H`, or `15m` strategy beats our validated 7-year Daily/Weekly TXF SOP (`S2_ICT_TurtleSoup_Sweep` & `S3_TTrades_WeeklyDaily_CISD`) on per-trade expectancy (`E[R]`), Profit Factor (`PF`), Max Drawdown (`MaxDD`), Calmar ratio, or transaction-cost resilience. **Do NOT replace the Daily SOP with any intraday or MTF strategy.**
>
> **Nuanced Upgrade Finding:** Out of **34 MTF configurations** tested across `4H`, `1H`, and `15m`, **EXACTLY ONE strategy — `M1_4H_TP3.0_W_ON` (`WeeklyDaily_4H_RefinedSweep`, `3.0R` TP, Strict Weekly Bias ON)** — stayed positive in **BOTH IS and OOS** under **BOTH Base Cost AND Intraday Stress Cost (`+4 pts` extra slippage)**:
> - `M1_4H_TP3.0_W_ON`: `N = 379` (`IS 209 / OOS 170`), Base **`+38.72R`** (`E[R] = +0.1022`, `PF = 1.16`, `t = +1.20`), Stress **`+26.34R`** (`E[R] = +0.0695`, `PF = 1.10`, `IS +0.016 / OOS +0.136`), with **`Avg SL = 213.8 pts`** (exactly **2.0× tighter** than Daily `S2`'s `427.9 pts` and **4.4× tighter** than Daily `S3`'s `934.2 pts`).
> - Because `M1_4H_TP3.0_W_ON` has near-zero daily return correlation with Daily `S2` (`+0.138`) and Daily `S3` (`+0.051`), adding it strictly as a **down-weighted `0.25R` risk-parity sleeve** alongside `1.0R` Daily `S2 + S3` lifts **Daily-level Annualized Sharpe from `+0.771` to `+0.844`** (`IS +0.847 / OOS +0.842`, surging OOS Sharpe by **`+0.214`**) and lifts **Stress-Cost Total Net R from `+30.63R` to `+37.21R`**, at the cost of higher MaxDD (`8.90R` vs `5.86R`, Calmar `0.675` vs `0.788`).
> - **All `15m` and `1H` strategies FAIL Intraday Stress Cost** (negative net expectancy or statistically indistinguishable from zero noise). Specifically, **`M3_15m` (`@LunTrading` + ICT CISD/IFVG)** proves that LunTrading's confluence rules DO extract real gross alpha (`+0.120R` gross across `774` trades, `+27.89R` Base net, IS `+13.93R` / OOS `+13.96R`), **but TXF's intraday friction (`0.084R` Base -> `0.132R` Stress on an `80 pt` median stop) wipes out 110% of that gross edge under Stress Cost (`-9.71R`, `PF = 0.975`)**. Meanwhile, **`M2` (ICT 2022 MSS+FVG Limit Retest)** fails due to severe limit-order adverse selection (`31%–49%` fill rate), and **`M4` (ICT PO3 Session Judas Swing)** breaks even before stress (`+0.45R` Base / `-18.40R` Stress) because mandatory session flattening amputates `47%–56%` of winners before TP.

---

## 2. Zero-Lookahead & Realism Verification Audit

Every guardrail was enforced programmatically inside [`mtf_backtest.py`](file:///home/antigravity/txf_smc_agents/backtest/mtf_backtest.py) with runtime `assert` checks:

| Guardrail | Implementation & Runtime Verification |
|---|---|
| **Exact Calendar Parity** | All intraday CSVs strictly truncated at `<= 2026-12-24 13:45:00` (`4H: 10,130`, `1H: 32,060`, `15m: 128,157` bars). Exact `IS (2020-01-02 – 2023-12-31, 3.99y)` and `OOS (2024-01-01 – 2026-12-24, 2.98y)` splits matching Daily `S2`/`S3`. |
| **TAIFEX `trade_date` Mapping** | Day bars (`08:45–13:45`) map to same calendar date; Night bars (`15:00–05:00`) map strictly to the NEXT TAIFEX trading day in `txf_daily.csv`. Verified **`1,696 / 1,696` (100.0%)** trading days matched (`99.53%` exact High / `99.59%` exact Low parity). |
| **Contract Rollover Integrity** | Across **84 monthly contract rolls** (`202001` -> `202701`, where dividend-season basis jumps reach `-511` to `+430 pts`, mean `|jump| = 110.4 pts`), ALL open positions are **force-flattened at the final bar close prior to rollover (`CONTRACT_ROLL`)**, ALL pending orders are cancelled across rolls, and True Range / FVGs / causal swings never span across a contract boundary. |
| **Strict Causal HTF Alignment** | Weekly (`w-1`): `assert (w_date < trade_date).all()`. Daily (`d-1`): `assert (d_date < trade_date).all()`. `4H` & `1H` mapped onto `1H`/`15m` via `np.searchsorted(htf_close_time, ltf_close_time, side="right") - 1` with `assert (htf_close_time <= ltf_close_time).all()`. Causal fractals `(L=2, R=2)` revealed strictly at `k + 2` close. |
| **Dual Cost & Hard SL Floor** | **Base Cost:** `0.025% × entry + 2.0 pts` RT. **Stress Cost:** `0.025% × entry + 6.0 pts` RT. Hard risk floor enforced on every trade: `risk_pts >= max(8 × base_cost_pts, atr_floor × ATR_exec)` so `c_R_base <= 0.125R`. |
| **Conservative Execution** | Close-confirmed signals fill at `t+1 Open` (cancelled if gap crosses SL or consumes `> 40%` of planned TP distance). Limit orders active from `t+1` onward with gap-aware pricing and no same-bar TP assumed. Intrabar ties ALWAYS resolve **SL-first**. |

---

## 3. Master 7-Year Head-to-Head Comparison Table

### 3.1 Validated Daily SOP vs. Primary MTF Representatives (Strict Weekly Bias ON)

| Strategy | TF | `N` (`IS/OOS`) | Fill% | Avg SL (`Med`) | `c_R` Base / Stress | Net WR% | Real. R:R | Base `E[R]` (`IS / OOS`) | Stress `E[R]` (`IS / OOS`) | Base Tot R | Stress Tot R | PF Base / Str | MaxDD Base | `t`-stat (Base / Str) | `SL_GAP`% |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`Daily S2` (`TurtleSoup`)** | `1D` | **77** (`39/38`) | 100% | `427.9` (`368`) | `0.024 / 0.039` | **45.5%** | **1.82** | **`+0.277`** (`+0.386/+0.166`) | **`+0.263`** (`+0.366/+0.156`) | **`+21.35R`** | **`+20.21R`** | **`1.52 / 1.48`** | **`4.21R`** | **`+1.70 / +1.61`** | `0.00%` |
| **`Daily S3` (`Weekly CISD`)** | `1D` | **57** (`28/29`) | 100% | `934.2` (`583`) | `0.013 / 0.021` | **52.6%** | `1.32` | **`+0.191`** (`+0.180/+0.201`) | **`+0.183`** (`+0.169/+0.196`) | **`+10.86R`** | **`+10.41R`** | **`1.46 / 1.44`** | **`3.14R`** | **`+1.24 / +1.19`** | `0.00%` |
| **`M1_4H_TP3.0_W_ON`** ★ | `4H` | **379** (`209/170`) | 97.2% | **`213.8`** (`132`) | `0.053 / 0.085` | `35.6%` | **2.09** | **`+0.102`** (`+0.058/+0.157`) | **`+0.070`** (`+0.016/+0.136`) | **`+38.72R`** | **`+26.34R`** | **`1.16 / 1.10`** | `23.24R` | **`+1.20 / +0.81`** | `3.96%` |
| `M1_4H_TP2.5_W_ON` | `4H` | 382 (`210/172`) | 97.2% | `215.5` (`132`) | `0.053 / 0.085` | `36.4%` | `1.94` | `+0.070` (`+0.029/+0.120`) | `+0.038` (`-0.013/+0.099`) | `+26.86R` | `+14.41R` | `1.11 / 1.06` | `21.26R` | `+0.89 / +0.48` | `3.93%` |
| `M1_4H_TP2.0_W_ON` | `4H` | 389 (`214/175`) | 97.2% | `215.3` (`132`) | `0.053 / 0.086` | `38.0%` | `1.64` | `+0.006` (`-0.028/+0.047`) | `-0.027` (`-0.071/+0.026`) | `+2.22R` | `-10.55R` | `1.01 / 0.96` | `31.90R` | `+0.08 / -0.38` | `3.86%` |
| `M2_1H_TP2.5_Edge_W_ON` | `1H` | 32 (`18/14`) | **32.7%** | `203.8` (`139`) | `0.054 / 0.087` | `43.8%` | `1.03` | `-0.080` (`-0.142/-0.001`) | `-0.114` (`-0.186/-0.021`) | `-2.56R` | `-3.64R` | `0.80 / 0.73` | `4.26R` | `-0.47 / -0.67` | `0.00%` |
| `M2_15m_TP2.5_Edge_W_ON` | `15m` | 69 (`28/41`) | **48.6%** | `164.6` (`101`) | `0.071 / 0.111` | `43.5%` | `1.27` | `-0.011` (`+0.009/-0.025`) | `-0.051` (`-0.044/-0.056`) | `-0.78R` | `-3.54R` | `0.98 / 0.90` | `8.96R` | `-0.08 / -0.38` | `1.45%` |
| `M3_1H_TP2.5_Raw_W_ON` | `1H` | 386 (`207/179`) | 99.7% | `202.7` (`126`) | `0.056 / 0.090` | `46.6%` | `1.05` | `-0.033` (`-0.068/+0.007`) | `-0.067` (`-0.111/-0.016`) | `-12.81R` | `-25.89R` | `0.92 / 0.84` | `25.20R` | `-0.70 / -1.41` | `0.52%` |
| `M3_15m_TP2.5_Raw_W_ON` | `15m` | 774 (`368/406`) | 98.3% | `120.7` (`80`) | `0.084 / 0.132` | `45.6%` | `1.28` | `+0.036` (`+0.038/+0.034`) | **`-0.013`** (`-0.025/-0.001`) | `+27.89R` | **`-9.71R`** | `1.08 / 0.98` | `20.25R` | `+0.86 / -0.30` | `0.52%` |
| `M4_15m_Both_TP2.0_W_ON` | `15m` | 385 (`181/204`) | 98.2% | `119.4` (`81`) | `0.084 / 0.133` | `44.2%` | `1.27` | `+0.001` (`+0.042/-0.035`) | **`-0.048`** (`-0.024/-0.069`) | `+0.45R` | **`-18.40R`** | `1.00 / 0.90` | `21.14R` | `+0.02 / -0.86` | `0.00%` |

★ = **ONLY MTF strategy** achieving positive net expectancy in both IS and OOS under both Base and Intraday Stress costs.

### 3.2 Complete Grid & Ablation Matrix (All 34 MTF Runs)

| Variant / Ablation | `N` (`IS/OOS`) | WR% | R:R | Base `E[R]` | Stress `E[R]` | `IS / OOS` Base `E[R]` | Base Tot R | PF Base | MaxDD | `t`-stat | Key Diagnostic Takeaway |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `M1_4H_TP2.0_W_ON` | 389 (`214/175`) | 38.0% | 1.64 | `+0.0057` | `-0.0271` | `-0.028 / +0.047` | `+2.22R` | `1.01` | `31.90R` | `+0.08` | `2.0R` TP too tight for 4H noise |
| `M1_4H_TP2.5_W_ON` | 382 (`210/172`) | 36.4% | 1.94 | `+0.0703` | `+0.0377` | `+0.029 / +0.120` | `+26.86R` | `1.11` | `21.26R` | `+0.89` | Positive IS/OOS Base; Stress IS `-0.013` |
| **`M1_4H_TP3.0_W_ON`** | **379** (`209/170`) | **35.6%** | **2.09** | **`+0.1022`** | **`+0.0695`** | **`+0.058 / +0.157`** | **`+38.72R`** | **`1.16`** | `23.24R` | **`+1.20`** | **Best MTF; survives Stress in IS & OOS** |
| `M1_4H_TP2.0_W_OFF` | 599 (`344/255`) | 35.2% | 1.56 | `-0.0998` | `-0.1321` | `-0.081 / -0.125` | **`-59.78R`** | `0.85` | `71.87R` | `-1.83` | `W_bias` worth **`+62.00R`** on 4H! |
| `M1_4H_TP2.0_PathA_Only` | 333 (`179/154`) | 36.9% | 1.68 | `-0.0115` | `-0.0462` | `-0.045 / +0.027` | `-3.82R` | `0.98` | `36.59R` | `-0.15` | Path B 4H CISD adds `+6.04R` over Path A |
| `M2_15m_TP2.0_Edge_W_ON` | 69 (`28/41`) | 43.5% | 1.31 | `+0.0030` | `-0.0370` | `+0.016 / -0.006` | `+0.21R` | `1.01` | `8.63R` | `+0.02` | Flat Base, fails Stress & OOS |
| `M2_15m_TP2.5_Edge_W_ON` | 69 (`28/41`) | 43.5% | 1.27 | `-0.0113` | `-0.0513` | `+0.009 / -0.025` | `-0.78R` | `0.98` | `8.96R` | `-0.08` | `48.6%` fill rate -> adverse selection |
| `M2_15m_TP3.0_Edge_W_ON` | 69 (`28/41`) | 43.5% | 1.24 | `-0.0233` | `-0.0633` | `-0.005 / -0.036` | `-1.61R` | `0.95` | `9.31R` | `-0.17` | Worse with wider TP (time/flatten exits) |
| `M2_15m_TP2.5_CE_W_ON` | 38 (`18/20`) | **31.6%** | 1.52 | **`-0.1805`** | `-0.2260` | `-0.360 / -0.019` | `-6.86R` | `0.70` | `12.92R` | `-0.93` | `30.9%` fill -> severe adverse selection! |
| `M2_15m_TP2.5_Edge_W_OFF` | 155 (`72/83`) | 44.5% | 1.17 | `-0.0258` | `-0.0685` | `-0.009 / -0.040` | `-3.99R` | `0.94` | `11.37R` | `-0.31` | Negative IS & OOS |
| `M2_15m_TP2.5_MiddayFlat` | 66 (`28/38`) | 43.9% | 1.50 | `+0.0663` | `+0.0253` | `+0.019 / +0.101` | `+4.38R` | `1.18` | `4.47R` | `+0.53` | Marginal (`t=+0.20` Stress, IS `-0.035`) |
| `M2_1H_TP2.0_Edge_W_ON` | 32 (`18/14`) | 43.8% | 0.93 | `-0.1113` | `-0.1449` | `-0.197 / -0.001` | `-3.56R` | `0.72` | `4.26R` | `-0.71` | Starved (`32.7%` fill) & flatten-clipped |
| `M2_1H_TP2.5_Edge_W_ON` | 32 (`18/14`) | 43.8% | 1.03 | `-0.0801` | `-0.1137` | `-0.142 / -0.001` | `-2.56R` | `0.80` | `4.26R` | `-0.47` | `56.2%` exits via `04:00` flatten |
| `M2_1H_TP3.0_Edge_W_ON` | 32 (`18/14`) | 43.8% | 1.13 | `-0.0488` | `-0.0824` | `-0.086 / -0.001` | `-1.56R` | `0.88` | `4.26R` | `-0.26` | Still negative IS & OOS |
| `M2_1H_TP2.5_Swing_W_ON` | 40 (`23/17`) | 40.0% | 1.20 | `-0.1136` | `-0.1475` | `-0.450 / +0.342` | `-4.54R` | `0.80` | `10.35R` | `-0.61` | Extreme IS/OOS instability |
| `M2_1H_TP2.5_Edge_W_OFF` | 66 (`35/31`) | 37.9% | 1.04 | `-0.1606` | `-0.1922` | `-0.258 / -0.050` | `-10.60R` | `0.64` | `11.33R` | `-1.50` | Fails across every metric |
| `M3_15m_TP2.5_Raw_W_ON` | 774 (`368/406`) | 45.6% | 1.28 | `+0.0360` | `-0.0125` | `+0.038 / +0.034` | **`+27.89R`** | `1.08` | `20.25R` | `+0.86` | Real gross edge (`+0.120R`), killed by Stress |
| `M3_15m_TP2.5_LunMgmt_W_ON` | 782 (`372/410`) | 39.1% | 1.58 | `+0.0061` | `-0.0425` | `-0.019 / +0.029` | `+4.76R` | `1.01` | `22.56R` | `+0.16` | **BE + 3H Stall erased `-23.13R`!** |
| `M3_15m_TP2.0_Raw_W_ON` | 776 (`368/408`) | 46.1% | 1.24 | `+0.0280` | `-0.0206` | `+0.027 / +0.029` | `+21.71R` | `1.06` | `20.50R` | `+0.70` | Fails Stress (`-15.99R`) |
| `M3_15m_TP3.0_Raw_W_ON` | 773 (`368/405`) | 45.1% | 1.30 | `+0.0324` | `-0.0163` | `+0.022 / +0.042` | `+25.02R` | `1.07` | `28.14R` | `+0.76` | Fails Stress (`-12.58R`) |
| `M3_15m_TP2.5_Compress_W_ON` | 213 (`95/118`) | 44.6% | 1.35 | `+0.0438` | `-0.0048` | **`+0.231 / -0.107`** | `+9.32R` | `1.09` | `17.07R` | `+0.53` | **Severe IS overfit -> OOS crash (`-12.6R`)** |
| `M3_15m_TP2.5_Raw_W_OFF` | 1389 (`669/720`) | 42.9% | 1.26 | `-0.0262` | `-0.0747` | `-0.017 / -0.035` | **`-36.44R`** | `0.95` | `53.29R` | `-0.86` | `W_bias` worth **`+64.33R`** on 15m! |
| `M3_1H_TP2.5_Raw_W_ON` | 386 (`207/179`) | 46.6% | 1.05 | `-0.0332` | `-0.0671` | `-0.068 / +0.007` | `-12.81R` | `0.92` | `25.20R` | `-0.70` | `64.5%` clipped by `04:00` flatten! |
| `M3_1H_TP2.5_LunMgmt_W_ON` | 397 (`211/186`) | 46.9% | 1.12 | `-0.0053` | `-0.0391` | `-0.049 / +0.044` | `-2.10R` | `0.98` | `19.56R` | `-0.12` | Still negative Full & Stress |
| `M3_1H_TP2.0_Raw_W_ON` | 386 (`207/179`) | 46.6% | 1.03 | `-0.0384` | `-0.0723` | `-0.061 / -0.012` | `-14.84R` | `0.90` | `25.57R` | `-0.83` | Negative IS & OOS |
| `M3_1H_TP3.0_Raw_W_ON` | 386 (`207/179`) | 46.6% | 1.06 | `-0.0276` | `-0.0614` | `-0.066 / +0.017` | `-10.64R` | `0.93` | `23.42R` | `-0.57` | Negative Full & Stress |
| `M3_1H_TP2.5_Swing_W_ON` | 365 (`199/166`) | 45.2% | 1.27 | `+0.0248` | `-0.0088` | `-0.004 / +0.060` | `+9.07R` | `1.05` | `38.65R` | `+0.39` | Removing flatten helps `+21.9R`, still fails Stress |
| `M3_1H_TP2.5_Raw_W_OFF` | 671 (`367/304`) | 44.4% | 1.06 | `-0.0598` | `-0.0930` | `-0.103 / -0.007` | `-40.14R` | `0.85` | `44.05R` | `-1.69` | Fails across every metric |
| `M4_15m_Both_TP2.0_W_ON` | 385 (`181/204`) | 44.2% | 1.27 | `+0.0012` | `-0.0478` | `+0.042 / -0.035` | `+0.45R` | `1.00` | `21.14R` | `+0.02` | Gross `+0.085R` eaten by `0.084R` cost |
| `M4_15m_DayOnly_TP2.0_W_ON` | 234 (`132/102`) | 44.0% | 1.28 | `+0.0029` | `-0.0478` | `+0.020 / -0.019` | `+0.67R` | `1.01` | `13.40R` | `+0.04` | Day PO3 (`08:45–13:30`): zero net edge |
| `M4_15m_NYOnly_TP2.0_W_ON` | 151 (`49/102`) | 44.4% | 1.25 | `-0.0015` | `-0.0479` | `+0.099 / -0.050` | `-0.22R` | `1.00` | `22.52R` | `-0.02` | NY PO3 (`20:00–01:30`): IS edge decayed OOS |
| `M4_15m_Both_TP2.5_W_ON` | 385 (`181/204`) | 43.4% | 1.30 | `-0.0003` | `-0.0493` | `+0.043 / -0.039` | `-0.13R` | `1.00` | `24.19R` | `-0.01` | Zero net edge; Stress `-18.98R` |
| `M4_15m_Both_TP3.0_W_ON` | 385 (`181/204`) | 43.4% | 1.34 | `+0.0112` | `-0.0377` | `+0.052 / -0.025` | `+4.33R` | `1.02` | `24.58R` | `+0.19` | `55.6%` flatten-exited; fails OOS & Stress |
| `M4_15m_Both_TP2.0_W_OFF` | 799 (`367/432`) | 44.4% | 1.24 | `-0.0049` | `-0.0534` | `+0.048 / -0.050` | `-3.94R` | `0.99` | `34.25R` | `-0.13` | Fails OOS & Stress (`-42.66R`) |

---

## 4. Forensic Strategy-by-Strategy Analysis

### 4.1 `M1_4H_RefinedSweep` — The Only Resilient MTF Survivor (at `3.0R` TP)
- **Why `3.0R` Beat `2.0R` Monotonically:** On 4H bars, stops average **`213.8 pts`** (`median 132.3 pts`) — half the width of Daily `S2`. Because 4H whipsaws stop out ~`58.6%` of trades (`SL 45.6% + SL_SAME_BAR 9.0% + SL_GAP 4.0%`), capping winners at `2.0R` (`M1_TP2.0`) leaves almost zero net edge (`+0.0057R`). Letting winning 4H sweeps run to `2.5R` (`+26.86R`, `PF 1.11`) and **`3.0R` (`+38.72R`, `PF 1.16`, `RR = 2.09`)** captures TXF's multi-day trend extensions and survives Stress Cost in BOTH IS (`+0.0155R`) and OOS (`+0.1359R`)!
- **Yearly Profile (`M1_4H_TP3.0_W_ON`, Base):** `2020: +10.9R (46)` | `2021: -2.3R (64)` | `2022: +21.4R (48)` | `2023: -17.9R (51)` | `2024: +7.4R (58)` | `2025: +7.0R (61)` | `2026: +12.2R (51)`. Notice its **outstanding OOS performance (3 straight profitable years 2024–2026: `+26.62R`, `PF 1.244`)**, especially in high-volatility `2026` where Daily `S2` struggled (`-3.0R`) while `M1_4H_TP3.0` gained **`+12.2R`**!
- **Path B (Delayed 4H CISD) Ablation:** Removing Path B (`M1_4H_TP2.0_PathA_Only`) dropped performance from `+2.22R` to `-3.82R` (`-6.04R` degradation), confirming that delayed 1–3 bar CISD confirmation adds genuine alpha when the sweep bar closes outside the pool.
- **Four Candid Weaknesses That Disqualify `M1_4H` as a Standalone Replacement:**
  1. **Severe Chop Drawdown:** Lost `-17.9R` in range-bound 2023 (`MaxDD = 23.24R` vs Daily `S2`'s `4.21R` — **5.5× deeper drawdown**, Calmar `0.239` vs `0.726`).
  2. **Extreme Long/Short Skew:** Longs (`N=263`, WR `38.8%`) produced **`+39.17R`**, whereas Shorts (`N=116`, WR `28.4%`) produced **`-0.45R`** (flat).
  3. **Overnight Gap Tail (`SL_GAP = 3.96%`):** Holding `~214 pt` 4H stops across TXF session gaps incurs ~4% gap-through-SL exits (vs `0.0%` on Daily `S2`/`S3`).
  4. **Lower Per-Trade Signal-to-Noise:** `E[R] = +0.102` (`t = +1.20` over 379 trades) vs Daily `S2`'s `+0.277` (`t = +1.70` over 77 trades).

### 4.2 `M2_ICT2022_MSS_FVG` (15m & 1H) — Mathematical Proof of Limit-Order Adverse Selection
- **Exact Hypothesis Confirmed:** Agent 2 warned that FVG limit-retest orders suffer **missed-fill adverse selection** (strong V-reversals run away without filling; weak/failing shifts always retrace to fill and stop out). The 7-year data proves this **decisively**:
  - `M2_15m_TP2.5_Edge_W_ON`: Only **`48.6%` Fill Rate** (`69` filled trades), Base `E[R] = -0.0113` (`-0.78R`, `PF 0.98`), Stress `-3.54R` (`PF 0.90`).
  - Moving the limit deeper to `50% CE` (`M2_15m_TP2.5_CE_W_ON`) slashed Fill Rate to **`30.9%` (`N=38`)**, collapsed Net WR from `43.5%` to **`31.6%`**, and crashed Base `E[R]` to **`-0.1805`** (`-6.86R`, `PF 0.70`)!
  - `M2_1H_TP2.5_Edge_W_ON` suffered even worse starvation (`32.7%` Fill Rate, `N=32`, `56.2%` clipped by `04:00` flatten -> `-2.56R`, `PF 0.80`).
  - Adding a `13:30` midday flatten (`M2_15m_TP2.5_MiddayFlat`) bumped Base slightly to `+4.38R` (`PF 1.18`), **but** only `4.5%` of trades ever hit TP (`51.5%` exited at flatten) and Stress Cost collapsed it to `+1.67R` (`PF 1.06`, `t = +0.20`, IS `-0.035`). **Verdict: REJECT `M2` on both `15m` and `1H`.**

### 4.3 `M3_LunTrading_4H1H_POI_CISD_IFVG` (15m & 1H) — Real Gross Alpha Killed by TXF Friction & Premature Management
- **Honest Credit to `@LunTrading`'s Core Architecture:** On `15m` (`M3_15m_TP2.5_Raw_W_ON`, `N = 774`), stacking `W_bias + 1H EMA50 momentum flow + 4H/1H OB/FVG/PDH/PDL POI + anti-mid-range-chop + 15m Sweep + CISD/IFVG market next-open` (which eliminates `M2`'s missed-fill problem with `98.3%` fill rate!) genuinely generates **consistent gross alpha across 7 years**:
  - Gross `E[R] = +0.1197` (`WR 47.6%`, `RR 1.29`); Base Net `E[R] = +0.0360` (**`+27.89R`**, `IS +13.93R / OOS +13.96R` — virtually identical IS `+0.038` and OOS `+0.034`!, positive in **6 of 7 calendar years**, Long `+22.74R` & Short `+5.15R` BOTH positive!).
- **Why It Still Fails Production Deployment on TXF:**
  1. **Intraday Friction Kills It (`c_R` Trap):** With `Avg SL = 120.7 pts` (`Median = 79.5 pts`), Base Cost eats `0.084R` (70% of gross edge), and **Intraday Stress Cost (`+4 pts` slippage = `0.132R`) flips the entire 7-year strategy NEGATIVE (`-9.71R`, `E[R] = -0.0125`, `PF = 0.975`, `MaxDD = 37.16R`)**! Under Agent 2's strict PF `>= 1.15` Stress guardrail, `M3_15m` is **structurally fragile to execution slippage**.
  2. **LunTrading Trade Management Ablation (`BE @ +1.2R + 3H Stall`) HURT Severely:** Turning ON `M3_15m_TP2.5_LunMgmt_W_ON` slashed Base profit from **`+27.89R` to `+4.76R`** (erasing **`-23.13R`**!), flipped IS negative (`-7.23R`), cut WR from `45.6%` to `39.1%`, and **worsened** MaxDD (`22.56R` vs `20.25R`). Forensic exit attribution: `31.3%` of trades were closed prematurely by `TIME_STALL_EXIT` and `6.6%` got stopped at `BE` before resuming.
  3. **Compression Filter (`壓縮後釋放`) Overfitted IS & Crashed OOS:** `M3_15m_TP2.5_Compress_W_ON` achieved `IS +21.92R` (`PF 1.60`, `t = +1.81`) but **collapsed to `-12.60R` (`PF 0.81`, `E[R] = -0.107`) in OOS (`2025: -6.6R, 2026: -6.6R`)**.
  4. **Why `M3_1H` Failed (`-12.81R`, `PF 0.92`):** Enforcing `04:00` session flatten on a `1H` stop (`Avg 202.7 pts` -> `507 pt` TP) truncated **`64.5%`** of all trades at `SESSION_FLATTEN` before TP (only `3.9%` hit TP!). Removing the `04:00` flatten (`M3_1H_TP2.5_Swing_W_ON`) improved Base by `+21.88R` (to `+9.07R`), **but** still failed IS (`-0.0044`), failed Stress (`-3.21R`), and suffered `38.65R` MaxDD.

### 4.4 `M4_ICT_PO3_Session_15m` (AMD Judas Swing) — Zero Net Edge After Costs
- **Session Split Audit (Day vs. NY vs. Combined):**
  - **Window A — TXF Day Session (`08:45–13:30`, `N=234`):** `0.0% SL_GAP`, Base `E[R] = +0.0029` (`+0.67R`, `IS +0.020 / OOS -0.020`, `PF 1.006`), Stress `-11.18R` (`PF 0.907`). Longs `+6.57R`, Shorts `-5.90R`.
  - **Window B — TXF Night / US-Open (`20:00–01:30`, `N=151`):** `0.0% SL_GAP`, Base `E[R] = -0.0015` (`-0.22R`, `PF 0.997`), Stress `-7.23R` (`PF 0.899`). Interestingly, NY PO3 worked in IS (`+4.87R`, `PF 1.30`, `N=49`) before decaying OOS (`-5.09R`, `PF 0.90`, `N=102`) in 2025–2026.
  - **Combined (`A+B`, `N=385`):** Gross `E[R] = +0.0848`, Base Cost = `0.0836R` -> Net Base `E[R] = +0.0012` (`+0.45R`, `t = +0.02`), Stress **`-18.40R`** (`PF 0.904`). Because `47.0%` (`TP 2.0R`) to `55.6%` (`TP 3.0R`) of trades exit at hard session flatten (`13:30` / `01:30`) before completing distribution, gross edge cannot clear TXF's intraday friction. **Verdict: REJECT `M4`.**

---

## 5. Universal Structural Law Confirmed Across All 4 Timeframes

### Strict Weekly Bias (`W_bias`) Is the #1 Edge Generator on TXF (6/6 Unanimous)

| Strategy | TF | `W_bias ON` Base Tot R | `W_bias OFF` Base Tot R | **Alpha Added by `W_bias`** |
|---|---|---:|---:|---:|
| `M1_4H_TP2.0` | `4H` | `+2.22R` | `-59.78R` | **`+62.00R`** |
| `M2_1H_TP2.5` | `1H` | `-2.56R` | `-10.60R` | **`+8.04R`** |
| `M2_15m_TP2.5` | `15m` | `-0.78R` | `-3.99R` | **`+3.21R`** |
| `M3_1H_TP2.5` | `1H` | `-12.81R` | `-40.14R` | **`+27.33R`** |
| `M3_15m_TP2.5` | `15m` | `+27.89R` | `-36.44R` | **`+64.33R`** |
| `M4_15m_Both_TP2.0` | `15m` | `+0.45R` | `-3.94R` | **`+4.39R`** |

Every single MTF model across `4H`, `1H`, and `15m` loses substantially more money without the causal Weekly Bias gate — corroborating our 7-year Daily discovery.

---

## 6. Portfolio Fusion & Risk-Parity Allocation Audit (`1,696` Trading Days)

### 6.1 Daily Net-R Correlation Matrix (Base Cost)
- `Daily S2` vs `Daily S3`: **`+0.092`**
- `Daily S2` vs `M1_4H_RefinedSweep`: **`+0.138`**
- `Daily S3` vs `M1_4H_RefinedSweep`: **`+0.051`**
- `Daily S2` vs `M3_15m_LunTrading`: **`+0.101`**
- `Daily S3` vs `M3_15m_LunTrading`: **`+0.048`**

Because Daily swing entries and `4H`/`15m` executions fire on different bars/days, their daily R returns are nearly orthogonal (`r < 0.14`).

### 6.2 Portfolio Performance Comparison (Daily-Indexed R Series)

| Portfolio Allocation (Risk Units per Trade) | Full Base Tot R | Full Stress Tot R | MaxDD (Base) | Calmar (Base) | Daily Sharpe (Full) | **IS Sharpe** | **OOS Sharpe** | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `Daily_S2_Only` (`1.0R`) | `+21.35R` | `+20.21R` | `4.21R` | `0.726` | `+0.647` | `+0.845` | `+0.418` | Proven Core #1 |
| `Daily_S3_Only` (`1.0R`) | `+10.86R` | `+10.41R` | `3.14R` | `0.495` | `+0.477` | `+0.401` | `+0.573` | Proven Core #2 |
| **`Daily_S2 + S3 (1:1)`** (`1.0R` each) | **`+32.21R`** | **`+30.63R`** | **`5.86R`** | **`0.788`** | **`+0.771`** | **`+0.899`** | **`+0.628`** | **Best Calmar & Lowest DD Core** |
| `Best_MTF_Only` (`M1_4H_TP3.0`, `1.0R`) | `+38.72R` | `+26.34R` | `23.24R` | `0.239` | `+0.458` | `+0.257` | `+0.711` | Unacceptable DD standalone |
| `Daily_S2 + M1_4H_TP3.0 (1:1)` | `+60.07R` | `+46.56R` | `20.88R` | `0.412` | `+0.627` | `+0.503` | `+0.786` | Over-weighted MTF hurts Sharpe/DD |
| `Daily_S2 + M1_4H_TP3.0 (1:0.25)` | `+31.03R` | `+26.80R` | `7.32R` | `0.608` | `+0.737` | `+0.771` | `+0.695` | Smooths S2 OOS dip |
| `Daily_S2 + S3 + 0.50 × M1_4H_TP3.0` | `+51.57R` | `+43.80R` | `13.07R` | `0.566` | `+0.808` | `+0.734` | `+0.901` | High OOS Sharpe, `2.2×` DD |
| **`Daily_S2 + S3 + 0.25 × M1_4H_TP3.0`** | **`+41.89R`** | **`+37.21R`** | `8.90R` | `0.675` | **`+0.844`** | **`+0.847`** | **`+0.842`** | **Best Sharpe & IS/OOS Symmetry; Survives Stress!** |
| `Daily_S2 + S3 + 0.25 × M3_15m_Raw` | `+39.18R` | **`+28.20R`** | `5.96R` | `0.942` | `+0.811` | `+0.917` | `+0.695` | **REJECT:** Stress Tot R (`+28.2R`) < `S2+S3` (`+30.6R`)! |

![TXF 7-Year MTF Comparison Equity Curves & Cost Sensitivity](/home/antigravity/txf_smc_agents/charts/mtf_comparison_equity_curves.png)

---

## 7. Actionable Recommendations for Agent 4 & Agent 5 (Judge)

1. **KEEP Daily `S2_ICT_TurtleSoup_Sweep` + `S3_TTrades_WeeklyDaily_CISD` as the Unchallenged Primary SOP (80%–100% of Core Risk Budget):**
   - Daily `S2+S3` remains unmatched in Calmar (`0.788`), low MaxDD (`5.86R`), per-trade expectancy (`+0.191R` to `+0.277R`), Profit Factor (`1.46–1.52`), `0.0%` overnight `SL_GAP`, and near-total immunity to slippage (`+30.63R` even under Stress Cost).
2. **OPTIONAL Secondary Sleeve (Only If Account Needs Smaller High-Vol Stops or Higher Turnover): `M1_4H_TP3.0_W_ON` at Strictly `<= 0.25R` Risk Weight (`1/4` of Daily Unit Risk):**
   - Cuts average stop width by **2.0× vs Daily `S2`** (`213.8 pts` vs `427.9 pts`), solves capital-sizing constraints in 2026's extreme ATR regime, survives Stress Cost in both IS and OOS, and lifts the combined `S2+S3` portfolio Sharpe from **`+0.771` to `+0.844`** with near-identical IS/OOS stability (`0.847` vs `0.842`).
   - **Mandatory Guardrail for Agent 5:** Note `M1_4H_TP3.0_W_ON`'s standalone `PF = 1.16` (Stress `1.10`), `23.24R` standalone MaxDD, `3.96% SL_GAP`, and weak Short-side performance (`-0.45R` over `116` shorts — especially relevant right now while `W_bias = -1` BEARISH!). Do **NOT** size `M1_4H` at `1.0R`, and treat `M1_4H` Shorts with extreme caution!
3. **FORMALLY REJECT All `1H` & `15m` Automated Execution Models (`M2`, `M3`, `M4`) for Live TXF Deployment:**
   - **`M2` (ICT 2022 MSS+FVG Limit):** Failed due to limit-order adverse selection (`31%–49%` fill rate).
   - **`M3` (`@LunTrading` 15m/1H CISD/IFVG):** Genuine `+0.120R` gross alpha on `15m`, but **structurally wiped out by TXF intraday slippage** (`Stress PF = 0.975`, `-9.71R`), and LunTrading's `BE @ +1.2R + 3H Stall` management degraded Base profit by `-23.13R`. (Use LunTrading's `1H EMA50` + `4H/1H POI` + anti-mid-range-chop ONLY as a discretionary confirmation lens — never as a standalone `15m` execution system!)
   - **`M4` (ICT PO3 Session Judas Swing):** Zero net edge (`+0.45R` Base / `-18.40R` Stress) across both Day (`08:45–13:30`) and NY (`20:00–01:30`) sessions.
