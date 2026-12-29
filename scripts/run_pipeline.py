#!/usr/bin/env python3
"""
Dual-Cadence 5-Agent TXF SMC Pipeline Orchestrator for GitHub Actions.

Schedule (Asia/Taipei, UTC+8):
  - Daily Mode  (Mon-Fri 06:00 UTC+8 / cron '0 22 * * 0-4'):
      Agent 1 (Data + Fast Signals + Charts) -> Agent 4 (Chart Analyst) -> Agent 5 (Adversarial Judge)
      Reuses the locked weekly SOP from Agent 2 & Agent 3.
  - Weekly Mode (Saturday 06:00 UTC+8 / cron '0 22 * * 5'):
      Agent 1 (Data) -> Agent 2 (SMC Web Research via Gemini Search Grounding)
      -> Agent 3 (Full 7Y Python IS/OOS Backtest + Equity Curve + SOP Update)
      -> Agent 1 (Charts) -> Agent 4 -> Agent 5

Outputs:
  - reports/LATEST_REPORT.md (always updated)
  - reports/daily/YYYY-MM-DD.md or reports/weekly/YYYY-MM-DD.md (archived history)
  - README.md (updated live GitHub dashboard with latest verdict & embedded K-line charts)
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

TZ_TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BACKTEST_DIR = BASE_DIR / "backtest"
CHARTS_DIR = BASE_DIR / "charts"
REPORTS_DIR = BASE_DIR / "reports"
SCRIPTS_DIR = BASE_DIR / "scripts"


def run_step(cmd: List[str], label: str) -> None:
    print(f"\n>>> [{label}] Running: {' '.join(cmd)}")
    subprocess.run(cmd, cwd=str(BASE_DIR), check=True)


def compute_forensic_audit_stats() -> Dict[str, Any]:
    """
    Deterministic Python forensic check on backtest_results.json + current_market_signals.json
    so Agent 5 (Judge) always audits with exact statistics (Long vs Short, OOD volatility,
    Deep Discount/Premium, and FVG R:R clearance geometry).
    """
    res_path = BACKTEST_DIR / "backtest_results.json"
    sig_path = BACKTEST_DIR / "current_market_signals.json"
    res = json.loads(res_path.read_text(encoding="utf-8")) if res_path.exists() else {}
    sig = json.loads(sig_path.read_text(encoding="utf-8")) if sig_path.exists() else {}

    win_name = res.get("winning_strategy", "S2_ICT_TurtleSoup_Sweep")
    run_name = res.get("runner_up_strategy", "S3_TTrades_WeeklyDaily_CISD")
    logs = res.get("trade_logs_strict_weekly", {})

    def summarize_subset(trades: List[dict]) -> Dict[str, Any]:
        n = len(trades)
        if n == 0:
            return {"n": 0, "win_rate_pct": 0.0, "expectancy_net_r": 0.0, "total_net_r": 0.0, "pf": 0.0, "t_stat": 0.0}
        rs = [float(t["net_r"]) for t in trades]
        wins = [r for r in rs if r > 0]
        losses = [r for r in rs if r <= 0]
        tot = sum(rs)
        mean_r = tot / n
        std_r = math.sqrt(sum((r - mean_r) ** 2 for r in rs) / max(n - 1, 1)) if n > 1 else 0.0
        t_stat = (mean_r / (std_r / math.sqrt(n))) if std_r > 0 else 0.0
        pf = (sum(wins) / abs(sum(losses))) if sum(losses) < 0 else (99.0 if sum(wins) > 0 else 0.0)
        return {
            "n": n,
            "win_rate_pct": round(len(wins) / n * 100.0, 1),
            "expectancy_net_r": round(mean_r, 3),
            "total_net_r": round(tot, 2),
            "pf": round(pf, 2),
            "t_stat": round(t_stat, 2),
        }

    strat_forensics = {}
    for s_name in [win_name, run_name]:
        trs = logs.get(s_name, [])
        longs = [t for t in trs if t.get("direction") == 1]
        shorts = [t for t in trs if t.get("direction") == -1]
        oos_shorts = [t for t in shorts if str(t.get("entry_date", "")) >= "2024-01-01"]
        oos_longs = [t for t in longs if str(t.get("entry_date", "")) >= "2024-01-01"]
        strat_forensics[s_name] = {
            "all_trades": summarize_subset(trs),
            "longs_full": summarize_subset(longs),
            "shorts_full": summarize_subset(shorts),
            "longs_oos": summarize_subset(oos_longs),
            "shorts_oos": summarize_subset(oos_shorts),
        }

    # Geometry clearance check against nearest opposing Weekly FVG
    w_struct = sig.get("weekly_structure_completed", {})
    d_struct = sig.get("daily_structure_completed", {})
    w_bias = w_struct.get("w_bias", 0)
    pwh = w_struct.get("pwh_for_upcoming_week")
    pwl = w_struct.get("pwl_for_upcoming_week")
    atr = d_struct.get("atr14", 0.0)
    r_min = round(max(0.5 * atr, 30.0), 1)

    geometry_check: Dict[str, Any] = {
        "w_bias": w_bias,
        "w_pos_completed_close": w_struct.get("w_pos_completed_close"),
        "atr14_pts": atr,
        "atr_pct_of_close": d_struct.get("atr_pct_of_close"),
        "atr_pct_7y_percentile": d_struct.get("atr_pct_7y_percentile"),
        "is_extreme_vol_ood": bool((d_struct.get("atr_pct_of_close") or 0) >= 4.0),
        "r_min_pts": r_min,
    }
    if w_bias == -1 and pwh:
        w_bull_fvgs = w_struct.get("active_weekly_bull_fvgs", [])
        nearest_wall = max((f["top"] for f in w_bull_fvgs if f["top"] < pwh), default=None)
        geometry_check["nearest_opposing_weekly_bull_fvg_top"] = nearest_wall
        if nearest_wall is not None:
            min_entry_for_2r_clean = round(nearest_wall + 2.0 * r_min, 1)
            geometry_check["min_short_entry_for_clean_2R_above_weekly_fvg"] = min_entry_for_2r_clean
            geometry_check["formula_max_1R_pts"] = f"(Entry - {nearest_wall:.1f}) / 2"
    elif w_bias == 1 and pwl:
        w_bear_fvgs = w_struct.get("active_weekly_bear_fvgs", [])
        nearest_wall = min((f["bot"] for f in w_bear_fvgs if f["bot"] > pwl), default=None)
        geometry_check["nearest_opposing_weekly_bear_fvg_bot"] = nearest_wall
        if nearest_wall is not None:
            max_entry_for_2r_clean = round(nearest_wall - 2.0 * r_min, 1)
            geometry_check["max_long_entry_for_clean_2R_below_weekly_fvg"] = max_entry_for_2r_clean
            geometry_check["formula_max_1R_pts"] = f"({nearest_wall:.1f} - Entry) / 2"

    payload = {
        "generated_at_taipei": datetime.datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d %H:%M:%S UTC+8"),
        "winning_strategy": win_name,
        "runner_up_strategy": run_name,
        "strategy_direction_forensics": strat_forensics,
        "geometry_and_regime_check": geometry_check,
    }
    out_path = BACKTEST_DIR / "forensic_audit_stats.json"
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved forensic audit stats -> {out_path}")
    return payload


def write_auto_agent3_summary() -> None:
    """Update reports/agent3_backtest_report.md automatically after a weekly full backtest."""
    res = json.loads((BACKTEST_DIR / "backtest_results.json").read_text(encoding="utf-8"))
    meta = res["metadata"]
    s2_tbl = res["stage2_standardized_strict_weekly_head_to_head"]
    win = res["winning_strategy"]
    run = res["runner_up_strategy"]
    now_tw = datetime.datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d %H:%M UTC+8")

    lines = [
        "# Agent 3：TXF 台指期 SMC 7 年 Python 量化回測與勝出 SOP 報告（週例行自動校準）",
        "",
        f"- **校準更新時間**：`{now_tw}`",
        f"- **回測區間**：`{meta['backtest_window_full'][0]}` ～ `{meta['backtest_window_full'][1]}`（IS `{meta['in_sample_window'][0]}..{meta['in_sample_window'][1]}`｜OOS `{meta['out_of_sample_window'][0]}..{meta['out_of_sample_window'][1]}`）",
        f"- **成本模型**：`{meta['cost_model']['formula']}`",
        f"- **勝出主要 SOP（#1）**：**`{win}`**（Strict Weekly Bias, `2.0R`）",
        f"- **次要確認 SOP（#2）**：**`{run}`**（Strict Weekly Bias, `2.0R`）",
        "",
        "## 嚴格順週 K 大方向同場回測總表（Net of Costs）",
        "",
        "| 策略 | 樣本數 N（IS/OOS/全期） | 方向準確度 | 淨勝率 | 實得 R:R | 淨期望值 E[R]（IS / OOS / 全期） | 總淨 R | 淨 PF | MaxDD |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, sp in s2_tbl.items():
        mi, mo, mf = sp["IS"], sp["OOS"], sp["Full"]
        tag = " ★" if name == win else (" 🥈" if name == run else "")
        lines.append(
            f"| `{name}`{tag} | {mi['n_trades']}/{mo['n_trades']}/{mf['n_trades']} | "
            f"{mf['direction_accuracy_pct']:.1f}% | {mf['win_rate_net_pct']:.1f}% | {mf['realized_rr']:.2f} | "
            f"{mi['expectancy_net_r']:+.3f} / {mo['expectancy_net_r']:+.3f} / **{mf['expectancy_net_r']:+.3f}** | "
            f"**{mf['total_net_r']:+.2f}R** | {mf['profit_factor_net']:.2f} | {mf['max_dd_r']:.2f}R |"
        )
    lines.extend([
        "",
        "## 本週鎖定標準作業程序（Winning SOP）",
        f"1. **週 K 大方向閘門（`w-1` 已完成週棒）**：`W_bias == +1` 僅作多；`W_bias == -1` 僅作空（嚴禁逆週 K 抄底或摸頂）。",
        "2. **主策略觸發（`S2_ICT_TurtleSoup_Sweep`, 2.0R）**：日 K 刺穿 `PWH/PWL` 或 `20D High/Low` `[0.05, 1.50] × ATR_14` 後完整日收盤收回池內，且影線拒絕比 `≥ 45%`（深折價／極端波動依裁判規則加嚴至 `≥ 55%`）。",
        "3. **次要共振確認（`S3_TTrades_WeeklyDaily_CISD`, 2.0R）**：若當日未收回，觀察 1–4 日內日 K 實體收破反向連續 K 開盤價確認 CISD（在高波動與熊市年份抗洗盤能力更優）。",
        "4. **進場與風控**：次盤 `t+1 Open` 執行（控滑價、避跳空吃掉逾 50% TP）；`SL = Sweep Extreme ± 0.15 × ATR_14`；`TP = 2.0R`；時間停損 `12` 日（`S3` 為 `15` 日）；單筆風險 `0.5%–1.0%`（極端波動／假日薄量週減半至 `≤ 0.50%`）。",
    ])
    (REPORTS_DIR / "agent3_backtest_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Updated reports/agent3_backtest_report.md")


def call_gemini(
    prompt: str,
    model_name: str,
    image_paths: List[Path] | None = None,
    enable_search: bool = False,
) -> str:
    from google import genai
    from google.genai import types
    from PIL import Image

    api_key = os.environ.get("GEMINI_API_KEY", "").strip().strip('"').strip("'")
    if not api_key:
        raise RuntimeError(
            "Missing GEMINI_API_KEY secret. Please set a valid Gemini API key in "
            "GitHub Repo Settings -> Secrets and variables -> Actions -> GEMINI_API_KEY."
        )
    if not api_key.isascii():
        raise RuntimeError(
            "Invalid GEMINI_API_KEY secret: contains non-ASCII characters (e.g. Chinese text or full-width symbols). "
            "Please replace GEMINI_API_KEY in GitHub Repo Settings -> Secrets and variables -> Actions "
            "with a pure ASCII key (typically starting with 'AIza...') from https://aistudio.google.com/apikey."
        )

    client = genai.Client(api_key=api_key)
    contents: List[Any] = [prompt]
    for p in (image_paths or []):
        if p.exists():
            contents.append(Image.open(p))

    config_kwargs: Dict[str, Any] = {"temperature": 0.2}
    if enable_search:
        config_kwargs["tools"] = [{"google_search": {}}]

    import time

    candidates = []
    for m in [model_name, "gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.0-flash", "gemini-2.5-flash"]:
        if m and m not in candidates:
            candidates.append(m)

    last_err: Exception | None = None
    for cand in candidates:
        for attempt in range(3):
            try:
                print(f"  -> Calling Gemini model: {cand} (search={enable_search}, attempt={attempt + 1}/3)")
                response = client.models.generate_content(
                    model=cand,
                    contents=contents,
                    config=types.GenerateContentConfig(**config_kwargs),
                )
                return (response.text or "").strip()
            except Exception as exc:
                err_s = str(exc)
                last_err = exc
                if "404" in err_s or "NOT_FOUND" in err_s or "no longer available" in err_s:
                    print(f"  [!] Model {cand} unavailable ({err_s[:140]}), switching to next fallback...")
                    break
                if any(tok in err_s for tok in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "500", "INTERNAL", "high demand")):
                    wait_s = 6 * (2 ** attempt)
                    if attempt < 2:
                        print(f"  [!] Transient API error on {cand} ({err_s[:120]}), retrying in {wait_s}s...")
                        time.sleep(wait_s)
                        continue
                    print(f"  [!] Model {cand} still overloaded after 3 attempts, trying next fallback...")
                    break
                raise

    # Last-resort dynamic discovery via models.list() if all hardcoded candidates failed
    try:
        tried = set(candidates)
        for mdl in client.models.list():
            mname = getattr(mdl, "name", "") or ""
            short = mname.replace("models/", "")
            if short in tried:
                continue
            actions = getattr(mdl, "supported_actions", None) or []
            if "gemini" in short.lower() and "flash" in short.lower() and ("generateContent" in actions or not actions):
                try:
                    print(f"  -> Trying discovered Gemini model: {short}")
                    response = client.models.generate_content(
                        model=short,
                        contents=contents,
                        config=types.GenerateContentConfig(**config_kwargs),
                    )
                    return (response.text or "").strip()
                except Exception as exc:
                    last_err = exc
                    print(f"  [!] Discovered model {short} failed ({str(exc)[:120]}), continuing...")
                    continue
    except Exception:
        pass

    raise RuntimeError(f"All Gemini model candidates failed. Last error: {last_err}")


def run_agent2_llm(model_name: str) -> None:
    print("\n>>> [Agent 2] Running weekly SMC web research via Gemini + Google Search...")
    now_tw = datetime.datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d")
    prompt = f"""你是 5-Agent 台指期（TXF，週K＋日K＋4H 輔助＋成交量）交易研究系統中的 **Agent 2（SMC 情報與策略提煉官）**。
