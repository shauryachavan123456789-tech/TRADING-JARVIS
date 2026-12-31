/* Jarvis's presence: the animated core, his voice for typed replies, small sounds, and nudges before events. */
import { getJSON, on, store, toast } from "./core.js";

const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

/* settings the viewer can switch: Jarvis's spoken replies and the sounds */
export const prefs = {
  get voice() { return store.get("speak", true); },
  set voice(v) { store.set("speak", v); if (!v) speechSynthesis?.cancel(); },
};

/* small sounds, made on the spot so there are no files to load */
let ctx = null;
function audio() {
  try { ctx ||= new AudioContext(); if (ctx.state === "suspended") ctx.resume(); return ctx; } catch (e) { return null; }
}
export function sound(kind) {
  if (!prefs.voice) return;
  const a = audio();
  if (!a) return;
  const notes = { send: [[880, 0, 0.05]], reply: [[660, 0, 0.07], [990, 0.07, 0.1]], alert: [[784, 0, 0.12], [1047, 0.13, 0.12], [1319, 0.26, 0.2]], open: [[523, 0, 0.08], [784, 0.08, 0.14]] }[kind] || [];
  notes.forEach(([f, at, len]) => {
    const o = a.createOscillator(), g = a.createGain(), t = a.currentTime + at;
    o.type = "sine"; o.frequency.value = f;
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.08, t + 0.012); g.gain.exponentialRampToValueAtTime(0.0001, t + len);
    o.connect(g).connect(a.destination); o.start(t); o.stop(t + len + 0.02);
  });
}

