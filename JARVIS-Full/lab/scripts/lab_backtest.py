"""Turn signals into trades on M1 bars, then score them.

Rules that keep the numbers honest:
- Market orders fill at the signal bar's close; everything after is checked on M1.
- Limit orders need price to trade 2 cents through the level, are cancelled if
  the target trades first, and can't hit their target on the fill bar.
- If stop and target are both touched in one M1 bar, the stop wins.
- A gap through the stop fills at the open. Every trade pays `cost_bp` basis
  points of price as spread + commission, charged in R.
- One open trade per strategy at a time.
"""
import numpy as np
import pandas as pd

from lab_data import MIN_NS

TICK = 0.02
NEVER = 1 << 40


class M1:
    """Fill bars: M1 normally, or M15 when that is all the data there is."""

    def __init__(self, m1, minutes=1):
        self.t, self.bar_ns = m1.index.asi8, minutes * MIN_NS
        self.o, self.h, self.l, self.c = (m1[k].to_numpy(np.float64) for k in ("open", "high", "low", "close"))


def _trade(s, entry, px, how, k, M, cost_bp):
    side = s["side"]
    risk = side * (entry - s["sl"])
    if risk <= 0:
        return None
    r = side * (px - entry) / risk
    cost = cost_bp * 1e-4 * entry / risk
    return dict(s, entry=entry, exit=px, how=how, exit_t=int(M.t[k]) + M.bar_ns, risk=risk,
                r_gross=r, cost_r=cost, r=r - cost)


def resolve(s, M, cost_bp):
    t, o, h, l, c = M.t, M.o, M.h, M.l, M.c
    side, price, sl, tp = s["side"], s["price"], s["sl"], s["tp"]
    i0 = int(np.searchsorted(t, s["t"], "left"))
    dl = s["deadline"] if s["exit_at"] is None else min(s["deadline"], s["exit_at"])
    i_end = int(np.searchsorted(t, dl, "left"))
    if i0 >= len(t) or i_end <= i0:
        return None

    if s["kind"] == "market":
        entry, fill, start = price, i0, i0
    else:
        i_exp = min(int(np.searchsorted(t, s["expiry"], "left")), i_end)
        if i_exp <= i0:
            return None
        seg = slice(i0, i_exp)
        touch = (l[seg] <= price - TICK) if side == 1 else (h[seg] >= price + TICK)
        if not touch.any():
            return None
        j = int(np.argmax(touch))
        ran = (h[i0:i0 + j] >= tp) if side == 1 else (l[i0:i0 + j] <= tp)
        if ran.any():
            return None
        fill = i0 + j
        entry = min(price, o[fill]) if side == 1 else max(price, o[fill])
        if side * (entry - sl) <= 0:
            return None
        start = fill + 1
        if (side == 1 and l[fill] <= sl) or (side == -1 and h[fill] >= sl):
            return _trade(s, entry, sl, "sl", fill, M, cost_bp)

    if start >= i_end:
        k = max(fill, i_end - 1)
        return _trade(s, entry, c[k], "time", k, M, cost_bp)
    seg = slice(start, i_end)
    hit_sl = (l[seg] <= sl) if side == 1 else (h[seg] >= sl)
    hit_tp = (h[seg] >= tp) if side == 1 else (l[seg] <= tp)
    ks = int(np.argmax(hit_sl)) if hit_sl.any() else NEVER
    kt = int(np.argmax(hit_tp)) if hit_tp.any() else NEVER
    if ks <= kt and ks != NEVER:
        k = start + ks
        px = min(sl, o[k]) if side == 1 else max(sl, o[k])
        return _trade(s, entry, px, "sl_tie" if ks == kt else "sl", k, M, cost_bp)   # sl_tie: target touched too
    if kt != NEVER:
        return _trade(s, entry, tp, "tp", start + kt, M, cost_bp)
    return _trade(s, entry, c[i_end - 1], "time", i_end - 1, M, cost_bp)


def backtest(signals, M, cost_bp):
    by = {}
    for s in sorted(signals, key=lambda s: s["t"]):
        by.setdefault(s["strat"], []).append(s)
    trades = []
    for ss in by.values():
        busy = -1
        for s in ss:
            if s["t"] < busy:
                continue
            tr = resolve(s, M, cost_bp)
            if tr is not None:
                trades.append(tr)
                busy = tr["exit_t"]
    df = pd.DataFrame(trades)
    if len(df):
        df = df.sort_values("t", kind="stable").reset_index(drop=True)
        df["time"] = pd.to_datetime(df["t"], utc=True)
        df["year"] = df["time"].dt.year
    return df


def metrics(r):
    r = np.asarray(r, dtype=float)
    n = len(r)
    if n == 0:
        return dict(n=0, wr=None, exp=None, pf=None, total=0.0, maxdd=0.0, avg_win=None, avg_loss=None)
    pos, neg = r[r > 0], r[r <= 0]
    eq = np.cumsum(r)
    dd = float(np.max(np.maximum.accumulate(np.r_[0.0, eq])[1:] - eq))
    pf = float(pos.sum() / -neg.sum()) if neg.sum() < 0 else 99.0
    return dict(n=n, wr=round(float((r > 0).mean()), 4), exp=round(float(r.mean()), 4), pf=round(min(pf, 99.0), 3),
                total=round(float(r.sum()), 2), maxdd=round(dd, 2),
                avg_win=round(float(pos.mean()), 3) if len(pos) else None,
                avg_loss=round(float(neg.mean()), 3) if len(neg) else None)


def monthly_equity(df):
    """Cumulative R at each month end, for sparkline charts."""
    if not len(df):
        return []
    m = df.set_index("time")["r"].resample("ME").sum().cumsum()
    return [[ts.strftime("%Y-%m"), round(float(x), 2)] for ts, x in m.items()]
