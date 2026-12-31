"""Smart money structure, read the way a desk analyst marks a chart.

Swings, break of structure (BOS), change of character (CHoCH), strong and weak
highs and lows, the dealing range with premium, discount and OTE, fair value gaps,
order blocks, breakers, equal highs and lows, liquidity sweeps and displacement.

Everything here is a pure function of closed candles, so it is the same every
time it runs and can be tested offline. Times are real Unix seconds.
"""
import numpy as np
import pandas as pd

SWING = {"M15": 3, "H1": 3, "H4": 2, "D1": 2}


def _atr(f, n=14):
    prev = f["close"].shift()
    tr = pd.concat([f["high"] - f["low"], (f["high"] - prev).abs(), (f["low"] - prev).abs()], axis=1).max(axis=1)
    return float(tr.rolling(n).mean().iloc[-1])


def swings(f, k=3):
    """Fractal turning points: highest or lowest of k candles either side. Confirmed k candles later."""
    hi, lo = f["high"].to_numpy(), f["low"].to_numpy()
    highs, lows = [], []
    for i in range(k, len(f) - k):
        if hi[i] == hi[i - k:i + k + 1].max() and hi[i] > hi[i - k:i].max():
            highs.append(i)
        if lo[i] == lo[i - k:i + k + 1].min() and lo[i] < lo[i - k:i].min():
            lows.append(i)
    return highs, lows


def _order_block(f, start, end, side):
    """The last opposite candle before the move that broke structure."""
    o, c, hi, lo = (f[k].to_numpy() for k in ("open", "close", "high", "low"))
    if side > 0:
        origin = start + int(np.argmin(lo[start:end + 1]))
        for i in range(origin, max(start, origin - 6) - 1, -1):
            if c[i] < o[i]:
                return i
    else:
        origin = start + int(np.argmax(hi[start:end + 1]))
        for i in range(origin, max(start, origin - 6) - 1, -1):
            if c[i] > o[i]:
                return i
    return origin


def structure(f, k=3):
    """Walks the candles once. Each close through the latest swing is a break:
    a CHoCH when it goes against the trend so far, a BOS when it goes with it."""
    highs, lows = swings(f, k)
    hi, lo, close, t = f["high"].to_numpy(), f["low"].to_numpy(), f["close"].to_numpy(), f["time"].to_numpy()
    confirm_h = {i + k: i for i in highs}
    confirm_l = {i + k: i for i in lows}
    trend, top, bottom, events = 0, None, None, []
    for j in range(len(f)):
        if j in confirm_h:
            top = confirm_h[j]
        if j in confirm_l:
            bottom = confirm_l[j]
        if top is not None and close[j] > hi[top]:
            events.append(dict(kind="CHoCH" if trend < 0 else "BOS", side="bullish", level=float(hi[top]), swing=int(top), at=int(j), ob=_order_block(f, top, j, 1)))
            trend, top = 1, None
        elif bottom is not None and close[j] < lo[bottom]:
            events.append(dict(kind="CHoCH" if trend > 0 else "BOS", side="bearish", level=float(lo[bottom]), swing=int(bottom), at=int(j), ob=_order_block(f, bottom, j, -1)))
            trend, bottom = -1, None
    if events and events[0]["kind"] == "CHoCH":
        events[0]["kind"] = "BOS"                    # the first break has no earlier trend to change
    return dict(trend=trend, events=events, highs=highs, lows=lows, open_high=top, open_low=bottom)


def gaps(f, atr, keep=150):
    """Fair value gaps not yet fully filled, with how much has been filled."""
    hi, lo = f["high"].to_numpy(), f["low"].to_numpy()
    n, out = len(f), []
    for i in range(max(2, n - keep), n):
        if lo[i] > hi[i - 2] and lo[i] - hi[i - 2] >= 0.15 * atr:
            top, bottom, side = lo[i], hi[i - 2], "bullish"
            reach = lo[i + 1:].min() if i + 1 < n else top
            filled = (top - min(top, reach)) / (top - bottom)
        elif hi[i] < lo[i - 2] and lo[i - 2] - hi[i] >= 0.15 * atr:
            top, bottom, side = lo[i - 2], hi[i], "bearish"
            reach = hi[i + 1:].max() if i + 1 < n else bottom
            filled = (max(bottom, reach) - bottom) / (top - bottom)
        else:
            continue
        if filled < 1:
            out.append(dict(side=side, top=float(top), bottom=float(bottom), ce=float((top + bottom) / 2), filled=round(float(filled), 2), at=int(i - 1)))
    return out


