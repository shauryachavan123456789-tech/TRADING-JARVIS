"""Download XAUUSD M1 bid candles from Dukascopy's free datafeed.

Writes one file per year to the output folder: XAUUSD_M1_<year>.csv.gz with
columns ts (UTC epoch seconds), open, high, low, close, volume.

    python lab/scripts/download_dukascopy.py --from 2018-01-01 --to 2026-10-31 --out lab/data

Uses only the Python standard library. Years that already have a file are
skipped unless you pass --force (the current year is always refreshed).
"""
import argparse
import csv
import datetime as dt
import gzip
import lzma
import os
import struct
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

URL = "https://datafeed.dukascopy.com/datafeed/{sym}/{y}/{m:02d}/{d:02d}/BID_candles_min_1.bi5"
RECORD = struct.Struct(">5if")  # seconds from day start, 4 price ints, volume


def fetch(day, symbol, retries=4):
    url = URL.format(sym=symbol, y=day.year, m=day.month - 1, d=day.day)  # Dukascopy months are 0-based
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "xauusd-strategy-lab/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
            return day, (lzma.decompress(raw) if raw else b"")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return day, b""
        except Exception:
            pass
        time.sleep(5 * (attempt + 1))
    print(f"  gave up on {day}", file=sys.stderr)
    return day, None


def decode(day, blob):
    """Return rows of (ts, f1, f2, f3, f4, volume) with raw integer prices."""
    base = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp())
    rows = []
    for off in range(0, len(blob) - RECORD.size + 1, RECORD.size):
        t, a, b, c, d, v = RECORD.unpack_from(blob, off)
        rows.append((base + t, a, b, c, d, v))
    return rows


def pick_layout(rows):
    """Dukascopy candles are usually open, close, low, high. Check rather than trust."""
    def ok(o, h, l, c):
        return l <= min(o, c) and h >= max(o, c)
    occh = sum(ok(r[1], r[4], r[3], r[2]) for r in rows)   # open, close, low, high
    ohlc = sum(ok(r[1], r[2], r[3], r[4]) for r in rows)   # open, high, low, close
    return "OCLH" if occh >= ohlc else "OHLC"


def pick_scale(rows, layout):
    closes = sorted((r[2] if layout == "OCLH" else r[4]) for r in rows[:: max(1, len(rows) // 500)])
    med = closes[len(closes) // 2]
    for scale in (1000, 100, 10000, 100000, 10):
        if 200 <= med / scale <= 20000:
            return scale
    return 1000


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="start", default="2018-01-01")
    ap.add_argument("--to", dest="end", default=dt.date.today().isoformat())
    ap.add_argument("--out", default="lab/data")
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    start, end = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    os.makedirs(a.out, exist_ok=True)
    this_year = dt.date.today().year

    for year in range(start.year, end.year + 1):
        path = os.path.join(a.out, f"{a.symbol}_M1_{year}.csv.gz")
        if os.path.exists(path) and not a.force and year != this_year:
            print(f"{year}: already downloaded, skipping")
            continue
        first, last = max(start, dt.date(year, 1, 1)), min(end, dt.date(year, 12, 31))
        days = [first + dt.timedelta(n) for n in range((last - first).days + 1)]
        days = [d for d in days if d.weekday() != 5]  # no Saturday trading
        t0 = time.time()
        with ThreadPoolExecutor(a.threads) as pool:
            blobs = sorted(pool.map(lambda d: fetch(d, a.symbol), days))
        failed = [day for day, blob in blobs if blob is None]
        if failed:
            print(f"{year}: {len(failed)} days failed, file not written. The server may be rate-limiting; try again later.")
            continue
        rows = [r for day, blob in blobs for r in decode(day, blob)]
        if not rows:
            print(f"{year}: no data returned")
            continue
        layout = pick_layout(rows)
        scale = pick_scale(rows, layout)
        with gzip.open(path, "wt", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["ts", "open", "high", "low", "close", "volume"])
            for ts, f1, f2, f3, f4, vol in rows:
                if layout == "OCLH":
                    o, c, l, h = f1, f2, f3, f4
                else:
                    o, h, l, c = f1, f2, f3, f4
                w.writerow([ts, o / scale, h / scale, l / scale, c / scale, round(vol, 4)])
        print(f"{year}: {len(rows):,} bars from {len(days)} days in {time.time() - t0:.0f}s "
              f"(layout {layout}, price scale 1/{scale}) -> {path}")


if __name__ == "__main__":
    main()
