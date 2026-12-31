"""Jarvis's analyst desk: everything worked out live from MT5, so answers rest on real numbers.

Only closed candles feed indicators and structure, so nothing peeks ahead. It reads prices
and never sends orders; market.py keeps the order functions disabled.
"""
import re
import sys
import threading
import time

import MetaTrader5 as mt5
import numpy as np
import pandas as pd

import bot
import config
import intel
import macro
import market
import smc

FRAMES = {"M15": mt5.TIMEFRAME_M15, "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4, "D1": mt5.TIMEFRAME_D1}
LEADERBOARD = config.ROOT / "lab" / "results" / "leaderboard.txt"
MIN_STRENGTH = 1.75
RISK_USD = 100.0
_cache = {}
_scan_lock = threading.Lock()


def _cached(key, seconds, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < seconds:
        return hit[1]
    value = fn()
    if value is not None:
        _cache[key] = (time.time(), value)
    return value


def _freak_wicks():
    """M15 candles with a bad price, such as the stale tick this feed prints at the daily reopen."""
    r = mt5.copy_rates_from_pos(market.SYMBOL, mt5.TIMEFRAME_M15, 0, 3000)
    if r is None or not len(r):
        return None
    m = pd.DataFrame(r)
    limit = (m["high"] - m["low"]).median() * 8
    top, low = m[["open", "close"]].max(axis=1), m[["open", "close"]].min(axis=1)
    bad_high, bad_low = m["high"] - top > limit, low - m["low"] > limit
    m["high"], m["low"] = m["high"].where(~bad_high, top), m["low"].where(~bad_low, low)
    raw = pd.DataFrame(r)
    return m, set(raw["high"][bad_high]), set(raw["low"][bad_low])


def _rates(frame, count=400):
    """Closed candles only, as position 0 is still forming, with bad prices repaired."""
    r = mt5.copy_rates_from_pos(market.SYMBOL, FRAMES[frame], 1, count)
    if r is None or len(r) < 30:
        return None
    f = pd.DataFrame(r)
    got = _freak_wicks()
    if got is None:
        return f
    m, bad_highs, bad_lows = got
    seconds = int(f["time"].diff().median())
    for i in f.index[f["high"].isin(bad_highs) | f["low"].isin(bad_lows)]:
        part = m[(m["time"] >= f.at[i, "time"]) & (m["time"] < f.at[i, "time"] + seconds)]
        if len(part):
            f.at[i, "high"], f.at[i, "low"] = float(part["high"].max()), float(part["low"].min())
    return f


# ---- indicators

def _rsi(close, n=14):
    gap = close.diff()
    up = gap.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    down = (-gap.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / down.replace(0, np.nan))


def _true_range(f):
    prev = f["close"].shift()
    return pd.concat([f["high"] - f["low"], (f["high"] - prev).abs(), (f["low"] - prev).abs()], axis=1).max(axis=1)


def _adx(f, n=14):
    up, down = f["high"].diff(), -f["low"].diff()
    plus = up.where((up > down) & (up > 0), 0.0)
    minus = down.where((down > up) & (down > 0), 0.0)
    tr = _true_range(f).ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * plus.ewm(alpha=1 / n, adjust=False).mean() / tr
    mdi = 100 * minus.ewm(alpha=1 / n, adjust=False).mean() / tr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean(), pdi, mdi


def _swings(f, k=3):
    """Turning points confirmed by k candles either side."""
    hi, lo = f["high"].to_numpy(), f["low"].to_numpy()
    highs, lows = [], []
    for i in range(k, len(f) - k):
        if hi[i] == hi[i - k:i + k + 1].max():
            highs.append(i)
        if lo[i] == lo[i - k:i + k + 1].min():
            lows.append(i)
    return highs, lows


def _structure(f):
    """Trend from the last swings, plus the latest close through a swing."""
    highs, lows = _swings(f)
    hi, lo, close = f["high"].to_numpy(), f["low"].to_numpy(), f["close"].to_numpy()
    if len(highs) < 2 or len(lows) < 2:
        return dict(trend="unclear")
    higher_high, higher_low = hi[highs[-1]] > hi[highs[-2]], lo[lows[-1]] > lo[lows[-2]]
    trend = "up, higher highs and higher lows" if higher_high and higher_low else "down, lower highs and lower lows" if not higher_high and not higher_low else "mixed"
    last_break = None
    for h in highs[-12:]:
        later = np.nonzero(close[h + 1:] > hi[h])[0]
        if len(later):
            last_break = max(last_break or (0, ""), (h + 1 + int(later[0]), "up"))
    for l in lows[-12:]:
        later = np.nonzero(close[l + 1:] < lo[l])[0]
        if len(later):
            last_break = max(last_break or (0, ""), (l + 1 + int(later[0]), "down"))
    out = dict(trend=trend, swing_high=round(float(hi[highs[-1]]), 1), swing_low=round(float(lo[lows[-1]]), 1))
    if last_break:
        out.update(last_break=last_break[1], candles_ago=len(f) - 1 - last_break[0])
    return out


def _gaps(f, price, bars=120):
    """Unfilled fair value gaps nearest the price."""
    hi, lo = f["high"].to_numpy(), f["low"].to_numpy()
    n, found = len(f), []
    for i in range(max(2, n - bars), n):
        if lo[i] > hi[i - 2]:
            top, bottom, side = float(lo[i]), float(hi[i - 2]), "bullish"
            filled = i + 1 < n and lo[i + 1:].min() <= bottom
        elif hi[i] < lo[i - 2]:
            top, bottom, side = float(lo[i - 2]), float(hi[i]), "bearish"
            filled = i + 1 < n and hi[i + 1:].max() >= top
        else:
            continue
        if not filled and top - bottom >= 0.5:
            found.append(dict(side=side, top=round(top, 1), bottom=round(bottom, 1), middle=round((top + bottom) / 2, 1), candles_ago=n - 1 - i))
    return sorted(found, key=lambda g: abs(g["middle"] - price))[:3]


def _order_blocks(f, atr, price, bars=120):
    """Last opposite candle before a move of at least 1.5 ATR over three candles, not yet traded through."""
    o, c, hi, lo = (f[k].to_numpy() for k in ("open", "close", "high", "low"))
    n, found = len(f), []
    for i in range(max(0, n - bars), n - 3):
        move = c[i + 3] - c[i]
        if move >= 1.5 * atr and c[i] < o[i] and lo[i + 1:].min() >= lo[i]:
            found.append(dict(side="bullish", top=round(float(hi[i]), 1), bottom=round(float(lo[i]), 1), candles_ago=n - 1 - i))
        if move <= -1.5 * atr and c[i] > o[i] and hi[i + 1:].max() <= hi[i]:
            found.append(dict(side="bearish", top=round(float(hi[i]), 1), bottom=round(float(lo[i]), 1), candles_ago=n - 1 - i))
    return sorted(found, key=lambda b: abs((b["top"] + b["bottom"]) / 2 - price))[:3]


def _frame_view(frame, price):
    f = _rates(frame)
    if f is None:
        return None
    close = f["close"]
    ema20, ema50, ema200 = (close.ewm(span=s, adjust=False).mean() for s in (20, 50, 200))
    atr = float(_true_range(f).rolling(14).mean().iloc[-1])
    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    hist = macd - macd.ewm(span=9, adjust=False).mean()
    adx, pdi, mdi = _adx(f)
    mid, dev = close.rolling(20).mean(), close.rolling(20).std()
    width = 4 * dev / mid
    e20, e50, e200 = float(ema20.iloc[-1]), float(ema50.iloc[-1]), float(ema200.iloc[-1])
    stack = "bullish stack" if e20 > e50 > e200 else "bearish stack" if e20 < e50 < e200 else "mixed"
    votes = sum((1 if a else -1) for a in (price > e50, e20 > e50, e50 > e200, float(ema50.iloc[-1] - ema50.iloc[-6]) > 0))
    structure = _structure(f)
    votes += 1 if structure["trend"].startswith("up") else -1 if structure["trend"].startswith("down") else 0
    bias = "bullish" if votes >= 3 else "bearish" if votes <= -3 else "neutral"
    rsi = float(_rsi(close).iloc[-1])
    return dict(bias=bias, ema20=round(e20, 1), ema50=round(e50, 1), ema200=round(e200, 1), stack=stack, ema50_slope="rising" if ema50.iloc[-1] > ema50.iloc[-6] else "falling",
                price_vs_ema50_atr=round((price - e50) / atr, 2), rsi14=round(rsi, 1), rsi_state="overbought" if rsi >= 70 else "oversold" if rsi <= 30 else "normal",
                atr14=round(atr, 2), macd_hist=round(float(hist.iloc[-1]), 2), macd_momentum="building" if abs(hist.iloc[-1]) > abs(hist.iloc[-2]) else "fading",
                adx14=round(float(adx.iloc[-1]), 1), trending=bool(adx.iloc[-1] >= 25), di_side="buyers" if pdi.iloc[-1] > mdi.iloc[-1] else "sellers",
                bollinger_pct=round(float((close.iloc[-1] - (mid.iloc[-1] - 2 * dev.iloc[-1])) / (4 * dev.iloc[-1])), 2),
                bollinger_width_rank=round(float((width.tail(120) < width.iloc[-1]).mean()), 2), structure=structure,
                fair_value_gaps=_gaps(f, price), order_blocks=_order_blocks(f, atr, price))


def _liquidity(price, day_start):
    d1 = _rates("D1", 40)
    d1 = None if d1 is None else d1.tail(1).reset_index(drop=True)
    w1 = mt5.copy_rates_from_pos(market.SYMBOL, mt5.TIMEFRAME_W1, 1, 1)
    mn = mt5.copy_rates_from_pos(market.SYMBOL, mt5.TIMEFRAME_MN1, 1, 1)
    m15 = mt5.copy_rates_from_pos(market.SYMBOL, mt5.TIMEFRAME_M15, 0, 200)
    today = market._clean_extremes(m15, day_start)
    if today is None:
        return None
    high, low = today
    rows = {}
    for name, bar in (("previous_day", d1), ("previous_week", w1), ("previous_month", mn)):
        if bar is not None and len(bar):
            up, down = float(bar["high"][0]), float(bar["low"][0])
            rows[name] = dict(high=round(up, 1), low=round(down, 1), high_swept_today=high > up, low_swept_today=low < down)
    place = (price - low) / (high - low) if high > low else 0.5
    step = 10.0
    return dict(rows, today_high=round(high, 1), today_low=round(low, 1), position_in_day_range=round(place, 2), zone="premium" if place > 0.5 else "discount",
                nearest_round_numbers=[round((price // step) * step, 0), round((price // step + 1) * step, 0)])


def _related():
    """Today's moves, and how closely each has tracked gold over 30 days."""
    gold = mt5.copy_rates_from_pos(market.SYMBOL, mt5.TIMEFRAME_D1, 1, 31)
    out = []
    for symbol, name in market.RELATED:
        d = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_D1, 0, 32)
        t = mt5.symbol_info_tick(symbol)
        if d is None or gold is None or len(d) < 32 or t is None or not t.bid:
            continue
        a, b = np.diff(np.log(gold["close"])), np.diff(np.log(d["close"][:-1]))
        size = min(len(a), len(b))
        out.append(dict(name=name, today_pct=round((t.bid / float(d["open"][-1]) - 1) * 100, 2), corr_30d=round(float(np.corrcoef(a[-size:], b[-size:])[0, 1]), 2)))
    return out


def _session_clock():
    ny = pd.Timestamp.now(tz=market.NY)
    utc, uk = pd.Timestamp.now(tz="UTC"), pd.Timestamp.now(tz="Europe/London")
    return dict(session=market.session_now()["name"], utc=utc.strftime("%a %H:%M"), new_york=ny.strftime("%H:%M"), uk=uk.strftime("%H:%M"), local=time.strftime("%H:%M"))


def _build_briefing():
    def read():
        tick = mt5.symbol_info_tick(market.SYMBOL)
        d = mt5.copy_rates_from_pos(market.SYMBOL, mt5.TIMEFRAME_D1, 0, 1)
        if tick is None or d is None or not len(d):
            return None
        price = round(float(tick.bid), 2)
        frames = {name: _frame_view(name, price) for name in FRAMES}
        return dict(price=price, spread=round(float(tick.ask - tick.bid), 2), day_open=float(d["open"][0]), change=round(price - float(d["open"][0]), 2),
                    timeframes=frames, liquidity=_liquidity(price, int(d["time"][0])), related=_related())
    desk = market._call(read)
    if desk is None:
        return None
    votes = [(desk["timeframes"][t] or {}).get("bias") for t in FRAMES]
    desk["alignment"] = "all timeframes bullish" if votes.count("bullish") == 4 else "all timeframes bearish" if votes.count("bearish") == 4 else f"{votes.count('bullish')} bullish, {votes.count('bearish')} bearish, {votes.count('neutral')} neutral"
    desk["clock"] = _session_clock()
    desk["daily"] = market.daily_picture()
    desk["levels_today"] = market.levels()
    desk["model"] = intel.market_read()
    desk["news_next_24h"] = macro.upcoming(24)
    frames = structure_frames()
    if frames:
        desk["smart_money"] = dict(top_down=smc.narrative(frames, desk["price"])["lines"], timeframes={k: _compact(v) for k, v in frames.items()})
    return desk


def _smc_frames():
    def read():
        shift = market._to_real()
        out = {}
        for frame in FRAMES:
            f = _rates(frame, 500)
            if f is not None:
                f = f.copy()
                f["time"] = f["time"] - shift
                out[frame] = smc.analyse(f, frame)
        return out or None
    return market._call(read)


def _uk(ts):
    return pd.Timestamp(ts, unit="s", tz="UTC").tz_convert("Europe/London").strftime("%a %H:%M UK")


def structure_frames():
    return _cached("smc", 30, _smc_frames)


def _compact(fr):
    """The parts of one timeframe an analyst quotes, with readable times."""
    stamp = lambda r: dict(r, time=_uk(r["time"])) if r and "time" in r else r
    keep = lambda rows: [stamp({k: v for k, v in r.items() if k not in ("swing_time", "last_time")}) for r in rows]
    return dict(trend=fr["trend"], last_break=stamp({k: v for k, v in (fr["last_break"] or {}).items() if k != "swing_time"}) or None,
                breaks=keep(fr["breaks"][-4:]), swings=fr["swings"], dealing_range=fr["dealing_range"],
                fvg_above=keep(fr["fvg_above"][:2]), fvg_below=keep(fr["fvg_below"][:2]), ob_above=keep(fr["ob_above"][:2]), ob_below=keep(fr["ob_below"][:2]),
                liquidity_above=keep(fr["liquidity_above"][:3]), liquidity_below=keep(fr["liquidity_below"][:3]), recent_sweeps=keep(fr["recent_sweeps"]), displacement=keep(fr["displacement"]))


def market_structure(timeframe="all"):
    """Smart money structure: BOS, CHoCH, strong and weak highs and lows, premium and discount, OTE, FVGs, order blocks, breakers, liquidity and sweeps."""
    frames = structure_frames()
    if not frames:
        return dict(error="MT5 isn't connected, so I can't read the structure right now.")
    price = (frames.get("M15") or next(iter(frames.values())))["price"]
    tf = str(timeframe or "all").upper()
    chosen = {tf: frames[tf]} if tf in frames else frames
    desk = briefing()
    return dict(price=price, top_down=smc.narrative(frames, price), timeframes={k: _compact(v) for k, v in chosen.items()},
                session_levels=market.levels(), daily_liquidity=(desk.get("liquidity") if "error" not in desk else None),
                how_to_read="BOS continues the trend, CHoCH is the first break against it. Strong highs and lows protect the trend; weak ones are targets. The textbook says buy from discount and sell from premium, but in our tests entries from the cheap half of the day's range did worse, so discount alone is no reason to buy. Every level here is marked from closed candles by fixed rules.")


def offline_answer(text=""):
    """Jarvis's own read, used when Gemini can't answer. Built from the same marked data, no AI."""
    data = market_structure("all")
    if "error" in data:
        return data["error"]
    lines = list(data["top_down"]["lines"])
    lv = data.get("session_levels") or {}
    named = [f"{name} {lv[k]:.1f}" for k, name in (("prev_high", "previous high"), ("prev_low", "previous low"), ("asia_high", "Asia high"), ("asia_low", "Asia low"), ("london_high", "London high"), ("london_low", "London low")) if lv.get(k)]
    if named:
        lines.append("Levels: " + ", ".join(named) + ".")
    m15 = data["timeframes"].get("M15") or {}
    for word, key in (("FVG above", "fvg_above"), ("FVG below", "fvg_below"), ("Order block above", "ob_above"), ("Order block below", "ob_below")):
        rows = m15.get(key) or []
        if rows:
            lines.append(f"M15 {word}: {rows[0]['bottom']:.1f} to {rows[0]['top']:.1f}.")
    if re.search(r"trade|buy|sell|long|short|setup|entry|signal", text, re.I):
        import alerts
        top = alerts.now_reading()
        lines.append("Top setup: " + ("on, " + top["side"] + ". " if top["tier"] == "call" else "not on. ") + top["why"])
    try:
        import setups
        lines.append("Setups: " + setups.today()["headline"])
    except Exception:
        pass
    news = macro.upcoming(12)
    if news:
        lines.append("News ahead: " + ", ".join(f"{n['title']} {n['when']}" for n in news[:3]) + ".")
    return f"Gold is at {data['price']:.1f}.\n" + "\n".join(lines)


def briefing():
    """The full desk: price, four timeframes, structure, liquidity, related markets and model reads."""
    desk = _cached("briefing", 20, _build_briefing)
    return desk or dict(error="MT5 isn't connected, so there's no live market data right now.")


def timeframe_detail(timeframe):
    desk = briefing()
    key = str(timeframe).upper().replace("15M", "M15").replace("1H", "H1").replace("4H", "H4").replace("1D", "D1").replace("DAILY", "D1")
    if "error" in desk:
        return desk
    return desk["timeframes"].get(key) or dict(error="Use M15, H1, H4 or D1.")


# ---- what our rules say

def tested_stats():
    """Each strategy's real result on data it wasn't chosen on."""
    def read():
        rows = {}
        if not LEADERBOARD.exists():
            return rows
        for line in LEADERBOARD.read_text(encoding="utf-8").splitlines():
            m = re.match(r"(S\d\d)\s+(.+?)\s+M\d+\s+(\d+)\s+([\d.]+)\s+(-?[\d.]+)\s+([\d.]+)\s+(\d+)\s+([\d.]+)\s+(-?[\d.]+)\s+([\d.]+)", line)
            if m:
                rows[m[1]] = dict(name=m[2].strip(), before_2025_avg_r=float(m[5]), after_2025_trades=int(m[7]), after_2025_win=float(m[8]), after_2025_avg_r=float(m[9]), after_2025_pf=float(m[10]))
        return rows
    return _cached("tested", 3600, read) or {}


def _lab():
    scripts = str(config.ROOT / "lab" / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import lab_data
    from lab_strategies import STRATEGIES, Frame, run_strategy
    return lab_data, STRATEGIES, Frame, run_strategy


def _scan():
    """Runs every M15 strategy from our lab over recent candles."""
    def read():
        r = mt5.copy_rates_from_pos(market.SYMBOL, mt5.TIMEFRAME_M15, 1, 6000)
        return (pd.DataFrame(r), market._to_real()) if r is not None and len(r) > 1000 else None
    got = market._call(read)
    if got is None:
        return None
    raw, shift = got
    lab_data, strategies, Frame, run_strategy = _lab()
    idx = pd.DatetimeIndex(pd.to_datetime(raw["time"] - shift, unit="s", utc=True)).as_unit("ns")
    bars = pd.DataFrame({k: raw[k].to_numpy(dtype="float64") for k in ("open", "high", "low", "close")}, index=idx)
    bars["volume"] = raw["tick_volume"].to_numpy(dtype="float64")
    frames = lab_data.build(bars, 15)
    F = Frame(frames["m15"], "M15", 15)
    hi, lo, close = bars["high"].to_numpy(), bars["low"].to_numpy(), float(bars["close"].iloc[-1])
    cut = time.time() - 12 * 3600
    tested, ideas = tested_stats(), []
    frame_times = frames["m15"].index
    for spec in strategies:
        if spec.tf != "M15":
            continue
        for s in run_strategy(spec, F):
            at = s["t"] / 1e9
            if at < cut or not s["filt_ok"]:
                continue
            side = s["side"]
            start = int(np.searchsorted(idx.asi8, s["t"]))
            later_hi, later_lo = hi[start:], lo[start:]
            hit_stop = bool(len(later_lo) and ((later_lo <= s["sl"]).any() if side > 0 else (later_hi >= s["sl"]).any()))
            hit_target = bool(len(later_lo) and ((later_hi >= s["tp"]).any() if side > 0 else (later_lo <= s["tp"]).any()))
            state = "stop already hit" if hit_stop else "target already hit" if hit_target else "live"
            if s["kind"] == "limit":
                filled = bool(len(later_lo) and ((later_lo <= s["price"]).any() if side > 0 else (later_hi >= s["price"]).any()))
                if not filled:
                    state = "waiting for price to reach entry"
                elif s.get("expiry") and time.time_ns() > s["expiry"]:
                    state = "expired"
            stats = tested.get(spec.id, {})
            ideas.append(dict(id=spec.id, strategy=spec.name, side="buy" if side > 0 else "sell", order=s["kind"], fired=time.strftime("%H:%M", time.localtime(at)), hours_ago=round((time.time() - at) / 3600, 1),
                              entry=round(s["price"], 1), stop=round(s["sl"], 1), target=round(s["tp"], 1), state=state, reward_to_risk=round(abs(s["tp"] - s["price"]) / abs(s["price"] - s["sl"]), 2),
                              tested_avg_r=stats.get("after_2025_avg_r"), tested_trades=stats.get("after_2025_trades"), tested_win=stats.get("after_2025_win")))
    return dict(ideas=sorted(ideas, key=lambda x: x["hours_ago"]), last_close=close, strategies=sum(1 for s in strategies if s.tf == "M15"))


def scan_strategies():
    """Every M15 strategy against the last 12 hours, refreshed each candle."""
    with _scan_lock:
        return _cached("scan", 300, _scan) or dict(error="MT5 isn't connected, so I can't scan right now.")


def bot_plan():
    """What the EA can do today and when, from its own rules and live status."""
    desk, s = briefing(), bot.status()
    if "error" in desk:
        return dict(desk, bot=bot.summary())
    d, h1 = desk.get("daily") or {}, desk["timeframes"].get("H1") or {}
    strength = s.get("strength") if s.get("attached") else d.get("strength")
    strength = d.get("strength") if strength is None else strength
    uk = pd.Timestamp.now(tz="Europe/London")
    friday = uk.dayofweek >= 4
    trend = "buys" if strength >= 0 else "sells"
    today = uk.normalize()
    to_local = lambda hm: today.replace(hour=int(hm[:2]), minute=int(hm[3:])).tz_convert(None).tz_localize("UTC").timestamp()
    left = [hm for hm in ("15:30", "16:30", "18:00") if to_local(hm) > time.time()]
    strong = abs(strength) >= MIN_STRENGTH
    now_utc = pd.Timestamp.now(tz="UTC")
    return dict(bot_running=bool(s.get("attached")), paused=s.get("paused"), halted=s.get("halted"), trades_today=s.get("trades_today"), open_trades=s.get("open"), direction_today=trend, strength=round(strength, 2), needs=MIN_STRENGTH,
                strong_trend=dict(active=strong and not friday, entries_uk=["15:30", "16:30", "18:00"], still_to_come_today_uk=left if strong and not friday else [],
                                  why="No entries on Fridays." if friday else "Strength is enough." if strong else f"Strength {abs(strength):.2f} is under {MIN_STRENGTH}, so no entries from this engine today."),
                cascade_sell=dict(active=bool((d.get("range") or 0) < (d.get("atr") or 0) and h1.get("price_vs_ema50_atr", 0) < 0),
                                  why=f"The day's range is ${d.get('range')} against a ${d.get('atr')} ATR, and price is {h1.get('price_vs_ema50_atr')} H1 ATRs from the H1 EMA50. It needs range under ATR and price below that EMA."),
                new_york_fvg=dict(window_utc="12:00 to 16:00", open_now=12 <= now_utc.hour < 16, direction=trend, why="Needs a strong candle leaving a gap in that direction, with H1 on the same side of its EMA50."),
                last_signals=dict(strong=s.get("last_strong"), cascade=s.get("last_cascade"), fvg=s.get("last_fvg"), momentum=s.get("last_mom")), news_block=s.get("news_blocked"), news=s.get("news"),
                daily_loss_used=s.get("daily_used"), daily_loss_limit=s.get("daily_allowance"))


def trade_ideas():
    """The strongest setups our rules offer now, or a plain no-trade, with sizing for $100 risk."""
    desk, scan = briefing(), scan_strategies()
    if "error" in desk or "error" in scan:
        return dict(error="MT5 isn't connected, so I can't assess setups right now.")
    model = (desk.get("model") or {}).get("h1") or {}
    frames = desk["timeframes"]
    higher = [(frames.get(t) or {}).get("bias") for t in ("D1", "H4", "H1")]
    account = market.account() or {}
    equity = account.get("equity") or 10000
    ranked = []
    for idea in scan["ideas"]:
        if idea["state"] not in ("live", "waiting for price to reach entry"):
            continue
        with_trend = higher.count("bullish" if idea["side"] == "buy" else "bearish")
        against = higher.count("bearish" if idea["side"] == "buy" else "bullish")
        lean = model.get("edge", 0) * (1 if idea["side"] == "buy" else -1)
        proven = (idea["tested_avg_r"] or -1) > 0 and (idea["tested_trades"] or 0) >= 30
        grade = "A" if proven and with_trend >= 2 and lean > 0 else "B" if proven and against == 0 else "C" if proven else "D"
        size = intel.lot_size(equity, RISK_USD / equity * 100, idea["entry"], idea["stop"])
        ranked.append(dict(idea, grade=grade, timeframes_with_it=with_trend, timeframes_against=against, h1_model_agrees=lean > 0, lots_for_100_usd=size.get("lots"),
                           grade_meaning=dict(A="positive tested edge, higher timeframes and H1 model agree", B="positive tested edge, no timeframe against it", C="positive tested edge but timeframes disagree", D="this rule failed our testing")[grade]))
    ranked.sort(key=lambda x: ("ABCD".index(x["grade"]), -(x["tested_avg_r"] or -9)))
    usable = [r for r in ranked if r["grade"] in "AB"]
    return dict(verdict="setup available" if usable else "no qualifying setup right now", ideas=ranked[:5], bias_d1_h4_h1=higher, alignment=desk["alignment"], h1_model=model.get("lean"), scanned=scan["strategies"],
                ea=bot_plan(), note="Grades come from fixed rules. Lab rules graded A lost -0.08R a trade before 2025 and made +0.17R after, so they are weaker than the EA's strong-trend setup, and are unproven live.")
