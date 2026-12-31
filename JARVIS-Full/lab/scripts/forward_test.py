"""Forward test on your MT5 demo. Read-only: it can never place an order.

After every M15 close it reads the market, logs new signals from the candidate
strategies, follows each one as a virtual trade, and records the frozen market
models' reads so they can be scored against what happens next.

    python lab/scripts/forward_test.py            # keep running
    python lab/scripts/forward_test.py --once     # one cycle, then exit
    python lab/scripts/forward_test.py --report   # results so far

Signals are appended to lab/forward/signals.jsonl and never rewritten. If the PC
was off, signals from the gap are still logged but flagged late. The candidates
and the pass/fail rules below were fixed before any live data was seen.
"""
import argparse
import datetime as dt
import hashlib
import json
import msvcrt
import os
import pickle
import sys
import subprocess
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pandas as pd
import MetaTrader5 as mt5


def _read_only(*_a, **_k):
    raise RuntimeError("The forward test is read-only and cannot send orders.")


mt5.order_send = _read_only
mt5.order_check = _read_only

import lab_backtest as bt
import lab_data
import market_model as mm
from fetch_context import RELATED, common_offset, to_utc
from fetch_mt5 import NY, server_offsets
from lab_strategies import STRATEGIES, Frame, run_strategy

SYMBOL = "XAUUSD"
COUNT = 99000
OUT = "lab/forward"
CANDIDATES = ("S04", "S17", "S14")
COST_BP = 1.0
BAR_NS = 15 * 60 * 1_000_000_000
LATE_NS = 5 * 60 * 1_000_000_000
RULES = dict(review_months=3, min_trades=30, min_exp=0.0, min_pf=1.05, flag_drawdown_r=10.0)
MAX_TRIES, TRIES = 20, [0]                                   # retried once a minute


def path(name):
    return os.path.join(OUT, name)


def load_state():
    if os.path.exists(path("state.json")):
        return json.load(open(path("state.json"), encoding="utf-8"))
    return {}


def save_state(st):
    tmp = path("state.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)
    os.replace(tmp, path("state.json"))


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]


# ---------------------------------------------------------------- data

def rates(sym, tf):
    """Closed bars only: position 0 is the candle still forming."""
    mt5.symbol_select(sym, True)
    r = None
    for attempt in range(4):
        r = mt5.copy_rates_from_pos(sym, tf, 1, COUNT)
        if r is not None and len(r) > 1000:
            break
        time.sleep(1 + attempt)
    if r is None or not len(r):
        raise RuntimeError(f"MT5 returned no bars for {sym}: {mt5.last_error()}")
    return pd.DataFrame(r)


def as_frame(d):
    d = d.copy()
    d.index = pd.DatetimeIndex(pd.to_datetime(d.pop("ts"), unit="s", utc=True)).as_unit("ns")
    return d[~d.index.duplicated()].sort_index().astype("float64")


def week_offsets(df):
    """Server hours minus New York hours per week. A week needs 3+ days to read; the current one comes from the clock."""
    times = df["time"].to_numpy()
    found = server_offsets(times)
    stamps = pd.Series(pd.to_datetime(times, unit="s"))
    days = stamps.dt.date.groupby(stamps.dt.to_period("W")).nunique()
    out, last = {}, None
    for week in sorted(days.index):
        got = found.get(week) if days[week] >= 3 else None
        last = got if got is not None else last
        if last is not None:
            out[week] = last
    tick = mt5.symbol_info_tick(SYMBOL)
    if tick is not None:
        gap = (tick.time - dt.datetime.now(dt.timezone.utc).timestamp()) / 3600
        if abs(gap - round(gap)) < 0.05:                     # market open, tick is current
            ny_utc = pd.Timestamp.now(tz=NY).utcoffset().total_seconds() / 3600
            clock = int(round(gap) - ny_utc)
            if last is None or abs(clock - last) <= 1:       # a stale tick can't move the clock further
                out[stamps.iloc[-1].to_period("W")] = clock
    return out


