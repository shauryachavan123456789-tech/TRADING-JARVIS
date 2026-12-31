/* Settings slides over the desk, so whatever you're doing stays where it is. */
import { $, fire, getJSON, h, icon, post, session, store, toast } from "./core.js";

function card(title, state, ok, text, ...rest) {
  return h("section", { class: "card" }, h("div", { class: "card-head" }, h("h3", null, title), typeof state === "string" ? h("span", { class: "pill" + (ok ? " ok" : "") }, state) : state), text ? h("p", null, text) : null, ...rest);
}
const field = (id, placeholder, type) => h("input", { id, placeholder, type: type || "text", autocomplete: "off", spellcheck: "false" });

export function setTheme(value) {
  store.set("theme", value);
  if (value) document.documentElement.dataset.theme = value; else delete document.documentElement.dataset.theme;
  fire("theme");
}

export async function refreshSetup() {
  try { session.setup = await getJSON("/api/setup"); fire("setup"); } catch (e) {}
}

function alertCard(s) {
  const a = s.alerts || {}, ready = a.telegram || a.twilio || a.ntfy;
  const save = async (body, done) => {
    const r = await post("/api/setup/alerts", body);
    toast(r.error || done, r.error && "bad");
    openSettings();
  };
  return card("Trade alerts", ready ? "On" : "Not set up", ready, "Jarvis calls you when your top setup lines up, and messages you when the bot trades. It needs this PC, MT5 and Jarvis running.",
    h("p", null, h("b", null, "Free call by Telegram. "), "Open Telegram, message ", h("a", { href: "https://t.me/CallMeBot_txtbot", target: "_blank", rel: "noopener" }, "@CallMeBot_txtbot"), " once to allow it, then enter your Telegram username."),
    h("form", { class: "fields", onsubmit: (e) => { e.preventDefault(); save({ telegram: $("alert-telegram").value }, "Saved."); } }, field("alert-telegram", s.telegram || "Telegram username"), h("button", { class: "key solid", type: "submit" }, "Save")),
    h("p", null, h("b", null, "Free urgent messages. "), s.ntfy ? ["Install the ntfy app and subscribe to this private topic: ", h("code", null, s.ntfy)] : "Install the ntfy app, then create your private topic here."),
    s.ntfy ? null : h("div", { class: "fields" }, h("button", { class: "key", type: "button", onclick: () => save({ ntfy: true }, "Topic created.") }, "Create my topic")),
    h("details", null, h("summary", null, "Use a normal phone call instead (paid, Twilio)"),
      h("form", { class: "fields stack", onsubmit: (e) => { e.preventDefault(); save({ sid: $("tw-sid").value, token: $("tw-token").value, caller: $("tw-from").value, phone: $("tw-to").value, pin: $("tw-pin").value }, "Saved."); } },
        field("tw-sid", "Twilio account SID"), field("tw-token", "Twilio auth token", "password"), field("tw-from", "Your Twilio number, like +14155550100"), field("tw-to", "Your phone, like +447700900000"), field("tw-pin", "PIN for calling Jarvis, 4 to 8 digits", "password"), h("button", { class: "key solid", type: "submit" }, "Save")),
      a.twilio ? h("div", { class: "fields" }, h("button", { class: "key", type: "button", onclick: async () => {
        toast("Opening the line");
        const r = await post("/api/phone/line");
        toast(r.error || "Done. Ring your Twilio number from your phone.", r.error && "bad");
        openSettings();
      } }, s.phone_line ? "Reconnect Jarvis's number" : "Let me phone Jarvis")) : null),
    ready ? h("div", { class: "fields" }, h("button", { class: "key", type: "button", onclick: async () => {
      toast("Calling");
      const r = await post("/api/alerts/test");
      toast(r.sent?.length ? "Sent by " + r.sent.join(", ") : "That didn't reach you. Check the details above.", !r.sent?.length && "bad");
    } }, "Send a test call")) : null);
}

function phoneCard(p) {
  const t = p.tailscale || {}, picks = p.links, qr = h("div", { class: "qr" }), note = h("p", { class: "note" }), tabs = h("div", { class: "seg" });
  const show = (i) => {
    qr.innerHTML = picks[i].svg;
    note.textContent = picks[i].note;
    [...tabs.children].forEach((b, n) => b.setAttribute("aria-selected", String(n === i)));
  };
  picks.forEach((l, i) => tabs.append(h("button", { type: "button", onclick: () => show(i) }, l.title)));
  show(0);
  let help = null;
  if (!t.serving) {
    help = t.online
      ? h("div", { class: "fields" }, h("button", { class: "key solid", type: "button", onclick: async () => {
          const r = await post("/api/phone/share");
          toast(r.ok ? "Jarvis is now on your private network." : r.error || "That didn't work.", !r.ok && "bad");
          openSettings();
        } }, "Turn on anywhere access"))
      : h("ol", { class: "steps" },
          h("li", null, h("span", null, h("a", { href: "https://tailscale.com/download", target: "_blank", rel: "noopener" }, "Install Tailscale"), " on this PC and sign in. It's free.")),
          h("li", null, h("span", null, "Install Tailscale on your phone and sign in with the same account.")),
          h("li", null, h("span", null, "Reopen Settings and turn on anywhere access.")));
  }
  return card("Your phone", t.serving ? "Works anywhere" : "Same network only", !!t.serving, "Scan a code with your phone's camera, then add it to your home screen. Treat the code like a password.", help, picks.length > 1 ? tabs : null, qr, note);
}

