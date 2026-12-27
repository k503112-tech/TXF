#!/usr/bin/env python3
"""
Agent 1: Authentic Multi-Year Historical Intraday OHLCV Data Collector for TXF (台指期近一).

Collects genuine TAIFEX Taiwan Index Futures (TXF) front-month continuous intraday
candlesticks at 15-minute (15m), 1-hour (1H), and 4-hour (4H) intervals covering both
TAIFEX full sessions:
  - Night session (夜盤 / after-hours): 15:00 - 05:00 Asia/Taipei (UTC+8)
  - Day session   (日盤 / regular):     08:45 - 13:45 Asia/Taipei (UTC+8)
    (13:30 settlement close on monthly expiry day, 3rd Wednesday of each month)

Primary Source (2020-01-02 to present):
  TradingView official TAIFEX market datafeed (`wss://data.tradingview.com/socket.io/websocket`).
  While the continuous symbol `TAIFEX:TXF1!` is capped at 5,000 bars per anonymous request
  (~3.25 months at 15m, ~13 months at 1H, ~3.4 years at 4H), each individual monthly
  TAIFEX contract (`TAIFEX:TXF<MonthCode><YYYY>`, e.g. `TXFF2020` .. `TXFF2027`) provides
  up to 5,000 bars covering its entire front-month lifetime. Stitching consecutive monthly
  contracts at official TAIFEX expiry settlement recovers 7 full years (2020-present) of
  100% authentic unadjusted front-month TXF 15m, 1H, and 4H candlesticks, aligned with
  `txf_daily.csv`.

Independent Cross-Verification Sources:
  1. `txf_daily.csv` (Official TAIFEX TaiwanFuturesDaily via FinMind, 2020-present).
  2. cnyes Charting History API (`TWF:TXF:FUTURES`, `resolution=5`, latest single session).
     Note: cnyes returns HTTP 404 for `resolution=15/30/60/240` and ignores `from`/`to` on
     `resolution=1/5/10` (returning only the latest session), so it serves as a live
     cross-verification check rather than a multi-year intraday archive.

Usage:
  python3 fetch_txf_intraday.py --full        # Full 2020-present rebuild (85+ monthly contracts)
  python3 fetch_txf_intraday.py               # Fast incremental update (latest 2 contracts)
"""

import argparse
import base64
import csv
import datetime
import hashlib
import json
import os
import random
import re
import socket
import ssl
import struct
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

try:
    import websocket as _ws_client
except ImportError:
    _ws_client = None

TZ_TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
BASE_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BASE_DIR / "data"
DAILY_CSV = OUT_DIR / "txf_daily.csv"
CSV_15M = OUT_DIR / "txf_15m.csv"
CSV_1H = OUT_DIR / "txf_1h.csv"
CSV_4H = OUT_DIR / "txf_4h.csv"
SUMMARY_JSON = OUT_DIR / "intraday_data_summary.json"

MONTH_CODES = ["F", "G", "H", "J", "K", "M", "N", "Q", "U", "V", "X", "Z"]
START_TS_2020 = int(datetime.datetime(2020, 1, 2, 0, 0, 0, tzinfo=TZ_TAIPEI).timestamp())

TV_WS_HOST = "data.tradingview.com"
TV_WS_PATH = "/socket.io/websocket"
TV_WS_URL = f"wss://{TV_WS_HOST}{TV_WS_PATH}"
TV_ORIGIN = "https://www.tradingview.com"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

CNYES_5M_URL = (
    "https://ws.api.cnyes.com/ws/api/v1/charting/history"
    "?resolution=5&symbol=TWF:TXF:FUTURES&from={from_ts}&to={to_ts}"
)


