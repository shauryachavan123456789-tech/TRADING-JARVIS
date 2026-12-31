"""Computer chores, in three tiers.

Free:     harmless actions JARVIS runs straight away.
Approve:  anything that changes files, shows private data to Google, or affects the PC.
          It waits for you to tap Approve on this computer's screen.
Never:    shell commands, running code, deleting files, touching keys or the trading lab.

The AI can be tricked by text on a web page or in a file, which is why no tool
accepts free-form commands and paths are held to your own folders.
"""
import ctypes
import datetime as dt
import json
import os
import shutil
import subprocess
import time
import uuid
import webbrowser
from pathlib import Path

import psutil

import activity
from config import APP, DATA, ROOT

HOME = Path.home()
ROOTS = [HOME / "Desktop", HOME / "Documents", HOME / "Downloads", APP / "notes"]
PROTECTED = [APP / ".env", APP / "server", APP / "data", ROOT / "lab"]
NOTES = DATA / "notes.json"
REMINDERS = DATA / "reminders.json"
(APP / "notes").mkdir(exist_ok=True)

APPS = {"chrome": "chrome", "edge": "msedge", "notepad": "notepad", "calculator": "calc", "explorer": "explorer",
        "files": "explorer", "paint": "mspaint", "word": "winword", "excel": "excel", "powerpoint": "powerpnt",
        "task manager": "taskmgr", "settings": "ms-settings:", "vs code": "code", "spotify": "spotify",
        "whatsapp": "whatsapp:", "mt5": r"C:\Program Files\MetaTrader 5\terminal64.exe",
        "metatrader": r"C:\Program Files\MetaTrader 5\terminal64.exe"}
KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD}