/* his voice for typed replies and nudges: the browser's British voice */
let chosen = null;
function pickVoice() {
  const all = speechSynthesis?.getVoices() || [];
  const gb = all.filter((v) => /en[-_]GB/i.test(v.lang));
  chosen = gb.find((v) => /ryan|george|daniel|thomas|arthur|male/i.test(v.name)) || gb.find((v) => /online|natural/i.test(v.name)) || gb[0] || all.find((v) => /^en/i.test(v.lang)) || null;
}
if ("speechSynthesis" in window) { pickVoice(); speechSynthesis.onvoiceschanged = pickVoice; }
let pending = null, touched = false;
addEventListener("pointerdown", () => { touched = true; if (pending) { const p = pending; pending = null; say(p); } }, { capture: true });
addEventListener("keydown", () => { touched = true; }, { capture: true });
export function say(text) {
  if (!prefs.voice || !("speechSynthesis" in window) || !text) return;
  if (!touched) { pending = text; return; }              // browsers only let a page speak after a tap
  const clean = text.replace(/[*_#`>]/g, "").replace(/\bR\b/g, " R").slice(0, 600);
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(clean);
  if (chosen) u.voice = chosen;
  u.lang = chosen?.lang || "en-GB"; u.rate = 1.04; u.pitch = 0.92;
  u.onstart = () => core.speak(true); u.onend = u.onerror = () => core.speak(false);
  speechSynthesis.speak(u);
}

/* the core: rings that breathe when idle, spin up when he thinks and pulse when he speaks */
export const core = {
  canvases: new Set(), state: "off", talking: false, t: 0, energy: 0.15, raf: 0,
  attach(c) { this.canvases.add(c); new ResizeObserver(() => this.size(c)).observe(c); this.size(c); this.run(); },
  size(c) { const d = Math.min(devicePixelRatio || 1, 2); if (c.clientWidth) { c.width = c.clientWidth * d; c.height = c.clientHeight * d; this.paint(c); } },
  speak(on) { this.talking = on; this.run(); },
  set(state) { this.state = state; this.run(); },
  goal() { return this.talking || this.state === "speaking" ? 1 : this.state === "listening" ? 0.7 : this.state === "thinking" ? 0.55 : 0.15; },
  run() { if (!this.raf && !reduced) this.raf = requestAnimationFrame(() => this.frame()); if (reduced) this.canvases.forEach((c) => this.paint(c)); },
  frame() {
    this.raf = 0;
    [...this.canvases].forEach((c) => { if (!c.isConnected) this.canvases.delete(c); });
    if (!this.canvases.size) return;
    this.energy += (this.goal() - this.energy) * 0.06;
    this.t += 0.006 + this.energy * 0.03;
    this.canvases.forEach((c) => this.paint(c));
    if (!document.hidden) this.run();
    else document.addEventListener("visibilitychange", () => this.run(), { once: true });
  },
  paint(c) {
    if (!c.width) return;
    const g = c.getContext("2d"), W = c.width, H = c.height, R = Math.min(W, H) / 2, cx = W / 2, cy = H / 2, e = this.energy, t = this.t;
    const css = getComputedStyle(document.documentElement), ink = css.getPropertyValue("--accent").trim() || "#e8ae4c", line = css.getPropertyValue("--line-2").trim();
    g.clearRect(0, 0, W, H);
    const pulse = this.talking || this.state === "speaking" ? 0.5 + 0.5 * Math.sin(t * 9) * Math.sin(t * 3.7) : 0;
    const glow = g.createRadialGradient(cx, cy, R * 0.05, cx, cy, R * (0.55 + 0.12 * e + 0.08 * pulse));
    glow.addColorStop(0, ink); glow.addColorStop(0.35, ink + "55"); glow.addColorStop(1, ink + "00");
    g.globalAlpha = 0.35 + 0.45 * e; g.fillStyle = glow; g.beginPath(); g.arc(cx, cy, R, 0, Math.PI * 2); g.fill();
    g.globalAlpha = 1; g.lineCap = "round";
    const ring = (r, width, segs, gap, speed, alpha, color) => {
      g.strokeStyle = color; g.globalAlpha = alpha; g.lineWidth = width;
      const step = (Math.PI * 2) / segs;
      for (let i = 0; i < segs; i++) { const a = i * step + t * speed; g.beginPath(); g.arc(cx, cy, r, a, a + step * (1 - gap)); g.stroke(); }
    };
    ring(R * 0.92, R * 0.012, 72, 0.55, 0.15, 0.35, line);
    ring(R * 0.82, R * 0.03, 3, 0.18, 0.8 + e, 0.55 + 0.4 * e, ink);
    ring(R * 0.7, R * 0.014, 24, 0.4, -0.6 - e * 1.5, 0.6, ink);
    ring(R * 0.58, R * 0.05 * (1 + 0.6 * pulse), 6, 0.25, 0.35 + e * 2, 0.45 + 0.5 * e, ink);
    g.globalAlpha = 0.9; g.fillStyle = ink; g.beginPath(); g.arc(cx, cy, R * (0.2 + 0.05 * e + 0.06 * pulse), 0, Math.PI * 2); g.fill();
    g.globalAlpha = 1; g.fillStyle = css.getPropertyValue("--bg").trim() || "#101214"; g.beginPath(); g.arc(cx, cy, R * (0.1 + 0.03 * pulse), 0, Math.PI * 2); g.fill();
    g.globalAlpha = 1;
  },
};
on("voice", (v) => core.set(v.state));

/* the briefing and the nudges before each event */
export const briefing = { data: null, subs: [] };
export async function loadBrief() {
  try { briefing.data = await getJSON("/api/brief"); briefing.subs.forEach((fn) => fn(briefing.data)); } catch (e) {}
  return briefing.data;
}
export const onBrief = (fn) => { briefing.subs.push(fn); if (briefing.data) fn(briefing.data); };

const LEAD = { signal: 10, bot: 10, news: 15 };          // minutes of warning
function nudge() {
  const b = briefing.data;
  if (!b) return;
  const now = Date.now() / 1000, said = store.get("nudged", {});
  for (const e of b.events || []) {
    const left = (e.at - now) / 60, key = `${e.kind}:${e.at}`;
    if (left > 0 && left <= LEAD[e.kind] && !said[key]) {
      said[key] = 1;
      const mins = Math.max(1, Math.round(left));
      const text = e.kind === "news" ? `Heads up. ${e.label} is out in ${mins} minutes. Expect spikes and a wider spread.`
        : e.kind === "bot" ? `${e.label} in ${mins} minutes. I'll watch it.` : `${e.label} in ${mins} minutes. I'll tell you if anything triggers.`;
      sound("alert"); toast(text); say(text);
    }
  }
  const keep = {}; Object.keys(said).forEach((k) => { if (+k.split(":")[1] > now - 86400) keep[k] = 1; });
  store.set("nudged", keep);
}

/* once a day, the first time you open him, he greets you with the briefing */
export async function greetOnce() {
  const b = await loadBrief();
  if (!b) return;
  const today = new Date().toDateString();
  if (store.get("greeted", "") === today) return;
  store.set("greeted", today);
  sound("open");
  say([b.greeting, b.quip, ...b.lines].join(" "));
}

setInterval(() => { loadBrief().then(nudge); }, 60000);
setInterval(nudge, 15000);
