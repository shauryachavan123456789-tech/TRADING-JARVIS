"""Jarvis's own phone number. Twilio carries the call, and this bridges it to the same
voice brain the app uses.

This is the one part of Jarvis the public internet can reach, so nothing is trusted
without proof: Twilio must sign each request, the caller must be your number, and you
must enter your PIN. A caller here gets the phone tools only, never computer chores.
"""
import audioop
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from urllib.parse import parse_qsl
from xml.sax.saxutils import escape, quoteattr

from fastapi import APIRouter, Request, Response, WebSocket, WebSocketDisconnect

import activity

router = APIRouter()
KEY_SECONDS = 300
GREETING = "The caller is your owner, ringing you on the phone. Greet them in a few words and ask what they need."
_keys = {}


def public_url():
    return os.getenv("JARVIS_PUBLIC_URL", "").strip().rstrip("/")


def signature(token, url, params):
    data = url + "".join(k + v for k, v in sorted(params.items()))
    return base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()


def genuine(token, url, params, given):
    return bool(token and given) and hmac.compare_digest(signature(token, url, params), given)


def new_key():
    now = time.time()
    for k in [k for k, at in _keys.items() if now - at > KEY_SECONDS]:
        del _keys[k]
    key = secrets.token_urlsafe(24)
    _keys[key] = now
    return key


def use_key(key):
    """A key opens one call, once."""
    at = _keys.pop(key or "", None)
    return at is not None and time.time() - at <= KEY_SECONDS


def _xml(body):
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>', media_type="text/xml")


def connect_xml(opening=False):
    """Joins the call to Jarvis's voice. Used for your calls in, and for his calls out."""
    host = public_url().removeprefix("https://")
    say = "1" if opening else "0"
    return f'<Connect><Stream url={quoteattr(f"wss://{host}/twilio/stream")}><Parameter name="key" value="{new_key()}"/><Parameter name="greet" value="{say}"/></Stream></Connect>'


async def _checked(request, path):
    """The form Twilio sent, or None when it wasn't really Twilio."""
    params = dict(parse_qsl((await request.body()).decode(), keep_blank_values=True))
    ok = genuine(os.getenv("TWILIO_TOKEN", "").strip(), public_url() + path, params, request.headers.get("x-twilio-signature", ""))
    return params if ok else None


def _your_number(params):
    mine = os.getenv("ALERT_PHONE", "").strip()
    return bool(mine) and hmac.compare_digest(params.get("From", ""), mine)


@router.post("/twilio/voice")
async def answer(request: Request):
    params = await _checked(request, "/twilio/voice")
    if params is None:
        return Response(status_code=403)
    if not _your_number(params) or not os.getenv("JARVIS_CALL_PIN", "").strip():
        activity.log("alert", "Refused a call to Jarvis's number from an unknown caller")
        return _xml('<Reject reason="rejected"/>')
    return _xml('<Gather numDigits="8" finishOnKey="#" timeout="8" action="/twilio/pin" method="POST"><Say voice="Polly.Brian">Enter your PIN, then hash.</Say></Gather><Hangup/>')


@router.post("/twilio/pin")
async def pin(request: Request):
    params = await _checked(request, "/twilio/pin")
    if params is None:
        return Response(status_code=403)
    want = os.getenv("JARVIS_CALL_PIN", "").strip()
    if not want or not _your_number(params) or not hmac.compare_digest(params.get("Digits", ""), want):
        activity.log("alert", "A wrong PIN was entered on Jarvis's number")
        return _xml('<Say voice="Polly.Brian">That is not right. Goodbye.</Say><Hangup/>')
    activity.log("you", "Phoned Jarvis")
    return _xml(connect_xml(opening=True))


class Line:
    """Makes a phone line look like the app's voice socket: 8 kHz mu-law one side, PCM the other."""

    def __init__(self, ws):
        self.ws, self.sid, self.up, self.down = ws, None, None, None

    def hear(self, payload):
        pcm = audioop.ulaw2lin(base64.b64decode(payload), 2)
        wide, self.up = audioop.ratecv(pcm, 2, 1, 8000, 16000, self.up)
        return wide

    def speak(self, pcm24k):
        narrow, self.down = audioop.ratecv(pcm24k, 2, 1, 24000, 8000, self.down)
        return base64.b64encode(audioop.lin2ulaw(narrow, 2)).decode()

    async def receive(self):
        while True:
            msg = await self.ws.receive()
            if msg["type"] == "websocket.disconnect":
                return msg
            data = json.loads(msg.get("text") or "{}")
            if data.get("event") == "media" and data["media"].get("track", "inbound") == "inbound":
                return dict(type="websocket.receive", bytes=self.hear(data["media"]["payload"]))
            if data.get("event") == "stop":
                return dict(type="websocket.disconnect")

    async def send_bytes(self, data):
        await self.ws.send_json(dict(event="media", streamSid=self.sid, media=dict(payload=self.speak(data))))

    async def send_json(self, data):
        if data.get("type") == "interrupted":             # you talked over him: drop what's queued
            await self.ws.send_json(dict(event="clear", streamSid=self.sid))


@router.websocket("/twilio/stream")
async def stream(ws: WebSocket):
    await ws.accept()
    line = Line(ws)
    try:
        while True:
            data = json.loads(await ws.receive_text())
            if data.get("event") == "start":
                break
            if data.get("event") != "connected":
                await ws.close(4401)
                return
        extra = data["start"].get("customParameters") or {}
        if not use_key(extra.get("key")):
            await ws.close(4401)
            return
        line.sid = data["start"]["streamSid"]
        import voice                # here, because voice leads back to this file through the brain
        await voice.run(line, True, GREETING if extra.get("greet") == "1" else None)
    except (WebSocketDisconnect, ValueError, KeyError):
        pass
