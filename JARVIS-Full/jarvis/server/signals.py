"""Every strategy's entry rules, in one place.

build_search.py runs this file over the whole M15 history to test each entry type against every
filter combination. The live server runs the same file over recent candles, so a signal on the
chart is exactly the rule that was tested. Entries are on an M15 close and times are UK."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

COST = 0.30                      # dollars of spread per trade
CLOSE = 1245                     # the candle that ends at 21:00 UK
BOOK = Path(__file__).resolve().parents[1] / "playbook" / "strategies.json"
SLOTS = ((465, "08:00"), (585, "10:00"), (795, "13:30"), (915, "15:30"), (975, "16:30"), (1065, "18:00"))

# base -> (chart code, when it is decided, the entry rule, the exit rule)
RULES = {
    "Asia sweep reversal": ("AS", "07:00 to 10:00 UK", "London takes the Asia high or low and the M15 candle closes back inside. Trade back into the range.", "Stop just past the sweep, target 2R, out at 21:00 UK."),
    "London breakout": ("LB", "07:00 to 10:00 UK", "An M15 close a quarter of an ATR outside the Asia range. Trade the break.", "Stop 1.5 M15 ATRs, target 2R, out at 21:00 UK."),
    "Previous day sweep": ("PS", "12:30 to 16:00 UK", "Price takes yesterday's high or low and the M15 candle closes back inside. Trade the reversal.", "Stop just past the sweep, target 2R, out at 21:00 UK."),
    "London sweep in New York": ("LS", "12:30 to 16:00 UK", "New York takes the London high or low and closes back inside. Trade the reversal.", "Stop just past the sweep, target 2R, out at 21:00 UK."),
    "New York opening range": ("OR", "15:00 to 17:00 UK", "An M15 close outside the 14:30 to 15:00 UK range. Trade the break.", "Stop at the other side of the range, target 2R, out at 21:00 UK."),
    "H1 EMA pullback": ("EP", "07:00 to 17:00 UK", "With the daily trend, price dips to the H1 EMA20 and the M15 candle closes back beyond it.", "Stop 1.5 M15 ATRs, target 2R, out at 21:00 UK."),
    "Inside day breakout": ("ID", "07:00 to 17:00 UK", "Yesterday sat inside the day before. An M15 close beyond yesterday's high or low.", "Stop at the middle of yesterday's range, target 2R, out at 21:00 UK."),
    "RSI dip in trend": ("RD", "07:00 to 17:00 UK", "M15 RSI under 30 in a daily uptrend, or over 70 in a downtrend. Trade with the trend.", "Stop 2 M15 ATRs, target 1.5R, out at 21:00 UK."),
    "Yesterday's extreme break": ("YB", "07:00 to 17:00 UK", "The first M15 close beyond yesterday's high or low. Trade the break.", "Stop 1.5 M15 ATRs, target 2R, out at 21:00 UK."),
    "Displacement follow": ("DF", "07:00 to 17:00 UK", "An M15 candle at least twice the usual size that closes in its outer quarter. Trade its direction.", "Stop at the candle's middle, target 2R, out at 21:00 UK."),
    "Overnight drift": ("ON", "21:00 UK", "Buy the 21:00 UK close.", "Stop half a daily ATR, out at 07:15 UK."),
    "Asia sets London": ("AL", "07:15 UK", "Asia moved more than 0.2 daily ATRs. Trade the same way.", "Stop half a daily ATR, out at 12:15 UK."),
    "London sets New York": ("LN", "13:45 UK", "The London morning moved more than 0.3 daily ATRs. Trade the same way.", "Stop half a daily ATR, out at 21:00 UK."),
    "Trend day into the close": ("TD", "16:15 UK", "Gold is more than 0.7 daily ATRs from the day's open and in the outer fifth of the day's range. Trade that way.", "Stop 0.4 daily ATRs, out at 21:00 UK."),
    "20-day breakout swing": ("BO", "21:00 UK", "The day closes beyond the 20-day high or low. Trade the break.", "Stop 2 daily ATRs. Out on a daily close back through the 10-day extreme, or after 10 days."),
    "Two-day pullback": ("DP", "21:00 UK", "Two daily closes in a row against the daily EMA trend. Trade with the trend.", "Stop 1.5 daily ATRs. Out on the first daily close beyond the previous day's extreme, or after 5 days."),
    "Strong close follow-through": ("SC", "21:00 UK", "A day bigger than one daily ATR that closes in the outer 15% of its range. Trade that way.", "Stop one daily ATR, out at 21:00 UK the next day."),
    "Monday sets the week": ("MW", "Tuesday 07:15 UK", "Monday moved more than 0.3 daily ATRs. Trade the same way.", "Stop 1.5 daily ATRs, out Friday 21:00 UK."),
    "Quiet day breakout": ("QB", "07:00 to 17:00 UK", "Yesterday was the narrowest day of seven. An M15 close beyond its high or low.", "Stop one of yesterday's ranges away, target 2R, out at 21:00 UK the next day."),
}
for _minute, _label in SLOTS:
    RULES[f"Trend slot {_label}"] = ("T" + _label[:2], f"{_label} UK", f"Enter with the daily trend at {_label} UK.", "Stop 2.7 M15 ATRs, target 3R, out after 24 hours.")

FILTERS = {
    "strong": "daily trend strength 1.75 or more on the trade's side", "trend1": "daily trend strength 1.0 or more on the trade's side",
    "with": "daily trend strength 0.5 or more on the trade's side", "against": "against the daily trend", "flat": "daily trend strength under 1 either way",
    "emas": "daily close and EMA20 both beyond the EMA50 on the trade's side", "yday_with": "yesterday closed in the trade's direction", "yday_against": "yesterday closed against the trade",
    "vol_high": "daily ATR above 1.1 times its 60-day average", "vol_low": "daily ATR under 0.9 times its 60-day average",
    "big_day": "the last finished day was bigger than one daily ATR", "small_day": "the last finished day was under 0.7 daily ATRs",
    "strong_close": "the last finished day closed in the outer 30% of its range on the trade's side", "week_with": "price is beyond this week's open on the trade's side",
    "h1_with": "H1 price and EMA20 both beyond the H1 EMA50 on the trade's side", "h1_against": "H1 price on the wrong side of its EMA50", "h4_with": "price beyond the H4 EMA50 on the trade's side",
    "rsi15_high": "M15 RSI above 60 in the trade's direction", "rsi15_low": "M15 RSI under 40 in the trade's direction",
    "h1rsi_hot": "H1 RSI above 70 in the trade's direction", "h1rsi_mid": "H1 RSI between 50 and 70 in the trade's direction", "h1rsi_cool": "H1 RSI under 50 in the trade's direction",
    "cheap": "entry in the cheaper half of today's range for that side", "dear": "entry in the dearer half of today's range for that side",
    "beyond_yday": "price already beyond yesterday's extreme on the trade's side", "inside_yday": "price inside yesterday's range",
    "day_with": "today already 0.3 daily ATRs in the trade's direction", "day_against": "today 0.3 daily ATRs against the trade",
    "m15_busy": "M15 ATR above 1.2 times its one-day average", "m15_quiet": "M15 ATR under 0.8 times its one-day average",
    "near_extreme": "within one daily ATR of the 20-day extreme on the trade's side",
    "model": "the H1 model leans the trade's way by 0.05 or more", "model_strong": "the H1 model leans the trade's way by 0.10 or more", "model_against": "the H1 model leans against the trade",
    "buy": "buys only", "sell": "sells only", "not_fri": "Monday to Thursday",
    "mon": "Mondays", "tue": "Tuesdays", "wed": "Wednesdays", "thu": "Thursdays", "fri": "Fridays",
}


def _tr(f):
    prev = f.close.shift()
    return pd.concat([f.high - f.low, (f.high - prev).abs(), (f.low - prev).abs()], axis=1).max(axis=1)


def _rsi(c, n=14):
    d = c.diff()
    up, down = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(), (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / down.replace(0, np.nan))


def load_model(root):
    """The H1 model's reads: the lab's history, then the forward test's live file. Returns close times and up-minus-down."""
    parts = []
    for path in (Path(root) / "lab" / "results" / "market_preds_H1.csv.gz", Path(root) / "lab" / "forward" / "reads_h1.csv"):
        if path.exists():
            try:
                parts.append(pd.read_csv(path, usecols=["close_ns", "p_up", "p_dn"]))
            except Exception:
                pass
    if not parts:
        return None
    p = pd.concat(parts).dropna().drop_duplicates("close_ns", keep="last").sort_values("close_ns")
    return p.close_ns.to_numpy(dtype="int64"), (p.p_up - p.p_dn).to_numpy(dtype="float64")


