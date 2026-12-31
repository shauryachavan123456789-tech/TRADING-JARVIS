"""25 XAUUSD intraday strategies: 21 on M15, 4 on M5.

Each strategy is written once, for longs. Shorts come from running the same
code on a mirrored price view (prices negated, highs and lows swapped, RSI
flipped), so long and short rules are exact mirrors by construction.

Decisions happen at a bar's close. Window hours are New York time and refer to
the bar's open time, so (2, 5) means bars opening 02:00 to 04:45.
"""
import bisect
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from lab_data import MIN_NS, NY

HOUR_NS = 60 * MIN_NS

# How each column changes in the mirrored (short-side) view.
NEGATE = ["open", "close", "ema5", "ema9", "ema21", "ema50", "ema200", "vwap", "sma20", "macd", "macd_sig",
          "h1_close", "h1_ema50", "h1_ema200", "h1_slope", "mid_open", "pdo", "pdc", "d1_ema20", "st_line", "st_dir"]
SWAP_NEGATE = [("high", "low"), ("bb_up", "bb_lo"), ("kc_up", "kc_lo"), ("don_hi", "don_lo"),
               ("asia_hi", "asia_lo"), ("lon_hi", "lon_lo"), ("nyor_hi", "nyor_lo"), ("pdh", "pdl"),
               ("hi_since_mid", "lo_since_mid"), ("day_hi", "day_lo")]
SWAP = [("pdi", "mdi")]
FLIP_RSI = ["rsi2", "rsi14"]
SKIP = {"tday", "ct_ns", "ny_h", "wd"}


class Frame:
    """Numpy view of one timeframe plus New York time helpers."""

    def __init__(self, df, tf, minutes):
        self.tf, self.minutes, self.bar_ns = tf, minutes, minutes * MIN_NS
        self.n = len(df)
        self.ct = df["ct_ns"].to_numpy(np.int64)
        self.nyh = df["ny_h"].to_numpy(np.float64)
        self.wd = df["wd"].to_numpy()
        self.td, self.tdays = pd.factorize(df["tday"])
        self.dom = self.tdays.day.to_numpy()[self.td]           # calendar day of month of the session
        cuts = np.flatnonzero(np.diff(self.td)) + 1
        self.days = list(zip(np.r_[0, cuts], np.r_[cuts, self.n]))
        ny_naive = df.index.tz_convert(NY).tz_localize(None).asi8
        self.h4b = (ny_naive - 2 * HOUR_NS) // (4 * HOUR_NS)    # H4 candles at 18, 22, 02, 06, 10, 14 NY
        self.raw = {c: df[c].to_numpy(np.float64) for c in df.columns if c not in SKIP}
        self._views, self._at = {}, {}

    def view(self, side):
        if side not in self._views:
            if side == 1:
                v = dict(self.raw)
            else:
                r, v = self.raw, {}
                for c in r:
                    v[c] = r[c]
                for c in NEGATE:
                    if c in r:
                        v[c] = -r[c]
                for a, b in SWAP_NEGATE:
                    if a in r:
                        v[a], v[b] = -r[b], -r[a]
                for a, b in SWAP:
                    v[a], v[b] = r[b], r[a]
                for c in FLIP_RSI:
                    v[c] = 100.0 - r[c]
            self._views[side] = v
        return self._views[side]

    def at(self, i, hour):
        """UTC nanoseconds of `hour` (New York) on bar i's session date."""
        key = (self.td[i], hour)
        if key not in self._at:
            ts = pd.Timestamp(self.tdays[self.td[i]]) + pd.Timedelta(hours=hour)
            self._at[key] = ts.tz_localize(NY, nonexistent="shift_forward", ambiguous=False).tz_convert("UTC").value
        return self._at[key]

    def window(self, s, e, a, b):
        h = self.nyh[s:e]
        return np.flatnonzero((h >= a) & (h < b)) + s