def holes(bars, days=10):
    """Recent gaps over 3 hours that a weekend can't explain, as the time of the candle before each.
    Gold's normal daily pause shows up as about 2h15."""
    t = bars.index[bars.index >= bars.index[-1] - pd.Timedelta(days=days)]
    out = []
    for a, b in zip(t[:-1], t[1:]):
        if b - a > pd.Timedelta(hours=3) and 5 not in pd.date_range(a.normalize(), b.normalize()).dayofweek:
            out.append(str(a))
    return out


def market_data():
    raw15 = rates(SYMBOL, mt5.TIMEFRAME_M15)
    offs = week_offsets(raw15)
    common = common_offset(offs)
    gold15 = as_frame(to_utc(raw15, offs, common))
    gold60 = as_frame(to_utc(rates(SYMBOL, mt5.TIMEFRAME_H1), offs, common))
    ctx = {s: as_frame(to_utc(rates(s, mt5.TIMEFRAME_M15), offs, common)) for s in RELATED}
    return gold15, gold60, ctx


# ---------------------------------------------------------------- signals

def strategy_signals(bars):
    frames = lab_data.build(bars, 15)
    F = Frame(frames["m15"], "M15", 15)
    out = []
    for spec in STRATEGIES:
        if spec.id in CANDIDATES:
            out += [s for s in run_strategy(spec, F) if s["filt_ok"]]
    return sorted(out, key=lambda s: s["t"])


def clean(s):
    return {k: (None if v is None else (bool(v) if isinstance(v, (bool, np.bool_)) else
            int(v) if isinstance(v, (int, np.integer)) else float(v) if isinstance(v, (float, np.floating)) else v))
            for k, v in s.items() if k != "i"}


