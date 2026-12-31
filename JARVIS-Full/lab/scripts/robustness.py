"""Stress-test the lab's verdict.

1. Tie rule: on coarse bars a stop and target can both trade inside one bar.
   The lab counts those as losses; here they are also scored as wins, which
   brackets the truth between a pessimistic and an optimistic number.
2. Cost: the main run charges 1 bp; here also the broker's measured cost.
3. Target size: fixed-R strategies are re-run at 1R, 1.5R, 2R and 3R. Each
   strategy's target is chosen on the selection period only, then scored once
   on the out-of-sample period.

    python lab/scripts/robustness.py --data lab/data_mt5 --tf M15 --split 2025-01-01 --low-cost-bp 0.555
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
import lab_data
from lab_strategies import STRATEGIES, Frame, run_strategy

FIXED_R = {"S01", "S02", "S03", "S05", "S07", "S08", "S09", "S11", "S12", "S13", "S14", "S15",
           "S19", "S20", "S21", "S22", "S23", "S24", "S25"}
TARGETS = (1.0, 1.5, 2.0, 3.0)


def scored(trades, split_ns, low_cost_bp, cost_bp):
    t, r = trades["t"].to_numpy(), trades["r"].to_numpy()
    rr = (np.abs(trades["tp"] - trades["entry"]) / trades["risk"]).to_numpy()
    tie = (trades["how"] == "sl_tie").to_numpy()
    r_opt = np.where(tie, rr - trades["cost_r"].to_numpy(), r)
    r_low = r + trades["cost_r"].to_numpy() * (1 - low_cost_bp / cost_bp)
    is_, oos = t < split_ns, t >= split_ns
    m = bt.metrics
    return dict(is_=m(r[is_]), oos=m(r[oos]), oos_optimistic=m(r_opt[oos]), oos_low_cost=m(r_low[oos]),
                is_optimistic=m(r_opt[is_]), tie_share=round(float(tie.mean()), 3))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="lab/data_mt5")
    ap.add_argument("--tf", default="M15", choices=["M1", "M15"])
    ap.add_argument("--split", default="2025-01-01")
    ap.add_argument("--cost-bp", type=float, default=1.0)
    ap.add_argument("--low-cost-bp", type=float, default=0.555)
    ap.add_argument("--out", default="lab/results/robustness.json")
    a = ap.parse_args()

    base_min = 1 if a.tf == "M1" else 15
    base = lab_data.load_dukascopy(a.data, a.tf)
    frames = lab_data.build(base, base_min)
    F = {"M15": Frame(frames["m15"], "M15", 15)}
    if "m5" in frames:
        F["M5"] = Frame(frames["m5"], "M5", 5)
    M = bt.M1(base, base_min)
    split_ns = pd.Timestamp(a.split, tz="UTC").value

    rows = []
    for spec in [s for s in STRATEGIES if s.tf in F]:
        variants = {}
        for rr in (TARGETS if spec.id in FIXED_R else (None,)):
            sig = [s for s in run_strategy(spec, F[spec.tf], rr=rr) if s["filt_ok"]]
            tr = bt.backtest(sig, M, a.cost_bp)
            if len(tr):
                variants[rr or "own"] = scored(tr, split_ns, a.low_cost_bp, a.cost_bp)
        if not variants:
            continue
        # choose the target on the selection period only (needs 40+ trades)
        ok = {k: v for k, v in variants.items() if v["is_"]["n"] >= 40} or variants
        best = max(ok, key=lambda k: ok[k]["is_"]["exp"] if ok[k]["is_"]["n"] else -9)
        rows.append(dict(id=spec.id, name=spec.name, family=spec.family, chosen_target=best,
                         chosen=variants[best], variants={str(k): v for k, v in variants.items()}))
        c = variants[best]
        print(f"{spec.id} {spec.name[:28]:<28} target {str(best):>4} | IS exp {c['is_']['exp']:+.3f} wr {c['is_']['wr']:.2f}"
              f" | OOS exp {c['oos']['exp']:+.3f} wr {c['oos']['wr']:.2f} pf {c['oos']['pf']:.2f} n {c['oos']['n']}"
              f" | optimistic {c['oos_optimistic']['exp']:+.3f} | low cost {c['oos_low_cost']['exp']:+.3f}"
              f" | ties {c['tie_share']:.0%}")

    passed = [r["id"] for r in rows
              if r["chosen"]["is_"]["n"] >= 40 and r["chosen"]["is_"]["exp"] >= 0.05 and r["chosen"]["is_"]["pf"] >= 1.10
              and r["chosen"]["oos"]["n"] >= 25 and r["chosen"]["oos"]["exp"] > 0 and r["chosen"]["oos"]["pf"] >= 1.05]
    print("\npassed both periods after choosing targets on 2022-2024:", passed or "none")
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(dict(split=a.split, cost_bp=a.cost_bp, low_cost_bp=a.low_cost_bp, targets=TARGETS,
                       rows=rows, passed=passed), fh, indent=1, default=lambda o: None)


if __name__ == "__main__":
    main()