# ---------------------------------------------------------------- helpers

def shift(x, k=1):
    y = np.full(len(x), np.nan)
    y[k:] = x[:-k]
    return y


def roll_min(x, w):
    y = np.full(len(x), np.nan)
    if len(x) >= w:
        y[w - 1:] = sliding_window_view(x, w).min(axis=1)
    return y


def win(F, a, b):
    return (F.nyh >= a) & (F.nyh < b)


def sig(i, price, sl, kind="market", rr=2.0, tp=None, expiry=None, deadline=None, exit_at=None):
    return dict(i=int(i), price=float(price), sl=float(sl), kind=kind, rr=rr, tp=tp,
                expiry=expiry, deadline=deadline, exit_at=exit_at)


def events(v):
    """Break-of-structure events on 3-bar fractal swings, cached on the view.
    Returns (bar, broken swing-high bar, lowest-low bar of the leg, prior swing low price)."""
    if "_ev" in v:
        return v["_ev"]
    H, L, C, k = v["high"], v["low"], v["close"], 3
    n, w = len(H), 7
    sh, sl = np.zeros(n, bool), np.zeros(n, bool)
    if n > w:
        sh[k:n - k] = H[k:n - k] >= sliding_window_view(H, w).max(axis=1)
        sl[k:n - k] = L[k:n - k] <= sliding_window_view(L, w).min(axis=1)
    out, last_hi, lows_i, lows_p = [], None, [], []
    for i in range(n):
        j = i - k
        if j >= 0:
            if sh[j]:
                last_hi = (j, H[j])
            if sl[j]:
                lows_i.append(j)
                lows_p.append(L[j])
        if last_hi is not None and C[i] > last_hi[1]:
            a = last_hi[0]
            ll = a + int(np.argmin(L[a:i + 1]))
            p = bisect.bisect_left(lows_i, a) - 1
            out.append((i, a, ll, lows_p[p] if p >= 0 else np.nan))
            last_hi = None
    v["_ev"] = out
    return out


# ---------------------------------------------------------------- ICT / SMC

def s_asian_sweep(v, F):
    O, H, L, C, A, lo = v["open"], v["high"], v["low"], v["close"], v["atr"], v["asia_lo"]
    out = []
    for s, e in F.days:
        swept, ext, ks = False, np.inf, -1
        for i in F.window(s, e, 1.5, 5.0):
            if np.isnan(lo[i]) or i < 2:
                break
            if not swept:
                if L[i] < lo[i]:
                    swept, ext, ks = True, L[i], i
                continue
            ext = min(ext, L[i])
            if i - ks > 6:
                break
            if L[i] > H[i - 2] and C[i - 1] - O[i - 1] >= 1.0 * A[i] and C[i] > lo[i]:
                out.append(sig(i, (H[i - 2] + L[i]) / 2, ext - 0.1 * A[i], kind="limit",
                               expiry=F.ct[i] + 8 * F.bar_ns, deadline=F.at(i, 12.0)))
                break
    return out


def s_silver_bullet(v, F):
    O, H, L, C, A = v["open"], v["high"], v["low"], v["close"], v["atr"]
    out = []
    for s, e in F.days:
        for a, b in ((3, 4), (10, 11), (14, 15)):
            idx = F.window(s, e, a, b)
            if len(idx) < 3 or idx[0] - 12 < s:
                continue
            ref = L[idx[0] - 12: idx[0]].min()
            swept, ext, ks = False, np.inf, -1
            for i in idx:
                if not swept:
                    if L[i] < ref:
                        swept, ext, ks = True, L[i], i
                    continue
                ext = min(ext, L[i])
                if L[i] > H[i - 2] and C[i - 1] - O[i - 1] >= 1.0 * A[i]:
                    out.append(sig(i, L[i], ext - 0.1 * A[i], kind="limit", expiry=F.at(i, b),
                                   deadline=F.at(i, min(b + 2, 16.75))))
                    break
    return out


