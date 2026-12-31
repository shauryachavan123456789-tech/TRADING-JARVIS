"""The trade watcher. It rings your phone when your best-tested setup lines up.

It runs on fixed rules with no AI involved, so it keeps working if Gemini is down.
It only tells you: the EA places every order. Every call is written down and scored
afterwards against real prices, so Jarvis can show how its calls really did.
"""
import json
import threading
import time

import pandas as pd

import activity
import analyst
import bot
import config
import intel
import macro
import market
import phone

FILE = config.DATA / "alerts.jsonl"
RULE = config.APP / "playbook" / "call_rule.json"
SLOTS = ("15:30", "16:30", "18:00")           # the EA's strong-trend entries, UK time
LEAD_MINUTES = 10
HOLD_HOURS = 24
STOP_ATR, TARGET_R = 2.7, 3.0
MIN_LEAN = 0.05
RING_GAP = 600                                # both legs of one entry open together: ring once
on_alert = None
_lock = threading.Lock()
_done = set()
_rung = {}


def rule():
    try:
        return json.loads(RULE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def evaluate(strength, edge, weekday, stale=False, news=None, trades_today=0, halted=False, min_strength=analyst.MIN_STRENGTH):
    """The whole decision, in one place. Returns the tier, the side and the reasons."""
    side = "buy" if (strength or 0) >= 0 else "sell"
    if strength is None:
        return dict(tier="none", side=side, why="I can't read the daily trend strength.")
    if weekday >= 4:
        return dict(tier="none", side=side, why="The strong-trend engine has no Friday or weekend entries.")
    if abs(strength) < min_strength:
        return dict(tier="none", side=side, why=f"Trend strength {abs(strength):.2f} is under {min_strength}.")
    if halted:
        return dict(tier="none", side=side, why="The bot has hit a loss limit and stopped for now.")
    if trades_today >= 3:
        return dict(tier="none", side=side, why="The bot has already used its 3 trades today.")
    if news:
        return dict(tier="none", side=side, why=f"High-impact news nearby: {news}.")
    if stale or edge is None:
        return dict(tier="watch", side=side, why="The trend is strong, but the H1 model reading is out of date, so it can't confirm.")
    lean = edge if side == "buy" else -edge
    if lean >= MIN_LEAN:
        return dict(tier="call", side=side, lean=round(lean, 3), why=f"Strength {abs(strength):.2f} and the H1 model agrees by {lean:.2f}.")
    return dict(tier="watch", side=side, lean=round(lean, 3), why=f"Strength {abs(strength):.2f}, but the H1 model only gives {lean:.2f}, under the {MIN_LEAN} needed.")


def plan(side, price, atr, equity=None):
    """Levels by the EA's own rule: stop 2.7 M15 ATRs away, target 3R."""
    risk = STOP_ATR * atr
    sign = 1 if side == "buy" else -1
    stop, target = price - sign * risk, price + sign * risk * TARGET_R
    lots = intel.lot_size(equity, analyst.RISK_USD / equity * 100, price, stop).get("lots") if equity else None
    return dict(entry=round(price, 1), stop=round(stop, 1), target=round(target, 1), lots_for_100_usd=lots)


def _next_slot(now):
    """The next entry today, and how many minutes away it is."""
    for hm in SLOTS:
        at = now.normalize().replace(hour=int(hm[:2]), minute=int(hm[3:]))
        wait = (at - now).total_seconds() / 60
        if wait > 0:
            return hm, wait, at
    return None, None, None


def now_reading():
    """What the rule says right now, shown in the app and used by Jarvis."""
    status = bot.status()
    desk = analyst.briefing()
    if "error" in desk:
        return dict(tier="none", side="buy", why="MT5 isn't connected, so I can't watch for trades.", next_entry=None)
    uk = pd.Timestamp.now(tz="Europe/London")
    strength = status.get("strength") if status.get("attached") else None
    strength = (desk.get("daily") or {}).get("strength") if strength is None else strength
    h1 = ((desk.get("model") or {}).get("h1") or {})
    hm, wait, at = _next_slot(uk) if uk.dayofweek < 4 else (None, None, None)
    near = macro.news_near(at.timestamp()) if at is not None else None
    r = evaluate(strength, h1.get("edge"), uk.dayofweek, stale=h1.get("stale", True), news=near["title"] if near else None,
                 trades_today=status.get("trades_today") or 0, halted=bool(status.get("halted")))
    return dict(r, next_entry=hm, minutes_away=round(wait) if wait else None, strength=strength, bot_running=bool(status.get("attached")), bot_paused=bool(status.get("paused")))


def in_sit_out(uk):
    """The EA parks trades at 20:54 UK and reopens them at 23:06, which isn't a new trade."""
    minute = uk.hour * 60 + uk.minute
    return 20 * 60 + 50 <= minute <= 23 * 60 + 20


def trade_news(text, opened, now=None):
    """A trade opened or closed: ring. The second leg of the same entry, and the EA's nightly park and reopen, stay quiet."""
    uk = now or pd.Timestamp.now(tz="Europe/London")
    stamp, kind = time.time(), "open" if opened else "close"
    if in_sit_out(uk) or stamp - _rung.get(kind, 0) < RING_GAP:
        return []
    _rung[kind] = stamp
    words = f"Jarvis here. You're in a trade. {text}." if opened else f"Jarvis here. A trade just closed. {text}."
    return phone.call(words, "Jarvis: trade opened" if opened else "Jarvis: trade closed")


def warn(text, now=None):
    """MT5 dropping or the bot halting matters during trading hours, so it rings."""
    uk = now or pd.Timestamp.now(tz="Europe/London")
    if uk.dayofweek >= 5 or not 7 <= uk.hour < 21 or time.time() - _rung.get("warn", 0) < RING_GAP:
        return []
    _rung["warn"] = time.time()
    return phone.call(f"Jarvis here. {text}. Please check your PC.", "Jarvis warning")


def setup_news():
    """A tested setup outside the EA has just triggered: ring once. The bot doesn't trade these."""
    import setups
    uk = pd.Timestamp.now(tz="Europe/London")
    if uk.dayofweek >= 5:
        return []
    sent = []
    for r in setups.today().get("rows", []):
        if r["state"] != "triggered" or not r.get("ring"):
            continue
        key = f"{uk.date()} {r['name']}"
        with _lock:
            if key in _done or any(a.get("key") == key for a in load()):
                _done.add(key)
                continue
            _done.add(key)
            _write(dict(key=key, at=int(time.time()), tier="setup", name=r["name"], slot=uk.strftime("%H:%M"), why=f"{r['name']} triggered. {r['record']}", side=r["side"], entry=r["entry"], stop=r["stop"], target=r["target"], outcome=None))
        text = (f"Jarvis here. Signal {r['code']} on gold, {r['name']}. {r['side'].capitalize()} near {r['entry']:.0f}, stop {r['stop']:.0f}. "
                f"{'A tested signal' if r.get('tier') == 'passed' else 'Promising, not proven'}. Your bot doesn't trade this one. The decision is yours.")
        reached = phone.call(text, "Jarvis: setup triggered")
        activity.log("alert", f"{r['name']}: {r['side']} near {r['entry']}, stop {r['stop']}. Sent by {', '.join(reached) or 'nothing, no phone channel worked'}")
        sent.append(key)
    return sent


def _spoken(a):
    lots = f" About {a['lots_for_100_usd']} lots for a hundred dollars of risk." if a.get("lots_for_100_usd") else ""
    who = "Your bot should take it automatically." if a["bot_running"] and not a["bot_paused"] else "Your bot won't take this one, because it's off or paused. The decision is yours."
    return (f"Jarvis here. Top setup on gold. {a['side'].capitalize()} at the {a['slot']} U K entry, in ten minutes. "
            f"Entry near {a['entry']:.0f}, stop {a['stop']:.0f}, target {a['target']:.0f}.{lots} {who}")


def _write(item):
    with FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(item) + "\n")