def blocks(f, events, keep=150):
    """Order blocks from each break. One closed through becomes a breaker for the other side."""
    hi, lo, close = f["high"].to_numpy(), f["low"].to_numpy(), f["close"].to_numpy()
    n, out = len(f), []
    for e in events:
        i = e["ob"]
        if i < n - keep:
            continue
        top, bottom, bull = float(hi[i]), float(lo[i]), e["side"] == "bullish"
        after = slice(e["at"] + 1, n)
        broken = (close[after] < bottom).any() if bull else (close[after] > top).any()
        touched = (lo[after] <= top).any() if bull else (hi[after] >= bottom).any()
        if broken:
            out.append(dict(kind="breaker", side="bearish" if bull else "bullish", top=top, bottom=bottom, at=int(i), from_break=e["kind"]))
        else:
            out.append(dict(kind="order block", side=e["side"], top=top, bottom=bottom, at=int(i), tested=bool(touched), from_break=e["kind"]))
    return out


def pools(f, st, atr):
    """Resting liquidity: equal highs and lows still unswept, and swing points still intact."""
    hi, lo = f["high"].to_numpy(), f["low"].to_numpy()
    n, tol, out = len(f), 0.15 * atr, []
    for points, arr, side, word in ((st["highs"], hi, "buy-side", "equal highs"), (st["lows"], lo, "sell-side", "equal lows")):
        recent = points[-25:]
        intact = [i for i in recent if (arr[i + 1:].max() <= arr[i] if side == "buy-side" else arr[i + 1:].min() >= arr[i])]
        used = set()
        for a in range(len(intact)):
            group = [intact[a]] + [b for b in intact[a + 1:] if abs(arr[b] - arr[intact[a]]) <= tol]
            if len(group) >= 2 and not used & set(group):
                used |= set(group)
                out.append(dict(kind=word, side=side, level=float(arr[group].max() if side == "buy-side" else arr[group].min()), touches=len(group), at=int(group[0]), last=int(group[-1])))
        for i in intact[-3:]:
            if i not in used:
                out.append(dict(kind="swing high" if side == "buy-side" else "swing low", side=side, level=float(arr[i]), touches=1, at=int(i), last=int(i)))
    return out


def sweeps(f, st, look=30):
    """A wick through a swing that closes back inside: liquidity taken, then rejected."""
    hi, lo, close = f["high"].to_numpy(), f["low"].to_numpy(), f["close"].to_numpy()
    n, out = len(f), []
    for j in range(max(0, n - look), n):
        for i in st["highs"]:
            if i < j - 60 or i >= j - 1:
                continue
            if hi[j] > hi[i] and close[j] < hi[i] and hi[i + 1:j].max(initial=-np.inf) <= hi[i]:
                out.append(dict(side="buy-side", level=float(hi[i]), at=int(j), swing=int(i)))
        for i in st["lows"]:
            if i < j - 60 or i >= j - 1:
                continue
            if lo[j] < lo[i] and close[j] > lo[i] and lo[i + 1:j].min(initial=np.inf) >= lo[i]:
                out.append(dict(side="sell-side", level=float(lo[i]), at=int(j), swing=int(i)))
    return out[-3:]


