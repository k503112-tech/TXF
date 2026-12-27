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

    candidates = []
    for m in [model_name, "gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.0-flash", "gemini-2.5-flash"]:
        if m and m not in candidates:
            candidates.append(m)

    last_err: Exception | None = None
    for cand in candidates:
        try:
            print(f"  -> Calling Gemini model: {cand} (search={enable_search})")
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
                print(f"  [!] Model {cand} unavailable ({err_s[:160]}), trying next fallback...")
                continue
            raise

    # Last-resort dynamic discovery via models.list() if all hardcoded candidates returned 404
    try:
        for mdl in client.models.list():
            mname = getattr(mdl, "name", "") or ""
            short = mname.replace("models/", "")
            actions = getattr(mdl, "supported_actions", None) or []
            if "gemini" in short.lower() and "flash" in short.lower() and ("generateContent" in actions or not actions):
                print(f"  -> Trying discovered Gemini model: {short}")
                response = client.models.generate_content(
                    model=short,
                    contents=contents,
                    config=types.GenerateContentConfig(**config_kwargs),
                )
                return (response.text or "").strip()
    except Exception:
        pass

    raise RuntimeError(f"All Gemini model candidates failed. Last error: {last_err}")


def run_agent2_llm(model_name: str) -> None:
    print("\n>>> [Agent 2] Running weekly SMC web research via Gemini + Google Search...")
    now_tw = datetime.datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d")
    prompt = f"""你是 5-Agent 台指期（TXF，日K＋週K＋成交量）交易研究系統中的 **Agent 2（SMC 情報與策略提煉官）**。
今天是 {now_tw}（週六每週例行校準）。
請使用 Google 搜尋最新的 Smart Money Concepts (SMC) 交易者文章、TradingView 策略與 YouTube 文字整理（如 ICT、TTrades CISD、LuxAlgo SMC、Arjo/Flux Charts IFVG、量價共振），以繁體中文更新本週 SMC 情報摘要：
1. 列出本次檢索到的最新／高評價參考來源與重點觀念。
2. 檢視我們現行 5 套量化策略（S1 MTF_VolOB_FVG、S2 ICT_TurtleSoup_Sweep、S3 TTrades_WeeklyDaily_CISD、S4 ICT_Unicorn_BreakerFVG、S5 MTF_OTE_IFVG）是否有值得納入下期測試的新濾網或改良點（僅限無未來函數、適用於台指期日K/週K＋成交量的機械化規則）。
3. 提醒實務限制（如無字幕影片以文字整理與公開策略為主）。
請輸出結構清晰的 Markdown 報告。"""
    text = call_gemini(prompt, model_name=model_name, enable_search=True)
    if text:
        (REPORTS_DIR / "agent2_smc_research.md").write_text(text + "\n", encoding="utf-8")
        print("Updated reports/agent2_smc_research.md")