def load():
    if not FILE.exists():
        return []
    rows = []
    for line in FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def _save(rows):
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(FILE)


def check():
    """Looks once. Call this every minute or so; it fires at most once for each entry."""
    uk = pd.Timestamp.now(tz="Europe/London")
    hm, wait, at = _next_slot(uk)
    if hm is None or not 0 < wait <= LEAD_MINUTES:
        return None
    key = f"{uk.date()} {hm}"
    with _lock:
        if key in _done or any(a.get("key") == key for a in load()):
            _done.add(key)
            return None
        _done.add(key)
    reading = now_reading()
    if reading["tier"] == "none":
        return None
    price, desk, last = market.price(), analyst.briefing(), market.candles("M15", 1)
    atr = ((desk.get("timeframes") or {}).get("M15") or {}).get("atr14")
    if not price or not atr or not last or time.time() - last[-1][0] > 1200:     # closed for a holiday, or the feed has stopped
        activity.log("alert", f"Skipped the {hm} check: no fresh price")
        return None
    equity = (market.account() or {}).get("equity")
    level = (price["bid"] if reading["side"] == "sell" else price["ask"])
    a = dict(key=key, at=int(time.time()), entry_at=int(at.timestamp()), slot=hm, tier=reading["tier"], side=reading["side"], why=reading["why"], lean=reading.get("lean"),
             strength=reading.get("strength"), bot_running=reading["bot_running"], bot_paused=reading["bot_paused"], outcome=None, **plan(reading["side"], level, atr, equity))
    with _lock:
        _write(a)
    if a["tier"] == "call":
        a["text"] = _spoken(a)
        a["sent"] = phone.call(a["text"])
        reached = ", ".join(a["sent"]) or "nothing, no phone channel worked"
        activity.log("alert", f"Top setup: {a['side']} at {hm}, entry near {a['entry']}, stop {a['stop']}, target {a['target']}. Sent by {reached}")
    else:
        activity.log("alert", f"{hm} entry not call-worthy: {a['why']}")
    if on_alert:
        on_alert(a)
    return a


