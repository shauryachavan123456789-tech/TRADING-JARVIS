"""Settings. Secrets live in jarvis/.env, which this file creates on first run."""
import os
import re
import secrets
from pathlib import Path

from dotenv import load_dotenv

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
DATA = APP / "data"
WEB = APP / "web"
WORKSPACE = APP / "workspace"
ENV = APP / ".env"
DATA.mkdir(exist_ok=True)
WORKSPACE.mkdir(exist_ok=True)

if not ENV.exists():
    ENV.write_text(
        "# Paste your key from https://aistudio.google.com/apikey after the equals sign.\n"
        "GEMINI_API_KEY=\n"
        f"JARVIS_TOKEN={secrets.token_urlsafe(24)}\n"
        "# 0.0.0.0 lets your phone reach JARVIS on home Wi-Fi. 127.0.0.1 keeps it on this PC only.\n"
        "JARVIS_HOST=127.0.0.1\n"
        "JARVIS_PORT=8776\n"
        "# 1 lets a paired phone run computer chores. Off by default.\n"
        "JARVIS_PHONE_CHORES=0\n"
        "JARVIS_VOICE=Charon\n",
        encoding="utf-8")
load_dotenv(ENV)

GEMINI_KEY = os.getenv("GEMINI_API_KEY", "").strip()
TOKEN = os.getenv("JARVIS_TOKEN", "").strip()
HOST = os.getenv("JARVIS_HOST", "127.0.0.1").strip()
PORT = int(os.getenv("JARVIS_PORT", "8776"))
PHONE_CHORES = os.getenv("JARVIS_PHONE_CHORES", "0").strip() == "1"
VOICE = os.getenv("JARVIS_VOICE", "Charon").strip()
LIVE_MODEL = os.getenv("JARVIS_LIVE_MODEL", "gemini-3.8-live").strip()
TEXT_MODEL = os.getenv("JARVIS_TEXT_MODEL", "gemini-3.8-flash").strip()
SYMBOL = os.getenv("JARVIS_SYMBOL", "XAUUSD").strip()
MAIL_ADDRESS = os.getenv("MAIL_ADDRESS", "").strip()
MAIL_PASSWORD = os.getenv("MAIL_APP_PASSWORD", "").replace(" ", "").strip()
MAIL_IMAP = os.getenv("MAIL_IMAP", "imap.gmail.com").strip()
MAIL_SMTP = os.getenv("MAIL_SMTP", "smtp.gmail.com").strip()
EARS = os.getenv("JARVIS_EARS", "0").strip() == "1"
CLAUDE_PATH = os.getenv("CLAUDE_PATH", "").strip()


def save(**values):
    """Write settings to .env and apply them now, so nothing needs a restart."""
    text = ENV.read_text(encoding="utf-8")
    for key, value in values.items():
        clean = str(value).replace("\n", "").replace("\r", "")
        line = f"{key}={clean}"
        text, n = re.subn(rf"(?m)^{re.escape(key)}=.*$", lambda _m: line, text)
        if not n:
            text = text.rstrip("\n") + "\n" + line + "\n"
        os.environ[key] = clean
    ENV.write_text(text, encoding="utf-8")
    g = globals()
    g["GEMINI_KEY"] = os.environ.get("GEMINI_API_KEY", "").strip()
    g["MAIL_ADDRESS"] = os.environ.get("MAIL_ADDRESS", "").strip()
    g["MAIL_PASSWORD"] = os.environ.get("MAIL_APP_PASSWORD", "").replace(" ", "").strip()
    g["EARS"] = os.environ.get("JARVIS_EARS", "0").strip() == "1"