今天是 {now_tw}（週六每週例行校準）。
請使用 Google 搜尋以下固定追蹤來源與最新 SMC 交易資源，以繁體中文更新本週 SMC 情報摘要：
- **固定追蹤頻道 1**：`https://www.youtube.com/@LunTrading`（交易倫-AT：高週期動能回流、4H/1H OB/FVG 關鍵區、假突破掃流動性、濾除震盪中段）
- **固定追蹤頻道 2**：`https://www.youtube.com/@InnerCircleTrader`（ICT：週／日／4H 結構掃蕩、CISD、Turtle Soup、Market Maker Model、高週期 PD Array）
- **其他補充來源**：TTrades CISD、LuxAlgo SMC、TradingView 高評分 SMC 量化規則

重要 7 年台指期實證護欄（不可違反）：
- 我們已用 7 年 128,157 根真實台指期資料證明：**15m 與 1H 在滑價壓力下全數虧損**，且 **FVG 限價回踩（ICT 2022）在台指期存在嚴重逆向選擇**；只有 **日 K（`S2` / `S3`）** 與 **4H 掃流動性＋CISD（`M1_4H`, 3.0R）** 通過 IS/OOS 與滑價壓力測試。
- 因此本次研究請**聚焦在「週 K / 日 K / 4H 高週期匯流」與「收盤確認型進場（掃盤收回 / CISD）」**，不要再提議 15m/1H 自動化進場或深回踩 FVG 限價單！