export const closeSettings = () => { $("drawer").hidden = true; };
export async function openSettings() {
  const box = $("drawer");
  box.hidden = false;
  await refreshSetup();
  const s = session.setup, nodes = [];
  if (!s.remote) {
    nodes.push(card("Voice and chat", s.gemini ? "Ready" : "Needs a key", s.gemini, null,
      h("p", null, s.gemini ? "Replace your Gemini key here if you ever need to. " : "This is Jarvis's brain and voice. ", h("a", { href: "https://aistudio.google.com/apikey", target: "_blank", rel: "noopener" }, "Get a free key from Google"), "."),
      h("form", { class: "fields", onsubmit: async (e) => {
        e.preventDefault();
        const r = await post("/api/setup/gemini", { key: $("gemini-key").value });
        $("gemini-key").value = "";
        toast(r.error || "Saved. Jarvis can talk now.", r.error && "bad");
        openSettings();
      } }, field("gemini-key", "Paste your Gemini key", "password"), h("button", { class: "key solid", type: "submit" }, "Save"))));

    const sw = h("button", { class: "switch", type: "button", role: "switch", "aria-checked": String(!!s.ears), "aria-label": "Hey Jarvis", onclick: async () => {
      if (!s.gemini) return toast("Add your Gemini key first.");
      await post("/api/setup/ears", { on: !s.ears });
      toast(s.ears ? "Stopped listening" : 'Listening for "Hey Jarvis"');
      setTimeout(openSettings, 900);
    } }, h("i"));
    nodes.push(card("Hey Jarvis", sw, false, s.ears_error || 'Talk hands-free on this PC, with or without this app open. Listening stays on your PC until you say "Hey Jarvis".'));

    const c = s.claude || {};
    nodes.push(card("Claude", c.signed_in ? "Signed in" : c.installed ? "Sign in needed" : "Not found", c.signed_in, "Lets Jarvis hand real work to Claude: documents, research, code and more.",
      c.signed_in ? null : h("div", { class: "fields" }, h("button", { class: "key solid", type: "button", onclick: async () => {
        const r = await post("/api/setup/claude");
        toast(r.error || "Finish signing in, in the window that opened.", r.error && "bad");
        setTimeout(openSettings, 15000);
      } }, "Sign in to Claude"))));

    nodes.push(card("Email", s.mail ? s.mail_address : "Not connected", s.mail, s.mail ? "Jarvis can read and draft. Nothing sends until you tap Send." : null,
      s.mail ? h("div", { class: "fields" }, h("button", { class: "key", type: "button", onclick: async () => { await post("/api/setup/mail/disconnect"); openSettings(); } }, "Disconnect")) : [
        h("p", null, "Jarvis reads and drafts; you tap Send. Gmail needs an ", h("a", { href: "https://myaccount.google.com/apppasswords", target: "_blank", rel: "noopener" }, "app password"), " rather than your normal one."),
        h("form", { class: "fields", onsubmit: async (e) => {
          e.preventDefault();
          toast("Checking");
          const r = await post("/api/setup/mail", { address: $("mail-address").value, password: $("mail-password").value });
          toast(r.error || "Email connected.", r.error && "bad");
          if (!r.error) openSettings();
        } }, field("mail-address", "Email address", "email"), field("mail-password", "App password", "password"), h("button", { class: "key solid", type: "submit" }, "Connect"))]));
  }
  nodes.push(card("MetaTrader 5", s.mt5 ? "Connected" : "Not connected", s.mt5, "Jarvis shows the account MT5 is logged in to. It can't place trades, and it never opens MT5 by itself."));
  const theme = store.get("theme", "");
  nodes.push(card("Look", "", false, null, h("div", { class: "seg" }, [["", "System"], ["dark", "Dark"], ["light", "Light"]].map(([v, label]) =>
    h("button", { type: "button", "aria-selected": v === theme, onclick: () => { setTheme(v); openSettings(); } }, label)))));
  if (!s.remote) {
    nodes.push(alertCard(s));
    try { nodes.push(phoneCard(await getJSON("/api/pairing"))); } catch (e) {}
  }
  nodes.push(h("p", { class: "note" }, "On Google's free tier, what you say to Jarvis, including emails it reads, may be used to improve Google's products. Turn on billing for your key if that matters to you."));
  box.replaceChildren(h("header", null, h("h2", null, "Settings"), h("button", { class: "icon-key", type: "button", "aria-label": "Close settings", onclick: closeSettings }, icon("x"))), h("div", { class: "drawer-body" }, nodes));
}