class Market:
    """M15 candles (UTC index) plus everything a rule may look at, with nothing from the future."""

    def __init__(self, b, model=None):
        b = b[["open", "high", "low", "close"]].astype("float64")
        b = b[~b.index.duplicated()].sort_index()
        self.b, self.n = b, len(b)
        n, loc = self.n, b.index.tz_convert("Europe/London")
        self.ts = b.index.asi8
        self.O, self.H, self.L, self.C = O, H, L, C = [b[c].to_numpy() for c in ("open", "high", "low", "close")]
        self.hm = hm = np.asarray(loc.hour * 60 + loc.minute)
        self.dow = np.asarray(loc.dayofweek)
        self.day, dates = pd.factorize(loc.normalize().tz_localize(None))
        day, idx, D = self.day, np.arange(n), len(dates)

        first, last = np.full(D, n), np.full(D, -1)
        inner = hm <= CLOSE
        np.minimum.at(first, day, idx)
        np.maximum.at(last, day[inner], idx[inner])
        hi, lo, fh, fl = np.full(D, -np.inf), np.full(D, np.inf), np.full(D, -np.inf), np.full(D, np.inf)
        np.maximum.at(hi, day[inner], H[inner]); np.minimum.at(lo, day[inner], L[inner])
        np.maximum.at(fh, day, H); np.minimum.at(fl, day, L)
        ok = (np.bincount(day, minlength=D) >= 40) & (np.bincount(day[inner], minlength=D) >= 30)
        if D and self.dow[-1] < 5 and last[D - 1] >= 0:
            ok[D - 1] = True                                    # the day still forming counts as a trading day
        codes = np.flatnonzero(ok)
        d = pd.DataFrame(dict(code=codes, first=first[codes], last=last[codes], open=O[first[codes]], high=hi[codes], low=lo[codes],
                              close=C[last[codes]], fhigh=fh[codes], flow=fl[codes], date=dates[codes]))
        d["dow"] = d.date.dt.dayofweek
        d["complete"] = (hm[d["last"].to_numpy()] == CLOSE) | (d["last"] < n - 1)
        prev = d.close.shift()
        d["atr"] = pd.concat([d.high - d.low, (d.high - prev).abs(), (d.low - prev).abs()], axis=1).max(axis=1).rolling(14).mean()
        d["e20"], d["e50"] = d.close.ewm(span=20, adjust=False).mean(), d.close.ewm(span=50, adjust=False).mean()
        d["strength"] = (d.close - d.e50) / d.atr
        d["up"], d["down"] = (d.close > d.e50) & (d.e20 > d.e50), (d.close < d.e50) & (d.e20 < d.e50)
        d["hi20"], d["lo20"] = d.high.shift().rolling(20).max(), d.low.shift().rolling(20).min()
        d["hi10"], d["lo10"] = d.high.shift().rolling(10).max(), d.low.shift().rolling(10).min()
        d["top20"], d["bot20"] = d.high.rolling(20).max(), d.low.rolling(20).min()
        d["range"] = d.high - d.low
        d["nr7"] = d.range == d.range.rolling(7).min()
        d["pos"] = (d.close - d.low) / d.range.where(d.range > 0)
        d["chg"] = d.close - prev
        d["inside"] = (d.fhigh < d.fhigh.shift()) & (d.flow > d.flow.shift())
        d["ratio"] = d.atr / d.atr.rolling(60).mean()
        iso = d.date.dt.isocalendar()
        d["week_open"] = d.groupby([iso.year.to_numpy(), iso.week.to_numpy()]).open.transform("first")
        self.d = d

        k_of = np.full(D, -1)
        k_of[codes] = np.arange(len(codes))
        self.own = k_of[day]                                                    # this candle's own day in the table, or -1
        self.prev = np.searchsorted(codes, day) - 1                             # the last trading day before this candle's date
        self.ctx = np.where((hm >= CLOSE) & (self.own >= 0), self.own, self.prev)   # the last finished day when this candle closes
        end = np.where(d.complete, d["last"], n)
        self.day_end = np.where(self.own >= 0, end[np.clip(self.own, 0, None)] if len(d) else n, n)   # the day's 21:00 candle, or n while unknown
        self.closing = np.zeros(n, dtype=bool)
        self.closing[d["last"][d.complete].to_numpy()] = True

        self.A = _tr(b).rolling(14).mean().to_numpy()
        self.rsi = _rsi(b.close).to_numpy()
        self.vol15 = self.A / pd.Series(self.A).rolling(96).mean().to_numpy()
        h1 = b.resample("1h").agg(close=("close", "last")).dropna()
        h4 = b.resample("4h").agg(close=("close", "last")).dropna()

        def stamp(series, hours):                                              # usable only once that candle has closed
            series = series.copy()
            series.index = series.index + pd.Timedelta(hours=hours)
            return series.reindex(b.index, method="ffill").to_numpy()
        self.h20, self.h50 = stamp(h1.close.ewm(span=20, adjust=False).mean(), 1), stamp(h1.close.ewm(span=50, adjust=False).mean(), 1)
        self.h1rsi = stamp(_rsi(h1.close), 1)
        self.h4e50 = stamp(h4.close.ewm(span=50, adjust=False).mean(), 4)
        self.day_open = O[first[day]]
        self.run_hi = pd.Series(H).groupby(day).cummax().to_numpy()
        self.run_lo = pd.Series(L).groupby(day).cummin().to_numpy()
        self.lean = np.full(n, np.nan)
        if model is not None and len(model[0]):
            t, e = model
            at = np.searchsorted(t, self.ts + 600 * 10**9, side="right") - 1      # the latest read at least five minutes before this candle closes
            age = self.ts + 900 * 10**9 - t[np.clip(at, 0, None)]
            self.lean = np.where((at >= 0) & (age <= 3 * 3600 * 10**9), e[np.clip(at, 0, None)], np.nan)

    def daily(self, col, k):
        """A daily column for each candle, by row number k (-1 gives NaN)."""
        v = self.d[col].to_numpy(dtype="float64")
        k = np.asarray(k)
        return np.where(k >= 0, v[np.clip(k, 0, None)], np.nan) if len(v) else np.full(k.shape, np.nan)

    def session(self, a, z):
        """High, low and candle count of each day's a-to-z minutes, stamped on every candle of that day."""
        w, D = (self.hm >= a) & (self.hm < z), int(self.day.max()) + 1
        hi, lo = np.full(D, np.nan), np.full(D, np.nan)
        np.fmax.at(hi, self.day[w], self.H[w]); np.fmin.at(lo, self.day[w], self.L[w])
        return hi[self.day], lo[self.day], np.bincount(self.day[w], minlength=D)[self.day]

    def bar_at(self, minute):
        """For each trading day, its first candle at or after a UK minute and before the close (-1 when there is none)."""
        out = np.full(len(self.d), -1)
        w = np.flatnonzero((self.hm >= minute) & (self.hm <= CLOSE) & (self.own >= 0))
        if len(w):
            k = self.own[w]
            keep = np.r_[True, k[1:] != k[:-1]]
            out[k[keep]] = w[keep]
        return out


