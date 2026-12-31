"""Pull XAUUSD M1 history straight from your MetaTrader 5 terminal. Read-only:
it never sends orders.

    python lab/scripts/fetch_mt5.py --probe                  # what the terminal has
    python lab/scripts/fetch_mt5.py --from 2018-01-01 --out lab/data_mt5
    python lab/scripts/fetch_mt5.py --tf M15 --out lab/data_mt5   # M15 only, ~4 years at 100k bars

Writes the same yearly files as download_dukascopy.py (ts in UTC) plus
mt5_meta.json with the broker's symbol, server-time offset and median spread.
Server time is found from the data: gold pauses 17:00-18:00 New York time
every day, so the emptiest server hour reveals the offset, week by week.
Needs Tools > Options > Charts > Max bars in chart = Unlimited for long history.
"""
import argparse
import datetime as dt
import json
import os
import sys
import time

import numpy as np
import pandas as pd
import MetaTrader5 as mt5

NY = "America/New_York"


def find_symbol(want):
    if want:
        return want
    names = [s.name for s in (mt5.symbols_get() or [])]
    for exact in ("XAUUSD", "GOLD"):
        hit = [n for n in names if n.upper() == exact]
        if hit:
            return hit[0]
    hit = [n for n in names if "XAUUSD" in n.upper()] or [n for n in names if n.upper().startswith("GOLD")]
    return hit[0] if hit else None


def connect(path):
    ok = mt5.initialize(path=path) if path else mt5.initialize()
    if not ok:
        sys.exit(f"Could not connect to MT5: {mt5.last_error()}. Open MetaTrader 5, log in, and run again.")
    term, acct = mt5.terminal_info(), mt5.account_info()
    kind = {0: "demo", 1: "contest", 2: "real"}.get(getattr(acct, "trade_mode", -1), "unknown")
    print(f"connected: {term.company} | {kind} account | max bars in chart: {term.maxbars:,}")
    return term