def s_ob_retest(v, F):
    O, H, L, C, A = v["open"], v["high"], v["low"], v["close"], v["atr"]
    hc, he, hs = v["h1_close"], v["h1_ema50"], v["h1_slope"]
    out = []
    for i, a, ll, _ in events(v):
        if not (1 <= F.nyh[i] < 11) or not (hc[i] > he[i] and hs[i] > 0):
            continue
        if np.max(np.abs(C[ll:i + 1] - O[ll:i + 1])) < 1.0 * A[i]:
            continue
        k = next((j for j in range(ll, max(ll - 4, -1), -1) if C[j] < O[j]), ll)
        if C[i] > H[k]:
            out.append(sig(i, H[k], L[k] - 0.1 * A[i], kind="limit", expiry=F.ct[i] + 16 * F.bar_ns))
    return out


def s_ote(v, F):
    H, L, A = v["high"], v["low"], v["atr"]
    out = []
    for i, a, ll, _ in events(v):
        if not (1 <= F.nyh[i] < 11):
            continue
        lo, hi = L[ll], H[ll:i + 1].max()
        rng = hi - lo
        if rng < 2.0 * A[i]:
            continue
        z_top, z_bot = hi - 0.62 * rng, hi - 0.79 * rng
        if any(L[m] > H[m - 2] and L[m] >= z_bot and H[m - 2] <= z_top for m in range(max(ll + 2, 2), i + 1)):
            out.append(sig(i, hi - 0.705 * rng, lo - 0.1 * A[i], kind="limit", tp=hi,
                           expiry=F.ct[i] + 16 * F.bar_ns))
    return out


def s_crt(v, F):
    O, H, L, C, A = v["open"], v["high"], v["low"], v["close"], v["atr"]
    b = F.h4b
    starts = np.r_[0, np.flatnonzero(np.diff(b)) + 1]
    ends = np.r_[starts[1:], len(b)]
    bh, bl = np.maximum.reduceat(H, starts), np.minimum.reduceat(L, starts)
    out = []
    for j in range(1, len(starts)):
        s, e = starts[j], ends[j]
        if b[s] - b[starts[j - 1]] != 1:
            continue
        ph, pl = bh[j - 1], bl[j - 1]
        if ph - pl < 1.5 * A[s]:
            continue
        run_lo = np.inf
        for i in range(s, e):
            run_lo = min(run_lo, L[i])
            if not (2 <= F.nyh[i] < 14):
                continue
            if run_lo < pl - 0.05 * A[i] and C[i] > pl and C[i] > O[i]:
                entry, sl = C[i], run_lo - 0.1 * A[i]
                risk = entry - sl
                tp = min(ph, entry + 3 * risk)
                if tp - entry >= 1.5 * risk:
                    out.append(sig(i, entry, sl, tp=tp, deadline=min(F.ct[i] + 6 * HOUR_NS, F.at(i, 16.75))))
                break
    return out


def s_turtle_soup(v, F):
    O, C, A, pdl, lom = v["open"], v["close"], v["atr"], v["pdl"], v["lo_since_mid"]
    out = []
    for s, e in F.days:
        for i in F.window(s, e, 2, 11):
            if np.isnan(pdl[i]):
                break
            if lom[i] < pdl[i] - 0.2 * A[i] and C[i] > pdl[i] and C[i] > O[i]:
                out.append(sig(i, C[i], lom[i] - 0.1 * A[i]))
                break
    return out


