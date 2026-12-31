"""Running the PC: windows, keyboard, mouse, volume and power.

Free:     looking at and arranging windows, volume, showing the desktop, cancelling a shutdown.
Approve:  typing, key shortcuts, clicking, closing apps and power. Each waits for your tap on this PC.
Never:    MetaTrader 5 and Jarvis himself can't be closed or killed (the bot trades inside MT5),
          and there is still no free-form shell command, for the reasons in chores.py.
"""
import ctypes
import ctypes.wintypes as wt
import io
import re
import subprocess
import time

import psutil

user32 = ctypes.windll.user32
PROTECTED = ("terminal64.exe", "metaeditor64.exe", "python.exe", "pythonw.exe", "explorer.exe", "windowsterminal.exe", "cmd.exe", "conhost.exe", "openconsole.exe", "csrss.exe", "winlogon.exe", "lsass.exe", "svchost.exe", "dwm.exe")
VK = {**{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}, "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
      "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D,
      "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "printscreen": 0x2C,
      **{f"f{i}": 0x6F + i for i in range(1, 13)}, "minus": 0xBD, "plus": 0xBB, "comma": 0xBC, "period": 0xBE}
BLOCKED_COMBOS = ({"ctrl", "alt", "delete"}, {"ctrl", "shift", "esc"})


# ---- windows

def _windows():
    out = []

    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buf, 512)
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            try:
                proc = psutil.Process(pid.value).name()
            except psutil.Error:
                proc = "?"
            if buf.value not in ("Program Manager", "Windows Input Experience"):
                out.append(dict(hwnd=hwnd, title=buf.value, app=proc, minimized=bool(user32.IsIconic(hwnd))))
        return True
    user32.EnumWindows(ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(each), 0)
    return out


def _find(name):
    key = (name or "").strip().lower()
    hits = [w for w in _windows() if key in w["title"].lower() or key in w["app"].lower().removesuffix(".exe")]
    if not hits:
        raise LookupError(f"No open window matches {name}.")
    return hits[0]


def list_windows():
    return [dict(title=w["title"][:90], app=w["app"], minimized=w["minimized"]) for w in _windows()][:30]


def focus_window(name):
    w = _find(name)
    if w["minimized"]:
        user32.ShowWindow(w["hwnd"], 9)                  # restore
    user32.keybd_event(0x12, 0, 0, 0)                     # a tap of Alt lets Windows hand over the focus
    user32.SetForegroundWindow(w["hwnd"])
    user32.keybd_event(0x12, 0, 2, 0)
    return dict(focused=w["title"][:90])


def arrange_window(name, action):
    w = _find(name)
    show = {"minimize": 6, "maximize": 3, "restore": 9}.get((action or "").lower())
    if show is None:
        return dict(error="Use minimize, maximize or restore.")
    user32.ShowWindow(w["hwnd"], show)
    return dict(done=action, window=w["title"][:90])


def show_desktop():
    return press(["win", "d"])


def set_volume(percent):
    """Sets the master volume by stepping the volume keys (each step is 2%)."""
    p = max(0, min(100, int(float(percent))))
    for _ in range(50):
        _tap(0xAE)
    for _ in range(round(p / 2)):
        _tap(0xAF)
    return dict(volume=p)


def cancel_shutdown():
    subprocess.run(["shutdown", "/a"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return dict(cancelled=True)


# ---- keyboard and mouse (approval tier)

def _tap(vk):
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, 2, 0)


def _combo(keys):
    parts = [k.strip().lower() for k in (keys if isinstance(keys, list) else re.split(r"[+\s]+", str(keys))) if k.strip()]
    if set(parts) in BLOCKED_COMBOS or any(set(parts) >= b for b in BLOCKED_COMBOS):
        raise PermissionError("That key combination is blocked.")
    missing = [k for k in parts if k not in VK]
    if missing or not parts:
        raise ValueError(f"Unknown key: {', '.join(missing) or 'none given'}.")
    return parts


def press(keys):
    parts = _combo(keys)
    for k in parts:
        user32.keybd_event(VK[k], 0, 0, 0)
    for k in reversed(parts):
        user32.keybd_event(VK[k], 0, 2, 0)
    return dict(pressed="+".join(parts))


class _KI(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _IN(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KI), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def type_text(text):
    """Types into whichever window has the focus, as if from the keyboard."""
    text = str(text)[:4000]
    for ch in text:
        if ch == "\n":
            _tap(0x0D)
            continue
        for flags in (0x0004, 0x0004 | 0x0002):          # KEYEVENTF_UNICODE, then key up
            i = _IN(type=1)
            i.ki = _KI(0, ord(ch), flags, 0, None)
            user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(_IN))
        time.sleep(0.004)
    return dict(typed=len(text))


def click_at(x, y, double=False, right=False):
    user32.SetCursorPos(int(x), int(y))
    down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)
    for _ in range(2 if double else 1):
        user32.mouse_event(down, 0, 0, 0, 0)
        user32.mouse_event(up, 0, 0, 0, 0)
        time.sleep(0.05)
    return dict(clicked=[int(x), int(y)])


