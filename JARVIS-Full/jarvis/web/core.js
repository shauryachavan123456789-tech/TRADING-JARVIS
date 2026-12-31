/* Shared helpers. No framework, so Jarvis opens instantly and updates only what changed. */
export const $ = (id) => document.getElementById(id);
export const session = { token: null, setup: {}, live: {} };

export const money = (v, c) => (v == null ? "–" : new Intl.NumberFormat("en-US", { style: "currency", currency: c || "USD" }).format(v));
export const whole = (v) => money(v).replace(".00", "");
export const num = (v, d = 2) => (v == null ? "–" : Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
export const signed = (v, d = 2) => (v == null ? "–" : (v >= 0 ? "+" : "−") + num(Math.abs(v), d));
export const signedMoney = (v) => (v == null ? "–" : (v >= 0 ? "+" : "−") + money(Math.abs(v)));
export const when = (s) => new Date(s * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
export const clock = (s) => new Date(s * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
export const shortWhen = (s) => {
  const d = new Date(s * 1000);
  return d.toDateString() === new Date().toDateString() ? clock(s) : d.toLocaleDateString([], { day: "numeric", month: "short" });
};
export const tone = (v) => (v == null ? "" : v >= 0 ? "pos" : "neg");

export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  Object.entries(props || {}).forEach(([k, v]) => {
    if (k.startsWith("aria-")) { if (v != null) el.setAttribute(k, v); return; }
    if (v == null || v === false) return;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  });
  kids.flat(Infinity).forEach((c) => c != null && c !== false && el.append(c));
  return el;
}

const ICONS = {
  wave: '<path d="M3 12h3l2.5-6 4 13 3-10 1.5 3h4"/>', mic: '<path d="M12 3.5a3 3 0 0 0-3 3v5.5a3 3 0 0 0 6 0V6.5a3 3 0 0 0-3-3zM6 11.5a6 6 0 0 0 12 0M12 17.5V21"/>',
  chart: '<path d="M8 4v3M8 17v3M6 7h4v10H6zM16 6v4M16 16v3M14 10h4v6h-4z"/>', market: '<path d="M4 18 9.5 12l4 3.5L20 7M20 7h-5M20 7v5"/>',
  levels: '<path d="M4 6h16M4 12h10M4 18h16"/>', bot: '<path d="M6 8h12v11H6zM12 8V4M9 13h.01M15 13h.01M9.5 16h5"/>', results: '<path d="M4 20V10M10 20V4M16 20v-7M21 20H3"/>',
  trades: '<path d="M4 8h13l-3-3M20 16H7l3 3"/>', forward: '<path d="M4 12h15M13 6l6 6-6 6"/>', work: '<path d="M4 8h16v11H4zM9 8V5h6v3M4 13h16"/>', mail: '<path d="M4 6h16v12H4zM4 7l8 6 8-6"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01"/>', activity: '<path d="M12 7v5l3.5 2M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17z"/>', search: '<path d="M10.5 4a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13zM15.5 15.5 20 20"/>',
  plus: '<path d="M12 5v14M5 12h14"/>', x: '<path d="m6.5 6.5 11 11M17.5 6.5l-11 11"/>', expand: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>', shrink: '<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>',
  gear: '<path d="M12 9a3 3 0 1 1 0 6 3 3 0 0 1 0-6zM12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>',
  pause: '<path d="M8 5v14M16 5v14"/>', play: '<path d="M7 5v14l12-7z"/>', stop: '<path d="M6 6h12v12H6z"/>', theme: '<path d="M12 3.5a8.5 8.5 0 1 0 0 17zM12 3.5a8.5 8.5 0 0 1 0 17"/>', reset: '<path d="M5 12a7 7 0 1 1 2.2 5.1M5 18v-5h5"/>',
  send: '<path d="M4 12h15M13 6l6 6-6 6"/>', note: '<path d="M6 4h12v16H6zM9 9h6M9 13h6"/>', folder: '<path d="M4 7h6l2 2h8v10H4z"/>',
};
export function icon(name) {
  const t = document.createElement("template");
  t.innerHTML = `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ""}</svg>`;
  return t.content.firstChild;
}

export const store = {
  get(key, fallback) {
    try { const v = localStorage.getItem("jarvis-" + key); return v == null ? fallback : JSON.parse(v); } catch (e) { return fallback; }
  },
  set(key, value) {
    try { localStorage.setItem("jarvis-" + key, JSON.stringify(value)); } catch (e) {}
  },
};

/* a tiny event bus between panels and the shell */
const subs = {};
export const on = (name, fn) => (subs[name] ||= []).push(fn);
export const fire = (name, data) => (subs[name] || []).forEach((fn) => fn(data));

/* pairing and requests */
const fromLink = new URLSearchParams(location.hash.slice(1)).get("t");
try {
  if (fromLink) localStorage.setItem("jarvis-token", fromLink);
  session.token = localStorage.getItem("jarvis-token");
} catch (e) { session.token = fromLink; }
if (location.hash) history.replaceState(null, "", location.pathname);

export async function api(path, opts) {
  const r = await fetch(path, { ...(opts || {}), headers: { Authorization: "Bearer " + session.token, "Content-Type": "application/json" } });
  if (r.status === 401) { fire("unpaired"); throw new Error("unpaired"); }
  return r;
}
export const getJSON = async (p) => (await api(p)).json();
export const post = async (p, body) => (await api(p, { method: "POST", body: JSON.stringify(body || {}) })).json();

/* requests several panels share, so they don't each ask */
const shared_ = {};
export function shared(path, ttl = 15000) {
  const c = (shared_[path] ||= { at: 0, promise: null });
  if (c.promise && Date.now() - c.at < ttl) return c.promise;
  c.at = Date.now();
  c.promise = getJSON(path).catch(() => null);
  return c.promise;
}

export function toast(text, kind) {
  const el = h("div", { class: "toast " + (kind || ""), role: "status" }, text);
  $("toasts").append(el);
  setTimeout(() => el.remove(), 4200);
}

/* clocks: everything shows in the viewer's own time */
export function zoneNow(zone) {
  const p = new Intl.DateTimeFormat("en-GB", { timeZone: zone, hour: "numeric", minute: "numeric", hourCycle: "h23" }).formatToParts(new Date());
  const get = (k) => +p.find((x) => x.type === k).value;
  return get("hour") * 60 + get("minute");
}
export const hhmm = (m) => { m = ((m % 1440) + 1440) % 1440; return String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0"); };
export const localFrom = (zone, minutes) => { const d = new Date(); return hhmm(minutes + d.getHours() * 60 + d.getMinutes() - zoneNow(zone)); };
export function zoneOffset(zone) {        /* seconds a zone sits ahead of UTC right now */
  let gap = zoneNow(zone) - zoneNow("UTC");
  if (gap > 720) gap -= 1440;
  if (gap < -720) gap += 1440;
  return gap * 60;
}