請輸出結構清晰的 Markdown 報告：
1. 本週檢索到的 `@LunTrading`、`@InnerCircleTrader` 與其他 SMC 參考重點。
2. 對現行主力 SOP（日 K `S2` / `S3`）與 `4H` 輔助模組（`M1_4H`, `≤0.25R`）有無可量化的無未來函數改良點（尤其如何改善空方表現）。
3. 實務限制提醒（無公開字幕之影片以文字整理與公開策略為主）。"""
    text = call_gemini(prompt, model_name=model_name, enable_search=True)
    if text:
        (REPORTS_DIR / "agent2_smc_research.md").write_text(text + "\n", encoding="utf-8")
        print("Updated reports/agent2_smc_research.md")


def run_agent4_llm(model_name: str) -> str:
    print("\n>>> [Agent 4] Running multimodal Chart Practical SMC Analyst (Daily + Weekly + 4H)...")
    sop_md = (REPORTS_DIR / "agent3_backtest_report.md").read_text(encoding="utf-8")
    sig_json = (BACKTEST_DIR / "current_market_signals.json").read_text(encoding="utf-8")
    h4_json = (BACKTEST_DIR / "current_4h_signals.json").read_text(encoding="utf-8") if (BACKTEST_DIR / "current_4h_signals.json").exists() else "{}"
    regime_json = (BACKTEST_DIR / "regime_router.json").read_text(encoding="utf-8") if (BACKTEST_DIR / "regime_router.json").exists() else "{}"
    data_sum = (DATA_DIR / "data_summary.json").read_text(encoding="utf-8")

    prompt = f"""你是 5-Agent 台指期（TXF，週K＋日K主力＋4H 輔助）交易研究系統中的 **Agent 4（看圖實戰分析師）**。
