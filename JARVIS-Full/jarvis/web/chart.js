/* The candle chart, on TradingView's open-source Lightweight Charts engine: smooth zoom and pan, crosshair, price and time scales.
   Our own marks (signals with SL and TP, smart money zones, sessions, trades) are drawn on a layer above it, in step with every move. */
import { getJSON, h, num, session, signed, zoneOffset } from "./core.js";

export const FRAMES = [["M15", "15m", 900], ["H1", "1h", 3600], ["H4", "4h", 14400], ["D1", "1d", 86400]];
export const LEVELS = [["prev_high", "Previous high"], ["prev_low", "Previous low"], ["asia_high", "Asia high"], ["asia_low", "Asia low"], ["london_high", "London high"], ["london_low", "London low"]];
const seconds = (frame) => FRAMES.find((f) => f[0] === frame)[2];
/* daily candles open at the broker's midnight, so their date is read a few hours in */
const dayOf = (t, frame) => new Date((frame === "D1" ? t + 21600 : t) * 1000).toLocaleDateString([], { day: "numeric", month: "short", timeZone: frame === "D1" ? "UTC" : undefined });
const timeOf = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
const LW = () => window.LightweightCharts;
const SHORT = { prev_high: "PDH", prev_low: "PDL", asia_high: "Asia H", asia_low: "Asia L", london_high: "London H", london_low: "London L" };

export class CandleChart {
  constructor(frame, onFrame) {
    this.frame = frame; this.onFrame = onFrame;
    this.bars = []; this.ema = [];
    this.levels = null; this.smc = null; this.trades = []; this.signals = [];
    this.overlay = { ema: true, levels: true, trades: true, smc: false, signals: true };
    this.lines = [];
    this.host = h("div", { class: "c-host" });
    this.canvas = h("canvas", { class: "c-layer", "aria-hidden": "true" });
    this.readout = h("div", { class: "c-read" });
    this.note = h("p", { class: "c-note", hidden: true }, "Waiting for MT5. Open it to see live prices.");
    this.frameButtons = FRAMES.map(([f, label]) => h("button", { type: "button", "aria-pressed": f === frame, onclick: () => this.setFrame(f) }, label));
    const toggle = (key, label) => h("button", { type: "button", "aria-pressed": this.overlay[key], onclick: (e) => { this.overlay[key] = !this.overlay[key]; e.currentTarget.setAttribute("aria-pressed", this.overlay[key]); this.refreshLines(); this.draw(); } }, label);
    this.root = h("div", { class: "chart" },
      h("div", { class: "c-bar" }, h("div", { class: "c-group" }, this.frameButtons), h("div", { class: "c-group opt" }, toggle("signals", "Signals"), toggle("smc", "SMC"), toggle("ema", "EMA 50"), toggle("levels", "Levels"), toggle("trades", "Trades")), this.readout),
      h("div", { class: "c-plot" }, this.host, this.canvas, this.note));
    if (!LW()) { this.note.textContent = "The chart engine couldn't load. Check the internet connection and reload."; this.note.hidden = false; return; }
    this.build();
  }

  colors() {
    const s = getComputedStyle(document.documentElement), c = (n) => s.getPropertyValue(n).trim();
    return { bg: c("--panel"), ink: c("--ink"), muted: c("--muted"), faint: c("--faint"), grid: c("--grid"), line: c("--line"), up: c("--up"), down: c("--down"), accent: c("--accent"), ui: c("--ui") };
  }

