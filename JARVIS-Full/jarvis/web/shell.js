/* The frame: a short menu, one page at a time, and Jarvis beside you on every page. */
import { $, fire, h, icon, num, on, post, session, signed, store, toast, tone } from "./core.js";
import { FRAMES } from "./chart.js";
import { botActions, botState, labelOf, panel, PANELS } from "./panels.js";
import { closeSettings, openSettings, refreshSetup, setTheme } from "./settings.js";
import { idleState, showVoice, toggleTalk, voice } from "./voice.js";
import { greetOnce, say, sound } from "./hud.js";

const PAGES = {
  home: ["Home", "wave", () => [["home"], ["chartA"]]],
  markets: ["Markets", "chart", () => (four ? [["chartA", "chartB"], ["chartC", "chartD"], ["structure", "read"], ["market"]] : [["chartA"], ["structure", "read"], ["market"]])],
  bot: ["Bot", "bot", () => [["bot", "trades"]]],
  review: ["Review", "results", () => [["forward"], ["tests"]]],
  work: ["Work", "work", () => [["work", "lists"], ["mail", "activity"]]],
};
const phone = matchMedia("(max-width: 820px)"), wide = matchMedia("(min-width: 1200px)");
let page = PAGES[store.get("page", "home")] ? store.get("page", "home") : "home";
let four = false, shown = new Set(), dockOpen = wide.matches && store.get("dock", true);

function setDock(open) {
  dockOpen = open;
  store.set("dock", open);
  document.body.classList.toggle("dock-open", open);
  if (open) { panel("talk").show?.(); paintNav(); }
  else paintNav();
}

function paintNav() {
  const items = Object.entries(PAGES).map(([k, [name, ic]]) => h("button", { type: "button", "aria-current": k === page && !(phone.matches && dockOpen) ? "page" : null, onclick: () => go(k) }, icon(ic), h("span", null, name)));
  $("side-nav")?.replaceChildren(...items);
  const jarvis = h("button", { type: "button", "aria-current": dockOpen ? "page" : null, onclick: () => setDock(!dockOpen) }, icon("mic"), h("span", null, "Jarvis"));
  const mobile = Object.entries(PAGES).filter(([k]) => k !== "work").map(([k, [name, ic]]) => h("button", { type: "button", "aria-current": k === page && !dockOpen ? "page" : null, onclick: () => go(k) }, icon(ic), h("span", null, name)));
  $("pages").replaceChildren(jarvis, ...mobile, h("button", { type: "button", "aria-current": page === "work" && !dockOpen ? "page" : null, onclick: () => go("work") }, icon("work"), h("span", null, "Work")));
}

function render() {
  const rows = PAGES[page][2](), desk = $("desk");
  $("title").textContent = PAGES[page][0];
  const nodes = rows.map((ids) => h("div", { class: "grid" }, ids.map((id) => id === "home" ? panel(id).root : h("section", { class: "tile" }, h("h2", null, labelOf(id)), panel(id).root))));
  if (page === "markets") nodes.unshift(h("div", { class: "seg" }, [[false, "One chart"], [true, "Four charts"]].map(([v, label]) => h("button", { type: "button", "aria-selected": v === four, onclick: () => { four = v; render(); } }, label))));
  desk.replaceChildren(...nodes);
  desk.scrollTop = 0;
  const now = new Set(rows.flat());
  now.forEach((id) => { if (!shown.has(id)) panel(id).show?.(); });
  shown = now;
  paintNav();
}

function go(k) {
  page = k;
  store.set("page", k);
  if (phone.matches) setDock(false);
  render();
}

export function openPanel(id) {
  if (id === "talk") { setDock(true); return panel("talk"); }
  const k = Object.keys(PAGES).find((p) => PAGES[p][2]().flat().includes(id));
  if (k) go(k);
  return panel(id);
}

/* command bar -------------------------------------------------------------- */
const askJarvis = (text) => { setDock(true); panel("talk").ask(text); };
on("ask", askJarvis);
on("open-settings", openSettings);
on("open", openPanel);
on("relabel", () => {});