def load_signals():
    if not os.path.exists(path("signals.jsonl")):
        return []
    with open(path("signals.jsonl"), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def h1_edge_at(t_ns):
    """The read from the last H1 candle closed at or before t, if recent enough."""
    if not os.path.exists(path("reads_h1.csv")):
        return None
    r = pd.read_csv(path("reads_h1.csv"))
    r = r[(r["close_ns"] <= t_ns) & (r["close_ns"] >= t_ns - 4 * 3600 * 1_000_000_000)]
    return None if r.empty else float(r["p_up"].iloc[-1] - r["p_dn"].iloc[-1])


# ---------------------------------------------------------------- model reads

def append_reads(name, model, X, close_ns, close, atr):
    """Add a read for every candle since the first one logged, filling any that were missed."""
    have = set(pd.read_csv(path(name))["close_ns"]) if os.path.exists(path(name)) else set()
    first = min(have) if have else close_ns[-1]
    keep = np.flatnonzero((close_ns >= first) & ~np.isin(close_ns, list(have)))
    if not len(keep):
        return 0
    x = X[model["features"]].iloc[keep]
    p = model["models"]["dir"].predict_proba(x)
    out = pd.DataFrame({"close_ns": close_ns[keep], "close": close[keep], "atr": atr[keep], "p_dn": p[:, 0], "p_flat": p[:, 1],
                        "p_up": p[:, 2], "p_next": model["models"]["nxt"].predict_proba(x)[:, 1],
                        "p_trend": model["models"]["trend"].predict_proba(x)[:, 1], "rng": model["models"]["rng"].predict(x)})
    target = path(name)
    out.round(6).to_csv(target, mode="a", index=False, header=not os.path.exists(target))
    return len(out)


def score_reads(name, f, horizon):
    """Live skill of a frozen model: only candles whose outcome is already known."""
    if not os.path.exists(path(name)):
        return dict(candles=0)
    r = pd.read_csv(path(name))
    L = mm.make_labels(f, horizon, mm.BARRIER, COST_BP)
    pos = pd.Series(np.arange(len(f)), index=f["ct_ns"].to_numpy())
    i = pos.reindex(r["close_ns"]).to_numpy(float)
    ok = np.isfinite(i)
    idx = i[ok].astype(int)
    r = r[ok]
    y, rng_y = L["y"][idx], L["rng"][idx]
    res = (y == 0) | (y == 2)
    done = np.isfinite(rng_y)
    out = dict(candles=len(r), resolved=int(done.sum()))
    if res.sum() >= 100:
        out["direction_auc"] = mm.auc((y[res] == 2).astype(float), (r["p_up"] - r["p_dn"]).to_numpy()[res])
    if done.sum() >= 100:
        real, pred = rng_y[done], r["rng"].to_numpy()[done]
        out["range_r2"] = float(1 - ((real - pred) ** 2).sum() / ((real - real.mean()) ** 2).sum())
    return out


# ---------------------------------------------------------------- following trades

def follow(signals, bars):
    """Replay logged signals through the backtester's own fill rules; nothing here can change a logged signal."""
    last_close = int(bars.index[-1].value) + BAR_NS
    M = bt.M1(bars, 15)
    runs = []
    for s in signals:
        runs.append(dict(s, strat=s["strat"], variant=s["strat"]))
        if s.get("agree"):
            runs.append(dict(s, strat=s["strat"] + "+H1", variant=s["strat"] + "+H1"))
    trades = bt.backtest([dict(r) for r in runs], M, COST_BP)
    rows = []
    done = set()
    if len(trades):
        for _, t in trades.iterrows():
            still_open = t["how"] == "time" and t["deadline"] > last_close
            done.add((t["strat"], int(t["t"])))
            rows.append(dict(variant=t["strat"], time=pd.to_datetime(int(t["t"]), utc=True).strftime("%Y-%m-%d %H:%M"),
                             side=int(t["side"]), kind=t["kind"], entry=round(float(t["entry"]), 2), stop=round(float(t["sl"]), 2),
                             target=round(float(t["tp"]), 2), status="open" if still_open else "closed",
                             how="" if still_open else t["how"], exit=round(float(t["exit"]), 2), r=round(float(t["r"]), 3),
                             late=bool(t.get("late", False))))
    for r in runs:
        if (r["strat"], r["t"]) not in done:
            waiting = r["kind"] == "limit" and r["expiry"] is not None and r["expiry"] > last_close
            rows.append(dict(variant=r["strat"], time=pd.to_datetime(r["t"], utc=True).strftime("%Y-%m-%d %H:%M"), side=r["side"],
                             kind=r["kind"], entry=round(r["price"], 2), stop=round(r["sl"], 2), target=round(r["tp"], 2),
                             status="waiting" if waiting else "not filled", how="", exit=None, r=None, late=bool(r.get("late", False))))
    cols = ["variant", "time", "side", "kind", "entry", "stop", "target", "status", "how", "exit", "r", "late"]
    return pd.DataFrame(rows, columns=cols).sort_values(["time", "variant"]).reset_index(drop=True)


def baseline():
    """What the 2025-26 backtest did, for comparison. Fixed at the start of the test."""
    c = json.load(open("lab/results/combined.json", encoding="utf-8"))
    r = json.load(open("lab/results/results.json", encoding="utf-8"))
    months = (pd.Timestamp(r["data"]["end"]) - pd.Timestamp(c["split"])).days / 30.44
    out = {}
    for s in c["strategies"]:
        if s["id"] in CANDIDATES:
            for key, name in (("all", s["id"]), ("agree", s["id"] + "+H1")):
                o = s[key]["oos"]
                out[name] = dict(n=o["n"], wr=o["wr"], exp=o["exp"], pf=o["pf"], per_month=round(o["n"] / months, 1))
    return out


def summarise(tr, st):
    base = st["baseline"]
    out = {}
    for v in list(base) + ["All +H1"]:
        g = tr[tr["variant"] == v] if v != "All +H1" else tr[tr["variant"].str.endswith("+H1")]
        closed = g[g["status"] == "closed"]
        r = closed["r"].to_numpy(float)
        m = bt.metrics(r)
        out[v] = dict(signals=len(g), open=int((g["status"] == "open").sum()), waiting=int((g["status"] == "waiting").sum()),
                      not_filled=int((g["status"] == "not filled").sum()), closed=len(closed), wr=m["wr"], exp=m["exp"], pf=m["pf"],
                      total=m["total"], maxdd=m["maxdd"], late=int(closed["late"].sum()) if len(closed) else 0)
    return out


def verdict(row, elapsed_months):
    R = RULES
    if row["maxdd"] >= R["flag_drawdown_r"]:
        return "Flag: drawdown limit reached"
    if row["closed"] < R["min_trades"]:
        return f"Too early: {row['closed']} of {R['min_trades']} trades"
    if elapsed_months < R["review_months"]:
        return f"Too early: {elapsed_months:.1f} of {R['review_months']} months"
    return "Pass" if row["exp"] > R["min_exp"] and row["pf"] >= R["min_pf"] else "Fail"


def report(status=None):
    status = status or json.load(open(path("status.json"), encoding="utf-8"))
    print(f"\nForward test since {status['started']} | {status['elapsed_months']:.1f} months | last candle {status['last_candle']}")
    print(f"{'variant':<10}{'signals':>8}{'open':>6}{'closed':>8}{'win':>7}{'R/trade':>9}{'PF':>7}{'total R':>9}{'backtest':>10}{'per mo':>8}   verdict")
    for v, b in status["variants"].items():
        bs = status["baseline"].get(v, {})
        fmt = lambda x, p: "-" if x is None else f"{x:.{p}f}"
        print(f"{v:<10}{b['signals']:>8}{b['open']:>6}{b['closed']:>8}{fmt(b['wr'], 2):>7}{fmt(b['exp'], 3):>9}{fmt(b['pf'], 2):>7}"
              f"{fmt(b['total'], 1):>9}{fmt(bs.get('exp'), 3):>10}{fmt(bs.get('per_month'), 1):>8}   {b['verdict']}")
    print("model skill so far:", json.dumps(status["models"]))


# ---------------------------------------------------------------- one cycle

def cycle(force=False):
    st = load_state()
    gold15, gold60, ctx = market_data()
    last_close = int(gold15.index[-1].value) + BAR_NS
    if st and last_close < st["last_close"]:                 # a freshly started MT5 serves old candles for a moment
        raise RuntimeError("MT5 is still loading recent candles")
    gaps = [g for g in holes(gold15) if g not in st.get("accepted_gaps", [])]
    if gaps:                                                 # it also loads the newest candles first, leaving a hole
        TRIES[0] += 1
        if TRIES[0] <= MAX_TRIES:
            raise RuntimeError(f"MT5 is still loading candles after {gaps[0]}")
        st.setdefault("accepted_gaps", []).extend(gaps)      # still there after many tries: a real market closure
    TRIES[0] = 0
    if st and st.get("last_close") == last_close and not force:
        return None

    if not st:
        st = dict(started=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), start_ns=last_close, last_close=last_close,
                  last_h1=int(gold60.index[-1].value) + 3600 * 1_000_000_000, baseline=baseline(), rules=RULES,
                  models={tf: sha(f"lab/models/market_{tf}.pkl") for tf in ("M15", "H1")})
    for tf, h in st["models"].items():
        if sha(f"lab/models/market_{tf}.pkl") != h:
            raise RuntimeError(f"market_{tf}.pkl changed during the forward test; the test needs frozen models.")

    m15 = pickle.load(open("lab/models/market_M15.pkl", "rb"))
    h1 = pickle.load(open("lab/models/market_H1.pkl", "rb"))
    X15, f15, _ = mm.build_features(gold15, 15, ctx)
    X60, f60, _ = mm.build_features(gold60, 60, None)
    ct15, ct60 = f15["ct_ns"].to_numpy(np.int64), f60["ct_ns"].to_numpy(np.int64)
    append_reads("reads_m15.csv", m15, X15, ct15, f15["close"].to_numpy(), f15["atr"].to_numpy())
    append_reads("reads_h1.csv", h1, X60, ct60, f60["close"].to_numpy(), f60["atr"].to_numpy())
    st["last_h1"] = int(ct60[-1])

    now = time.time_ns()
    tick = mt5.symbol_info_tick(SYMBOL)
    seen = {(s["strat"], s["t"], s["side"]) for s in load_signals()}
    fresh = [s for s in strategy_signals(gold15) if s["t"] > st["start_ns"] and s["t"] <= last_close and (s["strat"], s["t"], s["side"]) not in seen]
    with open(path("signals.jsonl"), "a", encoding="utf-8") as fh:
        for s in fresh:
            edge = h1_edge_at(s["t"])
            rec = clean(s)
            rec.update(seen_utc=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), late=now - s["t"] > LATE_NS,
                       bid=getattr(tick, "bid", None), ask=getattr(tick, "ask", None), h1_edge=edge,
                       agree=None if edge is None else bool(np.sign(edge) == s["side"]))
            fh.write(json.dumps(rec) + "\n")

    signals = load_signals()
    tr = follow(signals, gold15)
    tr.to_csv(path("trades.csv"), index=False)
    months = (last_close - st["start_ns"]) / 1e9 / 86400 / 30.44
    table = summarise(tr, st)
    for row in table.values():
        row["verdict"] = verdict(row, months)
    status = dict(started=st["started"], elapsed_months=round(months, 2), rules=RULES, baseline=st["baseline"], variants=table,
                  last_candle=pd.to_datetime(last_close, utc=True).strftime("%Y-%m-%d %H:%M UTC"),
                  models=dict(M15=score_reads("reads_m15.csv", f15, mm.CFG["M15"]["H"]), H1=score_reads("reads_h1.csv", f60, mm.CFG["H1"]["H"])))
    st["last_close"] = last_close
    with open(path("status.json"), "w", encoding="utf-8") as fh:
        json.dump(status, fh, indent=1, default=lambda o: None)
    save_state(st)

    r60 = pd.read_csv(path("reads_h1.csv")).iloc[-1]
    atr = float(f15["atr"].iloc[-1])
    expected = float(np.exp(m15["models"]["rng"].predict(X15[m15["features"]].iloc[[-1]])[0]) * atr)
    print(f"{status['last_candle']} | close {f15['close'].iloc[-1]:.2f} | H1 up {r60['p_up']:.0%} down {r60['p_dn']:.0%} | "
          f"next 4h range ${expected:.0f} | open {int((tr['status'] == 'open').sum())} | closed {int((tr['status'] == 'closed').sum())}", flush=True)
    for s in fresh:
        last = load_signals()
        rec = next(x for x in reversed(last) if x["strat"] == s["strat"] and x["t"] == s["t"] and x["side"] == s["side"])
        side = "LONG" if s["side"] == 1 else "SHORT"
        print(f"  >> {s['strat']} {side} {s['kind']} {s['price']:.2f} stop {s['sl']:.2f} target {s['tp']:.2f} | H1 agrees: {rec['agree']}"
              f"{' | LATE' if rec['late'] else ''}", flush=True)
    return status


