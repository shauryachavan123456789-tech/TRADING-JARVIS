"""Read-only public bridge. Shares no files with the private EA."""
import os
import time
from pathlib import Path
from public_status import read_status

COMMON = Path(os.environ.get("APPDATA", "")) / "MetaQuotes/Terminal/Common/Files"

def status():
    channel = os.getenv("JARVIS_CHANNEL", "stock")
    try:
        symbol, bid, state, age = read_status(COMMON, channel, time.time())
        return dict(attached=age<=30, ea=channel, symbol=symbol, bid=bid, state=state,
                    age=age, updated=int(time.time())-age)
    except (OSError, ValueError):
        return dict(attached=False, ea=channel)

def performance(days=365):
    return dict(trades=0)

def report():
    return None

def summary():
    return dict(telemetry=status(), mode="Read only. Untrusted display data.")

def send(command=None):
    return dict(error="Read-only bridge. No order controls.")

pause = resume = close_all = send