function commands() {
  const list = [["Talk to Jarvis", "mic", toggleTalk, "Ctrl Space"]];
  Object.entries(PAGES).forEach(([k, [name, ic]], i) => list.push([`Go to ${name}`, ic, () => go(k), `Alt ${i + 1}`]));
  FRAMES.forEach(([f, label]) => list.push([`Show the ${label} chart`, "chart", () => { go("markets"); panel("chartA").chart.setFrame(f); }]));
  list.push(["Pause the bot", "pause", botActions.pause]);
  if (!session.setup.remote) list.push(["Resume the bot", "play", botActions.resume], ["Close all bot trades", "stop", botActions.closeAll], ["Open work folder", "folder", () => post("/api/workspace/open")]);
  list.push(["Settings", "gear", openSettings], ["Dark theme", "theme", () => setTheme("dark")], ["Light theme", "theme", () => setTheme("light")], ["Theme follows the system", "theme", () => setTheme("")]);
  return list;
}
const palette = {
  items: [], at: 0,
  open() {
    const box = $("palette");
    const input = h("input", { type: "text", placeholder: "Ask Jarvis, give Claude a job, or find anything", "aria-label": "Command", autocomplete: "off", spellcheck: "false" });
    const list = h("div", { class: "p-list", role: "listbox" });
    this.list = list;
    input.addEventListener("input", () => this.fill(input.value));
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); this.at = (this.at + (e.key === "ArrowDown" ? 1 : -1) + this.items.length) % this.items.length; this.paint(); }
      if (e.key === "Enter") { e.preventDefault(); this.run(this.at); }
    });
    box.replaceChildren(h("div", { class: "palette", role: "dialog", "aria-label": "Command bar" }, h("div", { class: "p-input" }, icon("search"), input, h("kbd", null, "Esc")), list));
    box.hidden = false;
    this.fill("");
    input.focus();
  },
  close() { $("palette").hidden = true; },
  fill(raw) {
    const q = raw.trim(), low = q.toLowerCase(), all = commands();
    const hits = !q ? all.slice(0, 7) : all.filter((c) => c[0].toLowerCase().includes(low)).slice(0, 6);
    const free = !q ? [] : [[`Ask Jarvis: ${q}`, "wave", () => askJarvis(q)],
      [`Give Claude this job: ${q}`, "work", async () => { const r = await post("/api/jobs", { task: q }); r.error ? toast(r.error, "bad") : toast(r.queued ? "Claude is full, so this starts next" : "Claude is on it"); go("work"); }],
      [`Save as a note: ${q}`, "note", async () => { await post("/api/notes", { text: q }); toast("Saved"); }]];
    this.items = hits.length ? [...hits, ...free] : free;
    this.at = 0;
    this.paint();
  },
  paint() {
    this.list.replaceChildren(...this.items.map((c, i) => h("button", { type: "button", role: "option", "aria-selected": i === this.at, onclick: () => this.run(i), onpointermove: () => { if (this.at !== i) { this.at = i; this.paint(); } } },
      icon(c[1]), h("span", null, c[0]), c[3] ? h("kbd", null, c[3]) : null)));
    this.list.children[this.at]?.scrollIntoView({ block: "nearest" });
  },
  run(i) { const c = this.items[i]; if (!c) return; this.close(); c[2](); },
};
$("palette").addEventListener("pointerdown", (e) => { if (e.target === $("palette")) palette.close(); });
$("ask").append(icon("search")); $("ask").addEventListener("click", () => palette.open());
$("gear").append(icon("gear")); $("gear").addEventListener("click", openSettings);
$("mic").append(icon("mic")); $("mic").addEventListener("click", () => setDock(!dockOpen));
on("voice", (v) => $("mic").classList.toggle("live", v.live));

/* a full-screen call, for talking to Jarvis with the phone to your face */
function callScreen(autostart) {
  if (document.querySelector(".call")) return;
  const state = h("p", null, "Ready"), said = h("p", { class: "call-said" }, "Tell him what you need.");
  const end = () => { if (voice.ws) voice.stop(); box.remove(); };
  const dial = () => { key.hidden = true; hang.hidden = false; toggleTalk(); };
  const key = h("button", { class: "key solid", type: "button", onclick: dial }, icon("mic"), "Start call");
  const hang = h("button", { class: "key danger", type: "button", hidden: true, onclick: end }, icon("stop"), "End call");
  const box = h("div", { class: "call", role: "dialog", "aria-label": "Call Jarvis" }, h("h2", null, "Jarvis"), state, said, key, hang, h("button", { class: "call-x", type: "button", onclick: end }, "Close"));
  document.body.append(box);
  if (autostart) dial();
}
on("voice", (v) => { const p = document.querySelector(".call > p"); if (p) p.textContent = v.text; });
on("voice-line", (m) => { const p = document.querySelector(".call-said"); if (p && (m.type === "you" || m.type === "jarvis")) p.textContent = m.text; });
on("call", () => callScreen(true));
if (new URLSearchParams(location.search).get("call")) {
  history.replaceState(null, "", location.pathname);
  callScreen(false);                 // a browser needs one tap of yours before it opens the mic
}

addEventListener("keydown", (e) => {
  const typing = e.target.closest?.("input, textarea, select");
  if (e.ctrlKey && e.key.toLowerCase() === "k") { e.preventDefault(); return $("palette").hidden ? palette.open() : palette.close(); }
  if (e.ctrlKey && e.code === "Space") { e.preventDefault(); return toggleTalk(); }
  if (e.altKey && /^[1-5]$/.test(e.key)) { e.preventDefault(); return go(Object.keys(PAGES)[+e.key - 1]); }
  if (e.key === "Escape") {
    if (!$("palette").hidden) return palette.close();
    if (!$("drawer").hidden) return closeSettings();
  }
  if (e.key === "/" && !typing && !e.ctrlKey && !e.altKey) { e.preventDefault(); setDock(true); panel("talk").focus(); }
});

