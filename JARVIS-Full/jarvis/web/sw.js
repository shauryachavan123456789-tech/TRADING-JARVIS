/* Keeps the app shell on the device so it opens instantly. Account data is never cached. */
const NAME = "jarvis-21";
const SHELL = ["./", "styles.css", "core.js", "chart.js", "voice.js", "hud.js", "panels.js", "settings.js", "shell.js", "mic-worklet.js", "icon.svg", "manifest.json", "vendor/lightweight-charts.standalone.production.js"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(NAME).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((k) => Promise.all(k.filter((x) => x !== NAME).map((x) => caches.delete(x)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api") || url.pathname.startsWith("/ws")) return;
  e.respondWith(fetch(e.request).then((r) => {
    const copy = r.clone();
    caches.open(NAME).then((c) => c.put(e.request, copy));
    return r;
  }).catch(() => caches.match(e.request)));
});
