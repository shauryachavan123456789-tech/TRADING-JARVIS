"""Replay test: do live signals match the backtest exactly?

Steps through recent history as if live, seeing only candles closed so far,
and compares every signal and virtual trade with the full-history run. A signal
that changes once later candles exist would make the forward test meaningless.

    python lab/scripts/forward_check.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import lab_backtest as bt
import lab_data
import market_model as mm
from lab_strategies import STRATEGIES, Frame, run_strategy

CANDIDATES = ("S04", "S17", "S14")
BAR_NS = 15 * 60 * 1_000_000_000


def signals(bars):
    F = Frame(lab_data.build(bars, 15)["m15"], "M15", 15)
    out = []
    for spec in STRATEGIES:
        if spec.id in CANDIDATES:
            out += [s for s in run_strategy(spec, F) if s["filt_ok"]]
    return out


def key(s):
    return (s["strat"], s["t"], s["side"], s["kind"], round(s["price"], 6), round(s["sl"], 6), round(s["tp"], 6))


def main():
    base = mm.load("lab/data_ctx/XAUUSD_M15.csv.gz")
    n = len(base)
    steps = list(range(n - 2600, n + 1, 16))
    start = int(base.index[steps[0] - 1].value) + BAR_NS
    live, seen_at = {}, {}
    for k, cut in enumerate(steps):
        for s in signals(base.iloc[:cut]):
            if s["t"] > start and key(s) not in live:
                live[key(s)] = s
                seen_at[key(s)] = cut
        if k % 40 == 0:
            print(f"replay step {k}/{len(steps)}: {len(live)} signals so far", flush=True)

    full = {key(s): s for s in signals(base) if s["t"] > start}
    only_live = sorted(set(live) - set(full), key=lambda x: x[1])
    only_full = sorted(set(full) - set(live), key=lambda x: x[1])
    print(f"\nwindow {base.index[steps[0]]:%Y-%m-%d} to {base.index[-1]:%Y-%m-%d}: {len(steps)} steps")
    print(f"backtest signals {len(full)}, live signals {len(live)}, identical {len(set(full) & set(live))}")
    print("only in live (repainted):", only_live[:5] or "none")
    print("only in backtest (missed live):", only_full[:5] or "none")

    M = bt.M1(base, 15)
    a = bt.backtest(list(full.values()), M, 1.0)
    b = bt.backtest(list(live.values()), M, 1.0)
    same = len(a) == len(b) and (a["r"].round(6).to_numpy() == b["r"].round(6).to_numpy()).all()
    print(f"virtual trades: backtest {len(a)}, live {len(b)}, outcomes identical: {same}")
    ok = not only_live and not only_full and same
    print("REPLAY PASSED" if ok else "REPLAY FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
