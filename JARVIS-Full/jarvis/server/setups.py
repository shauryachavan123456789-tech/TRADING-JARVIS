"""Today's signals: every kept strategy, checked on live candles by the same rules that were tested.

signals.py holds the rules and build_search.py chose which strategies to keep (playbook/strategies.json).
This file runs them on MT5's recent candles for the chart, the panel, Jarvis and the phone."""
import threading

import numpy as np
import pandas as pd

import signals as sg

WINDOW = 60 * 86400                  # how far back the chart gets markers, in seconds
_memo = dict(stamp=None, value=None)
_lock = threading.Lock()
# the UK minute by which each entry type has decided for the day
LAST = {**{name: 1020 for name in sg.RULES}, "Asia sweep reversal": 600, "London breakout": 600, "Previous day sweep": 960, "London sweep in New York": 960,
        "Asia sets London": 435, "London sets New York": 825, "Trend day into the close": 975, "Overnight drift": 1260, "20-day breakout swing": 1260,
        "Two-day pullback": 1260, "Strong close follow-through": 1260, "Monday sets the week": 435, **{f"Trend slot {label}": minute + 15 for minute, label in sg.SLOTS}}
FIRST = {**{name: 420 for name in sg.RULES}, "Previous day sweep": 750, "London sweep in New York": 750, "New York opening range": 900, "Asia sets London": 435,
         "London sets New York": 825, "Trend day into the close": 975, "Overnight drift": 1260, "20-day breakout swing": 1260, "Two-day pullback": 1260,
         "Strong close follow-through": 1260, "Monday sets the week": 435, **{f"Trend slot {label}": minute + 15 for minute, label in sg.SLOTS}}      # and the minute it starts deciding
PATTERNS = ("Asia sweep reversal", "London breakout", "Previous day sweep", "London sweep in New York", "H1 EMA pullback", "RSI dip in trend", "Yesterday's extreme break", "Displacement follow")


def on_now(rows):
    """The signals that are on, one per trade: codes that share a side and entry are named together."""
    groups = {}
    for r in rows:
        if r.get("state") in ("triggered", "open"):
            groups.setdefault((r["side"], r["entry"]), []).append(r)
    return [dict(rs[-1], codes=[x["code"] for x in rs], code=" and ".join(dict.fromkeys(x["code"] for x in rs))) for rs in groups.values()]


def headline(rows, strength):
    on = on_now(rows)
    if on:
        return "On now: " + ", ".join(f"{r['code']} {r['side']} from {r['entry']}" for r in on) + "."
    return "No signal is on." + (f" The daily trend is flat (strength {strength:+.2f}), and flat days lost money in testing." if abs(strength) < 1 else "")


def frame(f, shift):
    """MT5's closed M15 candles as the engine wants them: UTC index, four prices."""
    idx = pd.DatetimeIndex(pd.to_datetime(f["time"].to_numpy() - shift, unit="s", utc=True)).as_unit("ns")
    return pd.DataFrame({k: f[k].to_numpy(dtype="float64") for k in ("open", "high", "low", "close")}, index=idx)


def _clock(m, i):
    return (m.b.index[int(i)] + pd.Timedelta(minutes=15)).tz_convert("Europe/London")       # an entry is taken when its candle closes


