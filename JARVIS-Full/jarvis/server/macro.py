"""The world around gold, from free public sources: the news calendar, real yields,
the dollar and what big traders hold. Everything is cached so we stay polite, and a
failed source just goes quiet rather than slowing Jarvis down."""
import csv
import datetime as dt
import io
import threading
import time

import httpx

CALENDAR = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"
COT = ("https://publicreporting.cftc.gov/resource/6dca-aqww.json?$limit=2&$order=report_date_as_yyyy_mm_dd%20DESC"
       "&$where=market_and_exchange_names%20like%20%27GOLD%20-%20COMMODITY%25%27")
HEADERS = {"User-Agent": "Jarvis personal market desk"}
_cache = {}
_lock = threading.Lock()


def _cached(key, seconds, fn):
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < seconds:
            return hit[1]
    try:
        value = fn()
    except Exception:
        value = None
    with _lock:
        if value is None:                       # keep the last good copy and try again in ten minutes
            value = hit[1] if hit else None
            _cache[key] = (now - seconds + 600, value)
        else:
            _cache[key] = (now, value)
    return value


def _get(url):
    r = httpx.get(url, headers=HEADERS, timeout=8, follow_redirects=True)
    r.raise_for_status()
    return r


def parse_calendar(rows):
    """USD events that move gold, soonest first."""
    events = []
    for e in rows:
        if e.get("country") != "USD" or e.get("impact") not in ("High", "Medium"):
            continue
        try:
            at = dt.datetime.fromisoformat(e["date"]).timestamp()
        except (KeyError, ValueError):
            continue
        events.append(dict(title=e.get("title", ""), at=at, impact=e["impact"], forecast=e.get("forecast", ""), previous=e.get("previous", "")))
    return sorted(events, key=lambda x: x["at"])


def events():
    return _cached("calendar", 3600, lambda: parse_calendar(_get(CALENDAR).json())) or []


def news_near(when, minutes=15, items=None):
    """A high-impact USD event close enough to a moment that the EA would stand aside."""
    for e in (events() if items is None else items):
        if e["impact"] == "High" and abs(e["at"] - when) <= minutes * 60:
            return e
    return None


def upcoming(hours=48):
    now = time.time()
    return [dict(e, when=dt.datetime.fromtimestamp(e["at"]).strftime("%a %H:%M"), in_hours=round((e["at"] - now) / 3600, 1))
            for e in events() if now - 1800 < e["at"] < now + hours * 3600]


def _series(code):
    def read():
        rows = [r for r in csv.reader(io.StringIO(_get(FRED.format(code)).text)) if len(r) == 2 and r[1] not in ("", ".")][1:]
        return dict(date=rows[-1][0], value=float(rows[-1][1]), week_ago=float(rows[-6][1]), month_ago=float(rows[-22][1])) if len(rows) > 22 else None
    return _cached(code, 6 * 3600, read)


def positioning():
    """Large speculators in gold futures, from the weekly CFTC report."""
    def read():
        a, b = _get(COT).json()[:2]
        net = lambda r: int(r["noncomm_positions_long_all"]) - int(r["noncomm_positions_short_all"])
        return dict(date=a["report_date_as_yyyy_mm_dd"][:10], net_long_contracts=net(a), week_change=net(a) - net(b), open_interest=int(a["open_interest_all"]))
    return _cached("cot", 6 * 3600, read)


def picture():
    """Everything at once, for the analyst."""
    return dict(events_next_48h=upcoming(), us_10y_real_yield=_series("DFII10"), dollar_index_broad=_series("DTWEXBGS"), large_speculators_gold=positioning(),
                how_to_read="Rising real yields and a rising dollar usually weigh on gold, falling ones help it. Very crowded speculator longs can unwind fast. Treat this as context, not a timing signal.")
