/* Every panel on the desk. Each one looks after itself: the shell only places them. */
import { fire, getJSON, h, hhmm, icon, localFrom, money, num, on, post, session, shared, shortWhen, signed, signedMoney, toast, tone, when, whole, zoneNow, clock } from "./core.js";
import { CandleChart, FRAMES, LEVELS } from "./chart.js";
import { idleState, showVoice, toggleTalk, wave } from "./voice.js";
import { core, loadBrief, onBrief, prefs, say, sound } from "./hud.js";

const row = (a, b, cls) => h("div", { class: "row" }, h("span", null, a), h("b", { class: cls || "" }, b));
const sec = (title, ...kids) => h("section", { class: "sec" }, title ? h("h3", null, title) : null, ...kids);
const empty = (text) => h("p", { class: "empty" }, text);
const tiles = (...items) => h("div", { class: "tiles" }, items.map(([a, b, cls]) => h("div", null, h("span", null, a), h("b", { class: cls || "" }, b))));
const table = (heads, rows, opts) => h("table", { class: "t" },
  h("thead", null, h("tr", null, heads.map((c, i) => h("th", { scope: "col", class: (opts || {})[i] || "" }, c)))),
  h("tbody", null, rows.map((r) => h("tr", null, r.map((c, i) => (c && c.v !== undefined ? h("td", { class: `${c.cls || ""} ${(opts || {})[i] || ""}` }, c.v) : h("td", { class: (opts || {})[i] || "" }, c)))))));
function seg(items, value, change) {
  const box = h("div", { class: "seg", role: "tablist" });
  const paint = () => box.replaceChildren(...items.map(([k, label]) => h("button", { type: "button", "aria-selected": k === value, onclick: () => { value = k; paint(); change(k); } }, label)));
  paint();
  return box;
}

/* Jarvis ------------------------------------------------------------------ */
function talkPanel() {
  const hints = ["Give me a trade plan", "What's gold doing?", "What's coming up today?", "What will my bot do today?"];
  const thread = h("div", { class: "thread", "aria-live": "polite" });
  const status = h("span", { class: "t-state" }, "Jarvis");
  const canvas = h("canvas", { class: "wave", "aria-hidden": "true" });
  const input = h("input", { type: "text", autocomplete: "off", placeholder: "Message Jarvis", "aria-label": "Message Jarvis" });
  const key = h("button", { class: "t-key", type: "button", "aria-label": "Talk to Jarvis", onclick: toggleTalk }, icon("mic"));
  const now = h("div", { class: "now" });
  const blank = h("div", { class: "blank" }, now, h("div", { class: "hints" }, hints.map((t) => h("button", { type: "button", onclick: () => ask(t) }, t))));
  const form = h("form", { class: "t-form", onsubmit: (e) => { e.preventDefault(); const v = input.value.trim(); if (v) { input.value = ""; ask(v); } } }, input, key);
  const speaker = h("button", { class: "t-voice", type: "button", "aria-pressed": prefs.voice ? "true" : "false", "data-tip": "Jarvis speaks his replies and plays sounds", onclick: () => { prefs.voice = !prefs.voice; speaker.setAttribute("aria-pressed", prefs.voice ? "true" : "false"); speaker.textContent = prefs.voice ? "Voice on" : "Voice off"; if (prefs.voice) sound("open"); } }, prefs.voice ? "Voice on" : "Voice off");
  const root = h("div", { class: "talk" }, h("div", { class: "t-head" }, status, canvas, speaker), thread, form);
  thread.append(blank);
  wave.attach(canvas);
  let busy = 0, you = null, him = null;

  const line = (who, text) => {
    blank.remove();
    const el = h("div", { class: "msg " + who }, text || "");
    thread.append(el);
    thread.scrollTop = thread.scrollHeight;
    return el;
  };
  async function ask(text) {
    sound("send");
    line("you", text);
    const answer = line("jarvis", "");
    let note = line("tool", busy ? "Waiting its turn" : "Working on it");
    thread.append(answer);
    busy += 1;
    showVoice("thinking");
    try {
      const r = await fetchChat(text), read = r.body.getReader(), dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await read.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const parts = buf.split("\n\n");
        buf = parts.pop();
        for (const p of parts) {
          const e = JSON.parse(p.replace(/^data: /, ""));
          if (e.type === "text") { note?.remove(); note = null; answer.textContent += e.text; }
          if (e.type === "tool") { note?.remove(); note = line("tool", e.text || "Working on it"); thread.append(answer); }
        }
        thread.scrollTop = thread.scrollHeight;
      }
    } catch (e) { answer.textContent = "I can't reach the server just now."; }
    note?.remove();
    if (!answer.textContent) answer.remove();
    else { sound("reply"); say(answer.textContent); }
    busy -= 1;
    if (!busy) showVoice(idleState());
  }
  const fetchChat = (text) => fetch("/api/chat", { method: "POST", body: JSON.stringify({ text }), headers: { Authorization: "Bearer " + session.token, "Content-Type": "application/json" } });

  on("voice", (v) => { status.textContent = v.text; status.classList.toggle("live", v.live); key.classList.toggle("live", v.live); });
  on("voice-line", (m) => {
    if (m.type === "turn") you = him = null;
    if (m.type === "you") { (you ||= line("you", "")).textContent += m.text; him = null; }
    if (m.type === "jarvis") { you = null; (him ||= line("jarvis", "")).textContent += m.text; thread.scrollTop = thread.scrollHeight; }
  });
  /* what's going on, at a glance, until the conversation starts */
  let nextReminder = null;
  const loadLists = async () => { try { const l = await getJSON("/api/lists"); nextReminder = l.reminders.sort((a, b) => a.due - b.due)[0] || null; } catch (e) {} };
  function paintNow(m) {
    if (!blank.isConnected) return;
    const j = m.jobs || {}, pos = m.positions || [], [word] = botState(m.bot), total = pos.reduce((a, p) => a + p.profit, 0);
    const item = (name, value, panelId, cls) => h("button", { type: "button", onclick: () => fire("open", panelId) }, h("span", null, name), h("b", { class: cls || "" }, value));
    now.replaceChildren(h("p", null, "Right now"), item("Bot", word, "bot"), item("Trades", pos.length ? `${pos.length} open, ${signedMoney(total)}` : "None open", "trades", pos.length ? tone(total) : ""),
      item("Claude", j.running || j.queued ? `${j.running} working${j.queued ? `, ${j.queued} waiting` : ""}` : "Idle", "work"), item("Next reminder", nextReminder ? when(nextReminder.due) : "None set", "lists"));
  }
  return { root, ask, focus: () => input.focus(), show: () => { wave.size(); loadLists(); }, refresh: loadLists, tick: paintNow };
}

