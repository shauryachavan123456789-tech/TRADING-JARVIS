"""Read-only link to the MT5 terminal: price, account, positions, trade history, levels.

The terminal keeps your login, so no password ever passes through JARVIS. Order
functions are disabled here, so Jarvis itself cannot place, change or close a trade.
It only attaches to an MT5 you've opened, and never starts one.
"""
import datetime as dt
import threading
import time

import MetaTrader5 as mt5
import pandas as pd
import psutil

from config import SYMBOL

NY = "America/New_York"


def _read_only(*_a, **_k):
    raise RuntimeError("JARVIS is read-only and cannot send orders.")


mt5.order_send = _read_only
mt5.order_check = _read_only

_lock = threading.Lock()
_ready = False
_retry_at = 0.0


def _mt5_open():
    return any(p.info["name"] == "terminal64.exe" for p in psutil.process_iter(["name"]))


def _connect():
    global _ready, _retry_at
    info = mt5.terminal_info()
    if _ready and info is not None and info.connected:
        return True
    if time.time() < _retry_at:
        return False
    if not _mt5_open():                  # initialize() would launch MT5; a closed MT5 stays closed
        _ready, _retry_at = False, time.time() + 10
        return False
    _ready = bool(mt5.initialize(timeout=20000))
    if _ready:
        mt5.symbol_select(SYMBOL, True)
    else:
        _retry_at = time.time() + 15
    return _ready


def _call(fn):
    with _lock:
        if not _connect():
            return None
        try:
            return fn()
        except Exception:
            return None


def _server_minus_ny(tick):
    """Hours between the broker's clock and New York, from a live tick. Usually 7."""
    gap = (tick.time - time.time()) / 3600
    ny = pd.Timestamp.now(tz=NY).utcoffset().total_seconds() / 3600
    return int(round(gap) - ny) if abs(gap - round(gap)) < 0.05 else 7


def _to_real():
    """Seconds between the broker's clock and real time."""
    tick = mt5.symbol_info_tick(SYMBOL)
    ny = pd.Timestamp.now(tz=NY).utcoffset().total_seconds() / 3600
    return int((_server_minus_ny(tick) + ny) * 3600) if tick else 7200


def session_now():
    t = pd.Timestamp.now(tz=NY)
    h = t.hour + t.minute / 60
    if t.dayofweek == 5 or (t.dayofweek == 4 and h >= 17) or (t.dayofweek == 6 and h < 18):
        return dict(name="Market closed", key="closed")
    if 17 <= h < 18:
        return dict(name="Daily pause", key="closed")
    if 2 <= h < 5:
        return dict(name="London killzone", key="kill")
    if 7 <= h < 10:
        return dict(name="New York killzone", key="kill")
    if h >= 18 or h < 2:
        return dict(name="Asian session", key="quiet")
    if h < 7:
        return dict(name="London session", key="open")
    return dict(name="New York session", key="open")


def price():
    def read():
        t = mt5.symbol_info_tick(SYMBOL)
        d = mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_D1, 0, 2)
        if t is None:
            return None
        open_ = float(d["open"][-1]) if d is not None and len(d) else None
        return dict(symbol=SYMBOL, bid=round(t.bid, 2), ask=round(t.ask, 2), spread=round(t.ask - t.bid, 2), day_open=open_,
                    change=round(t.bid - open_, 2) if open_ else None, updated=int(time.time()))
    return _call(read)


def account():
    def read():
        a = mt5.account_info()
        if a is None:
            return None
        return dict(name=a.server, broker=a.company, kind={0: "Demo", 1: "Contest", 2: "Live"}.get(a.trade_mode, "Unknown"),
                    ending=str(a.login)[-3:], currency=a.currency, balance=round(a.balance, 2), equity=round(a.equity, 2),
                    profit=round(a.profit, 2), margin=round(a.margin, 2), free=round(a.margin_free, 2), leverage=a.leverage)
    return _call(read)


def positions():
    def read():
        rows, shift = [], _to_real()
        for p in mt5.positions_get() or []:
            rows.append(dict(ticket=p.ticket, symbol=p.symbol, side="Buy" if p.type == 0 else "Sell", lots=p.volume,
                             entry=p.price_open, now=p.price_current, stop=p.sl or None, target=p.tp or None,
                             profit=round(p.profit + p.swap, 2), opened=p.time - shift, magic=p.magic))
        return rows
    return _call(read)


def history(days=30):
    """Closed trades from the account's deal history, newest first."""
    def read():
        end = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)
        deals = mt5.history_deals_get(end - dt.timedelta(days=days), end) or []
        trades, shift = {}, _to_real()
        for d in deals:
            if d.position_id == 0:
                continue
            t = trades.setdefault(d.position_id, dict(symbol=d.symbol, side=None, lots=0.0, entry=None, exit=None, profit=0.0, closed=None))
            t["profit"] += d.profit + d.swap + d.commission + getattr(d, "fee", 0.0)
            if d.entry == 0:
                t.update(side="Buy" if d.type == 0 else "Sell", lots=d.volume, entry=d.price, magic=d.magic, opened=d.time - shift)
            elif d.entry in (1, 2, 3):
                t.update(exit=d.price, closed=d.time - shift)
        done = [dict(t, profit=round(t["profit"], 2)) for t in trades.values() if t["closed"]]
        return sorted(done, key=lambda t: -t["closed"])
    return _call(read)