def dealing_range(f, st):
    """The current swing range: above the middle is premium, below is discount. OTE is the 62 to 79% pullback."""
    hi, lo, close = f["high"].to_numpy(), f["low"].to_numpy(), float(f["close"].iloc[-1])
    if not st["highs"] or not st["lows"]:
        return None
    ev = st["events"][-1] if st["events"] else None
    if ev and ev["side"] == "bullish":
        low_i = ev["swing"] + int(np.argmin(lo[ev["swing"]:ev["at"] + 1]))
        top, bottom = float(hi[low_i:].max()), float(lo[low_i])
    elif ev:
        high_i = ev["swing"] + int(np.argmax(hi[ev["swing"]:ev["at"] + 1]))
        top, bottom = float(hi[high_i]), float(lo[high_i:].min())
    else:
        top, bottom = float(hi[st["highs"][-1]]), float(lo[st["lows"][-1]])
    if top <= bottom:
        return None
    where = (close - bottom) / (top - bottom)
    up = ev is None or ev["side"] == "bullish"
    ote = (top - 0.79 * (top - bottom), top - 0.62 * (top - bottom)) if up else (bottom + 0.62 * (top - bottom), bottom + 0.79 * (top - bottom))
    return dict(high=top, low=bottom, equilibrium=(top + bottom) / 2, position=round(float(where), 2), zone="premium" if where > 0.5 else "discount",
                ote_low=min(ote), ote_high=max(ote), in_ote=bool(min(ote) <= close <= max(ote)), leg="up" if up else "down")


def analyse(f, frame="M15"):
    """Everything for one timeframe. Candle indexes are turned into times before returning."""
    f = f.reset_index(drop=True)
    atr = _atr(f)
    price = float(f["close"].iloc[-1])
    t = f["time"].to_numpy()
    st = structure(f, SWING.get(frame, 3))
    when = lambda i: int(t[i])
    ago = lambda i: int(len(f) - 1 - i)
    events = [dict(kind=e["kind"], side=e["side"], level=round(e["level"], 2), swing_time=when(e["swing"]), time=when(e["at"]), candles_ago=ago(e["at"])) for e in st["events"][-6:]]
    fvg = [dict(g, top=round(g["top"], 2), bottom=round(g["bottom"], 2), ce=round(g["ce"], 2), time=when(g["at"]), candles_ago=ago(g["at"])) for g in gaps(f, atr)]
    ob = [dict(b, top=round(b["top"], 2), bottom=round(b["bottom"], 2), time=when(b["at"]), candles_ago=ago(b["at"])) for b in blocks(f, st["events"])]
    liq = [dict(p, level=round(p["level"], 2), time=when(p["at"]), last_time=when(p["last"])) for p in pools(f, st, atr)]
    sw = [dict(s, level=round(s["level"], 2), time=when(s["at"]), swing_time=when(s["swing"]), candles_ago=ago(s["at"])) for s in sweeps(f, st)]
    for rows in (fvg, ob, liq, sw):
        for r in rows:
            for key in ("at", "last", "swing"):
                r.pop(key, None)
    dr = dealing_range(f, st)
    if dr:
        dr = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in dr.items()}
    hi, lo, o, c = (f[k].to_numpy() for k in ("high", "low", "open", "close"))
    big = [i for i in range(len(f) - 20, len(f)) if abs(c[i] - o[i]) >= 1.5 * atr]
    above = lambda rows, key: sorted([r for r in rows if r[key] > price], key=lambda r: r[key] - price)
    below = lambda rows, key: sorted([r for r in rows if r[key] <= price], key=lambda r: price - r[key])
    hs, ls = st["highs"], st["lows"]
    swing_pair = lambda pts, arr, word: (f"higher {word}" if arr[pts[-1]] > arr[pts[-2]] else f"lower {word}") if len(pts) >= 2 else None
    trend = {1: "bullish", -1: "bearish", 0: "unclear"}[st["trend"]]
    last = events[-1] if events else None
    strong = weak = None
    if last and dr:
        strong, weak = (("low", dr["low"]), ("high", dr["high"])) if last["side"] == "bullish" else (("high", dr["high"]), ("low", dr["low"]))
    return dict(frame=frame, price=round(price, 2), atr=round(atr, 2), trend=trend, last_break=last, breaks=events,
                swings=dict(last_high=round(float(hi[hs[-1]]), 2) if hs else None, last_low=round(float(lo[ls[-1]]), 2) if ls else None,
                            highs=swing_pair(hs, hi, "high"), lows=swing_pair(ls, lo, "low"),
                            strong=dict(kind=strong[0], level=strong[1]) if strong else None, weak=dict(kind=weak[0], level=weak[1]) if weak else None),
                dealing_range=dr, fvg_above=above(fvg, "bottom")[:3], fvg_below=below(fvg, "top")[:3],
                ob_above=above(ob, "bottom")[:3], ob_below=below(ob, "top")[:3],
                liquidity_above=above(liq, "level")[:4], liquidity_below=below(liq, "level")[:4], recent_sweeps=sw,
                displacement=[dict(side="bullish" if c[i] > o[i] else "bearish", size_atr=round(abs(c[i] - o[i]) / atr, 1), time=int(t[i]), candles_ago=ago(i)) for i in big][-2:])


