"""Straight answers to simple questions, from live data, with no AI in the way.

A short question that clearly asks for one thing gets that thing in a line or two, at once.
Anything longer, or anything that wants reasoning, goes to Gemini."""
import re

import analyst
import bot
import macro
import market
import setups

DEEP = re.compile(r"\b(why|explain|how (do|does|did|come|should|can|to|would)|what if|analy\w*|detail\w*|full|deep|compare|versus|vs|teach|means?|meaning|think|opinion|because|plan|strateg\w+|backtest\w*|tested|history|"
                  r"yesterday|tomorrow|last (week|month|night)|next (week|month)|should|could|would|will|expect|predict|forecast|outlook|briefing|breakdown)\b", re.I)
ACTION = re.compile(r"\b(close|pause|resume|stop the|start|place|cancel|move|set|send|email|mail|write|draft|remind|call me|search|ask claude|tell|run|open|turn|switch|delete|remember)\b", re.I)
CONCEPT = re.compile(r"^(what('s| is| are)|define)\s+(an?\s+)?(fvgs?|fair value gaps?|order ?blocks?|rsi|emas?|atr|kill ?zones?)\??$", re.I)
DIRECT = re.compile(r"^(should i |do i |can i |shall i )?(buy|sell|long|short)( or (sell|buy|short|long))?( gold| xau(usd)?| it)?( right)?( now| today| here)?\??$", re.I)
INTENTS = (
    ("overview", r"\b(gold doing|market doing|how('?s| is) (gold|the market)|what'?s happening|market update|gold update)\b"),
    ("signal", r"^(any )?(signals?|setups?)( (now|today|on))?\??$"),
    ("price", r"\b(price|how much is gold)\b|^(gold|xau(usd)?)( now)?\??$"),
    ("trend", r"\b(trend|bias|direction|bullish|bearish|up or down)\b"),
    ("levels", r"\b(support|resistance|levels?|previous (day'?s? )?(high|low)|pdh|pdl|asia(n)? (high|low)|london (high|low))\b"),
    ("fvg", r"\b(fvgs?|fair value gaps?|imbalances?)\b"),
    ("ob", r"\b(order ?blocks?|obs?)\b"),
    ("news", r"\b(news|calendar|events?|cpi|nfp|fomc)\b"),
    ("bot", r"\b(bot|ea|robot)\b"),
    ("account", r"\b(balance|equity|p&l|pnl|profit|account)\b"),
    ("session", r"\b(session|market (open|closed)|kill ?zone|what time)\b"),
    ("vol", r"\b(atr|volatility|strength|daily range|range today)\b"),
    ("spread", r"\bspread\b"),
    ("rsi", r"\brsi\b"),
    ("ema", r"\bemas?\b"),
)
NAMES = (("prev_high", "previous day high"), ("prev_low", "previous day low"), ("asia_high", "Asia high"), ("asia_low", "Asia low"), ("london_high", "London high"), ("london_low", "London low"))


def intent(text, loose=False):
    """Which single thing a message asks for, or None when it needs thinking."""
    t = " ".join(str(text or "").lower().split())
    if not t or ACTION.search(t) or CONCEPT.match(t):
        return None
    if DIRECT.match(t):
        return None                      # "buy or sell now?" deserves a plan, so Gemini answers it
    if not loose and (len(t.split()) > 9 or DEEP.search(t)):
        return None
    return next((name for name, pattern in INTENTS if re.search(pattern, t)), None)


def _price(d):
    up = d.get("change") or 0
    return f"Gold is {d['price']:.1f}, {'up' if up >= 0 else 'down'} {abs(up):.1f} today. Spread {d['spread']:.2f}."


def _trend(d):
    tf = d["timeframes"]
    line = ", ".join(f"{k} {(tf.get(k) or {}).get('bias', 'unknown')}" for k in ("D1", "H4", "H1", "M15")) + "."
    s = (d.get("daily") or {}).get("strength")
    if s is None:
        return line
    return line + f" Daily trend strength is {s:+.2f}: " + ("a strong trend." if abs(s) >= 1.75 else "flat, and flat days lost money in our tests." if abs(s) < 1 else "a trend, but under the 1.75 the bot needs.")


def _signal(d=None):
    s = setups.today()
    rows = s.get("rows", [])
    on = setups.on_now(rows)
    if on:
        return "\n".join(f"{r['code']}, {r['verdict']}: {r['side']} from {r['entry']}, stop {r['stop']}" + (f", target {r['target']}" if r.get("target") else "") + f". {r['note']} {r.get('exit') or ''}".rstrip() for r in on)
    groups = {}
    for r in sorted((r for r in rows if r["state"] == "waiting"), key=lambda r: r.get("starts", 0)):
        groups.setdefault((r.get("starts", 0), r.get("when")), []).append(r["code"])
    watching = [" and ".join(codes) for (start, _), codes in groups.items() if start <= s.get("minute", 0)]
    coming = [f"{' and '.join(codes)} at {when}" for (start, when), codes in groups.items() if start > s.get("minute", 0)][:3]
    text = s["headline"].replace("No signal is on.", "No signal right now.")
    text += (" Being watched now: " + ", ".join(watching) + ".") if watching else ""
    return text + ((" Next: " + "; ".join(coming) + ".") if coming else "" if watching else " Nothing more is decided today.")


