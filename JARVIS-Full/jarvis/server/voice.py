"""Real-time voice: the browser streams mic audio here, this server relays it to
Gemini Live and streams the spoken reply back. The API key never reaches the browser."""
import asyncio
import json

from fastapi import WebSocket, WebSocketDisconnect
from google.genai import types

import brain
import config

IN_RATE = "audio/pcm;rate=16000"


def live_config(remote, hands_free=False):
    speech = types.SpeechConfig(voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=config.VOICE)))
    return types.LiveConnectConfig(
        response_modalities=["AUDIO"], speech_config=speech, system_instruction=brain.system_prompt(voice=True),
        tools=[types.Tool(function_declarations=brain.declarations(remote, hands_free))],
        input_audio_transcription=types.AudioTranscriptionConfig(), output_audio_transcription=types.AudioTranscriptionConfig())


async def _from_browser(ws, session):
    while True:
        msg = await ws.receive()
        if msg["type"] == "websocket.disconnect":
            return
        if msg.get("bytes"):
            await session.send_realtime_input(audio=types.Blob(data=msg["bytes"], mime_type=IN_RATE))
        elif msg.get("text"):
            data = json.loads(msg["text"])
            if data.get("type") == "end":
                return


async def _from_gemini(ws, session, remote):
    while True:
        async for m in session.receive():
            if m.data:
                await ws.send_bytes(m.data)
            c = m.server_content
            if c:
                if c.interrupted:
                    await ws.send_json(dict(type="interrupted"))
                if c.input_transcription and c.input_transcription.text:
                    await ws.send_json(dict(type="you", text=c.input_transcription.text))
                if c.output_transcription and c.output_transcription.text:
                    await ws.send_json(dict(type="jarvis", text=c.output_transcription.text))
                if c.turn_complete:
                    await ws.send_json(dict(type="turn"))
            if m.tool_call:
                replies = []
                for f in m.tool_call.function_calls:
                    await ws.send_json(dict(type="tool", name=f.name, text=brain.words(f.name)))
                    result = await brain.dispatch(f.name, f.args, remote)
                    replies.append(types.FunctionResponse(id=f.id, name=f.name, response=dict(result=json.loads(json.dumps(result, default=str)))))
                await session.send_tool_response(function_responses=replies)


async def run(ws: WebSocket, remote: bool, opening=None):
    if not config.GEMINI_KEY:
        await ws.send_json(dict(type="error", text="Add your Gemini key in Settings to use voice."))
        return
    try:
        async with brain.client().aio.live.connect(model=config.LIVE_MODEL, config=live_config(remote)) as session:
            await ws.send_json(dict(type="ready"))
            if opening:
                await session.send_realtime_input(text=opening)
            tasks = [asyncio.create_task(_from_browser(ws, session)), asyncio.create_task(_from_gemini(ws, session, remote))]
            done, rest = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in rest:
                t.cancel()
            for t in done:
                t.result()
    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await ws.send_json(dict(type="error", text=brain.friendly(e)))
        except Exception:
            pass
