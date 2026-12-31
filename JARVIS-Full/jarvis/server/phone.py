"""Reaching your phone: calls, urgent messages and the private link to the app."""
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.parse
from pathlib import Path

import httpx
import psutil

import config
import phoneline

TAILSCALE = shutil.which("tailscale") or str(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe")
TRIES, WAIT = 3, 40
QUIET = dict(capture_output=True, text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def app_link(path="/"):
    """The address of the app away from home, once anywhere access is on."""
    t = tailscale()
    return f"https://{t['name']}{path}" if t.get("serving") else None


def channels():
    return dict(telegram=bool(os.getenv("ALERT_TELEGRAM", "").strip()), twilio=all(os.getenv(k, "").strip() for k in ("TWILIO_SID", "TWILIO_TOKEN", "TWILIO_FROM", "ALERT_PHONE")),
                ntfy=bool(os.getenv("ALERT_NTFY", "").strip()))


def refused(page):
    """CallMeBot answers 200 even when it won't call, so read what the page says."""
    low = page.lower()
    return any(word in low for word in ("not authorized", "warning!", "error:", "call was skipped"))


def _telegram_call(text):
    """The free line gets busy, so it tries three times in about 90 seconds."""
    user = os.getenv("ALERT_TELEGRAM", "").strip().lstrip("@")
    q = urllib.parse.urlencode(dict(user="@" + user, text=text[:256], lang="en-GB-Standard-B", rpt=2))
    for attempt in range(TRIES):
        if attempt:
            time.sleep(WAIT)
        r = httpx.get(f"https://api.callmebot.com/start.php?{q}", timeout=60)
        if r.status_code == 200 and not refused(r.text):
            return
    raise RuntimeError(f"Telegram call was refused ({r.status_code})")


def _telegram_text(text):
    """Arrives even when the call line is busy, so every alert sends one first."""
    user = os.getenv("ALERT_TELEGRAM", "").strip().lstrip("@")
    if not user:
        return []
    try:
        r = httpx.get("https://api.callmebot.com/text.php?" + urllib.parse.urlencode(dict(user=user, text=text[:3500])), timeout=30)
        return ["Telegram message"] if r.status_code == 200 and "successful" in r.text.lower() else []
    except httpx.HTTPError:
        return []


def _twilio_call(text):
    sid, token = os.environ["TWILIO_SID"].strip(), os.environ["TWILIO_TOKEN"].strip()
    say = text.replace("&", "and").replace("<", "").replace(">", "")
    if phoneline.public_url():              # stay on the line afterwards, so you can answer him
        then = phoneline.connect_xml()
    else:
        then = f'<Pause length="1"/><Say voice="Polly.Brian">{say}</Say>'
    r = httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json", auth=(sid, token), timeout=20,
                   data=dict(From=os.environ["TWILIO_FROM"].strip(), To=os.environ["ALERT_PHONE"].strip(), Twiml=f'<Response><Say voice="Polly.Brian">{say}</Say>{then}</Response>'))
    if r.status_code >= 300:
        raise RuntimeError(f"Twilio refused the call ({r.status_code})")


def push(title, text, urgent=True):
    """An urgent message through the ntfy app. It's the backup for every call."""
    topic = os.getenv("ALERT_NTFY", "").strip()
    if not topic:
        return _telegram_text(f"{title}: {text}")
    try:
        r = httpx.post(f"https://ntfy.sh/{topic}", content=text.encode("utf-8"), timeout=15,
                       headers={"Title": title.encode("ascii", "ignore").decode(), "Priority": "5" if urgent else "3", "Tags": "bell", **({"Click": link} if (link := app_link("/?call=1")) else {})})
        return ["message"] if r.status_code == 200 else []
    except httpx.HTTPError:
        return []


def call(text, title="Jarvis trade alert"):
    """Rings you. A message goes out only if every call fails, so nothing is lost. Returns what worked."""
    on = channels()
    for name, send in (("phone call", _twilio_call if on["twilio"] else None), ("Telegram call", _telegram_call if on["telegram"] else None)):
        if not send:
            continue
        try:
            send(text)
            return [name]
        except Exception as e:
            print("Alert channel failed:", name, type(e).__name__)
    return push(title, "Couldn't ring you. " + text)


def open_line():
    """Opens only Jarvis's phone path to Twilio, on its own port, then points your number at it."""
    t = tailscale()
    if not t.get("serving"):
        return dict(error="Turn on anywhere access first.")
    if not channels()["twilio"] or not os.getenv("JARVIS_CALL_PIN", "").strip():
        return dict(error="Enter your Twilio details and a PIN first.")
    r = subprocess.run([TAILSCALE, "funnel", "--bg", "--https=8443", "--set-path", "/twilio", f"http://127.0.0.1:{config.PORT}/twilio"], **QUIET)
    if r.returncode:
        return dict(error=(r.stderr or r.stdout).strip()[:300])
    url = f"https://{t['name']}:8443"
    config.save(JARVIS_PUBLIC_URL=url)
    sid, token = os.environ["TWILIO_SID"].strip(), os.environ["TWILIO_TOKEN"].strip()
    base = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/IncomingPhoneNumbers"
    found = httpx.get(base + ".json", auth=(sid, token), params=dict(PhoneNumber=os.environ["TWILIO_FROM"].strip()), timeout=20).json().get("incoming_phone_numbers") or []
    if not found:
        return dict(error="Twilio doesn't list that number on your account.")
    httpx.post(f"{base}/{found[0]['sid']}.json", auth=(sid, token), data=dict(VoiceUrl=url + "/twilio/voice", VoiceMethod="POST"), timeout=20).raise_for_status()
    return dict(ok=True)


def _addresses():
    """This PC's addresses, by the kind of link they sit on."""
    found = dict(wifi=None, bluetooth=None)
    up = psutil.net_if_stats()
    for name, rows in psutil.net_if_addrs().items():
        if name in up and not up[name].isup:
            continue
        ip = next((r.address for r in rows if r.family == socket.AF_INET and not r.address.startswith(("127.", "169.254."))), None)
        low = name.lower()
        if ip and "bluetooth" in low:
            found["bluetooth"] = ip
        elif ip and ("wi-fi" in low or "wifi" in low or "wlan" in low):
            found["wifi"] = ip
    return found


def tailscale():
    """Is the private network installed, signed in and sharing Jarvis?"""
    if not Path(TAILSCALE).exists() and not shutil.which("tailscale"):
        return dict(installed=False, online=False)
    try:
        s = json.loads(subprocess.run([TAILSCALE, "status", "--json"], **QUIET).stdout)
        me = s.get("Self") or {}
        name = (me.get("DNSName") or "").rstrip(".")
        online = s.get("BackendState") == "Running" and bool(name)
        served = str(config.PORT) in subprocess.run([TAILSCALE, "serve", "status"], **QUIET).stdout
        return dict(installed=True, online=online, name=name, serving=online and served, https=bool(s.get("CertDomains")))
    except (OSError, ValueError, subprocess.SubprocessError):
        return dict(installed=True, online=False)


def share():
    """Shares Jarvis across your private network only, never the public internet."""
    r = subprocess.run([TAILSCALE, "serve", "--bg", str(config.PORT)], **QUIET)
    return dict(ok=r.returncode == 0, error=(r.stderr or r.stdout).strip()[:300] if r.returncode else "")


def links():
    """Every way this phone can reach Jarvis, best first."""
    t, a = tailscale(), _addresses()
    rows = []
    if t.get("serving"):
        rows.append(dict(kind="anywhere", title="Anywhere", url=f"https://{t['name']}/#t={config.TOKEN}", note="Works on mobile data, any Wi-Fi and while tethering. Voice works here too."))
    if a["bluetooth"]:
        rows.append(dict(kind="bluetooth", title="Bluetooth", url=f"http://{a['bluetooth']}:{config.PORT}/#t={config.TOKEN}", note="Works only while the phone and PC stay tethered by Bluetooth. Typing only, no voice."))
    if a["wifi"]:
        rows.append(dict(kind="wifi", title="Home Wi-Fi", url=f"http://{a['wifi']}:{config.PORT}/#t={config.TOKEN}", note="Works only on the same Wi-Fi as this PC."))
    return dict(tailscale=t, links=rows)