def s_po3(v, F):
    C, A, mo, lom = v["close"], v["atr"], v["mid_open"], v["lo_since_mid"]
    pdc, pdo, dema = v["pdc"], v["pdo"], v["d1_ema20"]
    out = []
    for s, e in F.days:
        idx = F.window(s, e, 2, 7)
        if len(idx) == 0 or not (pdc[idx[0]] > pdo[idx[0]] and pdc[idx[0]] > dema[idx[0]]):
            continue
        for i in idx:
            if np.isnan(mo[i]):
                break
            if lom[i] < mo[i] - 0.5 * A[i] and C[i] > mo[i] and C[i - 1] <= mo[i]:
                out.append(sig(i, C[i], lom[i] - 0.1 * A[i]))
                break
    return out


def s_ny_judas(v, F):
    O, L, C, A, llo = v["open"], v["low"], v["close"], v["atr"], v["lon_lo"]
    out = []
    for s, e in F.days:
        run = np.inf
        for i in F.window(s, e, 7, 10):
            if np.isnan(llo[i]):
                break
            run = min(run, L[i])
            if run < llo[i] - 0.1 * A[i] and C[i] > llo[i] and C[i] > O[i]:
                out.append(sig(i, C[i], run - 0.1 * A[i]))
                break
    return out


def s_london_close(v, F):
    O, C, A, mo, lom, d1a, r = v["open"], v["close"], v["atr"], v["mid_open"], v["lo_since_mid"], v["d1_atr"], v["rsi14"]
    out = []
    for s, e in F.days:
        for i in F.window(s, e, 10, 11.5):
            move = mo[i] - lom[i]
            engulf = C[i - 1] < O[i - 1] and C[i] > O[i] and C[i] >= O[i - 1] and O[i] <= C[i - 1]
            if move >= 0.6 * d1a[i] and r[i] < 40 and engulf:
                entry, sl = C[i], lom[i] - 0.1 * A[i]
                risk = entry - sl
                tp = min(lom[i] + 0.5 * move, entry + 3 * risk)
                if tp - entry >= 1.0 * risk:
                    out.append(sig(i, entry, sl, tp=tp, deadline=F.at(i, 15.0)))
                    break
    return out


def s_ifvg(v, F):
    O, H, L, C, A, hc, he = v["open"], v["high"], v["low"], v["close"], v["atr"], v["h1_close"], v["h1_ema50"]
    out, zones = [], []
    for i in range(2, F.n):
        zones = [z for z in zones if i - z[0] <= 24]
        if zones and 1 <= F.nyh[i] < 12 and hc[i] > he[i] and C[i] - O[i] >= 0.6 * A[i]:
            for z in reversed(zones):
                if C[i] > z[1] >= O[i]:
                    out.append(sig(i, z[1], z[2] - 0.2 * A[i], kind="limit", expiry=F.ct[i] + 12 * F.bar_ns))
                    zones.remove(z)
                    break
        if H[i] < L[i - 2] and L[i - 2] - H[i] >= 0.3 * A[i]:
            zones.append((i, L[i - 2], H[i]))
    return out


def _breaker_zone(v, a, i):
    O, H, C = v["open"], v["high"], v["close"]
    k = next((j for j in range(a, max(a - 4, -1), -1) if C[j] > O[j]), None)
    return None if k is None or C[i] <= H[k] else k


def s_breaker(v, F):
    H, L, A = v["high"], v["low"], v["atr"]
    out = []
    for i, a, ll, prior in events(v):
        if not (1 <= F.nyh[i] < 12) or np.isnan(prior) or L[ll] >= prior:
            continue
        k = _breaker_zone(v, a, i)
        if k is not None:
            out.append(sig(i, H[k], L[k] - 0.2 * A[i], kind="limit", expiry=F.ct[i] + 16 * F.bar_ns))
    return out


def s_unicorn(v, F):
    H, L, A = v["high"], v["low"], v["atr"]
    out = []
    for i, a, ll, prior in events(v):
        if not (1 <= F.nyh[i] < 12) or np.isnan(prior) or L[ll] >= prior:
            continue
        k = _breaker_zone(v, a, i)
        if k is None:
            continue
        best = None
        for m in range(max(ll + 2, 2), i + 1):
            if L[m] > H[m - 2]:
                lo, hi = max(H[m - 2], L[k]), min(L[m], H[k])
                if hi > lo:
                    best = (lo, hi)
        if best:
            out.append(sig(i, sum(best) / 2, L[k] - 0.2 * A[i], kind="limit", expiry=F.ct[i] + 16 * F.bar_ns))
    return out