def score(a, frame):
    """How an alert played out on real candles after its entry. Same stop, target and hold as the EA."""
    if a.get("tier") != "call" or a.get("outcome"):
        return a
    sign = 1 if a["side"] == "buy" else -1
    later = frame[(frame["time"] >= a["entry_at"]) & (frame["time"] < a["entry_at"] + HOLD_HOURS * 3600)]
    risk = abs(a["entry"] - a["stop"])
    for _, c in later.iterrows():
        stopped = c["low"] <= a["stop"] if sign > 0 else c["high"] >= a["stop"]
        reached = c["high"] >= a["target"] if sign > 0 else c["low"] <= a["target"]
        if stopped:                         # both in one candle counts as a loss, the safe assumption
            return dict(a, outcome="stop", r=-1.0)
        if reached:
            return dict(a, outcome="target", r=TARGET_R)
    if time.time() >= a["entry_at"] + HOLD_HOURS * 3600 and len(later):
        return dict(a, outcome="timed out", r=round(sign * (float(later["close"].iloc[-1]) - a["entry"]) / risk, 2))
    return a


def settle():
    """Scores any finished calls. Runs now and then."""
    rows = load()
    waiting = [a for a in rows if a.get("tier") == "call" and not a.get("outcome")]
    if not waiting:
        return
    candles = market.candles("M15", 300)
    if not candles:
        return
    frame = pd.DataFrame(candles, columns=["time", "open", "high", "low", "close"])
    changed = False
    for i, a in enumerate(rows):
        b = score(a, frame)
        if b is not a:
            rows[i], changed = b, True
            activity.log("alert", f"{a['slot']} {a['side']} call finished: {b['outcome']}, {b['r']:+.2f}R")
    if changed:
        _save(rows)


def record():
    """The live scoreboard beside the simulated one."""
    calls = [a for a in load() if a.get("tier") == "call"]
    done = [a for a in calls if a.get("outcome")]
    wins = sum(1 for a in done if a["r"] > 0)
    r = rule()
    return dict(calls=len(calls), finished=len(done), wins=wins, win_rate=round(wins / len(done), 3) if done else None, avg_r=round(sum(a["r"] for a in done) / len(done), 2) if done else None,
                simulated_before_2025=r.get("rung_before_2025"), simulated_after_2025=r.get("rung_after_2025"), simulated_all_top_entries_after_2025=r.get("after_2025"), rings_a_week=r.get("rings_per_week"),
                rule=r.get("rule"), note="Scored on M15 candles against Jarvis's own levels, so a real fill can differ. Simulated figures are a best case.", recent=[dict(slot=a["slot"], side=a["side"], tier=a["tier"], outcome=a.get("outcome"), r=a.get("r"), why=a["why"]) for a in load()[-5:]][::-1])