  build() {
    const L = LW(), k = this.colors();
    this.lw = L.createChart(this.host, {
      autoSize: true,
      layout: { background: { type: "solid", color: k.bg }, textColor: k.muted, fontSize: 12, fontFamily: k.ui },
      grid: { vertLines: { color: k.grid }, horzLines: { color: k.grid } },
      crosshair: { mode: L.CrosshairMode.Normal, vertLine: { color: k.faint, labelBackgroundColor: k.ink }, horzLine: { color: k.faint, labelBackgroundColor: k.ink } },
      rightPriceScale: { borderColor: k.line, scaleMargins: { top: 0.12, bottom: 0.08 } },
      timeScale: { borderColor: k.line, timeVisible: true, secondsVisible: false, rightOffset: 8, barSpacing: 8, minBarSpacing: 2,
        tickMarkFormatter: (t, type) => (type < 3 ? dayOf(t, this.frame) : timeOf(t)) },
      localization: { timeFormatter: (t) => (this.frame === "D1" ? dayOf(t, "D1") : `${dayOf(t)} ${timeOf(t)}`), priceFormatter: (p) => num(p, 2) },
      handleScale: { axisPressedMouseMove: true, mouseWheel: true, pinch: true },
    });
    this.series = this.lw.addCandlestickSeries({ upColor: k.up, downColor: k.down, borderUpColor: k.up, borderDownColor: k.down, wickUpColor: k.up, wickDownColor: k.down, priceLineColor: k.ink, priceLineStyle: 2 });
    this.emaLine = this.lw.addLineSeries({ color: k.accent, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    this.lw.timeScale().subscribeVisibleLogicalRangeChange(() => this.draw());
    this.lw.subscribeCrosshairMove((p) => {
      const i = p && p.logical != null && p.point ? Math.round(p.logical) : null, inside = i != null && i >= 0 && i < this.bars.length;
      this.read(inside ? this.bars[i] : null);
      if ((inside ? i : null) !== this.hoverIdx) { this.hoverIdx = inside ? i : null; this.draw(); }
    });
    new ResizeObserver(() => this.draw()).observe(this.host);
    this.host.addEventListener("dblclick", () => { this.lw.timeScale().resetTimeScale(); this.lw.priceScale("right").applyOptions({ autoScale: true }); });
  }

  theme() {
    if (!this.lw) return;
    const k = this.colors();
    this.lw.applyOptions({ layout: { background: { type: "solid", color: k.bg }, textColor: k.muted }, grid: { vertLines: { color: k.grid }, horzLines: { color: k.grid } },
      rightPriceScale: { borderColor: k.line }, timeScale: { borderColor: k.line } });
    this.series.applyOptions({ upColor: k.up, downColor: k.down, borderUpColor: k.up, borderDownColor: k.down, wickUpColor: k.up, wickDownColor: k.down, priceLineColor: k.ink });
    this.emaLine.applyOptions({ color: k.accent });
  }

  setFrame(frame) {
    this.frame = frame; this.bars = [];
    this.frameButtons.forEach((b, i) => b.setAttribute("aria-pressed", FRAMES[i][0] === frame));
    if (this.onFrame) this.onFrame(frame);
    this.fresh = true;
    this.load();
  }

  async load() {
    if (!this.lw) return;
    const frame = this.frame;
    try {
      const bars = await getJSON("/api/candles?frame=" + frame);
      if (frame !== this.frame) return;
      this.note.hidden = !!(bars && bars.length);
      if (!bars || !bars.length) return;
      const first = !this.bars.length;
      this.bars = bars;
      this.calcEma();
      this.series.setData(bars.map(([time, open, high, low, close]) => ({ time, open, high, low, close })));
      this.emaLine.setData(this.overlay.ema ? bars.map((b, i) => ({ time: b[0], value: this.ema[i] })) : []);
      if (first || this.fresh) { this.lw.timeScale().scrollToRealTime(); this.fresh = false; }
      this.refreshLines();
      this.draw();
    } catch (e) {}
  }

  calcEma() {
    const k = 2 / 51;
    let v = null;
    this.ema = this.bars.map((b) => (v = v == null ? b[4] : b[4] * k + v * (1 - k)));
  }

  /* the live price moves the last candle, and starts the next one on time */
  last(price) {
    const b = this.bars.at(-1);
    if (!b || !price || !this.lw) return;
    const sec = seconds(this.frame), now = Date.now() / 1000;
    if (price === this.lastPrice && now < b[0] + sec) return;
    this.lastPrice = price;
    if (this.frame !== "D1" && now >= b[0] + sec) this.bars.push([b[0] + sec * Math.floor((now - b[0]) / sec), price, price, price, price]);
    else { b[4] = price; b[2] = Math.max(b[2], price); b[3] = Math.min(b[3], price); }
    const n = this.bars.length, c = this.bars[n - 1], k = 2 / 51;
    this.ema[n - 1] = c[4] * k + (this.ema[n - 2] ?? c[4]) * (1 - k);
    this.series.update({ time: c[0], open: c[1], high: c[2], low: c[3], close: c[4] });
    if (this.overlay.ema) this.emaLine.update({ time: c[0], value: this.ema[n - 1] });
    this.draw();
  }

  /* today's levels and your open trades, as price lines with labels on the price scale */
  refreshLines() {
    if (!this.series) return;
    this.lines.forEach((l) => this.series.removePriceLine(l));
    this.lines = [];
    const k = this.colors(), L = LW(), add = (price, color, title, style) => price && this.lines.push(this.series.createPriceLine({ price, color, lineWidth: 1, lineStyle: style, axisLabelVisible: true, title }));
    if (this.overlay.levels && this.levels) LEVELS.forEach(([key]) => add(this.levels[key], k.faint, SHORT[key], L.LineStyle.Dotted));
    const f = this.overlay.signals && this.bars.length > 1 ? this.focusTrade(this.groupTrades(this.bars)) : null;
    if (f && f.state === "open") {
      const name = f.codes.join(" ");
      add(f.entry, k.ink, (f.side === "buy" ? "BUY " : "SELL ") + name, L.LineStyle.Solid);
      add(f.stop, k.down, "SL", L.LineStyle.Dashed);
      add(f.target, k.up, "TP", L.LineStyle.Dashed);
    }
    (session.live.positions || []).filter((p) => p.symbol === "XAUUSD").forEach((p) => {
      add(p.entry, k.ink, `${p.side} ${p.lots} ${signed(p.profit)}`, L.LineStyle.Solid);
      add(p.stop, k.down, "Stop", L.LineStyle.Dashed);
      add(p.target, k.up, "Target", L.LineStyle.Dashed);
    });
    this.emaLine?.setData(this.overlay.ema ? this.bars.map((b, i) => ({ time: b[0], value: this.ema[i] })) : []);
  }

  read(bar) {
    if (!bar) return this.readout.replaceChildren();
    const [t, o, up, down, c] = bar, move = ((c - o) / o) * 100;
    const pair = (a, b) => h("span", null, a, " ", h("b", null, num(b, 1)));
    const sec = seconds(this.frame), here = this.overlay.signals ? this.signals.filter((s, _, all) => s.t >= t && s.t < t + sec && !all.some((o) => o.t === s.t && o.side === s.side && o.code === s.code + "+")) : [];
    this.readout.replaceChildren(h("span", { class: "c-when" }, this.frame === "D1" ? dayOf(t, "D1") : `${dayOf(t)} ${timeOf(t)}`), pair("O", o), pair("H", up), pair("L", down), pair("C", c),
      h("b", { class: c >= o ? "pos" : "neg" }, signed(move) + "%"),
      ...here.map((s) => h("b", { class: s.side === "buy" ? "pos" : "neg", title: s.name }, `${s.side === "buy" ? "BUY" : "SELL"} ${s.code} ${num(s.entry, 1)}, SL ${num(s.stop, 1)}${s.target ? ", TP " + num(s.target, 1) : ""}, ${s.state === "open" ? "running" : signed(s.r) + "R"}`)));
  }

  /* smart money marks: FVGs and order blocks as boxes, BOS and CHoCH as lines, liquidity as dotted lines */
  drawSmc(g, bars, X, Y, plot, col) {
    const f = this.smc.frame, count = bars.length, end = bars[count - 1][0] + seconds(this.frame), step = this.step;
    const at = (t) => { if (t < bars[0][0]) return -1; if (t >= end) return count; let lo = 0, hi = count - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; bars[m][0] <= t ? (lo = m) : (hi = m - 1); } return lo; };
    const up = col("--up"), down = col("--down"), ink = col("--muted");
    const tag = (text, x, y, color, align) => {
      g.font = `600 11px ${col("--ui")}`; g.textAlign = align || "left"; g.textBaseline = "middle"; g.lineWidth = 3; g.strokeStyle = col("--panel"); g.strokeText(text, x, y); g.lineWidth = 1; g.fillStyle = color; g.fillText(text, x, y);
    };
    const box = (r, color, label) => {
      const i = at(r.time); if (i < 0 || i >= count) return;
      const x = X(i) - step / 2, y1 = Y(r.top), y2 = Y(r.bottom);
      if (y1 == null || y2 == null || x > plot) return;
      g.globalAlpha = 0.12; g.fillStyle = color; g.fillRect(x, y1, plot - x, Math.max(1, y2 - y1));
      g.globalAlpha = 0.45; g.strokeStyle = color; g.strokeRect(Math.round(x) + 0.5, Math.round(y1) + 0.5, plot - x, Math.max(1, Math.round(y2 - y1)));
      g.globalAlpha = 1; tag(label, Math.max(4, x + 4), (y1 + y2) / 2, color);
    };
    [...f.fvg_above, ...f.fvg_below].forEach((r) => box(r, r.side === "bullish" ? up : down, "FVG"));
    [...f.ob_above, ...f.ob_below].forEach((r) => box(r, r.side === "bullish" ? up : down, r.kind === "breaker" ? "Breaker" : "OB"));
    f.breaks.forEach((b) => {
      const a = at(b.swing_time), z = at(b.time); if (z < 0 || z >= count) return;
      const y = Y(b.level); if (y == null) return;
      const x1 = a < 0 ? 0 : X(a), x2 = X(z), yy = Math.round(y) + 0.5, color = b.side === "bullish" ? up : down;
      g.strokeStyle = color; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(x1, yy); g.lineTo(x2, yy); g.stroke(); g.setLineDash([]);
      tag(b.kind, (x1 + x2) / 2, yy + (b.side === "bullish" ? -8 : 9), color, "center");
    });
    [...f.liquidity_above, ...f.liquidity_below].forEach((p) => {
      const i = at(p.time), y = Y(p.level); if (i >= count || y == null) return;
      const x = i < 0 ? 0 : X(i), yy = Math.round(y) + 0.5;
      g.strokeStyle = ink; g.setLineDash([1, 3]); g.beginPath(); g.moveTo(x, yy); g.lineTo(plot, yy); g.stroke(); g.setLineDash([]);
      tag(p.kind === "equal highs" ? "EQH" : p.kind === "equal lows" ? "EQL" : p.side === "buy-side" ? "BSL" : "SSL", plot - 6, yy + (p.side === "buy-side" ? -8 : 8), ink, "right");
    });
    f.recent_sweeps.forEach((w) => { const i = at(w.time), y = Y(w.level); if (i < 0 || i >= count || y == null) return; tag("Sweep", X(i), y + (w.side === "buy-side" ? -10 : 11), col("--accent"), "center"); });
  }

  /* the busiest hours and the start of each gold day, shaded lightly on intraday charts */
  drawSessions(g, bars, X, tall, col, from, to) {
    if (this.frame !== "M15" && this.frame !== "H1") return;
    const ny = zoneOffset("America/New_York"), step = this.step;
    g.fillStyle = col("--ink"); g.globalAlpha = 0.025;
    for (let i = Math.max(0, from); i <= Math.min(bars.length - 1, to); i++) {
      const m = ((bars[i][0] + ny) % 86400) / 60;
      if ((m >= 120 && m < 300) || (m >= 420 && m < 600)) g.fillRect(X(i) - step / 2, 0, step + 0.5, tall);
    }
    g.globalAlpha = 0.6; g.strokeStyle = col("--line-2");
    for (let i = Math.max(0, from); i <= Math.min(bars.length - 1, to); i++) {
      if (((bars[i][0] + ny) % 86400) / 60 !== 1080) continue;
      const x = Math.round(X(i) - step / 2) + 0.5; g.setLineDash([2, 4]); g.beginPath(); g.moveTo(x, 0); g.lineTo(x, tall); g.stroke(); g.setLineDash([]);
    }
    g.globalAlpha = 1;
  }

  /* closed trades on your account: solid where they opened, hollow where they closed */
  drawTrades(g, bars, X, Y, col) {
    const count = bars.length, end = bars[count - 1][0] + seconds(this.frame);
    const at = (t) => { if (!t || t < bars[0][0] || t >= end) return -1; let lo = 0, hi = count - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; bars[m][0] <= t ? (lo = m) : (hi = m - 1); } return lo; };
    const place = (t, value, pointUp, solid) => {
      const i = at(t), y0 = Y(value); if (i < 0 || y0 == null) return;
      const x = X(i), y = y0 + (pointUp ? 6 : -6), tip = pointUp ? -6 : 6;
      g.beginPath(); g.moveTo(x, y + tip); g.lineTo(x - 5, y); g.lineTo(x + 5, y); g.closePath();
      g.strokeStyle = g.fillStyle = col("--ink"); solid ? g.fill() : g.stroke();
    };
    this.trades.forEach((t) => { const buy = t.side === "Buy"; place(t.opened, t.entry, buy, true); place(t.closed, t.exit, !buy, false); });
  }

