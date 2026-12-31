"""Jarvis server. Runs on your PC; the app opens in any browser, including your phone's.

    jarvis\\start_jarvis.bat
"""
import asyncio
import hmac
import io
import json
import os
import secrets
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import qrcode
import qrcode.image.svg
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import activity
import alerts
import analyst
import smc
import setups
import bot
import brain
import brief
import chores
import claude_link
import config
import ears as ears_mod
import intel
import mail
import market
import phone
import phoneline
import voice

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
LOCAL = {"127.0.0.1", "::1", "localhost"}
_clients = set()
_live = {}
_loop = None


async def emit(msg):
    for ws in list(_clients):
        try:
            await ws.send_json(msg)
        except Exception:
            _clients.discard(ws)


ears = ears_mod.Ears(emit)
FORWARD_STATUS = config.ROOT / "lab" / "forward" / "status.json"


def job_finished(job):
    ok = job["status"] == "done"
    text = f"Claude finished: {job['title']}. {job['summary'][:500]}" if ok else f"Claude couldn't finish {job['title']}. {job['summary'][:200]}"
    asyncio.run_coroutine_threadsafe(emit(dict(type="job", id=job["id"], title=job["title"], status=job["status"], text=text)), _loop)
    ears.announce(text)


claude_link.on_finish = job_finished


def activity_event(item):
    if _loop:
        asyncio.run_coroutine_threadsafe(emit(dict(type="activity", item=item)), _loop)
    if item["kind"] == "trade":
        threading.Thread(target=alerts.trade_news, args=(item["text"], " opened at " in item["text"]), daemon=True).start()
    elif item["text"] == "MT5 disconnected" or item["text"].startswith("Bot halted"):
        threading.Thread(target=alerts.warn, args=(item["text"],), daemon=True).start()


activity.on_event = activity_event


def alert_raised(a):
    if _loop:
        asyncio.run_coroutine_threadsafe(emit(dict(type="alert", alert=a)), _loop)
    if a["tier"] == "call":
        ears.announce(a["text"])


alerts.on_alert = alert_raised


def is_remote(conn):
    return (conn.client.host if conn.client else "") not in LOCAL


def valid(token):
    return bool(token) and hmac.compare_digest(token.encode(), config.TOKEN.encode())


async def guard(request: Request):
    if not valid(request.headers.get("authorization", "").removeprefix("Bearer ").strip()):
        await asyncio.sleep(0.4)          # slows down guessing
        raise HTTPException(401, "Pair this device first.")


def local_only(request: Request):
    if is_remote(request):
        raise HTTPException(403, "This can only be done on the computer itself.")


def remote_flag(conn):
    return is_remote(conn) and not config.PHONE_CHORES


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


@app.middleware("http")
async def headers(request, call_next):
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    if not request.url.path.startswith("/api"):
        r.headers["Cache-Control"] = "no-cache"
    return r


# ---- markets

@app.get("/api/overview", dependencies=[Depends(guard)])
async def overview():
    return JSONResponse(dict(_live, read=await asyncio.to_thread(intel.market_read), levels=await asyncio.to_thread(market.levels)))


@app.get("/api/candles", dependencies=[Depends(guard)])
async def candles(frame: str = "M15", count: int = 500):
    return await asyncio.to_thread(market.candles, frame, count)


@app.get("/api/structure", dependencies=[Depends(guard)])
async def structure(frame: str = "M15"):
    frames = await asyncio.to_thread(analyst.structure_frames)
    if not frames:
        return dict(error="MT5 isn't connected.")
    price = (frames.get("M15") or next(iter(frames.values())))["price"]
    today = await asyncio.to_thread(setups.today)
    return dict(frame=frames.get(frame.upper()), top_down=smc.narrative(frames, price), setups={k: v for k, v in today.items() if k != "markers"})


@app.get("/api/signals", dependencies=[Depends(guard)])
async def signals_now():
    """Every kept strategy's buy and sell signals on recent candles, for the chart."""
    return await asyncio.to_thread(setups.today)


@app.get("/api/brief", dependencies=[Depends(guard)])
async def brief_now():
    """The greeting, the lines that matter now, and today's countdowns."""
    return await asyncio.to_thread(brief.build)