# ---------------------------------------------------------------- session breakouts

def s_london_breakout(v, F):
    C, A, ah, al, d1a = v["close"], v["atr"], v["asia_hi"], v["asia_lo"], v["d1_atr"]
    out = []
    for s, e in F.days:
        for i in F.window(s, e, 2, 5):
            rng = ah[i] - al[i]
            if not (0.15 * d1a[i] <= rng <= 0.6 * d1a[i]) or C[i] < al[i]:
                break
            if C[i] > ah[i] + 0.1 * A[i]:
                out.append(sig(i, C[i], (ah[i] + al[i]) / 2, deadline=F.at(i, 12.0)))
                break
    return out


def s_ny_orb(v, F):
    C, A, oh, ol = v["close"], v["atr"], v["nyor_hi"], v["nyor_lo"]
    out = []
    for s, e in F.days:
        for i in F.window(s, e, 9, 11):
            w = oh[i] - ol[i]
            if not (1.5 * A[i] <= w <= 6 * A[i]) or C[i] < ol[i]:
                break
            if C[i] > oh[i]:
                out.append(sig(i, C[i], (oh[i] + ol[i]) / 2, deadline=F.at(i, 13.0)))
                break
    return out


# ---------------------------------------------------------------- mean reversion

def s_rsi2(v, F):
    C, A, e5, e200, r2, hc, he = v["close"], v["atr"], v["ema5"], v["ema200"], v["rsi2"], v["h1_close"], v["h1_ema50"]
    out = []
    for i in np.flatnonzero((C > e200) & (hc > he) & (r2 < 10) & win(F, 2, 15)):
        j = next((j for j in range(i + 1, min(i + 17, F.n)) if C[j] > e5[j]), min(i + 16, F.n - 1))
        out.append(sig(i, C[i], C[i] - 2 * A[i], tp=C[i] + 10 * A[i], exit_at=int(F.ct[j])))
    return out


def s_bb_asia(v, F):
    C, A, lo, mid, r = v["close"], v["atr"], v["bb_lo"], v["sma20"], v["rsi14"]
    out = []
    for i in np.flatnonzero((C < lo) & (r < 30) & win(F, 19, 24)):
        if mid[i] - C[i] >= 0.5 * A[i]:
            out.append(sig(i, C[i], C[i] - 1.5 * A[i], tp=mid[i], deadline=F.ct[i] + 3 * HOUR_NS))
    return out


def s_vwap_rev(v, F):
    C, A, vw, r = v["close"], v["atr"], v["vwap"], v["rsi14"]
    out = []
    for i in np.flatnonzero(((C - vw) / A <= -2.0) & (r < 30) & win(F, 8, 12)):
        out.append(sig(i, C[i], C[i] - 1.5 * A[i], tp=vw[i], deadline=F.ct[i] + 3 * HOUR_NS))
    return out


# ---------------------------------------------------------------- trend and indicators

def s_ema_pullback(v, F):
    O, L, C, A, r = v["open"], v["low"], v["close"], v["atr"], v["rsi14"]
    e21, e50, e200 = v["ema21"], v["ema50"], v["ema200"]
    up = (e50 > e200) & (e50 > shift(e50, 5)) & (e200 > shift(e200, 5))
    rmin = roll_min(r, 5)
    cond = up & (L <= e21 + 0.3 * A) & (C > e21) & (C > O) & (rmin >= 35) & (rmin <= 50) & (r > shift(r)) & win(F, 2, 12)
    return [sig(i, C[i], C[i] - 1.5 * A[i]) for i in np.flatnonzero(cond)]


