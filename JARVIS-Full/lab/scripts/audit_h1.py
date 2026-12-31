"""Audit the H1 market model's result: where does it come from, and does it survive?

Walk-forward predictions are recomputed, then scored by year, by cost level
(including each bar's real spread), and against simple explanations such as
yesterday's momentum or a one-bar reversal. Also checks the old data itself.

    python lab/scripts/audit_h1.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pandas as pd

import market_model as mm


def stats(r):
    r = np.asarray(r, float)
    if not len(r):
        return dict(n=0)
    pos, neg = r[r > 0], r[r <= 0]
    return dict(n=len(r), wr=round(float((r > 0).mean()), 3), exp=round(float(r.mean()), 4),
                pf=round(float(pos.sum() / -neg.sum()), 2) if neg.sum() < 0 else None,
                t=round(float(r.mean() / (r.std() / np.sqrt(len(r)))), 2) if len(r) > 2 else None)


def main():
    tf, cfg = "H1", mm.CFG["H1"]
    base = mm.load("lab/data_ctx/XAUUSD_H1.csv.gz")

    # data quality by year
    q = pd.DataFrame({"year": base.index.year, "flat": (base["high"] == base["low"]).to_numpy(float),
                      "spread_usd": base["spread"].to_numpy() * 0.01, "tickvol": base["volume"].to_numpy(),
                      "rng": (base["high"] - base["low"]).to_numpy()})
    q = q.groupby("year").agg(bars=("flat", "size"), flat_share=("flat", "mean"), spread_usd=("spread_usd", "median"),
                              tickvol=("tickvol", "median"), rng=("rng", "median")).round(3)
    print(q.to_string(), flush=True)

    X, f, groups = mm.build_features(base, cfg["minutes"], None)
    t = f.index.asi8
    years = f.index.year.to_numpy()
    first_train = (t < pd.Timestamp(cfg["first"], tz="UTC").value) & (np.arange(len(t)) >= 2000)
    X = X.drop(columns=[c for c in X.columns if X.loc[first_train, c].notna().sum() < 500])

    look = mm.leak_check(base, cfg["minutes"], None)
    print("lookahead test:", look["features"], "features, changed:", look["changed"] or "none", flush=True)

    L = mm.make_labels(f, cfg["H"], mm.BARRIER, 0.0)     # gross of costs; charged below
    P, _, _ = mm.walk_forward(X, L, t, cfg, 150, 0)
    tested = np.isfinite(P["p_up"])
    edge = P["p_up"] - P["p_dn"]
    res = (L["y"] == 0) | (L["y"] == 2)
    is_up = (L["y"] == 2).astype(float)

    print("\nby year: direction AUC | next-bar AUC | share up-first", flush=True)
    rows = {}
    for y in sorted(np.unique(years[tested])):
        m = tested & (years == y)
        rows[int(y)] = dict(dir_auc=mm.auc(is_up[m & res], edge[m & res]), next_auc=mm.auc(L["nxt"][m], P["p_next"][m]),
                            up=round(float(is_up[m & res].mean()), 3))
        print(y, {k: (round(v, 3) if v else v) for k, v in rows[y].items()}, flush=True)

    # shuffled labels, H1
    L2 = dict(L)
    for key in ("y", "nxt", "trend", "rng"):
        L2[key] = np.roll(L[key], len(t) // 3)
    P2, _, _ = mm.walk_forward(X, L2, t, cfg, 50, 3)
    t2 = np.isfinite(P2["p_up"])
    r2 = t2 & ((L2["y"] == 0) | (L2["y"] == 2))
    shuffled = mm.auc((L2["y"][r2] == 2).astype(float), (P2["p_up"] - P2["p_dn"])[r2])
    print("shuffled-label AUC:", round(shuffled, 4), flush=True)

    # trades, gross, then re-charged at several cost levels
    c, a = f["close"].to_numpy(), f["atr"].to_numpy()
    spread = base["spread"].reindex(f.index).to_numpy() * 0.01
    risk = mm.BARRIER * a
    costs = {"1 bp": 1e-4 * c / risk, "2 bp": 2e-4 * c / risk, "3 bp": 3e-4 * c / risk,
             "real spread + $0.07": (spread + 0.07) / risk}

    hr = f["ny_h"].to_numpy()
    session = (hr >= 1) & (hr < 15.5)
    folds = sorted(int(k) for k in np.unique(P["fold"][np.isfinite(P["fold"])]))
    grid = np.arange(0.05, 0.6, 0.025)
    report = {}
    for name, cost_r in costs.items():
        Lc = dict(L, r_long=L["r_long"] - cost_r, r_short=L["r_short"] - cost_r)
        rows_t = []
        for k in folds[1:]:
            past = session & (P["fold"] < k)
            best, score = None, 0.0
            for tau in grid:
                r = np.array([x[2] for x in mm.run_trades(edge, tau, Lc, past)])
                if len(r) >= 60 and r.mean() > 0 and r.mean() * np.sqrt(len(r)) > score:
                    best, score = float(tau), r.mean() * np.sqrt(len(r))
            if best is not None:
                rows_t += mm.run_trades(edge, best, Lc, session & (P["fold"] == k))
        i = np.array([x[0] for x in rows_t], dtype=int)
        side = np.array([x[1] for x in rows_t])
        r = np.array([x[2] for x in rows_t])
        yr = years[i]
        entry = dict(all=stats(r), long=stats(r[side == 1]), short=stats(r[side == -1]),
                     by_year={int(y): stats(r[yr == y]) for y in np.unique(yr)},
                     recent_2022_on=stats(r[yr >= 2022]), avg_cost_r=round(float(cost_r[i].mean()), 4) if len(i) else None)
        report[name] = entry
        print(f"\n{name}: {entry['all']} avg cost {entry['avg_cost_r']}R | long {entry['long']} | short {entry['short']}"
              f"\n  2022 onward: {entry['recent_2022_on']}\n  by year: " +
              " ".join(f"{y}:{v['exp']:+.3f}({v['n']})" for y, v in entry["by_year"].items()), flush=True)

    # is the signal just a simple rule in disguise?
    sc = {}
    for name, col in (("1-bar reversal", -X["ret_0"].to_numpy()), ("rsi2 reversal", -X["rsi2"].to_numpy()),
                      ("8-bar momentum", X["mom_8"].to_numpy()), ("96-bar momentum", X["mom_96"].to_numpy()),
                      ("hour of day", X["hour_cos"].to_numpy())):
        ok = tested & res & np.isfinite(col)
        sc[name] = dict(direction_auc=round(mm.auc(is_up[ok], col[ok]), 4),
                        corr_with_model=round(float(np.corrcoef(edge[ok], col[ok])[0, 1]), 3))
    print("\nsimple rules vs the model:", json.dumps(sc), flush=True)

    with open("lab/results/audit_H1.json", "w", encoding="utf-8") as fh:
        json.dump(dict(data_quality=q.reset_index().to_dict("records"), lookahead=look, shuffled_auc=shuffled,
                       by_year=rows, costs=report, simple_rules=sc), fh, indent=1, default=lambda o: None)


if __name__ == "__main__":
    main()