請同時檢視附上的**三張官方校正 K 線圖**（第一張：日 K `txf_daily.png`；第二張：週 K `txf_weekly.png`；第三張：4 小時 K `txf_4h.png`，紅漲綠跌，若日/週最後一根有藍色框代表剛收盤之未完成夜盤）與下方數據，嚴格遵循 **Regime Router（盤勢狀態路由器）** 指定的首選策略與風險上限，以繁體中文產出完整實戰分析：

1. **盤勢路由器對齊與三週期視覺核對（週 K → 日 K → 4H）**：確認今日盤勢分類、說明三週期結構與量價動能，並明確區分「最後完整全日盤」與「剛收盤之 05:00 夜盤參考價」。
2. **依 Regime Router 優先序檢核策略（日 K `S3 CISD` / `S2 TurtleSoup` / 4H `M1_4H`）**：
   - 明確判定此刻是否觸發訊號或「空手觀望（NO_ACTIVE_SETUP）」。
   - 嚴格遵守 Regime Router 給定的權重配比（若 `m1_4h_r == 0`，4H 僅作結構微調觀察，絕不單獨開倉）。
3. **關鍵 SMC 結構價位地圖**：週線區間、50% EQ、折溢價位置、`W_EMA20`、`PWH/PWL`、日線與 4H 關鍵供給／需求（BSL/SSL/OB/FVG）。
4. **今日（08:45 開盤／13:45 收盤）與本週具體作戰劇本（劇本 A 主劇本／劇本 B 破位應對／劇本 C 翻轉條件）**：給出精確觸發條件、進場時機、SL 公式、TP 與失效條件。
5. **主動條列待 Agent 5（魔鬼代言人／裁判）重點審查的風險盲點**。

---
### 今日盤勢狀態路由器（regime_router.json）
```json
{regime_json}
```

---
### 本週鎖定主力 SOP（Agent 3）
{sop_md}

---
### 最新日／週程式結構訊號（current_market_signals.json）
```json
{sig_json}
```

---
### 最新 4H 輔助模組結構與 M1_4H 訊號（current_4h_signals.json）
```json
{h4_json}
```