def run_agent4_llm(model_name: str) -> str:
    print("\n>>> [Agent 4] Running multimodal Chart Practical SMC Analyst...")
    sop_md = (REPORTS_DIR / "agent3_backtest_report.md").read_text(encoding="utf-8")
    sig_json = (BACKTEST_DIR / "current_market_signals.json").read_text(encoding="utf-8")
    data_sum = (DATA_DIR / "data_summary.json").read_text(encoding="utf-8")

    prompt = f"""你是 5-Agent 台指期（TXF，日K＋週K＋成交量）交易研究系統中的 **Agent 4（看圖實戰分析師）**。
請同時檢視附上的兩張官方校正 K 線圖（第一張為日 K 圖 `txf_daily.png`，第二張為週 K 圖 `txf_weekly.png`，紅漲綠跌，若最後一根有藍色框代表剛收盤之未完成夜盤）與下方數據，嚴格套用本週鎖定的 Agent 3 勝出 SOP，以繁體中文產出完整實戰分析：

1. **視覺看圖＋數據雙重核對**：說明日 K 與週 K 結構、量價配合、Stoch/MACD 動能，並明確區分「最後完整全日盤」與「剛收盤之 05:00 夜盤參考價（不可誤判為全日量縮或觸發收盤訊號）」。
2. **勝出 SOP 逐條檢核**：嚴格檢核主 SOP（`S2_ICT_TurtleSoup_Sweep`）與次確認（`S3_TTrades_WeeklyDaily_CISD`），明確判定此刻為「有訊號」或「空手觀望（NO_ACTIVE_SETUP）」。
3. **關鍵 SMC 結構價位地圖**：週線區間、50% EQ、折溢價位置、`W_EMA20`、`PWH/PWL`、上方供給／流動性（BSL/OB/FVG）、下方需求／流動性（SSL/OB/FVG）。
4. **今日（08:45 開盤／13:45 收盤）與本週具體作戰劇本（劇本 A 主劇本／劇本 B 破位應對／劇本 C 翻轉條件）**：給出精確觸發條件、進場時機、SL 公式、2.0R TP、最大持倉日與失效條件。
5. **主動條列待 Agent 5（魔鬼代言人／裁判）重點審查的風險盲點**。

---
### 本週鎖定 SOP（Agent 3）
{sop_md}

---
### 最新程式結構訊號（current_market_signals.json）
```json
{sig_json}
```

---
### 行情資料摘要（data_summary.json，最新 10 日／8 週）
```json
{data_sum[:6000]}
```
"""
    text = call_gemini(
        prompt,
        model_name=model_name,
        image_paths=[CHARTS_DIR / "txf_daily.png", CHARTS_DIR / "txf_weekly.png"],
    )
    (REPORTS_DIR / "agent4_chart_analysis.md").write_text(text + "\n", encoding="utf-8")
    print("Updated reports/agent4_chart_analysis.md")
    return text


def run_agent5_llm(model_name: str, agent4_md: str) -> str:
    print("\n>>> [Agent 5] Running adversarial Devil's Advocate & Judge...")
    sop_md = (REPORTS_DIR / "agent3_backtest_report.md").read_text(encoding="utf-8")
    sig_json = (BACKTEST_DIR / "current_market_signals.json").read_text(encoding="utf-8")
    forensic_json = (BACKTEST_DIR / "forensic_audit_stats.json").read_text(encoding="utf-8")

    prompt = f"""你是 5-Agent 台指期（TXF，日K＋週K＋成交量）交易研究系統中的 **Agent 5（魔鬼代言人／風險審查裁判 Judge）**。
你的職責是獨立、嚴格、客觀地審查 Agent 4 的報告與附上之兩張 K 線圖（日 K 與週 K），**絕不當橡皮圖章**！

請務必在報告最頂端用以下固定格式標示頭條裁決（方便系統自動解析）：
`VERDICT: 觀望`（或 `VERDICT: 做多` / `VERDICT: 做空`）
`CONFIDENCE: XX%`

接著以繁體中文輸出完整裁判報告：
1. **圖表與數據真實性核對**：獨立驗證 Agent 4 引用的核心價位、趨勢、量能與夜盤標註，指出任何偏誤、遺漏或自相矛盾之處。
2. **量化回測深層風險審計**：依據 `forensic_audit_stats.json`，嚴格檢視目前順勢方向（多單或空單）的歷史樣本數、勝率、t 檢定顯著性、折溢價位置，以及當前 `ATR%` 百分位是否進入樣本外極端波動（OOD `≥ 4.0%`）。
3. **魔鬼代言人雙邊詰問 & R:R 空間精算**：雙邊攻擊多方與空方盲點，並精算主劇本的 `2.0R` 停利是否會撞上高時間週期 FVG／OB 強支撐或強壓力牆（給出精確最大允許 `1R` 公式）。
4. **最終裁決與修正規範**：明確分列 **✅ 核准（Approved）**、**🔧 加嚴修正（Modified/Tightened，如風險上限砍半、保本規則、熔斷門檻）**、**❌ 駁回（Rejected）**。
5. **今日 08:45 開盤與 13:45 收盤行動檢核表**（3–5 條可直接執行的條件）。

---
### Agent 4 看圖實戰報告（送審稿）
{agent4_md}

---
### 本週鎖定 SOP（Agent 3）
{sop_md}

---
### 程式結構訊號（current_market_signals.json）
```json
{sig_json}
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
        image_paths=[CHARTS_DIR / "txf_daily.png", CHARTS_DIR / "txf_weekly.png"],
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
    sched = json.loads((BASE_DIR / "schedule_config.json").read_text(encoding="utf-8")) if (BASE_DIR / "schedule_config.json").exists() else {}
    judge_md = (REPORTS_DIR / "agent5_judge_verdict.md").read_text(encoding="utf-8") if (REPORTS_DIR / "agent5_judge_verdict.md").exists() else ""
    agent4_md = (REPORTS_DIR / "agent4_chart_analysis.md").read_text(encoding="utf-8") if (REPORTS_DIR / "agent4_chart_analysis.md").exists() else ""
    verdict, conf = extract_verdict(judge_md)

    w_struct = sig.get("weekly_structure_completed", {})
    d_struct = sig.get("daily_structure_completed", {})
    live = sig.get("live_partial_session")
    latest_d = d_struct.get("latest_completed_bar", {})
    mode_label = "每週校準模式（全 5 Agent：含 Agent 2＋3 重跑）" if mode == "weekly" else "每日盤前模式（輕量版：Agent 1 → 4 → 5，沿用本週鎖定 SOP）"
    next_cal = sched.get("state", {}).get("next_weekly_calibration_due", "每週六 06:00 UTC+8")
    last_cal = sched.get("state", {}).get("last_weekly_calibration_date", "N/A")

    live_line = (
        f"- **最新夜盤盤前參考（`{live['date']}` 未完成）**：收 `{live['ohlcv']['close']:,.0f}`（高 `{live['ohlcv']['high']:,.0f}` / 低 `{live['ohlcv']['low']:,.0f}` / 量 `{live['ohlcv']['volume']:,}`）"
        if isinstance(live, dict) and live.get("ohlcv")
        else "- **最新夜盤盤前參考**：無較新未完成夜盤（最新即已完成日盤）"
    )

    latest_report = f"""# 台指期（TXF）5-Agent SMC 自動化決策日報

