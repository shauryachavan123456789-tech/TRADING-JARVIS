"""Jarvis's briefing: a greeting, the few lines that matter now, and what is coming today with exact times.

The screen counts down to each event and Jarvis speaks up shortly before it, so he doesn't just wait to be asked."""
import datetime as dt
import random
import time
from zoneinfo import ZoneInfo

import bot
import macro
import market
import setups

UK = ZoneInfo("Europe/London")
BOT_SLOTS = ((15, 30), (16, 30), (18, 0))           # the EA's strong-trend entries, UK, Monday to Thursday
MOM_SLOT = (18, 0)                                  # its day-momentum entry, UK, Monday to Thursday
QUIPS = {
    "morning": ("Coffee first, then gold.", "The markets are awake, and so am I.", "Let's see what gold has planned."),
    "afternoon": ("New York is warming up.", "The interesting hours are coming.", "Gold has had its lunch. Now the real session."),
    "evening": ("New York has the floor.", "The busy hours. I'm watching closely.", "Evening. The bot's favourite time."),
    "night": ("Quiet hours. I'll keep watch.", "Most of the market is asleep. I'm not.", "Late one. I'll mind the desk."),
}


def part_of_day(hour):
    return "morning" if 5 <= hour < 12 else "afternoon" if hour < 17 else "evening" if hour < 22 else "night"


def uk_epoch(now_uk, minute):
    """Today's UK minute as a UTC timestamp."""
    return int(now_uk.replace(hour=minute // 60, minute=minute % 60, second=0, microsecond=0).timestamp())


def events(now=None, rows=None, status=None, news=None):
    """Everything still to come today, soonest first: signal decisions, the bot's entries and USD news."""
    now = now or time.time()
    now_uk = dt.datetime.fromtimestamp(now, UK)
    out = []
    groups = {}
    for r in rows or []:
        if r.get("state") == "waiting" and r.get("starts") is not None:
            groups.setdefault(r["starts"], []).append(r["code"])
    for minute, codes in groups.items():
        at = uk_epoch(now_uk, minute)
        if at > now:
            out.append(dict(at=at, kind="signal", label="Signal check: " + ", ".join(codes), codes=codes))
    s = status or {}
    hm = lambda text: (int(text[:2]), int(text[3:5])) if isinstance(text, str) and len(text) >= 5 and text[2] == ":" else None
    slots = [x for x in (hm(e) for e in s["entries"]) if x] if "entries" in s else list(BOT_SLOTS)      # as set in MT5, once the EA reports it
    mom = hm(s["mom_entry"]) if "mom_entry" in s else MOM_SLOT
    days = 5 if s.get("trade_friday") else 4
    if s.get("attached") and now_uk.weekday() < days:
        if s.get("strong"):
            for h, m in slots:
                at = uk_epoch(now_uk, h * 60 + m)
                if at > now:
                    out.append(dict(at=at, kind="bot", label="Bot strong-trend entry"))
        if mom and now_uk.weekday() < 4:
            at = uk_epoch(now_uk, mom[0] * 60 + mom[1])
            if at > now:
                out.append(dict(at=at, kind="bot", label="Bot momentum check"))
    for e in news or []:
        if now < e["at"] < now + 24 * 3600 and e.get("impact") == "High":
            out.append(dict(at=int(e["at"]), kind="news", label=e["title"], impact=e["impact"]))
    out.sort(key=lambda e: e["at"])
    merged = []
    for e in out:                                    # one card per moment and kind
        if merged and merged[-1]["at"] == e["at"] and merged[-1]["kind"] == e["kind"]:
            continue
        merged.append(e)
    return merged[:8]


def build(now=None):
    now = now or time.time()
    local = dt.datetime.fromtimestamp(now)
    part = part_of_day(local.hour)
    greeting = f"Good {part}." if part != "night" else "Evening."
    lines = []
    price = market.price() or {}
    if price.get("bid"):
        ch = price.get("change") or 0
        lines.append(f"Gold {price['bid']:.1f}, {'up' if ch >= 0 else 'down'} {abs(ch):.1f} today.")
    else:
        lines.append("MT5 is closed, so I can't see prices yet.")
    try:
        sig = setups.today()
    except Exception:
        sig = {}
    on = setups.on_now(sig.get("rows", []))
    if on:
        lines.append("On now: " + "; ".join(f"{r['code']} {r['side']} from {r['entry']}, stop {r['stop']}" for r in on) + ".")
    s = bot.status()
    if not s.get("attached"):
        lines.append("The bot isn't reporting from MT5.")
    elif s.get("halted"):
        lines.append(f"The bot is halted: {s.get('halt_reason') or 'a loss limit'}.")
    elif s.get("open"):
        lines.append(f"The bot has {s['open']} trade{'s' if s['open'] != 1 else ''} open.")
    strength = s.get("strength")
    if strength is not None and s.get("attached"):
        need = s.get("min_strength") or 1.75
        lines.append(("Strong " if abs(strength) >= need else "Weak " if abs(strength) < 1 else "") + ("downtrend" if strength < 0 else "uptrend") + f" on the daily, {strength:+.2f}.")
    ev = events(now, sig.get("rows", []), s, macro.events())
    if ev:
        first = ev[0]
        mins = int((first["at"] - now) // 60)
        lines.append(f"Next: {first['label']} in {mins // 60}h {mins % 60:02d}m." if mins >= 60 else f"Next: {first['label']} in {mins} minutes.")
    return dict(greeting=greeting, quip=random.choice(QUIPS[part]), part=part, lines=lines, events=ev, now=int(now))