def s_vwap_pullback(v, F):
    O, L, C, A, vw, hc, he = v["open"], v["low"], v["close"], v["atr"], v["vwap"], v["h1_close"], v["h1_ema50"]
    cond = ((vw > shift(vw, 6)) & (hc > he) & (L <= vw) & (C > vw) & (C > O) & (shift(C) > shift(vw))
            & win(F, 8.5, 11.5))
    return [sig(i, C[i], min(L[i], L[i - 1]) - 0.2 * A[i], deadline=F.at(i, 14.0)) for i in np.flatnonzero(cond)]


def s_supertrend(v, F):
    C, A, d, line = v["close"], v["atr"], v["st_dir"], v["st_line"]
    hc, he, hs = v["h1_close"], v["h1_ema50"], v["h1_slope"]
    cond = (d == 1) & (shift(d) == -1) & (hc > he) & (hs > 0) & win(F, 2, 12)
    # At a flip the line sits ~3 ATR away, so cap the stop at 2 ATR
    return [sig(i, C[i], max(line[i] - 0.1 * A[i], C[i] - 2 * A[i])) for i in np.flatnonzero(cond)]


def s_donchian(v, F):
    C, A = v["close"], v["atr"]
    cond = (C > v["don_hi"]) & (v["adx"] > 20) & (v["pdi"] > v["mdi"]) & win(F, 2, 12)
    return [sig(i, C[i], C[i] - 1.5 * A[i]) for i in np.flatnonzero(cond)]


def s_squeeze(v, F):
    C, A = v["close"], v["atr"]
    sq = (v["bb_up"] < v["kc_up"]) & (v["bb_lo"] > v["kc_lo"])
    c = np.cumsum(sq)
    run = (c - np.maximum.accumulate(np.where(~sq, c, 0))).astype(float)
    cond = (shift(run) >= 6) & ~sq & (C > shift(C, 12)) & (C > v["sma20"]) & win(F, 1, 13)
    return [sig(i, C[i], C[i] - 1.5 * A[i]) for i in np.flatnonzero(cond)]


def s_macd(v, F):
    L, C, A, m, sg = v["low"], v["close"], v["atr"], v["macd"], v["macd_sig"]
    cond = (m > sg) & (shift(m) <= shift(sg)) & (m < 0) & (C > v["ema200"]) & win(F, 2, 15)
    lo10 = roll_min(L, 10)
    out = []
    for i in np.flatnonzero(cond):
        sl = lo10[i] - 0.1 * A[i]
        if 0.6 * A[i] <= C[i] - sl <= 2.5 * A[i]:
            out.append(sig(i, C[i], sl, rr=1.5))
    return out


def s_ema_cross_adx(v, F):
    C, A, e9, e21 = v["close"], v["atr"], v["ema9"], v["ema21"]
    cond = ((e9 > e21) & (shift(e9) <= shift(e21)) & (C > v["ema200"]) & (v["adx"] > 25)
            & (v["h1_close"] > v["h1_ema50"]) & win(F, 2, 12))
    return [sig(i, C[i], C[i] - 1.5 * A[i]) for i in np.flatnonzero(cond)]


def s_round_number(v, F):
    O, H, L, C, A = v["open"], v["high"], v["low"], v["close"], v["atr"]
    lvl = np.floor(C / 10.0) * 10.0
    rng, wick = H - L, np.minimum(O, C) - L
    cond = ((L <= lvl + 0.1 * A) & (L >= lvl - 0.5 * A) & (wick >= 0.6 * rng) & (rng >= 0.8 * A)
            & (v["h1_close"] > v["h1_ema50"]) & win(F, 2, 12))
    return [sig(i, C[i], L[i] - 0.1 * A[i]) for i in np.flatnonzero(cond)]


# ---------------------------------------------------------------- registry

