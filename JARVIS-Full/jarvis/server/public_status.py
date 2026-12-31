"""Read-only local viewer for JarvisPublic telemetry. Python 3.10+."""
import math
import os
import re
import time
from pathlib import Path


def read_status(folder, channel, now):
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", channel):
        raise ValueError("Use 1-32 letters, digits or underscores")
    with (folder / f"JarvisPublic_{channel}.csv").open("rb") as stream:
        raw = stream.read(513)
    if len(raw) > 512:
        raise ValueError("Oversized record")
    stamp, symbol, bid, state = raw.decode("ascii").strip().split(",")
    if not re.fullmatch(r"[!-~]{1,48}", symbol) or not re.fullmatch(r"[ -~]{1,64}", state):
        raise ValueError("Invalid text")
    if not math.isfinite(float(bid)) or float(bid) <= 0 or len(bid) > 24:
        raise ValueError("Invalid bid")
    age = int(now) - int(stamp)
    if age < -5:
        raise ValueError("Check system clock")
    return symbol, bid, state, max(0, age)


def main():
    import tkinter as tk
    folder = Path(os.environ["APPDATA"]) / "MetaQuotes/Terminal/Common/Files"
    win = tk.Tk()
    win.title("JARVIS | Public edition")
    bg, ink, muted, gold = "#101214", "#f1f2f3", "#a4abb1", "#e8ae4c"
    win.configure(bg=bg, padx=28, pady=22)
    win.geometry("540x380")

    def label(text, size, color):
        widget = tk.Label(win, bg=bg, fg=color, font=("Segoe UI", size),
                          text=text, anchor="w", wraplength=480, justify="left")
        widget.pack(fill="x", pady=4)
        return widget

    label("J A R V I S    /    MT5     +     READ ONLY", 11, gold)
    label("Channel", 10, muted)
    channel = tk.StringVar(value="stock")
    tk.Entry(win, textvariable=channel, bg="#262a2e", fg=ink, insertbackground=ink,
             font=("Consolas", 13), relief="flat").pack(fill="x", ipady=6)
    price = label("", 24, ink)
    signal = label("", 14, ink)
    status = label("", 11, muted)
    label("Quotes update on ticks. No order controls.", 10, muted)

    def refresh():
        try:
            symbol, bid, state, age = read_status(folder, channel.get(), time.time())
            fresh = age <= 30
            price.config(text=f"{symbol}   {bid}" if fresh else "Stale quote")
            signal.config(text=state if fresh else "Waiting for new ticks")
            status.config(text=f"Last update {age}s ago", fg="#4fd1a5" if fresh else gold)
        except (OSError, ValueError):
            price.config(text="Waiting for MT5")
            signal.config(text="Check the EA and channel name.")
            status.config(text="No valid status record", fg=muted)
        win.after(1000, refresh)

    refresh()
    win.mainloop()


if __name__ == "__main__":
    main()
