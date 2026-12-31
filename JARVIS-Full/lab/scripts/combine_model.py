"""Does the market model make the strategies better?

One rule, fixed before looking: take a strategy's trade only when the H1 market
model agrees on direction. Every H1 prediction used here came from a model
trained only on earlier years. Strategies are judged by the same two-period
test as the lab: selection period, then out-of-sample.

    python lab/scripts/combine_model.py --split 2025-01-01
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pandas as pd

import lab_backtest as bt
from run_lab import PICK_RULES


def passes(i, o):
    P = PICK_RULES
    return (i["n"] >= P["is_min_n"] and i["exp"] >= P["is_min_exp"] and i["pf"] >= P["is_min_pf"]
            and o["n"] >= P["oos_min_n"] and o["exp"] > P["oos_min_exp"] and o["pf"] >= P["oos_min_pf"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="2025-01-01")
    ap.add_argument("--dir", default="lab/results")
    a = ap.parse_args()

    t = pd.read_csv(os.path.join(a.dir, "trades.csv.gz"), parse_dates=["time"]).sort_values("time")
    t["time"] = pd.to_datetime(t["time"], utc=True).dt.as_unit("ns")
    h1 = pd.read_csv(os.path.join(a.dir, "market_preds_H1.csv.gz"))
    h1["time"] = pd.to_datetime(h1["close_ns"], utc=True).dt.as_unit("ns")
    h1["h1_edge"] = h1["p_up"] - h1["p_dn"]
    h1 = h1[["time", "h1_edge", "p_trend"]].sort_values("time")
    m = pd.merge_asof(t, h1, on="time", direction="backward", tolerance=pd.Timedelta("4h"))    # last closed H1 candle

    m["agree"] = np.sign(m["h1_edge"]) == m["side"]
    known = m[m["h1_edge"].notna()]
    print(f"{len(known):,} of {len(m):,} trades have an H1 read; model agrees on {known['agree'].mean():.1%}")
    split = pd.Timestamp(a.split, tz="UTC")
    rows = []
    for sid, g in known.groupby("strat"):
        early, late = g[g["time"] < split], g[g["time"] >= split]
        row = dict(id=sid)
        for name, e_, l_ in (("all", early, late), ("agree", early[early["agree"]], late[late["agree"]]),
                             ("against", early[~early["agree"]], late[~late["agree"]])):
            row[name] = dict(is_=bt.metrics(e_["r"]), oos=bt.metrics(l_["r"]))
        row["passes_all"] = passes(row["all"]["is_"], row["all"]["oos"])
        row["passes_agree"] = passes(row["agree"]["is_"], row["agree"]["oos"])
        rows.append(row)

    pool = {}
    for name, g in (("all", known), ("agree", known[known["agree"]]), ("against", known[~known["agree"]])):
        early, late = g[g["time"] < split], g[g["time"] >= split]
        pool[name] = dict(is_=bt.metrics(early["r"]), oos=bt.metrics(late["r"]))
    n_better = sum(1 for r in rows if r["agree"]["oos"]["n"] and r["all"]["oos"]["n"] and r["agree"]["oos"]["exp"] > r["all"]["oos"]["exp"])

    print(f"\npooled   selection {pool['all']['is_']['exp']:+.3f}R -> agree {pool['agree']['is_']['exp']:+.3f}R, against {pool['against']['is_']['exp']:+.3f}R")
    print(f"pooled   out-of-sample {pool['all']['oos']['exp']:+.3f}R -> agree {pool['agree']['oos']['exp']:+.3f}R, against {pool['against']['oos']['exp']:+.3f}R")
    print(f"strategies improved out-of-sample by the rule: {n_better} of {len(rows)}\n")
    fmt = lambda m_: f"{m_['exp']:+.3f} ({m_['n']})" if m_["n"] else "-"
    print(f"{'id':<5}{'sel all':>15}{'sel agree':>15}{'oos all':>15}{'oos agree':>15}  pass")
    for r in sorted(rows, key=lambda r: -(r["agree"]["oos"]["exp"] or -9)):
        print(f"{r['id']:<5}{fmt(r['all']['is_']):>15}{fmt(r['agree']['is_']):>15}{fmt(r['all']['oos']):>15}"
              f"{fmt(r['agree']['oos']):>15}  {'YES' if r['passes_agree'] else ''}")
    passed = [r["id"] for r in rows if r["passes_agree"]]
    print("\npassed both periods with the rule:", passed or "none")

    # chance check: swap the model's opinion for a coin flip with the same agree rate
    rng = np.random.default_rng(7)
    groups = [(g["r"].to_numpy(), (g["time"] < split).to_numpy(), float(g["agree"].mean())) for _, g in known.groupby("strat")]

    def ok(x, n, min_exp, min_pf):
        if len(x) < n:
            return False
        pos, neg = x[x > 0].sum(), -x[x <= 0].sum()
        return x.mean() >= min_exp and (neg == 0 or pos / neg >= min_pf)

    sims, counts = 5000, []
    for _ in range(sims):
        c = 0
        for r, early, share in groups:
            keep = rng.random(len(r)) < share
            if ok(r[keep & early], PICK_RULES["is_min_n"], PICK_RULES["is_min_exp"], PICK_RULES["is_min_pf"]) and \
                    ok(r[keep & ~early], PICK_RULES["oos_min_n"], 1e-9, PICK_RULES["oos_min_pf"]):
                c += 1
        counts.append(c)
    counts = np.array(counts)
    chance = dict(sims=sims, mean=round(float(counts.mean()), 2), share_at_least=round(float((counts >= len(passed)).mean()), 3),
                  max=int(counts.max()), distribution={int(k): round(float((counts == k).mean()), 3) for k in np.unique(counts)})
    print(f"coin-flip filter: {chance['mean']} strategies pass on average; "
          f"{chance['share_at_least']:.1%} of runs reach {len(passed)} or more | {chance['distribution']}")

    with open(os.path.join(a.dir, "combined.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(split=a.split, trades=len(known), agree_share=float(known["agree"].mean()), pool=pool,
                       improved=n_better, strategies=rows, passed=passed, chance=chance), fh, indent=1, default=lambda o: None)


if __name__ == "__main__":
    main()
