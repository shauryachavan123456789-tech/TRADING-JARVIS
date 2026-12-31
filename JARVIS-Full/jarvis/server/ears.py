"""Hands-free voice on the PC: say "Hey Jarvis" and talk, with no browser needed.

Wake-word detection runs entirely on this PC. Nothing leaves it until the wake
word is heard, and listening only runs while you have it switched on. While
Jarvis speaks the mic is ignored, so laptop speakers can't trigger it.
"""
import asyncio
import json
import queue
import threading
import time

import numpy as np
import sounddevice as sd
from google.genai import types

import brain
import chores
import config
import voice

IN_RATE, OUT_RATE, FRAME = 16000, 24000, 1280     # 80 ms of audio
THRESHOLD = 0.5
IDLE_SECONDS = 20


class Ears:
    def __init__(self, emit):
        self.emit, self.loop, self.thread = emit, None, None
        self.on, self.in_call, self.speaking_until = False, False, 0.0
        self.mic, self.notices, self.state, self.error = queue.Queue(maxsize=200), queue.Queue(), "off", None
        self.last_activity = 0.0

    def set_state(self, state):
        self.state = state
        self._send(dict(type="voice", state=state, source="pc"))

    def _send(self, msg):
        if self.loop:
            asyncio.run_coroutine_threadsafe(self.emit(msg), self.loop)

    def start(self, loop):
        self.loop = loop
        if self.on:
            return
        self.on, self.error = True, None
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()

    def stop(self):
        self.on = False
        self.set_state("off")

    def _listen(self):
        try:
            from openwakeword.model import Model
            wake = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
            name = next(iter(wake.models))
        except Exception as e:
            self.error = f"The wake word couldn't start: {str(e)[:120]}"
            self.on = False
            self.set_state("off")
            return
        frames = queue.Queue(maxsize=50)

        def on_audio(data, _n, _t, _s):
            try:
                frames.put_nowait(bytes(data))
            except queue.Full:
                pass

        try:
            with sd.RawInputStream(samplerate=IN_RATE, channels=1, dtype="int16", blocksize=FRAME, callback=on_audio):
                self.set_state("waiting")
                while self.on:
                    try:
                        chunk = frames.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    if self.in_call:
                        if time.time() > self.speaking_until:
                            try:
                                self.mic.put_nowait(chunk)
                            except queue.Full:
                                pass
                        continue
                    score = wake.predict(np.frombuffer(chunk, dtype=np.int16))[name]
                    if score >= THRESHOLD:
                        wake.reset()
                        self.begin()
        except Exception as e:
            self.error = f"The microphone couldn't start: {str(e)[:120]}"
            self.on = False
            self.set_state("off")

    def begin(self, opening=None):
        if self.in_call or not self.loop:
            return
        self.in_call = True
        asyncio.run_coroutine_threadsafe(self._call(opening), self.loop)

    def announce(self, text):
        """Speak up when a job finishes: in the current call, or by starting one."""
        if self.in_call:
            self.notices.put(text)
        elif config.GEMINI_KEY and self.on:
            self.begin(text)

    async def _feed(self, session):
        while True:
            try:
                chunk = self.mic.get_nowait()
            except queue.Empty:
                await asyncio.sleep(0.02)
                continue
            await session.send_realtime_input(audio=types.Blob(data=chunk, mime_type=voice.IN_RATE))

    async def _tell(self, session):
        while True:
            try:
                note = self.notices.get_nowait()
            except queue.Empty:
                await asyncio.sleep(0.5)
                continue
            await session.send_realtime_input(text=f"Tell me this briefly now: {note}")

    async def _idle(self):
        while time.time() - self.last_activity < IDLE_SECONDS or time.time() < self.speaking_until or chores.pending():
            await asyncio.sleep(0.5)

    async def _hear(self, session, player, ended):
        while True:
            async for m in session.receive():
                self.last_activity = time.time()
                if m.data:
                    player.write(m.data)
                    self.speaking_until = max(self.speaking_until, time.time()) + len(m.data) / 2 / OUT_RATE
                    if self.state != "speaking":
                        self.set_state("speaking")
                c = m.server_content
                if c:
                    if c.input_transcription and c.input_transcription.text:
                        self._send(dict(type="you", text=c.input_transcription.text))
                    if c.output_transcription and c.output_transcription.text:
                        self._send(dict(type="jarvis", text=c.output_transcription.text))
                    if c.turn_complete:
                        self._send(dict(type="turn"))
                        self.set_state("listening")
                if m.tool_call:
                    self.set_state("thinking")
                    replies = []
                    for f in m.tool_call.function_calls:
                        if f.name == "end_conversation":
                            ended.set()
                            replies.append(types.FunctionResponse(id=f.id, name=f.name, response=dict(result="ok")))
                            continue
                        self._send(dict(type="tool", name=f.name))
                        result = await brain.dispatch(f.name, f.args, False)
                        replies.append(types.FunctionResponse(id=f.id, name=f.name, response=dict(result=json.loads(json.dumps(result, default=str)))))
                    await session.send_tool_response(function_responses=replies)

    async def _call(self, opening):
        self.set_state("listening")
        self.last_activity = time.time()
        player = sd.RawOutputStream(samplerate=OUT_RATE, channels=1, dtype="int16", latency="low")
        ended = asyncio.Event()
        tasks = []
        try:
            player.start()
            async with brain.client().aio.live.connect(model=config.LIVE_MODEL, config=voice.live_config(False, hands_free=True)) as session:
                if opening:
                    await session.send_realtime_input(text=f"Tell me this briefly now: {opening}")
                else:
                    await session.send_realtime_input(text="I just said your wake word. Answer with one short word like Yes, then listen.")
                tasks = [asyncio.create_task(c) for c in (self._feed(session), self._tell(session), self._hear(session, player, ended), self._idle(), ended.wait())]
                done, _rest = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    if not t.cancelled():
                        t.result()
                while time.time() < self.speaking_until:
                    await asyncio.sleep(0.1)
        except Exception as e:
            self._send(dict(type="error", text=brain.friendly(e)))
        finally:
            for t in tasks:
                t.cancel()
            try:
                player.stop()
                player.close()
            except Exception:
                pass
            while not self.mic.empty():
                self.mic.get_nowait()
            self.in_call = False
            self.set_state("waiting" if self.on else "off")