def build(b, bk=None, model=None):
    """Candles in; today's row for each strategy, the chart's markers and a one-line headline out."""
    bk = bk if bk is not None else sg.book()
    m = sg.Market(b, model)
    live = [s for s in bk.get("strategies", []) if s.get("live")]
    sig, cand = sg.signals(m, live)
    now, today, n = _clock(m, m.n - 1), m.day[-1], m.n
    minute = now.hour * 60 + now.minute
    day_of = lambda t: m.day[t.i.to_numpy(dtype=int)] if len(t) else np.array([], dtype=int)
    side = lambda v: "buy" if v > 0 else "sell"
    tiers = {s["code"]: s["tier"] for s in live}
    markers = [dict(t=int(m.ts[int(r.i)] // 10**9), code=r.code, name=r.name, tier=tiers[r.code], side=side(r.side), entry=round(float(r.entry), 1), stop=round(float(r.stop), 1),
                    target=None if np.isnan(r.target) else round(float(r.target), 1), state="open" if r.how == "open" else "won" if r.R > 0 else "lost",
                    r=round(float(r.R), 2), exit_t=int(m.ts[int(r.j)] // 10**9), exit=round(float(r.exit), 1), how=r.how)
               for r in sig.itertuples() if m.ts[int(r.i)] // 10**9 >= m.ts[-1] // 10**9 - WINDOW]
    rows = []
    for s in live:
        g = sig[sig.code == s["code"]]
        mine = g[(day_of(g) == today) | (g.how == "open").to_numpy()]
        b4, af = s["before_2025"], s["after_2025"]
        row = dict(code=s["code"], name=s["name"], tier=s["tier"], verdict="tested signal" if s["tier"] == "passed" else "promising, not proven", when=s.get("when"), exit=s.get("exit"),
                   ring=bool(s.get("ring")), starts=min(FIRST.get(x, 420) for x in s["bases"]), record=f"2022 to 2024: {b4['trades']} trades, {b4['avg_r']:+.2f}R each. 2025 on: {af['trades']} trades, {af['avg_r']:+.2f}R each.")
        if len(mine):
            running = mine[(mine.how == "open").to_numpy()]
            r = (running if len(running) else mine).iloc[-1]                     # a trade still running outranks a newer one that already ended
            at = _clock(m, r.i)
            ended = "" if r.how == "open" else f" Closed {r.R:+.1f}R at {'the stop' if r.how == 'stop' else 'the target' if r.how == 'target' else 'its exit'}."
            row.update(state="triggered" if r.how == "open" and n - 1 - int(r.i) <= 1 else "open" if r.how == "open" else "done", side=side(r.side), entry=round(float(r.entry), 1),
                       stop=round(float(r.stop), 1), target=None if np.isnan(r.target) else round(float(r.target), 1), r=round(float(r.R), 2),
                       note=f"Signal at {at:%H:%M} UK{'' if at.date() == now.date() else at.strftime(' on %A')}.{ended}")
        else:
            near = cand[cand.base.isin(s["bases"]) & (day_of(cand) == today)]
            waiting = now.dayofweek < 5 and minute < max(LAST.get(x, 1020) for x in s["bases"])
            note = f"Decided {s.get('when')}." if waiting else "No signal today."
            if len(near):                                                        # its entry appeared, but a filter said no: say which
                r = near.iloc[-1]
                f = sg.features(m, [int(r.i)], [int(r.side)])
                missed = [bk.get("filters", sg.FILTERS).get(k, k) for k in s.get("live_filters", s["filters"]) if not f[k][0]]
                note = f"Its entry appeared at {_clock(m, r.i):%H:%M} UK as a {side(r.side)}, but this was missing: {'; '.join(missed)}." + (" More chances today." if waiting else "")
            row.update(state="waiting" if waiting else "off", note=note)
        rows.append(row)
    lost = {name for name, v in bk.get("bases", {}).items() if name in PATTERNS and v["before_2025"].get("avg_r", 0) < 0 and v["after_2025"].get("avg_r", 0) < 0 and not any(name in s["bases"] for s in live)}
    seen = cand[cand.base.isin(lost) & (day_of(cand) == today)]
    for base, g in seen.groupby("base"):
        r, v = g.iloc[-1], bk["bases"][base]
        rows.append(dict(code=sg.RULES[base][0], name=base, tier="avoid", verdict="avoid", state="seen", ring=False,
                         note=f"Appeared at {_clock(m, r.i):%H:%M} UK as a {side(r.side)}. It lost money in testing, so it is not a signal.",
                         record=f"{v['before_2025']['avg_r']:+.2f}R a trade before 2025 and {v['after_2025']['avg_r']:+.2f}R after."))
    strength = float(m.daily("strength", m.ctx[-1:])[0])
    legend = [dict(code=s["code"], name=s["name"], tier=s["tier"], when=s.get("when"), rule=s.get("rule"), exit=s.get("exit"), filters=s.get("filter_words", [])) for s in live]
    return dict(headline=headline(rows, strength), strength=round(strength, 2), rows=rows, markers=markers, strategies=legend, as_of=now.strftime("%a %H:%M UK"), minute=minute)


def today():
    """Signals on MT5's latest candles. Worked out once for each new candle."""
    import analyst
    import config
    import market

    def read():
        for count in (24000, 12000, 6000):                                     # a year of M15 candles if MT5 has them
            f = analyst._rates("M15", count)
            if f is not None and len(f) >= 3000:
                forming = analyst.mt5.copy_rates_from_pos(market.SYMBOL, analyst.mt5.TIMEFRAME_M15, 0, 1)
                return f, market._to_real(), (forming[0] if forming is not None and len(forming) else None)
        return None
    got = market._call(read)
    if got is None:
        return dict(rows=[], markers=[], strategies=[], headline="MT5 isn't connected.")
    f, shift, forming = got
    stamp = int(f["time"].iloc[-1])
    with _lock:
        if _memo["stamp"] != stamp:
            _memo.update(stamp=stamp, value=build(frame(f, shift), model=sg.load_model(config.ROOT)))
        value = _memo["value"]
    typical = float((f["high"] - f["low"]).tail(200).median())
    return live(value, forming, shift, typical)


def live(value, bar, shift, typical):
    """Closed candles decide signals, but a stop or target touched in the candle forming now counts at once,
    so nothing is shown as running after its stop was hit. A freak tick (a stale reopen price) is ignored."""
    if bar is None or not value.get("rows"):
        return value
    o, hi, lo, c = (float(bar[k]) for k in ("open", "high", "low", "close"))
    if typical > 0:
        hi = max(o, c) if hi - max(o, c) > 8 * typical else hi
        lo = min(o, c) if min(o, c) - lo > 8 * typical else lo
    when = int(bar["time"]) - shift

    def settle(x):
        if x.get("state") not in ("open", "triggered") or x.get("stop") is None or x.get("entry") is None:
            return None
        buy, risk = x["side"] == "buy", abs(x["entry"] - x["stop"]) or 1e-9
        stop = lo <= x["stop"] if buy else hi >= x["stop"]
        target = x.get("target") is not None and (hi >= x["target"] if buy else lo <= x["target"])
        if not (stop or target):
            return None
        price = x["stop"] if stop else x["target"]                          # both in one candle: the stop counts, as in testing
        return price, round(((price - x["entry"]) * (1 if buy else -1) - sg.COST) / risk, 2), "stop" if stop else "target"
    out = dict(value, rows=[dict(r) for r in value["rows"]], markers=[dict(m) for m in value.get("markers", [])])
    for m in out["markers"]:
        got = settle(m)
        if got:
            m.update(state="won" if got[1] > 0 else "lost", exit=round(got[0], 1), r=got[1], how=got[2], exit_t=when)
    for r in out["rows"]:
        got = settle(r)
        if not got:
            continue
        still = [m for m in out["markers"] if m["code"] == r["code"] and m["state"] == "open"]
        if still:                                                               # an earlier entry of the same strategy is still running: show that one
            m = still[-1]
            at = pd.Timestamp(m["t"] + 900, unit="s", tz="UTC").tz_convert("Europe/London")
            r.update(state="open", side=m["side"], entry=m["entry"], stop=m["stop"], target=m["target"], r=m["r"],
                     note=f"Signal at {at:%H:%M} UK on {at:%A}. Its later entry hit its {got[2]} at {got[0]:.1f}, {got[1]:+.1f}R.")
        else:
            r.update(state="done", r=got[1], note=f"{r.get('note', '')} Hit its {got[2]} at {got[0]:.1f} in the candle forming now, {got[1]:+.1f}R.".strip())
    out["headline"] = headline(out["rows"], value.get("strength") or 0)
    return out


def brief():
    """What Jarvis reads: today's rows and how the latest signals ended, without the chart's full marker list."""
    s = today()
    recent = [dict(code=x["code"], side=x["side"], at=pd.Timestamp(x["t"] + 900, unit="s", tz="UTC").tz_convert("Europe/London").strftime("%a %d %b %H:%M UK"),
                   entry=x["entry"], stop=x["stop"], result_r=x["r"], state=x["state"]) for x in s.get("markers", [])[-12:]][::-1]
    return dict(headline=s["headline"], daily_strength=s.get("strength"), as_of=s.get("as_of"), signals=s["rows"], latest_signals=recent,
                note="R is risk units by Jarvis's rule, not account money. Passed means chosen on 2022 to 2024 and still positive after; promising means positive in each period on few trades. The bot only trades EA.")