def candidates(m):
    """Every entry each rule would have taken, with its stop, target, exit and result so far."""
    n, O, H, L, C, A, hm, d = m.n, m.O, m.H, m.L, m.C, m.A, m.hm, m.d
    Hl, Ll, Cl, closing, own = H.tolist(), L.tolist(), C.tolist(), m.closing.tolist(), m.own.tolist()
    idx, rows = np.arange(n), []
    y = lambda col: m.daily(col, m.prev)                                         # yesterday's value, for each candle
    dA, pdh, pdl, trend, strength = y("atr"), y("fhigh"), y("flow"), np.sign(y("close") - y("e50")), y("strength")
    real = (m.own >= 0) & (m.prev >= 0) & np.isfinite(A) & np.isfinite(dA) & (idx < m.day_end)

    def take(base, i, side, stop, last, rr=None, rule=None, single=False):
        free = -1
        for q in np.argsort(i, kind="stable"):
            a, s, sl, z = int(i[q]), int(side[q]), float(stop[q]), int(last[q])
            entry = Cl[a]
            risk = abs(entry - sl)
            if s == 0 or not risk > 0 or z <= a or (single and a < free):
                continue
            target, end, how, px, j = (entry + s * rr * risk if rr else None), min(z, n - 1), None, None, a
            for j in range(a + 1, end + 1):
                if (Ll[j] <= sl) if s > 0 else (Hl[j] >= sl):                    # the stop counts first when a candle touches both
                    how, px = "stop", sl
                    break
                if target is not None and ((Hl[j] >= target) if s > 0 else (Ll[j] <= target)):
                    how, px = "target", target
                    break
                if rule is not None and closing[j] and own[j] > own[a] and rule(own[j], s):
                    how, px = "rule", Cl[j]
                    break
            if how is None:
                how, px = ("time", Cl[end]) if z <= n - 1 else ("open", Cl[n - 1])
            free = j
            rows.append((base, a, s, entry, sl, target if target is not None else np.nan, j, px, how, s * (px - entry) / risk - COST / risk, risk))

    def per_day(base, window, long, short, stop_long, stop_short, rr, last=None):
        """The first candle of each day that meets the rule. A candle that meets both sides counts as the short."""
        side = np.where(short, -1, np.where(long, 1, 0))
        stop = np.where(side > 0, stop_long, stop_short)
        i = np.flatnonzero(window & real & (side != 0) & (np.abs(C - stop) >= 0.3 * A))
        if len(i):
            i = i[np.r_[True, m.day[i][1:] != m.day[i][:-1]]]
            take(base, i, side[i], stop[i], (m.day_end if last is None else last)[i], rr=rr)

    ah, al, asia_n = m.session(0, 420)
    lh, ll, london_n = m.session(420, 720)
    rh, rl, _ = m.session(870, 900)
    london, new_york, day_time = (hm >= 420) & (hm < 600), (hm >= 750) & (hm < 960), (hm >= 420) & (hm < 1020)
    prev_close = np.r_[np.nan, C[:-1]]
    prev_atr = np.r_[np.nan, A[:-1]]
    span = H - L
    per_day("Asia sweep reversal", london & (asia_n >= 8), (L < al) & (C > al), (H > ah) & (C < ah), m.run_lo - 0.1 * A, m.run_hi + 0.1 * A, 2)
    per_day("London breakout", london & (asia_n >= 8), C > ah + 0.25 * A, C < al - 0.25 * A, C - 1.5 * A, C + 1.5 * A, 2)
    per_day("Previous day sweep", new_york, (L < pdl) & (C > pdl), (H > pdh) & (C < pdh), m.run_lo - 0.1 * A, m.run_hi + 0.1 * A, 2)
    per_day("London sweep in New York", new_york & (london_n >= 8), (L < ll) & (C > ll), (H > lh) & (C < lh), m.run_lo - 0.1 * A, m.run_hi + 0.1 * A, 2)
    per_day("New York opening range", (hm >= 900) & (hm < 1020) & (rh - rl >= 0.5 * A), C > rh, C < rl, rl, rh, 2)
    per_day("H1 EMA pullback", day_time, (trend > 0) & (m.h20 > m.h50) & (L <= m.h20) & (m.h20 < C) & (C > O),
            (trend < 0) & (m.h20 < m.h50) & (H >= m.h20) & (m.h20 > C) & (C < O), C - 1.5 * A, C + 1.5 * A, 2)
    per_day("Inside day breakout", day_time & (y("inside") == 1), C > pdh, C < pdl, (pdh + pdl) / 2, (pdh + pdl) / 2, 2)
    per_day("RSI dip in trend", day_time, (trend > 0) & (m.rsi < 30), (trend < 0) & (m.rsi > 70), C - 2 * A, C + 2 * A, 1.5)
    per_day("Yesterday's extreme break", day_time, (C > pdh) & (prev_close <= pdh), (C < pdl) & (prev_close >= pdl), C - 1.5 * A, C + 1.5 * A, 2)
    big = (span >= 2 * prev_atr) & (span > 0)
    per_day("Displacement follow", day_time, big & (C > O) & (C - L >= 0.75 * span), big & (C < O) & (H - C >= 0.75 * span), (H + L) / 2, (H + L) / 2, 2)

    K, kk = len(d), np.arange(len(d))
    if K:
        cl, done, start = d["last"].to_numpy(), d.complete.to_numpy(), d["first"].to_numpy()
        atr, close, high, low, chg = (d[c].to_numpy(dtype="float64") for c in ("atr", "close", "high", "low", "chg"))
        ya, ychg = np.r_[np.nan, atr[:-1]], np.r_[np.nan, chg[:-1]]
        b7, b12, b1330, b16 = (m.bar_at(x) for x in (420, 720, 810, 960))

        def end_of(k, plus=0):                                                   # the 21:00 candle `plus` trading days on, or n while it hasn't printed
            t = np.clip(k + plus, 0, K - 1)
            return np.where((k + plus < K) & done[t], cl[t], n)
        later = lambda bars, k: np.where(bars[k] >= 0, bars[k], np.where(done[k], -1, n))    # a fixed candle today: missing for good, or just not yet

        k = kk[(b7 >= 0) & np.isfinite(ya)]
        i = b7[k]
        move = C[i] - O[start[k]]
        side = np.where(np.abs(move) > 0.2 * ya[k], np.sign(move), 0)
        take("Asia sets London", i, side, C[i] - side * 0.5 * ya[k], later(b12, k))

        k = kk[(b7 >= 0) & (b12 >= 0) & (b1330 > b12) & np.isfinite(ya)]
        i = b1330[k]
        move = C[b12[k]] - C[b7[k]]
        side = np.where(np.abs(move) > 0.3 * ya[k], np.sign(move), 0)
        take("London sets New York", i, side, C[i] - side * 0.5 * ya[k], end_of(k))

        k = kk[(b16 >= 0) & np.isfinite(ya)]
        i = b16[k]
        move, room = C[i] - O[start[k]], np.maximum(m.run_hi[i] - m.run_lo[i], 1e-9)
        where = (C[i] - m.run_lo[i]) / room
        side = np.where((move > 0.7 * ya[k]) & (where > 0.8), 1, np.where((move < -0.7 * ya[k]) & (where < 0.2), -1, 0))
        take("Trend day into the close", i, side, C[i] - side * 0.4 * ya[k], end_of(k))

        k = kk[done & (cl >= 0) & np.isfinite(atr) & (hm[np.clip(cl, 0, None)] == CLOSE)]      # signals taken at the 21:00 close
        i = cl[k]
        nxt7 = np.r_[b7[1:], -1]
        ones = np.ones(len(k))
        take("Overnight drift", i, ones, C[i] - 0.5 * atr[k], np.where(nxt7[k] >= 0, nxt7[k], np.where(k + 1 < K, -1, n)), single=True)
        hi20, lo20, hi10, lo10 = (d[c].to_numpy(dtype="float64") for c in ("hi20", "lo20", "hi10", "lo10"))
        side = np.where(close[k] > hi20[k], 1, np.where(close[k] < lo20[k], -1, 0))
        take("20-day breakout swing", i, side, C[i] - side * 2 * atr[k], end_of(k, 10), single=True,
             rule=lambda q, s: close[q] < lo10[q] if s > 0 else close[q] > hi10[q])
        up, down = d.up.to_numpy(), d.down.to_numpy()
        side = np.where(up[k] & (chg[k] < 0) & (ychg[k] < 0), 1, np.where(down[k] & (chg[k] > 0) & (ychg[k] > 0), -1, 0))
        take("Two-day pullback", i, side, C[i] - side * 1.5 * atr[k], end_of(k, 5), single=True,
             rule=lambda q, s: close[q] > high[q - 1] if s > 0 else close[q] < low[q - 1])
        rng, pos = d.range.to_numpy(dtype="float64"), d.pos.to_numpy(dtype="float64")
        side = np.where((rng[k] > atr[k]) & (pos[k] > 0.85), 1, np.where((rng[k] > atr[k]) & (pos[k] < 0.15), -1, 0))
        take("Strong close follow-through", i, side, C[i] - side * atr[k], end_of(k, 1), single=True)

        k = kk[(b7 >= 0) & (d.dow.to_numpy() == 1) & np.isfinite(ya)]
        i = b7[k]
        side = np.where(ychg[k] > 0.3 * ya[k], 1, np.where(ychg[k] < -0.3 * ya[k], -1, 0))
        take("Monday sets the week", i, side, C[i] - side * 1.5 * ya[k], end_of(k, 3), single=True)

        gap = np.maximum(y("range"), 0.3 * dA)
        next_end = np.where(m.own >= 0, end_of(np.clip(m.own, 0, None), 1), n)
        per_day("Quiet day breakout", day_time & (y("nr7") == 1), C > y("high"), C < y("low"), C - gap, C + gap, 2, last=next_end)

    for minute, label in SLOTS:
        i = np.flatnonzero((hm == minute) & real & (m.dow < 5) & np.isfinite(strength) & (strength != 0))
        side = np.sign(strength[i])
        take(f"Trend slot {label}", i, side, C[i] - side * 2.7 * A[i], np.searchsorted(m.ts, m.ts[i] + 86400 * 10**9), rr=3, single=True)

    t = pd.DataFrame(rows, columns=["base", "i", "side", "entry", "stop", "target", "j", "exit", "how", "R", "risk"])
    t["time"], t["exit_time"] = m.b.index[t.i.to_numpy(dtype=int)], m.b.index[t.j.to_numpy(dtype=int)]
    return t.sort_values(["i", "base"]).reset_index(drop=True)


