"""Pull everything the market model studies from MT5. Read-only: no orders.

    python lab/scripts/fetch_context.py --out lab/data_ctx

Gold M15 and H1 (with tick volume and spread), plus M15 closes for related
markets. All times become UTC using gold's daily 17:00 New York pause.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd
import MetaTrader5 as mt5

from fetch_mt5 import NY, connect, server_offsets

RELATED = ["XAGUSD", "XPTUSD", "EURUSD", "USDJPY", "AUDUSD", "US500", "USTEC"]
COUNT = 99900


def pull(sym, tf):
    mt5.symbol_select(sym, True)
    r = None
    for attempt in range(6):
        r = mt5.copy_rates_from_pos(sym, tf, 0, COUNT)
        if r is not None and len(r) > 1000:
            break
        time.sleep(1 + attempt)
    if r is None or not len(r):
        sys.exit(f"MT5 returned no bars for {sym}: {mt5.last_error()}")
    return pd.DataFrame(r)


def to_utc(df, offs, common):
    s = pd.to_datetime(df["time"], unit="s")
    off = s.dt.to_period("W").map(offs).fillna(common).astype(int)
    ny = s - pd.to_timedelta(off, unit="h")
    utc = ny.dt.tz_localize(NY, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
    ok = utc.notna()
    out = df.loc[ok, ["open", "high", "low", "close", "tick_volume", "spread"]].rename(columns={"tick_volume": "volume"})
    out.insert(0, "ts", pd.DatetimeIndex(utc[ok]).as_unit("s").asi8)
    return out.drop_duplicates("ts").sort_values("ts")


def common_offset(offs):
    v = list(offs.values())
    return max(set(v), key=v.count)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="lab/data_ctx")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    connect(None)

    gold15 = pull("XAUUSD", mt5.TIMEFRAME_M15)
    offs = server_offsets(gold15["time"].to_numpy())
    common = common_offset(offs)
    out = to_utc(gold15, offs, common)
    out.to_csv(os.path.join(a.out, "XAUUSD_M15.csv.gz"), index=False)
    print(f"XAUUSD M15: {len(out):,} bars, {pd.to_datetime(out['ts'].iloc[0], unit='s'):%Y-%m-%d} to "
          f"{pd.to_datetime(out['ts'].iloc[-1], unit='s'):%Y-%m-%d}", flush=True)

    gold60 = pull("XAUUSD", mt5.TIMEFRAME_H1)
    offs60 = server_offsets(gold60["time"].to_numpy())
    out60 = to_utc(gold60, offs60, common_offset(offs60))
    out60.to_csv(os.path.join(a.out, "XAUUSD_H1.csv.gz"), index=False)
    ny = pd.to_datetime(out60["ts"], unit="s", utc=True).dt.tz_convert(NY)
    gap = int(ny.dt.hour.value_counts().reindex(range(24), fill_value=0).idxmin())
    print(f"XAUUSD H1: {len(out60):,} bars, {ny.iloc[0]:%Y-%m-%d} to {ny.iloc[-1]:%Y-%m-%d}, "
          f"emptiest NY hour {gap}", flush=True)

    for sym in RELATED:
        d = to_utc(pull(sym, mt5.TIMEFRAME_M15), offs, common)
        d.to_csv(os.path.join(a.out, f"{sym}_M15.csv.gz"), index=False)
        print(f"{sym} M15: {len(d):,} bars from {pd.to_datetime(d['ts'].iloc[0], unit='s'):%Y-%m-%d}", flush=True)
    mt5.shutdown()


if __name__ == "__main__":
    main()
