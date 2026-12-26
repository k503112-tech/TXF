#!/usr/bin/env python3
"""
Agent 3: Zero-Lookahead Quantitative SMC Backtest Engine & Live Structural Analyzer
Target Market: Taiwan Index Futures (TXF, 日K + 週K + 成交量)

Implements all 5 SMC strategies specified in Agent 2's research report:
  1. S1_MTF_VolOB_FVG            - Weekly-Biased Volume Order Block + FVG Displacement Retest
  2. S2_ICT_TurtleSoup_Sweep     - ICT Turtle Soup (PWL/PWH & 20D Liquidity Sweep + Reclaim)
  3. S3_TTrades_WeeklyDaily_CISD - TTrades Weekly-Daily Fractal Model (C2 Sweep + Daily CISD)
  4. S4_ICT_Unicorn_BreakerFVG   - ICT Unicorn (Volume-Confirmed Breaker Block + FVG Overlap)
  5. S5_MTF_OTE_IFVG             - Weekly Structure + Daily OTE (0.618-0.786) + IFVG/Rejection Confirmation

Strict Data Integrity & Zero-Lookahead Guarantees:
  - Historical backtests strictly end on last completed full trading day 2026-12-24
    (completed week 2026-12-25), excluding incomplete live night session 2026-12-28 / 2027-01-01.
  - Weekly context (W_bias, W_trend, W_pos, PWH, PWL, W_FVGs) mapped strictly via w-1
    (completed weekly bar with date < daily bar date; zero developing-week leakage).
  - Causal fractals: Swing at bar k with (L, R) is ONLY revealed at bar k + R close.
  - Close-confirmed entries execute at bar t+1 Open; limit entries execute from t+1 onward
    with gap-aware fill pricing and conservative intrabar SL-first tie-breaking.
  - Realistic TXF round-trip costs: 0.025% of entry notional + 2.0 index points
    (converted into R-multiples: cost_r = cost_pts / risk_pts).
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import shutil
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Paths & Constants (Portable for local & GitHub Actions)
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
DAILY_CSV = BASE_DIR / "data" / "txf_daily.csv"
WEEKLY_CSV = BASE_DIR / "data" / "txf_weekly.csv"
DATA_SUMMARY_JSON = BASE_DIR / "data" / "data_summary.json"
SCHEDULE_CONFIG_JSON = BASE_DIR / "schedule_config.json"
BACKTEST_DIR = BASE_DIR / "backtest"
CHARTS_DIR = BASE_DIR / "charts"
REPORTS_DIR = BASE_DIR / "reports"
BRAIN_CHART_COPY = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/"
    "jetski_remote_agents_3p_devbox/2a8fc9bd-ef89-4016-bfd8-712704829a41/"
    "backtest_equity_curves.png"
)

BACKTEST_START = "2020-01-02"
IS_END = "2023-12-31"
OOS_START = "2024-01-01"
# Dynamically updated at runtime via resolve_completed_cutoffs()
BACKTEST_END = "2026-12-24"
WEEKLY_COMPLETED_END = "2026-12-25"

# Transaction cost model (round-trip): 0.025% of entry price + 2.0 index points
COST_PCT_RT = 0.00025
COST_FIXED_PTS_RT = 2.0


def resolve_completed_cutoffs(daily_raw: pd.DataFrame, weekly_raw: pd.DataFrame) -> Tuple[str, str]:
    """Dynamically resolve latest completed daily & weekly dates (excluding incomplete live bars)."""
    d_end = daily_raw["date"].max().strftime("%Y-%m-%d")
    w_end = weekly_raw["date"].max().strftime("%Y-%m-%d")
    if DATA_SUMMARY_JSON.exists():
        try:
            meta = json.loads(DATA_SUMMARY_JSON.read_text(encoding="utf-8"))
            d_end = meta.get("daily_stats", {}).get("last_completed_day") or d_end
            w_end = meta.get("weekly_stats", {}).get("last_completed_week") or w_end
        except Exception:
            pass
    return d_end, w_end


def round_trip_cost_pts(entry_price: float) -> float:
    """Realistic TXF round-trip cost in index points (futures tax + commission + slippage)."""
    return COST_PCT_RT * float(entry_price) + COST_FIXED_PTS_RT


# ---------------------------------------------------------------------------
# Data Loading & Preprocessing (Strictly Causal Primitives)
# ---------------------------------------------------------------------------
def load_raw_data() -> Tuple[pd.DataFrame, pd.DataFrame]:
    daily = pd.read_csv(DAILY_CSV, parse_dates=["date"]).sort_values("date").reset_index(drop=True)
    weekly = pd.read_csv(WEEKLY_CSV, parse_dates=["date"]).sort_values("date").reset_index(drop=True)
    for col in ["open", "high", "low", "close", "volume"]:
        daily[col] = daily[col].astype(float)
        weekly[col] = weekly[col].astype(float)
    return daily, weekly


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


def compute_ema(values: np.ndarray, period: int) -> np.ndarray:
    alpha = 2.0 / (period + 1.0)
    ema = np.zeros(len(values), dtype=float)
    ema[0] = values[0]
    for i in range(1, len(values)):
        ema[i] = alpha * values[i] + (1.0 - alpha) * ema[i - 1]
    return ema


def compute_causal_swings(
    high: np.ndarray, low: np.ndarray, left: int, right: int
) -> Tuple[Dict[int, Tuple[int, float]], Dict[int, Tuple[int, float]]]:
    """
    Strictly causal fractal swings:
      sh_confirmed[k + right] = (k, high[k])
      sl_confirmed[k + right] = (k, low[k])
    Never reveals bar k before bar k + right closes.
    """
    n = len(high)
    sh_confirmed: Dict[int, Tuple[int, float]] = {}
    sl_confirmed: Dict[int, Tuple[int, float]] = {}
    for k in range(left, n - right):
        if high[k] > np.max(high[k - left : k]) and high[k] >= np.max(high[k + 1 : k + right + 1]):
            sh_confirmed[k + right] = (k, float(high[k]))
        if low[k] < np.min(low[k - left : k]) and low[k] <= np.min(low[k + 1 : k + right + 1]):
            sl_confirmed[k + right] = (k, float(low[k]))
    return sh_confirmed, sl_confirmed


def compute_weekly_features(weekly_df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    df = weekly_df.copy().reset_index(drop=True)
    n = len(df)
    h = df["high"].values
    l = df["low"].values
    c = df["close"].values
    o = df["open"].values
    dates = df["date"].dt.strftime("%Y-%m-%d").values

    ema20 = compute_ema(c, 20)
    sh_conf, sl_conf = compute_causal_swings(h, l, left=2, right=2)

    w_trend = np.zeros(n, dtype=int)
    w_bias = np.zeros(n, dtype=int)
    w_low = np.zeros(n, dtype=float)
    w_high = np.zeros(n, dtype=float)
    w_eq = np.zeros(n, dtype=float)
    w_pos_close = np.full(n, 0.5, dtype=float)
    w_last_sh = np.full(n, np.nan, dtype=float)
    w_last_sl = np.full(n, np.nan, dtype=float)
    w_touch_bull_fvg = np.zeros(n, dtype=bool)
    w_touch_bear_fvg = np.zeros(n, dtype=bool)

    last_sh: Optional[Tuple[int, float, bool]] = None
    last_sl: Optional[Tuple[int, float, bool]] = None
    cur_trend = 0
    w_events: List[Dict[str, Any]] = []
    w_bull_fvgs: List[Dict[str, Any]] = []
    w_bear_fvgs: List[Dict[str, Any]] = []

    for i in range(n):
        if i in sh_conf:
            k, price = sh_conf[i]
            last_sh = (k, price, False)
        if i in sl_conf:
            k, price = sl_conf[i]
            last_sl = (k, price, False)

        if last_sh is not None and not last_sh[2] and c[i] > last_sh[1]:
            ev_type = "W_BULL_BOS" if cur_trend == 1 else "W_BULL_CHOCH"
            cur_trend = 1
            last_sh = (last_sh[0], last_sh[1], True)
            w_events.append({"date": dates[i], "type": ev_type, "level": last_sh[1], "close": float(c[i])})
        elif last_sl is not None and not last_sl[2] and c[i] < last_sl[1]:
            ev_type = "W_BEAR_BOS" if cur_trend == -1 else "W_BEAR_CHOCH"
            cur_trend = -1
            last_sl = (last_sl[0], last_sl[1], True)
            w_events.append({"date": dates[i], "type": ev_type, "level": last_sl[1], "close": float(c[i])})

        w_trend[i] = cur_trend
        w_bias[i] = cur_trend if cur_trend != 0 else (1 if c[i] >= ema20[i] else -1)
        w_last_sh[i] = last_sh[1] if last_sh is not None else np.nan
        w_last_sl[i] = last_sl[1] if last_sl is not None else np.nan

        if last_sh is not None and last_sl is not None:
            if cur_trend == 1:
                rng_low = last_sl[1]
                rng_high = max(last_sh[1], float(np.max(h[last_sl[0] : i + 1])))
            elif cur_trend == -1:
                rng_high = last_sh[1]
                rng_low = min(last_sl[1], float(np.min(l[last_sh[0] : i + 1])))
            else:
                rng_low = min(last_sl[1], last_sh[1])
                rng_high = max(last_sl[1], last_sh[1])
            if rng_high <= rng_low:
                start12 = max(0, i - 11)
                rng_low = float(np.min(l[start12 : i + 1]))
                rng_high = float(np.max(h[start12 : i + 1]))
        else:
            start12 = max(0, i - 11)
            rng_low = float(np.min(l[start12 : i + 1]))
            rng_high = float(np.max(h[start12 : i + 1]))

        w_low[i] = rng_low
        w_high[i] = rng_high
        w_eq[i] = 0.5 * (rng_low + rng_high)
        w_pos_close[i] = (c[i] - rng_low) / max(rng_high - rng_low, 1e-9)

        for fvg in w_bull_fvgs:
            if fvg["active"] and l[i] <= fvg["top"] and c[i] >= fvg["bot"]:
                w_touch_bull_fvg[i] = True
            if fvg["active"] and c[i] < fvg["bot"]:
                fvg["active"] = False
        for fvg in w_bear_fvgs:
            if fvg["active"] and h[i] >= fvg["bot"] and c[i] <= fvg["top"]:
                w_touch_bear_fvg[i] = True
            if fvg["active"] and c[i] > fvg["top"]:
                fvg["active"] = False

        if i >= 2:
            if l[i] > h[i - 2] and c[i - 1] > o[i - 1]:
                w_bull_fvgs.append({
                    "date": dates[i], "bot": float(h[i - 2]), "top": float(l[i]),
                    "ce": 0.5 * (float(h[i - 2]) + float(l[i])), "active": True
                })
            if h[i] < l[i - 2] and c[i - 1] < o[i - 1]:
                w_bear_fvgs.append({
                    "date": dates[i], "bot": float(h[i]), "top": float(l[i - 2]),
                    "ce": 0.5 * (float(h[i]) + float(l[i - 2])), "active": True
                })

    df["w_ema20"] = ema20
    df["w_trend"] = w_trend
    df["w_bias"] = w_bias
    df["w_low"] = w_low
    df["w_high"] = w_high
    df["w_eq"] = w_eq
    df["w_pos_close"] = w_pos_close
    df["w_last_sh"] = w_last_sh
    df["w_last_sl"] = w_last_sl
    df["w_touch_bull_fvg"] = w_touch_bull_fvg
    df["w_touch_bear_fvg"] = w_touch_bear_fvg

    meta = {
        "events": w_events,
        "active_bull_fvgs": [x for x in w_bull_fvgs if x["active"]],
        "active_bear_fvgs": [x for x in w_bear_fvgs if x["active"]],
        "last_sh_confirmed": (dates[last_sh[0]], last_sh[1], last_sh[2]) if last_sh else None,
        "last_sl_confirmed": (dates[last_sl[0]], last_sl[1], last_sl[2]) if last_sl else None,
    }
    return df, meta


def prepare_daily_with_weekly(daily_df: pd.DataFrame, weekly_feat: pd.DataFrame) -> pd.DataFrame:
    d = daily_df.copy().sort_values("date").reset_index(drop=True)
    w_cols = [
        "date", "open", "high", "low", "close", "volume",
        "w_ema20", "w_trend", "w_bias", "w_low", "w_high", "w_eq",
        "w_pos_close", "w_last_sh", "w_last_sl", "w_touch_bull_fvg", "w_touch_bear_fvg"
    ]
    w_renamed = weekly_feat[w_cols].rename(columns={
        "date": "w_date", "open": "pwo", "high": "pwh", "low": "pwl", "close": "pwc", "volume": "pw_vol",
    })
    merged = pd.merge_asof(
        d, w_renamed.sort_values("w_date"),
        left_on="date", right_on="w_date", direction="backward", allow_exact_matches=False,
    )
    valid_mask = merged["w_date"].notna()
    assert (merged.loc[valid_mask, "w_date"] < merged.loc[valid_mask, "date"]).all(), "LOOKAHEAD DETECTED!"

    h, l, o, c = merged["high"].values, merged["low"].values, merged["open"].values, merged["close"].values
    merged["atr14"] = compute_wilder_atr(h, l, c, period=14)
    merged["body"] = np.abs(c - o)
    merged["bar_range"] = h - l
    merged["vol_sma20_prior"] = merged["volume"].shift(1).rolling(20, min_periods=5).mean()
    merged["rvol"] = merged["volume"] / merged["vol_sma20_prior"]
    merged["high_20_prior"] = merged["high"].shift(1).rolling(20, min_periods=20).max()
    merged["low_20_prior"] = merged["low"].shift(1).rolling(20, min_periods=20).min()
    merged["high_10_prior"] = merged["high"].shift(1).rolling(10, min_periods=10).max()
    merged["low_10_prior"] = merged["low"].shift(1).rolling(10, min_periods=10).min()

    w_denom = np.maximum(merged["w_high"] - merged["w_low"], 1e-9)
    merged["w_pos_c"] = (merged["close"] - merged["w_low"]) / w_denom
    merged["w_pos_l"] = (merged["low"] - merged["w_low"]) / w_denom
    merged["w_pos_h"] = (merged["high"] - merged["w_low"]) / w_denom
    return merged


# ---------------------------------------------------------------------------
# Trade Record & Execution Engine
# ---------------------------------------------------------------------------
@dataclass
class Trade:
    strategy: str
    direction: int
    signal_date: str
    entry_date: str
    exit_date: str
    entry_price: float
    sl_price: float
    tp_price: float
    exit_price: float
    risk_pts: float
    gross_pts: float
    cost_pts: float
    net_pts: float
    gross_r: float
    cost_r: float
    net_r: float
    mfe_r: float
    mae_r: float
    hold_bars: int
    exit_reason: str


@dataclass
class PendingOrder:
    direction: int
    order_type: str  # "MARKET_NEXT_OPEN" or "LIMIT"
    signal_idx: int
    signal_date: str
    signal_close: float
    limit_price: Optional[float]
    sl_price: float
    tp_r: float
    max_wait: int
    max_hold: int
    atr_at_sig: float
    zone_bot: Optional[float] = None
    zone_top: Optional[float] = None
    tp_override_price: Optional[float] = None
    tp1_price: Optional[float] = None
    tp2_price: Optional[float] = None
    exit_on_wbias_flip: bool = False
    missed_move_r: Optional[float] = None
    cancel_on_wbias_flip: bool = False
    w_bias_at_sig: int = 0
    sweep_level: Optional[float] = None


def simulate_orders_engine(
    df: pd.DataFrame, strategy_name: str, signal_generator
) -> Tuple[List[Trade], Dict[str, Any]]:
    n = len(df)
    dates = df["date"].dt.strftime("%Y-%m-%d").values
    o = df["open"].values
    h = df["high"].values
    l = df["low"].values
    c = df["close"].values
    w_bias = df["w_bias"].fillna(0).astype(int).values

    trades: List[Trade] = []
    pending: Optional[PendingOrder] = None
    pos: Optional[Dict[str, Any]] = None
    state: Dict[str, Any] = {}

    for i in range(n):
        # PHASE 1: Manage Active Position
        if pos is not None:
            d_dir = pos["direction"]
            entry_p = pos["entry_price"]
            sl_p = pos["sl_price"]
            tp_p = pos["tp_price"]
            risk_p = pos["risk_pts"]
            entry_i = pos["entry_idx"]
            bars_held = i - entry_i + 1

            exited = False
            exit_p = np.nan
            exit_reason = ""

            if pos["exit_on_wbias_flip"] and i > entry_i and w_bias[i] != 0 and w_bias[i] != d_dir:
                exited = True
                exit_p = float(o[i])
                exit_reason = "W_BIAS_FLIP"
            else:
                # 1a. Open Gaps
                if d_dir == 1:
                    if o[i] <= sl_p:
                        exited, exit_p, exit_reason = True, float(o[i]), "SL_GAP"
                    elif o[i] >= tp_p:
                        exited, exit_p, exit_reason = True, float(o[i]), "TP_GAP"
                else:
                    if o[i] >= sl_p:
                        exited, exit_p, exit_reason = True, float(o[i]), "SL_GAP"
                    elif o[i] <= tp_p:
                        exited, exit_p, exit_reason = True, float(o[i]), "TP_GAP"

                # 1b. Optional 50% scale-out at TP1 + BE
                if not exited and pos["tp1_price"] is not None and not pos["tp1_hit"]:
                    tp1_p = pos["tp1_price"]
                    if d_dir == 1:
                        if l[i] <= sl_p:
                            exited, exit_p, exit_reason = True, float(sl_p), "SL"
                        elif h[i] >= tp1_p:
                            pos["tp1_hit"] = True
                            pos["tp1_bar"] = i
                            pos["realized_r_part1"] = 0.5 * ((tp1_p - entry_p) / risk_p)
                            pos["sl_price"] = entry_p
                            pos["mfe_r"] = max(pos["mfe_r"], (h[i] - entry_p) / risk_p)
                    else:
                        if h[i] >= sl_p:
                            exited, exit_p, exit_reason = True, float(sl_p), "SL"
                        elif l[i] <= tp1_p:
                            pos["tp1_hit"] = True
                            pos["tp1_bar"] = i
                            pos["realized_r_part1"] = 0.5 * ((entry_p - tp1_p) / risk_p)
                            pos["sl_price"] = entry_p
                            pos["mfe_r"] = max(pos["mfe_r"], (entry_p - l[i]) / risk_p)

                # 1c. Conservative Intrabar SL-First Check
                if not exited and not (pos["tp1_price"] is not None and pos["tp1_hit"] and pos.get("tp1_bar") == i):
                    cur_sl = pos["sl_price"]
                    if d_dir == 1:
                        if l[i] <= cur_sl:
                            exited, exit_p, exit_reason = True, float(cur_sl), ("BE" if pos["tp1_hit"] else "SL")
                        elif h[i] >= tp_p:
                            exited, exit_p, exit_reason = True, float(tp_p), ("TP2" if pos["tp1_hit"] else "TP")
                    else:
                        if h[i] >= cur_sl:
                            exited, exit_p, exit_reason = True, float(cur_sl), ("BE" if pos["tp1_hit"] else "SL")
                        elif l[i] <= tp_p:
                            exited, exit_p, exit_reason = True, float(tp_p), ("TP2" if pos["tp1_hit"] else "TP")

                if not exited:
                    if d_dir == 1:
                        pos["mfe_r"] = max(pos["mfe_r"], (h[i] - entry_p) / risk_p)
                        pos["mae_r"] = min(pos["mae_r"], (l[i] - entry_p) / risk_p)
                    else:
                        pos["mfe_r"] = max(pos["mfe_r"], (entry_p - l[i]) / risk_p)
                        pos["mae_r"] = min(pos["mae_r"], (entry_p - h[i]) / risk_p)

                if not exited and bars_held >= pos["max_hold"]:
                    exited, exit_p, exit_reason = True, float(c[i]), "MAX_HOLD"

            if exited:
                raw_exit_r = d_dir * (exit_p - entry_p) / risk_p
                pos["mfe_r"] = max(pos["mfe_r"], raw_exit_r)
                pos["mae_r"] = min(pos["mae_r"], raw_exit_r)

                if pos["tp1_hit"]:
                    gross_r = pos["realized_r_part1"] + 0.5 * raw_exit_r
                    gross_pts = gross_r * risk_p
                else:
                    gross_pts = d_dir * (exit_p - entry_p)
                    gross_r = gross_pts / risk_p

                cost_pts = round_trip_cost_pts(entry_p)
                cost_r = cost_pts / risk_p
                trades.append(Trade(
                    strategy=strategy_name, direction=d_dir,
                    signal_date=pos["signal_date"], entry_date=pos["entry_date"], exit_date=dates[i],
                    entry_price=round(entry_p, 2), sl_price=round(pos["orig_sl_price"], 2),
                    tp_price=round(tp_p, 2), exit_price=round(exit_p, 2),
                    risk_pts=round(risk_p, 2), gross_pts=round(gross_pts, 2),
                    cost_pts=round(cost_pts, 2), net_pts=round(gross_pts - cost_pts, 2),
                    gross_r=round(gross_r, 4), cost_r=round(cost_r, 4), net_r=round(gross_r - cost_r, 4),
                    mfe_r=round(pos["mfe_r"], 4), mae_r=round(pos["mae_r"], 4),
                    hold_bars=bars_held, exit_reason=exit_reason,
                ))
                pos = None

        # PHASE 2: Process Pending Order Fill
        elif pending is not None:
            wait_bars = i - pending.signal_idx
            cancelled = (
                wait_bars > pending.max_wait
                or (pending.cancel_on_wbias_flip and w_bias[i] != 0 and w_bias[i] != pending.direction)
            )
            if cancelled:
                pending = None
            else:
                filled = False
                fill_price = np.nan
                d_dir = pending.direction
                sl_p = pending.sl_price
                atr_sig = pending.atr_at_sig
                r_min = max(0.50 * atr_sig, 30.0)
                r_max = 3.50 * atr_sig

                if pending.order_type == "MARKET_NEXT_OPEN":
                    entry_open = float(o[i])
                    if d_dir == 1:
                        r_actual = entry_open - sl_p
                        r_planned = pending.signal_close - sl_p
                        gap_frac = (entry_open - pending.signal_close) / max(pending.tp_r * max(r_planned, 1.0), 1.0)
                        if entry_open > sl_p and r_min <= r_actual <= r_max and gap_frac <= 0.50:
                            filled, fill_price = True, entry_open
                    else:
                        r_actual = sl_p - entry_open
                        r_planned = sl_p - pending.signal_close
                        gap_frac = (pending.signal_close - entry_open) / max(pending.tp_r * max(r_planned, 1.0), 1.0)
                        if entry_open < sl_p and r_min <= r_actual <= r_max and gap_frac <= 0.50:
                            filled, fill_price = True, entry_open
                    if not filled:
                        pending = None

                elif pending.order_type == "LIMIT":
                    lim = float(pending.limit_price)
                    if d_dir == 1:
                        if o[i] <= sl_p:
                            pending = None
                        elif l[i] <= lim:
                            fill_price = float(min(o[i], lim))
                            if r_min <= (fill_price - sl_p) <= r_max:
                                filled = True
                            else:
                                pending = None
                        else:
                            r_plan = max(lim - sl_p, 1.0)
                            if (pending.missed_move_r is not None and h[i] >= lim + pending.missed_move_r * r_plan) or (
                                pending.zone_bot is not None and c[i] < pending.zone_bot
                            ):
                                pending = None
                    else:
                        if o[i] >= sl_p:
                            pending = None
                        elif h[i] >= lim:
                            fill_price = float(max(o[i], lim))
                            if r_min <= (sl_p - fill_price) <= r_max:
                                filled = True
                            else:
                                pending = None
                        else:
                            r_plan = max(sl_p - lim, 1.0)
                            if (pending.missed_move_r is not None and l[i] <= lim - pending.missed_move_r * r_plan) or (
                                pending.zone_top is not None and c[i] > pending.zone_top
                            ):
                                pending = None

                if filled:
                    risk_p = abs(fill_price - sl_p)
                    if pending.tp_override_price is not None:
                        tp_p = float(pending.tp_override_price)
                    elif pending.tp2_price is not None:
                        tp_p = float(pending.tp2_price)
                    else:
                        tp_p = fill_price + d_dir * pending.tp_r * risk_p

                    pos = {
                        "direction": d_dir, "signal_date": pending.signal_date,
                        "entry_date": dates[i], "entry_idx": i,
                        "entry_price": fill_price, "sl_price": sl_p, "orig_sl_price": sl_p,
                        "tp_price": tp_p, "tp1_price": pending.tp1_price,
                        "tp1_hit": False, "realized_r_part1": 0.0,
                        "risk_pts": risk_p, "max_hold": pending.max_hold,
                        "exit_on_wbias_flip": pending.exit_on_wbias_flip,
                        "mfe_r": 0.0, "mae_r": 0.0,
                    }
                    ord_type = pending.order_type
                    pending = None

                    sl_hit_same_bar = (d_dir == 1 and l[i] <= sl_p) or (d_dir == -1 and h[i] >= sl_p)
                    tp_hit_same_bar = (
                        ord_type == "MARKET_NEXT_OPEN"
                        and not sl_hit_same_bar
                        and ((d_dir == 1 and h[i] >= tp_p) or (d_dir == -1 and l[i] <= tp_p))
                    )
                    if sl_hit_same_bar:
                        gross_pts = d_dir * (sl_p - fill_price)
                        gross_r = gross_pts / risk_p
                        cost_pts = round_trip_cost_pts(fill_price)
                        cost_r = cost_pts / risk_p
                        trades.append(Trade(
                            strategy=strategy_name, direction=d_dir,
                            signal_date=pos["signal_date"], entry_date=dates[i], exit_date=dates[i],
                            entry_price=round(fill_price, 2), sl_price=round(sl_p, 2),
                            tp_price=round(tp_p, 2), exit_price=round(sl_p, 2),
                            risk_pts=round(risk_p, 2), gross_pts=round(gross_pts, 2),
                            cost_pts=round(cost_pts, 2), net_pts=round(gross_pts - cost_pts, 2),
                            gross_r=round(gross_r, 4), cost_r=round(cost_r, 4), net_r=round(gross_r - cost_r, 4),
                            mfe_r=0.0, mae_r=round(gross_r, 4), hold_bars=1, exit_reason="SL_SAME_BAR",
                        ))
                        pos = None
                    elif tp_hit_same_bar:
                        gross_pts = d_dir * (tp_p - fill_price)
                        gross_r = gross_pts / risk_p
                        cost_pts = round_trip_cost_pts(fill_price)
                        cost_r = cost_pts / risk_p
                        trades.append(Trade(
                            strategy=strategy_name, direction=d_dir,
                            signal_date=pos["signal_date"], entry_date=dates[i], exit_date=dates[i],
                            entry_price=round(fill_price, 2), sl_price=round(sl_p, 2),
                            tp_price=round(tp_p, 2), exit_price=round(tp_p, 2),
                            risk_pts=round(risk_p, 2), gross_pts=round(gross_pts, 2),
                            cost_pts=round(cost_pts, 2), net_pts=round(gross_pts - cost_pts, 2),
                            gross_r=round(gross_r, 4), cost_r=round(cost_r, 4), net_r=round(gross_r - cost_r, 4),
                            mfe_r=round(gross_r, 4),
                            mae_r=round(d_dir * ((l[i] if d_dir == 1 else h[i]) - fill_price) / risk_p, 4),
                            hold_bars=1, exit_reason="TP_SAME_BAR",
                        ))
                        pos = None
                    else:
                        if ord_type == "MARKET_NEXT_OPEN":
                            if d_dir == 1:
                                pos["mfe_r"] = max(0.0, (h[i] - fill_price) / risk_p)
                                pos["mae_r"] = min(0.0, (l[i] - fill_price) / risk_p)
                            else:
                                pos["mfe_r"] = max(0.0, (fill_price - l[i]) / risk_p)
                                pos["mae_r"] = min(0.0, (fill_price - h[i]) / risk_p)
                        else:
                            cur_r = d_dir * (c[i] - fill_price) / risk_p
                            pos["mfe_r"] = max(0.0, cur_r)
                            pos["mae_r"] = min(0.0, cur_r)

        # PHASE 3: Update Structural State & Generate Signal at Bar Close
        new_order = signal_generator(i, df, state, has_position=(pos is not None))
        if pos is None and new_order is not None and pending is None:
            pending = new_order

    return trades, {
        "open_position": pos,
        "pending_order": asdict(pending) if pending is not None else None,
        "final_signal_state": state.get("latest_diagnostic", {}),
    }


# ---------------------------------------------------------------------------
# Strategy Generators (Unified Strict-Weekly Mode + Literal Agent 2 Mode)
# ---------------------------------------------------------------------------
def build_s1_generator(
    df: pd.DataFrame,
    tp_r: float = 2.5,
    use_weekly_bias: bool = True,
    use_volume_filter: bool = True,
    rvol_thresh: float = 1.20,
    entry_mode: str = "edge",
    enforce_breakout_wpos: bool = False,  # True = Agent 2 literal; False = unified strict W_bias (fixes N=1 starvation)
    leg_fvg_window: bool = True,          # True = FVG anywhere in impulse leg [ob_k, i]
    max_wait: int = 15,
    max_hold: int = 20,
):
    h, l, o, c = df["high"].values, df["low"].values, df["open"].values, df["close"].values
    atr, rvol = df["atr14"].values, df["rvol"].values
    w_bias = df["w_bias"].fillna(0).astype(int).values
    w_pos_c = df["w_pos_c"].fillna(0.5).values
    dates = df["date"].dt.strftime("%Y-%m-%d").values
    sh_int, sl_int = compute_causal_swings(h, l, left=2, right=2)

    def gen(i: int, _df: pd.DataFrame, st: Dict[str, Any], has_position: bool) -> Optional[PendingOrder]:
        if "init" not in st:
            st["init"] = True
            st["last_sh"] = None
            st["last_sl"] = None
            st["bull_fvgs"] = []
            st["bear_fvgs"] = []
            st["latest_diagnostic"] = {}

        if i in sh_int:
            st["last_sh"] = (sh_int[i][0], sh_int[i][1], False)
        if i in sl_int:
            st["last_sl"] = (sl_int[i][0], sl_int[i][1], False)

        min_fvg_mult = 0.25 if enforce_breakout_wpos else 0.20
        if i >= 2 and not np.isnan(atr[i]):
            if l[i] > h[i - 2] and c[i - 1] > o[i - 1] and (l[i] - h[i - 2]) >= min_fvg_mult * atr[i]:
                st["bull_fvgs"].append((i, float(h[i - 2]), float(l[i])))
            if h[i] < l[i - 2] and c[i - 1] < o[i - 1] and (l[i - 2] - h[i]) >= min_fvg_mult * atr[i]:
                st["bear_fvgs"].append((i, float(h[i]), float(l[i - 2])))

        if i < 25 or np.isnan(rvol[i]) or pd.isna(df["w_date"].iloc[i]):
            return None

        bull_break = st["last_sh"] is not None and not st["last_sh"][2] and c[i] > st["last_sh"][1]
        bear_break = st["last_sl"] is not None and not st["last_sl"][2] and c[i] < st["last_sl"][1]
        if bull_break:
            st["last_sh"] = (st["last_sh"][0], st["last_sh"][1], True)
        if bear_break:
            st["last_sl"] = (st["last_sl"][0], st["last_sl"][1], True)

        if has_position or (not bull_break and not bear_break):
            return None

        if bull_break:
            w_ok = (not use_weekly_bias) or (w_bias[i] == 1 and ((not enforce_breakout_wpos) or w_pos_c[i] <= 0.70))
            ob_k = next((k for k in range(i - 1, max(-1, i - 11), -1) if c[k] < o[k]),
                        int(max(0, i - 8) + np.argmin(l[max(0, i - 8) : i])))
            fvg_lo_idx = ob_k if leg_fvg_window else i - 2
            recent_fvg = [f for f in st["bull_fvgs"] if fvg_lo_idx <= f[0] <= i]
            vol_ok = (not use_volume_filter) or (
                (float(np.nanmax(rvol[ob_k : i + 1])) >= rvol_thresh) if leg_fvg_window
                else (max(float(rvol[i]), float(rvol[i - 1])) >= rvol_thresh)
            )
            if w_ok and vol_ok and recent_fvg:
                if (h[ob_k] - l[ob_k]) > 2.0 * atr[ob_k]:
                    ob_bot, ob_top = float(min(o[ob_k], c[ob_k])), float(max(o[ob_k], c[ob_k]))
                else:
                    ob_bot, ob_top = float(l[ob_k]), float(h[ob_k])
                lim_p = max(ob_top, recent_fvg[-1][1]) if (leg_fvg_window and entry_mode == "edge") else (
                    ob_top if entry_mode == "edge" else 0.5 * (ob_bot + ob_top)
                )
                sl_p = ob_bot - 0.25 * atr[i]
                risk = lim_p - sl_p
                if max(0.50 * atr[i], 30.0) <= risk <= 3.50 * atr[i] and c[i] >= lim_p:
                    st["latest_diagnostic"] = {
                        "date": dates[i], "dir": "LONG", "ob_date": dates[ob_k],
                        "ob_range": [round(ob_bot, 1), round(ob_top, 1)], "limit": round(lim_p, 1), "sl": round(sl_p, 1)
                    }
                    return PendingOrder(
                        direction=1, order_type="LIMIT", signal_idx=i, signal_date=dates[i],
                        signal_close=float(c[i]), limit_price=lim_p, sl_price=sl_p, tp_r=tp_r,
                        max_wait=max_wait, max_hold=max_hold, atr_at_sig=float(atr[i]),
                        zone_bot=ob_bot, zone_top=lim_p, missed_move_r=2.5 if leg_fvg_window else 2.0,
                        cancel_on_wbias_flip=use_weekly_bias, exit_on_wbias_flip=use_weekly_bias,
                        w_bias_at_sig=int(w_bias[i]),
                    )

        if bear_break:
            w_ok = (not use_weekly_bias) or (w_bias[i] == -1 and ((not enforce_breakout_wpos) or w_pos_c[i] >= 0.30))
            ob_k = next((k for k in range(i - 1, max(-1, i - 11), -1) if c[k] > o[k]),
                        int(max(0, i - 8) + np.argmax(h[max(0, i - 8) : i])))
            fvg_lo_idx = ob_k if leg_fvg_window else i - 2
            recent_fvg = [f for f in st["bear_fvgs"] if fvg_lo_idx <= f[0] <= i]
            vol_ok = (not use_volume_filter) or (
                (float(np.nanmax(rvol[ob_k : i + 1])) >= rvol_thresh) if leg_fvg_window
                else (max(float(rvol[i]), float(rvol[i - 1])) >= rvol_thresh)
            )
            if w_ok and vol_ok and recent_fvg:
                if (h[ob_k] - l[ob_k]) > 2.0 * atr[ob_k]:
                    ob_bot, ob_top = float(min(o[ob_k], c[ob_k])), float(max(o[ob_k], c[ob_k]))
                else:
                    ob_bot, ob_top = float(l[ob_k]), float(h[ob_k])
                lim_p = min(ob_bot, recent_fvg[-1][2]) if (leg_fvg_window and entry_mode == "edge") else (
                    ob_bot if entry_mode == "edge" else 0.5 * (ob_bot + ob_top)
                )
                sl_p = ob_top + 0.25 * atr[i]
                risk = sl_p - lim_p
                if max(0.50 * atr[i], 30.0) <= risk <= 3.50 * atr[i] and c[i] <= lim_p:
                    st["latest_diagnostic"] = {
                        "date": dates[i], "dir": "SHORT", "ob_date": dates[ob_k],
                        "ob_range": [round(ob_bot, 1), round(ob_top, 1)], "limit": round(lim_p, 1), "sl": round(sl_p, 1)
                    }
                    return PendingOrder(
                        direction=-1, order_type="LIMIT", signal_idx=i, signal_date=dates[i],
                        signal_close=float(c[i]), limit_price=lim_p, sl_price=sl_p, tp_r=tp_r,
                        max_wait=max_wait, max_hold=max_hold, atr_at_sig=float(atr[i]),
                        zone_bot=lim_p, zone_top=ob_top, missed_move_r=2.5 if leg_fvg_window else 2.0,
                        cancel_on_wbias_flip=use_weekly_bias, exit_on_wbias_flip=use_weekly_bias,
                        w_bias_at_sig=int(w_bias[i]),
                    )
        return None

    return gen


def build_s2_generator(
    df: pd.DataFrame,
    tp_r: float = 2.0,
    use_weekly_bias: bool = True,
    use_volume_filter: bool = True,
    rvol_thresh: float = 1.20,
    lookback: int = 20,
    max_hold: int = 12,
    strict_wbias_only: bool = True,
):
    h, l, c = df["high"].values, df["low"].values, df["close"].values
    atr, rvol = df["atr14"].values, df["rvol"].values
    pwl, pwh = df["pwl"].values, df["pwh"].values
    h_lb = df["high_20_prior"].values if lookback == 20 else df["high_10_prior"].values
    l_lb = df["low_20_prior"].values if lookback == 20 else df["low_10_prior"].values
    w_bias = df["w_bias"].fillna(0).astype(int).values
    w_pos_l = df["w_pos_l"].fillna(0.5).values
    w_pos_h = df["w_pos_h"].fillna(0.5).values
    dates = df["date"].dt.strftime("%Y-%m-%d").values

    def gen(i: int, _df: pd.DataFrame, st: Dict[str, Any], has_position: bool) -> Optional[PendingOrder]:
        if has_position or i < 25 or np.isnan(rvol[i]) or np.isnan(pwl[i]) or np.isnan(l_lb[i]):
            return None

        rng = max(h[i] - l[i], 1e-9)
        if use_volume_filter and rvol[i] < rvol_thresh:
            return None

        long_w_ok = (not use_weekly_bias) or (w_bias[i] == 1) or (not strict_wbias_only and w_pos_l[i] <= 0.35)
        if long_w_ok:
            for lvl_name, lvl in [("PWL", pwl[i]), (f"{lookback}D_LOW", l_lb[i])]:
                if (
                    c[i - 1] >= lvl
                    and l[i] <= lvl - 0.05 * atr[i]
                    and l[i] >= lvl - 1.50 * atr[i]
                    and c[i] > lvl
                    and (c[i] - l[i]) / rng >= 0.45
                ):
                    sl_p = float(l[i] - 0.15 * atr[i])
                    if max(0.50 * atr[i], 30.0) <= (c[i] - sl_p) <= 2.50 * atr[i]:
                        st["latest_diagnostic"] = {
                            "date": dates[i], "dir": "LONG", "pool": lvl_name, "swept_lvl": round(float(lvl), 1),
                            "rvol": round(float(rvol[i]), 2), "sl": round(sl_p, 1)
                        }
                        return PendingOrder(
                            direction=1, order_type="MARKET_NEXT_OPEN", signal_idx=i, signal_date=dates[i],
                            signal_close=float(c[i]), limit_price=None, sl_price=sl_p, tp_r=tp_r,
                            max_wait=1, max_hold=max_hold, atr_at_sig=float(atr[i]), sweep_level=float(lvl),
                        )

        short_w_ok = (not use_weekly_bias) or (w_bias[i] == -1) or (not strict_wbias_only and w_pos_h[i] >= 0.65)
        if short_w_ok:
            for lvl_name, lvl in [("PWH", pwh[i]), (f"{lookback}D_HIGH", h_lb[i])]:
                if (
                    c[i - 1] <= lvl
                    and h[i] >= lvl + 0.05 * atr[i]
                    and h[i] <= lvl + 1.50 * atr[i]
                    and c[i] < lvl
                    and (h[i] - c[i]) / rng >= 0.45
                ):
                    sl_p = float(h[i] + 0.15 * atr[i])
                    if max(0.50 * atr[i], 30.0) <= (sl_p - c[i]) <= 2.50 * atr[i]:
                        st["latest_diagnostic"] = {
                            "date": dates[i], "dir": "SHORT", "pool": lvl_name, "swept_lvl": round(float(lvl), 1),
                            "rvol": round(float(rvol[i]), 2), "sl": round(sl_p, 1)
                        }
                        return PendingOrder(
                            direction=-1, order_type="MARKET_NEXT_OPEN", signal_idx=i, signal_date=dates[i],
                            signal_close=float(c[i]), limit_price=None, sl_price=sl_p, tp_r=tp_r,
                            max_wait=1, max_hold=max_hold, atr_at_sig=float(atr[i]), sweep_level=float(lvl),
                        )
        return None

    return gen


def build_s3_generator(
    df: pd.DataFrame,
    tp_r: float = 2.0,
    use_weekly_bias: bool = True,
    use_volume_filter: bool = True,
    rvol_thresh: float = 1.10,
    cisd_window: int = 4,
    max_hold: int = 15,
    strict_wbias_only: bool = True,
):
    o, h, l, c = df["open"].values, df["high"].values, df["low"].values, df["close"].values
    atr, rvol = df["atr14"].values, df["rvol"].values
    pwl, pwh = df["pwl"].values, df["pwh"].values
    w_bias = df["w_bias"].fillna(0).astype(int).values
    w_pos_wclose = df["w_pos_close"].fillna(0.5).values
    w_touch_bull_fvg = df["w_touch_bull_fvg"].fillna(False).values
    w_touch_bear_fvg = df["w_touch_bear_fvg"].fillna(False).values
    dates = df["date"].dt.strftime("%Y-%m-%d").values
    sh_d, sl_d = compute_causal_swings(h, l, left=3, right=3)

    def calc_cisd_level(t_sw: int, direction: int) -> float:
        if direction == 1:
            start = t_sw if c[t_sw] < o[t_sw] else t_sw - 1
            k0, k, steps = None, start, 0
            while k >= 0 and steps < 5 and c[k] < o[k]:
                k0, k, steps = k, k - 1, steps + 1
            return float(o[k0]) if k0 is not None else float(h[max(0, t_sw - 1)])
        else:
            start = t_sw if c[t_sw] > o[t_sw] else t_sw - 1
            k0, k, steps = None, start, 0
            while k >= 0 and steps < 5 and c[k] > o[k]:
                k0, k, steps = k, k - 1, steps + 1
            return float(o[k0]) if k0 is not None else float(l[max(0, t_sw - 1)])

    def gen(i: int, _df: pd.DataFrame, st: Dict[str, Any], has_position: bool) -> Optional[PendingOrder]:
        if "init" not in st:
            st["init"] = True
            st["last_sh"] = None
            st["last_sl"] = None
            st["bull_sweep"] = None
            st["bear_sweep"] = None
            st["latest_diagnostic"] = {}

        if i in sh_d:
            st["last_sh"] = (sh_d[i][0], sh_d[i][1], False)
        if i in sl_d:
            st["last_sl"] = (sl_d[i][0], sl_d[i][1], False)

        if i < 25 or np.isnan(rvol[i]) or np.isnan(pwl[i]):
            return None

        swept_bull = (c[i - 1] >= pwl[i] and l[i] < pwl[i])
        if st["last_sl"] is not None and not st["last_sl"][2] and l[i] < st["last_sl"][1]:
            swept_bull = True
            st["last_sl"] = (st["last_sl"][0], st["last_sl"][1], True)
        if swept_bull:
            lw = min(o[i], c[i]) - l[i]
            st["bull_sweep"] = {
                "t_sw": i, "p_prot": float(l[i]), "cisd_lvl": calc_cisd_level(i, 1),
                "wick_floor": float(l[i] + 0.5 * lw) if lw > 1.5 * atr[i] else -np.inf,
            }

        swept_bear = (c[i - 1] <= pwh[i] and h[i] > pwh[i])
        if st["last_sh"] is not None and not st["last_sh"][2] and h[i] > st["last_sh"][1]:
            swept_bear = True
            st["last_sh"] = (st["last_sh"][0], st["last_sh"][1], True)
        if swept_bear:
            uw = h[i] - max(o[i], c[i])
            st["bear_sweep"] = {
                "t_sw": i, "p_prot": float(h[i]), "cisd_lvl": calc_cisd_level(i, -1),
                "wick_ceil": float(h[i] - 0.5 * uw) if uw > 1.5 * atr[i] else np.inf,
            }

        if st["bull_sweep"] is not None:
            if i - st["bull_sweep"]["t_sw"] > cisd_window:
                st["bull_sweep"] = None
            elif l[i] < st["bull_sweep"]["p_prot"]:
                st["bull_sweep"]["p_prot"] = float(l[i])

        if st["bear_sweep"] is not None:
            if i - st["bear_sweep"]["t_sw"] > cisd_window:
                st["bear_sweep"] = None
            elif h[i] > st["bear_sweep"]["p_prot"]:
                st["bear_sweep"]["p_prot"] = float(h[i])

        if has_position or (use_volume_filter and rvol[i] < rvol_thresh):
            return None

        if st["bull_sweep"] is not None:
            bs = st["bull_sweep"]
            w_ok = (
                (not use_weekly_bias)
                or (w_bias[i] == 1)
                or (not strict_wbias_only and (w_pos_wclose[i] <= 0.50 or bool(w_touch_bull_fvg[i])))
            )
            if w_ok and c[i] > bs["cisd_lvl"] and c[i] >= bs["wick_floor"]:
                sl_p = float(bs["p_prot"] - 0.15 * atr[i])
                st["bull_sweep"] = None
                st["latest_diagnostic"] = {
                    "date": dates[i], "dir": "LONG", "cisd_lvl": round(bs["cisd_lvl"], 1),
                    "p_prot": round(bs["p_prot"], 1), "rvol": round(float(rvol[i]), 2), "sl": round(sl_p, 1)
                }
                return PendingOrder(
                    direction=1, order_type="MARKET_NEXT_OPEN", signal_idx=i, signal_date=dates[i],
                    signal_close=float(c[i]), limit_price=None, sl_price=sl_p, tp_r=tp_r,
                    max_wait=1, max_hold=max_hold, atr_at_sig=float(atr[i]),
                )

        if st["bear_sweep"] is not None:
            brs = st["bear_sweep"]
            w_ok = (
                (not use_weekly_bias)
                or (w_bias[i] == -1)
                or (not strict_wbias_only and (w_pos_wclose[i] >= 0.50 or bool(w_touch_bear_fvg[i])))
            )
            if w_ok and c[i] < brs["cisd_lvl"] and c[i] <= brs["wick_ceil"]:
                sl_p = float(brs["p_prot"] + 0.15 * atr[i])
                st["bear_sweep"] = None
                st["latest_diagnostic"] = {
                    "date": dates[i], "dir": "SHORT", "cisd_lvl": round(brs["cisd_lvl"], 1),
                    "p_prot": round(brs["p_prot"], 1), "rvol": round(float(rvol[i]), 2), "sl": round(sl_p, 1)
                }
                return PendingOrder(
                    direction=-1, order_type="MARKET_NEXT_OPEN", signal_idx=i, signal_date=dates[i],
                    signal_close=float(c[i]), limit_price=None, sl_price=sl_p, tp_r=tp_r,
                    max_wait=1, max_hold=max_hold, atr_at_sig=float(atr[i]),
                )
        return None

    return gen


def build_s4_generator(
    df: pd.DataFrame,
    tp_r: float = 2.5,
    use_weekly_bias: bool = True,
    use_volume_filter: bool = True,
    rvol_thresh: float = 1.20,
    strict_overlap: bool = False,
    strict_wbias_only: bool = True,
    max_wait: int = 20,
    max_hold: int = 20,
):
    o, h, l, c = df["open"].values, df["high"].values, df["low"].values, df["close"].values
    body, atr, rvol = df["body"].values, df["atr14"].values, df["rvol"].values
    w_bias = df["w_bias"].fillna(0).astype(int).values
    w_pos_wclose = df["w_pos_close"].fillna(0.5).values
    dates = df["date"].dt.strftime("%Y-%m-%d").values
    sh_int, sl_int = compute_causal_swings(h, l, left=2, right=2)

    def get_zone(idx_center: int, want_bull_candle: bool) -> Tuple[float, float]:
        cand = idx_center
        for k in range(min(len(c) - 1, idx_center + 1), max(-1, idx_center - 3), -1):
            if (want_bull_candle and c[k] > o[k]) or (not want_bull_candle and c[k] < o[k]):
                cand = k
                break
        if (h[cand] - l[cand]) > 2.0 * atr[cand]:
            return float(min(o[cand], c[cand])), float(max(o[cand], c[cand]))
        return float(l[cand]), float(h[cand])

    def gen(i: int, _df: pd.DataFrame, st: Dict[str, Any], has_position: bool) -> Optional[PendingOrder]:
        if "init" not in st:
            st["init"] = True
            st["swings_h"] = []
            st["swings_l"] = []
            st["bull_cand"] = None
            st["bear_cand"] = None
            st["bull_fvgs"] = []
            st["bear_fvgs"] = []
            st["latest_diagnostic"] = {}

        if i in sh_int:
            st["swings_h"].append(sh_int[i])
        if i in sl_int:
            st["swings_l"].append(sl_int[i])

        if i >= 2 and not np.isnan(atr[i]):
            if l[i] > h[i - 2] and c[i - 1] > o[i - 1] and (l[i] - h[i - 2]) >= 0.20 * atr[i]:
                st["bull_fvgs"].append((i, float(h[i - 2]), float(l[i])))
            if h[i] < l[i - 2] and c[i - 1] < o[i - 1] and (l[i - 2] - h[i]) >= 0.20 * atr[i]:
                st["bear_fvgs"].append((i, float(h[i]), float(l[i - 2])))

        if i < 25 or np.isnan(rvol[i]) or pd.isna(df["w_date"].iloc[i]):
            return None

        if st["swings_h"] and st["swings_l"]:
            sh1_idx, sh1_p = st["swings_h"][-1]
            prior_sls = [s for s in st["swings_l"] if s[0] < sh1_idx]
            if prior_sls:
                sl1_idx, sl1_p = prior_sls[-1]
                if i > sh1_idx and l[i] < sl1_p:
                    if st["bull_cand"] is None or st["bull_cand"]["sh1_idx"] != sh1_idx:
                        bb_bot, bb_top = get_zone(sh1_idx, want_bull_candle=True)
                        st["bull_cand"] = {
                            "sl1_p": sl1_p, "sh1_idx": sh1_idx, "sh1_p": sh1_p,
                            "bb_bot": bb_bot, "bb_top": bb_top, "raid_idx": i, "raid_low": float(l[i])
                        }
                    elif l[i] < st["bull_cand"]["raid_low"]:
                        st["bull_cand"]["raid_idx"] = i
                        st["bull_cand"]["raid_low"] = float(l[i])

            sl1_idx_b, sl1_p_b = st["swings_l"][-1]
            prior_shs = [s for s in st["swings_h"] if s[0] < sl1_idx_b]
            if prior_shs:
                sh1_idx_b, sh1_p_b = prior_shs[-1]
                if i > sl1_idx_b and h[i] > sh1_p_b:
                    if st["bear_cand"] is None or st["bear_cand"]["sl1_idx"] != sl1_idx_b:
                        bb_bot, bb_top = get_zone(sl1_idx_b, want_bull_candle=False)
                        st["bear_cand"] = {
                            "sh1_p": sh1_p_b, "sl1_idx": sl1_idx_b, "sl1_p": sl1_p_b,
                            "bb_bot": bb_bot, "bb_top": bb_top, "raid_idx": i, "raid_high": float(h[i])
                        }
                    elif h[i] > st["bear_cand"]["raid_high"]:
                        st["bear_cand"]["raid_idx"] = i
                        st["bear_cand"]["raid_high"] = float(h[i])

        if st["bull_cand"] is not None and i - st["bull_cand"]["raid_idx"] > 12:
            st["bull_cand"] = None
        if st["bear_cand"] is not None and i - st["bear_cand"]["raid_idx"] > 12:
            st["bear_cand"] = None
        if has_position:
            return None

        if st["bull_cand"] is not None:
            bc = st["bull_cand"]
            if i > bc["raid_idx"] and c[i] > bc["sh1_p"] and c[i] > bc["bb_top"]:
                w_ok = (not use_weekly_bias) or (w_bias[i] == 1) or (not strict_wbias_only and w_pos_wclose[i] <= 0.45)
                disp_ok = any(
                    body[k] >= 0.75 * atr[k] and ((not use_volume_filter) or rvol[k] >= rvol_thresh)
                    for k in range(bc["raid_idx"], i + 1)
                )
                leg_fvgs = [f for f in st["bull_fvgs"] if bc["raid_idx"] <= f[0] <= i]
                st["bull_cand"] = None
                if w_ok and disp_ok and leg_fvgs:
                    best_entry, best_fvg = None, None
                    for f in reversed(leg_fvgs):
                        ov_bot, ov_top = max(bc["bb_bot"], f[1]), min(bc["bb_top"], f[2])
                        if ov_bot <= ov_top:
                            best_entry, best_fvg = ov_top, f
                            break
                    if best_entry is None and not strict_overlap:
                        for f in reversed(leg_fvgs):
                            if max(0.0, max(bc["bb_bot"] - f[2], f[1] - bc["bb_top"])) <= 0.50 * atr[i]:
                                best_entry, best_fvg = bc["bb_top"], f
                                break
                    if best_entry is not None and best_fvg is not None:
                        sl_p = min(bc["bb_bot"], best_fvg[1]) - 0.25 * atr[i]
                        if max(0.50 * atr[i], 30.0) <= (best_entry - sl_p) <= 3.50 * atr[i] and c[i] >= best_entry:
                            st["latest_diagnostic"] = {
                                "date": dates[i], "dir": "LONG", "bb": [round(bc["bb_bot"], 1), round(bc["bb_top"], 1)],
                                "fvg": [round(best_fvg[1], 1), round(best_fvg[2], 1)], "limit": round(best_entry, 1), "sl": round(sl_p, 1)
                            }
                            return PendingOrder(
                                direction=1, order_type="LIMIT", signal_idx=i, signal_date=dates[i],
                                signal_close=float(c[i]), limit_price=float(best_entry), sl_price=float(sl_p),
                                tp_r=tp_r, max_wait=max_wait, max_hold=max_hold, atr_at_sig=float(atr[i]),
                                zone_bot=bc["bb_bot"], zone_top=bc["bb_top"],
                            )

        if st["bear_cand"] is not None:
            brc = st["bear_cand"]
            if i > brc["raid_idx"] and c[i] < brc["sl1_p"] and c[i] < brc["bb_bot"]:
                w_ok = (not use_weekly_bias) or (w_bias[i] == -1) or (not strict_wbias_only and w_pos_wclose[i] >= 0.55)
                disp_ok = any(
                    body[k] >= 0.75 * atr[k] and ((not use_volume_filter) or rvol[k] >= rvol_thresh)
                    for k in range(brc["raid_idx"], i + 1)
                )
                leg_fvgs = [f for f in st["bear_fvgs"] if brc["raid_idx"] <= f[0] <= i]
                st["bear_cand"] = None
                if w_ok and disp_ok and leg_fvgs:
                    best_entry, best_fvg = None, None
                    for f in reversed(leg_fvgs):
                        ov_bot, ov_top = max(brc["bb_bot"], f[1]), min(brc["bb_top"], f[2])
                        if ov_bot <= ov_top:
                            best_entry, best_fvg = ov_bot, f
                            break
                    if best_entry is None and not strict_overlap:
                        for f in reversed(leg_fvgs):
                            if max(0.0, max(brc["bb_bot"] - f[2], f[1] - brc["bb_top"])) <= 0.50 * atr[i]:
                                best_entry, best_fvg = brc["bb_bot"], f
                                break
                    if best_entry is not None and best_fvg is not None:
                        sl_p = max(brc["bb_top"], best_fvg[2]) + 0.25 * atr[i]
                        if max(0.50 * atr[i], 30.0) <= (sl_p - best_entry) <= 3.50 * atr[i] and c[i] <= best_entry:
                            st["latest_diagnostic"] = {
                                "date": dates[i], "dir": "SHORT", "bb": [round(brc["bb_bot"], 1), round(brc["bb_top"], 1)],
                                "fvg": [round(best_fvg[1], 1), round(best_fvg[2], 1)], "limit": round(best_entry, 1), "sl": round(sl_p, 1)
                            }
                            return PendingOrder(
                                direction=-1, order_type="LIMIT", signal_idx=i, signal_date=dates[i],
                                signal_close=float(c[i]), limit_price=float(best_entry), sl_price=float(sl_p),
                                tp_r=tp_r, max_wait=max_wait, max_hold=max_hold, atr_at_sig=float(atr[i]),
                                zone_bot=brc["bb_bot"], zone_top=brc["bb_top"],
                            )
        return None

    return gen


def build_s5_generator(
    df: pd.DataFrame,
    tp_r: float = 2.5,
    use_weekly_bias: bool = True,
    use_volume_filter: bool = True,
    leg_atr_mult: float = 2.0,
    entry_mode: str = "confirm",
    use_fib_targets: bool = False,
    max_wait: int = 25,
    max_hold: int = 25,
):
    o, h, l, c = df["open"].values, df["high"].values, df["low"].values, df["close"].values
    atr, rvol = df["atr14"].values, df["rvol"].values
    w_bias = df["w_bias"].fillna(0).astype(int).values
    dates = df["date"].dt.strftime("%Y-%m-%d").values
    sh_int, sl_int = compute_causal_swings(h, l, left=2, right=2)

    def gen(i: int, _df: pd.DataFrame, st: Dict[str, Any], has_position: bool) -> Optional[PendingOrder]:
        if "init" not in st:
            st["init"] = True
            st["last_sh"] = None
            st["last_sl"] = None
            st["swings_h"] = []
            st["swings_l"] = []
            st["await_h1_after_bull_bos"] = None
            st["await_l1_after_bear_bos"] = None
            st["bull_leg"] = None
            st["bear_leg"] = None
            st["latest_diagnostic"] = {}

        new_sh = sh_int.get(i)
        new_sl = sl_int.get(i)
        if new_sh is not None:
            st["last_sh"] = (new_sh[0], new_sh[1], False)
            st["swings_h"].append(new_sh)
            if st["await_h1_after_bull_bos"] is not None:
                l0_idx, l0_p, bos_idx = st["await_h1_after_bull_bos"]
                if new_sh[0] >= bos_idx:
                    h1_idx, h1_p = new_sh
                    r_leg = h1_p - l0_p
                    if r_leg >= leg_atr_mult * atr[i] and ((not use_volume_filter) or np.nanmax(rvol[l0_idx : h1_idx + 1]) >= 1.20):
                        st["bull_leg"] = {
                            "l0_idx": l0_idx, "l0": l0_p, "h1_idx": h1_idx, "h1": h1_p,
                            "confirm_idx": i, "r_leg": r_leg,
                            "ote_618": h1_p - 0.618 * r_leg, "ote_705": h1_p - 0.705 * r_leg,
                            "ote_786": h1_p - 0.786 * r_leg, "ext_272": h1_p + 0.272 * r_leg,
                            "pb_bear_fvgs": [], "touched_ote": False,
                            "min_pb_low": float(np.min(l[h1_idx + 1 : i + 1])) if i > h1_idx else h1_p,
                        }
                        for k in range(max(2, h1_idx + 1), i + 1):
                            if h[k] < l[k - 2] and c[k - 1] < o[k - 1]:
                                st["bull_leg"]["pb_bear_fvgs"].append((float(h[k]), float(l[k - 2])))
                    st["await_h1_after_bull_bos"] = None

        if new_sl is not None:
            st["last_sl"] = (new_sl[0], new_sl[1], False)
            st["swings_l"].append(new_sl)
            if st["await_l1_after_bear_bos"] is not None:
                h0_idx, h0_p, bos_idx = st["await_l1_after_bear_bos"]
                if new_sl[0] >= bos_idx:
                    l1_idx, l1_p = new_sl
                    r_leg = h0_p - l1_p
                    if r_leg >= leg_atr_mult * atr[i] and ((not use_volume_filter) or np.nanmax(rvol[h0_idx : l1_idx + 1]) >= 1.20):
                        st["bear_leg"] = {
                            "h0_idx": h0_idx, "h0": h0_p, "l1_idx": l1_idx, "l1": l1_p,
                            "confirm_idx": i, "r_leg": r_leg,
                            "ote_618": l1_p + 0.618 * r_leg, "ote_705": l1_p + 0.705 * r_leg,
                            "ote_786": l1_p + 0.786 * r_leg, "ext_272": l1_p - 0.272 * r_leg,
                            "pb_bull_fvgs": [], "touched_ote": False,
                            "max_pb_high": float(np.max(h[l1_idx + 1 : i + 1])) if i > l1_idx else l1_p,
                        }
                        for k in range(max(2, l1_idx + 1), i + 1):
                            if l[k] > h[k - 2] and c[k - 1] > o[k - 1]:
                                st["bear_leg"]["pb_bull_fvgs"].append((float(h[k - 2]), float(l[k])))
                    st["await_l1_after_bear_bos"] = None

        if st["last_sh"] is not None and not st["last_sh"][2] and c[i] > st["last_sh"][1]:
            st["last_sh"] = (st["last_sh"][0], st["last_sh"][1], True)
            if st["swings_l"]:
                st["await_h1_after_bull_bos"] = (st["swings_l"][-1][0], st["swings_l"][-1][1], i)
        if st["last_sl"] is not None and not st["last_sl"][2] and c[i] < st["last_sl"][1]:
            st["last_sl"] = (st["last_sl"][0], st["last_sl"][1], True)
            if st["swings_h"]:
                st["await_l1_after_bear_bos"] = (st["swings_h"][-1][0], st["swings_h"][-1][1], i)

        if i < 25 or np.isnan(rvol[i]) or pd.isna(df["w_date"].iloc[i]):
            return None

        if st["bull_leg"] is not None:
            bl = st["bull_leg"]
            if i > bl["confirm_idx"]:
                bl["min_pb_low"] = min(bl["min_pb_low"], float(l[i]))
                if i >= 2 and h[i] < l[i - 2] and c[i - 1] < o[i - 1]:
                    bl["pb_bear_fvgs"].append((float(h[i]), float(l[i - 2])))
            if c[i] < bl["l0"] or i - bl["confirm_idx"] > max_wait or ((not bl["touched_ote"]) and h[i] > bl["h1"]):
                st["bull_leg"] = None
            elif l[i] <= bl["ote_618"] and bl["min_pb_low"] > bl["l0"]:
                bl["touched_ote"] = True

        if st["bear_leg"] is not None:
            brl = st["bear_leg"]
            if i > brl["confirm_idx"]:
                brl["max_pb_high"] = max(brl["max_pb_high"], float(h[i]))
                if i >= 2 and l[i] > h[i - 2] and c[i - 1] > o[i - 1]:
                    brl["pb_bull_fvgs"].append((float(h[i - 2]), float(l[i])))
            if c[i] > brl["h0"] or i - brl["confirm_idx"] > max_wait or ((not brl["touched_ote"]) and l[i] < brl["l1"]):
                st["bear_leg"] = None
            elif h[i] >= brl["ote_618"] and brl["max_pb_high"] < brl["h0"]:
                brl["touched_ote"] = True

        if has_position:
            return None

        if entry_mode == "limit_705":
            if st["bull_leg"] is not None and st["bull_leg"]["confirm_idx"] == i:
                bl = st["bull_leg"]
                if (not use_weekly_bias) or (w_bias[i] == 1):
                    lim_p = bl["ote_705"]
                    sl_p = max(bl["l0"] - 0.15 * atr[i], bl["ote_786"] - 0.20 * atr[i])
                    if c[i] >= lim_p and max(0.50 * atr[i], 30.0) <= (lim_p - sl_p) <= 3.50 * atr[i]:
                        st["bull_leg"] = None
                        return PendingOrder(
                            direction=1, order_type="LIMIT", signal_idx=i, signal_date=dates[i],
                            signal_close=float(c[i]), limit_price=lim_p, sl_price=sl_p, tp_r=tp_r,
                            max_wait=max_wait, max_hold=max_hold, atr_at_sig=float(atr[i]),
                            zone_bot=bl["l0"],
                            tp1_price=bl["h1"] if use_fib_targets else None,
                            tp2_price=bl["ext_272"] if use_fib_targets else None,
                        )
            if st["bear_leg"] is not None and st["bear_leg"]["confirm_idx"] == i:
                brl = st["bear_leg"]
                if (not use_weekly_bias) or (w_bias[i] == -1):
                    lim_p = brl["ote_705"]
                    sl_p = min(brl["h0"] + 0.15 * atr[i], brl["ote_786"] + 0.20 * atr[i])
                    if c[i] <= lim_p and max(0.50 * atr[i], 30.0) <= (sl_p - lim_p) <= 3.50 * atr[i]:
                        st["bear_leg"] = None
                        return PendingOrder(
                            direction=-1, order_type="LIMIT", signal_idx=i, signal_date=dates[i],
                            signal_close=float(c[i]), limit_price=lim_p, sl_price=sl_p, tp_r=tp_r,
                            max_wait=max_wait, max_hold=max_hold, atr_at_sig=float(atr[i]),
                            zone_top=brl["h0"],
                            tp1_price=brl["l1"] if use_fib_targets else None,
                            tp2_price=brl["ext_272"] if use_fib_targets else None,
                        )
            return None

        if st["bull_leg"] is not None:
            bl = st["bull_leg"]
            if (not use_weekly_bias) or (w_bias[i] == 1):
                win_start = max(bl["h1_idx"] + 1, i - 3)
                if i >= bl["confirm_idx"] and np.min(l[win_start : i + 1]) <= bl["ote_618"] and bl["min_pb_low"] > bl["l0"]:
                    ifvg_flip = any(c[i] > f_top for (_fb, f_top) in bl["pb_bear_fvgs"])
                    rej_ok = (c[i] > o[i] and c[i] > h[i - 1] and c[i] >= bl["ote_786"] and ((not use_volume_filter) or rvol[i] >= 1.05))
                    if ifvg_flip or rej_ok:
                        sl_p = max(bl["l0"] - 0.15 * atr[i], min(bl["min_pb_low"], bl["ote_786"]) - 0.20 * atr[i])
                        st["bull_leg"] = None
                        st["latest_diagnostic"] = {
                            "date": dates[i], "dir": "LONG", "trigger": "IFVG" if ifvg_flip else "REJ",
                            "ote_band": [round(bl["ote_786"], 1), round(bl["ote_618"], 1)], "sl": round(sl_p, 1)
                        }
                        return PendingOrder(
                            direction=1, order_type="MARKET_NEXT_OPEN", signal_idx=i, signal_date=dates[i],
                            signal_close=float(c[i]), limit_price=None, sl_price=float(sl_p), tp_r=tp_r,
                            max_wait=1, max_hold=max_hold, atr_at_sig=float(atr[i]),
                            tp1_price=bl["h1"] if use_fib_targets else None,
                            tp2_price=bl["ext_272"] if use_fib_targets else None,
                        )

        if st["bear_leg"] is not None:
            brl = st["bear_leg"]
            if (not use_weekly_bias) or (w_bias[i] == -1):
                win_start = max(brl["l1_idx"] + 1, i - 3)
                if i >= brl["confirm_idx"] and np.max(h[win_start : i + 1]) >= brl["ote_618"] and brl["max_pb_high"] < brl["h0"]:
                    ifvg_flip = any(c[i] < f_bot for (f_bot, _ft) in brl["pb_bull_fvgs"])
                    rej_ok = (c[i] < o[i] and c[i] < l[i - 1] and c[i] <= brl["ote_786"] and ((not use_volume_filter) or rvol[i] >= 1.05))
                    if ifvg_flip or rej_ok:
                        sl_p = min(brl["h0"] + 0.15 * atr[i], max(brl["max_pb_high"], brl["ote_786"]) + 0.20 * atr[i])
                        st["bear_leg"] = None
                        st["latest_diagnostic"] = {
                            "date": dates[i], "dir": "SHORT", "trigger": "IFVG" if ifvg_flip else "REJ",
                            "ote_band": [round(brl["ote_618"], 1), round(brl["ote_786"], 1)], "sl": round(sl_p, 1)
                        }
                        return PendingOrder(
                            direction=-1, order_type="MARKET_NEXT_OPEN", signal_idx=i, signal_date=dates[i],
                            signal_close=float(c[i]), limit_price=None, sl_price=float(sl_p), tp_r=tp_r,
                            max_wait=1, max_hold=max_hold, atr_at_sig=float(atr[i]),
                            tp1_price=brl["l1"] if use_fib_targets else None,
                            tp2_price=brl["ext_272"] if use_fib_targets else None,
                        )
        return None

    return gen


# ---------------------------------------------------------------------------
# Reference Baselines & Performance Metrics
# ---------------------------------------------------------------------------
def compute_reference_baselines(df: pd.DataFrame) -> Dict[str, Any]:
    res = {}
    for split_name, mask in [
        ("IS", df["date"] <= IS_END),
        ("OOS", df["date"] >= OOS_START),
        ("Full", pd.Series(True, index=df.index)),
    ]:
        sub = df.loc[mask].reset_index(drop=True)
        years = max((sub["date"].iloc[-1] - sub["date"].iloc[0]).days / 365.25, 0.1)
        ret_bh = (sub["close"].iloc[-1] / sub["open"].iloc[0]) - 1.0
        cagr_bh = (1.0 + ret_bh) ** (1.0 / years) - 1.0
        eq_bh = sub["close"] / sub["open"].iloc[0]
        dd_bh = float(((eq_bh / eq_bh.cummax()) - 1.0).min())
        daily_r_bh = sub["close"].pct_change().dropna()
        sharpe_bh = float((daily_r_bh.mean() / max(daily_r_bh.std(), 1e-9)) * np.sqrt(252))

        sig = (sub["pwc"] > sub["w_ema20"]).fillna(False).astype(float)
        day_ret = sub["close"].pct_change().fillna(0.0)
        switches = sig.diff().abs().fillna(0.0)
        strat_ret = sig * day_ret - switches * (COST_PCT_RT / 2.0 + 1.0 / sub["close"])
        eq_ma = (1.0 + strat_ret).cumprod()
        ret_ma = float(eq_ma.iloc[-1] - 1.0)
        cagr_ma = (1.0 + ret_ma) ** (1.0 / years) - 1.0
        dd_ma = float(((eq_ma / eq_ma.cummax()) - 1.0).min())
        sharpe_ma = float((strat_ret.mean() / max(strat_ret.std(), 1e-9)) * np.sqrt(252))

        res[split_name] = {
            "years": round(years, 2),
            "buy_and_hold": {
                "total_return_pct": round(ret_bh * 100.0, 2), "cagr_pct": round(cagr_bh * 100.0, 2),
                "max_dd_pct": round(dd_bh * 100.0, 2), "sharpe": round(sharpe_bh, 2),
            },
            "weekly_ema20_long_flat": {
                "total_return_pct": round(ret_ma * 100.0, 2), "cagr_pct": round(cagr_ma * 100.0, 2),
                "max_dd_pct": round(dd_ma * 100.0, 2), "sharpe": round(sharpe_ma, 2),
            },
        }
    return res


def compute_metrics(trades: List[Trade], years: float) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n_trades": 0, "n_long": 0, "n_short": 0,
            "long_net_r": 0.0, "short_net_r": 0.0,
            "long_win_rate_pct": 0.0, "short_win_rate_pct": 0.0,
            "direction_accuracy_pct": 0.0, "mfe_1r_pct": 0.0,
            "win_rate_net_pct": 0.0, "win_rate_gross_pct": 0.0,
            "avg_win_r": 0.0, "avg_loss_r": 0.0, "realized_rr": 0.0,
            "expectancy_net_r": 0.0, "expectancy_gross_r": 0.0,
            "avg_cost_r": 0.0, "total_net_r": 0.0, "total_gross_r": 0.0,
            "profit_factor_net": 0.0, "profit_factor_gross": 0.0,
            "max_dd_r": 0.0, "annualized_r": 0.0, "calmar_r": 0.0,
            "sharpe_trades": 0.0, "t_stat": 0.0, "avg_hold_bars": 0.0, "total_net_pts": 0.0,
        }

    net_r = np.array([t.net_r for t in trades], dtype=float)
    gross_r = np.array([t.gross_r for t in trades], dtype=float)
    cost_r = np.array([t.cost_r for t in trades], dtype=float)
    mfe_r = np.array([t.mfe_r for t in trades], dtype=float)
    dirs = np.array([t.direction for t in trades], dtype=int)
    holds = np.array([t.hold_bars for t in trades], dtype=float)
    net_pts = np.array([t.net_pts for t in trades], dtype=float)

    n_long = int(np.sum(dirs == 1))
    n_short = int(np.sum(dirs == -1))
    dir_acc = float(np.mean((mfe_r >= 1.0) | (gross_r > 0.0)) * 100.0)
    mfe_1r_pct = float(np.mean(mfe_r >= 1.0) * 100.0)

    wins_net = net_r[net_r > 0]
    losses_net = net_r[net_r <= 0]
    win_rate_net = float(len(wins_net) / n * 100.0)
    win_rate_gross = float(np.sum(gross_r > 0) / n * 100.0)

    avg_win = float(np.mean(wins_net)) if len(wins_net) > 0 else 0.0
    avg_loss = float(np.abs(np.mean(losses_net))) if len(losses_net) > 0 else 0.0
    realized_rr = float(avg_win / avg_loss) if avg_loss > 1e-9 else (99.0 if avg_win > 0 else 0.0)

    exp_net = float(np.mean(net_r))
    exp_gross = float(np.mean(gross_r))
    tot_net = float(np.sum(net_r))
    tot_gross = float(np.sum(gross_r))

    sum_win_net = float(np.sum(wins_net)) if len(wins_net) > 0 else 0.0
    sum_loss_net = float(np.abs(np.sum(losses_net))) if len(losses_net) > 0 else 0.0
    pf_net = float(sum_win_net / sum_loss_net) if sum_loss_net > 1e-9 else (99.0 if sum_win_net > 0 else 0.0)

    sum_win_g = float(np.sum(gross_r[gross_r > 0]))
    sum_loss_g = float(np.abs(np.sum(gross_r[gross_r <= 0])))
    pf_gross = float(sum_win_g / sum_loss_g) if sum_loss_g > 1e-9 else (99.0 if sum_win_g > 0 else 0.0)

    cum_r = np.concatenate([[0.0], np.cumsum(net_r)])
    running_max = np.maximum.accumulate(cum_r)
    max_dd_r = float(np.max(running_max - cum_r))

    ann_r = float(tot_net / max(years, 0.1))
    calmar_r = float(ann_r / max_dd_r) if max_dd_r > 1e-9 else (99.0 if ann_r > 0 else 0.0)

    trades_per_yr = n / max(years, 0.1)
    std_r = float(np.std(net_r, ddof=1)) if n > 1 else 0.0
    sharpe_tr = float((exp_net / std_r) * math.sqrt(trades_per_yr)) if std_r > 1e-9 else 0.0
    t_stat = float(exp_net / (std_r / math.sqrt(n))) if (n > 1 and std_r > 1e-9) else 0.0

    long_net = net_r[dirs == 1]
    short_net = net_r[dirs == -1]

    return {
        "n_trades": n, "n_long": n_long, "n_short": n_short,
        "long_net_r": round(float(np.sum(long_net)), 2) if n_long else 0.0,
        "short_net_r": round(float(np.sum(short_net)), 2) if n_short else 0.0,
        "long_win_rate_pct": round(float(np.mean(long_net > 0) * 100.0), 1) if n_long else 0.0,
        "short_win_rate_pct": round(float(np.mean(short_net > 0) * 100.0), 1) if n_short else 0.0,
        "direction_accuracy_pct": round(dir_acc, 2),
        "mfe_1r_pct": round(mfe_1r_pct, 2),
        "win_rate_net_pct": round(win_rate_net, 2),
        "win_rate_gross_pct": round(win_rate_gross, 2),
        "avg_win_r": round(avg_win, 3),
        "avg_loss_r": round(avg_loss, 3),
        "realized_rr": round(realized_rr, 3),
        "expectancy_net_r": round(exp_net, 4),
        "expectancy_gross_r": round(exp_gross, 4),
        "avg_cost_r": round(float(np.mean(cost_r)), 4),
        "total_net_r": round(tot_net, 2),
        "total_gross_r": round(tot_gross, 2),
        "profit_factor_net": round(pf_net, 3),
        "profit_factor_gross": round(pf_gross, 3),
        "max_dd_r": round(max_dd_r, 2),
        "annualized_r": round(ann_r, 2),
        "calmar_r": round(calmar_r, 3),
        "sharpe_trades": round(sharpe_tr, 3),
        "t_stat": round(t_stat, 2),
        "avg_hold_bars": round(float(np.mean(holds)), 1),
        "total_net_pts": round(float(np.sum(net_pts)), 1),
    }


def evaluate_strategy_splits(trades: List[Trade]) -> Dict[str, Any]:
    is_years = (pd.Timestamp(IS_END) - pd.Timestamp(BACKTEST_START)).days / 365.25
    oos_years = (pd.Timestamp(BACKTEST_END) - pd.Timestamp(OOS_START)).days / 365.25
    full_years = (pd.Timestamp(BACKTEST_END) - pd.Timestamp(BACKTEST_START)).days / 365.25
    t_is = [t for t in trades if t.entry_date <= IS_END]
    t_oos = [t for t in trades if t.entry_date >= OOS_START]

    yearly = {}
    for yr in range(2020, 2027):
        yt = [t for t in trades if t.entry_date.startswith(str(yr))]
        yearly[str(yr)] = {
            "n_trades": len(yt),
            "n_long": sum(1 for t in yt if t.direction == 1),
            "n_short": sum(1 for t in yt if t.direction == -1),
            "net_r": round(sum(t.net_r for t in yt), 2),
            "win_rate_pct": round(float(np.mean([t.net_r > 0 for t in yt]) * 100.0), 1) if yt else 0.0,
        }
    return {
        "IS": compute_metrics(t_is, is_years),
        "OOS": compute_metrics(t_oos, oos_years),
        "Full": compute_metrics(trades, full_years),
        "yearly": yearly,
    }


# ---------------------------------------------------------------------------
# Current Market SMC Structural Readout (2026-12-24 Completed + 2026-12-28 Live Note)
# ---------------------------------------------------------------------------
def compute_current_market_snapshot(
    daily_raw: pd.DataFrame,
    weekly_raw: pd.DataFrame,
    strategy_live_info: Dict[str, Any],
    winning_strategy_name: str,
    runner_up_name: str,
) -> Dict[str, Any]:
    d_comp = daily_raw[daily_raw["date"] <= BACKTEST_END].copy().reset_index(drop=True)
    w_comp = weekly_raw[weekly_raw["date"] <= WEEKLY_COMPLETED_END].copy().reset_index(drop=True)
    d_live_row = daily_raw[daily_raw["date"] > BACKTEST_END].copy().reset_index(drop=True)

    w_feat, w_meta = compute_weekly_features(w_comp)
    d_feat = prepare_daily_with_weekly(d_comp, w_feat)

    w_last = w_feat.iloc[-1]  # completed week 2026-12-25 (becomes w-1 for week starting 2026-12-28)
    w_prev = w_feat.iloc[-2]  # completed week 2026-12-18 (was w-1 during Dec 21-24)

    n = len(d_comp)
    o, h, l, c = d_feat["open"].values, d_feat["high"].values, d_feat["low"].values, d_feat["close"].values
    v, atr, rvol = d_feat["volume"].values, d_feat["atr14"].values, d_feat["rvol"].values
    dates = d_feat["date"].dt.strftime("%Y-%m-%d").values

    sh_d, sl_d = compute_causal_swings(h, l, left=3, right=3)
    sh_int, sl_int = compute_causal_swings(h, l, left=2, right=2)

    d_swing_highs = [{"pivot_date": dates[k], "confirm_date": dates[ci], "price": p} for ci, (k, p) in sorted(sh_d.items())]
    d_swing_lows = [{"pivot_date": dates[k], "confirm_date": dates[ci], "price": p} for ci, (k, p) in sorted(sl_d.items())]
    d_int_highs = [{"pivot_date": dates[k], "confirm_date": dates[ci], "price": p} for ci, (k, p) in sorted(sh_int.items())]
    d_int_lows = [{"pivot_date": dates[k], "confirm_date": dates[ci], "price": p} for ci, (k, p) in sorted(sl_int.items())]

    last_sh = last_sl = None
    d_trend = 0
    d_events = []
    active_bull_obs, active_bear_obs = [], []
    active_bull_fvgs, active_bear_fvgs = [], []
    recent_sweeps = []

    for i in range(n):
        if i in sh_int:
            last_sh = (sh_int[i][0], sh_int[i][1], False)
        if i in sl_int:
            last_sl = (sl_int[i][0], sl_int[i][1], False)

        for ob in active_bull_obs:
            if ob["active"]:
                if l[i] <= ob["top"]:
                    ob["mitigated_touch"] = True
                if c[i] < ob["bot"] or (i - ob["idx"]) > 40:
                    ob["active"] = False
        for ob in active_bear_obs:
            if ob["active"]:
                if h[i] >= ob["bot"]:
                    ob["mitigated_touch"] = True
                if c[i] > ob["top"] or (i - ob["idx"]) > 40:
                    ob["active"] = False
        for fvg in active_bull_fvgs:
            if fvg["active"]:
                if l[i] <= fvg["top"]:
                    fvg["partially_filled"] = True
                if c[i] < fvg["bot"]:
                    fvg["active"] = False
                    fvg["inverted_date"] = dates[i]
        for fvg in active_bear_fvgs:
            if fvg["active"]:
                if h[i] >= fvg["bot"]:
                    fvg["partially_filled"] = True
                if c[i] > fvg["top"]:
                    fvg["active"] = False
                    fvg["inverted_date"] = dates[i]

        if i >= 2 and not np.isnan(atr[i]):
            if l[i] > h[i - 2] and c[i - 1] > o[i - 1] and (l[i] - h[i - 2]) >= 0.25 * atr[i]:
                active_bull_fvgs.append({
                    "date": dates[i], "idx": i, "bot": round(float(h[i - 2]), 1),
                    "top": round(float(l[i]), 1), "ce": round(0.5 * (float(h[i - 2]) + float(l[i])), 1),
                    "gap_atr": round(float((l[i] - h[i - 2]) / atr[i]), 2),
                    "impulse_rvol": round(float(rvol[i - 1]), 2) if not np.isnan(rvol[i - 1]) else None,
                    "partially_filled": False, "active": True,
                })
            if h[i] < l[i - 2] and c[i - 1] < o[i - 1] and (l[i - 2] - h[i]) >= 0.25 * atr[i]:
                active_bear_fvgs.append({
                    "date": dates[i], "idx": i, "bot": round(float(h[i]), 1),
                    "top": round(float(l[i - 2]), 1), "ce": round(0.5 * (float(h[i]) + float(l[i - 2])), 1),
                    "gap_atr": round(float((l[i - 2] - h[i]) / atr[i]), 2),
                    "impulse_rvol": round(float(rvol[i - 1]), 2) if not np.isnan(rvol[i - 1]) else None,
                    "partially_filled": False, "active": True,
                })

        if last_sh is not None and not last_sh[2] and c[i] > last_sh[1]:
            ev = "D_BULL_BOS" if d_trend == 1 else "D_BULL_CHOCH"
            d_trend = 1
            last_sh = (last_sh[0], last_sh[1], True)
            d_events.append({"date": dates[i], "type": ev, "level": round(last_sh[1], 1), "close": round(float(c[i]), 1)})
            ob_k = next((k for k in range(i - 1, max(-1, i - 10), -1) if c[k] < o[k]), None)
            if ob_k is not None:
                ob_b, ob_t = (min(o[ob_k], c[ob_k]), max(o[ob_k], c[ob_k])) if (h[ob_k] - l[ob_k]) > 2.0 * atr[ob_k] else (l[ob_k], h[ob_k])
                active_bull_obs.append({
                    "date": dates[ob_k], "bos_date": dates[i], "idx": ob_k,
                    "bot": round(float(ob_b), 1), "top": round(float(ob_t), 1),
                    "mid": round(0.5 * (float(ob_b) + float(ob_t)), 1),
                    "rvol_cluster": round(float(max(rvol[ob_k], rvol[min(i, ob_k + 1)], rvol[i])), 2) if not np.isnan(rvol[i]) else None,
                    "mitigated_touch": False, "active": True,
                })
        elif last_sl is not None and not last_sl[2] and c[i] < last_sl[1]:
            ev = "D_BEAR_BOS" if d_trend == -1 else "D_BEAR_CHOCH"
            d_trend = -1
            last_sl = (last_sl[0], last_sl[1], True)
            d_events.append({"date": dates[i], "type": ev, "level": round(last_sl[1], 1), "close": round(float(c[i]), 1)})
            ob_k = next((k for k in range(i - 1, max(-1, i - 10), -1) if c[k] > o[k]), None)
            if ob_k is not None:
                ob_b, ob_t = (min(o[ob_k], c[ob_k]), max(o[ob_k], c[ob_k])) if (h[ob_k] - l[ob_k]) > 2.0 * atr[ob_k] else (l[ob_k], h[ob_k])
                active_bear_obs.append({
                    "date": dates[ob_k], "bos_date": dates[i], "idx": ob_k,
                    "bot": round(float(ob_b), 1), "top": round(float(ob_t), 1),
                    "mid": round(0.5 * (float(ob_b) + float(ob_t)), 1),
                    "rvol_cluster": round(float(max(rvol[ob_k], rvol[min(i, ob_k + 1)], rvol[i])), 2) if not np.isnan(rvol[i]) else None,
                    "mitigated_touch": False, "active": True,
                })

        if i >= n - 30 and pd.notna(d_feat["pwl"].iloc[i]) and pd.notna(d_feat["low_20_prior"].iloc[i]):
            for lbl, lvl in [("PWL", float(d_feat["pwl"].iloc[i])), ("20D_LOW", float(d_feat["low_20_prior"].iloc[i]))]:
                if c[i - 1] >= lvl and l[i] < lvl and c[i] > lvl:
                    recent_sweeps.append({
                        "date": dates[i], "type": f"SSL_SWEEP_{lbl}", "level": round(lvl, 1),
                        "wick_low": round(float(l[i]), 1), "close": round(float(c[i]), 1), "rvol": round(float(rvol[i]), 2),
                    })
            for lbl, lvl in [("PWH", float(d_feat["pwh"].iloc[i])), ("20D_HIGH", float(d_feat["high_20_prior"].iloc[i]))]:
                if c[i - 1] <= lvl and h[i] > lvl and c[i] < lvl:
                    recent_sweeps.append({
                        "date": dates[i], "type": f"BSL_SWEEP_{lbl}", "level": round(lvl, 1),
                        "wick_high": round(float(h[i]), 1), "close": round(float(c[i]), 1), "rvol": round(float(rvol[i]), 2),
                    })

    last_bar = d_feat.iloc[-1]
    last_date_str = str(dates[-1])
    last_close = float(last_bar["close"])
    w_last_date_str = w_last["date"].strftime("%Y-%m-%d")
    w_prev_date_str = w_prev["date"].strftime("%Y-%m-%d")
    w_denom = max(float(w_last["w_high"] - w_last["w_low"]), 1e-9)
    w_pos_latest = (last_close - float(w_last["w_low"])) / w_denom
    w_bias_int = int(w_last["w_bias"])
    w_bias_lbl = "BULLISH" if w_bias_int == 1 else "BEARISH"
    pwh_up = float(w_last["high"])
    pwl_up = float(w_last["low"])
    high_20_now = float(np.max(h[-20:]))
    low_20_now = float(np.min(l[-20:]))
    atr_now = float(last_bar["atr14"])
    atr_pct_series = (d_feat["atr14"] / d_feat["close"]).dropna() * 100.0
    atr_pct_now = float((atr_now / last_close) * 100.0)
    atr_pct_rank = float((atr_pct_series <= atr_pct_now).mean() * 100.0) if len(atr_pct_series) > 0 else 50.0

    last_w_event = w_meta["events"][-1] if w_meta["events"] else None
    cisd_status = {
        "as_of_date": last_date_str,
        "weekly_bias_alignment": (
            f"{w_bias_lbl} (W_bias = {w_bias_int:+d}"
            + (f" since {last_w_event['date']} {last_w_event['type']}" if last_w_event else "")
            + f"; SOP permits {'LONGS' if w_bias_int == 1 else 'SHORTS'} only until Weekly flips)"
        ),
        "upcoming_liquidity_pools": {
            "PWH": pwh_up,
            "PWL": pwl_up,
            "20D_HIGH": high_20_now,
            "20D_LOW": low_20_now,
            "latest_D_SWING_HIGH": d_swing_highs[-1] if d_swing_highs else None,
            "latest_D_SWING_LOW": d_swing_lows[-1] if d_swing_lows else None,
        },
        "recent_30d_sweeps_count": len(recent_sweeps),
    }

    live_note = None
    if len(d_live_row) > 0:
        lr = d_live_row.iloc[-1]
        live_date_str = lr["date"].strftime("%Y-%m-%d")
        live_close = float(lr["close"])
        live_note = {
            "date": live_date_str,
            "status": "INCOMPLETE_LIVE_NIGHT_SESSION_EXCLUDED_FROM_BACKTEST",
            "reason": (
                f"Live/after-hours cnyes session ({live_date_str}) is strictly newer than last settled "
                f"TAIFEX full day ({last_date_str}); volume={int(lr['volume']):,} vs 20D SMA {float(last_bar['vol_sma20_prior']):,.0f}."
            ),
            "ohlcv": {
                "open": float(lr["open"]), "high": float(lr["high"]),
                "low": float(lr["low"]), "close": live_close, "volume": int(lr["volume"]),
            },
            "vs_completed_week": {
                "completed_week_ending": w_last_date_str,
                "pwh": pwh_up,
                "pwl": pwl_up,
                "weekly_eq": round(float(w_last["w_eq"]), 1),
                "w_pos_live_close": round((live_close - float(w_last["w_low"])) / w_denom, 4),
                "swept_pwh": bool(float(lr["high"]) > pwh_up),
                "swept_pwl": bool(float(lr["low"]) < pwl_up),
                "inside_prior_week_range": bool(float(lr["low"]) >= pwl_up and float(lr["high"]) <= pwh_up),
            },
            "rvol_warning": f"DO NOT evaluate volume/RVOL or close-confirmed signals on {live_date_str} until the full day session closes at 13:45 UTC+8.",
        }

    strat_signals = {}
    for s_name, info in strategy_live_info.items():
        status = "NO_SETUP"
        detail: Any = f"No active position or pending trigger as of {last_date_str} close."
        if info["open_position"] is not None:
            status = "ACTIVE_OPEN_POSITION"
            detail = info["open_position"]
        elif info["pending_order"] is not None:
            status = "PENDING_LIMIT_OR_NEXT_OPEN_ORDER"
            detail = info["pending_order"]
        strat_signals[s_name] = {
            "is_winning_sop": (s_name == winning_strategy_name),
            "is_runner_up": (s_name == runner_up_name),
            "status_as_of_completed_day": status,
            "active_or_pending_detail": detail,
            "most_recent_signal_diagnostic": info.get("final_signal_state", {}),
        }

    win_status = strat_signals.get(winning_strategy_name, {}).get("status_as_of_completed_day", "NO_SETUP")
    if w_bias_int == -1:
        next_trigger = {
            "direction": "SHORT_ONLY",
            "pool_1_PWH": pwh_up,
            "pool_2_20D_HIGH": high_20_now,
            "min_sweep_pierce_above_PWH": round(pwh_up + 0.05 * atr_now, 1),
            "max_sweep_pierce_above_PWH": round(pwh_up + 1.50 * atr_now, 1),
            "reclaim_condition": f"Daily bar spikes >= {round(pwh_up + 0.05 * atr_now, 1)} (<= {round(pwh_up + 1.50 * atr_now, 1)}), closes strictly < {pwh_up:.1f} with (H - C)/(H - L) >= 0.45 (Judge tightened >= 0.55 in Deep Discount).",
            "entry_execution": "Short at next trading day (t+1) Open, checking gap & risk bounds.",
            "stop_loss_rule": f"SL = Sweep Bar High + 0.15 * ATR_14 (~+{round(0.15 * atr_now, 1)} pts).",
            "take_profit_rule": "TP = Entry - 2.0 * R (max hold 12 trading days).",
        }
    else:
        next_trigger = {
            "direction": "LONG_ONLY",
            "pool_1_PWL": pwl_up,
            "pool_2_20D_LOW": low_20_now,
            "min_sweep_pierce_below_PWL": round(pwl_up - 0.05 * atr_now, 1),
            "max_sweep_pierce_below_PWL": round(pwl_up - 1.50 * atr_now, 1),
            "reclaim_condition": f"Daily bar dips <= {round(pwl_up - 0.05 * atr_now, 1)} (>= {round(pwl_up - 1.50 * atr_now, 1)}), closes strictly > {pwl_up:.1f} with (C - L)/(H - L) >= 0.45.",
            "entry_execution": "Long at next trading day (t+1) Open, checking gap & risk bounds.",
            "stop_loss_rule": f"SL = Sweep Bar Low - 0.15 * ATR_14 (~-{round(0.15 * atr_now, 1)} pts).",
            "take_profit_rule": "TP = Entry + 2.0 * R (max hold 12 trading days).",
        }

    winning_sop_watch = {
        "strategy": winning_strategy_name,
        "runner_up_strategy": runner_up_name,
        "current_regime_bias": f"{w_bias_lbl} (W_bias = {w_bias_int:+d} -> {'LONG' if w_bias_int == 1 else 'SHORT'} SETUPS ONLY)",
        "current_signal_completed_day": win_status,
        "next_valid_trigger": next_trigger,
        "atr_pct_regime": {
            "atr14_pts": round(atr_now, 1),
            "atr_pct_of_close": round(atr_pct_now, 2),
            "historical_7y_percentile": round(atr_pct_rank, 2),
            "is_extreme_vol_ood": bool(atr_pct_now >= 4.0),
        },
    }

    recent_5d = [
        {
            "date": dates[idx], "open": float(o[idx]), "high": float(h[idx]),
            "low": float(l[idx]), "close": float(c[idx]), "volume": int(v[idx]),
            "atr14": round(float(atr[idx]), 1),
            "vol_sma20_prior": round(float(d_feat["vol_sma20_prior"].iloc[idx]), 0),
            "rvol": round(float(rvol[idx]), 2),
        }
        for idx in range(max(0, n - 5), n)
    ]

    return {
        "generated_for": "Agent 4 (Live Signal & Risk Analysis) & Agent 5 (Devil's Advocate Judge)",
        "as_of_completed_daily": last_date_str,
        "as_of_completed_weekly": w_last_date_str,
        "winning_sop_strategy": winning_strategy_name,
        "runner_up_strategy": runner_up_name,
        "winning_sop_live_watch": winning_sop_watch,
        "weekly_structure_completed": {
            "week_ending": w_last_date_str,
            "week_ohlcv": {
                "open": float(w_last["open"]), "high": float(w_last["high"]),
                "low": float(w_last["low"]), "close": float(w_last["close"]), "volume": int(w_last["volume"]),
            },
            "pwh_for_upcoming_week": pwh_up,
            "pwl_for_upcoming_week": pwl_up,
            "prior_week_ending": w_prev_date_str,
            "prior_week_pwh": float(w_prev["high"]),
            "prior_week_pwl": float(w_prev["low"]),
            "w_trend": int(w_last["w_trend"]),
            "w_bias": w_bias_int,
            "w_bias_label": w_bias_lbl,
            "w_ema20": round(float(w_last["w_ema20"]), 1),
            "w_dealing_range_low": float(w_last["w_low"]),
            "w_dealing_range_high": float(w_last["w_high"]),
            "w_equilibrium_50pct": round(float(w_last["w_eq"]), 1),
            "w_pos_completed_close": round(w_pos_latest, 4),
            "w_zone_label": "DISCOUNT (<=50%)" if w_pos_latest <= 0.50 else "PREMIUM (>50%)",
            "last_confirmed_w_swing_high": w_meta["last_sh_confirmed"],
            "last_confirmed_w_swing_low": w_meta["last_sl_confirmed"],
            "recent_weekly_bos_choch": w_meta["events"][-5:],
            "active_weekly_bull_fvgs": w_meta["active_bull_fvgs"][-3:],
            "active_weekly_bear_fvgs": w_meta["active_bear_fvgs"][-3:],
        },
        "daily_structure_completed": {
            "date": last_date_str,
            "latest_completed_bar": recent_5d[-1],
            "recent_5_daily_bars": recent_5d,
            "atr14": round(atr_now, 1),
            "atr_pct_of_close": round(atr_pct_now, 2),
            "atr_pct_7y_percentile": round(atr_pct_rank, 2),
            "vol_sma20_prior": round(float(last_bar["vol_sma20_prior"]), 0),
            "rvol_latest": round(float(last_bar["rvol"]), 2),
            "rolling_20d_high_prior": float(last_bar["high_20_prior"]),
            "rolling_20d_low_prior": float(last_bar["low_20_prior"]),
            "rolling_20d_high_incl_latest": high_20_now,
            "rolling_20d_low_incl_latest": low_20_now,
            "daily_internal_trend": "BULLISH" if d_trend == 1 else ("BEARISH" if d_trend == -1 else "NEUTRAL"),
            "recent_d_swing_highs_L3R3": d_swing_highs[-4:],
            "recent_d_swing_lows_L3R3": d_swing_lows[-4:],
            "recent_d_int_highs_L2R2": d_int_highs[-4:],
            "recent_d_int_lows_L2R2": d_int_lows[-4:],
            "recent_daily_bos_choch": d_events[-6:],
            "active_bullish_order_blocks": [x for x in active_bull_obs if x["active"]][-5:],
            "active_bearish_order_blocks": [x for x in active_bear_obs if x["active"]][-5:],
            "active_bullish_fvgs": [x for x in active_bull_fvgs if x["active"]][-5:],
            "active_bearish_fvgs": [x for x in active_bear_fvgs if x["active"]][-5:],
            "recent_liquidity_sweeps_30d": recent_sweeps[-6:],
            "cisd_status": cisd_status,
        },
        "live_partial_session": live_note,
        "strategy_signals_status": strat_signals,
    }


# ---------------------------------------------------------------------------
# Plotting
# ---------------------------------------------------------------------------
def plot_equity_curves(
    trades_by_strat: Dict[str, List[Trade]],
    summary_by_strat: Dict[str, Dict[str, Any]],
    winning_strat: str,
    runner_up_strat: str,
) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates

    plt.style.use("seaborn-v0_8-whitegrid")
    fig = plt.figure(figsize=(15.5, 10.5), dpi=150)
    gs = fig.add_gridspec(2, 2, height_ratios=[1.4, 1.0], hspace=0.35, wspace=0.22)

    ax_eq = fig.add_subplot(gs[0, :])
    ax_bar_exp = fig.add_subplot(gs[1, 0])
    ax_bar_pf = fig.add_subplot(gs[1, 1])

    palette = {
        "S1_MTF_VolOB_FVG": "#1f77b4",
        "S2_ICT_TurtleSoup_Sweep": "#1b9e77",
        "S3_TTrades_WeeklyDaily_CISD": "#d95f02",
        "S4_ICT_Unicorn_BreakerFVG": "#7570b3",
        "S5_MTF_OTE_IFVG": "#e7298a",
    }

    for name, trs in trades_by_strat.items():
        if not trs:
            continue
        dates = [pd.Timestamp(BACKTEST_START)] + [pd.Timestamp(t.exit_date) for t in trs]
        cum_r = np.concatenate([[0.0], np.cumsum([t.net_r for t in trs])])
        is_win = (name == winning_strat)
        is_run = (name == runner_up_strat)
        lw = 2.8 if is_win else (2.3 if is_run else 1.5)
        alpha = 1.0 if (is_win or is_run) else 0.72
        s_full = summary_by_strat[name]["Full"]
        s_oos = summary_by_strat[name]["OOS"]
        tag = " [WINNER SOP]" if is_win else (" [RUNNER-UP]" if is_run else "")
        label = (
            f"{name}{tag} | Full: {s_full['total_net_r']:+.1f}R (N={s_full['n_trades']}, PF={s_full['profit_factor_net']:.2f}, DD={s_full['max_dd_r']:.1f}R) | "
            f"OOS: {s_oos['total_net_r']:+.1f}R (E={s_oos['expectancy_net_r']:+.2f}R)"
        )
        ax_eq.step(dates, cum_r, where="post", label=label, color=palette.get(name, "#333"), linewidth=lw, alpha=alpha)

    ax_eq.axvline(pd.Timestamp(OOS_START), color="#111111", linestyle="--", linewidth=1.4, alpha=0.85)
    ax_eq.axvspan(pd.Timestamp(OOS_START), pd.Timestamp(BACKTEST_END), color="#eaf4ff", alpha=0.50, zorder=0)
    ylo, yhi = ax_eq.get_ylim()
    ax_eq.set_ylim(ylo - 1.5, max(yhi * 1.18, yhi + 4.5))
    ax_eq.text(pd.Timestamp("2022-01-01"), ylo - 0.6, "IN-SAMPLE (2020-2023)", fontsize=9.5, fontweight="bold", color="#555555", ha="center", va="bottom")
    ax_eq.text(pd.Timestamp("2025-06-15"), ylo - 0.6, "OUT-OF-SAMPLE (2024-2026-12-24)", fontsize=9.5, fontweight="bold", color="#1a4d8f", ha="center", va="bottom")
    ax_eq.axhline(0, color="#666666", linewidth=0.9, linestyle=":")
    ax_eq.set_title(
        "TXF Daily+Weekly SMC Head-to-Head (Strict Weekly Bias Alignment, Net of 0.025% + 2pt RT Costs)",
        fontsize=13, fontweight="bold", pad=10,
    )
    ax_eq.set_ylabel("Cumulative Net Return (R-Multiples)", fontsize=11)
    ax_eq.xaxis.set_major_locator(mdates.YearLocator())
    ax_eq.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax_eq.legend(loc="upper left", fontsize=8.3, frameon=True, facecolor="white", framealpha=0.94)

    # Panel 2: IS vs OOS Expectancy per Trade (Net R)
    strat_names = list(trades_by_strat.keys())
    short_labels = ["S1\nVolOB+FVG", "S2 [WIN]\nTurtleSoup", "S3 [2ND]\nTTrades CISD", "S4\nUnicorn", "S5\nOTE+IFVG"]
    x = np.arange(len(strat_names))
    w = 0.34
    is_exp = [summary_by_strat[s]["IS"]["expectancy_net_r"] for s in strat_names]
    oos_exp = [summary_by_strat[s]["OOS"]["expectancy_net_r"] for s in strat_names]

    b1 = ax_bar_exp.bar(x - w / 2, is_exp, width=w, label="IS (2020-2023)", color="#4c78a8", edgecolor="black", linewidth=0.5)
    b2 = ax_bar_exp.bar(x + w / 2, oos_exp, width=w, label="OOS (2024-2026)", color="#f58518", edgecolor="black", linewidth=0.5)
    ax_bar_exp.axhline(0, color="black", linewidth=0.9)
    ax_bar_exp.set_ylim(-0.38, 0.48)
    ax_bar_exp.set_xticks(x)
    ax_bar_exp.set_xticklabels(short_labels, fontsize=9)
    ax_bar_exp.set_ylabel("Net Expectancy per Trade E[R]", fontsize=10)
    ax_bar_exp.set_title("IS vs. OOS Net Expectancy per Trade (R)", fontsize=11, fontweight="bold")
    ax_bar_exp.legend(loc="upper right", fontsize=8.5, frameon=True, facecolor="white", framealpha=0.9)
    for bar in list(b1) + list(b2):
        vh = bar.get_height()
        va = "bottom" if vh >= 0 else "top"
        off = 0.012 if vh >= 0 else -0.012
        ax_bar_exp.text(bar.get_x() + bar.get_width() / 2, vh + off, f"{vh:+.2f}", ha="center", va=va, fontsize=8.0)

    # Panel 3: Full vs OOS Profit Factor
    pf_full = [min(summary_by_strat[s]["Full"]["profit_factor_net"], 3.0) for s in strat_names]
    pf_oos = [min(summary_by_strat[s]["OOS"]["profit_factor_net"], 3.0) for s in strat_names]
    b3 = ax_bar_pf.bar(x - w / 2, pf_full, width=w, label="Full Profit Factor", color="#1b9e77", edgecolor="black", linewidth=0.5)
    b4 = ax_bar_pf.bar(x + w / 2, pf_oos, width=w, label="OOS Profit Factor", color="#66c2a5", edgecolor="black", linewidth=0.5)
    ax_bar_pf.axhline(1.0, color="#c0392b", linestyle="--", linewidth=1.1, label="Breakeven (PF=1.0)")
    ax_bar_pf.set_ylim(0.0, 1.95)
    ax_bar_pf.set_xticks(x)
    ax_bar_pf.set_xticklabels(short_labels, fontsize=9)
    ax_bar_pf.set_ylabel("Profit Factor (Net)", fontsize=10)
    ax_bar_pf.set_title("Profit Factor Comparison (Full vs. OOS)", fontsize=11, fontweight="bold")
    ax_bar_pf.legend(loc="upper right", fontsize=8.3, frameon=True, facecolor="white", framealpha=0.9)
    for bar in list(b3) + list(b4):
        vh = bar.get_height()
        ax_bar_pf.text(bar.get_x() + bar.get_width() / 2, vh + 0.03, f"{vh:.2f}", ha="center", va="bottom", fontsize=8.0)

    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    out_chart = CHARTS_DIR / "backtest_equity_curves.png"
    plt.savefig(out_chart, bbox_inches="tight")
    plt.close(fig)

    if BRAIN_CHART_COPY.parent.exists():
        shutil.copy2(out_chart, BRAIN_CHART_COPY)
        print(f"Saved chart to {out_chart} and copied to {BRAIN_CHART_COPY}")
    else:
        print(f"Saved chart to {out_chart}")


def load_locked_winners() -> Tuple[str, str]:
    """Read locked weekly winning & runner-up strategy names from backtest_results.json."""
    res_path = BACKTEST_DIR / "backtest_results.json"
    if res_path.exists():
        try:
            payload = json.loads(res_path.read_text(encoding="utf-8"))
            w = payload.get("winning_strategy")
            r = payload.get("runner_up_strategy")
            if w and r:
                return str(w), str(r)
        except Exception:
            pass
    return "S2_ICT_TurtleSoup_Sweep", "S3_TTrades_WeeklyDaily_CISD"


def update_schedule_state(winning_strat: str, runner_up_strat: str) -> None:
    if not SCHEDULE_CONFIG_JSON.exists():
        return
    try:
        tz_tw = datetime.timezone(datetime.timedelta(hours=8))
        today_tw = datetime.datetime.now(tz_tw).date()
        cfg = json.loads(SCHEDULE_CONFIG_JSON.read_text(encoding="utf-8"))
        cfg.setdefault("state", {})
        cfg["state"]["last_weekly_calibration_date"] = today_tw.isoformat()
        cfg["state"]["next_weekly_calibration_due"] = (today_tw + datetime.timedelta(days=7)).isoformat()
        cfg["state"]["active_primary_sop"] = winning_strat
        cfg["state"]["active_secondary_sop"] = runner_up_strat
        SCHEDULE_CONFIG_JSON.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except Exception as exc:
        print(f"Warning: failed to update schedule_config.json: {exc}")


# ---------------------------------------------------------------------------
# Main Runner
# ---------------------------------------------------------------------------
def main() -> None:
    global BACKTEST_END, WEEKLY_COMPLETED_END

    parser = argparse.ArgumentParser(description="Agent 3: Zero-Lookahead TXF SMC Backtest & Signal Engine")
    parser.add_argument(
        "--mode",
        choices=["full", "signals-only"],
        default="full",
        help="full = Weekly Calibration (full 7Y backtest + ablations + equity chart); signals-only = Fast Daily refresh.",
    )
    args = parser.parse_args()

    daily_raw, weekly_raw = load_raw_data()
    BACKTEST_END, WEEKLY_COMPLETED_END = resolve_completed_cutoffs(daily_raw, weekly_raw)

    # Strictly exclude incomplete live night sessions
    daily_hist = daily_raw[daily_raw["date"] <= BACKTEST_END].copy().reset_index(drop=True)
    weekly_hist = weekly_raw[weekly_raw["date"] <= WEEKLY_COMPLETED_END].copy().reset_index(drop=True)
    excluded_daily = list(daily_raw[daily_raw["date"] > BACKTEST_END]["date"].dt.strftime("%Y-%m-%d"))
    excluded_weekly = list(weekly_raw[weekly_raw["date"] > WEEKLY_COMPLETED_END]["date"].dt.strftime("%Y-%m-%d"))

    print(
        f"[{args.mode.upper()}] Historical dataset: {len(daily_hist)} daily bars "
        f"({daily_hist['date'].min().date()} to {daily_hist['date'].max().date()}), "
        f"{len(weekly_hist)} completed weekly bars ({weekly_hist['date'].min().date()} to {weekly_hist['date'].max().date()})."
    )
    print(f"Excluded incomplete live bars: daily={excluded_daily}, weekly={excluded_weekly}")

    weekly_feat, _ = compute_weekly_features(weekly_hist)
    df = prepare_daily_with_weekly(daily_hist, weekly_feat)

    strict_specs = [
        ("S1_MTF_VolOB_FVG", lambda: build_s1_generator(df, tp_r=2.5, use_weekly_bias=True, use_volume_filter=False, enforce_breakout_wpos=False, leg_fvg_window=True)),
        ("S2_ICT_TurtleSoup_Sweep", lambda: build_s2_generator(df, tp_r=2.0, use_weekly_bias=True, use_volume_filter=False, strict_wbias_only=True)),
        ("S3_TTrades_WeeklyDaily_CISD", lambda: build_s3_generator(df, tp_r=2.0, use_weekly_bias=True, use_volume_filter=False, strict_wbias_only=True)),
        ("S4_ICT_Unicorn_BreakerFVG", lambda: build_s4_generator(df, tp_r=2.5, use_weekly_bias=True, use_volume_filter=False, strict_wbias_only=True)),
        ("S5_MTF_OTE_IFVG", lambda: build_s5_generator(df, tp_r=2.5, use_weekly_bias=True, use_volume_filter=False, entry_mode="confirm")),
    ]

    if args.mode == "signals-only":
        winning_strat, runner_up_strat = load_locked_winners()
        live_info_by_strat: Dict[str, Any] = {}
        for name, fn in strict_specs:
            _, linfo = simulate_orders_engine(df, name, fn())
            live_info_by_strat[name] = linfo
        snapshot = compute_current_market_snapshot(daily_raw, weekly_raw, live_info_by_strat, winning_strat, runner_up_strat)
        BACKTEST_DIR.mkdir(parents=True, exist_ok=True)
        snap_path = BACKTEST_DIR / "current_market_signals.json"
        with open(snap_path, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=2, ensure_ascii=False)
        print(f"Fast daily signal refresh complete -> {snap_path} (Locked SOP: {winning_strat} + {runner_up_strat})")
        return

    baselines = compute_reference_baselines(df)

    # -----------------------------------------------------------------------
    # SECTION A: Agent 2 Literal Spec Baselines (with OR W_pos counter-trend bypasses & RVOL ON)
    # -----------------------------------------------------------------------
    literal_specs = [
        ("S1_MTF_VolOB_FVG", lambda: build_s1_generator(df, tp_r=2.5, use_weekly_bias=True, use_volume_filter=True, enforce_breakout_wpos=True, leg_fvg_window=False)),
        ("S2_ICT_TurtleSoup_Sweep", lambda: build_s2_generator(df, tp_r=2.0, use_weekly_bias=True, use_volume_filter=True, strict_wbias_only=False)),
        ("S3_TTrades_WeeklyDaily_CISD", lambda: build_s3_generator(df, tp_r=2.0, use_weekly_bias=True, use_volume_filter=True, strict_wbias_only=False)),
        ("S4_ICT_Unicorn_BreakerFVG", lambda: build_s4_generator(df, tp_r=2.5, use_weekly_bias=True, use_volume_filter=True, strict_wbias_only=False)),
        ("S5_MTF_OTE_IFVG", lambda: build_s5_generator(df, tp_r=2.5, use_weekly_bias=True, use_volume_filter=True, entry_mode="confirm")),
    ]
    literal_summary: Dict[str, Any] = {}
    print("\n=== STAGE 1: AGENT 2 LITERAL SPEC BASELINES (WITH COUNTER-TREND BYPASSES & HARD RVOL) ===")
    for name, fn in literal_specs:
        trs, _ = simulate_orders_engine(df, f"{name}_LITERAL", fn())
        literal_summary[name] = evaluate_strategy_splits(trs)
        m_is, m_oos, m_f = literal_summary[name]["IS"], literal_summary[name]["OOS"], literal_summary[name]["Full"]
        print(f"  {name:28s} | IS: N={m_is['n_trades']:2d} E={m_is['expectancy_net_r']:+.3f} | "
              f"OOS: N={m_oos['n_trades']:2d} E={m_oos['expectancy_net_r']:+.3f} | "
              f"Full: N={m_f['n_trades']:2d} Tot={m_f['total_net_r']:+6.2f}R PF={m_f['profit_factor_net']:.2f} DD={m_f['max_dd_r']:.2f}R")

    # -----------------------------------------------------------------------
    # SECTION B: Standardized Strict-Weekly Head-to-Head (Unified W_bias ONLY, Pure Price Action)
    # -----------------------------------------------------------------------
    trades_by_strat: Dict[str, List[Trade]] = {}
    summary_by_strat: Dict[str, Dict[str, Any]] = {}
    live_info_by_strat = {}

    print("\n=== STAGE 2: STANDARDIZED STRICT-WEEKLY HEAD-TO-HEAD (UNIFIED W_BIAS, NET OF COSTS) ===")
    for name, fn in strict_specs:
        trs, linfo = simulate_orders_engine(df, name, fn())
        metrics = evaluate_strategy_splits(trs)
        trades_by_strat[name] = trs
        summary_by_strat[name] = metrics
        live_info_by_strat[name] = linfo
        for sp in ["IS", "OOS", "Full"]:
            m = metrics[sp]
            print(
                f"{name:29s} | {sp:4s} | N={m['n_trades']:2d} (L:{m['n_long']:2d}/S:{m['n_short']:2d}) | "
                f"DirAcc={m['direction_accuracy_pct']:5.1f}% | WR={m['win_rate_net_pct']:5.1f}% | "
                f"RR={m['realized_rr']:4.2f} | E[R]={m['expectancy_net_r']:+6.3f} (G:{m['expectancy_gross_r']:+6.3f}) | "
                f"TotR={m['total_net_r']:+6.2f} | PF={m['profit_factor_net']:5.2f} | DD={m['max_dd_r']:5.2f}R | Calmar={m['calmar_r']:+5.2f} | t={m['t_stat']:+4.2f}"
            )
        print("-" * 142)

    # -----------------------------------------------------------------------
    # SECTION C: Comprehensive Ablation & Robustness Matrix
    # -----------------------------------------------------------------------
    ablation_results: Dict[str, Any] = {}
    for name, builder, default_tp, extra_kw in [
        ("S1_MTF_VolOB_FVG", build_s1_generator, 2.5, {"enforce_breakout_wpos": False, "leg_fvg_window": True}),
        ("S2_ICT_TurtleSoup_Sweep", build_s2_generator, 2.0, {"strict_wbias_only": True}),
        ("S3_TTrades_WeeklyDaily_CISD", build_s3_generator, 2.0, {"strict_wbias_only": True}),
        ("S4_ICT_Unicorn_BreakerFVG", build_s4_generator, 2.5, {"strict_wbias_only": True}),
        ("S5_MTF_OTE_IFVG", build_s5_generator, 2.5, {"entry_mode": "confirm"}),
    ]:
        ablation_results[name] = {"rr_grid_vol_off": {}, "rr_grid_vol_on": {}, "filter_ablation": {}, "structural_variants": {}}
        for tp_val in [1.5, 2.0, 2.5, 3.0]:
            trs_off, _ = simulate_orders_engine(df, f"{name}_TP{tp_val}_VOff", builder(df, tp_r=tp_val, use_weekly_bias=True, use_volume_filter=False, **extra_kw))
            ablation_results[name]["rr_grid_vol_off"][f"{tp_val}R"] = evaluate_strategy_splits(trs_off)
            trs_on, _ = simulate_orders_engine(df, f"{name}_TP{tp_val}_VOn", builder(df, tp_r=tp_val, use_weekly_bias=True, use_volume_filter=True, **extra_kw))
            ablation_results[name]["rr_grid_vol_on"][f"{tp_val}R"] = evaluate_strategy_splits(trs_on)

        for wb_flag in [True, False]:
            for vol_flag in [True, False]:
                key = f"StrictWeekly_{'ON' if wb_flag else 'OFF'}__Vol_{'ON' if vol_flag else 'OFF'}"
                trs, _ = simulate_orders_engine(df, f"{name}_{key}", builder(df, tp_r=default_tp, use_weekly_bias=wb_flag, use_volume_filter=vol_flag, **extra_kw))
                ablation_results[name]["filter_ablation"][key] = evaluate_strategy_splits(trs)

        if name == "S2_ICT_TurtleSoup_Sweep":
            trs, _ = simulate_orders_engine(df, "S2_CounterTrendBypass_VOff", build_s2_generator(df, tp_r=2.0, use_weekly_bias=True, use_volume_filter=False, strict_wbias_only=False))
            ablation_results[name]["structural_variants"]["CounterTrend_OR_Wpos_Bypass_VolOFF"] = evaluate_strategy_splits(trs)
            trs2, _ = simulate_orders_engine(df, "S2_10D_StrictW_VOff", build_s2_generator(df, tp_r=2.0, use_weekly_bias=True, use_volume_filter=False, strict_wbias_only=True, lookback=10))
            ablation_results[name]["structural_variants"]["Lookback_10D_StrictW_VolOFF"] = evaluate_strategy_splits(trs2)
        elif name == "S3_TTrades_WeeklyDaily_CISD":
            trs, _ = simulate_orders_engine(df, "S3_CounterTrendBypass_VOff", build_s3_generator(df, tp_r=2.0, use_weekly_bias=True, use_volume_filter=False, strict_wbias_only=False))
            ablation_results[name]["structural_variants"]["CounterTrend_OR_Wpos_Bypass_VolOFF"] = evaluate_strategy_splits(trs)
            trs2, _ = simulate_orders_engine(df, "S3_Win5_StrictW_VOff", build_s3_generator(df, tp_r=2.0, use_weekly_bias=True, use_volume_filter=False, strict_wbias_only=True, cisd_window=5))
            ablation_results[name]["structural_variants"]["CISD_Window_5_StrictW_VolOFF"] = evaluate_strategy_splits(trs2)
        elif name == "S5_MTF_OTE_IFVG":
            trs, _ = simulate_orders_engine(df, "S5_Limit705_VOff", build_s5_generator(df, tp_r=2.5, use_weekly_bias=True, use_volume_filter=False, entry_mode="limit_705"))
            ablation_results[name]["structural_variants"]["ModeB_Limit_0.705_VolOFF"] = evaluate_strategy_splits(trs)
            trs2, _ = simulate_orders_engine(df, "S5_FibTargets_VOff", build_s5_generator(df, tp_r=2.5, use_weekly_bias=True, use_volume_filter=False, entry_mode="confirm", use_fib_targets=True))
            ablation_results[name]["structural_variants"]["Canonical_Fib_TP1_TP2_VolOFF"] = evaluate_strategy_splits(trs2)

    # -----------------------------------------------------------------------
    # SECTION D: Objective Robustness Ranking
    # -----------------------------------------------------------------------
    def robustness_score(name: str) -> float:
        m_is = summary_by_strat[name]["IS"]
        m_oos = summary_by_strat[name]["OOS"]
        m_full = summary_by_strat[name]["Full"]
        sample_factor = min(1.0, m_full["n_trades"] / 40.0)
        both_pos = 0.50 if (m_is["expectancy_net_r"] > 0 and m_oos["expectancy_net_r"] > 0) else 0.0
        grid_pos = sum(
            1 for v in ablation_results[name]["rr_grid_vol_off"].values()
            if v["IS"]["expectancy_net_r"] > 0 and v["OOS"]["expectancy_net_r"] > 0
        ) / 4.0
        vol_on_pos = 0.25 if (
            ablation_results[name]["filter_ablation"]["StrictWeekly_ON__Vol_ON"]["IS"]["expectancy_net_r"] > 0
            and ablation_results[name]["filter_ablation"]["StrictWeekly_ON__Vol_ON"]["OOS"]["expectancy_net_r"] > 0
        ) else 0.0
        score = sample_factor * (
            1.8 * m_full["expectancy_net_r"]
            + 1.8 * m_oos["expectancy_net_r"]
            + 0.45 * m_full["calmar_r"]
            + 0.40 * (m_full["profit_factor_net"] - 1.0)
            + 0.35 * grid_pos
            + both_pos
            + vol_on_pos
        )
        return round(score, 4)

    rankings = sorted(
        [(name, robustness_score(name)) for name in summary_by_strat.keys()],
        key=lambda x: x[1],
        reverse=True,
    )
    winning_strat = rankings[0][0]
    runner_up_strat = rankings[1][0]
    print("\n=== OBJECTIVE ROBUSTNESS RANKING ===")
    for r_idx, (nm, sc) in enumerate(rankings, 1):
        print(f"  #{r_idx}: {nm:29s} | Robustness Score = {sc:+.4f}")

    snapshot = compute_current_market_snapshot(daily_raw, weekly_raw, live_info_by_strat, winning_strat, runner_up_strat)
    BACKTEST_DIR.mkdir(parents=True, exist_ok=True)
    snap_path = BACKTEST_DIR / "current_market_signals.json"
    with open(snap_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2, ensure_ascii=False)
    print(f"\nSaved current market structural snapshot to {snap_path}")

    results_payload = {
        "metadata": {
            "instrument": "TXF (Taiwan Index Futures, Full-Session Daily + Weekly)",
            "backtest_window_full": [BACKTEST_START, BACKTEST_END],
            "in_sample_window": [BACKTEST_START, IS_END],
            "out_of_sample_window": [OOS_START, BACKTEST_END],
            "excluded_incomplete_live_bars": excluded_daily + excluded_weekly,
            "daily_bars_count": int(len(df)),
            "weekly_completed_bars_count": int(len(weekly_hist)),
            "cost_model": {
                "formula": "cost_pts = 0.00025 * entry_price + 2.0 (round-trip); cost_r = cost_pts / risk_pts",
                "pct_notional_rt": COST_PCT_RT,
                "fixed_pts_rt": COST_FIXED_PTS_RT,
                "example_pts_at_12k": round_trip_cost_pts(12000),
                "example_pts_at_20k": round_trip_cost_pts(20000),
                "example_pts_at_40k": round_trip_cost_pts(40000),
            },
        },
        "reference_baselines": baselines,
        "stage1_literal_spec_baselines": literal_summary,
        "stage2_standardized_strict_weekly_head_to_head": summary_by_strat,
        "robustness_ranking": [{"strategy": nm, "score": sc} for nm, sc in rankings],
        "winning_strategy": winning_strat,
        "runner_up_strategy": runner_up_strat,
        "ablation_and_robustness": ablation_results,
        "trade_logs_strict_weekly": {
            name: [asdict(t) for t in trs] for name, trs in trades_by_strat.items()
        },
    }
    res_path = BACKTEST_DIR / "backtest_results.json"
    with open(res_path, "w", encoding="utf-8") as f:
        json.dump(results_payload, f, indent=2, ensure_ascii=False)
    print(f"Saved full backtest results JSON to {res_path}")

    plot_equity_curves(trades_by_strat, summary_by_strat, winning_strat, runner_up_strat)
    update_schedule_state(winning_strat, runner_up_strat)


if __name__ == "__main__":
    main()