def _levels(d):
    lv, p, liq = d.get("levels_today") or {}, d["price"], d.get("liquidity") or {}
    named = [(lv[k], name) for k, name in NAMES if lv.get(k)]
    named += [(liq[k], name) for k, name in (("today_high", "today's high"), ("today_low", "today's low")) if liq.get(k)]
    week = liq.get("previous_week") or {}
    named += [(week[k], name) for k, name in (("high", "last week's high"), ("low", "last week's low")) if week.get(k)]
    named = list({round(v, 1): (v, name) for v, name in reversed(named)}.values())            # one name for each price
    above, below = sorted(x for x in named if x[0] > p)[:3], sorted((x for x in named if x[0] <= p), reverse=True)[:3]
    show = lambda rows: ", ".join(f"{name} {v:.1f}" for v, name in rows) or "nothing marked"
    return f"Price {p:.1f}. Above: {show(above)}. Below: {show(below)}."


def _zones(kind, word):
    data = analyst.market_structure("all")
    if "error" in data:
        return data["error"]
    lines = []
    for tf in ("M15", "H1", "H4"):
        f = data["timeframes"].get(tf) or {}
        up, down = (f.get(kind + "_above") or [])[:1], (f.get(kind + "_below") or [])[:1]
        span = lambda rows: f"{rows[0]['bottom']:.1f} to {rows[0]['top']:.1f}" if rows else "none"
        lines.append(f"{tf}: above {span(up)}, below {span(down)}.")
    return f"Nearest unfilled {word}, price {data['price']:.1f}.\n" + "\n".join(lines)


def _news(d=None):
    rows = macro.upcoming(24)
    if not rows:
        return "No high-impact news in the next 24 hours."
    return "Next: " + "; ".join(f"{r.get('title')} {r.get('when')}" for r in rows[:3]) + "."


def _bot(d=None):
    s = bot.status()
    return f"{s['symbol']} reporting {s['state']}, read only." if s.get('attached') else "No recent public EA status."

def _account(d=None):
    a, pos = market.account(), market.positions() or []
    if not a:
        return "MT5 isn't connected, so I can't see the account."
    return f"Balance {a['balance']:,.2f} {a['currency']}, equity {a['equity']:,.2f}. " + (f"{len(pos)} open, {a['profit']:+,.2f} so far." if pos else "No open trades.")


def _session(d):
    c = d.get("clock") or {}
    return f"{c.get('session')}. {c.get('uk')} in London, {c.get('new_york')} in New York, {c.get('local')} your time."


def _vol(d):
    day = d.get("daily") or {}
    return f"Daily ATR is {day.get('atr')}. Today's range so far is {day.get('range')}. Daily trend strength is {day.get('strength'):+.2f}."


def _each(d, key, name, digits):
    tf = d["timeframes"]
    return f"{name}: " + ", ".join(f"{k} {(tf.get(k) or {}).get(key):.{digits}f}" for k in ("M15", "H1", "H4", "D1") if (tf.get(k) or {}).get(key) is not None) + f". Price {d['price']:.1f}."


def answer(text, loose=False):
    """The direct answer, or None when this isn't a simple question (or the data isn't there)."""
    what = intent(text, loose)
    if not what:
        return None
    if what in ("signal", "news", "bot", "account"):
        return dict(signal=_signal, news=_news, bot=_bot, account=_account)[what]()
    if what in ("fvg", "ob"):
        return _zones(what, "fair value gaps" if what == "fvg" else "order blocks")
    d = analyst.briefing()
    if "error" in d:
        return d["error"]
    if what == "overview":
        return "\n".join((_price(d), _trend(d), _signal()))
    if what == "spread":
        return f"Spread is {d['spread']:.2f}."
    if what in ("rsi", "ema"):
        return _each(d, "rsi14", "RSI 14", 0) if what == "rsi" else _each(d, "ema50", "EMA 50", 1)
    return dict(price=_price, trend=_trend, levels=_levels, session=_session, vol=_vol)[what](d)


def fallback(text):
    """When Gemini can't be reached: the direct answer if there is one, else three plain lines."""
    got = answer(text, loose=True)
    if got:
        return got
    d = analyst.briefing()
    if "error" in d:
        return d["error"]
    return "\n".join((_price(d), _trend(d), _signal()))
