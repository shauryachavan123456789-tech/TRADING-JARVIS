"""Run the XAUUSD strategy lab end to end.

    python lab/scripts/run_lab.py --data lab/data --out lab/results
    python lab/scripts/run_lab.py --mt5 XAUUSD_M1.csv --server-minus-ny 7 --out lab/results

Steps: load M1 -> build M5/M15 -> 25 strategies -> backtest with costs ->
walk-forward meta-model -> pick strategies on 2018-2022 and check them on 2023+.
Writes results.json (for the roadmap page), trades.csv.gz and leaderboard.txt.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pandas as pd

import lab_backtest as bt
import lab_data
import lab_model
from lab_strategies import STRATEGIES, Frame, run_strategy

PICK_RULES = dict(is_min_n=40, is_min_exp=0.05, is_min_pf=1.10, oos_min_n=25, oos_min_exp=0.0, oos_min_pf=1.05)


def log(msg, t0=[time.time()]):
    print(f"[{time.time() - t0[0]:6.1f}s] {msg}", flush=True)


def split_metrics(df, split_ns):
    if not len(df):
        e = bt.metrics([])
        return dict(all=e, is_=e, oos=e)
    r, t = df["r"].to_numpy(), df["t"].to_numpy()
    return dict(all=bt.metrics(r), is_=bt.metrics(r[t < split_ns]), oos=bt.metrics(r[t >= split_ns]))


def status(m):
    i, o, P = m["is_"], m["oos"], PICK_RULES
    is_ok = i["n"] >= P["is_min_n"] and i["exp"] >= P["is_min_exp"] and i["pf"] >= P["is_min_pf"]
    oos_ok = o["n"] >= P["oos_min_n"] and o["exp"] > P["oos_min_exp"] and o["pf"] >= P["oos_min_pf"]
    if is_ok and oos_ok:
        return "keep"
    if is_ok:
        return "failed out-of-sample"
    if oos_ok:
        return "watch"
    return "drop"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="lab/data")
    ap.add_argument("--mt5", help="MT5 'Export Bars' M1 file instead of Dukascopy files")
    ap.add_argument("--server-minus-ny", type=float, default=7)
    ap.add_argument("--out", default="lab/results")
    ap.add_argument("--cost-bp", type=float, default=1.0, help="round-trip cost in basis points of price")
    ap.add_argument("--split", default="2023-01-01", help="selection period ends, out-of-sample starts")
    ap.add_argument("--label", default="Dukascopy XAUUSD M1 (bid)")
    ap.add_argument("--tf", default="M1", choices=["M1", "M15"], help="bar size of the input files")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    base_min = 1 if a.tf == "M1" else 15
    m1 = lab_data.load_mt5(a.mt5, a.server_minus_ny) if a.mt5 else lab_data.load_dukascopy(a.data, a.tf)
    if m1 is None or not len(m1):
        sys.exit(f"No M1 data found. Run download_dukascopy.py into {a.data} or pass --mt5.")
    log(f"loaded {len(m1):,} {a.tf} bars {m1.index[0]:%Y-%m-%d} -> {m1.index[-1]:%Y-%m-%d}")

    frames = lab_data.build(m1, base_min)
    F = {"M15": Frame(frames["m15"], "M15", 15)}
    if "m5" in frames:
        F["M5"] = Frame(frames["m5"], "M5", 5)
    specs = [s for s in STRATEGIES if s.tf in F]
    skipped = [s.id for s in STRATEGIES if s.tf not in F]
    log(f"built frames {list(F)}; skipping {skipped or 'none'}")

    signals = []
    for spec in specs:
        s = run_strategy(spec, F[spec.tf])
        signals += s
        log(f"{spec.id} {spec.name:<30} {len(s):>6} signals")

    M = bt.M1(m1, base_min)
    raw = bt.backtest(signals, M, a.cost_bp)
    filt = bt.backtest([s for s in signals if s["filt_ok"]], M, a.cost_bp)
    log(f"backtested: {len(raw):,} trades raw, {len(filt):,} with the filter stack")

    ids = [s.id for s in STRATEGIES]
    X = lab_model.features(filt, frames["m15"], ids)
    y0, y1 = int(filt["year"].min()), int(filt["year"].max())
    p, keep, wf_log, importance = lab_model.walk_forward(filt, X, y0 + 3, y1)
    filt["p"], filt["ml_keep"] = p, keep
    log("walk-forward model done: " + ", ".join(f"{d['year']} auc={d['auc']}" for d in wf_log))

    split_ns = pd.Timestamp(a.split, tz="UTC").value
    wf_start = pd.Timestamp(f"{y0 + 3}-01-01", tz="UTC").value
    rows = []
    for spec in specs:
        fr, rr = filt[filt["strat"] == spec.id], raw[raw["strat"] == spec.id]
        mf, mr = split_metrics(fr, split_ns), split_metrics(rr, split_ns)
        oos = fr[fr["t"] >= split_ns]
        ml_oos = oos[oos["ml_keep"]]
        wf = fr[fr["t"] >= wf_start]
        by_year = {int(y): bt.metrics(g["r"])["exp"] for y, g in fr.groupby("year")}
        rows.append(dict(
            id=spec.id, name=spec.name, family=spec.family, tf=spec.tf, rule=spec.rule,
            filtered=mf, raw=mr, status=status(mf),
            ml_oos=bt.metrics(ml_oos["r"]), ml_wf=bt.metrics(wf[wf["ml_keep"]]["r"]), base_wf=bt.metrics(wf["r"]),
            by_year=by_year, equity=bt.monthly_equity(fr),
            exits={k: int(v) for k, v in fr["how"].value_counts().items()},
            longs=int((fr["side"] == 1).sum()), shorts=int((fr["side"] == -1).sum())))

    keepers = sorted([r for r in rows if r["status"] == "keep"], key=lambda r: -r["filtered"]["oos"]["exp"])
    picks = [r["id"] for r in keepers[:6]]
    port = filt[filt["strat"].isin(picks)]
    port_oos = port[port["t"] >= split_ns]
    result = dict(
        generated=pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
        data=dict(label=a.label, start=f"{m1.index[0]:%Y-%m-%d}", end=f"{m1.index[-1]:%Y-%m-%d}", m1_bars=len(m1),
                  m15_bars=len(frames["m15"]), m5_bars=len(frames["m5"]) if "m5" in frames else 0, fill_tf=a.tf),
        settings=dict(cost_bp=a.cost_bp, split=a.split, pick_rules=PICK_RULES, per_day_cap=2,
                      filters="ATR 0.5-2.5x its 60-day median; no Friday after 12:00 NY; no 08:00-09:00 NY on the first Friday (NFP)"),
        totals=dict(signals=len(signals), trades_raw=len(raw), trades_filtered=len(filt)),
        strategies=rows, skipped=skipped, picks=picks,
        portfolio=dict(ids=picks, oos=bt.metrics(port_oos["r"]), oos_ml=bt.metrics(port_oos[port_oos["ml_keep"]]["r"]),
                       equity=bt.monthly_equity(port), equity_ml=bt.monthly_equity(port[port["ml_keep"] | (port["t"] < wf_start)])),
        model=dict(engine="lightgbm" if lab_model.lgb else "sklearn HistGradientBoosting",
                   walk_forward=wf_log, importance=importance[:10]),
    )
    with open(os.path.join(a.out, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1, default=lambda o: None)
    cols = ["strat", "tf", "side", "kind", "time", "price", "sl", "tp", "entry", "exit", "how", "r", "cost_r", "p", "ml_keep"]
    filt[cols].to_csv(os.path.join(a.out, "trades.csv.gz"), index=False)

    lines = [f"{'id':<4} {'strategy':<30} {'tf':<4} {'IS n':>5} {'IS wr':>6} {'IS exp':>7} {'IS pf':>6} "
             f"{'OOS n':>5} {'OOS wr':>6} {'OOS exp':>7} {'OOS pf':>6} {'ML exp':>7}  status"]
    oos_exp = lambda r: r["filtered"]["oos"]["exp"] if r["filtered"]["oos"]["n"] else -9.0
    for r in sorted(rows, key=lambda r: -oos_exp(r)):
        i, o, ml = r["filtered"]["is_"], r["filtered"]["oos"], r["ml_oos"]
        f = lambda x, p=3: "-" if x is None else f"{x:.{p}f}"
        lines.append(f"{r['id']:<4} {r['name'][:30]:<30} {r['tf']:<4} {i['n']:>5} {f(i['wr'], 2):>6} {f(i['exp']):>7} "
                     f"{f(i['pf'], 2):>6} {o['n']:>5} {f(o['wr'], 2):>6} {f(o['exp']):>7} {f(o['pf'], 2):>6} "
                     f"{f(ml['exp']):>7}  {r['status']}")
    lines.append(f"\npicks: {', '.join(picks) or 'none passed both periods'}")
    with open(os.path.join(a.out, "leaderboard.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    log(f"wrote {a.out}/results.json, trades.csv.gz, leaderboard.txt")


if __name__ == "__main__":
    main()
