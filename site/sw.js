/* Offline-Unterstützung: immer zuerst das Netz (damit Prognosen aktuell sind),
   ohne Verbindung der zuletzt geladene Stand. Nur Dateien dieser Seite. */
const CACHE_PREFIX = "fussball-prognose-";
const CACHE = CACHE_PREFIX + "v15";
const GRUNDGERUEST = ["./", "index.html", "style.css", "live-math.js", "live-worker.js", "app.js", "analyse.js", "manifest.webmanifest", "icons/icon-192.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(GRUNDGERUEST)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((namen) => Promise.all(namen.filter((n) => n.startsWith(CACHE_PREFIX) && n !== CACHE).map((n) => caches.delete(n))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== self.location.origin || !url.href.startsWith(self.registration.scope)) return;
  e.respondWith(
    fetch(e.request).then(async (antwort) => {
      if (antwort.ok) {
        const kopie = antwort.clone();
        try { const c = await caches.open(CACHE); await c.put(e.request, kopie); } catch { /* Speicher voll: Netzantwort trotzdem liefern */ }
      }
      return antwort;
    }).catch(() => caches.match(e.request, { ignoreSearch: true })
      .then(async (r) => {
        if (r) return r;
        if (e.request.mode === "navigate") {
          const start = await caches.match(new URL("index.html", self.registration.scope));
          if (start) return start;
        }
        if (url.pathname.endsWith(".json")) {
          return new Response(JSON.stringify({ error: "Offline: keine gespeicherten Daten" }), {
            status: 503, headers: { "Content-Type": "application/json" }
          });
        }
        return new Response("Offline", { status: 503 });
      }))
  );
});