def click_on(target, see, double=False, right=False):
    """Finds something on screen by its description and clicks it. `see(jpeg_bytes, prompt)` asks the vision model."""
    from PIL import ImageGrab
    shot = ImageGrab.grab()
    w, h = shot.size
    small = shot.copy()
    small.thumbnail((1600, 1600))
    buf = io.BytesIO()
    small.convert("RGB").save(buf, "JPEG", quality=80)
    answer = see(buf.getvalue(), f"Find this on the screenshot: {target}. Reply only with its centre as two numbers, x and y, each from 0 to 1000 across the image width and height, like 512 300. Reply NONE if it isn't visible.")
    nums = re.findall(r"\d+(?:\.\d+)?", answer or "")
    if "NONE" in (answer or "").upper() or len(nums) < 2:
        return dict(error=f"I couldn't see {target} on the screen.")
    x, y = float(nums[0]) / 1000 * w, float(nums[1]) / 1000 * h
    return dict(click_at(x, y, double, right), target=target)


def close_app(name):
    """Asks an app's windows to close, the polite way, so it can offer to save. Never MT5 or Jarvis."""
    key = (name or "").strip().lower()
    wins = [w for w in _windows() if key in w["title"].lower() or key in w["app"].lower().removesuffix(".exe")]
    if not wins:
        return dict(error=f"No open window matches {name}.")
    guarded = lambda w: w["app"].lower() in PROTECTED or re.search(r"metatrader|jarvis|forward test|start_jarvis|forward_test", w["title"], re.I)
    if any(guarded(w) for w in wins) or re.search(r"metatrader|mt5|jarvis", key):
        return dict(error="MetaTrader 5, Jarvis and the terminal windows he and the forward test run in can't be closed from here; your bot trades inside MT5.")
    for w in wins:
        user32.PostMessageW(w["hwnd"], 0x0010, 0, 0)       # WM_CLOSE
    return dict(closed=sorted({w["title"][:60] for w in wins}))


def power(action):
    a = (action or "").lower()
    if a == "sleep":
        ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
        return dict(done="sleep")
    args = {"restart": ["/r", "/t", "60"], "shutdown": ["/s", "/t", "60"]}.get(a)
    if not args:
        return dict(error="Use sleep, restart or shutdown.")
    subprocess.run(["shutdown", *args, "/c", "Jarvis: in 60 seconds. Say cancel the shutdown to stop it."], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return dict(done=a, in_seconds=60, note="Cancel with cancel_shutdown.")


def _s(**props):
    return {k: {"type": v} for k, v in props.items()}


FREE = {
    "list_windows": (list_windows, "Every open window: its title and app.", {}, []),
    "focus_window": (focus_window, "Bring a window to the front by part of its title or app name.", _s(name="string"), ["name"]),
    "arrange_window": (arrange_window, "Minimize, maximize or restore a window.", _s(name="string", action="string"), ["name", "action"]),
    "show_desktop": (show_desktop, "Show the desktop (Win+D).", {}, []),
    "set_volume": (set_volume, "Set the PC's volume, 0 to 100.", _s(percent="number"), ["percent"]),
    "cancel_shutdown": (cancel_shutdown, "Cancel a restart or shutdown that's counting down.", {}, []),
}
APPROVE = {
    "press_keys": (press, "Press a key or shortcut in the focused window, like ctrl+s, alt+tab, win+e, enter. They approve first.", _s(keys="string"), ["keys"]),
    "type_text": (type_text, "Type text into the focused window. Focus the right window first. They approve first.", _s(text="string"), ["text"]),
    "click_on": (None, "Click something on screen by describing it, like 'the Save button' or 'the YouTube search box'. Sends a screenshot to Google. They approve first.",
                 dict(target={"type": "string"}, double={"type": "boolean"}, right={"type": "boolean"}), ["target"]),
    "close_app": (close_app, "Close an app's windows politely so it can offer to save. MetaTrader 5 and Jarvis can't be closed. They approve first.", _s(name="string"), ["name"]),
    "power": (power, "sleep, restart or shutdown the PC. Restart and shutdown wait 60 seconds and can be cancelled. Warn that the bot stops trading while the PC is off. They approve first.", _s(action="string"), ["action"]),
}


def describe(name, a):
    return {"press_keys": f"Press {a.get('keys')}", "type_text": f"Type this into the window in front:\n\n{str(a.get('text'))[:400]}",
            "click_on": f"{'Double-click' if a.get('double') else 'Right-click' if a.get('right') else 'Click'} {a.get('target')} on screen (a screenshot goes to Google)",
            "close_app": f"Close {a.get('name')}", "power": f"{str(a.get('action')).capitalize()} the PC. MT5 and your bot stop while it's off."}.get(name, name)