def features(m, i, side):
    """Each filter as true or false for every entry, measured at the moment the entry candle closes."""
    i, side = np.asarray(i, dtype=int), np.asarray(side, dtype="float64")
    k = m.ctx[i]
    g = lambda col: m.daily(col, k)
    C, dA, buy = m.C[i], g("atr"), side > 0
    st, chg, pos, rng = g("strength") * side, g("chg") * side, g("pos"), g("range")
    h1 = (C - m.h50[i]) * side
    rs15, rs1 = np.where(buy, m.rsi[i], 100 - m.rsi[i]), np.where(buy, m.h1rsi[i], 100 - m.h1rsi[i])
    span = m.run_hi[i] - m.run_lo[i]
    place = np.where(span > 0, (C - m.run_lo[i]) / np.where(span > 0, span, 1), 0.5)
    place = np.where(buy, place, 1 - place)                                      # 0 is the cheap end for this side
    pdh, pdl = g("fhigh"), g("flow")
    move = (C - m.day_open[i]) * side / dA
    lean, dow = m.lean[i] * side, m.dow[i]
    week = m.daily("week_open", np.where(m.own[i] >= 0, m.own[i], k))
    f = {
        "strong": st >= 1.75, "trend1": st >= 1.0, "with": st >= 0.5, "against": st < 0, "flat": np.abs(st) < 1,
        "emas": np.where(buy, g("up"), g("down")) == 1, "yday_with": chg > 0, "yday_against": chg < 0,
        "vol_high": g("ratio") > 1.1, "vol_low": g("ratio") < 0.9, "big_day": rng > dA, "small_day": rng < 0.7 * dA,
        "strong_close": np.where(buy, pos > 0.7, pos < 0.3), "week_with": (C - week) * side > 0,
        "h1_with": (h1 > 0) & ((m.h20[i] - m.h50[i]) * side > 0), "h1_against": h1 < 0, "h4_with": (C - m.h4e50[i]) * side > 0,
        "rsi15_high": rs15 > 60, "rsi15_low": rs15 < 40, "h1rsi_hot": rs1 > 70, "h1rsi_mid": (rs1 >= 50) & (rs1 <= 70), "h1rsi_cool": rs1 < 50,
        "cheap": place < 0.5, "dear": place >= 0.5, "beyond_yday": np.where(buy, C > pdh, C < pdl), "inside_yday": (C <= pdh) & (C >= pdl),
        "day_with": move > 0.3, "day_against": move < -0.3, "m15_busy": m.vol15[i] > 1.2, "m15_quiet": m.vol15[i] < 0.8,
        "near_extreme": np.where(buy, C >= g("top20") - dA, C <= g("bot20") + dA),
        "model": lean >= 0.05, "model_strong": lean >= 0.10, "model_against": lean < 0,
        "buy": buy, "sell": ~buy, "not_fri": dow < 4, "mon": dow == 0, "tue": dow == 1, "wed": dow == 2, "thu": dow == 3, "fri": dow == 4,
    }
    return {name: np.asarray(v, dtype=bool) for name, v in f.items()}


def book():
    """The strategies the search kept, and every entry type's plain record."""
    try:
        return json.loads(BOOK.read_text(encoding="utf-8"))
    except Exception:
        return dict(strategies=[], bases={})


def signals(m, strategies):
    """Each kept strategy's entries on these candles: the entry type's signals that pass all of its filters."""
    t = candidates(m)
    if not len(t):
        return t.assign(code=[], name=[]), t
    f = features(m, t.i.to_numpy(), t.side.to_numpy())
    parts = []
    for s in strategies:
        keep = t.base.isin(s["bases"]).to_numpy().copy()
        for key in s.get("live_filters", s["filters"]):
            keep &= f[key]
        parts.append(t[keep].assign(code=s["code"], name=s["name"]))
    return (pd.concat(parts) if parts else t.iloc[:0].assign(code=[], name=[])).sort_values("i").reset_index(drop=True), t
