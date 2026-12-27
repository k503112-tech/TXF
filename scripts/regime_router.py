#!/usr/bin/env python3
"""
Deterministic Market Regime Router (盤勢狀態路由器) for TXF 5-Agent SMC System.

Classifies the current market regime strictly without lookahead using 4 objective metrics:
  1. Weekly Trend Direction (W_bias: +1 BULL / -1 BEAR)
  2. Volatility Regime (ATR_14 / Close % & 7Y percentile; OOD >= 4.0%)
  3. Weekly Dealing Range Location (W_pos: Deep Discount / Discount / Premium / Deep Premium)
  4. 20-Day Kaufman Trend Efficiency Ratio (ER_20: Trending >= 0.25 vs Chop Box < 0.25)

Maps each regime to the empirically highest-expectancy / highest-risk-adjusted
strategy mix across Daily S2, Daily S3 (CISD), and 4H M1_4H (3.0R), grounded in our
7-year (2020-2026) TXF quantitative backtest & forensic audit.

Outputs: backtest/regime_router.json
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd

TZ_TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BACKTEST_DIR = BASE_DIR / "backtest"


def compute_kaufman_er(close: np.ndarray, window: int = 20) -> float:
    """20-day Kaufman Efficiency Ratio: |C_t - C_{t-n}| / sum(|C_i - C_{i-1}|) in [0, 1]."""
    if len(close) <= window:
        return 0.30
    net_move = abs(float(close[-1] - close[-1 - window]))
    gross_path = float(np.sum(np.abs(np.diff(close[-1 - window :]))))
    if gross_path <= 1e-9:
        return 0.0
    return round(net_move / gross_path, 3)


def classify_regime(
    w_bias: int,
    atr_pct: float,
    atr_pctl: float,
    w_pos: float,
    er_20: float,
) -> Dict[str, Any]:
    # Sub-classifications
    trend_tag = "週多頭 (BULL)" if w_bias == 1 else "週空頭 (BEAR)"

    if atr_pct >= 4.0:
        vol_code = "EXTREME_OOD_VOL"
        vol_label = f"極端高波動 OOD ({atr_pct:.2f}%, 第 {atr_pctl:.1f} 百分位)"
    elif atr_pct >= 2.5:
        vol_code = "ELEVATED_VOL"
        vol_label = f"偏高波動 ({atr_pct:.2f}%, 第 {atr_pctl:.1f} 百分位)"
    else:
        vol_code = "NORMAL_VOL"
        vol_label = f"正常波動 ({atr_pct:.2f}%, 第 {atr_pctl:.1f} 百分位)"

    if w_pos <= 0.35:
        zone_code = "DEEP_DISCOUNT"
        zone_label = f"深度折價區 (W_pos={w_pos:.3f})"
    elif w_pos <= 0.50:
        zone_code = "DISCOUNT"
        zone_label = f"折價區 (W_pos={w_pos:.3f})"
    elif w_pos < 0.65:
        zone_code = "PREMIUM"
        zone_label = f"溢價區 (W_pos={w_pos:.3f})"
    else:
        zone_code = "DEEP_PREMIUM"
        zone_label = f"深度溢價區 (W_pos={w_pos:.3f})"

    is_chop = er_20 < 0.25
    eff_code = "CHOP_BOX" if is_chop else "TRENDING"
    eff_label = f"箱型震盪 (ER_20={er_20:.3f} < 0.25)" if is_chop else f"單邊趨勢延續 (ER_20={er_20:.3f} ≥ 0.25)"

    # Deterministic Regime Routing Table (7Y Empirical Evidence)
    if w_bias == 1:
        if vol_code == "EXTREME_OOD_VOL":
            regime_id = "R5_BULL_EXTREME_VOL"
            regime_name = "週多頭＋極端高波動（OOD 減碼防守）"
            primary_strategy = "Daily S3 (WeeklyDaily CISD) 優先 ＋ 減碼 Daily S2"
            weights = {"daily_s2_r": 0.50, "daily_s3_r": 0.50, "m1_4h_r": 0.00}
            max_risk_pct = "≤ 0.50%（保守 0.25%）"
            rationale = (
                "週線雖為多頭，但 ATR% ≥ 4.0% 屬 7 年樣本外極端波動，4H 緊停損易遭跳空洗盤；"
                "暫停 M1_4H 獨立倉位，改以多日結構止損之 S3 與減碼 S2 並行。"
            )
        elif is_chop:
            regime_id = "R2_BULL_CHOP_BOX"
            regime_name = "週多頭＋箱型震盪（關閉 4H 防雙巴）"
            primary_strategy = "純日 K S2 (TurtleSoup) ＋ S3 (CISD)"
            weights = {"daily_s2_r": 0.75, "daily_s3_r": 0.75, "m1_4h_r": 0.00}
            max_risk_pct = "≤ 0.75%"
            rationale = (
                "20 日趨勢效率 ER_20 < 0.25 顯示箱型震盪（類似 2023 年 M1_4H 慘虧 -17.86R，而日 K S2 逆勢賺 +5.51R）；"
                "關閉 M1_4H 獨立下單，專注日 K 級別假跌破收回。"
            )
        else:
            regime_id = "R1_BULL_TREND_NORMAL"
            regime_name = "週多頭＋順勢展開＋可控波動（最佳進攻態）"
            primary_strategy = "Daily S2 (TurtleSoup) 主力 ＋ M1_4H (3.0R) 加速輔助"
            weights = {"daily_s2_r": 1.00, "daily_s3_r": 0.75, "m1_4h_r": 0.25}
            max_risk_pct = "≤ 1.00%"
            rationale = (
                "7 年數據最甜區間：S2 多單 E=+0.306R (+18.06R)，M1_4H 多單 +39.17R，兩者日報酬相關性僅 0.138，"
                "以 0.25R 融合可將組合夏普由 0.771 提升至 0.844。"
            )
    else:
        # BEARISH Weekly Bias (W_bias == -1)
        if vol_code == "EXTREME_OOD_VOL" or zone_code == "DEEP_DISCOUNT":
            regime_id = "R4_BEAR_DEFENSIVE_OOD"
            regime_name = "週空頭＋極端高波動／深折價（最高警戒防守態）"
            primary_strategy = "Daily S3 (多日 CISD) 優先 ＞ 嚴格空間鎖定之 Daily S2（4H 僅觀察）"
            weights = {"daily_s2_r": 0.25, "daily_s3_r": 0.50, "m1_4h_r": 0.00}
            max_risk_pct = "≤ 0.50%（保守 0.25%）"
            rationale = (
                "2022 熊市與 2026 高波動年 S3 (-0.84R / +4.17R) 皆大幅擊敗 S2 (-2.94R / -3.00R)；"
                "且 S2 於深折價區放空歷史淨虧 (-0.08R)、M1_4H 全期空單淨虧 (-0.45R)、ATR% ≥ 4.0% 屬 100% 樣本外極端波動。"
                "強制降倉至 ≤ 0.50%，優先等待反彈至溢價區並由 S3 多日實體 CISD 確認，4H 僅作結構微調觀察不單獨空。"
            )
        else:
            regime_id = "R3_BEAR_PREMIUM_CONTROLLED"
            regime_name = "週空頭＋波動可控＋反彈溢價區（標準空方態）"
            primary_strategy = "Daily S3 (CISD) ＋ Daily S2 (溢價區空方)"
            weights = {"daily_s2_r": 0.50, "daily_s3_r": 0.75, "m1_4h_r": 0.00}
            max_risk_pct = "≤ 0.75%"
            rationale = (
                "S2 有 74% 空方獲利集中在 W_pos ≥ 0.50 溢價區，搭配 S3 多日 CISD 抗洗盤；"
                "因 M1_4H 7 年空單淨期望為負 (-0.45R)，維持 4H 僅觀察不單獨配置空單。"
            )

    weight_summary = (
        f"S3 CISD [{weights['daily_s3_r']:.2f}R] ｜ "
        f"S2 TurtleSoup [{weights['daily_s2_r']:.2f}R] ｜ "
        f"M1_4H [{weights['m1_4h_r']:.2f}R{' 僅觀察' if weights['m1_4h_r'] == 0 else ''}]"
    )

    return {
        "regime_id": regime_id,
        "regime_name": regime_name,
        "dimensions": {
            "trend": trend_tag,
            "volatility_code": vol_code,
            "volatility_label": vol_label,
            "zone_code": zone_code,
            "zone_label": zone_label,
            "efficiency_code": eff_code,
            "efficiency_label": eff_label,
        },
        "recommended_primary_strategy": primary_strategy,
        "strategy_weights_r": weights,
        "weight_summary_badge": weight_summary,
        "max_single_trade_risk_pct": max_risk_pct,
        "empirical_rationale": rationale,
    }


def main() -> None:
    sig_path = BACKTEST_DIR / "current_market_signals.json"
    sig = json.loads(sig_path.read_text(encoding="utf-8"))

    w_struct = sig.get("weekly_structure_completed", {})
    d_struct = sig.get("daily_structure_completed", {})
    completed_daily_end = sig.get("as_of_completed_daily")

    daily_df = pd.read_csv(DATA_DIR / "txf_daily.csv", parse_dates=["date"]).sort_values("date").reset_index(drop=True)
    if completed_daily_end:
        daily_df = daily_df[daily_df["date"] <= completed_daily_end].reset_index(drop=True)
    er_20 = compute_kaufman_er(daily_df["close"].astype(float).values, window=20)

    w_bias = int(w_struct.get("w_bias", 0))
    atr_pct = float(d_struct.get("atr_pct_of_close", 0.0) or 0.0)
    atr_pctl = float(d_struct.get("atr_pct_7y_percentile", 50.0) or 50.0)
    w_pos = float(w_struct.get("w_pos_completed_close", 0.5) or 0.5)

    routing = classify_regime(w_bias=w_bias, atr_pct=atr_pct, atr_pctl=atr_pctl, w_pos=w_pos, er_20=er_20)
    payload = {
        "generated_at_taipei": datetime.datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d %H:%M:%S UTC+8"),
        "as_of_completed_daily": completed_daily_end,
        "as_of_completed_weekly": sig.get("as_of_completed_weekly"),
        "inputs": {
            "w_bias": w_bias,
            "atr_pct_of_close": atr_pct,
            "atr_pct_7y_percentile": atr_pctl,
            "w_pos_completed_close": w_pos,
            "kaufman_er_20": er_20,
        },
        "routing": routing,
    }

    out_path = BACKTEST_DIR / "regime_router.json"
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"Regime Router -> {routing['regime_id']} ({routing['regime_name']}) | "
        f"Weights: {routing['weight_summary_badge']} | Risk Cap: {routing['max_single_trade_risk_pct']}"
    )


if __name__ == "__main__":
    main()