@app.get("/api/picture", dependencies=[Depends(guard)])
async def picture():
    p, r = await asyncio.gather(asyncio.to_thread(market.daily_picture), asyncio.to_thread(market.related))
    return dict(daily=p, related=r or [])


@app.get("/api/bot", dependencies=[Depends(guard)])
async def bot_view():
    s, p = await asyncio.gather(asyncio.to_thread(bot.status), asyncio.to_thread(bot.performance))
    return dict(status=s, live=p, report=bot.report())


@app.post("/api/bot/command", dependencies=[Depends(guard)])
async def bot_command(request: Request):
    command = str((await request.json()).get("command", ""))
    if command != "PAUSE" and is_remote(request):       # pausing works anywhere; the rest stays on the PC
        raise HTTPException(403, "This can only be done on the computer itself.")
    if command == "CLOSE_ALL":
        chores.request("bot_close_all", {}, "Close all of the bot's open trades and pause it", "Close all")
        return dict(asked=True)
    return await asyncio.to_thread(bot.send, command)


@app.get("/api/trades", dependencies=[Depends(guard)])
async def trades():
    pos, hist, fwd = await asyncio.gather(asyncio.to_thread(market.positions), asyncio.to_thread(market.history), asyncio.to_thread(intel.forward_test))
    return dict(positions=pos or [], history=(hist or [])[:40], forward=fwd)


@app.get("/api/activity", dependencies=[Depends(guard)])
async def activity_feed():
    return activity.recent()


# ---- talking

@app.post("/api/chat", dependencies=[Depends(guard)])
async def chat(request: Request):
    body = await request.json()
    text = str(body.get("text", "")).strip()[:4000]
    remote = remote_flag(request)

    async def stream():
        async for event in brain.chat(text, remote):
            yield f"data: {json.dumps(event)}\n\n"
        yield 'data: {"type":"done"}\n\n'
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@app.post("/api/talk", dependencies=[Depends(guard), Depends(local_only)])
async def talk_on_pc():
    """Start a conversation through the PC's own mic and speakers."""
    if not ears.on:
        return dict(pc=False)
    ears.begin()
    return dict(pc=True)


# ---- work and lists

@app.get("/api/jobs", dependencies=[Depends(guard)])
async def jobs():
    return await asyncio.to_thread(claude_link.list_jobs)


@app.post("/api/jobs", dependencies=[Depends(guard)])
async def new_job(request: Request):
    body = await request.json()
    task = str(body.get("task", "")).strip()[:20000]
    if not task:
        raise HTTPException(400, "Tell Claude what to do.")
    return await asyncio.to_thread(claude_link.start, task, str(body.get("title") or task)[:80])


@app.post("/api/jobs/{job_id}/stop", dependencies=[Depends(guard)])
async def stop_job(job_id: str):
    return claude_link.stop(job_id)


@app.post("/api/notes", dependencies=[Depends(guard)])
async def new_note(request: Request):
    text = str((await request.json()).get("text", "")).strip()[:2000]
    if not text:
        raise HTTPException(400, "Write the note first.")
    return await asyncio.to_thread(chores.add_note, text)


@app.post("/api/reminders", dependencies=[Depends(guard)])
async def new_reminder(request: Request):
    body = await request.json()
    text, minutes = str(body.get("text", "")).strip()[:500], float(body.get("minutes") or 0)
    if not text or minutes <= 0:
        raise HTTPException(400, "Say what and when.")
    return await asyncio.to_thread(chores.add_reminder, text, minutes)


@app.post("/api/workspace/open", dependencies=[Depends(guard), Depends(local_only)])
async def open_workspace():
    os.startfile(config.WORKSPACE)
    return dict(opened=True)


@app.get("/api/lists", dependencies=[Depends(guard)])
async def lists():
    return dict(reminders=chores.list_reminders(), notes=chores.list_notes()[::-1])


@app.get("/api/mail", dependencies=[Depends(guard), Depends(local_only)])
async def inbox():
    if not mail.configured():
        return dict(connected=False, messages=[])
    try:
        return dict(connected=True, **await asyncio.to_thread(mail.check_inbox, 20))
    except Exception as e:
        return dict(connected=True, messages=[], error=str(e)[:160])