@dataclass
class Spec:
    id: str
    name: str
    family: str
    tf: str
    fn: Callable
    rule: str


STRATEGIES = [
    Spec("S01", "Asian sweep → FVG", "ICT / SMC", "M15", s_asian_sweep,
         "London (01:30–05:00) sweeps the Asian range, displacement candle ≥1 ATR leaves an FVG; limit at FVG midpoint, stop past the sweep, 2R."),
    Spec("S02", "Silver Bullet", "ICT / SMC", "M5", s_silver_bullet,
         "In 03–04, 10–11 or 14–15 NY: sweep of the prior hour's low/high, first M5 FVG after displacement; limit at FVG edge, stop past sweep, 2R."),
    Spec("S03", "Order block retest", "ICT / SMC", "M15", s_ob_retest,
         "H1 trend up, M15 break of structure with displacement; limit at the last opposite candle (OB) before the move, stop past the OB, 2R."),
    Spec("S04", "OTE retracement", "ICT / SMC", "M15", s_ote,
         "After a BOS leg ≥2 ATR with an FVG inside 62–79%: limit at 70.5% retracement, stop past the leg origin, target the leg high."),
    Spec("S05", "EMA trend pullback", "Trend", "M15", s_ema_pullback,
         "EMA50 > EMA200, both rising; pullback to EMA21 ± 0.3 ATR, RSI dips to 35–50 and turns up, bullish close; stop 1.5 ATR, 2R."),
    Spec("S06", "Candle Range Theory (H4)", "ICT / SMC", "M15", s_crt,
         "An H4 candle sweeps the previous H4 low and an M15 closes back inside; stop past the sweep, target the previous H4 high (1.5–3R)."),
    Spec("S07", "Turtle Soup (PDH/PDL)", "ICT / SMC", "M15", s_turtle_soup,
         "02:00–11:00: price runs the previous day's low by ≥0.2 ATR then closes back above it; stop past the run, 2R."),
    Spec("S08", "Power of 3 (midnight open)", "ICT / SMC", "M15", s_po3,
         "Bullish daily bias; 02:00–07:00 price dips ≥0.5 ATR under the midnight open then reclaims it; stop under the dip, 2R."),
    Spec("S09", "NY Judas swing", "ICT / SMC", "M15", s_ny_judas,
         "07:00–10:00: New York runs the London session low then closes back inside; stop past the run, 2R."),
    Spec("S10", "London close reversal", "ICT / SMC", "M15", s_london_close,
         "10:00–11:30 after a day move ≥0.6 daily ATR, RSI stretched and an engulfing candle; target a 50% retrace of the day (1–3R)."),
    Spec("S11", "Inverse FVG", "ICT / SMC", "M15", s_ifvg,
         "A bearish FVG from the last 6 hours is closed through by a ≥0.6 ATR candle with H1 trend up; limit at the gap top, stop under the gap, 2R."),
    Spec("S12", "Breaker block", "ICT / SMC", "M15", s_breaker,
         "High, sweep of the prior swing low, then break of that high; limit at the last up-candle of the old high, stop under it, 2R."),
    Spec("S13", "Unicorn (breaker + FVG)", "ICT / SMC", "M15", s_unicorn,
         "Breaker block that overlaps an FVG from the breakout leg; limit at the overlap midpoint, stop under the breaker, 2R."),
    Spec("S14", "London breakout", "Session breakout", "M15", s_london_breakout,
         "Asian range 15–60% of daily ATR; first M15 close above it during 02:00–05:00; stop at range midpoint, 2R, flat by noon."),
    Spec("S15", "NY opening range breakout", "Session breakout", "M5", s_ny_orb,
         "08:30–09:00 range; first M5 close beyond it during 09:00–11:00; stop at the range midpoint, 2R, flat by 13:00."),
    Spec("S16", "RSI(2) pullback", "Mean reversion", "M15", s_rsi2,
         "Price above EMA200 and H1 EMA50; RSI(2) < 10; exit on the first close above EMA5 (max 4h), 2 ATR emergency stop."),
    Spec("S17", "Bollinger reversion (Asia)", "Mean reversion", "M15", s_bb_asia,
         "19:00–00:00: close under the lower 20,2 band with RSI < 30; target the middle band, stop 1.5 ATR, max 3h."),
    Spec("S18", "VWAP reversion", "Mean reversion", "M15", s_vwap_rev,
         "08:00–12:00: close ≥2 ATR below session VWAP with RSI < 30; target VWAP, stop 1.5 ATR, max 3h."),
    Spec("S19", "VWAP trend pullback", "Trend", "M5", s_vwap_pullback,
         "08:30–11:30: VWAP rising, H1 trend up; M5 dips to VWAP and closes back above it bullish; stop under the dip, 2R."),
    Spec("S20", "Supertrend flip", "Trend", "M15", s_supertrend,
         "Supertrend(10,3) flips up with H1 EMA50 rising; stop at the Supertrend line, capped at 2 ATR, 2R."),
    Spec("S21", "Donchian breakout", "Trend", "M15", s_donchian,
         "Close above the 20-bar high with ADX > 20 and +DI > −DI, 02:00–12:00; stop 1.5 ATR, 2R."),
    Spec("S22", "Volatility squeeze breakout", "Trend", "M15", s_squeeze,
         "Bollinger bands inside Keltner for ≥6 bars, then release with 3-hour momentum up and close above SMA20; stop 1.5 ATR, 2R."),
    Spec("S23", "MACD cross + EMA200", "Trend", "M15", s_macd,
         "Price above EMA200, MACD crosses its signal below zero; stop under the 10-bar low (0.6–2.5 ATR), 1.5R."),
    Spec("S24", "EMA 9/21 cross + ADX", "Trend", "M5", s_ema_cross_adx,
         "M5 EMA9 crosses above EMA21, price above EMA200, ADX > 25, H1 trend up; stop 1.5 ATR, 2R."),
    Spec("S25", "Round-number rejection", "Price action", "M15", s_round_number,
         "M15 candle tags a $10 handle, wick ≥60% of a ≥0.8 ATR range, H1 trend up; stop under the wick, 2R."),
]


