#!/usr/bin/env python3
"""
Fast Deterministic 4H SMC Structural & M1_4H_RefinedSweep (3.0R) Signal Detector.

Reads verified `data/txf_4h.csv` + `backtest/current_market_signals.json` +
`backtest/mtf_backtest_results.json` and writes `backtest/current_4h_signals.json`
for Agent 4 (Chart Analyst), Agent 5 (Adversarial Judge), and `generate_charts.py`.

Empirical Context (7Y TXF Backtest 2020-2026):
  - M1_4H_RefinedSweep (3.0R, Strict Weekly Bias ON) is the ONLY intraday timeframe
    that survived IS + OOS + Intraday Stress Cost (+4 pts):
    Base +38.72R (PF 1.16) | Stress +26.34R (PF 1.10) | Avg SL 213.8 pts | MaxDD 23.24R.
  - Critical asymmetry: Longs +39.17R (N=263) vs Shorts -0.45R (N=116) -> mandatory
    caution/veto flag on 4H Shorts while Weekly Bias is BEARISH (W_bias == -1).
  - Role: Optional secondary sleeve capped at <= 0.25R alongside Primary Daily S2+S3.
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

TZ_TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BACKTEST_DIR = BASE_DIR / "backtest"


def compute_wilder_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(high)
    tr = np.zeros(n, dtype=float)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
    atr = np.full(n, np.nan, dtype=float)
    if n >= period:
        atr[period - 1] = np.mean(tr[:period])
        for i in range(period, n):
            atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period
    for i in range(min(period - 1, n)):
        atr[i] = np.mean(tr[: i + 1])
    return atr


def compute_causal_swings(high: np.ndarray, low: np.ndarray, left: int = 3, right: int = 3):
    n = len(high)
    sh, sl = {}, {}
    for k in range(left, n - right):
        if high[k] > np.max(high[k - left : k]) and high[k] >= np.max(high[k + 1 : k + right + 1]):
            sh[k + right] = (k, float(high[k]))
        if low[k] < np.min(low[k - left : k]) and low[k] <= np.min(low[k + 1 : k + right + 1]):
            sl[k + right] = (k, float(low[k]))
    return sh, sl


def main() -> None:
    csv_4h = DATA_DIR / "txf_4h.csv"
    if not csv_4h.exists():
        print("Warning: data/txf_4h.csv not found; skipping 4H signal computation.")
        return

    df = pd.read_csv(csv_4h, parse_dates=["datetime"]).sort_values("datetime").reset_index(drop=True)
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = df[col].astype(float)

    sig_daily_path = BACKTEST_DIR / "current_market_signals.json"
    sig_daily = json.loads(sig_daily_path.read_text(encoding="utf-8")) if sig_daily_path.exists() else {}
    w_struct = sig_daily.get("weekly_structure_completed", {})
    d_struct = sig_daily.get("daily_structure_completed", {})

    w_bias = int(w_struct.get("w_bias", 0))
    w_bias_lbl = w_struct.get("w_bias_label", "UNKNOWN")
    pwh = float(w_struct.get("pwh_for_upcoming_week", 0.0) or 0.0)
    pwl = float(w_struct.get("pwl_for_upcoming_week", 0.0) or 0.0)
    latest_d = d_struct.get("latest_completed_bar", {})
    pdh = float(latest_d.get("high", 0.0) or 0.0)
    pdl = float(latest_d.get("low", 0.0) or 0.0)
    high_20d = float(d_struct.get("rolling_20d_high_incl_latest", 0.0) or 0.0)
    low_20d = float(d_struct.get("rolling_20d_low_incl_latest", 0.0) or 0.0)

    # Use recent 600 4H bars (~4.5 months) for crisp structural tracking
    sub = df.iloc[-600:].copy().reset_index(drop=True)
    o = sub["open"].values
    h = sub["high"].values
    l = sub["low"].values
    c = sub["close"].values
    v = sub["volume"].values
    dts = sub["datetime"].dt.strftime("%Y-%m-%d %H:%M").values
    atr = compute_wilder_atr(h, l, c, period=14)
    ema20 = pd.Series(c).ewm(span=20, adjust=False).mean().values
    ema50 = pd.Series(c).ewm(span=50, adjust=False).mean().values
    vol_sma20 = pd.Series(v).rolling(20, min_periods=1).mean().shift(1).values

    sh_4h, sl_4h = compute_causal_swings(h, l, left=3, right=3)
    swing_highs = [{"pivot_dt": dts[k], "confirm_dt": dts[ci], "price": round(p, 1)} for ci, (k, p) in sorted(sh_4h.items())]
    swing_lows = [{"pivot_dt": dts[k], "confirm_dt": dts[ci], "price": round(p, 1)} for ci, (k, p) in sorted(sl_4h.items())]

    n = len(sub)
    bull_fvgs: List[Dict[str, Any]] = []
    bear_fvgs: List[Dict[str, Any]] = []
    bull_obs: List[Dict[str, Any]] = []
    bear_obs: List[Dict[str, Any]] = []
    last_sh = last_sl = None
    h4_trend = 0

    for i in range(n):
        if i in sh_4h:
            last_sh = (sh_4h[i][0], sh_4h[i][1], False)
        if i in sl_4h:
            last_sl = (sl_4h[i][0], sl_4h[i][1], False)

        for fvg in bull_fvgs:
            if fvg["active"] and c[i] < fvg["bot"]:
                fvg["active"] = False
        for fvg in bear_fvgs:
            if fvg["active"] and c[i] > fvg["top"]:
                fvg["active"] = False
        for ob in bull_obs:
            if ob["active"] and (c[i] < ob["bot"] or (i - ob["idx"]) > 80):
                ob["active"] = False
        for ob in bear_obs:
            if ob["active"] and (c[i] > ob["top"] or (i - ob["idx"]) > 80):
                ob["active"] = False

        if i >= 2 and not np.isnan(atr[i]) and atr[i] > 0:
            if l[i] > h[i - 2] and c[i - 1] > o[i - 1] and (l[i] - h[i - 2]) >= 0.25 * atr[i]:
                bull_fvgs.append({
                    "datetime": dts[i], "bot": round(float(h[i - 2]), 1), "top": round(float(l[i]), 1),
                    "ce": round(0.5 * (float(h[i - 2]) + float(l[i])), 1), "active": True,
                })
            if h[i] < l[i - 2] and c[i - 1] < o[i - 1] and (l[i - 2] - h[i]) >= 0.25 * atr[i]:
                bear_fvgs.append({
                    "datetime": dts[i], "bot": round(float(h[i]), 1), "top": round(float(l[i - 2]), 1),
                    "ce": round(0.5 * (float(h[i]) + float(l[i - 2])), 1), "active": True,
                })

        if last_sh is not None and not last_sh[2] and c[i] > last_sh[1]:
            h4_trend = 1
            last_sh = (last_sh[0], last_sh[1], True)
            ob_k = next((k for k in range(i - 1, max(-1, i - 10), -1) if c[k] < o[k]), None)
            if ob_k is not None:
                bull_obs.append({
                    "datetime": dts[ob_k], "idx": ob_k,
                    "bot": round(float(l[ob_k]), 1), "top": round(float(h[ob_k]), 1), "active": True,
                })
        elif last_sl is not None and not last_sl[2] and c[i] < last_sl[1]:
            h4_trend = -1
            last_sl = (last_sl[0], last_sl[1], True)
            ob_k = next((k for k in range(i - 1, max(-1, i - 10), -1) if c[k] > o[k]), None)
            if ob_k is not None:
                bear_obs.append({
                    "datetime": dts[ob_k], "idx": ob_k,
                    "bot": round(float(l[ob_k]), 1), "top": round(float(h[ob_k]), 1), "active": True,
                })

    # Evaluate M1_4H_RefinedSweep trigger on the latest 4H bar
    i_last = n - 1
    atr_now = float(atr[i_last])
    o_now, h_now, l_now, c_now, v_now = float(o[i_last]), float(h[i_last]), float(l[i_last]), float(c[i_last]), int(v[i_last])
    rng_now = max(h_now - l_now, 1e-9)
    prev_c = float(c[i_last - 1])
    cost_base = 0.00025 * c_now + 2.0
    sl_floor_pts = round(max(8.0 * cost_base, 0.45 * atr_now), 1)

    latest_sh_price = swing_highs[-1]["price"] if swing_highs else None
    latest_sl_price = swing_lows[-1]["price"] if swing_lows else None

    trigger_status = "NO_ACTIVE_4H_SETUP"
    trigger_detail: Dict[str, Any] = {}
    if w_bias == 1:
        pools = {k: val for k, val in [("PWL", pwl), ("PDL", pdl), ("20D_LOW", low_20d), ("4H_SWING_LOW", latest_sl_price)] if val}
        for pname, plvl in pools.items():
            pierce = plvl - l_now
            lower_wick_ratio = (c_now - l_now) / rng_now
            if prev_c >= plvl and (0.05 * atr_now <= pierce <= 1.50 * atr_now) and c_now > plvl and lower_wick_ratio >= 0.40:
                sl_est = round(l_now - 0.15 * atr_now, 1)
                risk_est = round(c_now - sl_est, 1)
                trigger_status = "ACTIVE_4H_LONG_RECLAIM" if risk_est >= sl_floor_pts else "FILTERED_SL_TOO_TIGHT"
                trigger_detail = {
                    "pool": pname, "level": plvl, "pierce_pts": round(pierce, 1),
                    "wick_ratio": round(lower_wick_ratio, 3), "est_entry": c_now,
                    "est_sl": sl_est, "est_risk_pts": risk_est, "est_tp_3R": round(c_now + 3.0 * risk_est, 1),
                }
                break
    elif w_bias == -1:
        pools = {k: val for k, val in [("PWH", pwh), ("PDH", pdh), ("20D_HIGH", high_20d), ("4H_SWING_HIGH", latest_sh_price)] if val}
        for pname, plvl in pools.items():
            pierce = h_now - plvl
            upper_wick_ratio = (h_now - c_now) / rng_now
            if prev_c <= plvl and (0.05 * atr_now <= pierce <= 1.50 * atr_now) and c_now < plvl and upper_wick_ratio >= 0.40:
                sl_est = round(h_now + 0.15 * atr_now, 1)
                risk_est = round(sl_est - c_now, 1)
                trigger_status = "ACTIVE_4H_SHORT_RECLAIM_VETO_WARNING" if risk_est >= sl_floor_pts else "FILTERED_SL_TOO_TIGHT"
                trigger_detail = {
                    "pool": pname, "level": plvl, "pierce_pts": round(pierce, 1),
                    "wick_ratio": round(upper_wick_ratio, 3), "est_entry": c_now,
                    "est_sl": sl_est, "est_risk_pts": risk_est, "est_tp_3R": round(c_now - 3.0 * risk_est, 1),
                }
                break

    # Pull empirical 7Y benchmark stats for M1_4H_TP3.0_W_ON if available
    emp_stats = {
        "n_trades": 379,
        "base_total_net_r": 38.72,
        "base_pf": 1.16,
        "stress_total_net_r": 26.34,
        "stress_pf": 1.10,
        "avg_risk_pts": 213.8,
        "max_dd_r": 23.24,
        "longs_net_r": 39.17,
        "shorts_net_r": -0.45,
        "longs_n": 263,
        "shorts_n": 116,
    }
    mtf_res_path = BACKTEST_DIR / "mtf_backtest_results.json"
    if mtf_res_path.exists():
        try:
            mtf_res = json.loads(mtf_res_path.read_text(encoding="utf-8"))
            m1_full = mtf_res.get("mtf_strategies", {}).get("M1_4H_TP3.0_W_ON", {}).get("base_cost", {}).get("Full", {})
            m1_stress = mtf_res.get("mtf_strategies", {}).get("M1_4H_TP3.0_W_ON", {}).get("stress_cost", {}).get("Full", {})
            if m1_full:
                emp_stats["n_trades"] = m1_full.get("n_trades", emp_stats["n_trades"])
                emp_stats["base_total_net_r"] = m1_full.get("total_net_r", emp_stats["base_total_net_r"])
                emp_stats["base_pf"] = m1_full.get("profit_factor_net", emp_stats["base_pf"])
                emp_stats["max_dd_r"] = m1_full.get("max_dd_r", emp_stats["max_dd_r"])
            if m1_stress:
                emp_stats["stress_total_net_r"] = m1_stress.get("total_net_r", emp_stats["stress_total_net_r"])
                emp_stats["stress_pf"] = m1_stress.get("profit_factor_net", emp_stats["stress_pf"])
        except Exception:
            pass

    payload = {
        "generated_at_taipei": datetime.datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d %H:%M:%S UTC+8"),
        "sleeve_name": "M1_4H_RefinedSweep (3.0R TP, Strict Weekly Bias ON)",
        "sleeve_role": "OPTIONAL_SECONDARY_SLEEVE_MAX_0.25R (Never replaces Primary Daily S2+S3)",
        "weekly_bias_gate": {
            "w_bias": w_bias,
            "w_bias_label": w_bias_lbl,
            "short_regime_veto_warning": bool(w_bias == -1),
            "warning_note": (
                "CRITICAL: 7Y M1_4H Shorts lost -0.45R (N=116) vs Longs +39.17R (N=263). "
                "While W_bias == -1 (BEARISH), use 4H chart for structural POI/sweep confirmation ONLY; "
                "DO NOT allocate live risk to standalone 4H shorts unless Judge explicitly approves."
                if w_bias == -1
                else "W_bias == +1 (BULLISH): 4H Long sleeve historically strong (+39.17R over 7Y); eligible for <= 0.25R allocation upon valid trigger."
            ),
        },
        "latest_4h_bar": {
            "datetime": dts[i_last],
            "session": str(sub["session"].iloc[i_last]),
            "contract": str(sub["contract"].iloc[i_last]),
            "open": o_now, "high": h_now, "low": l_now, "close": c_now, "volume": v_now,
            "atr14_4h": round(atr_now, 1),
            "ema20_4h": round(float(ema20[i_last]), 1),
            "ema50_4h": round(float(ema50[i_last]), 1),
            "rvol_4h": round(float(v_now / vol_sma20[i_last]), 2) if not np.isnan(vol_sma20[i_last]) and vol_sma20[i_last] > 0 else None,
            "sl_cost_floor_pts": sl_floor_pts,
        },
        "recent_6_4h_bars": [
            {
                "datetime": dts[k], "session": str(sub["session"].iloc[k]),
                "open": float(o[k]), "high": float(h[k]), "low": float(l[k]), "close": float(c[k]), "volume": int(v[k]),
            }
            for k in range(max(0, n - 6), n)
        ],
        "h4_internal_trend": "BULLISH" if h4_trend == 1 else ("BEARISH" if h4_trend == -1 else "NEUTRAL"),
        "recent_4h_swing_highs": swing_highs[-4:],
        "recent_4h_swing_lows": swing_lows[-4:],
        "active_4h_bullish_fvgs": [x for x in bull_fvgs if x["active"]][-3:],
        "active_4h_bearish_fvgs": [x for x in bear_fvgs if x["active"]][-3:],
        "active_4h_bullish_obs": [{k: v for k, v in x.items() if k != "idx"} for x in bull_obs if x["active"]][-3:],
        "active_4h_bearish_obs": [{k: v for k, v in x.items() if k != "idx"} for x in bear_obs if x["active"]][-3:],
        "m1_4h_live_signal": {
            "status": trigger_status,
            "detail": trigger_detail,
            "watch_pools": {
                "PWH": pwh, "PWL": pwl, "PDH": pdh, "PDL": pdl,
                "20D_HIGH": high_20d, "20D_LOW": low_20d,
                "latest_4H_SWING_HIGH": latest_sh_price,
                "latest_4H_SWING_LOW": latest_sl_price,
            },
        },
        "empirical_7y_benchmark": emp_stats,
    }

    out_path = BACKTEST_DIR / "current_4h_signals.json"
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved 4H structural & M1_4H signals -> {out_path} (status={trigger_status}, latest={dts[i_last]})")


if __name__ == "__main__":
    main()