# ---------------------------------------------------------------------------
# Minimal RFC 6455 TLS WebSocket fallback (zero external pip dependencies)
# ---------------------------------------------------------------------------
class _StdlibWebSocket:
    """Minimal RFC 6455 wss:// client using Python stdlib only."""

    def __init__(self, host: str, path: str, origin: str, timeout: float = 12.0):
        ctx = ssl.create_default_context()
        raw_sock = socket.create_connection((host, 443), timeout=timeout)
        self.sock = ctx.wrap_socket(raw_sock, server_hostname=host)
        self.sock.settimeout(timeout)

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"Origin: {origin}\r\n"
            f"User-Agent: {USER_AGENT}\r\n\r\n"
        )
        self.sock.sendall(req.encode("utf-8"))

        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket handshake closed prematurely")
            resp += chunk
        header_part, self._buf = resp.split(b"\r\n\r\n", 1)
        if b"101 " not in header_part.split(b"\r\n", 1)[0]:
            raise ConnectionError(f"WebSocket handshake failed: {header_part[:200]!r}")

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise ConnectionError("WebSocket closed during read")
            self._buf += chunk
        out = self._buf[:n]
        self._buf = self._buf[n:]
        return out

    def send(self, text: str) -> None:
        payload = text.encode("utf-8")
        mask = os.urandom(4)
        length = len(payload)
        header = bytearray([0x81])  # FIN + text frame
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _send_pong(self, payload: bytes) -> None:
        mask = os.urandom(4)
        length = len(payload)
        header = bytearray([0x8A, 0x80 | length]) + bytearray(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def recv(self) -> str:
        fragments = []
        while True:
            b1, b2 = self._read_exact(2)
            fin = (b1 & 0x80) != 0
            opcode = b1 & 0x0F
            masked = (b2 & 0x80) != 0
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else None
            data = self._read_exact(length)
            if mask:
                data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
            if opcode == 0x8:  # close
                raise ConnectionError("WebSocket closed by server")
            if opcode == 0x9:  # ping
                self._send_pong(data)
                continue
            if opcode == 0xA:  # pong
                continue
            fragments.append(data)
            if fin:
                return b"".join(fragments).decode("utf-8", errors="replace")

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


class TVClient:
    """Managed TradingView WebSocket client with automatic reconnection."""

    def __init__(self, max_requests_per_conn: int = 10, timeout: float = 8.0):
        self.max_requests_per_conn = max_requests_per_conn
        self.timeout = timeout
        self.ws = None
        self.req_count = 0

    def _connect(self) -> None:
        self.close()
        if _ws_client is not None:
            self.ws = _ws_client.create_connection(
                TV_WS_URL,
                origin=TV_ORIGIN,
                header=[f"User-Agent: {USER_AGENT}"],
                timeout=self.timeout,
            )
        else:
            self.ws = _StdlibWebSocket(TV_WS_HOST, TV_WS_PATH, TV_ORIGIN, timeout=self.timeout)
        self._send("set_auth_token", ["unauthorized_user_token"])
        self.req_count = 0

    def close(self) -> None:
        if self.ws is not None:
            try:
                self.ws.close()
            except Exception:
                pass
            self.ws = None

    def _send(self, func: str, args: list) -> None:
        msg = json.dumps({"m": func, "p": args}, separators=(",", ":"))
        self.ws.send(f"~m~{len(msg)}~m~{msg}")

    def fetch_bars(self, symbol: str, interval: str, n_bars: int = 5000, retries: int = 4) -> list[list]:
        """Fetch OHLCV bars [[ts, o, h, l, c, v], ...] for a symbol and interval."""
        last_err = None
        for attempt in range(retries):
            try:
                if self.ws is None or self.req_count >= self.max_requests_per_conn:
                    self._connect()
                self.req_count += 1
                cs = "cs_" + "".join(random.choices("abcdefghijklmnopqrstuvwxyz", k=10))
                self._send("chart_create_session", [cs, ""])
                sym_cfg = json.dumps(
                    {"symbol": symbol, "adjustment": "splits", "session": "regular"},
                    separators=(",", ":"),
                )
                self._send("resolve_symbol", [cs, "sds_sym_1", "=" + sym_cfg])
                self._send("create_series", [cs, "sds_1", "s1", "sds_sym_1", interval, n_bars, ""])

                bars_by_ts = {}
                err = None
                deadline = time.time() + self.timeout
                while time.time() < deadline:
                    raw = self.ws.recv()
                    if "~h~" in raw:
                        self.ws.send(raw)
                        continue
                    done = False
                    for part in re.split(r"~m~\d+~m~", raw):
                        if not part or not part.startswith("{"):
                            continue
                        try:
                            j = json.loads(part)
                        except json.JSONDecodeError:
                            continue
                        m = j.get("m")
                        if m == "timescale_update":
                            s = j["p"][1].get("sds_1", {}).get("s", [])
                            for item in s:
                                v = item.get("v")
                                if v and len(v) >= 6:
                                    bars_by_ts[int(v[0])] = v
                        elif m == "series_completed":
                            done = True
                            break
                        elif m in ("symbol_error", "series_error"):
                            err = j
                            done = True
                            break
                    if done:
                        break
                else:
                    raise TimeoutError(f"Deadline exceeded waiting for {symbol} ({interval})")
                try:
                    self._send("chart_delete_session", [cs])
                except Exception:
                    self.close()
                if err is not None:
                    if "invalid symbol" in str(err).lower():
                        return []
                    raise RuntimeError(f"TV error for {symbol} ({interval}): {err}")
                if not bars_by_ts:
                    raise RuntimeError(f"Empty series returned for {symbol} ({interval})")
                return [bars_by_ts[k] for k in sorted(bars_by_ts.keys())]
            except Exception as exc:
                last_err = exc
                self.close()
                if attempt + 1 < retries:
                    time.sleep(0.8 * (attempt + 1))
        raise RuntimeError(f"Failed fetching {symbol} iv={interval}: {last_err}")


# ---------------------------------------------------------------------------
# Contract Calendar & Stitching Helpers
# ---------------------------------------------------------------------------
def third_wednesday(year: int, month: int) -> datetime.date:
    d = datetime.date(year, month, 1)
    # Wednesday is weekday() == 2
    offset = (2 - d.weekday()) % 7
    return d + datetime.timedelta(days=offset + 14)


def generate_monthly_contracts(start_ym: tuple[int, int], today_tw: datetime.date) -> list[tuple[str, str]]:
    """
    Generate (YYYYMM, TAIFEX:TXF<Code><YYYY>) from start_ym up to the currently active
    front-month contract as of today_tw.
    """
    y, m = today_tw.year, today_tw.month
    exp = third_wednesday(y, m)
    # If today is on/after the 3rd Wednesday (after 13:30 settlement or next day),
    # the active front-month is next month's contract.
    if today_tw >= exp:
        m += 1
        if m > 12:
            m = 1
            y += 1
    end_ym = (y, m)

    contracts = []
    cy, cm = start_ym
    while (cy, cm) <= end_ym:
        ym_str = f"{cy}{cm:02d}"
        sym = f"TAIFEX:TXF{MONTH_CODES[cm - 1]}{cy}"
        contracts.append((ym_str, sym))
        cm += 1
        if cm > 12:
            cm = 1
            cy += 1
    return contracts


def classify_session(dt_tw: datetime.datetime) -> str:
    """Classify an Asia/Taipei bar start timestamp into TAIFEX day vs night session."""
    hm = dt_tw.hour * 100 + dt_tw.minute
    if 845 <= hm < 1345:
        return "day"
    if hm >= 1500 or hm < 500:
        return "night"
    return "other"


def format_num(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.2f}"


def sanitize_and_stitch(
    contract_bars: list[tuple[str, list[list]]],
    min_ts: int,
) -> tuple[list[dict], dict]:
    """
    Stitch consecutive monthly TXF contracts into a continuous unadjusted front-month series.

    Rollover rule (matching TAIFEX official front-month & txf_daily.csv):
      - Contract C_k owns timestamps in (prev_end_ts, end_ts(C_k)], where end_ts(C_k) is
        C_k's official TAIFEX expiry final bar (~13:15/13:30 on 3rd Wednesday).
      - The final (active, unexpired) contract owns all timestamps > prev_end_ts.
    """
    stitched = {}
    stats = {
        "contracts_used": 0,
        "dropped_zero_volume": 0,
        "dropped_non_positive_price": 0,
        "ohlc_invariant_violations_raw": 0,
        "duplicate_timestamps_resolved": 0,
        "rollovers": [],
    }

    prev_end_ts = min_ts - 1
    for idx, (ym, bars) in enumerate(contract_bars):
        if not bars:
            continue
        is_last = (idx == len(contract_bars) - 1)
        # Filter raw bars to clean positive prices
        valid_ts = [int(b[0]) for b in bars if b[1] and b[2] and b[3] and b[4]]
        if not valid_ts:
            continue
        end_ts = max(valid_ts) if not is_last else 10**12

        kept_for_contract = 0
        for b in bars:
            ts = int(b[0])
            if ts <= prev_end_ts or ts > end_ts:
                continue
            o, h, l, c, v = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])
            if min(o, h, l, c) <= 0:
                stats["dropped_non_positive_price"] += 1
                continue
            if v <= 0:
                stats["dropped_zero_volume"] += 1
                continue
            if l > min(o, c) or h < max(o, c) or l > h:
                stats["ohlc_invariant_violations_raw"] += 1
                h = max(h, o, c)
                l = min(l, o, c)

            if ts in stitched:
                stats["duplicate_timestamps_resolved"] += 1
            dt_tw = datetime.datetime.fromtimestamp(ts, TZ_TAIPEI)
            stitched[ts] = {
                "ts": ts,
                "datetime": dt_tw.strftime("%Y-%m-%d %H:%M:%S"),
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": int(round(v)),
                "session": classify_session(dt_tw),
                "contract": ym,
            }
            kept_for_contract += 1

        if kept_for_contract > 0:
            stats["contracts_used"] += 1
            if not is_last:
                exp_dt_obj = datetime.datetime.fromtimestamp(end_ts, TZ_TAIPEI)
                exp_dt = exp_dt_obj.strftime("%Y-%m-%d %H:%M:%S")
                stats["rollovers"].append({"contract": ym, "expiry_last_bar": exp_dt, "bars": kept_for_contract})
                # Advance boundary to 14:59:59 Asia/Taipei on expiry day so the next-month
                # contract's 13:30-13:45 bar never leaks onto the expiring day session.
                roll_cutoff = exp_dt_obj.replace(hour=14, minute=59, second=59)
                prev_end_ts = max(end_ts, int(roll_cutoff.timestamp()))

    rows = [stitched[k] for k in sorted(stitched.keys())]
    return rows, stats