def run_strategy(spec, F, per_day=2, rr=None):
    """Run one strategy on both sides; returns signal dicts in real (unmirrored) prices.
    `rr` overrides the target multiple for strategies with a fixed-R target."""
    out = []
    for side in (1, -1):
        v = F.view(side)
        A = v["atr"]
        for s in spec.fn(v, F):
            i, price, sl = s["i"], s["price"], s["sl"]
            risk = price - sl
            if not (np.isfinite(risk) and risk > 0 and risk >= 0.3 * A[i] and risk >= 0.3):
                continue
            tp = s["tp"] if s["tp"] is not None else price + (rr or s["rr"]) * risk
            if not (np.isfinite(tp) and tp > price):
                continue
            out.append(dict(
                strat=spec.id, tf=F.tf, i=i, t=int(F.ct[i]), side=side, kind=s["kind"],
                price=side * price, sl=side * sl, tp=side * tp,
                expiry=s["expiry"], deadline=s["deadline"] if s["deadline"] is not None else F.at(i, 16.75),
                exit_at=s["exit_at"],
                filt_ok=bool(0.5 <= F.raw["atr_rel"][i] <= 2.5
                             and not (F.wd[i] == 4 and F.nyh[i] >= 12)
                             and not (F.wd[i] == 4 and F.dom[i] <= 7 and 8 <= F.nyh[i] < 9))))
    out.sort(key=lambda s: s["t"])
    kept, count = [], {}
    for s in out:
        key = F.td[s["i"]]
        if count.get(key, 0) < per_day:
            kept.append(s)
            count[key] = count.get(key, 0) + 1
    return kept