/* home ------------------------------------------------------------------ */
function homePanel() {
  const price = h("div", { class: "home-price" }, "–"), move = h("p", { class: "home-move" }), view = h("p", { class: "home-view" }), tiles = h("div", { class: "home-tiles" });
  const orb = h("canvas", { class: "orb", "aria-hidden": "true" });
  const hello = h("h2", { class: "hello" }, "Jarvis"), quip = h("p", { class: "quip" }), lines = h("div", { class: "brief" }), coming = h("ol", { class: "coming" });
  const hero = h("div", { class: "hero" }, h("button", { class: "orb-btn", type: "button", "aria-label": "Talk to Jarvis", onclick: () => fire("call") }, orb), hello, quip, lines,
    h("div", { class: "hero-keys" }, h("button", { class: "key solid", type: "button", onclick: () => fire("call") }, icon("mic"), "Talk"), h("button", { class: "key", type: "button", onclick: () => fire("ask", "Give me a trade plan for gold") }, "Trade plan"), h("button", { class: "key", type: "button", onclick: () => fire("ask", "Give me a full analysis of gold") }, "Full analysis")));
  const desk = h("div", { class: "home-side" }, h("p", { class: "home-label" }, "Gold, XAUUSD"), price, move, view, h("h3", { class: "coming-h" }, "Coming up today"), coming, tiles);
  const root = h("div", { class: "home" }, hero, desk);
  core.attach(orb);
  const tile = (name, value, id, cls) => h("button", { type: "button", onclick: () => fire("open", id) }, h("span", null, name), h("b", { class: cls || "" }, value));
  const left = (at) => { const s = Math.max(0, at - Date.now() / 1000), m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : m >= 1 ? `${m} min` : "now"; };
  let events = [];
  const paintComing = () => {
    const now = Date.now() / 1000, list = events.filter((e) => e.at > now - 60);
    coming.replaceChildren(...(list.length ? list.map((e) => h("li", { class: "ev-" + e.kind }, h("i", null), h("span", null, e.label), h("b", null, left(e.at)), h("small", null, clock(e.at))))
      : [h("li", { class: "ev-none" }, h("span", null, "Nothing else scheduled today."))]));
  };
  onBrief((b) => {
    hello.textContent = b.greeting; quip.textContent = b.quip;
    lines.replaceChildren(...b.lines.filter((l) => !l.startsWith("Next:")).map((l) => h("p", null, l)));
    events = b.events || []; paintComing();
  });
  let key = "";
  function tick(m) {
    const p = m.price, a = m.account, pos = m.positions || [], j = m.jobs || {}, [word] = botState(m.bot), total = pos.reduce((x, t) => x + t.profit, 0);
    if (p) { price.textContent = num(p.bid, 2); move.textContent = `${signed(p.change, 1)} (${signed(p.day_open ? (p.change / p.day_open) * 100 : 0)}%) today`; move.className = "home-move " + tone(p.change); }
    if (events.length) paintComing();
    const next = JSON.stringify([word, pos.length, total, j, a && a.equity]);
    if (next === key) return;
    key = next;
    tiles.replaceChildren(tile("Bot", word, "bot"), tile("Open trades", pos.length ? `${pos.length}, ${signedMoney(total)}` : "None", "trades", pos.length ? tone(total) : ""), tile("Equity", a ? money(a.equity, a.currency) : "–", "bot"), tile("Claude", j.running ? `${j.running} working` : "Idle", "work"));
  }
  async function refresh() {
    loadBrief();
    const p = await shared("/api/picture"), d = p && p.daily, name = session.live.session ? session.live.session.name : "";
    view.textContent = d ? `${trendWords(d.strength)} on the daily chart.${name ? " " + name + "." : ""}` : "Open MT5 to see live prices.";
  }
  return { root, tick, refresh, show: () => { refresh(); if (session.live.at) tick(session.live); } };
}