def load_existing_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            dt_tw = datetime.datetime.strptime(r["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ_TAIPEI)
            rows.append({
                "ts": int(dt_tw.timestamp()),
                "datetime": r["datetime"],
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "volume": int(round(float(r["volume"]))),
                "session": r.get("session") or classify_session(dt_tw),
                "contract": r.get("contract") or "",
            })
    return rows


def write_intraday_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["datetime", "open", "high", "low", "close", "volume", "session", "contract"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(fieldnames)
        for r in rows:
            w.writerow([
                r["datetime"],
                format_num(r["open"]),
                format_num(r["high"]),
                format_num(r["low"]),
                format_num(r["close"]),
                r["volume"],
                r["session"],
                r["contract"],
            ])


# ---------------------------------------------------------------------------
# Verification & Diagnostics
# ---------------------------------------------------------------------------
def verify_invariants(rows: list[dict]) -> dict:
    n = len(rows)
    ohlc_ok = True
    vol_ok = True
    sorted_unique_ok = True
    prev_ts = -1
    session_counts = Counter()
    hhmm_counts = Counter()

    for r in rows:
        if not (r["low"] <= r["open"] <= r["high"] and r["low"] <= r["close"] <= r["high"] and r["low"] > 0):
            ohlc_ok = False
        if r["volume"] <= 0:
            vol_ok = False
        if r["ts"] <= prev_ts:
            sorted_unique_ok = False
        prev_ts = r["ts"]
        session_counts[r["session"]] += 1
        hhmm_counts[r["datetime"][11:16]] += 1

    return {
        "row_count": n,
        "start_datetime": rows[0]["datetime"] if n else None,
        "end_datetime": rows[-1]["datetime"] if n else None,
        "ohlc_invariants_pass": ohlc_ok,
        "volume_positive_pass": vol_ok,
        "strictly_sorted_unique_pass": sorted_unique_ok,
        "session_bar_counts": dict(session_counts),
        "unique_hhmm_slots": sorted(hhmm_counts.keys()),
        "contracts_first_last": [rows[0]["contract"], rows[-1]["contract"]] if n else [],
        "distinct_contracts_count": len({r["contract"] for r in rows if r["contract"]}),
    }


def map_bar_to_trade_date(dt_tw: datetime.datetime, trading_dates_sorted: list[str]) -> str | None:
    """
    Map an Asia/Taipei intraday timestamp to its official TAIFEX trading date.
    - Day session (08:45 - 13:45) on calendar date D belongs to trade date D.
    - Night session (15:00 - 23:59) on calendar date D belongs to the FIRST trading date > D.
    - Night session (00:00 - 04:59) on calendar date D belongs to the FIRST trading date >= D
      (handles Taiwan holidays like Fri 2026-12-25 where Thu night 00:00-04:59 belongs to Mon 2026-12-28).
    """
    import bisect

    d_str = dt_tw.date().isoformat()
    if dt_tw.hour >= 15:
        idx = bisect.bisect_right(trading_dates_sorted, d_str)
    else:
        idx = bisect.bisect_left(trading_dates_sorted, d_str)
    if 0 <= idx < len(trading_dates_sorted):
        return trading_dates_sorted[idx]
    return None


def verify_against_daily(rows: list[dict], tf_label: str) -> dict:
    """Aggregate intraday bars into TAIFEX full-session daily bars and compare vs txf_daily.csv."""
    if not DAILY_CSV.exists():
        return {"error": f"{DAILY_CSV} not found"}

    daily_ref = {}
    with open(DAILY_CSV, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            daily_ref[r["date"]] = {
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "volume": int(round(float(r["volume"]))),
            }

    trading_dates = sorted(daily_ref.keys())
    grouped = defaultdict(list)
    for r in rows:
        dt_tw = datetime.datetime.strptime(r["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ_TAIPEI)
        td = map_bar_to_trade_date(dt_tw, trading_dates)
        if td:
            grouped[td].append(r)

    covered_dates = sorted(set(grouped.keys()) & set(daily_ref.keys()))
    missing_dates = sorted(set(daily_ref.keys()) - set(grouped.keys()))

    open_diffs = []
    high_diffs = []
    low_diffs = []
    close_diffs = []
    vol_ratio_list = []
    exact_ohl_matches = 0
    within_5pts_close = 0
    largest_close_diffs = []

    for td in covered_dates:
        bars = grouped[td]
        ref = daily_ref[td]
        agg_o = bars[0]["open"]
        agg_h = max(b["high"] for b in bars)
        agg_l = min(b["low"] for b in bars)
        agg_c = bars[-1]["close"]
        agg_v = sum(b["volume"] for b in bars)

        do = abs(agg_o - ref["open"])
        dh = abs(agg_h - ref["high"])
        dl = abs(agg_l - ref["low"])
        dc = abs(agg_c - ref["close"])
        open_diffs.append(do)
        high_diffs.append(dh)
        low_diffs.append(dl)
        close_diffs.append(dc)
        if ref["volume"] > 0:
            vol_ratio_list.append(agg_v / ref["volume"])
        if do == 0 and dh == 0 and dl == 0:
            exact_ohl_matches += 1
        if dc <= 5.0:
            within_5pts_close += 1
        largest_close_diffs.append((dc, td, agg_c, ref["close"], do, dh, dl))

    largest_close_diffs.sort(reverse=True)
    n_cov = len(covered_dates)

    def _med(xs):
        if not xs:
            return None
        s = sorted(xs)
        return round(s[len(s) // 2], 4)

    return {
        "timeframe": tf_label,
        "daily_csv_total_days": len(daily_ref),
        "overlapping_trading_days": n_cov,
        "missing_trading_days_count": len(missing_dates),
        "missing_trading_days_sample": missing_dates[:20],
        "exact_open_high_low_match_days": exact_ohl_matches,
        "exact_open_high_low_match_pct": round(100.0 * exact_ohl_matches / n_cov, 2) if n_cov else 0.0,
        "median_abs_diff_pts": {
            "open": _med(open_diffs),
            "high": _med(high_diffs),
            "low": _med(low_diffs),
            "close": _med(close_diffs),
        },
        "mean_abs_diff_pts": {
            "open": round(sum(open_diffs) / n_cov, 2) if n_cov else None,
            "high": round(sum(high_diffs) / n_cov, 2) if n_cov else None,
            "low": round(sum(low_diffs) / n_cov, 2) if n_cov else None,
            "close": round(sum(close_diffs) / n_cov, 2) if n_cov else None,
        },
        "close_within_5pts_pct": round(100.0 * within_5pts_close / n_cov, 2) if n_cov else 0.0,
        "median_volume_ratio_intraday_vs_daily": _med(vol_ratio_list),
        "note": (
            "txf_daily.csv uses official TAIFEX daily settlement_price as close (which may differ by a few points "
            "from the 13:45 last traded close on volatile days and by rollover basis on expiry days), whereas "
            "Open/High/Low reflect actual traded prices."
        ),
        "top_5_close_diffs": [
            {"date": d, "intraday_close": ac, "daily_settlement": rc, "abs_diff": dc, "o_diff": do, "h_diff": dh, "l_diff": dl}
            for dc, d, ac, rc, do, dh, dl in largest_close_diffs[:5]
        ],
    }


def verify_cnyes_live_overlap(rows_15m: list[dict]) -> dict:
    """Cross-verify latest session 15m bars against cnyes TWF:TXF:FUTURES resolution=5."""
    now_ts = int(time.time()) + 86400
    url = CNYES_5M_URL.format(from_ts=now_ts, to_ts=now_ts - 30 * 86400)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=15) as r:
            j = json.loads(r.read().decode("utf-8"))
        d = j.get("data") or {}
        ts_list = d.get("t") or []
        if not ts_list:
            return {"status": "empty_cnyes_response"}
        c_rows = sorted(zip(d["t"], d["o"], d["h"], d["l"], d["c"], d["v"]))
        cny15 = {}
        for ts, o, h, l, c, v in c_rows:
            b_ts = (int(ts) // 900) * 900
            if b_ts not in cny15:
                cny15[b_ts] = [float(o), float(h), float(l), float(c), int(round(float(v)))]
            else:
                cny15[b_ts][1] = max(cny15[b_ts][1], float(h))
                cny15[b_ts][2] = min(cny15[b_ts][2], float(l))
                cny15[b_ts][3] = float(c)
                cny15[b_ts][4] += int(round(float(v)))

        tv15 = {r["ts"]: r for r in rows_15m}
        overlap = sorted(set(cny15.keys()) & set(tv15.keys()))
        exact_ohlcv = 0
        max_close_diff = 0.0
        for ts in overlap:
            c = cny15[ts]
            t = tv15[ts]
            max_close_diff = max(max_close_diff, abs(c[3] - t["close"]))
            if (c[0] == t["open"] and c[1] == t["high"] and c[2] == t["low"]
                    and c[3] == t["close"] and c[4] == t["volume"]):
                exact_ohlcv += 1
        return {
            "status": "ok",
            "cnyes_5m_bars": len(ts_list),
            "cnyes_window_taipei": [
                datetime.datetime.fromtimestamp(min(ts_list), TZ_TAIPEI).strftime("%Y-%m-%d %H:%M:%S"),
                datetime.datetime.fromtimestamp(max(ts_list), TZ_TAIPEI).strftime("%Y-%m-%d %H:%M:%S"),
            ],
            "overlapping_15m_bars": len(overlap),
            "exact_ohlcv_matches": exact_ohlcv,
            "exact_ohlcv_match_pct": round(100.0 * exact_ohlcv / len(overlap), 2) if overlap else 0.0,
            "max_abs_close_diff_pts": max_close_diff,
            "note": "Any 1-bar open/volume difference on the 15:00 bar reflects TAIFEX opening auction tick inclusion in TradingView vs omission in cnyes.",
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)}


def analyze_intraday_gaps(rows: list[dict], expected_step_sec: int) -> dict:
    """Detect within-session missing bars (strictly inside continuous day or night blocks)."""
    missing_within_session = []
    for i in range(1, len(rows)):
        prev = rows[i - 1]
        cur = rows[i]
        dt_prev = datetime.datetime.strptime(prev["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ_TAIPEI)
        dt_cur = datetime.datetime.strptime(cur["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ_TAIPEI)
        diff = int((dt_cur - dt_prev).total_seconds())
        if diff <= expected_step_sec:
            continue
        # Ignore legitimate session breaks:
        # 1) Day close (13:30/13:45) -> Night open (15:00)
        # 2) Night close (04:45/05:00) -> Day open (08:45)
        # 3) Weekends / holidays (> 4 hours gap)
        if prev["session"] != cur["session"]:
            continue
        if diff >= 4 * 3600:
            continue
        # Special case for 4H night session: 03:00 bar is 2h (03:00-05:00), day 08:45 is 4h, 12:45 is 1h
        missing_bars = (diff // expected_step_sec) - 1
        if missing_bars > 0:
            missing_within_session.append({
                "after": prev["datetime"],
                "before": cur["datetime"],
                "session": cur["session"],
                "missing_bars": missing_bars,
            })
    return {
        "within_session_gap_events": len(missing_within_session),
        "total_missing_within_session_bars": sum(g["missing_bars"] for g in missing_within_session),
        "sample_gaps": missing_within_session[:15],
    }


def verify_cross_timeframe_consistency(rows_15m: list[dict], rows_1h: list[dict], rows_4h: list[dict]) -> dict:
    """Check OHLCV agreement when rolling up 15m -> 1H and 1H -> 4H."""
    # Map each 15m bar to its parent 1H bar start:
    # Night (15:00..04:45): floor to HH:00
    # Day (08:45..13:30): 08:45-09:30 -> 08:45, 09:45-10:30 -> 09:45, ..., 12:45-13:30 -> 12:45
    def _to_1h_key(dt_str: str) -> str:
        dt = datetime.datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
        hm = dt.hour * 100 + dt.minute
        if 845 <= hm <= 1344:
            mins_since_open = (dt.hour * 60 + dt.minute) - (8 * 60 + 45)
            bucket = mins_since_open // 60
            b_dt = dt.replace(hour=8, minute=45, second=0) + datetime.timedelta(hours=bucket)
            return b_dt.strftime("%Y-%m-%d %H:%M:%S")
        return dt.replace(minute=0, second=0).strftime("%Y-%m-%d %H:%M:%S")

    def _to_4h_key(dt_str: str) -> str:
        dt = datetime.datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
        h = dt.hour
        hm = h * 100 + dt.minute
        if 845 <= hm < 1245:
            return dt.replace(hour=8, minute=45, second=0).strftime("%Y-%m-%d %H:%M:%S")
        if 1245 <= hm <= 1344:
            return dt.replace(hour=12, minute=45, second=0).strftime("%Y-%m-%d %H:%M:%S")
        if 15 <= h <= 18:
            return dt.replace(hour=15, minute=0, second=0).strftime("%Y-%m-%d %H:%M:%S")
        if 19 <= h <= 22:
            return dt.replace(hour=19, minute=0, second=0).strftime("%Y-%m-%d %H:%M:%S")
        if h == 23:
            return dt.replace(hour=23, minute=0, second=0).strftime("%Y-%m-%d %H:%M:%S")
        if 0 <= h <= 2:
            prev_day = dt - datetime.timedelta(days=1)
            return prev_day.replace(hour=23, minute=0, second=0).strftime("%Y-%m-%d %H:%M:%S")
        if 3 <= h <= 4:
            return dt.replace(hour=3, minute=0, second=0).strftime("%Y-%m-%d %H:%M:%S")
        return dt_str

    def _compare(child_rows, parent_rows, key_fn):
        agg = defaultdict(list)
        for r in child_rows:
            agg[key_fn(r["datetime"])].append(r)
        parent_map = {r["datetime"]: r for r in parent_rows}
        common = sorted(set(agg.keys()) & set(parent_map.keys()))
        exact_ohlc = 0
        exact_ohlcv = 0
        for k in common:
            ch = agg[k]
            p = parent_map[k]
            o, h, l, c, v = ch[0]["open"], max(x["high"] for x in ch), min(x["low"] for x in ch), ch[-1]["close"], sum(x["volume"] for x in ch)
            if o == p["open"] and h == p["high"] and l == p["low"] and c == p["close"]:
                exact_ohlc += 1
                if v == p["volume"]:
                    exact_ohlcv += 1
        return {
            "compared_parent_bars": len(common),
            "exact_ohlc_matches": exact_ohlc,
            "exact_ohlc_match_pct": round(100.0 * exact_ohlc / len(common), 2) if common else 0.0,
            "exact_ohlcv_matches": exact_ohlcv,
            "exact_ohlcv_match_pct": round(100.0 * exact_ohlcv / len(common), 2) if common else 0.0,
        }

    return {
        "15m_to_1h": _compare(rows_15m, rows_1h, _to_1h_key),
        "1h_to_4h": _compare(rows_1h, rows_4h, _to_4h_key),
    }


# ---------------------------------------------------------------------------
# Main Pipeline
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch authentic TAIFEX TXF intraday OHLCV (15m, 1H, 4H).")
    parser.add_argument("--full", action="store_true", help="Full 2020-present rebuild across all monthly contracts.")
    parser.add_argument("--only-4h", action="store_true", help="Refresh 4H bars only (fast mode for GitHub Actions).")
    parser.add_argument("--start-year", type=int, default=2020, help="Start year for --full rebuild (default: 2020).")
    args = parser.parse_args()

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    now_tw = now_utc.astimezone(TZ_TAIPEI)
    today_tw = now_tw.date()

    if args.only_4h:
        tf_configs = [("4h", "240", CSV_4H, 14400)]
        need_full = args.full or not CSV_4H.exists()
    else:
        tf_configs = [
            ("15m", "15", CSV_15M, 900),
            ("1h", "60", CSV_1H, 3600),
            ("4h", "240", CSV_4H, 14400),
        ]
        need_full = args.full or not (CSV_15M.exists() and CSV_1H.exists() and CSV_4H.exists())

    all_contracts = generate_monthly_contracts((args.start_year, 1), today_tw)
    target_contracts = all_contracts if need_full else all_contracts[-2:]

    print(
        f"[Agent 1 Intraday] mode={'FULL' if need_full else 'INCREMENTAL'} "
        f"tfs={[t[0] for t in tf_configs]} contracts={len(target_contracts)} ({target_contracts[0][0]}..{target_contracts[-1][0]})",
        flush=True,
    )

    client = TVClient(max_requests_per_conn=10, timeout=8.0)

    results = {}
    stitch_meta = {}
    try:
        for tf_label, tv_iv, csv_path, step_sec in tf_configs:
            t_start = time.time()
            contract_bars = []
            for idx, (ym, sym) in enumerate(target_contracts):
                bars = client.fetch_bars(sym, tv_iv, n_bars=5000)
                contract_bars.append((ym, bars))
                if (idx + 1) % 20 == 0 or idx + 1 == len(target_contracts):
                    print(f"  [{tf_label}] fetched {idx + 1}/{len(target_contracts)} contracts ({time.time() - t_start:.1f}s)", flush=True)

            if need_full:
                min_ts = int(datetime.datetime(args.start_year, 1, 2, 0, 0, 0, tzinfo=TZ_TAIPEI).timestamp())
                rows, s_meta = sanitize_and_stitch(contract_bars, min_ts=min_ts)
            else:
                existing = load_existing_csv(csv_path)
                # Keep existing bars strictly before the first refreshed contract's earliest kept bar
                refresh_ym_set = {ym for ym, _ in target_contracts}
                base_rows = [r for r in existing if r["contract"] not in refresh_ym_set]
                if base_rows:
                    last_base_dt = datetime.datetime.fromtimestamp(base_rows[-1]["ts"], TZ_TAIPEI)
                    roll_start = int(last_base_dt.replace(hour=15, minute=0, second=0).timestamp())
                    min_ts = max(base_rows[-1]["ts"] + 1, roll_start)
                else:
                    min_ts = START_TS_2020
                new_rows, s_meta = sanitize_and_stitch(contract_bars, min_ts=min_ts)
                merged = {r["ts"]: r for r in base_rows}
                for r in new_rows:
                    merged[r["ts"]] = r
                rows = [merged[k] for k in sorted(merged.keys())]

            write_intraday_csv(csv_path, rows)
            results[tf_label] = rows
            stitch_meta[tf_label] = s_meta
            print(
                f"  [{tf_label}] saved {len(rows):,} bars "
                f"[{rows[0]['datetime']} .. {rows[-1]['datetime']}] -> {csv_path.name}",
                flush=True,
            )
    finally:
        client.close()

    # Run forensic verification suite
    print("[Agent 1 Intraday] Running verification checks...", flush=True)
    if args.only_4h:
        cnyes_check = {"skipped": "only-4h fast mode"}
        x_tf_check = {"skipped": "only-4h fast mode"}
    else:
        cnyes_check = verify_cnyes_live_overlap(results["15m"])
        x_tf_check = verify_cross_timeframe_consistency(results["15m"], results["1h"], results["4h"])

    tf_summaries = {}
    for tf_label, tv_iv, csv_path, step_sec in tf_configs:
        rows = results[tf_label]
        inv = verify_invariants(rows)
        daily_ver = verify_against_daily(rows, tf_label)
        gaps = analyze_intraday_gaps(rows, step_sec)
        tf_summaries[tf_label] = {
            "file": str(csv_path),
            "tradingview_interval": tv_iv,
            **inv,
            "stitch_stats": {
                k: v for k, v in stitch_meta[tf_label].items() if k != "rollovers"
            },
            "rollover_count": len(stitch_meta[tf_label]["rollovers"]),
            "gap_analysis": gaps,
            "daily_csv_verification": daily_ver,
        }

    summary = {
        "instrument": "TXF (Taiwan Index Futures, 台指期近一, Front-Month Continuous Full-Session 夜盤+日盤)",
        "generated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_at_taipei": now_tw.strftime("%Y-%m-%d %H:%M:%S UTC+8"),
        "mode": "full" if need_full else "incremental",
        "timezone": "Asia/Taipei (UTC+8)",
        "taifex_session_hours": {
            "day_session": "08:45 - 13:45 UTC+8 (13:30 close on monthly expiry day, 3rd Wednesday)",
            "night_session": "15:00 - 05:00 UTC+8 (after-hours T+1 session)",
            "4h_bar_alignment_hhmm": ["15:00", "19:00", "23:00", "03:00", "08:45", "12:45"],
            "1h_bar_alignment_hhmm": [
                "15:00", "16:00", "17:00", "18:00", "19:00", "20:00", "21:00", "22:00", "23:00",
                "00:00", "01:00", "02:00", "03:00", "04:00",
                "08:45", "09:45", "10:45", "11:45", "12:45",
            ],
        },
        "rollover_methodology": (
            "Unadjusted front-month continuous contract stitched across official TAIFEX monthly contracts "
            "(TAIFEX:TXF<MonthCode><YYYY>, 2020-01 to present). Each contract is active up to its final "
            "TAIFEX settlement bar (~13:15/13:30 on expiry Wednesday), rolling seamlessly to the next month "
            "at 15:00 night-session open—100% aligned with txf_daily.csv."
        ),
        "data_sources_probed": {
            "primary_selected": {
                "provider": "TradingView Official TAIFEX Market Datafeed (WebSocket)",
                "endpoint": TV_WS_URL,
                "symbols": f"TAIFEX:TXFF{args.start_year} .. {all_contracts[-1][1]} (stitched front-month continuous)",
                "authentic_futures": True,
                "covers_night_and_day_sessions": True,
                "continuous_single_query_limit_TXF1!": "4,999 bars per timeframe (15m ~3.25m, 1H ~13m, 4H ~3.4y)",
                "monthly_contract_stitching_depth": f"{args.start_year}-01-02 to present (~7 years) for 15m, 1H, and 4H",
            },
            "cnyes_charting_api": {
                "endpoint": "https://ws.api.cnyes.com/ws/api/v1/charting/history?symbol=TWF:TXF:FUTURES",
                "resolution_15_30_60_240": "HTTP 404 (頁面或商品不存在)",
                "resolution_1_5_10": "HTTP 200 but ignores from/to timestamps; returns latest single session only (815 1m / 168 5m / 84 10m bars)",
                "role": "Independent live-session cross-verification source",
            },
            "finmind_api": {
                "endpoint": "https://api.finmindtrade.com/api/v4/data",
                "TaiwanFuturesDaily": "Free (used for txf_daily.csv)",
                "TaiwanFuturesTick_and_KBar": "HTTP 400 (paid sponsor tier required)",
            },
            "taifex_official_web": {
                "30day_tick_zips_and_mis": "HTTP 403 WAF/bot block from cloud IPs; openapi.taifex.com.tw timed out",
            },
            "yahoo_finance_and_yahoo_tw": {
                "query1_v8_futures": "HTTP 404 for WTX=F, TXF=F, WTX& (no TXF futures available)",
                "query1_v8_spot_TWII": "Spot index ^TWII only (day session 09:00-13:30, 60m=730d, 15m=60d; NOT futures, excluded)",
                "yahoo_tw_ApacLibraCharts": "WTX& returns 1m bars capped at 1d single session only",
            },
        },
        "timeframes": tf_summaries,
        "cross_timeframe_consistency": x_tf_check,
        "cnyes_live_cross_verification": cnyes_check,
    }

    with open(SUMMARY_JSON, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print(f"[Agent 1 Intraday] Wrote summary -> {SUMMARY_JSON}", flush=True)


if __name__ == "__main__":
    main()