def mt5_open():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq terminal64.exe", "/NH"], capture_output=True, text=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    return "terminal64.exe" in r.stdout


def connect():
    if not mt5.initialize(timeout=30000):
        raise RuntimeError(f"Could not connect to MT5: {mt5.last_error()}")
    info = mt5.terminal_info()
    if info is None or not info.connected:
        raise RuntimeError("MT5 is open but not connected to its server.")


def one_at_a_time():
    """Two monitors writing one journal would corrupt it; the lock is released when the process ends."""
    fh = open(path("monitor.lock"), "a+")
    try:
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        sys.exit("Another forward test is already running. Close it first.")
    return fh


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    if a.report:
        report()
        return
    lock = one_at_a_time()
    print("Forward test running. Read-only: order functions are disabled. Press Ctrl+C to stop.", flush=True)
    if a.once:
        connect()
        report(cycle(force=True))
        mt5.shutdown()
        return
    first, told = True, False
    while True:
        wake = (time.time() // 900 + 1) * 900 + 25          # 25 seconds after each M15 close
        try:
            if not first and not mt5_open():                # MT5 opens once at startup; after that, closed stays closed
                if not told:
                    print("MT5 is closed. Waiting for you to open it; missed signals will be logged as late.", flush=True)
                    told = True
                mt5.shutdown()
                time.sleep(max(1, wake - time.time()))
                continue
            first, told = False, False
            info = mt5.terminal_info()
            if info is None or not info.connected:
                mt5.shutdown()
                connect()
            cycle()
        except KeyboardInterrupt:
            raise
        except Exception:
            with open(path("errors.log"), "a", encoding="utf-8") as fh:
                fh.write(f"\n{dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M:%S} UTC\n{traceback.format_exc()}")
            print(f"{dt.datetime.now(dt.timezone.utc):%H:%M:%S} UTC: MT5 not ready, retrying in a minute", flush=True)
            mt5.shutdown()
            wake = time.time() + 60
        time.sleep(max(1, wake - time.time()))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped.")