---
### 行情資料摘要（data_summary.json，最新 10 日／8 週）
```json
{data_sum[:5000]}
```
"""
    text = call_gemini(
        prompt,
        model_name=model_name,
        image_paths=[CHARTS_DIR / "txf_daily.png", CHARTS_DIR / "txf_weekly.png", CHARTS_DIR / "txf_4h.png"],
    )
    (REPORTS_DIR / "agent4_chart_analysis.md").write_text(text + "\n", encoding="utf-8")
    print("Updated reports/agent4_chart_analysis.md")
    return text


def run_agent5_llm(model_name: str, agent4_md: str) -> str:
    print("\n>>> [Agent 5] Running adversarial Devil's Advocate & Judge (Daily + Weekly + 4H)...")
    sop_md = (REPORTS_DIR / "agent3_backtest_report.md").read_text(encoding="utf-8")
    sig_json = (BACKTEST_DIR / "current_market_signals.json").read_text(encoding="utf-8")
    h4_json = (BACKTEST_DIR / "current_4h_signals.json").read_text(encoding="utf-8") if (BACKTEST_DIR / "current_4h_signals.json").exists() else "{}"
    regime_json = (BACKTEST_DIR / "regime_router.json").read_text(encoding="utf-8") if (BACKTEST_DIR / "regime_router.json").exists() else "{}"
    forensic_json = (BACKTEST_DIR / "forensic_audit_stats.json").read_text(encoding="utf-8")

    prompt = f"""你是 5-Agent 台指期（TXF，週K＋日K主力＋4H 輔助）交易研究系統中的 **Agent 5（魔鬼代言人／風險審查裁判 Judge）**。
你的職責是獨立、嚴格、客觀地審查 Agent 4 的報告與附上之**三張 K 線圖（日 K、週 K、4H K）**，**絕不當橡皮圖章**！

請務必在報告最頂端用以下固定格式標示頭條裁決（方便系統自動解析）：
`VERDICT: 觀望`（或 `VERDICT: 做多` / `VERDICT: 做空`）
`CONFIDENCE: XX%`

接著以繁體中文輸出完整裁判報告：
1. **三週期圖表與數據真實性核對**：獨立驗證 Agent 4 引用的日/週/4H 核心價位、趨勢、量能與夜盤標註，指出任何偏誤、遺漏或自相矛盾之處。
2. **盤勢路由器與量化回測風險審計**：
   - 核對 Agent 4 是否嚴格遵守 `regime_router.json` 的盤勢分類、策略優先權重與風險上限。
   - 依據 `forensic_audit_stats.json` 與 `current_4h_signals.json`，檢視順勢方向歷史樣本顯著性、折溢價位置與 `ATR%` 是否處於極端波動（OOD `≥ 4.0%`）；凡 `W_bias = -1` 或 `m1_4h_r == 0` 須駁回獨立 4H 下單。
3. **魔鬼代言人雙邊詰問 & R:R 空間精算**：雙邊攻擊多方與空方盲點，並精算主劇本的 `2.0R` 停利是否會撞上高時間週期 FVG／OB 強支撐或強壓力牆（給出精確最大允許 `1R` 公式）。
4. **最終裁決與修正規範**：明確分列 **✅ 核准（Approved）**、**🔧 加嚴修正（Modified/Tightened，如風險上限、保本規則、熔斷門檻）**、**❌ 駁回（Rejected）**。
5. **今日 08:45 開盤與 13:45 收盤行動檢核表**（3–5 條可直接執行的條件）。

---
### 今日盤勢狀態路由器（regime_router.json）
```json
{regime_json}
```

---
### Agent 4 看圖實戰報告（送審稿）
{agent4_md}

---
### 本週鎖定主力 SOP（Agent 3）
{sop_md}

---
### 日／週程式結構訊號（current_market_signals.json）
```json
{sig_json}
```

---
### 4H 輔助模組結構與訊號（current_4h_signals.json）
```json
{h4_json}
```