/* charts ------------------------------------------------------------------ */
function chartPanel(frame) {
  const self = { label: () => "Gold " + FRAMES.find((f) => f[0] === chart.frame)[1] };
  const chart = new CandleChart(frame, () => fire("relabel"));
  const levels = async () => {
    const [o, t, s, sig] = await Promise.all([shared("/api/overview"), shared("/api/trades", 10000), getJSON("/api/structure?frame=" + chart.frame).catch(() => null), shared("/api/signals", 60000).catch(() => null)]);
    if (o) chart.levels = o.levels;
    if (t) chart.trades = t.history;
    if (s && s.frame) chart.smc = s;
    if (sig && sig.markers) chart.signals = sig.markers;
    chart.draw();
  };
  self.root = chart.root;
  self.chart = chart;
  self.show = () => { chart.load(); levels(); };
  self.refresh = () => { chart.load(); levels(); };
  self.tick = (live) => chart.last(live.price && live.price.bid);
  return self;
}

/* market ------------------------------------------------------------------ */
const minStrength = () => (session.live.bot && session.live.bot.min_strength) || 1.75;      // the bot's own setting, from MT5
const trendWords = (s) => (Math.abs(s) >= minStrength() ? "Strong " : Math.abs(s) >= 0.5 ? "Mild " : "") + (Math.abs(s) < 0.5 ? "No clear trend" : s > 0 ? "uptrend" : "downtrend");
function sessionStrip() {
  const ny = zoneNow("America/New_York"), since = ((ny - 1080 + 1440) % 1440) / 1440;   // the gold day starts 18:00 New York
  const piece = (grow, cls) => h("i", { class: cls || "", style: `flex:${grow}` });
  const label = (grow, name, hour) => h("span", { style: `flex:${grow}` }, name, h("small", null, localFrom("America/New_York", hour * 60)));
  return [h("div", { class: "strip" }, piece(8), piece(3, "hot"), piece(2), piece(3, "hot"), piece(7), piece(1, "off"), h("b", { style: `left:${since * 100}%` })),
    h("div", { class: "strip-labels" }, label(8, "Asia", 18), label(5, "London", 2), label(11, "New York", 7))];
}
function marketPanel() {
  const root = h("div", { class: "pad" });
  async function refresh() {
    const p = await shared("/api/picture");
    const nodes = [];
    const d = p && p.daily;
    if (!d) nodes.push(empty("This fills in once MT5 is connected."));
    else {
      const s = d.strength, at = (v) => ((Math.max(-3, Math.min(3, v)) + 3) / 6) * 100, moved = d.clean_range ?? d.range, times = moved / d.atr, freak = d.range - moved > 5;
      nodes.push(h("div", { class: "pair" },
        sec("Daily trend", h("p", { class: "lead" }, trendWords(s)), h("p", { class: "dim" }, `${num(Math.abs(s), 2)} daily ranges ${s >= 0 ? "above" : "below"} the 50-day average`),
          h("div", { class: "gauge" }, h("i", { style: `left:0;width:${at(-minStrength())}%` }), h("i", { style: `left:${at(minStrength())}%;right:0` }), h("i", { class: "mid" }), h("b", { style: `left:${at(s)}%` })),
          h("div", { class: "scale" }, h("span", null, "Strong down"), h("span", null, "Strong up"))),
        sec("Today's range", h("p", { class: "lead" }, `$${num(moved, 0)}`), h("p", { class: "dim" }, `${num(times, 1)} times a normal $${num(d.atr, 0)} day`),
          h("div", { class: "meter" }, h("span", { style: `width:${Math.min(100, times * 50)}%` }), h("i", { style: "left:50%" })),
          h("div", { class: "scale" }, h("span", null, "Quiet"), h("span", null, "Twice normal")),
          freak ? h("p", { class: "note" }, `Leaves out a freak spike. MT5 shows $${num(d.range, 0)}, and the bot reads that.`) : null)));
    }
    nodes.push(sec("Sessions, your time", sessionStrip()));
    const r = (p && p.related) || [];
    if (r.length) nodes.push(sec("What gold moves with", r.map((m) => {
      const size = Math.min(50, (Math.abs(m.change) / 2.5) * 50);
      return h("div", { class: "move" }, h("span", null, m.name), h("div", null, h("i", { style: `${m.change >= 0 ? "left" : "right"}:50%;width:${size}%;background:var(${m.change >= 0 ? "--up" : "--down"})` })), h("b", null, signed(m.change) + "%"));
    })));
    root.replaceChildren(...nodes);
  }
  return { root, show: refresh, refresh };
}

