#!/usr/bin/env python3
"""
Agent 1 Visual Chart Renderer: Taiwan-Convention TXF Daily K & Weekly K Charts.

Renders crisp, zero-missing-bar Candlestick + Volume + Stoch(14,1,3) + MACD(12,26,9)
charts directly from verified TAIFEX + live cnyes OHLCV CSVs, with key SMC overlays
(PWH/PWL, Weekly EMA20, Weekly EQ, active FVGs & OBs) for Agent 4 & Agent 5.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BACKTEST_DIR = BASE_DIR / "backtest"
CHARTS_DIR = BASE_DIR / "charts"

UP_COLOR = "#d93025"    # Taiwan convention: Red = Up
DOWN_COLOR = "#188038"  # Taiwan convention: Green = Down
LIVE_EDGE = "#1a73e8"   # Blue border for incomplete live night-session bar


def calc_ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def calc_stoch(df: pd.DataFrame, k_period: int = 14, smooth_k: int = 1, d_period: int = 3):
    low_min = df["low"].rolling(k_period, min_periods=1).min()
    high_max = df["high"].rolling(k_period, min_periods=1).max()
    denom = (high_max - low_min).replace(0, np.nan)
    raw_k = 100.0 * (df["close"] - low_min) / denom
    k_line = raw_k.rolling(smooth_k, min_periods=1).mean().fillna(50.0)
    d_line = k_line.rolling(d_period, min_periods=1).mean().fillna(50.0)
    return k_line, d_line


def calc_macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    dif = calc_ema(close, fast) - calc_ema(close, slow)
    dea = calc_ema(dif, signal)
    hist = dif - dea
    return dif, dea, hist


def draw_kline_chart(
    df_full: pd.DataFrame,
    bars_to_show: int,
    title: str,
    out_path: Path,
    signals: Dict[str, Any],
    is_weekly: bool = False,
    live_date: str | None = None,
) -> None:
    df = df_full.copy().reset_index(drop=True)
    df["k"], df["d"] = calc_stoch(df)
    df["dif"], df["dea"], df["hist"] = calc_macd(df["close"])
    df["ema20"] = calc_ema(df["close"], 20)
    df["vol_sma20"] = df["volume"].rolling(20, min_periods=1).mean()

    view = df.iloc[-bars_to_show:].copy().reset_index(drop=True)
    n = len(view)
    xs = np.arange(n)

    fig = plt.figure(figsize=(14, 9.2), dpi=135, facecolor="white")
    gs = fig.add_gridspec(4, 1, height_ratios=[4.2, 1.35, 1.15, 1.25], hspace=0.06)
    ax_p = fig.add_subplot(gs[0])
    ax_v = fig.add_subplot(gs[1], sharex=ax_p)
    ax_k = fig.add_subplot(gs[2], sharex=ax_p)
    ax_m = fig.add_subplot(gs[3], sharex=ax_p)

    # Background SMC zones
    w_struct = signals.get("weekly_structure_completed", {})
    d_struct = signals.get("daily_structure_completed", {})
    h4_struct = signals.get("h4_structure", {})
    if is_weekly:
        for fvg in w_struct.get("active_weekly_bull_fvgs", [])[-2:]:
            ax_p.axhspan(fvg["bot"], fvg["top"], color="#34a853", alpha=0.11, zorder=0)
            ax_p.text(1, fvg["top"], f" W-Bull FVG {fvg['bot']:,.0f}-{fvg['top']:,.0f}", fontsize=7.5, color="#137333", va="top")
        for fvg in w_struct.get("active_weekly_bear_fvgs", [])[-2:]:
            ax_p.axhspan(fvg["bot"], fvg["top"], color="#ea4335", alpha=0.11, zorder=0)
    elif h4_struct:
        for fvg in h4_struct.get("active_4h_bearish_fvgs", [])[-2:]:
            ax_p.axhspan(fvg["bot"], fvg["top"], color="#ea4335", alpha=0.13, zorder=0)
            ax_p.text(1, fvg["top"], f" 4H-Bear FVG {fvg['bot']:,.0f}-{fvg['top']:,.0f}", fontsize=7.5, color="#a50e0e", va="top")
        for fvg in h4_struct.get("active_4h_bullish_fvgs", [])[-2:]:
            ax_p.axhspan(fvg["bot"], fvg["top"], color="#34a853", alpha=0.12, zorder=0)
            ax_p.text(1, fvg["top"], f" 4H-Bull FVG {fvg['bot']:,.0f}-{fvg['top']:,.0f}", fontsize=7.5, color="#137333", va="top")
        for ob in h4_struct.get("active_4h_bearish_obs", [])[-1:]:
            ax_p.axhspan(ob["bot"], ob["top"], facecolor="#c5221f", alpha=0.07, hatch="\\\\", edgecolor="#c5221f", linewidth=0.4, zorder=0)
        for ob in h4_struct.get("active_4h_bullish_obs", [])[-1:]:
            ax_p.axhspan(ob["bot"], ob["top"], facecolor="#137333", alpha=0.07, hatch="///", edgecolor="#137333", linewidth=0.4, zorder=0)
    else:
        for fvg in d_struct.get("active_bearish_fvgs", [])[-2:]:
            ax_p.axhspan(fvg["bot"], fvg["top"], color="#ea4335", alpha=0.12, zorder=0)
            ax_p.text(1, fvg["top"], f" D-Bear FVG {fvg['bot']:,.0f}-{fvg['top']:,.0f}", fontsize=7.5, color="#a50e0e", va="top")
        for fvg in d_struct.get("active_bullish_fvgs", [])[-2:]:
            ax_p.axhspan(fvg["bot"], fvg["top"], color="#34a853", alpha=0.10, zorder=0)
        for fvg in w_struct.get("active_weekly_bull_fvgs", [])[-1:]:
            ax_p.axhspan(fvg["bot"], fvg["top"], facecolor="#1e8e3e", alpha=0.09, hatch="///", edgecolor="#1e8e3e", linewidth=0.4, zorder=0)
            ax_p.text(1, fvg["top"], f" W-Bull FVG {fvg['bot']:,.0f}-{fvg['top']:,.0f}", fontsize=7.5, color="#0d652d", va="top")

    # Key horizontal SMC levels
    pwh = w_struct.get("pwh_for_upcoming_week")
    pwl = w_struct.get("pwl_for_upcoming_week")
    w_eq = w_struct.get("w_equilibrium_50pct")
    if pwh:
        ax_p.axhline(pwh, color="#c5221f", linestyle="--", linewidth=1.0, alpha=0.85)
        ax_p.text(n - 0.3, pwh, f" PWH {pwh:,.0f}", color="#c5221f", fontsize=8, fontweight="bold", va="bottom", ha="right")
    if pwl:
        ax_p.axhline(pwl, color="#137333", linestyle="--", linewidth=1.0, alpha=0.85)
        ax_p.text(n - 0.3, pwl, f" PWL {pwl:,.0f}", color="#137333", fontsize=8, fontweight="bold", va="top", ha="right")
    if w_eq:
        ax_p.axhline(w_eq, color="#5f6368", linestyle=":", linewidth=1.0, alpha=0.8)
        ax_p.text(n - 0.3, w_eq, f" W-EQ {w_eq:,.0f}", color="#5f6368", fontsize=7.5, va="bottom", ha="right")

    # Candlesticks & Volume
    bar_w = 0.62
    for i, row in view.iterrows():
        o, h, l, c, v = row["open"], row["high"], row["low"], row["close"], row["volume"]
        is_up = c >= o
        col = UP_COLOR if is_up else DOWN_COLOR
        dt_str = row["date"].strftime("%Y-%m-%d")
        is_live_bar = (live_date is not None and dt_str >= live_date)

        # Wick
        ax_p.plot([i, i], [l, h], color=LIVE_EDGE if is_live_bar else col, linewidth=1.05, zorder=2)
        # Body
        body_bot = min(o, c)
        body_h = max(abs(c - o), (view["high"].max() - view["low"].min()) * 0.0015)
        rect = mpatches.Rectangle(
            (i - bar_w / 2, body_bot),
            bar_w,
            body_h,
            facecolor=col,
            edgecolor=LIVE_EDGE if is_live_bar else col,
            linewidth=1.5 if is_live_bar else 0.7,
            alpha=0.65 if is_live_bar else 0.92,
            zorder=3,
        )
        ax_p.add_patch(rect)
        ax_v.bar(
            i, v, width=bar_w,
            color=LIVE_EDGE if is_live_bar else col,
            alpha=0.55 if is_live_bar else 0.72,
            zorder=2,
        )

    # EMA 20 overlay
    ax_p.plot(xs, view["ema20"], color="#f29900", linewidth=1.25, label="EMA 20", zorder=4)
    ax_v.plot(xs, view["vol_sma20"], color="#1a73e8", linewidth=1.1, label="Vol SMA20", zorder=3)

    # Latest close line & legend info
    last_r = view.iloc[-1]
    prev_c = view.iloc[-2]["close"] if len(view) >= 2 else last_r["open"]
    chg = last_r["close"] - prev_c
    chg_pct = (chg / prev_c * 100.0) if prev_c else 0.0
    ax_p.axhline(last_r["close"], color="#3c4043", linestyle=":", linewidth=0.8, alpha=0.65)

    w_bias_lbl = w_struct.get("w_bias_label", "UNKNOWN")
    live_tag = " [LIVE PARTIAL NIGHT SESSION]" if (live_date and last_r["date"].strftime("%Y-%m-%d") >= live_date) else ""
    ax_p.set_title(
        f"{title}  |  Latest ({last_r['date'].strftime('%Y-%m-%d')}{live_tag}): "
        f"O={last_r['open']:,.0f} H={last_r['high']:,.0f} L={last_r['low']:,.0f} C={last_r['close']:,.0f} "
        f"({chg:+,.0f} / {chg_pct:+.2f}%)  Vol={int(last_r['volume']):,}  |  W_Bias={w_bias_lbl}",
        fontsize=10.2,
        fontweight="bold",
        loc="left",
        pad=8,
    )
    ax_p.legend(loc="upper left", fontsize=8, frameon=True, facecolor="white", framealpha=0.85)
    ax_p.set_ylabel("Price (pts)", fontsize=9)
    ax_p.grid(True, linestyle="--", alpha=0.25)

    ax_v.set_ylabel("Volume", fontsize=8.5)
    ax_v.legend(loc="upper left", fontsize=7.5, frameon=True, facecolor="white", framealpha=0.85)
    ax_v.grid(True, linestyle="--", alpha=0.25)

    # Stoch (14,1,3)
    ax_k.plot(xs, view["k"], color="#1a73e8", linewidth=1.1, label=f"K={last_r['k']:.1f}")
    ax_k.plot(xs, view["d"], color="#f29900", linewidth=1.1, label=f"D={last_r['d']:.1f}")
    ax_k.axhline(80, color="#9aa0a6", linestyle="--", linewidth=0.7)
    ax_k.axhline(20, color="#9aa0a6", linestyle="--", linewidth=0.7)
    ax_k.axhspan(20, 80, color="#1a73e8", alpha=0.05)
    ax_k.set_ylim(0, 100)
    ax_k.set_ylabel("Stoch", fontsize=8.5)
    ax_k.legend(loc="upper left", fontsize=7.5, ncol=2, frameon=True, facecolor="white", framealpha=0.85)
    ax_k.grid(True, linestyle="--", alpha=0.25)

    # MACD (12,26,9)
    hist_colors = [UP_COLOR if h >= 0 else DOWN_COLOR for h in view["hist"]]
    ax_m.bar(xs, view["hist"], width=bar_w, color=hist_colors, alpha=0.55)
    ax_m.plot(xs, view["dif"], color="#1a73e8", linewidth=1.1, label=f"DIF={last_r['dif']:.0f}")
    ax_m.plot(xs, view["dea"], color="#f29900", linewidth=1.1, label=f"DEA={last_r['dea']:.0f}")
    ax_m.axhline(0, color="#5f6368", linewidth=0.7)
    ax_m.set_ylabel("MACD", fontsize=8.5)
    ax_m.legend(loc="upper left", fontsize=7.5, ncol=2, frameon=True, facecolor="white", framealpha=0.85)
    ax_m.grid(True, linestyle="--", alpha=0.25)

    # X-axis labels
    step = max(1, n // 10)
    ticks = list(range(0, n, step))
    if (n - 1) not in ticks:
        ticks.append(n - 1)
    fmt = "%m-%d %H:%M" if h4_struct else "%Y-%m-%d"
    labels = [view["date"].iloc[t].strftime(fmt) for t in ticks]
    ax_m.set_xticks(ticks)
    ax_m.set_xticklabels(labels, rotation=20, ha="right", fontsize=8)
    ax_p.set_xlim(-1, n + 1.5)

    for ax in (ax_p, ax_v, ax_k):
        plt.setp(ax.get_xticklabels(), visible=False)
    for ax in (ax_p, ax_v, ax_k, ax_m):
        ax.yaxis.tick_right()
        ax.yaxis.set_label_position("left")

    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    print(f"Generated chart: {out_path}")


def main() -> None:
    daily = pd.read_csv(DATA_DIR / "txf_daily.csv", parse_dates=["date"]).sort_values("date").reset_index(drop=True)
    weekly = pd.read_csv(DATA_DIR / "txf_weekly.csv", parse_dates=["date"]).sort_values("date").reset_index(drop=True)

    signals: Dict[str, Any] = {}
    sig_path = BACKTEST_DIR / "current_market_signals.json"
    if sig_path.exists():
        signals = json.loads(sig_path.read_text(encoding="utf-8"))

    live_d = signals.get("live_partial_session", {})
    live_date = live_d.get("date") if isinstance(live_d, dict) else None
    w_comp_end = signals.get("as_of_completed_weekly")
    live_week_date = None
    if w_comp_end and weekly["date"].max().strftime("%Y-%m-%d") > w_comp_end:
        live_week_date = weekly["date"].max().strftime("%Y-%m-%d")

    draw_kline_chart(
        daily,
        bars_to_show=125,
        title="TXF (Taiwan Index Futures) Daily K - Official TAIFEX + Live cnyes",
        out_path=CHARTS_DIR / "txf_daily.png",
        signals=signals,
        is_weekly=False,
        live_date=live_date,
    )
    draw_kline_chart(
        weekly,
        bars_to_show=125,
        title="TXF (Taiwan Index Futures) Weekly K - Official TAIFEX + Live cnyes",
        out_path=CHARTS_DIR / "txf_weekly.png",
        signals=signals,
        is_weekly=True,
        live_date=live_week_date,
    )

    csv_4h = DATA_DIR / "txf_4h.csv"
    if csv_4h.exists():
        h4_df = pd.read_csv(csv_4h, parse_dates=["datetime"]).sort_values("datetime").reset_index(drop=True)
        h4_df = h4_df.rename(columns={"datetime": "date"})
        h4_sig = {}
        h4_sig_path = BACKTEST_DIR / "current_4h_signals.json"
        if h4_sig_path.exists():
            h4_sig = json.loads(h4_sig_path.read_text(encoding="utf-8"))
        sig_4h_bundle = dict(signals)
        sig_4h_bundle["h4_structure"] = h4_sig
        draw_kline_chart(
            h4_df,
            bars_to_show=120,
            title="TXF (Taiwan Index Futures) 4H K - Secondary Sleeve M1_4H (<=0.25R) + SMC OB/FVG",
            out_path=CHARTS_DIR / "txf_4h.png",
            signals=sig_4h_bundle,
            is_weekly=False,
            live_date=None,
        )


if __name__ == "__main__":
    main()