---
### Python 逐筆回測與幾何驗屍統計（forensic_audit_stats.json）
```json
{forensic_json}
```
"""
    text = call_gemini(
        prompt,
        model_name=model_name,
        image_paths=[CHARTS_DIR / "txf_daily.png", CHARTS_DIR / "txf_weekly.png", CHARTS_DIR / "txf_4h.png"],
    )
    (REPORTS_DIR / "agent5_judge_verdict.md").write_text(text + "\n", encoding="utf-8")
    print("Updated reports/agent5_judge_verdict.md")
    return text


def extract_verdict(judge_md: str) -> tuple[str, str]:
    m_v = re.search(r"VERDICT\s*[:：]\s*(.+)", judge_md)
    m_c = re.search(r"CONFIDENCE\s*[:：]\s*(.+)", judge_md)
    if m_v:
        verdict = m_v.group(1).strip().strip("*` ")
    elif "做空" in judge_md[:600] and "觀望" not in judge_md[:300]:
        verdict = "做空"
    elif "做多" in judge_md[:600] and "觀望" not in judge_md[:300]:
        verdict = "做多"
    else:
        verdict = "觀望（STAND ASIDE / FLAT）"
    conf = m_c.group(1).strip().strip("*` ") if m_c else "詳見裁判報告"
    return verdict, conf


def publish_reports_and_readme(mode: str, dry_run: bool) -> None:
    now_tw = datetime.datetime.now(TZ_TAIPEI)
    date_str = now_tw.strftime("%Y-%m-%d")
    time_str = now_tw.strftime("%Y-%m-%d %H:%M UTC+8")

    sig = json.loads((BACKTEST_DIR / "current_market_signals.json").read_text(encoding="utf-8"))
    h4_sig = json.loads((BACKTEST_DIR / "current_4h_signals.json").read_text(encoding="utf-8")) if (BACKTEST_DIR / "current_4h_signals.json").exists() else {}
    regime_data = json.loads((BACKTEST_DIR / "regime_router.json").read_text(encoding="utf-8")) if (BACKTEST_DIR / "regime_router.json").exists() else {}
    sched = json.loads((BASE_DIR / "schedule_config.json").read_text(encoding="utf-8")) if (BASE_DIR / "schedule_config.json").exists() else {}
    judge_md = (REPORTS_DIR / "agent5_judge_verdict.md").read_text(encoding="utf-8") if (REPORTS_DIR / "agent5_judge_verdict.md").exists() else ""
    agent4_md = (REPORTS_DIR / "agent4_chart_analysis.md").read_text(encoding="utf-8") if (REPORTS_DIR / "agent4_chart_analysis.md").exists() else ""
    verdict, conf = extract_verdict(judge_md)

    w_struct = sig.get("weekly_structure_completed", {})
    d_struct = sig.get("daily_structure_completed", {})
    live = sig.get("live_partial_session")
    latest_d = d_struct.get("latest_completed_bar", {})
    latest_4h = h4_sig.get("latest_4h_bar", {})
    m1_4h_status = h4_sig.get("m1_4h_live_signal", {}).get("status", "N/A")
    h4_short_veto = h4_sig.get("weekly_bias_gate", {}).get("short_regime_veto_warning", False)
    h4_status_badge = f"`{m1_4h_status}`" + ("（週空頭僅供觀察，不單獨配置 4H 空單）" if h4_short_veto else "（上限 `0.25R`）")

    rt = regime_data.get("routing", {})
    rt_dims = rt.get("dimensions", {})
    rt_id = rt.get("regime_id", "N/A")
    rt_name = rt.get("regime_name", "N/A")
    rt_primary = rt.get("recommended_primary_strategy", "N/A")
    rt_weights = rt.get("weight_summary_badge", "N/A")
    rt_risk = rt.get("max_single_trade_risk_pct", "N/A")
    rt_rationale = rt.get("empirical_rationale", "")

    mode_label = "每週校準模式（全 5 Agent：含 Agent 2 [@LunTrading + ICT]＋Agent 3 7年回測）" if mode == "weekly" else "每日盤前模式（輕量版：Agent 1 [日/週/4H] → Agent 4 → Agent 5，沿用本週鎖定 SOP）"
    next_cal = sched.get("state", {}).get("next_weekly_calibration_due", "每週六 06:00 UTC+8")
    last_cal = sched.get("state", {}).get("last_weekly_calibration_date", "N/A")

    live_line = (
        f"- **最新夜盤盤前參考（`{live['date']}` 未完成）**：收 `{live['ohlcv']['close']:,.0f}`（高 `{live['ohlcv']['high']:,.0f}` / 低 `{live['ohlcv']['low']:,.0f}` / 量 `{live['ohlcv']['volume']:,}`）"
        if isinstance(live, dict) and live.get("ohlcv")
        else "- **最新夜盤盤前參考**：無較新未完成夜盤（最新即已完成日盤）"
    )
    h4_line = (
        f"- **最新 4H 輔助模組（`{latest_4h.get('datetime')}`）**：收 `{latest_4h.get('close', 0):,.0f}`｜`4H ATR_14 = {latest_4h.get('atr14_4h', 0):,.1f}`｜`M1_4H (3.0R)` 狀態：{h4_status_badge}"
        if latest_4h
        else "- **最新 4H 輔助模組**：無 4H 資料"
    )

    mtf_chart_md = (
        "\n### 7 年多週期實測對比（日 K 主力 vs 4H / 1H / 15m）\n![MTF Comparison](../charts/mtf_comparison_equity_curves.png)\n"
        if (CHARTS_DIR / "mtf_comparison_equity_curves.png").exists()
        else ""
    )
    mtf_chart_readme = (
        "\n### 7 年多週期實測對比（日 K 主力 vs 4H / 1H / 15m）\n![MTF Comparison](charts/mtf_comparison_equity_curves.png)\n"
        if (CHARTS_DIR / "mtf_comparison_equity_curves.png").exists()
        else ""
    )

    regime_block = f"""## 🧭 今日盤勢狀態路由器（Regime Router）

| 維度 / 路由決策 | 今日即時判定 |
|---|---|
| **今日盤勢分類** | **`{rt_id}`** — **{rt_name}** |
| **四維體檢指標** | 方向：`{rt_dims.get('trend', 'N/A')}` ｜ 波動：`{rt_dims.get('volatility_label', 'N/A')}` ｜ 位階：`{rt_dims.get('zone_label', 'N/A')}` ｜ 效率：`{rt_dims.get('efficiency_label', 'N/A')}` |
| **今日期望值首選策略** | **{rt_primary}** |
| **建議策略權重配比** | `{rt_weights}` |
| **單筆總風險上限** | **`{rt_risk}`** |
| **7 年量化路由依據** | {rt_rationale} |"""

    latest_report = f"""# 台指期（TXF）5-Agent SMC 自動化決策日報