function structurePanel() {
  const root = h("div", { class: "pad" });
  async function refresh() {
    const s = await shared("/api/structure", 30000);
    if (!s || !s.top_down) return root.replaceChildren(empty("Appears once MT5 is connected."));
    const t = s.top_down.trends, word = (v) => v === "bullish" ? "pos" : v === "bearish" ? "neg" : "";
    root.replaceChildren(
      h("div", { class: "row" }, h("span", null, "Bias"), h("b", { class: word(s.top_down.bias) }, s.top_down.bias)),
      ...["D1", "H4", "H1", "M15"].map((k) => h("div", { class: "row" }, h("span", null, k), h("b", { class: word(t[k]) }, t[k]))),
      h("ul", { class: "smc-lines" }, s.top_down.lines.slice(1).map((l) => h("li", null, l))),
      ...(s.setups && s.setups.headline ? [h("div", { class: "kicker" }, "Signals today"), h("p", { class: "note" }, s.setups.headline),
        ...s.setups.rows.map((r) => { const on = r.state === "triggered" || r.state === "open"; return h("div", { class: "sig", title: r.record },
          h("div", { class: "row" }, h("span", null, h("b", { class: "sig-code" }, r.code), " ", r.name), h("b", { class: on ? "pos" : r.verdict === "avoid" ? "neg" : "" }, r.verdict === "avoid" ? "avoid" : r.state)),
          h("p", { class: "note" }, r.note + (r.entry ? ` ${r.side} ${r.entry}, stop ${r.stop}${r.target ? ", target " + r.target : ""}.` : "") + (r.tier === "promising" ? " Promising, not proven." : ""))); }),
        h("p", { class: "note" }, "Solid arrows on the chart are tested signals, hollow ones are only promising. Hover a candle to read its signal.")] : []),
      h("p", { class: "note" }, "Marked from closed candles by fixed rules. Turn on SMC on a chart to see each mark."));
  }
  return { root, show: refresh, refresh };
}

function readPanel() {
  const root = h("div", { class: "pad" });
  let levels = null, list = h("div");
  const paintLevels = () => {
    const price = session.live.price && session.live.price.bid;
    const rows = levels ? LEVELS.filter(([k]) => levels[k]).sort((a, b) => levels[b[0]] - levels[a[0]]).map(([k, name]) => h("div", { class: "row" }, h("span", null, name), h("em", null, price ? signed(levels[k] - price, 1) : ""), h("b", null, num(levels[k], 1)))) : [];
    list.replaceChildren(...(rows.length ? rows : [empty("Levels appear once MT5 is connected.")]));
  };
  async function refresh() {
    const o = await shared("/api/overview");
    if (!o) return;
    const best = o.read && (o.read.h1 || o.read.m15);
    levels = o.levels;
    list = h("div");
    paintLevels();
    root.replaceChildren(
      sec("Market read", best ? [h("p", { class: "lead" }, best.lean), h("p", { class: "dim" }, `About $${num(best.range_usd, 0)} of movement over ${best.horizon_hours} hours, more likely to ${best.trend >= 0.5 ? "trend" : "chop"}.`),
        h("div", { class: "split-bar" }, h("i", { style: `flex:${best.up}`, class: "up" }), h("i", { style: `flex:${best.down}`, class: "down" }), h("i", { style: `flex:${Math.max(0, 1 - best.up - best.down)}` })),
        h("div", { class: "scale" }, h("span", null, `Up first ${Math.round(best.up * 100)}%`), h("span", null, `Down first ${Math.round(best.down * 100)}%`)),
        h("p", { class: "note" }, `A small statistical lean, not a trade signal.${best.stale ? " This read is out of date." : ""}`)] : empty("Reads appear once the forward test is running.")),
      sec("Key levels, distance from price", list));
  }
  let n = 0;
  return { root, show: refresh, refresh, tick: () => { if (++n % 3 === 0) paintLevels(); } };
}