- **產出時間**：`{time_str}`
- **執行模式**：**{mode_label}**{"（Dry-Run 本地測試）" if dry_run else ""}
- **本週鎖定 SOP**：`{sig.get('winning_sop_strategy')}`（主）＋ `{sig.get('runner_up_strategy')}`（次）
- **上次週校準 / 下次週校準**：`{last_cal}` / `{next_cal}`（每週六 06:00 台灣時間）

> ### ⚖️ Agent 5（裁判 Judge）最終裁決：**{verdict}**（信心度：`{conf}`）

---

## 關鍵行情與結構速覽
- **最後完整日 K（`{latest_d.get('date')}`）**：開 `{latest_d.get('open', 0):,.0f}` / 高 `{latest_d.get('high', 0):,.0f}` / 低 `{latest_d.get('low', 0):,.0f}` / 收 **`{latest_d.get('close', 0):,.0f}`**｜成交量 `{latest_d.get('volume', 0):,}`（`RVOL={d_struct.get('rvol_latest')}`）
{live_line}
- **週 K 大方向（截至 `{w_struct.get('week_ending')}`）**：**`{w_struct.get('w_bias_label')}`**（`W_EMA20 = {w_struct.get('w_ema20', 0):,.1f}`｜`Weekly EQ = {w_struct.get('w_equilibrium_50pct', 0):,.1f}`｜位置 `W_pos = {w_struct.get('w_pos_completed_close')}`）
- **關鍵流動性池**：`PWH = {w_struct.get('pwh_for_upcoming_week', 0):,.0f}`｜`PWL = {w_struct.get('pwl_for_upcoming_week', 0):,.0f}`｜`20D High = {d_struct.get('rolling_20d_high_incl_latest', 0):,.0f}`｜`20D Low = {d_struct.get('rolling_20d_low_incl_latest', 0):,.0f}`
- **波動率狀態**：`ATR_14 = {d_struct.get('atr14', 0):,.1f}` 點（`{d_struct.get('atr_pct_of_close')}%`，7 年第 `{d_struct.get('atr_pct_7y_percentile')}` 百分位）