/* always on screen ---------------------------------------------------------- */
function paintTicker(m) {
  const p = m.price;
  if (!p) return $("ticker").replaceChildren(h("span", { class: "tk-off" }, "MT5 closed"));
  const pct = p.day_open ? (p.change / p.day_open) * 100 : null;
  document.title = `${num(p.bid, 1)} Jarvis`;
  $("ticker").replaceChildren(h("span", { class: "tk-name" }, "Gold"), h("b", null, num(p.bid, 2)), h("span", { class: tone(p.change) }, signed(pct) + "%"));
}
function paintSide(m) {
  const [word, dot] = botState(m.bot), j = m.jobs || {};
  const key = JSON.stringify([m.connected, word, m.forward_alive, j]);
  if (key === paintSide.key) return;
  paintSide.key = key;
  const line = (cls, text, click) => h("button", { type: "button", onclick: click }, h("i", { class: cls }), text);
  $("side-status").replaceChildren(...[line(m.connected ? "on" : "stop", m.connected ? "MT5 connected" : "MT5 closed", openSettings), line(dot, "Bot: " + word.toLowerCase(), () => go("bot")),
    line(m.forward_alive ? "on" : "stop", m.forward_alive ? "Forward test running" : "Forward test idle", () => go("review")),
    j.running || j.queued ? line("work", `Claude: ${j.running} working`, () => go("work")) : null].filter(Boolean));
}

let trayKey = "";
function paintTray(list) {
  const items = session.setup.remote ? [] : list, key = items.map((i) => i.id).join();
  if (key === trayKey) return;
  trayKey = key;
  $("tray").replaceChildren(...items.map((item) => {
    const decide = async (yes, el) => {
      el.remove();
      try { const r = await post("/api/approve", { id: item.id, approve: yes }); if (r.error) toast(r.error, "bad"); } catch (e) { toast("Approval only works on the computer itself.", "bad"); }
    };
    const el = h("div", { class: "appr", role: "alertdialog" }, h("p", { class: "a-label" }, item.action === "Send" ? "Check this email" : "Needs your approval"), h("div", { class: "a-text" }, item.text),
      h("div", { class: "keys" }, h("button", { class: "key", type: "button", onclick: () => decide(false, el) }, "Not now"), h("button", { class: "key solid", type: "button", onclick: () => decide(true, el) }, item.action || "Approve")));
    return el;
  }));
}

function onTick(m) {
  session.live = m;
  paintTicker(m);
  paintSide(m);
  paintTray(m.pending || []);
  shown.forEach((id) => panel(id).tick?.(m));
  panel("talk").tick?.(m);
  (m.reminders || []).forEach((r) => toast("Reminder: " + r.text));
}

let backoff = 1000;
function connect() {
  const socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  socket.onopen = () => { socket.send(JSON.stringify({ token: session.token })); backoff = 1000; };
  socket.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.type === "tick") onTick(m);
    else if (m.type === "activity") fire("activity", m.item);
    else if (m.type === "job") toast(m.status === "done" ? `Claude finished: ${m.title}` : `Claude couldn't finish: ${m.title}`, m.status === "done" ? "" : "bad");
    else if (m.type === "error") toast(m.text, "bad");
    else if (m.type === "alert" && m.alert.tier === "call") { toast(m.alert.text); sound("alert"); say(m.alert.text); }
    else fire("server-voice", m);
  };
  socket.onclose = (e) => {
    if (e.code === 4401) return unpaired();
    setTimeout(connect, backoff);
    backoff = Math.min(backoff * 1.6, 8000);
  };
}

const showTip = (e) => {
  const c = e.target.closest?.("[data-tip]"), t = $("tip");
  if (!c) { t.hidden = true; return; }
  const b = c.getBoundingClientRect();
  t.textContent = c.dataset.tip; t.hidden = false;
  t.style.left = Math.max(70, Math.min(innerWidth - 70, b.left + b.width / 2)) + "px"; t.style.top = b.top - 6 + "px";
};
document.addEventListener("pointerover", showTip);
document.addEventListener("focusin", showTip);

function unpaired() { $("app").hidden = true; $("pair").hidden = false; }
on("unpaired", unpaired);
on("theme", () => shown.forEach((id) => { panel(id).chart?.theme?.(); panel(id).chart?.draw(); }));
on("setup", () => { if (!voice.ws) showVoice(idleState()); });

const theme = store.get("theme", "");
if (theme) document.documentElement.dataset.theme = theme;
if (!session.token) unpaired();
else {
  $("app").hidden = false;
  $("side").append(h("div", { class: "brand" }, "Jarvis"), h("nav", { id: "side-nav", "aria-label": "Pages" }), h("div", { id: "side-status", class: "status" }));
  const close = h("button", { class: "round dock-x", type: "button", "aria-label": "Close Jarvis", onclick: () => setDock(false) }, icon("x"));
  $("dock").append(close, panel("talk").root);
  document.body.classList.toggle("dock-open", dockOpen);
  panel("talk").show?.();
  render();
  connect();
  refreshSetup();
  greetOnce();
  setInterval(() => { refreshSetup(); shown.forEach((id) => panel(id).refresh?.()); panel("talk").refresh?.(); }, 30000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { refreshSetup(); shown.forEach((id) => panel(id).refresh?.()); } });
  if (window.isSecureContext && "serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
}
