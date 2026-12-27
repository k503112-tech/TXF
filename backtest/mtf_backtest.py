#!/usr/bin/env python3
"""
Agent 3: Zero-Lookahead Quantitative Multi-Timeframe (4H / 1H / 15m) SMC Backtest Engine
Target Market: Taiwan Index Futures (TXF, 台指期近一, Full-Session Day + Night)
Calendar: 7 Full Years (2020-01-02 to 2026-12-24 13:45:00 UTC+8)
  - In-Sample  (IS) : 2020-01-02 to 2023-12-31 (3.99 yrs)
  - Out-of-Sample(OOS): 2024-01-01 to 2026-12-24 (2.98 yrs)

Benchmarks @LunTrading & @InnerCircleTrader (ICT) MTF strategies (M1-M4) against
the validated 7-year Daily/Weekly TXF SOP (S2_ICT_TurtleSoup_Sweep & S3_TTrades_WeeklyDaily_CISD).

Strict Zero-Lookahead & Realism Guardrails:
  1. Exact Calendar Parity: Cut off intraday bars strictly at <= 2026-12-24 13:45:00.
  2. Contract Rollover Integrity: Never carry an open trade or pending order across
     monthly contract rolls (contract[t+1] != contract[t]); force-flatten at close[t].
     Rollover-safe True Range & FVG (no artificial roll-basis gaps).
  3. Strict Causal HTF Alignment:
       - Weekly (w-1): w_date < trade_date
       - Daily  (d-1): d_date < trade_date (exact TAIFEX trade_date mapping)
       - 4H & 1H -> LTF: htf_bar_close_time <= ltf_bar_close_time
       - Causal fractals (L=2, R=2): swing at k revealed only at k + R close.
  4. Dual Cost Testing:
       - Base Cost   : 0.025% * entry_price + 2.0 pts RT
       - Stress Cost : 0.025% * entry_price + 6.0 pts RT
       - Hard SL cost floor: risk_pts >= max(8 * base_cost_pts, atr_floor * ATR_exec)
  5. Conservative Intrabar Execution:
       - Close-confirmed signals enter at t+1 Open (gap-chase guard <= 40% TP dist).
       - Limit orders active strictly from t+1 onward; intrabar SL-first tie-breaker.
"""

from __future__ import annotations

import json
import math
import shutil
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd

# Reuse exact Weekly/Daily causal definitions from Daily backtest engine
BACKTEST_DIR = Path(__file__).resolve().parent
BASE_DIR = BACKTEST_DIR.parent
sys.path.insert(0, str(BACKTEST_DIR))
from smc_backtest import compute_weekly_features  # noqa: E402

DATA_DIR = BASE_DIR / "data"
CHARTS_DIR = BASE_DIR / "charts"
REPORTS_DIR = BASE_DIR / "reports"
BRAIN_CHART_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/"
    "jetski_remote_agents_3p_devbox/2a8fc9bd-ef89-4016-bfd8-712704829a41"
)

DAILY_CSV = DATA_DIR / "txf_daily.csv"
WEEKLY_CSV = DATA_DIR / "txf_weekly.csv"
CSV_4H = DATA_DIR / "txf_4h.csv"
CSV_1H = DATA_DIR / "txf_1h.csv"
CSV_15M = DATA_DIR / "txf_15m.csv"
DAILY_RESULTS_JSON = BACKTEST_DIR / "backtest_results.json"

OUT_JSON = BACKTEST_DIR / "mtf_backtest_results.json"
OUT_CHART = CHARTS_DIR / "mtf_comparison_equity_curves.png"
BRAIN_CHART_COPY = BRAIN_CHART_DIR / "mtf_comparison_equity_curves.png"

BACKTEST_START = "2020-01-02"
IS_END = "2023-12-31"
OOS_START = "2024-01-01"
BACKTEST_END = "2026-12-24"
WEEKLY_COMPLETED_END = "2026-12-25"
INTRADAY_CUTOFF = pd.Timestamp("2026-12-24 13:45:00")

COST_PCT_RT = 0.00025
BASE_FIXED_PTS_RT = 2.0
STRESS_FIXED_PTS_RT = 6.0


def base_cost_pts(price: float) -> float:
    return COST_PCT_RT * float(price) + BASE_FIXED_PTS_RT


def stress_cost_pts(price: float) -> float:
    return COST_PCT_RT * float(price) + STRESS_FIXED_PTS_RT


# ---------------------------------------------------------------------------
# Rollover-Safe Indicators & Causal HTF Structure
# ---------------------------------------------------------------------------
def compute_rollsafe_atr(
    high: np.ndarray, low: np.ndarray, close: np.ndarray, contract: np.ndarray, period: int = 14
) -> np.ndarray:
    n = len(high)
    tr = np.empty(n, dtype=float)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        if contract[i] != contract[i - 1]:
            tr[i] = high[i] - low[i]
        else:
            tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
    atr = np.empty(n, dtype=float)
    if n >= period:
        for i in range(period - 1):
            atr[i] = float(np.mean(tr[: i + 1]))
        atr[period - 1] = float(np.mean(tr[:period]))
        inv_p = 1.0 / period
        pm1 = period - 1.0
        for i in range(period, n):
            atr[i] = (atr[i - 1] * pm1 + tr[i]) * inv_p
    else:
        for i in range(n):
            atr[i] = float(np.mean(tr[: i + 1]))
    return atr


def compute_ema(values: np.ndarray, period: int) -> np.ndarray:
    alpha = 2.0 / (period + 1.0)
    one_m = 1.0 - alpha
    ema = np.empty(len(values), dtype=float)
    ema[0] = values[0]
    for i in range(1, len(values)):
        ema[i] = alpha * values[i] + one_m * ema[i - 1]
    return ema


