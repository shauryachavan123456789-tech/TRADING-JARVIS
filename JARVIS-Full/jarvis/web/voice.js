/* Talking to Jarvis: the voice line, and live audio through the browser. */
import { fire, on, post, session, toast } from "./core.js";

/* a single line, flat when idle, that moves with listening and speech */
export const wave = {
  level: 0.02, target: 0.02, speed: 0.4, t: 0, mic: null, out: null, buf: new Uint8Array(256), raf: 0, state: "off", canvas: null,
  attach(c) { this.canvas = c; new ResizeObserver(() => this.size()).observe(c); },
  size() {
    const c = this.canvas, d = Math.min(devicePixelRatio || 1, 2);
    if (c && c.clientWidth) { c.width = c.clientWidth * d; c.height = c.clientHeight * d; this.paint(); }
  },
  set(state) {
    const m = { off: [0.02, 0.3], ready: [0.03, 0.4], listening: [0.2, 1], thinking: [0.12, 0.5], speaking: [0.4, 1.5] }[state] || [0.02, 0.3];
    this.target = m[0]; this.speed = m[1]; this.state = state;
    this.run();
  },
  run() {
    if (this.raf) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return this.paint();
    this.raf = requestAnimationFrame(() => this.frame());
  },
  frame() {
    this.raf = 0;
    let heard = 0;
    const a = this.state === "speaking" ? this.out : this.mic;
    if (a) { a.getByteTimeDomainData(this.buf); let s = 0; for (const v of this.buf) s += Math.abs(v - 128); heard = Math.min(1, s / this.buf.length / 30); }
    const goal = a ? Math.max(this.target * 0.5, heard * 0.9) : this.target;
    this.level += (goal - this.level) * 0.14;
    this.t += 0.03 * this.speed;
    this.paint();
    if (this.state !== "off" && this.state !== "ready") this.run();
    else if (Math.abs(this.level - this.target) > 0.004) this.run();
  },
  paint() {
    const c = this.canvas;
    if (!c || !c.isConnected || !c.width) return;
    const g = c.getContext("2d"), W = c.width, H = c.height, live = !["off", "ready"].includes(this.state);
    g.clearRect(0, 0, W, H);
    const ink = getComputedStyle(document.documentElement).getPropertyValue(live ? "--accent" : "--line-2").trim();
    const line = (amp, freq, shift, alpha, width) => {
      g.beginPath();
      for (let x = 0; x <= W; x += 3) {
        const p = x / W, env = Math.sin(Math.PI * p) ** 2, y = H / 2 + Math.sin(p * freq + this.t * 5 + shift) * amp * env * H * 0.9;
        x ? g.lineTo(x, y) : g.moveTo(x, y);
      }
      g.globalAlpha = alpha; g.strokeStyle = ink; g.lineWidth = width * (devicePixelRatio > 1 ? 2 : 1); g.lineCap = "round"; g.stroke();
    };
    line(this.level * 0.7, 7, 1.1, 0.3, 1);
    line(this.level, 4.5, 0, 1, 1.5);
    g.globalAlpha = 1;
  },
};

const WORDS = { waiting: 'Say "Hey Jarvis"', listening: "Listening", thinking: "Working", speaking: "Speaking", off: "Jarvis" };
export const idleState = () => (session.setup.ears ? "waiting" : "off");
export function showVoice(state, text) {
  wave.set(state === "waiting" ? "ready" : state);
  fire("voice", { state, text: text || WORDS[state] || "", live: ["listening", "thinking", "speaking"].includes(state) });
}

function voiceEvent(m) {
  if (m.type === "voice") showVoice(m.state === "off" ? idleState() : m.state);
  if (m.type === "tool") showVoice("thinking", m.text);
  fire("voice-line", m);
}
on("server-voice", voiceEvent);

/* talking through the browser, used on a phone or when Hey Jarvis is off */
export const voice = {
  ws: null, ctx: null, stream: null, node: null, next: 0, sources: [],
  async start() {
    if (!navigator.mediaDevices) return toast("Phones need a private secure link for voice. Typing works here.");
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      this.ctx = new AudioContext({ latencyHint: "interactive" });
      await this.ctx.audioWorklet.addModule("mic-worklet.js");
    } catch (e) { toast("Microphone access was blocked."); this.stop(); return; }
    showVoice("thinking", "Connecting");
    this.out = this.ctx.createAnalyser(); this.out.fftSize = 512; this.out.connect(this.ctx.destination);
    const ws = (this.ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/voice`));
    ws.binaryType = "arraybuffer";
    ws.onopen = () => ws.send(JSON.stringify({ token: session.token }));
    ws.onclose = () => this.stop();
    ws.onmessage = (e) => (typeof e.data === "string" ? this.event(JSON.parse(e.data)) : this.play(e.data));
  },
  event(m) {
    if (m.type === "ready") {
      const src = this.ctx.createMediaStreamSource(this.stream);
      wave.mic = this.ctx.createAnalyser(); wave.mic.fftSize = 512; src.connect(wave.mic);
      wave.out = this.out;
      this.node = new AudioWorkletNode(this.ctx, "mic");
      this.node.port.onmessage = (e) => this.ws?.readyState === 1 && this.ws.send(e.data);
      src.connect(this.node);
      showVoice("listening");
    }
    if (m.type === "error") { toast(m.text, "bad"); this.stop(); }
    if (m.type === "interrupted") this.silence();
    if (m.type === "turn") showVoice("listening");
    if (m.type === "jarvis") showVoice("speaking");
    voiceEvent(m);
  },
  play(data) {
    const pcm = new Int16Array(data), buf = this.ctx.createBuffer(1, pcm.length, 24000), ch = buf.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
    const src = this.ctx.createBufferSource();
    src.buffer = buf; src.connect(this.out);
    this.next = Math.max(this.next, this.ctx.currentTime + 0.02);
    src.start(this.next);
    this.next += buf.duration;
    this.sources.push(src);
    src.onended = () => (this.sources = this.sources.filter((x) => x !== src));
  },
  silence() { this.sources.forEach((s) => { try { s.stop(); } catch (e) {} }); this.sources = []; this.next = 0; },
  stop() {
    this.silence();
    this.stream?.getTracks().forEach((t) => t.stop());
    try { this.ws?.close(); } catch (e) {}
    this.ctx?.close().catch(() => {});
    this.ws = this.ctx = this.stream = this.node = wave.mic = wave.out = null;
    showVoice(idleState());
  },
};

export async function toggleTalk() {
  if (voice.ws) return voice.stop();
  if (!session.setup.gemini) { fire("open-settings"); return toast("Add your Gemini key first."); }
  if (!session.setup.remote && session.setup.ears) {
    try { const r = await post("/api/talk"); if (r.pc) return; } catch (e) {}
  }
  voice.start();
}