/* the bot ------------------------------------------------------------------ */
export function botState(s) {
  if (!s?.attached) return ["Waiting for ticks", "", "Attach JarvisStock to a demo chart or check the custom channel."];
  return ["Connected", "on", s.symbol + "   " + s.bid + "   " + s.state];
}
function botPanel() {
  const root = h("div", {class:"pad"});
  function paint(s) {
    const [title, , text] = botState(s);
    root.replaceChildren(sec("MT5 / " + (s?.ea || "stock"), [
      row("Bridge", title), h("p", null, text),
      h("p", null, "Read only. JarvisStock simulates orders in Strategy Tester only. Research indicators are independent of this example."),
      h("p", null, "Custom EA: set JARVIS_CHANNEL in jarvis/.env and restart JARVIS.")
    ]));
  }
  async function refresh(){ const d = await shared("/api/bot", 5000); paint(d?.status); }
  return {root, show:refresh, refresh, tick: live => paint(live.bot)};
}
const K = (v) => (Math.abs(v) < 50 ? "0" : (v >= 0 ? "+" : "−") + num(Math.abs(v) / 1000, 1));
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function heatmap(months) {
  const top = Math.max(...Object.values(months).flatMap((y) => Object.values(y).map(Math.abs)));
  const nodes = [h("span"), ...MONTHS.map((m) => h("span", null, m[0]))];
  Object.entries(months).forEach(([y, ms]) => {
    nodes.push(h("span", { class: "year" }, y));
    MONTHS.forEach((name, i) => {
      const v = ms[i + 1];
      if (v == null) return nodes.push(h("span", { class: "cell none" }));
      nodes.push(h("span", { class: "cell", tabindex: "0", "data-tip": `${name} ${y}: ${v >= 0 ? "+" : "−"}${whole(Math.abs(v))}`, style: `background:color-mix(in srgb, var(${v >= 0 ? "--up" : "--down"}) ${8 + 44 * (Math.abs(v) / top)}%, var(--panel))` }, K(v)));
    });
  });
  return h("div", { class: "heat" }, nodes);
}
function testsPanel() {
  const root = h("div", { class: "pad" });
  const stats = (first, rows) => table([first, "Trades", "Win", "Avg", "Profit", "Worst drop"], rows.map(([name, r]) => [name, num(r.trades, 0), num(r.win * 100, 1) + "%", signed(r.avg_r) + "R", { v: (r.usd >= 0 ? "+" : "−") + whole(Math.abs(r.usd)), cls: tone(r.usd) }, whole(r.worst_drop)]), { 5: "opt" });
  async function show() {
    const d = await shared("/api/bot", 5000), r = d && d.report;
    if (!r) return root.replaceChildren(empty("No test report yet."));
    const o = r.overall, f = r.filter_test, v = r.verified, year = (t) => t.slice(0, 4);
    root.replaceChildren(
      sec(`Simulated, ${year(r.trades_from)} to ${year(r.trades_to)}, $100 risk`,
        tiles(["Trades", num(o.trades, 0)], ["Win rate", num(o.win * 100, 1) + "%"], ["Average", signed(o.avg_r) + "R"], ["Worst drop", whole(o.worst_drop)]),
        h("p", { class: "note" }, "Simulators flatter, and this version hasn't had its real-tick test in MT5. Read this as the best case."), stats("Year", Object.entries(r.years))),
      sec("Month by month, $ thousands", heatmap(r.months)),
      sec("Each part of the bot", stats("Engine", Object.entries(r.engines).sort((a, b) => b[1].trades - a[1].trades))),
      sec("What training changed", h("p", null, `Nothing yet. The market model raised the 2025 to 2026 average from ${signed(f.all_late)}R to ${signed(f.agree_late)}R, but cut total profit by about 30% and hurt 2023 to 2024, ${signed(f.all_early)}R to ${signed(f.agree_early)}R. Its rules stay as they are.`),
        h("p", { class: "note" }, `The version before this made ${whole(v.profit)} in 2026 on real ticks in MT5, about ${v.per_month_pct}% a month, worst day ${v.worst_day_pct}%. This one needs that same test.`)));
  }
  return { root, show };
}