- **產出時間**：`{time_str}`
- **執行模式**：**{mode_label}**{"（Dry-Run 本地測試）" if dry_run else ""}
- **本週鎖定主力 SOP**：`{sig.get('winning_sop_strategy')}`（主）＋ `{sig.get('runner_up_strategy')}`（次）
- **4H 選配輔助模組**：`M1_4H_RefinedSweep (3.0R)`（上限 `0.25R`；15m/1H 已實證淘汰）
- **上次週校準 / 下次週校準**：`{last_cal}` / `{next_cal}`（每週六 06:00 台灣時間，追蹤 `@LunTrading`＋`@InnerCircleTrader`）

> ### ⚖️ Agent 5（裁判 Judge）最終裁決：**{verdict}**（信心度：`{conf}`）

---

{regime_block}

---

## 關鍵行情與結構速覽
- **最後完整日 K（`{latest_d.get('date')}`）**：開 `{latest_d.get('open', 0):,.0f}` / 高 `{latest_d.get('high', 0):,.0f}` / 低 `{latest_d.get('low', 0):,.0f}` / 收 **`{latest_d.get('close', 0):,.0f}`**｜成交量 `{latest_d.get('volume', 0):,}`（`RVOL={d_struct.get('rvol_latest')}`）
{live_line}
{h4_line}
- **週 K 大方向（截至 `{w_struct.get('week_ending')}`）**：**`{w_struct.get('w_bias_label')}`**（`W_EMA20 = {w_struct.get('w_ema20', 0):,.1f}`｜`Weekly EQ = {w_struct.get('w_equilibrium_50pct', 0):,.1f}`｜位置 `W_pos = {w_struct.get('w_pos_completed_close')}`）
- **關鍵流動性池**：`PWH = {w_struct.get('pwh_for_upcoming_week', 0):,.0f}`｜`PWL = {w_struct.get('pwl_for_upcoming_week', 0):,.0f}`｜`20D High = {d_struct.get('rolling_20d_high_incl_latest', 0):,.0f}`｜`20D Low = {d_struct.get('rolling_20d_low_incl_latest', 0):,.0f}`
- **波動率狀態**：`ATR_14 = {d_struct.get('atr14', 0):,.1f}` 點（`{d_struct.get('atr_pct_of_close')}%`，7 年第 `{d_struct.get('atr_pct_7y_percentile')}` 百分位）

---

## 三週期 K 線圖表（官方期交所校正數據＋SMC 標註）

### 台指期日 K（含成交量、KD、MACD）
![TXF Daily K](../charts/txf_daily.png)

### 台指期週 K（含成交量、KD、MACD）
![TXF Weekly K](../charts/txf_weekly.png)

### 台指期 4 小時 K（`M1_4H` 輔助觀察模組＋4H OB/FVG）
![TXF 4H K](../charts/txf_4h.png)

### 7 年 SMC 量化回測績效曲線（每週六校準更新）
![Backtest Equity Curves](../charts/backtest_equity_curves.png)
{mtf_chart_md}
---

## Agent 5（魔鬼代言人／裁判）完整裁決報告

{judge_md}

---

<details>
<summary>展開查看 Agent 4（看圖實戰分析師）送審原稿</summary>

{agent4_md}

</details>
"""

    archive_dir = REPORTS_DIR / ("weekly" if mode == "weekly" else "daily")
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_path = archive_dir / f"{date_str}.md"
    archive_path.write_text(latest_report.replace("](../charts/", "](../../charts/"), encoding="utf-8")
    (REPORTS_DIR / "LATEST_REPORT.md").write_text(latest_report, encoding="utf-8")

    # Build archive index for README
    daily_files = sorted((REPORTS_DIR / "daily").glob("*.md"), reverse=True)[:10] if (REPORTS_DIR / "daily").exists() else []
    weekly_files = sorted((REPORTS_DIR / "weekly").glob("*.md"), reverse=True)[:8] if (REPORTS_DIR / "weekly").exists() else []
    daily_links = "\n".join(f"- [{p.stem}](reports/daily/{p.name})" for p in daily_files) or "- 尚無紀錄"
    weekly_links = "\n".join(f"- [{p.stem}](reports/weekly/{p.name})" for p in weekly_files) or "- 尚無紀錄"

    readme = f"""# 台指期（TXF）5-Agent SMC 自動化分析儀表板

> **自動排程（台灣時間 UTC+8｜離峰防塞車＋雙保險防漏跑）**
> - **週一～週五 05:17（備援 06:43）**：Daily Mode（`Agent 1 [日/週/4H] → Regime Router → Agent 4 → Agent 5`，沿用本週鎖定 SOP）
> - **每週六 05:23（備援 06:47）**：Weekly Calibration Mode（`Agent 1 + Agent 2 [@LunTrading & @InnerCircleTrader] → Agent 3 7年回測 → Regime Router → Agent 4 → Agent 5`）

