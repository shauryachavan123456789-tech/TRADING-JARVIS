"""One running log of what Jarvis, Claude, the bot and the market did."""
import collections
import json
import threading
import time

import config

FILE = config.DATA / "activity.jsonl"
KEEP = 300
_items = collections.deque(maxlen=KEEP)
_lock = threading.Lock()
_seen = dict(positions=None, session=None, bot=None, mt5=None)
on_event = None


def _load():
    if _items or not FILE.exists():
        return
    lines = FILE.read_text(encoding="utf-8", errors="replace").splitlines()[-KEEP:]
    for line in lines:
        try:
            _items.append(json.loads(line))
        except ValueError:
            pass
    FILE.write_text("".join(x + "\n" for x in lines), encoding="utf-8")


def log(kind, text):
    item = dict(at=int(time.time()), kind=kind, text=str(text)[:220])
    with _lock:
        _load()
        _items.append(item)
        with FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(item) + "\n")
    if on_event:
        on_event(item)


def recent(count=120):
    with _lock:
        _load()
        return list(_items)[-count:][::-1]


def _bot_word(b):
    if not b or not b.get("attached"):
        return "stopped"
    return "halted" if b.get("halted") else "paused" if b.get("paused") else "running"


def watch(connected, positions, session, bot):
    """Notes what changed since the last look. The first look only sets the starting point."""
    if connected != _seen["mt5"]:
        if _seen["mt5"] is not None:
            log("market", "MT5 connected" if connected else "MT5 disconnected")
        _seen["mt5"] = connected
    name = (session or {}).get("name")
    if name != _seen["session"]:
        if _seen["session"] is not None and name:
            log("market", name)
        _seen["session"] = name
    word = _bot_word(bot)
    if word != _seen["bot"]:
        if _seen["bot"] is not None:
            reason = (bot or {}).get("halt_reason") if word == "halted" else ""
            log("bot", f"Bot {word}" + (f": {reason}" if reason else ""))
        _seen["bot"] = word
    if positions is None:
        return
    now = {p["ticket"]: p for p in positions}
    before = _seen["positions"]
    if before is not None:
        for t, p in now.items():
            if t not in before:
                log("trade", f"{p['side']} {p['lots']} {p['symbol']} opened at {p['entry']}")
        for t, p in before.items():
            if t not in now:
                log("trade", f"{p['side']} {p['lots']} {p['symbol']} closed, about ${p['profit']:,.2f}")
    _seen["positions"] = now