  draw() {
    if (this.raf || !this.lw) return;
    this.raf = requestAnimationFrame(() => { this.raf = 0; if (!document.hidden) this.paint(); });
  }

  paint() {
    const cv = this.canvas, ts = this.lw.timeScale(), bars = this.bars;
    if (!cv.isConnected || bars.length < 2) return;
    const focus = this.overlay.signals ? this.focusTrade(this.groupTrades(bars)) : null;
    const key = [this.signals, this.levels, (session.live.positions || []).length, focus && focus.id, focus && focus.state];
    if (!this.seen || key.some((v, i) => v !== this.seen[i])) { this.seen = key; this.refreshLines(); }
    const W = ts.width(), H = Math.max(0, this.host.clientHeight - ts.height());
    if (!W || !H) return;
    const dpr = Math.max(1, Math.min(devicePixelRatio || 1, 3));
    cv.style.width = W + "px"; cv.style.height = H + "px";
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
    const g = cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
    const style = getComputedStyle(document.documentElement), memo = {}, col = (n) => (memo[n] ??= style.getPropertyValue(n).trim());
    const X = (i) => ts.logicalToCoordinate(i) ?? -9999, Y = (v) => (v == null ? null : this.series.priceToCoordinate(v));
    this.step = Math.max(1, X(1) - X(0));
    const range = ts.getVisibleLogicalRange() || { from: 0, to: bars.length };
    const yAt = (v) => { const y = Y(v); return y == null ? -9999 : y; };
    g.save(); g.beginPath(); g.rect(0, 0, W, H); g.clip();
    this.drawSessions(g, bars, X, H, col, Math.floor(range.from), Math.ceil(range.to));
    if (this.overlay.smc && this.smc && this.smc.frame && this.smc.frame.frame === this.frame) this.drawSmc(g, bars, X, Y, W, col);
    if (this.overlay.trades) this.drawTrades(g, bars, X, Y, col);
    this.latest = null; this.afterClip = null;
    if (this.overlay.signals && this.signals.length) this.drawSignals(g, bars, X, yAt, W, H, col);
    g.restore();
    if (this.overlay.signals) this.drawBanner(g, col, W);
  }