/* trades ------------------------------------------------------------------ */
const ENGINE_OLD = { 260411: "Strong trend (old)", 260413: "Cascade (old)", 260414: "NY FVG (old)" };
const ENGINE = new Proxy({}, { get: (_, k) => ((session.live.bot && session.live.bot.engines) || {})[k] || ENGINE_OLD[k] });
function tradesPanel() {
  const body = h("div", { class: "scroll" });
  let view = "open", closed = [];
  const summary = h("span", { class: "dim" });
  const root = h("div", { class: "fill" }, h("div", { class: "sub" }, seg([["open", "Open"], ["closed", "Closed"]], view, (k) => { view = k; paint(); }), summary), body);
  let shown = "";
  function paint() {
    const live = session.live, pos = live.positions || [];
    if (view === "open") {
      const total = pos.reduce((a, p) => a + p.profit, 0);
      summary.textContent = pos.length ? `${pos.length} open, ${signedMoney(total)}` : "";
      const text = JSON.stringify(pos);
      if (text === shown) return;
      shown = text;
      body.replaceChildren(pos.length ? table(["Trade", "Entry", "Now", "Stop", "Target", "Profit"], pos.map((p) => [`${p.side} ${p.lots}`, num(p.entry, 1), num(p.now, 1), num(p.stop, 1), num(p.target, 1), { v: signedMoney(p.profit), cls: tone(p.profit) }]), { 3: "opt", 4: "opt" }) : empty("Nothing open on this account."));
    } else {
      shown = "";
      const today = closed.filter((t) => new Date(t.closed * 1000).toDateString() === new Date().toDateString()).reduce((a, t) => a + t.profit, 0);
      summary.textContent = closed.length ? `Today ${signedMoney(today)}` : "";
      body.replaceChildren(closed.length ? table(["Closed", "Trade", "In", "Out", "Source", "Profit"], closed.map((t) => [shortWhen(t.closed), `${t.side} ${t.lots}`, num(t.entry, 1), num(t.exit, 1), ENGINE[t.magic] || "Manual", { v: signedMoney(t.profit), cls: tone(t.profit) }]), { 2: "opt", 3: "opt", 4: "opt" }) : empty("No closed trades in the last 30 days."));
    }
  }
  async function refresh() {
    const d = await shared("/api/trades", 10000);
    if (d) { closed = d.history; if (view === "closed") paint(); }
  }
  return { root, show: () => { shown = ""; paint(); refresh(); }, refresh, tick: () => view === "open" && paint() };
}

function forwardPanel() {
  const root = h("div", { class: "pad" });
  const NAMES = { S04: "OTE retracement", S14: "London breakout", S17: "Bollinger reversion" };
  const nice = (v) => (NAMES[v.slice(0, 3)] || v) + (v.endsWith("+H1") ? ", with H1 filter" : "");
  async function refresh() {
    const d = await shared("/api/trades", 10000), f = d && d.forward;
    if (!f) return root.replaceChildren(empty("The forward test hasn't started."));
    const days = Math.max(1, Math.round((Date.now() - Date.parse(f.started.replace(" ", "T").replace(" UTC", "Z"))) / 86400000));
    const rows = ["S14+H1", "S17+H1", "S04+H1"].map((v) => {
      const s = f.variants[v], b = f.baseline[v] || {};
      return h("div", { class: "fwd" }, h("div", { class: "fwd-head" }, h("b", null, nice(v)), h("span", { class: tone(s.exp) }, s.closed ? signed(s.exp, 2) + "R so far" : "No trades yet")),
        h("div", { class: "meter" }, h("span", { style: `width:${Math.min(100, (s.closed / 30) * 100)}%` })),
        h("div", { class: "scale" }, h("span", null, `${s.closed} of 30 trades needed`), h("span", null, `Backtest ${signed(b.exp, 2)}R`)));
    });
    root.replaceChildren(sec(null, h("p", { class: "lead" }, "Too early to judge"),
      h("p", { class: "dim" }, `Day ${days} of about 90. Your best strategies run on live prices with no real money and no rule changes, to see if their backtest results hold up. Each needs 30 trades and about 3 months.`)),
    sec("Progress", rows),
    f.trades.some((t) => t.variant.endsWith("+H1")) ? sec("Latest signals", table(["Time", "Signal", "Result"], f.trades.filter((t) => t.variant.endsWith("+H1")).slice(0, 8).map((t) => [t.time.slice(5, 16), `${t.side === "1" ? "Long" : "Short"} ${NAMES[t.variant.slice(0, 3)]}`, { v: t.r ? signed(+t.r, 2) + "R" : t.status, cls: t.r ? tone(+t.r) : "" }]))) : null);
  }
  return { root, show: refresh, refresh };
}