def _fmt(v):
    return f"{v:.1f}"


def narrative(frames, price, levels=None):
    """A plain top-down read from the marked structure. Facts only: no forecast is invented here."""
    get = lambda k: frames.get(k) or {}
    d1, h4, h1, m15 = get("D1"), get("H4"), get("H1"), get("M15")
    trends = {k: get(k).get("trend") for k in ("D1", "H4", "H1", "M15")}
    htf = [trends["D1"], trends["H4"]]
    bias = "bullish" if htf.count("bullish") == 2 else "bearish" if htf.count("bearish") == 2 else (trends["H4"] if trends["H4"] != "unclear" else "mixed")
    lines = [f"Higher timeframe bias: {bias}. D1 {trends['D1']}, H4 {trends['H4']}, H1 {trends['H1']}, M15 {trends['M15']}."]
    for k, fr in (("H4", h4), ("H1", h1), ("M15", m15)):
        b = fr.get("last_break")
        if b:
            lines.append(f"{k}: last {b['kind']} {b['side']} through {_fmt(b['level'])}, {b['candles_ago']} candles ago.")
    dr = h4.get("dealing_range") or h1.get("dealing_range")
    if dr:
        lines.append(f"Price sits in {dr['zone']} of the {'H4' if h4.get('dealing_range') else 'H1'} range {_fmt(dr['low'])} to {_fmt(dr['high'])}, at {int(dr['position'] * 100)}%. Equilibrium {_fmt(dr['equilibrium'])}, OTE {_fmt(dr['ote_low'])} to {_fmt(dr['ote_high'])}.")
    want_up = bias == "bullish"
    pool = (h1.get("liquidity_above") or []) if want_up else (h1.get("liquidity_below") or [])
    if bias in ("bullish", "bearish") and pool:
        p = pool[0]
        lines.append(f"Draw on liquidity: {p['kind']} at {_fmt(p['level'])} on H1, {p['side']}.")
    poi_rows = []
    for k, fr in (("H1", h1), ("M15", m15)):
        rows = (fr.get("fvg_below", []) + fr.get("ob_below", [])) if want_up else (fr.get("fvg_above", []) + fr.get("ob_above", []))
        for r in rows:
            if r["side"] == ("bullish" if want_up else "bearish"):
                poi_rows.append((abs(r.get("ce", (r["top"] + r["bottom"]) / 2) - price), k, r))
    if bias in ("bullish", "bearish") and poi_rows:
        _, k, r = min(poi_rows, key=lambda x: x[0])
        name = "FVG" if "ce" in r else r.get("kind", "order block")
        lines.append(f"Nearest {bias} point of interest: {k} {name} {_fmt(r['bottom'])} to {_fmt(r['top'])}.")
    for k, fr in (("M15", m15), ("H1", h1)):
        for s in fr.get("recent_sweeps", [])[-1:]:
            lines.append(f"{k} swept {s['side']} liquidity at {_fmt(s['level'])}, {s['candles_ago']} candles ago, and closed back inside.")
    trig = m15.get("last_break")
    if trig and bias in ("bullish", "bearish"):
        agree = trig["side"] == bias
        lines.append(f"M15 trigger: {'aligned' if agree else 'against the bias'}, last {trig['kind']} {trig['side']}. " +
                     ("Continuation is in play while the M15 structure holds." if agree else f"A {bias} M15 CHoCH would be needed to line up with the bias."))
    if (h1.get("swings") or {}).get("strong"):
        s = h1["swings"]["strong"]
        lines.append(f"Invalidation: H1 strong {s['kind']} at {_fmt(s['level'])}. A close beyond it changes the H1 picture.")
    return dict(bias=bias, trends=trends, lines=lines)