FRAMES = {"M15": mt5.TIMEFRAME_M15, "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4, "D1": mt5.TIMEFRAME_D1}
RELATED = (("XAGUSD", "Silver"), ("EURUSD", "EUR/USD"), ("USDJPY", "USD/JPY"), ("US500", "S&P 500"), ("USTEC", "Nasdaq"))
_related = dict(at=0, rows=[])


def candles(frame="M15", count=500):
    """Candles stamped in real time, not the broker's clock."""
    def read():
        r = mt5.copy_rates_from_pos(SYMBOL, FRAMES.get(frame, mt5.TIMEFRAME_M15), 0, min(count, 1000))
        if r is None:
            return None
        shift = _to_real()
        return [[int(x["time"]) - shift, float(x["open"]), float(x["high"]), float(x["low"]), float(x["close"])] for x in r]
    return _call(read)


def related():
    """Today's move in the markets gold reacts to."""
    if time.time() - _related["at"] < 30:
        return _related["rows"]

    def read():
        rows = []
        for sym, name in RELATED:
            mt5.symbol_select(sym, True)
            d = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_D1, 0, 1)
            t = mt5.symbol_info_tick(sym)
            if d is not None and len(d) and t is not None and t.bid:
                rows.append(dict(name=name, change=round((t.bid / float(d["open"][0]) - 1) * 100, 2)))
        return rows
    rows = _call(read)
    if rows:
        _related.update(at=time.time(), rows=rows)
    return rows or _related["rows"]


def _clean_extremes(m15, day_start):
    """Today's high and low without freak wicks, such as a single bad price at the reopen."""
    if m15 is None or not len(m15):
        return None
    m = pd.DataFrame(m15)
    limit = (m["high"] - m["low"]).median() * 8
    t = m[m["time"] >= day_start]
    if t.empty:
        return None
    top, low = t[["open", "close"]].max(axis=1), t[["open", "close"]].min(axis=1)
    return float(t["high"].where(t["high"] - top <= limit, top).max()), float(t["low"].where(low - t["low"] <= limit, low).min())


def _clean_range(m15, day_start):
    got = _clean_extremes(m15, day_start)
    return round(got[0] - got[1], 1) if got else None


def daily_picture():
    """Trend strength as the bot measures it, and how much of a normal day's range is used."""
    def read():
        d = mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_D1, 0, 200)
        if d is None or len(d) < 60:
            return None
        f = pd.DataFrame(d)
        ema = f["close"].ewm(span=50, adjust=False).mean()
        pc = f["close"].shift()
        tr = pd.concat([f["high"] - f["low"], (f["high"] - pc).abs(), (f["low"] - pc).abs()], axis=1).max(axis=1)
        atr = tr.rolling(14).mean()
        i = len(f) - 2                   # the last finished day
        m = mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_M15, 0, 200)
        return dict(strength=round(float((f["close"].iloc[i] - ema.iloc[i]) / atr.iloc[i]), 2), atr=round(float(atr.iloc[i]), 1),
                    range=round(float(f["high"].iloc[-1] - f["low"].iloc[-1]), 1), clean_range=_clean_range(m, int(f["time"].iloc[-1])), ema50=round(float(ema.iloc[i]), 1))
    return _call(read)


def levels():
    """Today's key levels: previous day, Asian range and London range."""
    def read():
        tick = mt5.symbol_info_tick(SYMBOL)
        d1 = mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_D1, 0, 2)
        m15 = mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_M15, 0, 200)
        if tick is None or d1 is None or m15 is None or len(d1) < 2:
            return None
        off = _server_minus_ny(tick)
        f = pd.DataFrame(m15)
        ny = pd.to_datetime(f["time"], unit="s") - pd.Timedelta(hours=off)
        f["h"], f["day"] = ny.dt.hour, (ny + pd.Timedelta(hours=7)).dt.date
        today = f[f["day"] == f["day"].iloc[-1]]
        out = dict(prev_high=float(d1["high"][-2]), prev_low=float(d1["low"][-2]))
        for name, a, b in (("asia", 20, 24), ("london", 2, 5)):
            w = today[(today["h"] >= a) & (today["h"] < b)]
            if len(w):
                out[name + "_high"], out[name + "_low"] = float(w["high"].max()), float(w["low"].min())
        return out
    return _call(read)


def status():
    def read():
        t = mt5.terminal_info()
        return dict(connected=bool(t and t.connected))
    return _call(read) or dict(connected=False)