  /* raw signals as trades: one per strategy, side and day (the bot's three entry times are one idea; EA and EA+ on one entry are one trade) */
  groupTrades(bars) {
    const count = bars.length, end = bars[count - 1][0] + seconds(this.frame);
    const at = (t) => { if (t < bars[0][0] || t >= end) return -1; let lo = 0, hi = count - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; bars[m][0] <= t ? (lo = m) : (hi = m - 1); } return lo; };
    const day = (t) => Math.floor((t + 3600) / 86400), trades = new Map();
    [...this.signals].sort((a, b) => a.t - b.t).forEach((s) => {
      const i = at(s.t);
      if (i < 0) return;
      const key = `${s.code.replace(/\+$/, "")}|${s.side}|${day(s.t)}`, have = trades.get(key);
      if (!have) { trades.set(key, { ...s, i, codes: [s.code], tested: s.tier === "passed" }); return; }
      if (!have.codes.includes(s.code)) have.codes.push(s.code);
      have.tested ||= s.tier === "passed";
      if (s.state === "open" && have.state !== "open") Object.assign(have, { ...s, i, codes: have.codes, tested: have.tested });
    });
    return [...trades.values()].map((s) => {
      const j = s.state === "open" ? count - 1 : at(s.exit_t);
      return { ...s, j: j < 0 ? (s.exit_t >= end ? count - 1 : s.i) : j, id: `${s.code}|${s.t}|${s.side}`, codes: [...new Set(s.codes)].filter((c, _, a) => !a.includes(c + "+")) };
    });
  }

  /* the one trade shown in full: the one under the mouse, else the newest still running, else the newest */
  focusTrade(list) {
    const h = this.hoverIdx;
    if (h != null) { const hit = [...list].reverse().find((s) => h >= s.i && h <= s.j); if (hit) return hit; }
    return [...list].reverse().find((s) => s.state === "open") || list.at(-1) || null;
  }

  /* strategy signals, kept calm: one BUY or SELL tag per strategy per day, and a small dot where each trade ended (green won, red lost).
     Only one trade is drawn in full, with its entry line, a green box to TP and a red box to SL: the one under the mouse,
     else the newest still running, else the newest. Solid tag = tested, outlined = only promising. */
  drawSignals(g, bars, X, Y, plot, tall, col) {
    const count = bars.length, sec = seconds(this.frame), end = bars[count - 1][0] + sec, step = this.step;
    const at = (t) => { if (t < bars[0][0] || t >= end) return -1; let lo = 0, hi = count - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; bars[m][0] <= t ? (lo = m) : (hi = m - 1); } return lo; };
    const up = col("--up"), down = col("--down"), panel = col("--panel"), ink = col("--ink");
    const list = this.groupTrades(bars), focus = this.focusTrade(list), shown = new Set(focus ? [focus] : []);
    const box = (x1, x2, a, b, color, alpha) => { const y1 = Y(Math.max(a, b)), y2 = Y(Math.min(a, b)); g.globalAlpha = alpha; g.fillStyle = color; g.fillRect(x1, y1, Math.max(2, x2 - x1), Math.max(1, y2 - y1)); g.globalAlpha = 1; };
    g.textBaseline = "middle";
    /* small exit dots for every closed trade */
    list.forEach((s) => {
      if (s.state === "open" || !s.exit_t) return;
      const j = at(s.exit_t); if (j < 0) return;
      g.fillStyle = s.r > 0 ? up : down; g.globalAlpha = 0.9; g.beginPath(); g.arc(X(j), Y(s.exit), 3, 0, Math.PI * 2); g.fill(); g.globalAlpha = 1;
    });
    /* the full trade for the few that matter right now */
    shown.forEach((s) => {
      const open = s.state === "open", j = open ? -1 : at(s.exit_t);
      const x1 = X(s.i) - step / 2, x2 = open || j < 0 ? (open || s.exit_t >= end ? plot : X(s.i) + step / 2) : X(j) + step / 2;
      if (s.target) box(x1, x2, s.entry, s.target, up, 0.16);
      box(x1, x2, s.entry, s.stop, down, 0.16);
      g.strokeStyle = ink; g.globalAlpha = 0.85; g.lineWidth = 1.25;
      const ye = Math.round(Y(s.entry)) + 0.5; g.beginPath(); g.moveTo(x1, ye); g.lineTo(x2, ye); g.stroke(); g.globalAlpha = 1; g.lineWidth = 1;
      if (!open && j >= 0) {
        g.font = `700 11px ${col("--ui")}`; g.textAlign = "left";
        const txt = (s.r > 0 ? "+" : "") + s.r.toFixed(1) + "R", ty = Y(s.exit) + (s.side === "buy" === s.r > 0 ? -11 : 11);
        g.lineWidth = 3; g.strokeStyle = col("--bg"); g.strokeText(txt, X(j) + 6, ty); g.fillStyle = s.r > 0 ? up : down; g.fillText(txt, X(j) + 6, ty); g.lineWidth = 1;
      }
    });
    /* the tags: a label only where there's room, otherwise just the arrow */
    g.font = `800 11px ${col("--ui")}`;
    const taken = [];
    const order = [...list].sort((a, b) => (shown.has(b) ? 1 : 0) - (shown.has(a) ? 1 : 0));      // the trades that matter claim space first
    order.forEach((s) => {
      const buy = s.side === "buy", color = buy ? up : down, x = X(s.i), y = buy ? Y(bars[s.i][3]) + 20 : Y(bars[s.i][2]) - 20;
      const text = `${buy ? "BUY" : "SELL"} ${s.codes.join(" ")}`, w = g.measureText(text).width + 12, hgt = 18;
      const tip = buy ? y - hgt / 2 - 1 : y + hgt / 2 + 1;
      g.fillStyle = color; g.beginPath(); g.moveTo(x, buy ? tip - 6 : tip + 6); g.lineTo(x - 5, tip); g.lineTo(x + 5, tip); g.closePath(); g.fill();
      if (taken.some((r) => Math.abs(r.x - x) < (r.w + w) / 2 + 4 && Math.abs(r.y - y) < hgt + 4)) return;          // no room: the arrow alone says it
      taken.push({ x, y, w });
      g.beginPath(); g.roundRect ? g.roundRect(x - w / 2, y - hgt / 2, w, hgt, 4) : g.rect(x - w / 2, y - hgt / 2, w, hgt);
      if (s.tested) { g.fillStyle = color; g.fill(); g.fillStyle = panel; } else { g.fillStyle = panel; g.fill(); g.strokeStyle = color; g.lineWidth = 1.5; g.stroke(); g.lineWidth = 1; g.fillStyle = color; }
      g.textAlign = "center"; g.fillText(text, x, y + 0.5);
    });
    this.latest = focus;
    g.lineWidth = 1; g.globalAlpha = 1; g.font = `12px ${col("--num")}`; g.textAlign = "left";
  }

  /* the latest signal on screen, spelled out in the top corner */
  drawBanner(g, col, width) {
    const s = this.latest;
    if (!s) return;
    const buy = s.side === "buy", color = col(buy ? "--up" : "--down");
    const when = new Date((s.t + seconds("M15")) * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
    const state = s.state === "open" ? "running now" : (s.r > 0 ? "won " : "lost ") + (s.r > 0 ? "+" : "") + s.r.toFixed(1) + "R";
    const parts = [[`${buy ? "BUY" : "SELL"} ${s.codes.join(" ")}`, color, `800 12px ${col("--ui")}`], [`Entry ${num(s.entry, 1)}`, col("--ink"), `600 12px ${col("--ui")}`],
      [`SL ${num(s.stop, 1)}`, col("--down"), `600 12px ${col("--ui")}`], [s.target ? `TP ${num(s.target, 1)}` : "No fixed TP: exits at its set time", col("--up"), `600 12px ${col("--ui")}`],
      [`${when} · ${state}${s.tested ? "" : " · promising, not proven"}`, col("--muted"), `12px ${col("--ui")}`]];
    /* lay the parts out in rows that fit the chart's width, so nothing runs off a phone screen */
    const room = Math.max(120, (width || 9999) - 26), rows = [[]];
    let line = 0, widest = 0;
    parts.forEach((p) => {
      g.font = p[2];
      const w = g.measureText(p[0]).width;
      if (rows.at(-1).length && line + w > room) { rows.push([]); line = 0; }
      rows.at(-1).push([...p, w]); line += w + 14; widest = Math.max(widest, line);
    });
    const boxW = Math.min(widest + 6, room + 10), boxH = 12 + rows.length * 18;
    g.globalAlpha = 0.94; g.fillStyle = col("--panel"); g.beginPath(); g.roundRect ? g.roundRect(8, 8, boxW, boxH, 8) : g.rect(8, 8, boxW, boxH); g.fill(); g.globalAlpha = 1;
    g.strokeStyle = color; g.lineWidth = 1.5; g.stroke(); g.lineWidth = 1;
    g.textAlign = "left"; g.textBaseline = "middle";
    rows.forEach((row, k) => {
      let x = 18;
      row.forEach(([t, c, f, w]) => { g.font = f; g.fillStyle = c; g.fillText(t, x, 23 + k * 18); x += w + 14; });
    });
    g.font = `12px ${col("--num")}`;
  }

}