{regime_block}

---

## 最新裁判摘要（更新於 `{time_str}`）

| 項目 | 數值 / 結論 |
|---|---|
| **執行模式** | {mode_label} |
| **⚖️ 裁判最終裁決（Agent 5）** | **{verdict}**（信心度：`{conf}`） |
| **週 K 大方向（`{w_struct.get('week_ending')}`）** | **`{w_struct.get('w_bias_label')}`**（`W_pos = {w_struct.get('w_pos_completed_close')}`） |
| **最後完整日收盤（`{latest_d.get('date')}`）** | **`{latest_d.get('close', 0):,.0f}`**（`ATR_14 = {d_struct.get('atr14', 0):,.1f}` / `ATR% = {d_struct.get('atr_pct_of_close')}%`） |
| **關鍵流動性池** | `PWH {w_struct.get('pwh_for_upcoming_week', 0):,.0f}` ／ `PWL {w_struct.get('pwl_for_upcoming_week', 0):,.0f}` ／ `20D {d_struct.get('rolling_20d_low_incl_latest', 0):,.0f}–{d_struct.get('rolling_20d_high_incl_latest', 0):,.0f}` |
| **本週勝出主力 SOP（日/週）** | `{sig.get('winning_sop_strategy')}`（主）＋ `{sig.get('runner_up_strategy')}`（次） |
| **4H 輔助模組（`M1_4H 3.0R`）** | {h4_status_badge}（最新 4H：`{latest_4h.get('datetime', 'N/A')}` 收 `{latest_4h.get('close', 0):,.0f}`） |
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
{mtf_chart_readme}
---

## 歷史歸檔報告

### 每日盤前報告（週一～週五 06:00）
{daily_links}

### 每週策略校準報告（週六 06:00）
{weekly_links}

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
"""
    (BASE_DIR / "README.md").write_text(readme, encoding="utf-8")
    print(f"Published reports/LATEST_REPORT.md, {archive_path}, and README.md")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run TXF 5-Agent SMC pipeline.")
    parser.add_argument("--mode", choices=["daily", "weekly"], default="daily")
    parser.add_argument(
        "--model",
        default=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        help="Gemini model for Agent 2/4/5 (default: env GEMINI_MODEL or gemini-3.5-flash-lite).",
    )
    parser.add_argument(
        "--dry-run-no-llm",
        action="store_true",
        help="Run all data, backtest/signals, chart rendering, forensic stats & report publishing using existing LLM reports (no API call).",
    )
    args = parser.parse_args()

    py = sys.executable

    # Stage 1a: Agent 1 Daily/Weekly + 4H Data Update
    run_step([py, str(DATA_DIR / "fetch_txf_data.py")], "Agent 1 - Fetch TXF Daily/Weekly OHLCV")
    try:
        run_step([py, str(DATA_DIR / "fetch_txf_intraday.py"), "--only-4h"], "Agent 1 - Incremental 4H OHLCV Refresh")
    except Exception as exc:
        print(f"Warning: 4H incremental refresh failed ({exc}); continuing with existing data/txf_4h.csv.")

    if args.mode == "weekly":
        # Stage 2 (Weekly Only): Agent 2 SMC Web Research (@LunTrading + @InnerCircleTrader) + Agent 3 Full 7Y Backtest
        if not args.dry_run_no_llm:
            run_agent2_llm(args.model)
        run_step([py, str(BACKTEST_DIR / "smc_backtest.py"), "--mode", "full"], "Agent 3 - Weekly Full 7Y Backtest")
        write_auto_agent3_summary()
    else:
        # Daily Mode: Fast signals-only refresh using locked weekly SOP
        run_step([py, str(BACKTEST_DIR / "smc_backtest.py"), "--mode", "signals-only"], "Agent 1 - Fast Daily Signal Refresh")

    # Stage 1b: 4H Secondary Sleeve Signals + Market Regime Router + Render Daily/Weekly/4H Charts
    run_step([py, str(SCRIPTS_DIR / "compute_4h_signals.py")], "Agent 1 - Compute 4H SMC & M1_4H Sleeve Signals")
    run_step([py, str(SCRIPTS_DIR / "regime_router.py")], "Regime Router - Classify Market Regime & Strategy Weights")
    run_step([py, str(SCRIPTS_DIR / "generate_charts.py")], "Agent 1 - Render Daily/Weekly/4H K Charts")

    # Stage 3b: Deterministic Forensic Audit Stats for Agent 5
    compute_forensic_audit_stats()

    # Stage 4 & 5: Agent 4 (Chart Analyst) -> Agent 5 (Adversarial Judge)
    if not args.dry_run_no_llm:
        agent4_md = run_agent4_llm(args.model)
        run_agent5_llm(args.model, agent4_md)
    else:
        print("\n>>> [--dry-run-no-llm] Skipping Gemini API calls; reusing existing Agent 4 & Agent 5 reports.")

    # Publish LATEST_REPORT.md, Archive, and README.md dashboard
    publish_reports_and_readme(args.mode, args.dry_run_no_llm)


if __name__ == "__main__":
    main()