def server_offsets(t_server):
    """Per week, server hours minus New York hours, from the emptiest server hour on Mon-Thu.
    Weekly, because brokers on European DST drift an hour from New York for a few weeks a year."""
    s = pd.Series(pd.to_datetime(t_server, unit="s"))
    d = pd.DataFrame({"m": s.dt.to_period("W"), "h": s.dt.hour, "wd": s.dt.dayofweek})
    d = d[d["wd"] <= 3]
    out = {}
    for m, g in d.groupby("m"):
        counts = g["h"].value_counts().reindex(range(24), fill_value=0)
        if counts.min() <= 0.2 * counts.median():   # skip weeks with no visible daily pause
            out[m] = int((counts.idxmin() - 17) % 24)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="start", default="2018-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--out", default="lab/data_mt5")
    ap.add_argument("--symbol")
    ap.add_argument("--path", help="terminal64.exe, if MT5 isn't found automatically")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--tf", default="M1", choices=["M1", "M15"])
    ap.add_argument("--commission", type=float, default=0.07, help="round-trip commission in $ per oz")
    a = ap.parse_args()

    term = connect(a.path)
    sym = find_symbol(a.symbol)
    if not sym or not mt5.symbol_select(sym, True):
        sys.exit("No gold symbol found. Pass --symbol with your broker's name for it.")
    info = mt5.symbol_info(sym)
    print(f"symbol: {sym} | point {info.point} | contract {info.trade_contract_size} | digits {info.digits}")

    TF = mt5.TIMEFRAME_M1 if a.tf == "M1" else mt5.TIMEFRAME_M15
    if a.probe:
        last = mt5.copy_rates_from_pos(sym, TF, 0, 1)
        first = mt5.copy_rates_from_pos(sym, TF, max(term.maxbars - 1, 0), 1)
        if last is not None and len(last):
            print(f"latest {a.tf} bar (server time): {pd.to_datetime(last['time'][0], unit='s')}")
        if first is not None and len(first):
            print(f"oldest reachable {a.tf} bar (server time): {pd.to_datetime(first['time'][0], unit='s')}")
        mt5.shutdown()
        return

    start = dt.datetime.fromisoformat(a.start).replace(tzinfo=dt.timezone.utc)
    end = (dt.datetime.fromisoformat(a.end) if a.end else dt.datetime.now()).replace(tzinfo=dt.timezone.utc)
    end += dt.timedelta(days=1)
    parts, cur = [], start
    while cur < end:
        nxt = min((cur.replace(day=1) + dt.timedelta(days=32)).replace(day=1), end)
        r = None
        for attempt in range(6):                # the terminal may still be loading history
            r = mt5.copy_rates_range(sym, TF, cur, nxt)
            if r is not None and len(r) > 1:
                break
            time.sleep(0.5 * (attempt + 1))
        if r is not None and len(r):
            parts.append(pd.DataFrame(r))
        cur = nxt
    mt5.shutdown()
    if not parts:
        sys.exit(f"MT5 returned no {a.tf} bars: {mt5.last_error()}")
    df = pd.concat(parts).drop_duplicates("time").sort_values("time").reset_index(drop=True)
    print(f"pulled {len(df):,} {a.tf} bars, server time {pd.to_datetime(df['time'].iloc[0], unit='s')} -> "
          f"{pd.to_datetime(df['time'].iloc[-1], unit='s')}")

    offs = server_offsets(df["time"].to_numpy())
    month = pd.to_datetime(df["time"], unit="s").dt.to_period("W")
    common = max(set(offs.values()), key=list(offs.values()).count)
    off_h = month.map(offs).fillna(common).astype(int)
    ny_naive = pd.to_datetime(df["time"], unit="s") - pd.to_timedelta(off_h, unit="h")
    utc = ny_naive.dt.tz_localize(NY, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
    ok = utc.notna()
    out = pd.DataFrame({"ts": pd.DatetimeIndex(utc[ok]).as_unit("s").asi8, "open": df["open"][ok].to_numpy(),
                        "high": df["high"][ok].to_numpy(), "low": df["low"][ok].to_numpy(),
                        "close": df["close"][ok].to_numpy(), "volume": df["tick_volume"][ok].to_numpy(float)})

    # sanity: after conversion the emptiest New York hour should be 17:00
    nyh = pd.to_datetime(out["ts"], unit="s", utc=True).dt.tz_convert(NY).dt.hour
    gap_hour = int(nyh.value_counts().reindex(range(24), fill_value=0).idxmin())

    ny = pd.to_datetime(out["ts"], unit="s", utc=True).dt.tz_convert(NY)
    active = ((ny.dt.hour >= 2) & (ny.dt.hour < 16)).to_numpy()
    spread_px = df["spread"][ok].to_numpy()[active] * info.point
    med_spread, med_price = float(np.median(spread_px)), float(np.median(out["close"]))
    cost_bp = (med_spread + a.commission) / med_price * 1e4

    os.makedirs(a.out, exist_ok=True)
    years = pd.to_datetime(out["ts"], unit="s", utc=True).dt.year
    for y in sorted(years.unique()):
        path = os.path.join(a.out, f"XAUUSD_{a.tf}_{y}.csv.gz")
        out[years == y].to_csv(path, index=False)
        print(f"{y}: {int((years == y).sum()):,} bars -> {path}")
    meta = dict(broker=term.company, symbol=sym, timeframe=a.tf, point=info.point, contract_size=info.trade_contract_size,
                bars=len(out), start=str(ny.iloc[0].date()), end=str(ny.iloc[-1].date()),
                server_minus_ny={str(k): int(v) for k, v in pd.Series(offs).value_counts().items()},
                ny_gap_hour_after_fix=gap_hour,
                median_spread_usd=round(med_spread, 3), commission_usd=a.commission,
                median_price=round(med_price, 2), suggested_cost_bp=round(cost_bp, 3))
    with open(os.path.join(a.out, "mt5_meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=1)
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