/* work ------------------------------------------------------------------ */
function workPanel() {
  const input = h("textarea", { rows: "2", placeholder: "Give Claude a job. It works in the background.", "aria-label": "Job for Claude" });
  const list = h("div", { class: "scroll" });
  const STATE = { running: "Working", queued: "Waiting", done: "Done", failed: "Couldn't finish", stopped: "Stopped" };
  async function submit(e) {
    e && e.preventDefault();
    const v = input.value.trim();
    if (!v) return;
    try {
      const r = await post("/api/jobs", { task: v });
      if (r.error) { toast(r.error, "bad"); if (r.error.includes("signed in")) fire("open-settings"); return; }
      input.value = "";
      toast(r.queued ? "Claude is full, so this starts next" : "Claude is on it");
      load();
    } catch (err) {}
  }
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.ctrlKey) submit(e); });
  const form = h("form", { class: "w-form", onsubmit: submit }, input, h("div", { class: "w-acts" },
    h("button", { class: "link", type: "button", onclick: () => post("/api/workspace/open").catch(() => toast("That only works on the PC.")) }, "Open work folder"),
    h("button", { class: "key solid", type: "submit" }, "Send to Claude")));
  const root = h("div", { class: "fill" }, form, list);
  async function load() {
    try {
      const jobs = await getJSON("/api/jobs");
      list.replaceChildren(...(jobs.length ? jobs.map((j) => {
        const active = j.status === "running" || j.status === "queued";
        return h("div", { class: "job " + j.status }, h("div", { class: "j-head" }, h("b", null, j.title), h("span", null, active ? STATE[j.status] : `${STATE[j.status]} ${shortWhen(j.finished || j.started)}`)),
          active ? h("p", null, j.activity || "Starting") : j.summary ? h("p", null, j.summary.length > 300 ? j.summary.slice(0, 300) + "…" : j.summary) : null,
          active ? h("button", { class: "link", type: "button", onclick: async () => { await post(`/api/jobs/${j.id}/stop`); load(); } }, "Stop") : null);
      }) : [empty("No jobs yet. Three run at once, and more wait their turn.")]));
    } catch (e) {}
  }
  let n = 0, busy = false;
  return { root, show: load, refresh: load, focus: () => input.focus(), tick: (live) => {
    const active = live.jobs && live.jobs.running + live.jobs.queued > 0;
    if (active || busy) { if (++n % 3 === 0) load(); }
    busy = active;
  } };
}

/* mail ------------------------------------------------------------------ */
function mailPanel() {
  const list = h("div", { class: "m-list" }), reader = h("div", { class: "m-read" }, empty("Pick an email to read it."));
  const root = h("div", { class: "mailbox" }, list, reader);
  let selected = null;
  async function open(x, el) {
    selected?.classList.remove("on");
    (selected = el).classList.add("on");
    el.classList.remove("unread");
    reader.replaceChildren(empty("Opening"));
    const m = await getJSON("/api/mail/" + encodeURIComponent(x.id));
    reader.replaceChildren(h("h3", null, m.subject || ""), h("p", { class: "dim" }, m.sender || ""), h("div", { class: "letter" }, m.text || ""),
      h("button", { class: "key solid", type: "button", onclick: () => fire("ask", `Draft a reply to email ${x.id} from ${x.sender} about "${x.subject}". Read it first, then write what I'd sensibly say.`) }, "Draft a reply"));
  }
  async function refresh() {
    if (session.setup.remote) return root.replaceChildren(empty("Email stays on your PC for privacy."));
    try {
      const m = await getJSON("/api/mail");
      if (!m.connected) return root.replaceChildren(h("div", { class: "pad" }, empty("Connect your email, then ask Jarvis to read and draft for you."), h("button", { class: "key solid", type: "button", onclick: () => fire("open-settings") }, "Connect email")));
      if (m.error) return root.replaceChildren(empty("Couldn't reach your inbox: " + m.error));
      if (!root.contains(list)) root.replaceChildren(list, reader);
      list.replaceChildren(...m.messages.map((x) => {
        const el = h("button", { class: "m-row" + (x.unread ? " unread" : ""), type: "button", onclick: () => open(x, el) }, h("div", null, h("b", null, x.sender), h("span", null, x.date ? shortWhen(x.date) : "")), h("p", null, x.subject));
        return el;
      }));
    } catch (e) {}
  }
  return { root, show: refresh, refresh };
}