---

## 日 K 與週 K 圖表（官方期交所校正數據＋SMC 標註）

### 台指期日 K（含成交量、KD、MACD）
![TXF Daily K](../charts/txf_daily.png)

### 台指期週 K（含成交量、KD、MACD）
![TXF Weekly K](../charts/txf_weekly.png)

### 7 年 SMC 量化回測績效曲線（每週六校準更新）
![Backtest Equity Curves](../charts/backtest_equity_curves.png)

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

> **自動排程（台灣時間 UTC+8）**
> - **週一～週五 06:00**：Daily Mode（`Agent 1 → Agent 4 → Agent 5`，沿用本週鎖定 SOP）
> - **每週六 06:00**：Weekly Calibration Mode（`Agent 1 + Agent 2 → Agent 3 7年回測 → Agent 4 → Agent 5`）

## 最新裁判摘要（更新於 `{time_str}`）

| 項目 | 數值 / 結論 |
|---|---|
| **執行模式** | {mode_label} |
| **⚖️ 裁判最終裁決（Agent 5）** | **{verdict}**（信心度：`{conf}`） |
| **週 K 大方向（`{w_struct.get('week_ending')}`）** | **`{w_struct.get('w_bias_label')}`**（`W_pos = {w_struct.get('w_pos_completed_close')}`） |
| **最後完整日收盤（`{latest_d.get('date')}`）** | **`{latest_d.get('close', 0):,.0f}`**（`ATR_14 = {d_struct.get('atr14', 0):,.1f}` / `ATR% = {d_struct.get('atr_pct_of_close')}%`） |
| **關鍵流動性池** | `PWH {w_struct.get('pwh_for_upcoming_week', 0):,.0f}` ／ `PWL {w_struct.get('pwl_for_upcoming_week', 0):,.0f}` ／ `20D {d_struct.get('rolling_20d_low_incl_latest', 0):,.0f}–{d_struct.get('rolling_20d_high_incl_latest', 0):,.0f}` |
| **本週勝出 SOP** | `{sig.get('winning_sop_strategy')}`（主）＋ `{sig.get('runner_up_strategy')}`（次） |
| **完整裁判報告** | 👉 **[閱讀最新完整報告 (`reports/LATEST_REPORT.md`)](reports/LATEST_REPORT.md)** |

---

## 最新日 K / 週 K 圖表

### 日 K（含成交量、Stoch、MACD、SMC 區域）
![TXF Daily K](charts/txf_daily.png)

### 週 K（含成交量、Stoch、MACD、週線 FVG）
![TXF Weekly K](charts/txf_weekly.png)

### 7 年 Python 量化回測績效曲線
![Backtest Equity Curves](charts/backtest_equity_curves.png)

---

## 歷史歸檔報告

### 每日盤前報告（週一～週五 06:00）
{daily_links}

### 每週策略校準報告（週六 06:00）
{weekly_links}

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

    # Stage 1: Agent 1 Data Update
    run_step([py, str(DATA_DIR / "fetch_txf_data.py")], "Agent 1 - Fetch TXF OHLCV")

    if args.mode == "weekly":
        # Stage 2 (Weekly Only): Agent 2 SMC Web Research + Agent 3 Full 7Y Backtest
        if not args.dry_run_no_llm:
            run_agent2_llm(args.model)
        run_step([py, str(BACKTEST_DIR / "smc_backtest.py"), "--mode", "full"], "Agent 3 - Weekly Full 7Y Backtest")
        write_auto_agent3_summary()
    else:
        # Daily Mode: Fast signals-only refresh using locked weekly SOP
        run_step([py, str(BACKTEST_DIR / "smc_backtest.py"), "--mode", "signals-only"], "Agent 1 - Fast Daily Signal Refresh")

    # Stage 1b: Agent 1 Chart Generation (zero-missing-bar Daily K & Weekly K)
    run_step([py, str(SCRIPTS_DIR / "generate_charts.py")], "Agent 1 - Render Daily/Weekly K Charts")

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