def _load(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def _save(p, rows):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _inside(path):
    """Resolve a path and refuse anything outside your folders or inside protected ones."""
    p = Path(path).expanduser()
    p = (p if p.is_absolute() else ROOTS[1] / p).resolve()
    if any(p == x.resolve() or x.resolve() in p.parents for x in PROTECTED):
        raise PermissionError("That location is protected.")
    if not any(r.resolve() == p or r.resolve() in p.parents for r in ROOTS):
        raise PermissionError("JARVIS can only use your Desktop, Documents and Downloads folders.")
    return p


# ---- free tier

def system_status():
    battery = psutil.sensors_battery()
    disk = shutil.disk_usage(ROOT.anchor)
    return dict(cpu_percent=psutil.cpu_percent(interval=0.2), memory_percent=psutil.virtual_memory().percent,
                disk_free_gb=round(disk.free / 1e9, 1), battery_percent=getattr(battery, "percent", None),
                plugged_in=getattr(battery, "power_plugged", None), local_time=dt.datetime.now().strftime("%A %d %B, %H:%M"))


def _start_menu():
    """Every app shortcut in the Start Menu, so Jarvis can open anything you've installed."""
    roots = [Path(os.environ.get("ProgramData", "")) / "Microsoft/Windows/Start Menu/Programs",
             Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs"]
    return {p.stem.lower(): p for r in roots if r.exists() for p in r.rglob("*.lnk")
            if not any(w in p.stem.lower() for w in ("uninstall", "command prompt", "powershell", "terminal", "registry", "cmd"))}


def open_app(name):
    key = name.strip().lower()
    target = APPS.get(key)
    if target is None:
        menu = _start_menu()
        hit = menu.get(key) or next((p for n, p in sorted(menu.items()) if key in n), None)
        if hit is None:
            return dict(error=f"I couldn't find {name} on this PC.")
        os.startfile(hit)
        return dict(opened=hit.stem)
    if target.endswith(":") or target.endswith(".exe"):
        os.startfile(target)
    else:
        subprocess.Popen(["cmd", "/c", "start", "", target], shell=False, creationflags=subprocess.CREATE_NO_WINDOW)
    return dict(opened=name)


def open_website(url):
    if not url.lower().startswith(("https://", "http://")):
        return dict(error="Only web addresses can be opened.")
    webbrowser.open(url)
    return dict(opened=url)


def media_key(action):
    code = KEYS.get(action)
    if code is None:
        return dict(error="Unknown media action.", available=sorted(KEYS))
    ctypes.windll.user32.keybd_event(code, 0, 0, 0)
    ctypes.windll.user32.keybd_event(code, 0, 2, 0)
    return dict(done=action)


def find_files(name):
    name, hits = name.lower(), []
    for root in ROOTS:
        for folder, _dirs, files in os.walk(root):
            for f in files:
                if name in f.lower():
                    p = Path(folder) / f
                    hits.append(dict(path=str(p), size_kb=round(p.stat().st_size / 1024)))
                    if len(hits) >= 25:
                        return hits
    return hits


def add_note(text):
    rows = _load(NOTES)
    rows.append(dict(id=uuid.uuid4().hex[:8], text=text, at=int(time.time())))
    _save(NOTES, rows)
    return dict(saved=text)


def list_notes():
    return _load(NOTES)[-30:]


def add_reminder(text, minutes_from_now):
    rows = _load(REMINDERS)
    rows.append(dict(id=uuid.uuid4().hex[:8], text=text, due=int(time.time() + float(minutes_from_now) * 60), done=False))
    _save(REMINDERS, rows)
    return dict(set=text, in_minutes=minutes_from_now)


def list_reminders():
    return [r for r in _load(REMINDERS) if not r["done"]]


def due_reminders():
    rows, now, fired = _load(REMINDERS), time.time(), []
    for r in rows:
        if not r["done"] and r["due"] <= now:
            r["done"] = True
            fired.append(r)
    if fired:
        _save(REMINDERS, rows)
    return fired


# ---- approval tier

def read_file(path):
    p = _inside(path)
    if p.suffix.lower() not in (".txt", ".md", ".csv", ".json", ".log"):
        return dict(error="Only plain text files can be read.")
    return dict(path=str(p), text=p.read_text(encoding="utf-8", errors="replace")[:20000])


def save_file(path, text):
    p = _inside(path)
    if p.exists():
        return dict(error="That file already exists; JARVIS won't overwrite it.")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return dict(saved=str(p))


def move_file(source, destination):
    a, b = _inside(source), _inside(destination)
    if b.exists():
        return dict(error="Something already exists at the destination.")
    b.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(a, b)
    return dict(moved=str(b))


def lock_pc():
    ctypes.windll.user32.LockWorkStation()
    return dict(locked=True)


def _s(**props):
    return {k: {"type": v} for k, v in props.items()}


FREE = {
    "system_status": (system_status, "CPU, memory, disk, battery and the local time.", {}, []),
    "open_app": (open_app, "Open an app from the approved list.", _s(name="string"), ["name"]),
    "open_website": (open_website, "Open a web address in the browser.", _s(url="string"), ["url"]),
    "media_key": (media_key, "play_pause, next, previous, volume_up, volume_down or mute.", _s(action="string"), ["action"]),
    "find_files": (find_files, "Find files by name in Desktop, Documents and Downloads.", _s(name="string"), ["name"]),
}
PERSONAL = {   # safe on a phone too
    "add_note": (add_note, "Save a note.", _s(text="string"), ["text"]),
    "list_notes": (list_notes, "Recent notes.", {}, []),
    "add_reminder": (add_reminder, "Set a reminder.", _s(text="string", minutes_from_now="number"), ["text", "minutes_from_now"]),
    "list_reminders": (list_reminders, "Upcoming reminders.", {}, []),
}
APPROVE = {
    "read_file": (read_file, "Read a text file. The user must approve, since the content goes to Google.", _s(path="string"), ["path"]),
    "save_file": (save_file, "Create a new text file. Never overwrites.", _s(path="string", text="string"), ["path", "text"]),
    "move_file": (move_file, "Move or rename a file.", _s(source="string", destination="string"), ["source", "destination"]),
    "lock_pc": (lock_pc, "Lock this computer.", {}, []),
}
_pending, _outcomes = {}, {}


def describe(name, args):
    a = args or {}
    return {"read_file": f"Read {a.get('path')} and send its text to Google", "save_file": f"Create the file {a.get('path')}",
            "move_file": f"Move {a.get('source')} to {a.get('destination')}", "lock_pc": "Lock this computer"}.get(name, name)


def request(name, args, text=None, action="Approve"):
    pid = uuid.uuid4().hex[:10]
    _pending[pid] = dict(id=pid, name=name, args=args, text=text or describe(name, args), action=action, at=time.time())
    activity.log("you", "Waiting for your approval: " + _pending[pid]["text"].splitlines()[0])
    return pid


def outcome(pid):
    """The result once you've decided, or None while it's still waiting."""
    if pid in _outcomes:
        return _outcomes.pop(pid)
    return None if pid in _pending else dict(error="That request expired.")


def pending():
    now = time.time()
    for k in [k for k, v in _pending.items() if now - v["at"] > 180]:
        del _pending[k]
    return [dict(id=v["id"], text=v["text"], action=v["action"]) for v in _pending.values()]


def resolve(pid, approve):
    item = _pending.get(pid)
    if item is None:
        return dict(error="That request has expired.")
    if not approve:
        out = dict(declined=True, note="The user said no.")
    else:
        try:
            out = dict(done=True, result=APPROVE[item["name"]][0](**item["args"]))
        except Exception as e:
            out = dict(error=str(e)[:200])
    _outcomes[pid] = out
    _pending.pop(pid, None)
    activity.log("you", ("Approved: " if approve else "Declined: ") + item["text"].splitlines()[0])
    return out
