#!/usr/bin/env python3
"""
Agent 1: Authentic Multi-Year Historical OHLCV Data Collector for TXF (台指期近一).

Primary Historical Source (2020-01-02 to latest settled trading day):
  FinMind API (official TAIFEX TaiwanFuturesDaily, data_id=TX), constructing the exact
  continuous front-month (台指期近一) full-session (夜盤 after_market + 日盤 position)
  Daily OHLCV bars with TAIFEX official settlement_price (fallback to close on expiry day).

Live / Latest In-Progress Session Source:
  cnyes Charting History API (`https://ws.api.cnyes.com/ws/api/v1/charting/history`
  with `symbol=TWF:TXF:FUTURES&quote=1`), providing the live/latest after-hours session
  (e.g., 15:00-05:00 UTC+8 night session prior to 08:45 day-session open) and cross-verification.

Supports fast incremental updates by default (merges last 90 days into existing CSV)
and `--full` for full 2020-present rebuild. Portable across local & GitHub Actions.
"""

import argparse
import csv
import datetime
import json
import os
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

TZ_TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
BASE_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BASE_DIR / "data"
DAILY_CSV = OUT_DIR / "txf_daily.csv"
WEEKLY_CSV = OUT_DIR / "txf_weekly.csv"
SUMMARY_JSON = OUT_DIR / "data_summary.json"

HEADERS = {"User-Agent": "Mozilla/5.0"}
FINMIND_URL_TMPL = (
    "https://api.finmindtrade.com/api/v4/data"
    "?dataset=TaiwanFuturesDaily&data_id=TX&start_date={start}&end_date={end}"
)
CNYES_URL_TMPL = (
    "https://ws.api.cnyes.com/ws/api/v1/charting/history"
    "?resolution={res}&symbol=TWF:TXF:FUTURES&from={from_ts}&to={to_ts}&quote=1"
)


def fetch_json(url: str, timeout: int = 30, retries: int = 3) -> dict:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_err = exc
            if attempt + 1 < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def build_finmind_chunks(start_date: datetime.date, end_date: datetime.date) -> list[tuple[str, str]]:
    chunks = []
    cur = start_date
    while cur <= end_date:
        nxt = datetime.date(min(cur.year + 1, end_date.year), 12, 31)
        if nxt > end_date:
            nxt = end_date
        chunks.append((cur.isoformat(), nxt.isoformat()))
        cur = nxt + datetime.timedelta(days=1)
    return chunks


def fetch_finmind_daily(start_date: datetime.date, end_date: datetime.date) -> list[dict]:
    """Fetch official TAIFEX TXF full-session daily rows from FinMind for [start_date, end_date]."""
    chunks = build_finmind_chunks(start_date, end_date)
    raw_rows = []
    for start, end in chunks:
        url = FINMIND_URL_TMPL.format(start=start, end=end)
        res = fetch_json(url)
        if res.get("status") != 200:
            raise RuntimeError(f"FinMind error for {start}..{end}: {res}")
        raw_rows.extend(res.get("data") or [])

    by_date = defaultdict(list)
    for row in raw_rows:
        # Exclude calendar spreads (e.g. '202612/202701'), keep outright 6-digit YYYYMM contracts
        cd = str(row.get("contract_date", "")).strip()
        if len(cd) == 6 and cd.isdigit():
            by_date[row["date"]].append(row)

    bars = []
    for dt in sorted(by_date.keys()):
        rows = by_date[dt]
        pos_rows = [
            r for r in rows
            if r.get("trading_session") == "position" and float(r.get("volume", 0)) > 0
        ]
        if not pos_rows:
            continue
        # Front-month near contract (台指期近一): earliest active YYYYMM contract
        front = sorted(pos_rows, key=lambda r: r["contract_date"])[0]
        cd = front["contract_date"]

        am_rows = [
            r for r in rows
            if r.get("trading_session") == "after_market"
            and r["contract_date"] == cd
            and float(r.get("volume", 0)) > 0
        ]
        am = am_rows[0] if am_rows else None

        open_p = float(am["open"]) if am else float(front["open"])
        high_p = max(float(front["max"]), float(am["max"])) if am else float(front["max"])
        low_p = min(float(front["min"]), float(am["min"])) if am else float(front["min"])
        settle_p = float(front.get("settlement_price") or 0.0)
        close_p = settle_p if settle_p > 0 else float(front["close"])
        # Safeguard OHLC invariants in case settlement_price differs slightly on expiry
        high_p = max(high_p, open_p, close_p)
        low_p = min(low_p, open_p, close_p)
        vol = int(front["volume"]) + (int(am["volume"]) if am else 0)

        bars.append({
            "date": dt,
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "close": close_p,
            "volume": vol,
            "contract": cd,
            "source": "finmind_taifex",
        })
    return bars