@app.get("/api/mail/{uid}", dependencies=[Depends(guard), Depends(local_only)])
async def read_mail(uid: str):
    return await asyncio.to_thread(mail.read_email, uid)


@app.post("/api/approve", dependencies=[Depends(guard), Depends(local_only)])
async def approve(request: Request):
    body = await request.json()
    return await asyncio.to_thread(chores.resolve, str(body.get("id")), bool(body.get("approve")))


# ---- setup

@app.get("/api/setup", dependencies=[Depends(guard)])
async def setup(request: Request):
    remote = is_remote(request)
    claude = await asyncio.to_thread(claude_link.status)
    return dict(gemini=bool(config.GEMINI_KEY), claude=claude, mail=mail.configured(), mail_address=config.MAIL_ADDRESS,
                ears=ears.on, ears_state=ears.state, ears_error=ears.error, voice=config.VOICE, alerts=phone.channels(), phone_line=bool(phoneline.public_url()), ntfy=None if remote else os.getenv("ALERT_NTFY", "").strip(), telegram=None if remote else os.getenv("ALERT_TELEGRAM", "").strip(),
                mt5=(await asyncio.to_thread(market.status))["connected"], remote=remote, phone_chores=config.PHONE_CHORES)


@app.post("/api/setup/gemini", dependencies=[Depends(guard), Depends(local_only)])
async def set_gemini(request: Request):
    key = str((await request.json()).get("key", "")).strip()
    if len(key) < 20 or " " in key:
        return dict(error="That doesn't look like a Gemini key.")
    config.save(GEMINI_API_KEY=key)
    return dict(saved=True)


@app.post("/api/setup/mail", dependencies=[Depends(guard), Depends(local_only)])
async def set_mail(request: Request):
    body = await request.json()
    address, password = str(body.get("address", "")).strip(), str(body.get("password", "")).strip()
    if "@" not in address or len(password) < 8:
        return dict(error="Enter your address and app password.")
    try:
        await asyncio.to_thread(mail.test_login, address, password)
    except Exception:
        return dict(error="That didn't work. Check the address, and use an app password rather than your normal password.")
    config.save(MAIL_ADDRESS=address, MAIL_APP_PASSWORD=password)
    return dict(saved=True)


@app.post("/api/setup/mail/disconnect", dependencies=[Depends(guard), Depends(local_only)])
async def drop_mail():
    config.save(MAIL_ADDRESS="", MAIL_APP_PASSWORD="")
    return dict(saved=True)


@app.post("/api/setup/claude", dependencies=[Depends(guard), Depends(local_only)])
async def claude_sign_in():
    return await asyncio.to_thread(claude_link.sign_in)


@app.post("/api/setup/ears", dependencies=[Depends(guard), Depends(local_only)])
async def set_ears(request: Request):
    on = bool((await request.json()).get("on"))
    config.save(JARVIS_EARS="1" if on else "0")
    ears.start(_loop) if on else ears.stop()
    return dict(on=on)


@app.get("/api/pairing", dependencies=[Depends(guard), Depends(local_only)])
async def pairing():
    found = await asyncio.to_thread(phone.links)
    if not found["links"]:
        found["links"] = [dict(kind="wifi", title="Home Wi-Fi", url=f"http://{lan_ip()}:{config.PORT}/#t={config.TOKEN}", note="Works only on the same Wi-Fi as this PC.")]
    for row in found["links"]:
        buf = io.BytesIO()
        qrcode.make(row.pop("url"), image_factory=qrcode.image.svg.SvgPathImage, box_size=12, border=1).save(buf)
        row["svg"] = buf.getvalue().decode()
    return dict(found, reachable=config.HOST != "127.0.0.1")


@app.post("/api/phone/share", dependencies=[Depends(guard), Depends(local_only)])
async def phone_share():
    return await asyncio.to_thread(phone.share)


@app.post("/api/phone/line", dependencies=[Depends(guard), Depends(local_only)])
async def phone_line():
    try:
        return await asyncio.to_thread(phone.open_line)
    except Exception as e:
        return dict(error=f"That didn't work: {type(e).__name__}")


@app.get("/api/alerts", dependencies=[Depends(guard)])
async def alert_state():
    now, rec = await asyncio.gather(asyncio.to_thread(alerts.now_reading), asyncio.to_thread(alerts.record))
    return dict(now=now, record=rec, channels=phone.channels())