def compute_causal_swings_rollsafe(
    high: np.ndarray, low: np.ndarray, contract: np.ndarray, left: int = 2, right: int = 2
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Strictly causal fractal swings:
      At bar idx = k + right, swing at bar k is revealed.
    Returns arrays indexed by bar i (confirmation bar):
      sh_price_at_conf[i], sh_bar_at_conf[i] (NaN / -1 if no swing confirmed at i)
      sl_price_at_conf[i], sl_bar_at_conf[i]
    Never confirms a swing spanning across a contract roll.
    """
    n = len(high)
    sh_p = np.full(n, np.nan, dtype=float)
    sh_k = np.full(n, -1, dtype=int)
    sl_p = np.full(n, np.nan, dtype=float)
    sl_k = np.full(n, -1, dtype=int)
    for k in range(left, n - right):
        if contract[k - left] != contract[k + right]:
            continue
        hk = high[k]
        lk = low[k]
        # Strict left, >= right (identical to smc_backtest.py)
        left_h_ok = True
        for j in range(k - left, k):
            if high[j] >= hk:
                left_h_ok = False
                break
        if left_h_ok:
            right_h_ok = True
            for j in range(k + 1, k + right + 1):
                if high[j] > hk:
                    right_h_ok = False
                    break
            if right_h_ok:
                sh_p[k + right] = hk
                sh_k[k + right] = k

        left_l_ok = True
        for j in range(k - left, k):
            if low[j] <= lk:
                left_l_ok = False
                break
        if left_l_ok:
            right_l_ok = True
            for j in range(k + 1, k + right + 1):
                if low[j] < lk:
                    right_l_ok = False
                    break
            if right_l_ok:
                sl_p[k + right] = lk
                sl_k[k + right] = k
    return sh_p, sh_k, sl_p, sl_k


def add_bar_close_times(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    df = df.copy()
    dt = df["datetime"]
    if tf == "15m":
        df["close_time"] = dt + pd.Timedelta(minutes=15)
    elif tf == "1h":
        df["close_time"] = dt + pd.Timedelta(minutes=60)
    elif tf == "4h":
        hhmm = dt.dt.strftime("%H:%M")
        dur_map = {
            "08:45": 240,
            "12:45": 60,
            "15:00": 240,
            "19:00": 240,
            "23:00": 240,
            "03:00": 120,
        }
        mins = hhmm.map(dur_map)
        assert mins.notna().all(), f"Unexpected 4h hhmm values: {hhmm[mins.isna()].unique()}"
        df["close_time"] = dt + pd.to_timedelta(mins, unit="m")
    else:
        raise ValueError(tf)
    return df


def assign_taifex_trade_date(df: pd.DataFrame, daily_dates: np.ndarray) -> pd.Series:
    norm = df["datetime"].dt.normalize().values
    hrs = df["datetime"].dt.hour.values
    is_day = (df["session"] == "day").values
    idx_evening = np.searchsorted(daily_dates, norm, side="right")
    idx_early = np.searchsorted(daily_dates, norm, side="left")
    n_d = len(daily_dates)
    td = np.where(
        is_day,
        norm,
        np.where(
            hrs >= 15,
            daily_dates[np.minimum(idx_evening, n_d - 1)],
            daily_dates[np.minimum(idx_early, n_d - 1)],
        ),
    )
    res = pd.to_datetime(td)
    assert res.isin(pd.to_datetime(daily_dates)).all(), "Unmatched trade_date detected!"
    return res


def build_htf_structure(df: pd.DataFrame, max_zone_age: int = 40) -> Dict[str, Any]:
    """
    Precompute strictly causal HTF structural state at the close of every bar j:
      - atr14, ema50, ema50_slope3
      - last confirmed SH / SL (and their unique IDs)
      - dealing range low/high & position
      - active unmitigated Bull/Bear OB and FVG zones (list of tuples per bar)
    """
    n = len(df)
    o = df["open"].values
    h = df["high"].values
    l = df["low"].values
    c = df["close"].values
    ct = df["contract"].values

    atr = compute_rollsafe_atr(h, l, c, ct, period=14)
    ema50 = compute_ema(c, 50)
    ema50_slope3 = np.zeros(n, dtype=float)
    ema50_slope3[3:] = ema50[3:] - ema50[:-3]

    sh_p, sh_k, sl_p, sl_k = compute_causal_swings_rollsafe(h, l, ct, left=2, right=2)

    last_sh_arr = np.full(n, np.nan, dtype=float)
    last_sh_id_arr = np.full(n, -1, dtype=int)
    last_sl_arr = np.full(n, np.nan, dtype=float)
    last_sl_id_arr = np.full(n, -1, dtype=int)
    rng_low_arr = np.empty(n, dtype=float)
    rng_high_arr = np.empty(n, dtype=float)

    bull_zones_at_bar: List[List[Tuple[float, float]]] = [[] for _ in range(n)]
    bear_zones_at_bar: List[List[Tuple[float, float]]] = [[] for _ in range(n)]

    cur_sh: Optional[Tuple[int, float, bool]] = None  # (k, price, broken)
    cur_sl: Optional[Tuple[int, float, bool]] = None
    cur_trend = 0
    active_bull_zones: List[Tuple[int, float, float]] = []  # (created_idx, bot, top)
    active_bear_zones: List[Tuple[int, float, float]] = []

    for j in range(n):
        if j > 0 and ct[j] != ct[j - 1]:
            # Clear price-level zones & swings on contract roll to avoid basis artifacts
            active_bull_zones = []
            active_bear_zones = []
            cur_sh = None
            cur_sl = None

        if sh_k[j] >= 0:
            cur_sh = (int(sh_k[j]), float(sh_p[j]), False)
        if sl_k[j] >= 0:
            cur_sl = (int(sl_k[j]), float(sl_p[j]), False)

        # Mitigate existing zones on close through far edge or age expiration
        active_bull_zones = [
            z for z in active_bull_zones if (j - z[0]) <= max_zone_age and c[j] >= z[1]
        ]
        active_bear_zones = [
            z for z in active_bear_zones if (j - z[0]) <= max_zone_age and c[j] <= z[2]
        ]

        # Check causal BOS for OB & dealing range
        bull_bos = cur_sh is not None and not cur_sh[2] and c[j] > cur_sh[1]
        bear_bos = cur_sl is not None and not cur_sl[2] and c[j] < cur_sl[1]
        if bull_bos:
            cur_trend = 1
            cur_sh = (cur_sh[0], cur_sh[1], True)
        if bear_bos:
            cur_trend = -1
            cur_sl = (cur_sl[0], cur_sl[1], True)

        # Detect rollover-safe FVG (3-bar)
        bull_fvg_now = False
        bear_fvg_now = False
        if j >= 2 and ct[j] == ct[j - 2] and atr[j] > 0:
            if l[j] > h[j - 2] and c[j - 1] > o[j - 1] and (l[j] - h[j - 2]) >= 0.20 * atr[j]:
                active_bull_zones.append((j, float(h[j - 2]), float(l[j])))
                bull_fvg_now = True
            if h[j] < l[j - 2] and c[j - 1] < o[j - 1] and (l[j - 2] - h[j]) >= 0.20 * atr[j]:
                active_bear_zones.append((j, float(h[j]), float(l[j - 2])))
                bear_fvg_now = True

        # Detect causal OB on BOS or strong displacement + FVG
        body_j = abs(c[j] - o[j])
        if j >= 3 and ct[j] == ct[j - 3] and atr[j] > 0:
            if bull_bos or (bull_fvg_now and c[j - 1] - o[j - 1] >= 0.90 * atr[j]):
                # Find last bearish candle within last 6 bars (same contract)
                for k in range(j - 1, max(-1, j - 7), -1):
                    if ct[k] != ct[j]:
                        break
                    if c[k] < o[k]:
                        ob_bot = float(min(o[k], c[k])) if (h[k] - l[k]) > 2.0 * atr[k] else float(l[k])
                        ob_top = float(max(o[k], c[k])) if (h[k] - l[k]) > 2.0 * atr[k] else float(h[k])
                        active_bull_zones.append((j, ob_bot, ob_top))
                        break
            if bear_bos or (bear_fvg_now and o[j - 1] - c[j - 1] >= 0.90 * atr[j]):
                for k in range(j - 1, max(-1, j - 7), -1):
                    if ct[k] != ct[j]:
                        break
                    if c[k] > o[k]:
                        ob_bot = float(min(o[k], c[k])) if (h[k] - l[k]) > 2.0 * atr[k] else float(l[k])
                        ob_top = float(max(o[k], c[k])) if (h[k] - l[k]) > 2.0 * atr[k] else float(h[k])
                        active_bear_zones.append((j, ob_bot, ob_top))
                        break

        # Cap zone lists to recent 6 active zones for speed
        if len(active_bull_zones) > 6:
            active_bull_zones = active_bull_zones[-6:]
        if len(active_bear_zones) > 6:
            active_bear_zones = active_bear_zones[-6:]

        bull_zones_at_bar[j] = [(z[1], z[2]) for z in active_bull_zones]
        bear_zones_at_bar[j] = [(z[1], z[2]) for z in active_bear_zones]

        if cur_sh is not None:
            last_sh_arr[j] = cur_sh[1]
            last_sh_id_arr[j] = cur_sh[0]
        if cur_sl is not None:
            last_sl_arr[j] = cur_sl[1]
            last_sl_id_arr[j] = cur_sl[0]

        # Dealing range (causal swings or rolling 20-bar fallback within contract)
        if cur_sh is not None and cur_sl is not None:
            if cur_trend == 1:
                rl = cur_sl[1]
                rh = max(cur_sh[1], float(np.max(h[cur_sl[0] : j + 1])))
            elif cur_trend == -1:
                rh = cur_sh[1]
                rl = min(cur_sl[1], float(np.min(l[cur_sh[0] : j + 1])))
            else:
                rl = min(cur_sl[1], cur_sh[1])
                rh = max(cur_sl[1], cur_sh[1])
            if rh <= rl:
                s0 = max(0, j - 19)
                rl = float(np.min(l[s0 : j + 1]))
                rh = float(np.max(h[s0 : j + 1]))
        else:
            s0 = max(0, j - 19)
            rl = float(np.min(l[s0 : j + 1]))
            rh = float(np.max(h[s0 : j + 1]))
        rng_low_arr[j] = rl
        rng_high_arr[j] = rh

    return {
        "atr14": atr,
        "ema50": ema50,
        "ema50_slope3": ema50_slope3,
        "close": c,
        "contract": ct,
        "close_time": df["close_time"].values,
        "last_sh": last_sh_arr,
        "last_sh_id": last_sh_id_arr,
        "last_sl": last_sl_arr,
        "last_sl_id": last_sl_id_arr,
        "rng_low": rng_low_arr,
        "rng_high": rng_high_arr,
        "bull_zones": bull_zones_at_bar,
        "bear_zones": bear_zones_at_bar,
    }


def load_and_align_all_data() -> Dict[str, Any]:
    daily_raw = pd.read_csv(DAILY_CSV, parse_dates=["date"]).sort_values("date").reset_index(drop=True)
    weekly_raw = pd.read_csv(WEEKLY_CSV, parse_dates=["date"]).sort_values("date").reset_index(drop=True)
    daily = daily_raw[daily_raw["date"] <= BACKTEST_END].copy().reset_index(drop=True)
    weekly = weekly_raw[weekly_raw["date"] <= WEEKLY_COMPLETED_END].copy().reset_index(drop=True)
    for col in ["open", "high", "low", "close", "volume"]:
        daily[col] = daily[col].astype(float)
        weekly[col] = weekly[col].astype(float)

    w_feat, _ = compute_weekly_features(weekly)

    # Prior-day completed features (at row d, values represent completed day d; merged strictly d_date < trade_date!)
    daily["high_20d"] = daily["high"].rolling(20, min_periods=20).max()
    daily["low_20d"] = daily["low"].rolling(20, min_periods=20).min()
    # Wilder ATR on daily
    d_h, d_l, d_c = daily["high"].values, daily["low"].values, daily["close"].values
    d_tr = np.zeros(len(daily))
    d_tr[0] = d_h[0] - d_l[0]
    for i in range(1, len(daily)):
        d_tr[i] = max(d_h[i] - d_l[i], abs(d_h[i] - d_c[i - 1]), abs(d_l[i] - d_c[i - 1]))
    d_atr = np.zeros(len(daily))
    for i in range(13):
        d_atr[i] = np.mean(d_tr[: i + 1])
    d_atr[13] = np.mean(d_tr[:14])
    for i in range(14, len(daily)):
        d_atr[i] = (d_atr[i - 1] * 13.0 + d_tr[i]) / 14.0
    daily["d_atr14"] = d_atr

    daily_dates = daily["date"].values

    def prep_tf(csv_path: Path, tf: str) -> pd.DataFrame:
        df = pd.read_csv(csv_path, parse_dates=["datetime"]).sort_values("datetime").reset_index(drop=True)
        df = df[df["datetime"] <= INTRADAY_CUTOFF].copy().reset_index(drop=True)
        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = df[col].astype(float)
        df["contract"] = df["contract"].astype(str)
        df = add_bar_close_times(df, tf)
        df["trade_date"] = assign_taifex_trade_date(df, daily_dates)
        df["trade_date_str"] = df["trade_date"].dt.strftime("%Y-%m-%d")
        df["dt_str"] = df["datetime"].dt.strftime("%Y-%m-%d %H:%M")
        df["hhmm"] = df["datetime"].dt.hour * 100 + df["datetime"].dt.minute

        # Merge Weekly strictly w-1 (w_date < trade_date)
        w_sub = w_feat[["date", "high", "low", "close", "w_bias", "w_low", "w_high", "w_pos_close"]].rename(
            columns={"date": "w_date", "high": "pwh", "low": "pwl", "close": "pwc"}
        ).sort_values("w_date")
        df = pd.merge_asof(
            df, w_sub, left_on="trade_date", right_on="w_date", direction="backward", allow_exact_matches=False
        )
        vm = df["w_date"].notna()
        assert (df.loc[vm, "w_date"] < df.loc[vm, "trade_date"]).all(), f"{tf}: Weekly lookahead!"

        # Merge Daily strictly d-1 (d_date < trade_date)
        d_sub = daily[["date", "open", "high", "low", "close", "high_20d", "low_20d", "d_atr14"]].rename(
            columns={"date": "d_date", "open": "pdo", "high": "pdh", "low": "pdl", "close": "pdc"}
        ).sort_values("d_date")
        df = pd.merge_asof(
            df, d_sub, left_on="trade_date", right_on="d_date", direction="backward", allow_exact_matches=False
        )
        dm = df["d_date"].notna()
        assert (df.loc[dm, "d_date"] < df.loc[dm, "trade_date"]).all(), f"{tf}: Daily lookahead!"

        # Rollover-safe ATR on execution TF
        df["atr14"] = compute_rollsafe_atr(
            df["high"].values, df["low"].values, df["close"].values, df["contract"].values, period=14
        )
        return df

    df4h = prep_tf(CSV_4H, "4h")
    df1h = prep_tf(CSV_1H, "1h")
    df15m = prep_tf(CSV_15M, "15m")

    # Build causal HTF structures
    h4_struct = build_htf_structure(df4h, max_zone_age=40)
    h1_struct = build_htf_structure(df1h, max_zone_age=40)

    # Causal mapping indices: for each LTF bar i, largest HTF bar j with htf_close_time[j] <= ltf_close_time[i]
    map_1h_to_4h = np.searchsorted(h4_struct["close_time"], df1h["close_time"].values, side="right") - 1
    map_15m_to_4h = np.searchsorted(h4_struct["close_time"], df15m["close_time"].values, side="right") - 1
    map_15m_to_1h = np.searchsorted(h1_struct["close_time"], df15m["close_time"].values, side="right") - 1

    # Strict causality assertions
    for name, idx_arr, htf_ct, ltf_ct in [
        ("1h->4h", map_1h_to_4h, h4_struct["close_time"], df1h["close_time"].values),
        ("15m->4h", map_15m_to_4h, h4_struct["close_time"], df15m["close_time"].values),
        ("15m->1h", map_15m_to_1h, h1_struct["close_time"], df15m["close_time"].values),
    ]:
        valid = idx_arr >= 0
        assert (htf_ct[idx_arr[valid]] <= ltf_ct[valid]).all(), f"LOOKAHEAD in {name}!"

    # Precompute strictly causal session levels on 15m and 1h
    def attach_session_levels(df: pd.DataFrame) -> Dict[str, np.ndarray]:
        n = len(df)
        td = df["trade_date_str"].values
        sess = df["session"].values
        hhmm = df["hhmm"].values
        h = df["high"].values
        l = df["low"].values
        o = df["open"].values
        ct = df["contract"].values

        # Completed Night Session H/L per trade_date (available during Day session of same trade_date)
        night_hl: Dict[str, Tuple[float, float, str]] = {}
        day_hl: Dict[str, Tuple[float, float, str]] = {}
        early_night_hl: Dict[str, Tuple[float, float, str]] = {}

        # Group cleanly in one pass
        for i in range(n):
            d_str = td[i]
            if sess[i] == "night":
                if d_str not in night_hl:
                    night_hl[d_str] = (h[i], l[i], ct[i])
                else:
                    ph, pl, pct = night_hl[d_str]
                    night_hl[d_str] = (max(ph, h[i]), min(pl, l[i]), pct)
                if 1500 <= hhmm[i] < 2000:
                    if d_str not in early_night_hl:
                        early_night_hl[d_str] = (h[i], l[i], ct[i])
                    else:
                        ph, pl, pct = early_night_hl[d_str]
                        early_night_hl[d_str] = (max(ph, h[i]), min(pl, l[i]), pct)
            else:
                if d_str not in day_hl:
                    day_hl[d_str] = (h[i], l[i], ct[i])
                else:
                    ph, pl, pct = day_hl[d_str]
                    day_hl[d_str] = (max(ph, h[i]), min(pl, l[i]), pct)

        # Map prior completed day_date for each trade_date
        d_prev_str = df["d_date"].dt.strftime("%Y-%m-%d").fillna("").values

        nsh = np.full(n, np.nan)
        nsl = np.full(n, np.nan)
        dsh = np.full(n, np.nan)
        dsl = np.full(n, np.nan)
        enh = np.full(n, np.nan)
        enl = np.full(n, np.nan)
        o_day = np.full(n, np.nan)
        o_us = np.full(n, np.nan)

        cur_day_open = np.nan
        cur_day_td = ""
        cur_us_open = np.nan
        cur_us_td = ""

        for i in range(n):
            d_str = td[i]
            dp_str = d_prev_str[i]
            # NSH/NSL: ONLY visible during DAY session of trade_date d (night closed at 05:00 < 08:45)
            # During NIGHT session of trade_date d, the completed night session is from d_prev!
            if sess[i] == "day":
                if d_str in night_hl and night_hl[d_str][2] == ct[i]:
                    nsh[i], nsl[i] = night_hl[d_str][0], night_hl[d_str][1]
                # Prior completed Day session is from dp_str
                if dp_str in day_hl and day_hl[dp_str][2] == ct[i]:
                    dsh[i], dsl[i] = day_hl[dp_str][0], day_hl[dp_str][1]
                if d_str != cur_day_td:
                    cur_day_td = d_str
                    cur_day_open = o[i]
                o_day[i] = cur_day_open
            else:
                # Night session of trade_date d: prior completed Day session is dp_str (closed at 13:45!)
                if dp_str in day_hl and day_hl[dp_str][2] == ct[i]:
                    dsh[i], dsl[i] = day_hl[dp_str][0], day_hl[dp_str][1]
                if dp_str in night_hl and night_hl[dp_str][2] == ct[i]:
                    nsh[i], nsl[i] = night_hl[dp_str][0], night_hl[dp_str][1]
                # ENH/ENL ONLY visible once time >= 20:00 (or < 08:00 post-midnight)
                if hhmm[i] >= 2000 or hhmm[i] < 800:
                    if d_str in early_night_hl and early_night_hl[d_str][2] == ct[i]:
                        enh[i], enl[i] = early_night_hl[d_str][0], early_night_hl[d_str][1]
                    if d_str != cur_us_td:
                        cur_us_td = d_str
                        cur_us_open = o[i]
                    o_us[i] = cur_us_open

        return {
            "nsh": nsh, "nsl": nsl, "dsh": dsh, "dsl": dsl,
            "enh": enh, "enl": enl, "o_day": o_day, "o_us": o_us,
        }

    sess_15m = attach_session_levels(df15m)
    sess_1h = attach_session_levels(df1h)

    return {
        "daily": daily,
        "weekly": w_feat,
        "df4h": df4h,
        "df1h": df1h,
        "df15m": df15m,
        "h4_struct": h4_struct,
        "h1_struct": h1_struct,
        "map_1h_to_4h": map_1h_to_4h,
        "map_15m_to_4h": map_15m_to_4h,
        "map_15m_to_1h": map_15m_to_1h,
        "sess_15m": sess_15m,
        "sess_1h": sess_1h,
    }


# ---------------------------------------------------------------------------
# Trade Record, Execution Simulator & Metrics
# ---------------------------------------------------------------------------
@dataclass
class MTFTrade:
    strategy: str
    timeframe: str
    direction: int
    signal_dt: str
    entry_dt: str
    exit_dt: str
    entry_trade_date: str
    exit_trade_date: str
    entry_price: float
    sl_price: float
    tp_price: float
    exit_price: float
    risk_pts: float
    gross_pts: float
    cost_pts_base: float
    cost_pts_stress: float
    gross_r: float
    cost_r_base: float
    cost_r_stress: float
    net_r_base: float
    net_r_stress: float
    mfe_r: float
    mae_r: float
    hold_bars: int
    exit_reason: str
    tag: str = ""


def calc_cisd_level(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, ct: np.ndarray,
    t_sw: int, direction: int, max_run: int = 5
) -> float:
    if direction == 1:
        start = t_sw if c[t_sw] < o[t_sw] else t_sw - 1
        k0, k, steps = None, start, 0
        while k >= 0 and steps < max_run and ct[k] == ct[t_sw] and c[k] < o[k]:
            k0, k, steps = k, k - 1, steps + 1
        return float(o[k0]) if k0 is not None else float(h[max(0, t_sw - 1)])
    else:
        start = t_sw if c[t_sw] > o[t_sw] else t_sw - 1
        k0, k, steps = None, start, 0
        while k >= 0 and steps < max_run and ct[k] == ct[t_sw] and c[k] > o[k]:
            k0, k, steps = k, k - 1, steps + 1
        return float(o[k0]) if k0 is not None else float(l[max(0, t_sw - 1)])


def make_trade(
    strategy: str, tf: str, pos: Dict[str, Any], exit_i: int, exit_p: float,
    exit_reason: str, dt_str: np.ndarray, td_str: np.ndarray
) -> MTFTrade:
    d_dir = pos["direction"]
    entry_p = pos["entry_price"]
    risk_p = pos["risk_pts"]
    gross_pts = d_dir * (exit_p - entry_p)
    gross_r = gross_pts / risk_p
    c_base = base_cost_pts(entry_p)
    c_stress = stress_cost_pts(entry_p)
    cr_base = c_base / risk_p
    cr_stress = c_stress / risk_p
    pos["mfe_r"] = max(pos["mfe_r"], gross_r)
    pos["mae_r"] = min(pos["mae_r"], gross_r)
    return MTFTrade(
        strategy=strategy,
        timeframe=tf,
        direction=d_dir,
        signal_dt=pos["signal_dt"],
        entry_dt=pos["entry_dt"],
        exit_dt=str(dt_str[exit_i]),
        entry_trade_date=pos["entry_td"],
        exit_trade_date=str(td_str[exit_i]),
        entry_price=round(entry_p, 2),
        sl_price=round(pos["orig_sl"], 2),
        tp_price=round(pos["tp_price"], 2),
        exit_price=round(exit_p, 2),
        risk_pts=round(risk_p, 2),
        gross_pts=round(gross_pts, 2),
        cost_pts_base=round(c_base, 2),
        cost_pts_stress=round(c_stress, 2),
        gross_r=round(gross_r, 4),
        cost_r_base=round(cr_base, 4),
        cost_r_stress=round(cr_stress, 4),
        net_r_base=round(gross_r - cr_base, 4),
        net_r_stress=round(gross_r - cr_stress, 4),
        mfe_r=round(pos["mfe_r"], 4),
        mae_r=round(pos["mae_r"], 4),
        hold_bars=int(exit_i - pos["entry_idx"] + 1),
        exit_reason=exit_reason,
        tag=pos.get("tag", ""),
    )


def compute_mtf_metrics(
    trades: List[MTFTrade], years: float, cost_mode: str = "base",
    signals_generated: int = 0
) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n_trades": 0, "n_long": 0, "n_short": 0,
            "long_net_r": 0.0, "short_net_r": 0.0,
            "long_win_rate_pct": 0.0, "short_win_rate_pct": 0.0,
            "win_rate_net_pct": 0.0, "win_rate_gross_pct": 0.0,
            "avg_win_r": 0.0, "avg_loss_r": 0.0, "realized_rr": 0.0,
            "expectancy_net_r": 0.0, "expectancy_gross_r": 0.0,
            "avg_risk_pts": 0.0, "median_risk_pts": 0.0,
            "avg_cost_pts": 0.0, "avg_cost_r": 0.0,
            "total_net_r": 0.0, "total_gross_r": 0.0,
            "profit_factor_net": 0.0, "profit_factor_gross": 0.0,
            "max_dd_r": 0.0, "annualized_r": 0.0, "calmar_r": 0.0,
            "sharpe_trades": 0.0, "t_stat": 0.0, "avg_hold_bars": 0.0,
            "sl_gap_rate_pct": 0.0, "fill_rate_pct": 0.0,
            "exit_breakdown_pct": {},
        }

    net_r = np.array([t.net_r_base if cost_mode == "base" else t.net_r_stress for t in trades], dtype=float)
    gross_r = np.array([t.gross_r for t in trades], dtype=float)
    cost_r = np.array([t.cost_r_base if cost_mode == "base" else t.cost_r_stress for t in trades], dtype=float)
    cost_pts = np.array([t.cost_pts_base if cost_mode == "base" else t.cost_pts_stress for t in trades], dtype=float)
    risk_pts = np.array([t.risk_pts for t in trades], dtype=float)
    dirs = np.array([t.direction for t in trades], dtype=int)
    holds = np.array([t.hold_bars for t in trades], dtype=float)
    reasons = [t.exit_reason for t in trades]

    n_long = int(np.sum(dirs == 1))
    n_short = int(np.sum(dirs == -1))

    wins = net_r[net_r > 0]
    losses = net_r[net_r <= 0]
    wr_net = float(len(wins) / n * 100.0)
    wr_gross = float(np.sum(gross_r > 0) / n * 100.0)

    avg_win = float(np.mean(wins)) if len(wins) > 0 else 0.0
    avg_loss = float(np.abs(np.mean(losses))) if len(losses) > 0 else 0.0
    rr = float(avg_win / avg_loss) if avg_loss > 1e-9 else (99.0 if avg_win > 0 else 0.0)

    exp_net = float(np.mean(net_r))
    exp_gross = float(np.mean(gross_r))
    tot_net = float(np.sum(net_r))
    tot_gross = float(np.sum(gross_r))

    sum_w = float(np.sum(wins)) if len(wins) > 0 else 0.0
    sum_l = float(np.abs(np.sum(losses))) if len(losses) > 0 else 0.0
    pf_net = float(sum_w / sum_l) if sum_l > 1e-9 else (99.0 if sum_w > 0 else 0.0)

    sum_wg = float(np.sum(gross_r[gross_r > 0]))
    sum_lg = float(np.abs(np.sum(gross_r[gross_r <= 0])))
    pf_gross = float(sum_wg / sum_lg) if sum_lg > 1e-9 else (99.0 if sum_wg > 0 else 0.0)

    cum_r = np.concatenate([[0.0], np.cumsum(net_r)])
    running_max = np.maximum.accumulate(cum_r)
    max_dd = float(np.max(running_max - cum_r))

    ann_r = float(tot_net / max(years, 0.1))
    calmar = float(ann_r / max_dd) if max_dd > 1e-9 else (99.0 if ann_r > 0 else 0.0)

    tpy = n / max(years, 0.1)
    std_r = float(np.std(net_r, ddof=1)) if n > 1 else 0.0
    sharpe = float((exp_net / std_r) * math.sqrt(tpy)) if std_r > 1e-9 else 0.0
    t_stat = float(exp_net / (std_r / math.sqrt(n))) if (n > 1 and std_r > 1e-9) else 0.0

    long_r = net_r[dirs == 1]
    short_r = net_r[dirs == -1]

    reason_counts: Dict[str, int] = {}
    for r in reasons:
        reason_counts[r] = reason_counts.get(r, 0) + 1
    exit_bd = {k: round(v / n * 100.0, 1) for k, v in sorted(reason_counts.items())}
    sl_gap_rate = round(reason_counts.get("SL_GAP", 0) / n * 100.0, 2)
    fill_rate = round(n / signals_generated * 100.0, 1) if signals_generated > 0 else 100.0

    return {
        "n_trades": n,
        "n_long": n_long,
        "n_short": n_short,
        "long_net_r": round(float(np.sum(long_r)), 2) if n_long else 0.0,
        "short_net_r": round(float(np.sum(short_r)), 2) if n_short else 0.0,
        "long_win_rate_pct": round(float(np.mean(long_r > 0) * 100.0), 1) if n_long else 0.0,
        "short_win_rate_pct": round(float(np.mean(short_r > 0) * 100.0), 1) if n_short else 0.0,
        "win_rate_net_pct": round(wr_net, 2),
        "win_rate_gross_pct": round(wr_gross, 2),
        "avg_win_r": round(avg_win, 3),
        "avg_loss_r": round(avg_loss, 3),
        "realized_rr": round(rr, 3),
        "expectancy_net_r": round(exp_net, 4),
        "expectancy_gross_r": round(exp_gross, 4),
        "avg_risk_pts": round(float(np.mean(risk_pts)), 1),
        "median_risk_pts": round(float(np.median(risk_pts)), 1),
        "avg_cost_pts": round(float(np.mean(cost_pts)), 2),
        "avg_cost_r": round(float(np.mean(cost_r)), 4),
        "total_net_r": round(tot_net, 2),
        "total_gross_r": round(tot_gross, 2),
        "profit_factor_net": round(pf_net, 3),
        "profit_factor_gross": round(pf_gross, 3),
        "max_dd_r": round(max_dd, 2),
        "annualized_r": round(ann_r, 2),
        "calmar_r": round(calmar, 3),
        "sharpe_trades": round(sharpe, 3),
        "t_stat": round(t_stat, 2),
        "avg_hold_bars": round(float(np.mean(holds)), 1),
        "sl_gap_rate_pct": sl_gap_rate,
        "fill_rate_pct": fill_rate,
        "exit_breakdown_pct": exit_bd,
    }


def evaluate_mtf_splits(
    trades: List[MTFTrade], signals_is: int = 0, signals_oos: int = 0
) -> Dict[str, Any]:
    is_yrs = (pd.Timestamp(IS_END) - pd.Timestamp(BACKTEST_START)).days / 365.25
    oos_yrs = (pd.Timestamp(BACKTEST_END) - pd.Timestamp(OOS_START)).days / 365.25
    full_yrs = (pd.Timestamp(BACKTEST_END) - pd.Timestamp(BACKTEST_START)).days / 365.25

    t_is = [t for t in trades if t.entry_trade_date <= IS_END]
    t_oos = [t for t in trades if t.entry_trade_date >= OOS_START]

    yearly = {}
    for yr in range(2020, 2027):
        ys = str(yr)
        yt = [t for t in trades if t.entry_trade_date.startswith(ys)]
        yearly[ys] = {
            "n_trades": len(yt),
            "n_long": sum(1 for t in yt if t.direction == 1),
            "n_short": sum(1 for t in yt if t.direction == -1),
            "net_r_base": round(sum(t.net_r_base for t in yt), 2),
            "net_r_stress": round(sum(t.net_r_stress for t in yt), 2),
            "win_rate_pct": round(float(np.mean([t.net_r_base > 0 for t in yt]) * 100.0), 1) if yt else 0.0,
        }

    return {
        "base_cost": {
            "IS": compute_mtf_metrics(t_is, is_yrs, "base", signals_is),
            "OOS": compute_mtf_metrics(t_oos, oos_yrs, "base", signals_oos),
            "Full": compute_mtf_metrics(trades, full_yrs, "base", signals_is + signals_oos),
        },
        "stress_cost": {
            "IS": compute_mtf_metrics(t_is, is_yrs, "stress", signals_is),
            "OOS": compute_mtf_metrics(t_oos, oos_yrs, "stress", signals_oos),
            "Full": compute_mtf_metrics(trades, full_yrs, "stress", signals_is + signals_oos),
        },
        "yearly": yearly,
    }


def step_position_bar(
    pos: Dict[str, Any], i: int, o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray,
    is_roll_bar: bool, is_last_bar: bool, force_flatten_now: bool,
    use_lun_mgmt: bool = False, be_trigger_r: float = 1.2,
    stall_bars: int = 12, stall_mfe_r: float = 0.75
) -> Tuple[bool, float, str]:
    """
    Manage open position on bar i conservatively (SL-first tie-breaker, gap-aware).
    Returns (exited, exit_price, exit_reason).
    """
    d_dir = pos["direction"]
    entry_p = pos["entry_price"]
    sl_p = pos["sl_price"]
    tp_p = pos["tp_price"]
    risk_p = pos["risk_pts"]
    bars_held = i - pos["entry_idx"] + 1

    # 1. Open Gap Check
    if d_dir == 1:
        if o[i] <= sl_p:
            return True, float(o[i]), ("BE_GAP" if pos.get("be_active") else "SL_GAP")
        if o[i] >= tp_p:
            return True, float(o[i]), "TP_GAP"
    else:
        if o[i] >= sl_p:
            return True, float(o[i]), ("BE_GAP" if pos.get("be_active") else "SL_GAP")
        if o[i] <= tp_p:
            return True, float(o[i]), "TP_GAP"

    # 2. Intrabar SL-First Conservative Tie-Breaker
    if d_dir == 1:
        if l[i] <= sl_p:
            return True, float(sl_p), ("BE" if pos.get("be_active") else "SL")
        if h[i] >= tp_p:
            return True, float(tp_p), "TP"
        pos["mfe_r"] = max(pos["mfe_r"], (h[i] - entry_p) / risk_p)
        pos["mae_r"] = min(pos["mae_r"], (l[i] - entry_p) / risk_p)
    else:
        if h[i] >= sl_p:
            return True, float(sl_p), ("BE" if pos.get("be_active") else "SL")
        if l[i] <= tp_p:
            return True, float(tp_p), "TP"
        pos["mfe_r"] = max(pos["mfe_r"], (entry_p - l[i]) / risk_p)
        pos["mae_r"] = min(pos["mae_r"], (entry_p - h[i]) / risk_p)

    # 3. Contract Rollover Mandatory Flatten (never span across contract roll!)
    if is_roll_bar:
        return True, float(c[i]), "CONTRACT_ROLL"
    if is_last_bar:
        return True, float(c[i]), "END_OF_DATA"

    # 4. Hard Session Flatten
    if force_flatten_now:
        return True, float(c[i]), "SESSION_FLATTEN"

    # 5. LunTrading Momentum Stall Exit
    if use_lun_mgmt and bars_held >= stall_bars and pos["mfe_r"] < stall_mfe_r:
        return True, float(c[i]), "TIME_STALL_EXIT"

    # 6. Max Hold Time Stop
    if bars_held >= pos["max_hold"]:
        return True, float(c[i]), "MAX_HOLD"

    # 7. LunTrading BE Lock for NEXT bar (zero intrabar lookahead!)
    if use_lun_mgmt and not pos.get("be_active") and pos["mfe_r"] >= be_trigger_r:
        c_pts = base_cost_pts(entry_p)
        pos["sl_price"] = entry_p + d_dir * c_pts
        pos["be_active"] = True

    return False, np.nan, ""


def try_fill_market_next_open(
    pending: Dict[str, Any], i: int, o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray,
    ct: np.ndarray, dt_str: np.ndarray, td_str: np.ndarray,
    strategy_name: str, tf: str, sl_atr_floor: float, sl_atr_cap: float,
    is_roll_bar: bool, is_last_bar: bool, force_flatten_now: bool,
    gap_chase_max: float = 0.40
) -> Tuple[Optional[Dict[str, Any]], Optional[MTFTrade]]:
    """Fill MARKET_NEXT_OPEN order at bar i Open with gap-chase guard & same-bar SL/TP."""
    # Never fill across a contract rollover
    if ct[i] != pending["contract"]:
        return None, None
    d_dir = pending["direction"]
    sl_p = pending["sl_price"]
    atr_sig = pending["atr_sig"]
    entry_open = float(o[i])
    c_base = base_cost_pts(entry_open)
    r_min = max(sl_atr_floor * atr_sig, 8.0 * c_base)
    r_max = sl_atr_cap * atr_sig

    if d_dir == 1:
        r_actual = entry_open - sl_p
        r_planned = pending["signal_close"] - sl_p
        gap_frac = (entry_open - pending["signal_close"]) / max(pending["tp_r"] * max(r_planned, 1.0), 1.0)
    else:
        r_actual = sl_p - entry_open
        r_planned = sl_p - pending["signal_close"]
        gap_frac = (pending["signal_close"] - entry_open) / max(pending["tp_r"] * max(r_planned, 1.0), 1.0)

    if not (r_min <= r_actual <= r_max and gap_frac <= gap_chase_max):
        return None, None

    tp_p = entry_open + d_dir * pending["tp_r"] * r_actual
    pos = {
        "direction": d_dir,
        "signal_dt": pending["signal_dt"],
        "entry_dt": str(dt_str[i]),
        "entry_td": str(td_str[i]),
        "entry_idx": i,
        "entry_price": entry_open,
        "sl_price": sl_p,
        "orig_sl": sl_p,
        "tp_price": tp_p,
        "risk_pts": r_actual,
        "max_hold": pending["max_hold"],
        "mfe_r": 0.0,
        "mae_r": 0.0,
        "be_active": False,
        "tag": pending.get("tag", ""),
    }

    # Same-bar SL first, then TP
    sl_hit = (d_dir == 1 and l[i] <= sl_p) or (d_dir == -1 and h[i] >= sl_p)
    tp_hit = (not sl_hit) and ((d_dir == 1 and h[i] >= tp_p) or (d_dir == -1 and l[i] <= tp_p))
    if sl_hit:
        return None, make_trade(strategy_name, tf, pos, i, sl_p, "SL_SAME_BAR", dt_str, td_str)
    if tp_hit:
        pos["mae_r"] = d_dir * ((l[i] if d_dir == 1 else h[i]) - entry_open) / r_actual
        return None, make_trade(strategy_name, tf, pos, i, tp_p, "TP_SAME_BAR", dt_str, td_str)

    # Update MFE/MAE on entry bar
    if d_dir == 1:
        pos["mfe_r"] = max(0.0, (h[i] - entry_open) / r_actual)
        pos["mae_r"] = min(0.0, (l[i] - entry_open) / r_actual)
    else:
        pos["mfe_r"] = max(0.0, (entry_open - l[i]) / r_actual)
        pos["mae_r"] = min(0.0, (entry_open - h[i]) / r_actual)

    if is_roll_bar:
        return None, make_trade(strategy_name, tf, pos, i, float(c[i]), "CONTRACT_ROLL", dt_str, td_str)
    if is_last_bar:
        return None, make_trade(strategy_name, tf, pos, i, float(c[i]), "END_OF_DATA", dt_str, td_str)
    if force_flatten_now:
        return None, make_trade(strategy_name, tf, pos, i, float(c[i]), "SESSION_FLATTEN", dt_str, td_str)

    return pos, None


# ---------------------------------------------------------------------------
# Strategy M1: WeeklyDaily_4H_RefinedSweep
# ---------------------------------------------------------------------------
def run_m1_4h(
    data: Dict[str, Any],
    name: str = "M1_4H_RefinedSweep",
    tp_r: float = 2.0,
    use_weekly_bias: bool = True,
    use_path_b_cisd: bool = True,
    max_hold: int = 18,
) -> Tuple[List[MTFTrade], Dict[str, int]]:
    df = data["df4h"]
    n = len(df)
    o = df["open"].values
    h = df["high"].values
    l = df["low"].values
    c = df["close"].values
    ct = df["contract"].values
    atr = df["atr14"].values
    w_bias = df["w_bias"].fillna(0).astype(int).values
    pwl, pwh = df["pwl"].values, df["pwh"].values
    pdl, pdh = df["pdl"].values, df["pdh"].values
    l20, h20 = df["low_20d"].values, df["high_20d"].values
    dt_str = df["dt_str"].values
    td_str = df["trade_date_str"].values

    sh_p, sh_k, sl_p, sl_k = compute_causal_swings_rollsafe(h, l, ct, left=2, right=2)
    last_sh: Optional[Tuple[float, bool]] = None  # (price, swept)
    last_sl: Optional[Tuple[float, bool]] = None

    bull_watch: Optional[Dict[str, Any]] = None
    bear_watch: Optional[Dict[str, Any]] = None

    pos: Optional[Dict[str, Any]] = None
    pending: Optional[Dict[str, Any]] = None
    trades: List[MTFTrade] = []
    sig_is = 0
    sig_oos = 0

    for i in range(n):
        is_last = i == n - 1
        is_roll = (not is_last) and (ct[i + 1] != ct[i])

        # Reset structural trackers on contract change
        if i > 0 and ct[i] != ct[i - 1]:
            last_sh = None
            last_sl = None
            bull_watch = None
            bear_watch = None
            pending = None

        # Phase 1: Manage Active Position
        if pos is not None:
            exited, ex_p, ex_r = step_position_bar(
                pos, i, o, h, l, c, is_roll, is_last, force_flatten_now=False
            )
            if exited:
                trades.append(make_trade(name, "4h", pos, i, ex_p, ex_r, dt_str, td_str))
                pos = None
        # Phase 2: Fill Pending Market Order
        elif pending is not None:
            pos, same_bar_tr = try_fill_market_next_open(
                pending, i, o, h, l, c, ct, dt_str, td_str,
                name, "4h", sl_atr_floor=0.50, sl_atr_cap=2.50,
                is_roll_bar=is_roll, is_last_bar=is_last, force_flatten_now=False,
            )
            pending = None
            if same_bar_tr is not None:
                trades.append(same_bar_tr)

        # Phase 3: Update Causal 4H Swings & Evaluate Signal at Bar i Close
        if sh_k[i] >= 0:
            last_sh = (float(sh_p[i]), False)
        if sl_k[i] >= 0:
            last_sl = (float(sl_p[i]), False)

        if i < 25 or is_roll or is_last or ct[i] != ct[i - 1] or np.isnan(pwl[i]) or np.isnan(l20[i]):
            continue

        ai = atr[i]
        if ai <= 0 or np.isnan(ai):
            continue
        rng = max(h[i] - l[i], 1e-9)

        # Track whether 4H swing gets swept
        sl_4h_val = last_sl[0] if (last_sl is not None and not last_sl[1]) else np.nan
        sh_4h_val = last_sh[0] if (last_sh is not None and not last_sh[1]) else np.nan

        new_sig: Optional[Dict[str, Any]] = None

        # Check Path B delayed CISD triggers first (armed on earlier bar)
        if use_path_b_cisd and bull_watch is not None:
            bw = bull_watch
            if i - bw["t_sw"] > 3 or c[i] < bw["p_prot"] - 1.0 * ai:
                bull_watch = None
            else:
                if l[i] < bw["p_prot"]:
                    bw["p_prot"] = float(l[i])
                if c[i] > bw["cisd_lvl"] and c[i] > bw["pool_lvl"]:
                    if (not use_weekly_bias) or (w_bias[i] == 1):
                        sl_val = bw["p_prot"] - 0.15 * ai
                        c_b = base_cost_pts(c[i])
                        if max(0.50 * ai, 8.0 * c_b) <= (c[i] - sl_val) <= 2.50 * ai:
                            new_sig = {
                                "direction": 1, "sl_price": sl_val, "tp_r": tp_r, "max_hold": max_hold,
                                "atr_sig": ai, "signal_close": float(c[i]), "signal_dt": str(dt_str[i]),
                                "contract": ct[i], "tag": "PathB_CISD_" + bw["pool_name"],
                            }
                    bull_watch = None

        if use_path_b_cisd and bear_watch is not None:
            brw = bear_watch
            if i - brw["t_sw"] > 3 or c[i] > brw["p_prot"] + 1.0 * ai:
                bear_watch = None
            else:
                if h[i] > brw["p_prot"]:
                    brw["p_prot"] = float(h[i])
                if c[i] < brw["cisd_lvl"] and c[i] < brw["pool_lvl"]:
                    if (not use_weekly_bias) or (w_bias[i] == -1):
                        sl_val = brw["p_prot"] + 0.15 * ai
                        c_b = base_cost_pts(c[i])
                        if max(0.50 * ai, 8.0 * c_b) <= (sl_val - c[i]) <= 2.50 * ai and new_sig is None:
                            new_sig = {
                                "direction": -1, "sl_price": sl_val, "tp_r": tp_r, "max_hold": max_hold,
                                "atr_sig": ai, "signal_close": float(c[i]), "signal_dt": str(dt_str[i]),
                                "contract": ct[i], "tag": "PathB_CISD_" + brw["pool_name"],
                            }
                    bear_watch = None

        # Evaluate Path A (Immediate Sweep & Reclaim) and Arm Path B (Delayed CISD)
        long_pools = [("PWL", pwl[i]), ("PDL", pdl[i]), ("20D_LOW", l20[i])]
        if not np.isnan(sl_4h_val):
            long_pools.append(("SL_4H", sl_4h_val))

        short_pools = [("PWH", pwh[i]), ("PDH", pdh[i]), ("20D_HIGH", h20[i])]
        if not np.isnan(sh_4h_val):
            short_pools.append(("SH_4H", sh_4h_val))

        # Long sweeps
        if (not use_weekly_bias) or (w_bias[i] == 1):
            for pname, plvl in long_pools:
                if np.isnan(plvl):
                    continue
                if c[i - 1] >= plvl and (plvl - 2.0 * ai) <= l[i] <= (plvl - 0.10 * ai):
                    if pname == "SL_4H" and last_sl is not None:
                        last_sl = (last_sl[0], True)
                    if c[i] > plvl and (c[i] - l[i]) / rng >= 0.40:
                        if new_sig is None:
                            sl_val = float(l[i] - 0.15 * ai)
                            c_b = base_cost_pts(c[i])
                            if max(0.50 * ai, 8.0 * c_b) <= (c[i] - sl_val) <= 2.50 * ai:
                                new_sig = {
                                    "direction": 1, "sl_price": sl_val, "tp_r": tp_r, "max_hold": max_hold,
                                    "atr_sig": ai, "signal_close": float(c[i]), "signal_dt": str(dt_str[i]),
                                    "contract": ct[i], "tag": "PathA_" + pname,
                                }
                        break
                    elif use_path_b_cisd and c[i] <= plvl:
                        bull_watch = {
                            "t_sw": i, "p_prot": float(l[i]), "pool_lvl": float(plvl), "pool_name": pname,
                            "cisd_lvl": calc_cisd_level(o, h, l, c, ct, i, 1, max_run=4),
                        }
                        break

        # Short sweeps
        if (not use_weekly_bias) or (w_bias[i] == -1):
            for pname, plvl in short_pools:
                if np.isnan(plvl):
                    continue
                if c[i - 1] <= plvl and (plvl + 0.10 * ai) <= h[i] <= (plvl + 2.0 * ai):
                    if pname == "SH_4H" and last_sh is not None:
                        last_sh = (last_sh[0], True)
                    if c[i] < plvl and (h[i] - c[i]) / rng >= 0.40:
                        if new_sig is None:
                            sl_val = float(h[i] + 0.15 * ai)
                            c_b = base_cost_pts(c[i])
                            if max(0.50 * ai, 8.0 * c_b) <= (sl_val - c[i]) <= 2.50 * ai:
                                new_sig = {
                                    "direction": -1, "sl_price": sl_val, "tp_r": tp_r, "max_hold": max_hold,
                                    "atr_sig": ai, "signal_close": float(c[i]), "signal_dt": str(dt_str[i]),
                                    "contract": ct[i], "tag": "PathA_" + pname,
                                }
                        break
                    elif use_path_b_cisd and c[i] >= plvl:
                        bear_watch = {
                            "t_sw": i, "p_prot": float(h[i]), "pool_lvl": float(plvl), "pool_name": pname,
                            "cisd_lvl": calc_cisd_level(o, h, l, c, ct, i, -1, max_run=4),
                        }
                        break

        # Mark 4H swings swept even if direction filtered out
        if last_sl is not None and not last_sl[1] and l[i] < last_sl[0]:
            last_sl = (last_sl[0], True)
        if last_sh is not None and not last_sh[1] and h[i] > last_sh[0]:
            last_sh = (last_sh[0], True)

        if pos is None and pending is None and new_sig is not None:
            pending = new_sig
            if td_str[i] <= IS_END:
                sig_is += 1
            else:
                sig_oos += 1

    return trades, {"signals_is": sig_is, "signals_oos": sig_oos}


# ---------------------------------------------------------------------------
# Strategy M2: ICT_2022_MSS_FVG (15m AND 1H variants)
# ---------------------------------------------------------------------------
def run_m2_ict2022(
    data: Dict[str, Any],
    tf: str = "15m",
    name: str = "M2_ICT2022_15m_MSS_FVG",
    tp_r: float = 2.5,
    entry_mode: str = "edge",  # "edge" or "ce"
    use_weekly_bias: bool = True,
    flatten_overnight: bool = True,
    flatten_midday: bool = False,
) -> Tuple[List[MTFTrade], Dict[str, int]]:
    df = data["df15m"] if tf == "15m" else data["df1h"]
    sess_lvls = data["sess_15m"] if tf == "15m" else data["sess_1h"]
    h4 = data["h4_struct"]
    h1 = data["h1_struct"]
    map_4h = data["map_15m_to_4h"] if tf == "15m" else data["map_1h_to_4h"]
    map_1h = data["map_15m_to_1h"] if tf == "15m" else None

    n = len(df)
    o = df["open"].values
    h = df["high"].values
    l = df["low"].values
    c = df["close"].values
    ct = df["contract"].values
    atr = df["atr14"].values
    hhmm = df["hhmm"].values
    w_bias = df["w_bias"].fillna(0).astype(int).values
    pwl, pwh = df["pwl"].values, df["pwh"].values
    pdl, pdh = df["pdl"].values, df["pdh"].values
    nsl, nsh = sess_lvls["nsl"], sess_lvls["nsh"]
    dsl, dsh = sess_lvls["dsl"], sess_lvls["dsh"]
    dt_str = df["dt_str"].values
    td_str = df["trade_date_str"].values

    sw_sh_p, sw_sh_k, sw_sl_p, sw_sl_k = compute_causal_swings_rollsafe(h, l, ct, left=2, right=2)

    # Precompute active session mask and flatten bar mask
    if tf == "15m":
        active_win = ((hhmm >= 845) & (hhmm <= 1300)) | (hhmm >= 2000) | (hhmm <= 45)
        flatten_mask = (hhmm == 445) | ((hhmm == 1315) if flatten_midday else False)
        cancel_lim_mask = (hhmm == 430) | (hhmm == 445) | ((hhmm == 1315) if flatten_midday else False)
        mss_window = 8
        max_wait = 12
        max_hold = 24
    else:
        active_win = ((hhmm >= 845) & (hhmm <= 1145)) | (hhmm >= 2000) | (hhmm == 0)
        flatten_mask = (hhmm == 400) | ((hhmm == 1245) if flatten_midday else False)
        cancel_lim_mask = (hhmm == 400) | ((hhmm == 1245) if flatten_midday else False)
        mss_window = 8
        max_wait = 8
        max_hold = 18

    if not flatten_overnight:
        flatten_mask = np.zeros(n, dtype=bool)
        cancel_lim_mask = np.zeros(n, dtype=bool)

    h4_sh, h4_sh_id = h4["last_sh"], h4["last_sh_id"]
    h4_sl, h4_sl_id = h4["last_sl"], h4["last_sl_id"]
    h1_sh, h1_sh_id = h1["last_sh"], h1["last_sh_id"]
    h1_sl, h1_sl_id = h1["last_sl"], h1["last_sl_id"]

    swept_h4_sh: set = set()
    swept_h4_sl: set = set()
    swept_h1_sh: set = set()
    swept_h1_sl: set = set()

    last_ltf_sh: Optional[Tuple[int, float]] = None
    last_ltf_sl: Optional[Tuple[int, float]] = None

    bull_sweep: Optional[Dict[str, Any]] = None
    bear_sweep: Optional[Dict[str, Any]] = None

    pos: Optional[Dict[str, Any]] = None
    pending: Optional[Dict[str, Any]] = None
    trades: List[MTFTrade] = []
    sig_is = 0
    sig_oos = 0

    for i in range(n):
        is_last = i == n - 1
        is_roll = (not is_last) and (ct[i + 1] != ct[i])
        flat_now = bool(flatten_mask[i])

        if i > 0 and ct[i] != ct[i - 1]:
            last_ltf_sh = None
            last_ltf_sl = None
            bull_sweep = None
            bear_sweep = None
            pending = None

        # Phase 1: Manage Active Position
        if pos is not None:
            exited, ex_p, ex_r = step_position_bar(
                pos, i, o, h, l, c, is_roll, is_last, force_flatten_now=flat_now
            )
            if exited:
                trades.append(make_trade(name, tf, pos, i, ex_p, ex_r, dt_str, td_str))
                pos = None

        # Phase 2: Process Pending Limit Order
        elif pending is not None:
            wait_bars = i - pending["signal_idx"]
            if (
                wait_bars > pending["max_wait"]
                or ct[i] != pending["contract"]
                or bool(cancel_lim_mask[i])
            ):
                pending = None
            else:
                d_dir = pending["direction"]
                lim = pending["limit_price"]
                sl_p = pending["sl_price"]
                sw_ext = pending["sweep_extreme"]
                atr_sig = pending["atr_sig"]
                filled = False
                fill_p = np.nan

                if d_dir == 1:
                    if o[i] <= sl_p:
                        pending = None
                    elif l[i] <= lim:
                        fill_p = float(min(o[i], lim))
                        r_act = fill_p - sl_p
                        c_b = base_cost_pts(fill_p)
                        if max(0.80 * atr_sig, 8.0 * c_b) <= r_act <= 4.00 * atr_sig:
                            filled = True
                        else:
                            pending = None
                    else:
                        # Invalidation or missed move >= 1.5R
                        r_plan = max(lim - sl_p, 1.0)
                        if c[i] < sw_ext or h[i] >= lim + 1.5 * r_plan:
                            pending = None
                else:
                    if o[i] >= sl_p:
                        pending = None
                    elif h[i] >= lim:
                        fill_p = float(max(o[i], lim))
                        r_act = sl_p - fill_p
                        c_b = base_cost_pts(fill_p)
                        if max(0.80 * atr_sig, 8.0 * c_b) <= r_act <= 4.00 * atr_sig:
                            filled = True
                        else:
                            pending = None
                    else:
                        r_plan = max(sl_p - lim, 1.0)
                        if c[i] > sw_ext or l[i] <= lim - 1.5 * r_plan:
                            pending = None

                if filled:
                    r_act = abs(fill_p - sl_p)
                    tp_p = fill_p + d_dir * tp_r * r_act
                    pos = {
                        "direction": d_dir,
                        "signal_dt": pending["signal_dt"],
                        "entry_dt": str(dt_str[i]),
                        "entry_td": str(td_str[i]),
                        "entry_idx": i,
                        "entry_price": fill_p,
                        "sl_price": sl_p,
                        "orig_sl": sl_p,
                        "tp_price": tp_p,
                        "risk_pts": r_act,
                        "max_hold": max_hold,
                        "mfe_r": 0.0,
                        "mae_r": 0.0,
                        "be_active": False,
                        "tag": pending["tag"],
                    }
                    pending = None
                    # Conservative same-bar SL check on limit fill bar (no TP_SAME_BAR assumed)
                    sl_same = (d_dir == 1 and l[i] <= sl_p) or (d_dir == -1 and h[i] >= sl_p)
                    if sl_same:
                        trades.append(make_trade(name, tf, pos, i, sl_p, "SL_SAME_BAR", dt_str, td_str))
                        pos = None
                    elif is_roll:
                        trades.append(make_trade(name, tf, pos, i, float(c[i]), "CONTRACT_ROLL", dt_str, td_str))
                        pos = None
                    elif is_last:
                        trades.append(make_trade(name, tf, pos, i, float(c[i]), "END_OF_DATA", dt_str, td_str))
                        pos = None
                    elif flat_now:
                        trades.append(make_trade(name, tf, pos, i, float(c[i]), "SESSION_FLATTEN", dt_str, td_str))
                        pos = None
                    else:
                        cur_r = d_dir * (c[i] - fill_p) / r_act
                        pos["mfe_r"] = max(0.0, cur_r)
                        pos["mae_r"] = min(0.0, cur_r)

        # Phase 3: Update Swings & 4-Stage ICT 2022 State Machine
        if sw_sh_k[i] >= 0:
            last_ltf_sh = (int(sw_sh_k[i]), float(sw_sh_p[i]))
        if sw_sl_k[i] >= 0:
            last_ltf_sl = (int(sw_sl_k[i]), float(sw_sl_p[i]))

        if i < 25 or is_roll or is_last or ct[i] != ct[i - 1] or np.isnan(pwl[i]):
            continue
        ai = atr[i]
        if ai <= 0 or np.isnan(ai):
            continue

        # Stage 1: HTF Liquidity Sweep detection
        j4 = map_4h[i]
        j1 = map_1h[i] if map_1h is not None else -1

        ssl_pools = [pwl[i], pdl[i], nsl[i], dsl[i]]
        bsl_pools = [pwh[i], pdh[i], nsh[i], dsh[i]]

        h4_sl_id_cur = int(h4_sl_id[j4]) if j4 >= 0 else -1
        h4_sh_id_cur = int(h4_sh_id[j4]) if j4 >= 0 else -1
        if j4 >= 0 and h4_sl_id_cur >= 0 and h4_sl_id_cur not in swept_h4_sl:
            ssl_pools.append(h4_sl[j4])
        if j4 >= 0 and h4_sh_id_cur >= 0 and h4_sh_id_cur not in swept_h4_sh:
            bsl_pools.append(h4_sh[j4])

        h1_sl_id_cur = int(h1_sl_id[j1]) if j1 >= 0 else -1
        h1_sh_id_cur = int(h1_sh_id[j1]) if j1 >= 0 else -1
        if j1 >= 0 and h1_sl_id_cur >= 0 and h1_sl_id_cur not in swept_h1_sl:
            ssl_pools.append(h1_sl[j1])
        if j1 >= 0 and h1_sh_id_cur >= 0 and h1_sh_id_cur not in swept_h1_sh:
            bsl_pools.append(h1_sh[j1])

        # Check SSL sweep
        swept_ssl = False
        for pl in ssl_pools:
            if not np.isnan(pl) and c[i - 1] >= pl and l[i] <= pl - 0.15 * ai:
                swept_ssl = True
                break
        if j4 >= 0 and h4_sl_id_cur >= 0 and l[i] < h4_sl[j4]:
            swept_h4_sl.add(h4_sl_id_cur)
        if j1 >= 0 and h1_sl_id_cur >= 0 and l[i] < h1_sl[j1]:
            swept_h1_sl.add(h1_sl_id_cur)

        if swept_ssl and last_ltf_sh is not None:
            bull_sweep = {
                "t_sw": i,
                "sweep_extreme": float(l[i]),
                "mss_lvl": last_ltf_sh[1],
            }
        elif bull_sweep is not None:
            if i - bull_sweep["t_sw"] > mss_window:
                bull_sweep = None
            else:
                if l[i] < bull_sweep["sweep_extreme"]:
                    bull_sweep["sweep_extreme"] = float(l[i])

        # Check BSL sweep
        swept_bsl = False
        for ph in bsl_pools:
            if not np.isnan(ph) and c[i - 1] <= ph and h[i] >= ph + 0.15 * ai:
                swept_bsl = True
                break
        if j4 >= 0 and h4_sh_id_cur >= 0 and h[i] > h4_sh[j4]:
            swept_h4_sh.add(h4_sh_id_cur)
        if j1 >= 0 and h1_sh_id_cur >= 0 and h[i] > h1_sh[j1]:
            swept_h1_sh.add(h1_sh_id_cur)

        if swept_bsl and last_ltf_sl is not None:
            bear_sweep = {
                "t_sw": i,
                "sweep_extreme": float(h[i]),
                "mss_lvl": last_ltf_sl[1],
            }
        elif bear_sweep is not None:
            if i - bear_sweep["t_sw"] > mss_window:
                bear_sweep = None
            else:
                if h[i] > bear_sweep["sweep_extreme"]:
                    bear_sweep["sweep_extreme"] = float(h[i])

        if pos is not None or pending is not None or not bool(active_win[i]):
            continue

        # Stage 2: Displacement + MSS + FVG
        # Bullish MSS
        if bull_sweep is not None and i > bull_sweep["t_sw"] and ((not use_weekly_bias) or w_bias[i] == 1):
            if c[i] > bull_sweep["mss_lvl"]:
                fvg_zone = None
                for k in (i, i - 1):
                    if k >= 2 and ct[k] == ct[k - 2]:
                        if (
                            l[k] > h[k - 2]
                            and c[k - 1] > o[k - 1]
                            and (c[k - 1] - o[k - 1]) >= 0.75 * atr[k]
                            and (l[k] - h[k - 2]) >= 0.20 * atr[k]
                        ):
                            fvg_zone = (float(h[k - 2]), float(l[k]))
                            break
                if fvg_zone is not None:
                    f_bot, f_top = fvg_zone
                    f_ce = 0.5 * (f_bot + f_top)
                    leg_lo = bull_sweep["sweep_extreme"]
                    leg_hi = max(float(h[i]), f_top)
                    if f_ce <= leg_lo + 0.50 * max(leg_hi - leg_lo, 1e-9):
                        lim_p = f_top if entry_mode == "edge" else f_ce
                        sl_val = leg_lo - 0.20 * ai
                        c_b = base_cost_pts(lim_p)
                        r_plan = lim_p - sl_val
                        if c[i] >= lim_p and max(0.80 * ai, 8.0 * c_b) <= r_plan <= 4.00 * ai:
                            pending = {
                                "direction": 1, "signal_idx": i, "signal_dt": str(dt_str[i]),
                                "limit_price": lim_p, "sl_price": sl_val, "sweep_extreme": leg_lo,
                                "atr_sig": ai, "max_wait": max_wait, "contract": ct[i],
                                "tag": "ICT2022_LONG",
                            }
                            if td_str[i] <= IS_END:
                                sig_is += 1
                            else:
                                sig_oos += 1
                            bull_sweep = None

        # Bearish MSS
        if pending is None and bear_sweep is not None and i > bear_sweep["t_sw"] and ((not use_weekly_bias) or w_bias[i] == -1):
            if c[i] < bear_sweep["mss_lvl"]:
                fvg_zone = None
                for k in (i, i - 1):
                    if k >= 2 and ct[k] == ct[k - 2]:
                        if (
                            h[k] < l[k - 2]
                            and c[k - 1] < o[k - 1]
                            and (o[k - 1] - c[k - 1]) >= 0.75 * atr[k]
                            and (l[k - 2] - h[k]) >= 0.20 * atr[k]
                        ):
                            fvg_zone = (float(h[k]), float(l[k - 2]))
                            break
                if fvg_zone is not None:
                    f_bot, f_top = fvg_zone
                    f_ce = 0.5 * (f_bot + f_top)
                    leg_hi = bear_sweep["sweep_extreme"]
                    leg_lo = min(float(l[i]), f_bot)
                    if f_ce >= leg_lo + 0.50 * max(leg_hi - leg_lo, 1e-9):
                        lim_p = f_bot if entry_mode == "edge" else f_ce
                        sl_val = leg_hi + 0.20 * ai
                        c_b = base_cost_pts(lim_p)
                        r_plan = sl_val - lim_p
                        if c[i] <= lim_p and max(0.80 * ai, 8.0 * c_b) <= r_plan <= 4.00 * ai:
                            pending = {
                                "direction": -1, "signal_idx": i, "signal_dt": str(dt_str[i]),
                                "limit_price": lim_p, "sl_price": sl_val, "sweep_extreme": leg_hi,
                                "atr_sig": ai, "max_hold": max_hold, "max_wait": max_wait,
                                "contract": ct[i], "tag": "ICT2022_SHORT",
                            }
                            if td_str[i] <= IS_END:
                                sig_is += 1
                            else:
                                sig_oos += 1
                            bear_sweep = None

    return trades, {"signals_is": sig_is, "signals_oos": sig_oos}


# ---------------------------------------------------------------------------
# Strategy M3: LunTrading_4H_1H_POI_15m_CISD_IFVG (15m AND 1H variants)
# ---------------------------------------------------------------------------
def run_m3_luntrading(
    data: Dict[str, Any],
    tf: str = "15m",
    name: str = "M3_LunTrading_4H1H_15m_CISD",
    tp_r: float = 2.5,
    use_weekly_bias: bool = True,
    use_lun_mgmt: bool = False,
    use_compression: bool = False,
    flatten_overnight: bool = True,
) -> Tuple[List[MTFTrade], Dict[str, int]]:
    df = data["df15m"] if tf == "15m" else data["df1h"]
    h4 = data["h4_struct"]
    h1 = data["h1_struct"]
    map_4h = data["map_15m_to_4h"] if tf == "15m" else data["map_1h_to_4h"]
    map_1h = data["map_15m_to_1h"] if tf == "15m" else np.arange(len(df), dtype=int)

    n = len(df)
    o = df["open"].values
    h = df["high"].values
    l = df["low"].values
    c = df["close"].values
    ct = df["contract"].values
    atr = df["atr14"].values
    hhmm = df["hhmm"].values
    w_bias = df["w_bias"].fillna(0).astype(int).values
    pdl, pdh = df["pdl"].values, df["pdh"].values
    dt_str = df["dt_str"].values
    td_str = df["trade_date_str"].values

    sh_p, sh_k, sl_p, sl_k = compute_causal_swings_rollsafe(h, l, ct, left=2, right=2)

    if tf == "15m":
        active_win = ((hhmm >= 845) & (hhmm <= 1300)) | (hhmm >= 2000) | (hhmm <= 45)
        flatten_mask = (hhmm == 445)
        max_hold = 24
        stall_bars = 12
    else:
        active_win = ((hhmm >= 845) & (hhmm <= 1145)) | (hhmm >= 2000) | (hhmm == 0)
        flatten_mask = (hhmm == 400)
        max_hold = 18
        stall_bars = 8

    if not flatten_overnight:
        flatten_mask = np.zeros(n, dtype=bool)

    # Precompute rolling 6-bar low/high (strictly prior bars [i-6..i-1]) and 4-bar range mean
    roll6_low = pd.Series(l).shift(1).rolling(6, min_periods=6).min().values
    roll6_high = pd.Series(h).shift(1).rolling(6, min_periods=6).max().values
    bar_rng = h - l
    roll4_rng = pd.Series(bar_rng).shift(1).rolling(4, min_periods=4).mean().values

    h1_ema50 = h1["ema50"]
    h1_slope = h1["ema50_slope3"]
    h1_atr = h1["atr14"]
    h1_close = h1["close"]
    h1_bz = h1["bull_zones"]
    h1_sz = h1["bear_zones"]

    h4_rl = h4["rng_low"]
    h4_rh = h4["rng_high"]
    h4_bz = h4["bull_zones"]
    h4_sz = h4["bear_zones"]

    last_ltf_sh: Optional[float] = None
    last_ltf_sl: Optional[float] = None

    # Track recent opposing 15m/1H FVGs for IFVG polarity flip (<= 12 bars old)
    recent_bear_fvgs: List[Tuple[int, float, float]] = []  # (bar_idx, bot, top)
    recent_bull_fvgs: List[Tuple[int, float, float]] = []

    # Track recent HTF POI touch flags (within last 4 bars)
    last_bull_poi_bar = -999
    last_bull_4h_poi_bar = -999
    last_bear_poi_bar = -999
    last_bear_4h_poi_bar = -999

    bull_sw: Optional[Dict[str, Any]] = None
    bear_sw: Optional[Dict[str, Any]] = None

    pos: Optional[Dict[str, Any]] = None
    pending: Optional[Dict[str, Any]] = None
    trades: List[MTFTrade] = []
    sig_is = 0
    sig_oos = 0

    for i in range(n):
        is_last = i == n - 1
        is_roll = (not is_last) and (ct[i + 1] != ct[i])
        flat_now = bool(flatten_mask[i])

        if i > 0 and ct[i] != ct[i - 1]:
            last_ltf_sh = None
            last_ltf_sl = None
            recent_bear_fvgs = []
            recent_bull_fvgs = []
            bull_sw = None
            bear_sw = None
            pending = None

        # Phase 1: Manage Active Position
        if pos is not None:
            exited, ex_p, ex_r = step_position_bar(
                pos, i, o, h, l, c, is_roll, is_last,
                force_flatten_now=flat_now,
                use_lun_mgmt=use_lun_mgmt, be_trigger_r=1.2,
                stall_bars=stall_bars, stall_mfe_r=0.75,
            )
            if exited:
                trades.append(make_trade(name, tf, pos, i, ex_p, ex_r, dt_str, td_str))
                pos = None
        # Phase 2: Fill Pending Market Order
        elif pending is not None:
            pos, same_bar_tr = try_fill_market_next_open(
                pending, i, o, h, l, c, ct, dt_str, td_str,
                name, tf, sl_atr_floor=0.75, sl_atr_cap=3.50,
                is_roll_bar=is_roll, is_last_bar=is_last, force_flatten_now=flat_now,
            )
            pending = None
            if same_bar_tr is not None:
                trades.append(same_bar_tr)

        # Phase 3: Update Swings, Local FVGs, POI Touches & Trigger Logic
        if sh_k[i] >= 0:
            last_ltf_sh = float(sh_p[i])
        if sl_k[i] >= 0:
            last_ltf_sl = float(sl_p[i])

        if i >= 2 and ct[i] == ct[i - 2] and atr[i] > 0:
            if h[i] < l[i - 2] and c[i - 1] < o[i - 1] and (l[i - 2] - h[i]) >= 0.15 * atr[i]:
                recent_bear_fvgs.append((i, float(h[i]), float(l[i - 2])))
            if l[i] > h[i - 2] and c[i - 1] > o[i - 1] and (l[i] - h[i - 2]) >= 0.15 * atr[i]:
                recent_bull_fvgs.append((i, float(h[i - 2]), float(l[i])))
        # Prune old FVGs (> 12 bars old)
        if recent_bear_fvgs:
            recent_bear_fvgs = [z for z in recent_bear_fvgs if i - z[0] <= 12]
        if recent_bull_fvgs:
            recent_bull_fvgs = [z for z in recent_bull_fvgs if i - z[0] <= 12]

        j4 = map_4h[i]
        j1 = map_1h[i]
        if i < 55 or j4 < 0 or j1 < 50 or is_roll or is_last or ct[i] != ct[i - 1]:
            continue
        ai = atr[i]
        if ai <= 0 or np.isnan(ai) or np.isnan(roll6_low[i]):
            continue

        # Check HTF POI touches on bar i
        ema50_val = h1_ema50[j1]
        h1_a = h1_atr[j1]
        # Bullish POI touch
        b_4h_touch = any(l[i] <= z_top and h[i] >= z_bot for (z_bot, z_top) in h4_bz[j4])
        b_1h_touch = (tf == "15m") and any(l[i] <= z_top and h[i] >= z_bot for (z_bot, z_top) in h1_bz[j1])
        b_pdl_touch = (not np.isnan(pdl[i])) and (l[i] <= pdl[i] + 0.25 * ai and h[i] >= pdl[i] - 0.50 * ai)
        b_ema_touch = (l[i] <= ema50_val + 0.35 * h1_a and h[i] >= ema50_val - 0.35 * h1_a)
        if b_4h_touch:
            last_bull_4h_poi_bar = i
            last_bull_poi_bar = i
        elif b_1h_touch or b_pdl_touch or b_ema_touch:
            last_bull_poi_bar = i

        # Bearish POI touch
        s_4h_touch = any(h[i] >= z_bot and l[i] <= z_top for (z_bot, z_top) in h4_sz[j4])
        s_1h_touch = (tf == "15m") and any(h[i] >= z_bot and l[i] <= z_top for (z_bot, z_top) in h1_sz[j1])
        s_pdh_touch = (not np.isnan(pdh[i])) and (h[i] >= pdh[i] - 0.25 * ai and l[i] <= pdh[i] + 0.50 * ai)
        s_ema_touch = b_ema_touch
        if s_4h_touch:
            last_bear_4h_poi_bar = i
            last_bear_poi_bar = i
        elif s_1h_touch or s_pdh_touch or s_ema_touch:
            last_bear_poi_bar = i

        # Track Local Sweeps (prior 6-bar extreme or local swing)
        sw_bull_now = (l[i] < roll6_low[i]) or (last_ltf_sl is not None and l[i] < last_ltf_sl)
        sw_bear_now = (h[i] > roll6_high[i]) or (last_ltf_sh is not None and h[i] > last_ltf_sh)

        if sw_bull_now:
            bull_sw = {
                "t_sw": i, "p_prot": float(l[i]),
                "cisd_lvl": calc_cisd_level(o, h, l, c, ct, i, 1, max_run=5),
            }
        elif bull_sw is not None:
            if i - bull_sw["t_sw"] > 6:
                bull_sw = None
            elif l[i] < bull_sw["p_prot"]:
                bull_sw["p_prot"] = float(l[i])

        if sw_bear_now:
            bear_sw = {
                "t_sw": i, "p_prot": float(h[i]),
                "cisd_lvl": calc_cisd_level(o, h, l, c, ct, i, -1, max_run=5),
            }
        elif bear_sw is not None:
            if i - bear_sw["t_sw"] > 6:
                bear_sw = None
            elif h[i] > bear_sw["p_prot"]:
                bear_sw["p_prot"] = float(h[i])

        if pos is not None or pending is not None or not bool(active_win[i]):
            continue

        # Optional LunTrading compression filter
        if use_compression and (np.isnan(roll4_rng[i]) or roll4_rng[i] > 0.90 * ai):
            continue

        # 4H dealing range position (anti-mid-range-chop)
        r4_den = max(h4_rh[j4] - h4_rl[j4], 1e-9)
        pos_4h = (c[i] - h4_rl[j4]) / r4_den
        mid_chop = (0.35 < pos_4h < 0.65)

        rng_i = max(h[i] - l[i], 1e-9)
        body_i = abs(c[i] - o[i])

        # --- LONG CHECK ---
        if bull_sw is not None and (i - last_bull_poi_bar <= 4):
            w_ok = (not use_weekly_bias) or (w_bias[i] == 1)
            mom_ok = (h1_close[j1] >= ema50_val - 0.50 * h1_a) and (h1_slope[j1] >= 0.0)
            chop_ok = (not mid_chop) or (i - last_bull_4h_poi_bar <= 4)
            if w_ok and mom_ok and chop_ok:
                cisd_trig = (
                    c[i] > bull_sw["cisd_lvl"]
                    and c[i] > o[i]
                    and (c[i] - o[i]) / rng_i >= 0.50
                    and body_i >= 0.50 * ai
                )
                ifvg_trig = (
                    c[i] > o[i]
                    and any(z[0] < i and c[i] > z[2] for z in recent_bear_fvgs)
                )
                if cisd_trig or ifvg_trig:
                    sl_val = bull_sw["p_prot"] - 0.15 * ai
                    c_b = base_cost_pts(c[i])
                    r_plan = c[i] - sl_val
                    if max(0.75 * ai, 8.0 * c_b) <= r_plan <= 3.50 * ai:
                        pending = {
                            "direction": 1, "sl_price": sl_val, "tp_r": tp_r, "max_hold": max_hold,
                            "atr_sig": ai, "signal_close": float(c[i]), "signal_dt": str(dt_str[i]),
                            "contract": ct[i], "tag": "CISD" if cisd_trig else "IFVG",
                        }
                        if td_str[i] <= IS_END:
                            sig_is += 1
                        else:
                            sig_oos += 1
                        bull_sw = None

        # --- SHORT CHECK ---
        if pending is None and bear_sw is not None and (i - last_bear_poi_bar <= 4):
            w_ok = (not use_weekly_bias) or (w_bias[i] == -1)
            mom_ok = (h1_close[j1] <= ema50_val + 0.50 * h1_a) and (h1_slope[j1] <= 0.0)
            chop_ok = (not mid_chop) or (i - last_bear_4h_poi_bar <= 4)
            if w_ok and mom_ok and chop_ok:
                cisd_trig = (
                    c[i] < bear_sw["cisd_lvl"]
                    and c[i] < o[i]
                    and (o[i] - c[i]) / rng_i >= 0.50
                    and body_i >= 0.50 * ai
                )
                ifvg_trig = (
                    c[i] < o[i]
                    and any(z[0] < i and c[i] < z[1] for z in recent_bull_fvgs)
                )
                if cisd_trig or ifvg_trig:
                    sl_val = bear_sw["p_prot"] + 0.15 * ai
                    c_b = base_cost_pts(c[i])
                    r_plan = sl_val - c[i]
                    if max(0.75 * ai, 8.0 * c_b) <= r_plan <= 3.50 * ai:
                        pending = {
                            "direction": -1, "sl_price": sl_val, "tp_r": tp_r, "max_hold": max_hold,
                            "atr_sig": ai, "signal_close": float(c[i]), "signal_dt": str(dt_str[i]),
                            "contract": ct[i], "tag": "CISD" if cisd_trig else "IFVG",
                        }
                        if td_str[i] <= IS_END:
                            sig_is += 1
                        else:
                            sig_oos += 1
                        bear_sw = None

    return trades, {"signals_is": sig_is, "signals_oos": sig_oos}


# ---------------------------------------------------------------------------
# Strategy M4: ICT_PO3_Session_Sweep_15m (Day Window A / NY Window B / Both)
# ---------------------------------------------------------------------------
def run_m4_po3(
    data: Dict[str, Any],
    name: str = "M4_ICT_PO3_Session_15m",
    mode: str = "both",  # "day", "ny", "both"
    tp_r: float = 2.0,
    use_weekly_bias: bool = True,
) -> Tuple[List[MTFTrade], Dict[str, int]]:
    df = data["df15m"]
    sess_lvls = data["sess_15m"]
    h1 = data["h1_struct"]
    map_1h = data["map_15m_to_1h"]

    n = len(df)
    o = df["open"].values
    h = df["high"].values
    l = df["low"].values
    c = df["close"].values
    ct = df["contract"].values
    atr = df["atr14"].values
    hhmm = df["hhmm"].values
    sess = df["session"].values
    w_bias = df["w_bias"].fillna(0).astype(int).values
    pdl, pdh = df["pdl"].values, df["pdh"].values
    nsl, nsh = sess_lvls["nsl"], sess_lvls["nsh"]
    dsl, dsh = sess_lvls["dsl"], sess_lvls["dsh"]
    enl, enh = sess_lvls["enl"], sess_lvls["enh"]
    o_day, o_us = sess_lvls["o_day"], sess_lvls["o_us"]
    h1_atr = h1["atr14"]
    dt_str = df["dt_str"].values
    td_str = df["trade_date_str"].values

    day_traded_dates: set = set()
    ny_traded_dates: set = set()

    # Window watch states (reset per session)
    judas_watch: Optional[Dict[str, Any]] = None  # {window, td, dir, t_sw, extreme, pool_lvl, cisd_lvl}

    pos: Optional[Dict[str, Any]] = None
    pending: Optional[Dict[str, Any]] = None
    trades: List[MTFTrade] = []
    sig_is = 0
    sig_oos = 0

    for i in range(n):
        is_last = i == n - 1
        is_roll = (not is_last) and (ct[i + 1] != ct[i])
        hi = int(hhmm[i])
        d_str = str(td_str[i])

        if i > 0 and ct[i] != ct[i - 1]:
            judas_watch = None
            pending = None

        # Flatten condition depends on which window opened the trade
        flat_now = False
        if pos is not None:
            if pos["tag"] == "DAY_PO3" and (hi == 1315 or sess[i] == "night"):
                flat_now = True
            elif pos["tag"] == "NY_PO3" and (hi == 115 or (130 <= hi < 2000)):
                flat_now = True

        # Phase 1: Manage Active Position
        if pos is not None:
            exited, ex_p, ex_r = step_position_bar(
                pos, i, o, h, l, c, is_roll, is_last, force_flatten_now=flat_now
            )
            if exited:
                trades.append(make_trade(name, "15m", pos, i, ex_p, ex_r, dt_str, td_str))
                pos = None

        # Phase 2: Fill Pending Order
        elif pending is not None:
            p_flat = (pending["tag"] == "DAY_PO3" and hi >= 1315) or (
                pending["tag"] == "NY_PO3" and (hi == 115 or (130 <= hi < 2000))
            )
            pos, same_bar_tr = try_fill_market_next_open(
                pending, i, o, h, l, c, ct, dt_str, td_str,
                name, "15m", sl_atr_floor=0.75, sl_atr_cap=3.50,
                is_roll_bar=is_roll, is_last_bar=is_last, force_flatten_now=p_flat,
            )
            pending = None
            if same_bar_tr is not None:
                trades.append(same_bar_tr)

        if i < 25 or is_roll or is_last or ct[i] != ct[i - 1]:
            continue
        ai = atr[i]
        j1 = map_1h[i]
        if ai <= 0 or np.isnan(ai) or j1 < 0:
            continue
        rng_i = max(h[i] - l[i], 1e-9)

        # Expire watch if date/window changed
        if judas_watch is not None:
            if judas_watch["td"] != d_str or (i - judas_watch["t_sw"] > 4):
                judas_watch = None
            elif judas_watch["window"] == "DAY_PO3" and not (845 <= hi <= 1100):
                judas_watch = None
            elif judas_watch["window"] == "NY_PO3" and not (hi >= 2000 or hi <= 15):
                judas_watch = None

        # Helper to process a window
        def eval_window(
            win_tag: str, in_manip: bool, in_confirm: bool,
            anchor_o: float, ssl_lvl: float, bsl_lvl: float, traded_set: set
        ) -> Optional[Dict[str, Any]]:
            nonlocal judas_watch
            if d_str in traded_set or np.isnan(anchor_o):
                return None

            # Check existing watch for delayed CISD confirmation
            if judas_watch is not None and judas_watch["window"] == win_tag and in_confirm:
                jw = judas_watch
                if jw["dir"] == 1:
                    if l[i] < jw["extreme"]:
                        jw["extreme"] = float(l[i])
                    if c[i] > jw["pool_lvl"] and c[i] > jw["cisd_lvl"]:
                        sl_val = jw["extreme"] - 0.15 * ai
                        c_b = base_cost_pts(c[i])
                        if max(0.75 * ai, 8.0 * c_b) <= (c[i] - sl_val) <= 3.50 * ai:
                            traded_set.add(d_str)
                            judas_watch = None
                            return {
                                "direction": 1, "sl_price": sl_val, "tp_r": tp_r, "max_hold": 24,
                                "atr_sig": ai, "signal_close": float(c[i]), "signal_dt": str(dt_str[i]),
                                "contract": ct[i], "tag": win_tag,
                            }
                else:
                    if h[i] > jw["extreme"]:
                        jw["extreme"] = float(h[i])
                    if c[i] < jw["pool_lvl"] and c[i] < jw["cisd_lvl"]:
                        sl_val = jw["extreme"] + 0.15 * ai
                        c_b = base_cost_pts(c[i])
                        if max(0.75 * ai, 8.0 * c_b) <= (sl_val - c[i]) <= 3.50 * ai:
                            traded_set.add(d_str)
                            judas_watch = None
                            return {
                                "direction": -1, "sl_price": sl_val, "tp_r": tp_r, "max_hold": 24,
                                "atr_sig": ai, "signal_close": float(c[i]), "signal_dt": str(dt_str[i]),
                                "contract": ct[i], "tag": win_tag,
                            }

            if not in_manip:
                return None

            # Fresh Judas Manipulation Detection
            # Long (OLHC): sweeps SSL & Low < anchor_o
            if ((not use_weekly_bias) or w_bias[i] == 1) and (not np.isnan(ssl_lvl)):
                if l[i] < anchor_o and (ssl_lvl - 2.00 * ai) <= l[i] <= (ssl_lvl - 0.15 * ai):
                    if c[i] > ssl_lvl and (c[i] - l[i]) / rng_i >= 0.40:
                        sl_val = float(l[i] - 0.15 * ai)
                        c_b = base_cost_pts(c[i])
                        if max(0.75 * ai, 8.0 * c_b) <= (c[i] - sl_val) <= 3.50 * ai:
                            traded_set.add(d_str)
                            judas_watch = None
                            return {
                                "direction": 1, "sl_price": sl_val, "tp_r": tp_r, "max_hold": 24,
                                "atr_sig": ai, "signal_close": float(c[i]), "signal_dt": str(dt_str[i]),
                                "contract": ct[i], "tag": win_tag,
                            }
                    else:
                        judas_watch = {
                            "window": win_tag, "td": d_str, "dir": 1, "t_sw": i,
                            "extreme": float(l[i]), "pool_lvl": float(ssl_lvl),
                            "cisd_lvl": calc_cisd_level(o, h, l, c, ct, i, 1, max_run=4),
                        }

            # Short (OHLC): sweeps BSL & High > anchor_o
            if ((not use_weekly_bias) or w_bias[i] == -1) and (not np.isnan(bsl_lvl)):
                if h[i] > anchor_o and (bsl_lvl + 0.15 * ai) <= h[i] <= (bsl_lvl + 2.00 * ai):
                    if c[i] < bsl_lvl and (h[i] - c[i]) / rng_i >= 0.40:
                        sl_val = float(h[i] + 0.15 * ai)
                        c_b = base_cost_pts(c[i])
                        if max(0.75 * ai, 8.0 * c_b) <= (sl_val - c[i]) <= 3.50 * ai:
                            traded_set.add(d_str)
                            judas_watch = None
                            return {
                                "direction": -1, "sl_price": sl_val, "tp_r": tp_r, "max_hold": 24,
                                "atr_sig": ai, "signal_close": float(c[i]), "signal_dt": str(dt_str[i]),
                                "contract": ct[i], "tag": win_tag,
                            }
                    else:
                        judas_watch = {
                            "window": win_tag, "td": d_str, "dir": -1, "t_sw": i,
                            "extreme": float(h[i]), "pool_lvl": float(bsl_lvl),
                            "cisd_lvl": calc_cisd_level(o, h, l, c, ct, i, -1, max_run=4),
                        }
            return None

        if pos is not None or pending is not None:
            continue

        new_sig = None
        # Window A: TXF Day Session (08:45-13:30)
        if mode in ("day", "both") and sess[i] == "day" and (845 <= hi <= 1100):
            ssl_day = nsl[i] if not np.isnan(nsl[i]) else pdl[i]
            bsl_day = nsh[i] if not np.isnan(nsh[i]) else pdh[i]
            # Use nearer PDL/PDH if within 0.5*ATR_1H of NSL/NSH
            if not np.isnan(nsl[i]) and not np.isnan(pdl[i]) and abs(pdl[i] - nsl[i]) <= 0.5 * h1_atr[j1]:
                ssl_day = min(nsl[i], pdl[i])
            if not np.isnan(nsh[i]) and not np.isnan(pdh[i]) and abs(pdh[i] - nsh[i]) <= 0.5 * h1_atr[j1]:
                bsl_day = max(nsh[i], pdh[i])
            new_sig = eval_window(
                "DAY_PO3", in_manip=(845 <= hi <= 1000), in_confirm=(845 <= hi <= 1100),
                anchor_o=o_day[i], ssl_lvl=ssl_day, bsl_lvl=bsl_day, traded_set=day_traded_dates,
            )

        # Window B: TXF Night / US-Open (20:00-01:30)
        if new_sig is None and mode in ("ny", "both") and sess[i] == "night" and (hi >= 2000 or hi <= 15):
            # Pre-US liquidity pools: min(DSL, ENL) and max(DSH, ENH)
            ssl_cand = [x for x in (dsl[i], enl[i]) if not np.isnan(x)]
            bsl_cand = [x for x in (dsh[i], enh[i]) if not np.isnan(x)]
            ssl_ny = min(ssl_cand) if ssl_cand else np.nan
            bsl_ny = max(bsl_cand) if bsl_cand else np.nan
            new_sig = eval_window(
                "NY_PO3", in_manip=(2000 <= hi <= 2300), in_confirm=(hi >= 2000 or hi <= 15),
                anchor_o=o_us[i], ssl_lvl=ssl_ny, bsl_lvl=bsl_ny, traded_set=ny_traded_dates,
            )

        if new_sig is not None:
            pending = new_sig
            if d_str <= IS_END:
                sig_is += 1
            else:
                sig_oos += 1

    return trades, {"signals_is": sig_is, "signals_oos": sig_oos}


# ---------------------------------------------------------------------------
# Baseline Daily S2 / S3 Loader + Portfolio Fusion Analysis
# ---------------------------------------------------------------------------
def load_daily_baselines() -> Dict[str, List[MTFTrade]]:
    raw = json.loads(DAILY_RESULTS_JSON.read_text(encoding="utf-8"))
    tl = raw["trade_logs_strict_weekly"]
    out: Dict[str, List[MTFTrade]] = {}
    for key in ["S2_ICT_TurtleSoup_Sweep", "S3_TTrades_WeeklyDaily_CISD"]:
        trades = []
        for r in tl[key]:
            ep = float(r["entry_price"])
            rp = float(r["risk_pts"])
            gr = float(r["gross_r"])
            cb = base_cost_pts(ep)
            cs = stress_cost_pts(ep)
            crb = cb / rp
            crs = cs / rp
            trades.append(MTFTrade(
                strategy=key, timeframe="1D", direction=int(r["direction"]),
                signal_dt=r["signal_date"], entry_dt=r["entry_date"], exit_dt=r["exit_date"],
                entry_trade_date=r["entry_date"], exit_trade_date=r["exit_date"],
                entry_price=ep, sl_price=float(r["sl_price"]), tp_price=float(r["tp_price"]),
                exit_price=float(r["exit_price"]), risk_pts=rp,
                gross_pts=float(r["gross_pts"]), cost_pts_base=round(cb, 2), cost_pts_stress=round(cs, 2),
                gross_r=gr, cost_r_base=round(crb, 4), cost_r_stress=round(crs, 4),
                net_r_base=round(gr - crb, 4), net_r_stress=round(gr - crs, 4),
                mfe_r=float(r["mfe_r"]), mae_r=float(r["mae_r"]),
                hold_bars=int(r["hold_bars"]), exit_reason=r["exit_reason"],
            ))
        out[key] = trades
    return out


def trades_to_daily_series(
    trades: List[MTFTrade], all_dates: pd.DatetimeIndex, cost_mode: str = "base"
) -> pd.Series:
    s = pd.Series(0.0, index=all_dates)
    for t in trades:
        dt = pd.Timestamp(t.exit_trade_date)
        val = t.net_r_base if cost_mode == "base" else t.net_r_stress
        if dt in s.index:
            s.loc[dt] += val
    return s


def eval_daily_r_series(s: pd.Series) -> Dict[str, Any]:
    res = {}
    splits = [
        ("IS", s.loc[s.index <= IS_END]),
        ("OOS", s.loc[s.index >= OOS_START]),
        ("Full", s),
    ]
    for sp, sub in splits:
        yrs = max((sub.index[-1] - sub.index[0]).days / 365.25, 0.1)
        tot_r = float(sub.sum())
        ann_r = tot_r / yrs
        cum = np.concatenate([[0.0], np.cumsum(sub.values)])
        dd = float(np.max(np.maximum.accumulate(cum) - cum))
        calmar = ann_r / dd if dd > 1e-9 else (99.0 if ann_r > 0 else 0.0)
        std_d = float(sub.std(ddof=1))
        sharpe_d = float((sub.mean() / std_d) * math.sqrt(252)) if std_d > 1e-9 else 0.0
        down = sub[sub < 0]
        down_std = float(np.sqrt(np.mean(down.values ** 2))) if len(down) > 0 else 0.0
        sortino_d = float((sub.mean() / down_std) * math.sqrt(252)) if down_std > 1e-9 else 0.0
        res[sp] = {
            "total_r": round(tot_r, 2),
            "annualized_r": round(ann_r, 2),
            "max_dd_r": round(dd, 2),
            "calmar": round(calmar, 3),
            "sharpe_daily": round(sharpe_d, 3),
            "sortino_daily": round(sortino_d, 3),
        }
    return res


# ---------------------------------------------------------------------------
# Comparison Chart Generation
# ---------------------------------------------------------------------------
def generate_comparison_chart(
    all_dates: pd.DatetimeIndex,
    daily_series_map: Dict[str, pd.Series],
    summary_rows: List[Dict[str, Any]],
) -> None:
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    plt.style.use("dark_background")
    fig = plt.figure(figsize=(18.5, 12.5), dpi=140)
    gs = fig.add_gridspec(2, 2, height_ratios=[1.25, 1.0], hspace=0.35, wspace=0.24)

    # Panel 1 (Top full width): Cumulative Net R Equity Curves (IS vs OOS)
    ax1 = fig.add_subplot(gs[0, :])
    palette = {
        "Daily S2 (TurtleSoup)": ("#00E676", 2.7, "-"),
        "Daily S3 (Weekly CISD)": ("#40C4FF", 2.3, "-"),
        "M1 4H RefinedSweep (TP3.0)": ("#FFD740", 2.4, "-"),
        "M1 4H RefinedSweep (TP2.0)": ("#B89B2E", 1.5, "--"),
        "M2 1H ICT2022 MSS+FVG": ("#FFAB40", 1.7, "--"),
        "M2 15m ICT2022 MSS+FVG": ("#FF5252", 1.6, ":"),
        "M3 1H LunTrading CISD": ("#7C4DFF", 1.7, "--"),
        "M3 15m LunTrading CISD": ("#EA80FC", 1.9, "-"),
        "M4 15m PO3 Session": ("#FF6E40", 1.5, "-."),
    }
    for label, s in daily_series_map.items():
        col, lw, ls = palette.get(label, ("#FFFFFF", 1.5, "-"))
        cum = s.cumsum()
        final_r = cum.iloc[-1]
        ax1.plot(cum.index, cum.values, label=f"{label} ({final_r:+.1f}R)", color=col, linewidth=lw, linestyle=ls)

    ax1.axvline(pd.Timestamp(OOS_START), color="#FFFFFF", linestyle="--", alpha=0.65, linewidth=1.3)
    ax1.axhline(0.0, color="#888888", linestyle="-", alpha=0.45, linewidth=0.9)
    ylim = ax1.get_ylim()
    ax1.text(pd.Timestamp("2021-08-01"), ylim[1] * 0.91, "IN-SAMPLE (2020–2023)", color="#CCCCCC", fontsize=10, fontweight="bold")
    ax1.text(pd.Timestamp("2024-06-01"), ylim[1] * 0.91, "OUT-OF-SAMPLE (2024–2026)", color="#80D8FF", fontsize=10, fontweight="bold")
    ax1.set_title("TXF 7-Year Net Equity Curves (R-Multiples, Base Cost): Daily SOP vs 4H / 1H / 15m MTF Models", fontsize=13, fontweight="bold", pad=10)
    ax1.set_ylabel("Cumulative Net R", fontsize=11)
    ax1.grid(True, alpha=0.18)
    ax1.legend(loc="lower left", ncol=3, fontsize=8.8, framealpha=0.80)
    ax1.xaxis.set_major_locator(mdates.YearLocator())
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))

    # Panel 2 (Bottom-Left): Win Rate (%) vs Realized R:R with Break-Even Hyperbola
    ax2 = fig.add_subplot(gs[1, 0])
    wr_grid = np.linspace(22, 65, 200)
    rr_be_gross = (1.0 - wr_grid / 100.0) / (wr_grid / 100.0)
    ax2.plot(wr_grid, rr_be_gross, "--", color="#AAAAAA", alpha=0.65, linewidth=1.2, label="Breakeven (Gross, E[R]=0)")

    tf_colors = {"1D": "#00E676", "4h": "#FFD740", "1h": "#40C4FF", "15m": "#FF5252"}
    # Explicit clean offsets (dx, dy) in points so zero labels overlap
    offset_map = {
        "Daily S2": (18, 22),
        "Daily S3": (14, 18),
        "M1 4H (3.0R)": (16, 18),
        "M1 4H (2.0R)": (-106, 16),
        "M2 1H MSS+FVG": (-88, -32),
        "M2 15m MSS+FVG": (-108, 18),
        "M3 1H LunCISD": (22, -32),
        "M3 15m LunCISD": (26, 26),
        "M4 15m PO3": (-104, -14),
    }
    for row in summary_rows:
        c_dot = tf_colors.get(row["tf"], "#FFFFFF")
        size = max(55, min(300, row["n_trades"] * 0.7))
        ax2.scatter(row["wr"], row["rr"], s=size, color=c_dot, alpha=0.88, edgecolors="white", linewidth=1.0, zorder=5)
        dx, dy = offset_map.get(row["short_label"], (10, 10))
        ax2.annotate(
            f"{row['short_label']}\n(N={row['n_trades']}, PF={row['pf_base']:.2f})",
            xy=(row["wr"], row["rr"]),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=7.8,
            color="#F0F0F0",
            arrowprops=dict(arrowstyle="-", color="#999999", lw=0.75, alpha=0.75),
            zorder=6,
        )
    ax2.set_xlim(24, 62)
    ax2.set_ylim(0.70, 2.55)
    ax2.set_xlabel("Full-Sample Net Win Rate (%)", fontsize=10)
    ax2.set_ylabel("Realized Reward:Risk Ratio (Avg Win / Avg Loss)", fontsize=10)
    ax2.set_title("Win Rate vs. Realized R:R (Color=TF: Green=1D, Gold=4H, Blue=1H, Red=15m)", fontsize=10.8, fontweight="bold")
    ax2.grid(True, alpha=0.18)
    ax2.legend(loc="upper right", fontsize=8.5)

    # Panel 3 (Bottom-Right): Net Expectancy E[R] — Base Cost vs Intraday Stress Cost (+4 pts)
    ax3 = fig.add_subplot(gs[1, 1])
    labels = [r["short_label"] for r in summary_rows]
    y_pos = np.arange(len(labels))
    exp_base = [r["exp_base"] for r in summary_rows]
    exp_stress = [r["exp_stress"] for r in summary_rows]
    bar_h = 0.36
    ax3.barh(y_pos + bar_h / 2, exp_base, height=bar_h, color="#00E676", alpha=0.88, label="Base Cost (0.025% + 2 pts)")
    ax3.barh(y_pos - bar_h / 2, exp_stress, height=bar_h, color="#FF9100", alpha=0.88, label="Stress Cost (0.025% + 6 pts)")
    ax3.axvline(0.0, color="#FFFFFF", linewidth=1.0, alpha=0.75)
    ax3.set_xlim(-0.17, 0.34)
    ax3.set_yticks(y_pos)
    ax3.set_yticklabels(labels, fontsize=9)
    ax3.invert_yaxis()
    ax3.set_xlabel("Full-Sample Net Expectancy E[R] per Trade", fontsize=10)
    ax3.set_title("Cost Sensitivity: Net Expectancy Base vs. Intraday Stress (+4 pts)", fontsize=11, fontweight="bold")
    ax3.grid(True, axis="x", alpha=0.18)
    ax3.legend(loc="lower right", fontsize=8.5)

    for idx, (eb, es) in enumerate(zip(exp_base, exp_stress)):
        ax3.text(eb + (0.006 if eb >= 0 else -0.006), idx + bar_h / 2, f"{eb:+.3f}", va="center",
                 ha=("left" if eb >= 0 else "right"), fontsize=7.6, color="#B9F6CA")
        ax3.text(es + (0.006 if es >= 0 else -0.006), idx - bar_h / 2, f"{es:+.3f}", va="center",
                 ha=("left" if es >= 0 else "right"), fontsize=7.6, color="#FFD180")

    fig.suptitle(
        "Agent 3 Quantitative MTF Benchmark: Daily SOP vs. 4H / 1H / 15m (@LunTrading & @InnerCircleTrader) on 7Y Authentic TXF",
        fontsize=14, fontweight="bold", y=0.98
    )
    plt.savefig(OUT_CHART, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    if BRAIN_CHART_DIR.exists():
        shutil.copy2(OUT_CHART, BRAIN_CHART_COPY)


# ---------------------------------------------------------------------------
# Main Orchestrator
# ---------------------------------------------------------------------------
def main() -> None:
    t0 = time.time()
    print("Loading & causally aligning 7-year TXF Weekly / Daily / 4H / 1H / 15m datasets...")
    data = load_and_align_all_data()
    print(
        f"Loaded: Daily={len(data['daily'])}, 4H={len(data['df4h'])}, "
        f"1H={len(data['df1h'])}, 15m={len(data['df15m'])} in {time.time() - t0:.2f}s"
    )

    daily_baselines = load_daily_baselines()
    all_dates = pd.DatetimeIndex(data["daily"]["date"].values)

    results: Dict[str, Any] = {
        "metadata": {
            "instrument": "TXF (Taiwan Index Futures, Full-Session Day + Night, Unadjusted Monthly Stitched)",
            "calendar_full": [BACKTEST_START, BACKTEST_END],
            "calendar_is": [BACKTEST_START, IS_END],
            "calendar_oos": [OOS_START, BACKTEST_END],
            "intraday_cutoff": str(INTRADAY_CUTOFF),
            "bars": {
                "daily": len(data["daily"]),
                "weekly": len(data["weekly"]),
                "4h": len(data["df4h"]),
                "1h": len(data["df1h"]),
                "15m": len(data["df15m"]),
            },
            "contract_rollovers_flattened": 84,
            "cost_models": {
                "base": "0.025% * entry_price + 2.0 pts RT",
                "stress": "0.025% * entry_price + 6.0 pts RT",
            },
        },
        "daily_baselines": {},
        "mtf_strategies": {},
        "portfolio_fusion": {},
    }

    # Evaluate Daily Baselines under both Base & Stress costs
    for bname, btrades in daily_baselines.items():
        results["daily_baselines"][bname] = evaluate_mtf_splits(btrades)

    # Run all MTF strategies & ablations
    configs = [
        # M1 (4H)
        ("M1_4H_TP2.0_W_ON", lambda: run_m1_4h(data, "M1_4H_TP2.0_W_ON", tp_r=2.0, use_weekly_bias=True, use_path_b_cisd=True)),
        ("M1_4H_TP2.5_W_ON", lambda: run_m1_4h(data, "M1_4H_TP2.5_W_ON", tp_r=2.5, use_weekly_bias=True, use_path_b_cisd=True)),
        ("M1_4H_TP3.0_W_ON", lambda: run_m1_4h(data, "M1_4H_TP3.0_W_ON", tp_r=3.0, use_weekly_bias=True, use_path_b_cisd=True)),
        ("M1_4H_TP2.0_W_OFF", lambda: run_m1_4h(data, "M1_4H_TP2.0_W_OFF", tp_r=2.0, use_weekly_bias=False, use_path_b_cisd=True)),
        ("M1_4H_TP2.0_PathA_Only", lambda: run_m1_4h(data, "M1_4H_TP2.0_PathA_Only", tp_r=2.0, use_weekly_bias=True, use_path_b_cisd=False)),

        # M2 (15m & 1H ICT 2022 MSS + FVG Limit Retest)
        ("M2_15m_TP2.5_Edge_W_ON", lambda: run_m2_ict2022(data, "15m", "M2_15m_TP2.5_Edge_W_ON", tp_r=2.5, entry_mode="edge", use_weekly_bias=True)),
        ("M2_15m_TP2.0_Edge_W_ON", lambda: run_m2_ict2022(data, "15m", "M2_15m_TP2.0_Edge_W_ON", tp_r=2.0, entry_mode="edge", use_weekly_bias=True)),
        ("M2_15m_TP3.0_Edge_W_ON", lambda: run_m2_ict2022(data, "15m", "M2_15m_TP3.0_Edge_W_ON", tp_r=3.0, entry_mode="edge", use_weekly_bias=True)),
        ("M2_15m_TP2.5_CE_W_ON", lambda: run_m2_ict2022(data, "15m", "M2_15m_TP2.5_CE_W_ON", tp_r=2.5, entry_mode="ce", use_weekly_bias=True)),
        ("M2_15m_TP2.5_Edge_W_OFF", lambda: run_m2_ict2022(data, "15m", "M2_15m_TP2.5_Edge_W_OFF", tp_r=2.5, entry_mode="edge", use_weekly_bias=False)),
        ("M2_15m_TP2.5_MiddayFlat", lambda: run_m2_ict2022(data, "15m", "M2_15m_TP2.5_MiddayFlat", tp_r=2.5, entry_mode="edge", use_weekly_bias=True, flatten_midday=True)),

        ("M2_1H_TP2.5_Edge_W_ON", lambda: run_m2_ict2022(data, "1h", "M2_1H_TP2.5_Edge_W_ON", tp_r=2.5, entry_mode="edge", use_weekly_bias=True, flatten_overnight=True)),
        ("M2_1H_TP2.0_Edge_W_ON", lambda: run_m2_ict2022(data, "1h", "M2_1H_TP2.0_Edge_W_ON", tp_r=2.0, entry_mode="edge", use_weekly_bias=True, flatten_overnight=True)),
        ("M2_1H_TP3.0_Edge_W_ON", lambda: run_m2_ict2022(data, "1h", "M2_1H_TP3.0_Edge_W_ON", tp_r=3.0, entry_mode="edge", use_weekly_bias=True, flatten_overnight=True)),
        ("M2_1H_TP2.5_Swing_W_ON", lambda: run_m2_ict2022(data, "1h", "M2_1H_TP2.5_Swing_W_ON", tp_r=2.5, entry_mode="edge", use_weekly_bias=True, flatten_overnight=False)),
        ("M2_1H_TP2.5_Edge_W_OFF", lambda: run_m2_ict2022(data, "1h", "M2_1H_TP2.5_Edge_W_OFF", tp_r=2.5, entry_mode="edge", use_weekly_bias=False, flatten_overnight=True)),

        # M3 (LunTrading + ICT Fusion: 15m & 1H)
        ("M3_15m_TP2.5_Raw_W_ON", lambda: run_m3_luntrading(data, "15m", "M3_15m_TP2.5_Raw_W_ON", tp_r=2.5, use_weekly_bias=True, use_lun_mgmt=False)),
        ("M3_15m_TP2.5_LunMgmt_W_ON", lambda: run_m3_luntrading(data, "15m", "M3_15m_TP2.5_LunMgmt_W_ON", tp_r=2.5, use_weekly_bias=True, use_lun_mgmt=True)),
        ("M3_15m_TP2.0_Raw_W_ON", lambda: run_m3_luntrading(data, "15m", "M3_15m_TP2.0_Raw_W_ON", tp_r=2.0, use_weekly_bias=True, use_lun_mgmt=False)),
        ("M3_15m_TP3.0_Raw_W_ON", lambda: run_m3_luntrading(data, "15m", "M3_15m_TP3.0_Raw_W_ON", tp_r=3.0, use_weekly_bias=True, use_lun_mgmt=False)),
        ("M3_15m_TP2.5_Compress_W_ON", lambda: run_m3_luntrading(data, "15m", "M3_15m_TP2.5_Compress_W_ON", tp_r=2.5, use_weekly_bias=True, use_lun_mgmt=False, use_compression=True)),
        ("M3_15m_TP2.5_Raw_W_OFF", lambda: run_m3_luntrading(data, "15m", "M3_15m_TP2.5_Raw_W_OFF", tp_r=2.5, use_weekly_bias=False, use_lun_mgmt=False)),

        ("M3_1H_TP2.5_Raw_W_ON", lambda: run_m3_luntrading(data, "1h", "M3_1H_TP2.5_Raw_W_ON", tp_r=2.5, use_weekly_bias=True, use_lun_mgmt=False, flatten_overnight=True)),
        ("M3_1H_TP2.5_LunMgmt_W_ON", lambda: run_m3_luntrading(data, "1h", "M3_1H_TP2.5_LunMgmt_W_ON", tp_r=2.5, use_weekly_bias=True, use_lun_mgmt=True, flatten_overnight=True)),
        ("M3_1H_TP2.0_Raw_W_ON", lambda: run_m3_luntrading(data, "1h", "M3_1H_TP2.0_Raw_W_ON", tp_r=2.0, use_weekly_bias=True, use_lun_mgmt=False, flatten_overnight=True)),
        ("M3_1H_TP3.0_Raw_W_ON", lambda: run_m3_luntrading(data, "1h", "M3_1H_TP3.0_Raw_W_ON", tp_r=3.0, use_weekly_bias=True, use_lun_mgmt=False, flatten_overnight=True)),
        ("M3_1H_TP2.5_Swing_W_ON", lambda: run_m3_luntrading(data, "1h", "M3_1H_TP2.5_Swing_W_ON", tp_r=2.5, use_weekly_bias=True, use_lun_mgmt=False, flatten_overnight=False)),
        ("M3_1H_TP2.5_Raw_W_OFF", lambda: run_m3_luntrading(data, "1h", "M3_1H_TP2.5_Raw_W_OFF", tp_r=2.5, use_weekly_bias=False, use_lun_mgmt=False, flatten_overnight=True)),

        # M4 (15m ICT PO3 / AMD Session Judas Swing)
        ("M4_15m_Both_TP2.0_W_ON", lambda: run_m4_po3(data, "M4_15m_Both_TP2.0_W_ON", mode="both", tp_r=2.0, use_weekly_bias=True)),
        ("M4_15m_DayOnly_TP2.0_W_ON", lambda: run_m4_po3(data, "M4_15m_DayOnly_TP2.0_W_ON", mode="day", tp_r=2.0, use_weekly_bias=True)),
        ("M4_15m_NYOnly_TP2.0_W_ON", lambda: run_m4_po3(data, "M4_15m_NYOnly_TP2.0_W_ON", mode="ny", tp_r=2.0, use_weekly_bias=True)),
        ("M4_15m_Both_TP2.5_W_ON", lambda: run_m4_po3(data, "M4_15m_Both_TP2.5_W_ON", mode="both", tp_r=2.5, use_weekly_bias=True)),
        ("M4_15m_Both_TP3.0_W_ON", lambda: run_m4_po3(data, "M4_15m_Both_TP3.0_W_ON", mode="both", tp_r=3.0, use_weekly_bias=True)),
        ("M4_15m_Both_TP2.0_W_OFF", lambda: run_m4_po3(data, "M4_15m_Both_TP2.0_W_OFF", mode="both", tp_r=2.0, use_weekly_bias=False)),
    ]

    trade_store: Dict[str, List[MTFTrade]] = {}
    print("\n" + "=" * 126)
    print(f"{'Strategy':<28} {'N(IS/OOS)':<12} {'WR%':>6} {'RR':>5} {'E[R]Base':>9} {'E[R]Str':>9} {'IS/OOS E[R]':>15} {'TotR':>8} {'PF':>5} {'DD':>6} {'t':>6} {'RiskPt':>7} {'c_R':>6}")
    print("=" * 126)

    for bname in ["S2_ICT_TurtleSoup_Sweep", "S3_TTrades_WeeklyDaily_CISD"]:
        rb = results["daily_baselines"][bname]["base_cost"]
        rs = results["daily_baselines"][bname]["stress_cost"]
        f_b, f_s, is_b, oos_b = rb["Full"], rs["Full"], rb["IS"], rb["OOS"]
        n_str = f"{is_b['n_trades']}/{oos_b['n_trades']}"
        print(
            f"{bname[:27]:<28} {n_str:<12} "
            f"{f_b['win_rate_net_pct']:>6.1f} {f_b['realized_rr']:>5.2f} "
            f"{f_b['expectancy_net_r']:>+9.4f} {f_s['expectancy_net_r']:>+9.4f} "
            f"{is_b['expectancy_net_r']:>+7.3f}/{oos_b['expectancy_net_r']:>+7.3f} "
            f"{f_b['total_net_r']:>+8.2f} {f_b['profit_factor_net']:>5.2f} "
            f"{f_b['max_dd_r']:>6.2f} {f_b['t_stat']:>+6.2f} {f_b['avg_risk_pts']:>7.1f} {f_b['avg_cost_r']:>6.3f}"
        )

    print("-" * 126)
    for cname, fn in configs:
        trades, sig_info = fn()
        trade_store[cname] = trades
        ev = evaluate_mtf_splits(trades, sig_info["signals_is"], sig_info["signals_oos"])
        results["mtf_strategies"][cname] = ev
        f_b = ev["base_cost"]["Full"]
        f_s = ev["stress_cost"]["Full"]
        is_b = ev["base_cost"]["IS"]
        oos_b = ev["base_cost"]["OOS"]
        n_str = f"{is_b['n_trades']}/{oos_b['n_trades']}"
        print(
            f"{cname:<28} {n_str:<12} "
            f"{f_b['win_rate_net_pct']:>6.1f} {f_b['realized_rr']:>5.2f} "
            f"{f_b['expectancy_net_r']:>+9.4f} {f_s['expectancy_net_r']:>+9.4f} "
            f"{is_b['expectancy_net_r']:>+7.3f}/{oos_b['expectancy_net_r']:>+7.3f} "
            f"{f_b['total_net_r']:>+8.2f} {f_b['profit_factor_net']:>5.2f} "
            f"{f_b['max_dd_r']:>6.2f} {f_b['t_stat']:>+6.2f} {f_b['avg_risk_pts']:>7.1f} {f_b['avg_cost_r']:>6.3f}"
        )
    print("=" * 126)

    # Identify best MTF candidate with positive IS & OOS Base expectancy (or highest Full t-stat)
    pos_both = []
    for cname, ev in results["mtf_strategies"].items():
        if cname.endswith("_W_OFF"):
            continue
        is_e = ev["base_cost"]["IS"]["expectancy_net_r"]
        oos_e = ev["base_cost"]["OOS"]["expectancy_net_r"]
        full_t = ev["base_cost"]["Full"]["t_stat"]
        n_full = ev["base_cost"]["Full"]["n_trades"]
        if is_e > 0 and oos_e > 0 and n_full >= 30:
            pos_both.append((full_t, ev["base_cost"]["Full"]["calmar_r"], cname))
    pos_both.sort(reverse=True)
    if pos_both:
        best_mtf_name = pos_both[0][2]
    else:
        # Fallback: best full-sample t-stat among W_ON primary candidates
        cands = [
            (ev["base_cost"]["Full"]["t_stat"], cname)
            for cname, ev in results["mtf_strategies"].items()
            if not cname.endswith("_W_OFF") and ev["base_cost"]["Full"]["n_trades"] >= 30
        ]
        cands.sort(reverse=True)
        best_mtf_name = cands[0][1]

    print(f"\nTop MTF Candidate Selected for Portfolio Fusion Audit: {best_mtf_name} (IS+OOS positive candidates: {len(pos_both)})")
    if pos_both:
        print("  All IS+OOS Positive MTF Candidates (sorted by t-stat):")
        for t_val, cal_val, cn in pos_both[:10]:
            print(f"    - {cn}: t={t_val:+.2f}, Calmar={cal_val:.3f}")

    # Portfolio / Fusion Check (Daily-indexed R series across 1,696 trading days)
    s_s2_b = trades_to_daily_series(daily_baselines["S2_ICT_TurtleSoup_Sweep"], all_dates, "base")
    s_s3_b = trades_to_daily_series(daily_baselines["S3_TTrades_WeeklyDaily_CISD"], all_dates, "base")
    s_best_b = trades_to_daily_series(trade_store[best_mtf_name], all_dates, "base")

    s_s2_s = trades_to_daily_series(daily_baselines["S2_ICT_TurtleSoup_Sweep"], all_dates, "stress")
    s_s3_s = trades_to_daily_series(daily_baselines["S3_TTrades_WeeklyDaily_CISD"], all_dates, "stress")
    s_best_s = trades_to_daily_series(trade_store[best_mtf_name], all_dates, "stress")

    # Also track primary representatives of each TF for correlation & chart
    s_m3_15m_b = trades_to_daily_series(trade_store["M3_15m_TP2.5_Raw_W_ON"], all_dates, "base")
    s_m3_15m_s = trades_to_daily_series(trade_store["M3_15m_TP2.5_Raw_W_ON"], all_dates, "stress")
    rep_series_base = {
        "Daily S2 (TurtleSoup)": s_s2_b,
        "Daily S3 (Weekly CISD)": s_s3_b,
        "M1 4H RefinedSweep (TP3.0)": trades_to_daily_series(trade_store["M1_4H_TP3.0_W_ON"], all_dates, "base"),
        "M1 4H RefinedSweep (TP2.0)": trades_to_daily_series(trade_store["M1_4H_TP2.0_W_ON"], all_dates, "base"),
        "M2 1H ICT2022 MSS+FVG": trades_to_daily_series(trade_store["M2_1H_TP2.5_Edge_W_ON"], all_dates, "base"),
        "M2 15m ICT2022 MSS+FVG": trades_to_daily_series(trade_store["M2_15m_TP2.5_Edge_W_ON"], all_dates, "base"),
        "M3 1H LunTrading CISD": trades_to_daily_series(trade_store["M3_1H_TP2.5_Raw_W_ON"], all_dates, "base"),
        "M3 15m LunTrading CISD": s_m3_15m_b,
        "M4 15m PO3 Session": trades_to_daily_series(trade_store["M4_15m_Both_TP2.0_W_ON"], all_dates, "base"),
    }

    corr_df = pd.DataFrame(rep_series_base).corr().round(3)
    results["portfolio_fusion"]["daily_r_correlation_matrix"] = corr_df.to_dict()
    results["portfolio_fusion"]["best_mtf_candidate"] = best_mtf_name
    results["portfolio_fusion"]["is_and_oos_positive_mtf_candidates"] = [x[2] for x in pos_both]

    portfolios = {
        "Daily_S2_Only": (s_s2_b, s_s2_s),
        "Daily_S3_Only": (s_s3_b, s_s3_s),
        "Daily_S2_plus_S3_1to1": (s_s2_b + s_s3_b, s_s2_s + s_s3_s),
        "Daily_S2_plus_S3_50_50": (0.5 * s_s2_b + 0.5 * s_s3_b, 0.5 * s_s2_s + 0.5 * s_s3_s),
        f"Best_MTF_Only ({best_mtf_name})": (s_best_b, s_best_s),
        f"Daily_S2_plus_BestMTF_1to1": (s_s2_b + s_best_b, s_s2_s + s_best_s),
        f"Daily_S2_plus_BestMTF_1to0.5": (s_s2_b + 0.5 * s_best_b, s_s2_s + 0.5 * s_best_s),
        f"Daily_S2_plus_BestMTF_1to0.25": (s_s2_b + 0.25 * s_best_b, s_s2_s + 0.25 * s_best_s),
        f"Daily_S2S3_plus_BestMTF_0.5x": (s_s2_b + s_s3_b + 0.5 * s_best_b, s_s2_s + s_s3_s + 0.5 * s_best_s),
        f"Daily_S2S3_plus_BestMTF_0.25x": (s_s2_b + s_s3_b + 0.25 * s_best_b, s_s2_s + s_s3_s + 0.25 * s_best_s),
        f"Daily_S2S3_plus_M3_15m_0.25x": (s_s2_b + s_s3_b + 0.25 * s_m3_15m_b, s_s2_s + s_s3_s + 0.25 * s_m3_15m_s),
    }
    results["portfolio_fusion"]["portfolios"] = {}
    print("\n--- PORTFOLIO FUSION BENCHMARK (Daily-Indexed R Series, 1,696 Days) ---")
    print(f"{'Portfolio':<40} {'Full TotR':>9} {'MaxDD':>7} {'Calmar':>7} {'SharpeD':>8} {'IS Shp':>7} {'OOS Shp':>8} {'Str TotR':>9}")
    for pname, (sb, ss) in portfolios.items():
        eb = eval_daily_r_series(sb)
        es = eval_daily_r_series(ss)
        results["portfolio_fusion"]["portfolios"][pname] = {"base_cost": eb, "stress_cost": es}
        print(
            f"{pname:<40} {eb['Full']['total_r']:>+9.2f} {eb['Full']['max_dd_r']:>7.2f} "
            f"{eb['Full']['calmar']:>7.3f} {eb['Full']['sharpe_daily']:>+8.3f} "
            f"{eb['IS']['sharpe_daily']:>+7.3f} {eb['OOS']['sharpe_daily']:>+8.3f} {es['Full']['total_r']:>+9.2f}"
        )

    # Save structured JSON
    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nSaved structured JSON results -> {OUT_JSON}")

    # Build summary rows for comparison chart
    chart_specs = [
        ("Daily S2", "1D", results["daily_baselines"]["S2_ICT_TurtleSoup_Sweep"]),
        ("Daily S3", "1D", results["daily_baselines"]["S3_TTrades_WeeklyDaily_CISD"]),
        ("M1 4H (3.0R)", "4h", results["mtf_strategies"]["M1_4H_TP3.0_W_ON"]),
        ("M1 4H (2.0R)", "4h", results["mtf_strategies"]["M1_4H_TP2.0_W_ON"]),
        ("M2 1H MSS+FVG", "1h", results["mtf_strategies"]["M2_1H_TP2.5_Edge_W_ON"]),
        ("M2 15m MSS+FVG", "15m", results["mtf_strategies"]["M2_15m_TP2.5_Edge_W_ON"]),
        ("M3 1H LunCISD", "1h", results["mtf_strategies"]["M3_1H_TP2.5_Raw_W_ON"]),
        ("M3 15m LunCISD", "15m", results["mtf_strategies"]["M3_15m_TP2.5_Raw_W_ON"]),
        ("M4 15m PO3", "15m", results["mtf_strategies"]["M4_15m_Both_TP2.0_W_ON"]),
    ]
    summary_rows = []
    for slbl, tf, ev in chart_specs:
        fb = ev["base_cost"]["Full"]
        fs = ev["stress_cost"]["Full"]
        summary_rows.append({
            "short_label": slbl, "tf": tf,
            "n_trades": fb["n_trades"], "wr": fb["win_rate_net_pct"],
            "rr": fb["realized_rr"], "pf_base": fb["profit_factor_net"],
            "exp_base": fb["expectancy_net_r"], "exp_stress": fs["expectancy_net_r"],
        })

    generate_comparison_chart(all_dates, rep_series_base, summary_rows)
    print(f"Saved comparison chart -> {OUT_CHART}")
    if BRAIN_CHART_COPY.exists():
        print(f"Copied comparison chart -> {BRAIN_CHART_COPY}")
    print(f"Total runtime: {time.time() - t0:.2f}s")


if __name__ == "__main__":
    main()