def load_existing_daily_csv() -> list[dict]:
    if not DAILY_CSV.exists():
        return []
    bars = []
    with open(DAILY_CSV, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            bars.append({
                "date": row["date"],
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": int(round(float(row["volume"]))),
                "contract": "cached",
                "source": "finmind_taifex",
            })
    return bars


def fetch_cnyes_recent() -> tuple[dict, dict, dict]:
    """Fetch recent cnyes Daily bars, Weekly bars, and live quote for verification + latest bar."""
    now_ts = int(time.time()) + 86400 * 10
    d_url = CNYES_URL_TMPL.format(res="D", from_ts=now_ts, to_ts=now_ts - 86400 * 400)
    w_url = CNYES_URL_TMPL.format(res="W", from_ts=now_ts, to_ts=now_ts - 86400 * 400)

    d_resp = fetch_json(d_url)["data"]
    w_resp = fetch_json(w_url)["data"]

    cnyes_d = {}
    for i, ts in enumerate(d_resp.get("t") or []):
        dt = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d")
        o, h, l, c = float(d_resp["o"][i]), float(d_resp["h"][i]), float(d_resp["l"][i]), float(d_resp["c"][i])
        v = int(round(float(d_resp["v"][i])))
        if v <= 0 or min(o, h, l, c) <= 0:
            continue
        # Ensure weekday only (skip any bogus Sunday artifacts from cnyes)
        if datetime.date.fromisoformat(dt).weekday() > 4:
            continue
        h = max(h, o, c)
        l = min(l, o, c)
        cnyes_d[dt] = {
            "date": dt,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": v,
        }

    cnyes_w = {}
    for i, ts in enumerate(w_resp.get("t") or []):
        dt = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d")
        d_obj = datetime.date.fromisoformat(dt)
        fri = (d_obj + datetime.timedelta(days=(4 - d_obj.weekday()))).isoformat()
        cnyes_w[fri] = {
            "cnyes_label": dt,
            "week_ending": fri,
            "open": float(w_resp["o"][i]),
            "high": float(w_resp["h"][i]),
            "low": float(w_resp["l"][i]),
            "close": float(w_resp["c"][i]),
            "volume": int(round(float(w_resp["v"][i]))),
        }

    return cnyes_d, cnyes_w, d_resp.get("quote") or {}


def resample_weekly_w_fri(daily_bars: list[dict]) -> list[dict]:
    """Resample Mon-Fri Daily OHLCV bars to Weekly bars using W-FRI convention."""
    buckets = defaultdict(list)
    for bar in daily_bars:
        d_obj = datetime.date.fromisoformat(bar["date"])
        assert 0 <= d_obj.weekday() <= 4, f"Non-weekday date found: {bar['date']}"
        fri = (d_obj + datetime.timedelta(days=(4 - d_obj.weekday()))).isoformat()
        buckets[fri].append(bar)

    weekly = []
    for fri in sorted(buckets.keys()):
        rows = buckets[fri]
        weekly.append({
            "date": fri,
            "open": rows[0]["open"],
            "high": max(r["high"] for r in rows),
            "low": min(r["low"] for r in rows),
            "close": rows[-1]["close"],
            "volume": sum(r["volume"] for r in rows),
            "trading_days": len(rows),
            "first_date": rows[0]["date"],
            "last_date": rows[-1]["date"],
        })
    return weekly


def determine_last_completed_week(weekly_bars: list[dict], last_completed_day: str, now_tw: datetime.datetime) -> str:
    """
    Determine the latest COMPLETED Weekly bar (W-FRI date) strictly without lookahead.
    A week ending Friday W is complete if:
      - today_tw > W (e.g., Saturday 06:00 or Monday 06:00 -> prior week W is completely finished), OR
      - today_tw == W and now_tw >= 13:45 and last_completed_day == W, OR
      - W <= last_completed_day and (next calendar day is after W).
    """
    today_tw = now_tw.date()
    completed_weeks = []
    for w in weekly_bars:
        w_fri = datetime.date.fromisoformat(w["date"])
        if w["first_date"] > last_completed_day:
            continue
        if today_tw > w_fri:
            completed_weeks.append(w["date"])
        elif today_tw == w_fri and (now_tw.hour > 13 or (now_tw.hour == 13 and now_tw.minute >= 45)):
            if w["last_date"] <= last_completed_day:
                completed_weeks.append(w["date"])
    if not completed_weeks:
        return weekly_bars[-2]["date"] if len(weekly_bars) >= 2 else weekly_bars[-1]["date"]
    return completed_weeks[-1]


def validate_bars(bars: list[dict], label: str) -> None:
    assert len(bars) > 0, f"{label}: empty!"
    prev_date = ""
    for b in bars:
        dt = b["date"]
        assert dt > prev_date, f"{label}: non-ascending or duplicate date {dt}"
        d_obj = datetime.date.fromisoformat(dt)
        assert 0 <= d_obj.weekday() <= 4, f"{label}: weekend date {dt}"
        o, h, l, c, v = b["open"], b["high"], b["low"], b["close"], b["volume"]
        assert l > 0 and o > 0 and h > 0 and c > 0, f"{label}: non-positive price on {dt}"
        assert l <= o <= h, f"{label}: open outside [low, high] on {dt}: {b}"
        assert l <= c <= h, f"{label}: close outside [low, high] on {dt}: {b}"
        assert v > 0, f"{label}: non-positive volume on {dt}"
        prev_date = dt


def write_ohlcv_csv(path: Path, bars: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["date", "open", "high", "low", "close", "volume"])
        for b in bars:
            writer.writerow([
                b["date"],
                f"{b['open']:.1f}" if b["open"] % 1 != 0 else f"{int(b['open'])}",
                f"{b['high']:.1f}" if b["high"] % 1 != 0 else f"{int(b['high'])}",
                f"{b['low']:.1f}" if b["low"] % 1 != 0 else f"{int(b['low'])}",
                f"{b['close']:.1f}" if b["close"] % 1 != 0 else f"{int(b['close'])}",
                int(b["volume"]),
            ])


def format_bar_for_json(b: dict) -> dict:
    return {
        "date": b["date"],
        "open": b["open"],
        "high": b["high"],
        "low": b["low"],
        "close": b["close"],
        "volume": int(b["volume"]),
    }


def main():
    parser = argparse.ArgumentParser(description="Fetch TXF official TAIFEX + live cnyes OHLCV data.")
    parser.add_argument("--full", action="store_true", help="Force full 2020-present rebuild from FinMind.")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    now_tw = datetime.datetime.now(TZ_TAIPEI)
    today_tw = now_tw.date()
    fetch_end = today_tw + datetime.timedelta(days=2)

    existing = [] if args.full else load_existing_daily_csv()
    if existing and existing[0]["date"] <= "2020-01-05":
        refresh_start = today_tw - datetime.timedelta(days=90)
        print(f"Incremental FinMind refresh ({refresh_start} .. {fetch_end})...")
        recent_fm = fetch_finmind_daily(refresh_start, fetch_end)
        # Keep only historical bars strictly before refresh_start, then merge fresh FinMind bars
        by_dt = {b["date"]: b for b in existing if b["date"] < refresh_start.isoformat()}
        for b in recent_fm:
            by_dt[b["date"]] = b
        daily_bars = [by_dt[k] for k in sorted(by_dt.keys())]
    else:
        print(f"Full FinMind fetch (2020-01-01 .. {fetch_end})...")
        daily_bars = fetch_finmind_daily(datetime.date(2020, 1, 1), fetch_end)

    print(f"  FinMind settled bars: {len(daily_bars)} ({daily_bars[0]['date']} .. {daily_bars[-1]['date']})")
    last_fm_date = daily_bars[-1]["date"]

    print("Fetching cnyes TWF:TXF:FUTURES recent Daily, Weekly, and live quote...")
    cnyes_d, cnyes_w, quote = fetch_cnyes_recent()
    print(f"  cnyes live quote: close={quote.get('6')}, high={quote.get('12')}, low={quote.get('13')}, prev_close={quote.get('21')}, vol={quote.get('800001')}")

    # Append live/in-progress cnyes session if strictly newer than FinMind's last settled date
    newer_cnyes = [cnyes_d[dt] for dt in sorted(cnyes_d.keys()) if dt > last_fm_date]
    appended_live_dates = []
    for bar in newer_cnyes:
        bar_copy = dict(bar)
        bar_copy["contract"] = "live"
        bar_copy["source"] = "cnyes_live_after_hours"
        daily_bars.append(bar_copy)
        appended_live_dates.append(bar["date"])
        print(f"  Appended live cnyes session: {bar}")

    validate_bars(daily_bars, "Daily")

    weekly_bars = resample_weekly_w_fri(daily_bars)
    validate_bars(weekly_bars, "Weekly")

    last_completed_week = determine_last_completed_week(weekly_bars, last_fm_date, now_tw)

    # Cross-validation stats against cnyes
    overlap_d = [b for b in daily_bars if b["date"] in cnyes_d and b["source"] == "finmind_taifex"]
    ohl_exact = sum(
        1 for b in overlap_d
        if (b["open"], b["high"], b["low"]) == (cnyes_d[b["date"]]["open"], cnyes_d[b["date"]]["high"], cnyes_d[b["date"]]["low"])
    )

    # Rolling 52-week range (365 days prior to latest bar)
    cutoff_52w = (datetime.date.fromisoformat(daily_bars[-1]["date"]) - datetime.timedelta(days=365)).isoformat()
    bars_52w = [b for b in daily_bars if b["date"] >= cutoff_52w]
    low_52w_bar = min(bars_52w, key=lambda b: b["low"])
    high_52w_bar = max(bars_52w, key=lambda b: b["high"])

    weekly_alignment = []
    for w in weekly_bars[-8:]:
        cw = cnyes_w.get(w["date"])
        weekly_alignment.append({
            "week_ending": w["date"],
            "our_ohlc": [w["open"], w["high"], w["low"], w["close"]],
            "cnyes_ohlc": [cw["open"], cw["high"], cw["low"], cw["close"]] if cw else None,
            "exact_ohlc_match": (
                cw is not None
                and [w["open"], w["high"], w["low"], w["close"]] == [cw["open"], cw["high"], cw["low"], cw["close"]]
            ),
        })

    write_ohlcv_csv(DAILY_CSV, daily_bars)
    write_ohlcv_csv(WEEKLY_CSV, weekly_bars)

    has_live_partial = len(appended_live_dates) > 0
    summary = {
        "instrument": "TXF (Taiwan Index Futures, 台指期近一, Front-Month Continuous Full-Session 夜盤+日盤)",
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_at_taipei": now_tw.strftime("%Y-%m-%d %H:%M:%S UTC+8"),
        "data_sources": {
            "primary_historical": {
                "provider": "FinMind API (Official TAIFEX TaiwanFuturesDaily, data_id=TX)",
                "url": "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanFuturesDaily&data_id=TX",
                "coverage": f"{daily_bars[0]['date']} to {last_fm_date}",
            },
            "live_latest_session_and_verification": {
                "provider": "cnyes (鉅亨網) Charting History API",
                "url": "https://ws.api.cnyes.com/ws/api/v1/charting/history?resolution=D&symbol=TWF:TXF:FUTURES&quote=1",
                "appended_live_dates": appended_live_dates,
                "has_incomplete_live_session": has_live_partial,
                "live_session_note": (
                    f"Appended live/after-hours cnyes session(s) {appended_live_dates} strictly after FinMind last settled date {last_fm_date}. "
                    "Treat as incomplete pre-open/night-session context only; exclude from backtesting and close-confirmed RVOL triggers."
                    if has_live_partial
                    else f"No newer live session beyond FinMind last settled date {last_fm_date}."
                ),
            },
        },
        "files": {
            "daily_csv": str(DAILY_CSV),
            "weekly_csv": str(WEEKLY_CSV),
            "summary_json": str(SUMMARY_JSON),
        },
        "daily_stats": {
            "row_count": len(daily_bars),
            "start_date": daily_bars[0]["date"],
            "end_date": daily_bars[-1]["date"],
            "last_completed_day": last_fm_date,
            "latest_live_session_date": daily_bars[-1]["date"],
            "has_incomplete_live_session": has_live_partial,
        },
        "weekly_stats": {
            "row_count": len(weekly_bars),
            "convention": "W-FRI (Mon-Fri trading weeks anchored to Friday week-ending date)",
            "start_date": weekly_bars[0]["date"],
            "end_date": weekly_bars[-1]["date"],
            "last_completed_week": last_completed_week,
            "has_in_progress_week": weekly_bars[-1]["date"] > last_completed_week,
        },
        "verification": {
            "cnyes_live_quote": {
                "symbol": quote.get("0"),
                "name": quote.get("200009"),
                "last_price": quote.get("6"),
                "day_low": quote.get("13"),
                "day_high": quote.get("12"),
                "prev_close": quote.get("21"),
                "volume": quote.get("800001"),
            },
            "our_latest_bar": format_bar_for_json(daily_bars[-1]),
            "matches_cnyes_live_quote": (
                daily_bars[-1]["close"] == quote.get("6")
                and daily_bars[-1]["high"] == quote.get("12")
                and daily_bars[-1]["low"] == quote.get("13")
            ),
            "range_52w": {
                "low": low_52w_bar["low"],
                "low_date": low_52w_bar["date"],
                "high": high_52w_bar["high"],
                "high_date": high_52w_bar["date"],
            },
            "cnyes_overlap_daily_ohl_exact_match": f"{ohl_exact}/{len(overlap_d)}",
            "cnyes_weekly_last_8_alignment": weekly_alignment,
        },
        "latest_10_daily_bars": [format_bar_for_json(b) for b in daily_bars[-10:]],
        "latest_8_weekly_bars": [format_bar_for_json(b) for b in weekly_bars[-8:]],
    }

    with open(SUMMARY_JSON, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print("\n=== VERIFICATION SUMMARY ===")
    print(f"Daily CSV : {DAILY_CSV} ({len(daily_bars)} rows, {daily_bars[0]['date']} .. {daily_bars[-1]['date']})")
    print(f"Weekly CSV: {WEEKLY_CSV} ({len(weekly_bars)} rows, {weekly_bars[0]['date']} .. {weekly_bars[-1]['date']})")
    print(f"Completed cutoffs: daily={last_fm_date}, weekly={last_completed_week}, live_partial={appended_live_dates}")
    print(f"cnyes overlap OHL exact match: {ohl_exact}/{len(overlap_d)}")
    print(f"Latest bar matches cnyes live quote: {summary['verification']['matches_cnyes_live_quote']}")


if __name__ == "__main__":
    main()