@app.post("/api/alerts/test", dependencies=[Depends(guard), Depends(local_only)])
async def alert_test():
    sent = await asyncio.to_thread(phone.call, "Jarvis here. This is a test call. Your trade alerts are working.", "Jarvis test")
    activity.log("alert", "Test alert sent by " + (", ".join(sent) or "nothing, check your phone settings"))
    return dict(sent=sent)


@app.post("/api/setup/alerts", dependencies=[Depends(guard), Depends(local_only)])
async def set_alerts(request: Request):
    body = await request.json()
    names = dict(telegram="ALERT_TELEGRAM", phone="ALERT_PHONE", sid="TWILIO_SID", token="TWILIO_TOKEN", caller="TWILIO_FROM")
    if "pin" in body and not (str(body["pin"]).isdigit() and 4 <= len(str(body["pin"])) <= 8):
        return dict(error="Your PIN needs 4 to 8 digits.")
    names["pin"] = "JARVIS_CALL_PIN"
    config.save(**{env: str(body[k]).strip() for k, env in names.items() if k in body})
    if body.get("ntfy") and not os.getenv("ALERT_NTFY", "").strip():
        config.save(ALERT_NTFY="jarvis-" + secrets.token_urlsafe(18))
    return dict(saved=True, channels=phone.channels(), ntfy=os.getenv("ALERT_NTFY", "").strip())


# ---- live updates

def forward_alive():
    try:
        return time.time() - FORWARD_STATUS.stat().st_mtime < 1200
    except OSError:
        return False


async def ticker():
    """One loop reads MT5 and every open screen shares it, so devices add no load."""
    beat = 0
    while True:
        started = time.time()
        p, a, pos = await asyncio.gather(asyncio.to_thread(market.price), asyncio.to_thread(market.account), asyncio.to_thread(market.positions))
        _live.update(price=p, account=a, positions=pos or [], session=market.session_now(), connected=p is not None, at=int(time.time()), bot=bot.status(),
                     jobs=claude_link.counts(), ears=ears.on)
        beat += 1
        if beat % 5 == 1:
            _live["forward_alive"] = await asyncio.to_thread(forward_alive)
        activity.watch(_live["connected"], pos, _live["session"], _live["bot"])
        msg = dict(type="tick", **_live, pending=chores.pending())
        if beat % 5 == 0:
            due = await asyncio.to_thread(chores.due_reminders)
            if due:
                msg["reminders"] = due
                for r in due:
                    activity.log("you", "Reminder: " + r["text"])
                    ears.announce(f"Reminder: {r['text']}")
        await emit(msg)
        if beat % 30 == 0:
            asyncio.create_task(watch_trades(beat))
        await asyncio.sleep(max(0.1, 1.0 - (time.time() - started)))


async def watch_trades(beat):
    """A failure here must never stop the live feed, and must be visible."""
    try:
        await asyncio.to_thread(alerts.check)
        await asyncio.to_thread(alerts.setup_news)
        if beat % 300 == 0:
            await asyncio.to_thread(alerts.settle)
    except Exception as e:
        print("Trade watcher error:", repr(e))


@app.on_event("startup")
async def startup():
    global _loop
    _loop = asyncio.get_running_loop()
    asyncio.create_task(ticker())
    if config.EARS:
        ears.start(_loop)


async def _hello(ws):
    await ws.accept()
    try:
        first = await asyncio.wait_for(ws.receive_json(), 5)
    except Exception:
        await ws.close(4401)
        return False
    if not valid(str(first.get("token", ""))):
        await ws.close(4401)
        return False
    return True


@app.websocket("/ws")
async def live(ws: WebSocket):
    if not await _hello(ws):
        return
    _clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        _clients.discard(ws)


@app.websocket("/ws/voice")
async def talk(ws: WebSocket):
    if await _hello(ws):
        await voice.run(ws, remote_flag(ws))


app.include_router(phoneline.router)
app.mount("/", StaticFiles(directory=config.WEB, html=True), name="web")


def main():
    if not config.TOKEN:
        sys.exit("JARVIS_TOKEN is missing from jarvis/.env")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{config.PORT}/#t={config.TOKEN}")).start()
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning")


if __name__ == "__main__":
    main()