/* notes and reminders ---------------------------------------------------- */
function listsPanel() {
  const reminders = h("div"), notes = h("div");
  const text = h("input", { type: "text", placeholder: "Note or reminder", "aria-label": "Note or reminder", autocomplete: "off" });
  const minutes = h("select", { "aria-label": "Remind me in" }, [["0", "Note"], ["15", "In 15 min"], ["60", "In 1 hour"], ["240", "In 4 hours"], ["1440", "Tomorrow"]].map(([v, l]) => h("option", { value: v }, l)));
  async function add(e) {
    e.preventDefault();
    const v = text.value.trim();
    if (!v) return;
    await post(+minutes.value ? "/api/reminders" : "/api/notes", { text: v, minutes: +minutes.value });
    text.value = "";
    load();
  }
  const root = h("div", { class: "fill" }, h("form", { class: "l-form", onsubmit: add }, text, minutes, h("button", { class: "key", type: "submit", "aria-label": "Add" }, icon("plus"))), h("div", { class: "pad scroll" }, sec("Reminders", reminders), sec("Notes", notes)));
  async function load() {
    try {
      const l = await getJSON("/api/lists");
      reminders.replaceChildren(...(l.reminders.length ? l.reminders.map((r) => row(r.text, when(r.due))) : [empty("None set.")]));
      notes.replaceChildren(...(l.notes.length ? l.notes.map((n) => row(n.text, shortWhen(n.at))) : [empty("None yet.")]));
    } catch (e) {}
  }
  return { root, show: load, refresh: load };
}

/* activity ---------------------------------------------------------------- */
function activityPanel() {
  const list = h("div", { class: "scroll a-list" });
  const GROUPS = { all: null, trading: ["trade", "bot", "market"], claude: ["claude"], jarvis: ["jarvis", "you"] };
  const NAME = { trade: "Trade", bot: "Bot", market: "Market", claude: "Claude", jarvis: "Jarvis", you: "You" };
  let items = [], filter = "all";
  const item = (i) => h("div", { class: "a-row " + i.kind }, h("time", null, shortWhen(i.at)), h("span", null, NAME[i.kind] || i.kind), h("p", null, i.text));
  const keep = (i) => !GROUPS[filter] || GROUPS[filter].includes(i.kind);
  const paint = () => {
    const rows = items.filter(keep).slice(0, 120).map(item);
    list.replaceChildren(...(rows.length ? rows : [empty("Nothing yet. Everything Jarvis, Claude and the bot do lands here.")]));
  };
  const root = h("div", { class: "fill" }, h("div", { class: "sub" }, seg([["all", "All"], ["trading", "Trading"], ["claude", "Claude"], ["jarvis", "Jarvis"]], filter, (k) => { filter = k; paint(); })), list);
  on("activity", (i) => {
    items.unshift(i);
    if (root.isConnected && keep(i)) { if (list.querySelector(".empty")) list.replaceChildren(); list.prepend(item(i)); }
  });
  async function show() { try { items = await getJSON("/api/activity"); paint(); } catch (e) {} }
  return { root, show };
}

/* title, icon, how to build it */
export const PANELS = {
  talk: ["Jarvis", "wave", talkPanel],
  home: ["Home", "wave", homePanel],
  chartA: ["Gold 15m", "chart", () => chartPanel("M15")],
  chartB: ["Gold 1h", "chart", () => chartPanel("H1")],
  chartC: ["Gold 4h", "chart", () => chartPanel("H4")],
  chartD: ["Gold 1d", "chart", () => chartPanel("D1")],
  market: ["Market", "market", marketPanel],
  read: ["Market read and levels", "levels", readPanel],
  structure: ["Smart money read", "levels", structurePanel],
  bot: ["Status and plan", "bot", botPanel],
  tests: ["Bot tests", "results", testsPanel],
  trades: ["Trades", "trades", tradesPanel],
  forward: ["Forward test", "forward", forwardPanel],
  work: ["Claude jobs", "work", workPanel],
  mail: ["Mail", "mail", mailPanel],
  lists: ["Notes and reminders", "list", listsPanel],
  activity: ["Activity", "activity", activityPanel],
};
const made = {};
export function panel(id) {
  if (!made[id]) { made[id] = PANELS[id][2](); made[id].id = id; }
  return made[id];
}
export const labelOf = (id) => (made[id] && made[id].label ? made[id].label() : PANELS[id][0]);
export { clock };
