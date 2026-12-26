/* Oraculitro · service worker
   Guarda la interfaz (HTML, CSS, JS e iconos) para poder instalar la app y
   abrirla sin conexión. Las previsiones se piden siempre a la red y no se
   guardan aquí: nunca se enseña una previsión vieja como si fuera de ahora.

   Las rutas son relativas a la ubicación de este archivo, así funciona igual
   en la raíz (servidor local) que en una subcarpeta como /octania/ de
   GitHub Pages. */
const BASE = new URL("./", self.location.href).href;
const VERSION = "octania-v15";
const SHELL = [
  BASE,
  BASE + "static/styles.css",
  BASE + "static/app.js",
  BASE + "static/static_api.js",
  BASE + "static/access.js",
  BASE + "static/api_config.js",
  BASE + "static/consent.js",
  BASE + "static/ads.js",
  BASE + "static/vendor/leaflet.css",
  BASE + "static/vendor/leaflet.js",
  BASE + "static/fonts/instrumentsans.woff2",
  BASE + "static/fonts/instrumentsans-italic.woff2",
  BASE + "static/fonts/instrument-regular.woff2",
  BASE + "static/fonts/instrument-italic.woff2",
  BASE + "static/fonts/dmmono-400.woff2",
  BASE + "static/fonts/dmmono-500.woff2",
  BASE + "manifest.webmanifest",
  BASE + "static/icon.svg",
  BASE + "static/logo-oraculitro.svg",
  BASE + "static/favicon.ico",
  BASE + "static/favicon-48.png",
  BASE + "static/icon-192.png",
  BASE + "static/icon-512.png",
  BASE + "static/icon-maskable-512.png",
  BASE + "static/apple-touch-icon.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(VERSION)
      .then((cache) => cache.addAll(SHELL.map((u) => new Request(u, { cache: "reload" }))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return; // datos siempre en directo

  // cache: "no-cache" obliga al navegador a revalidar contra el servidor:
  // así una versión nueva publicada se ve al momento y no la tapa la caché HTTP.
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req, { cache: "no-cache" })
        .then((res) => {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(VERSION).then((cache) => cache.put(BASE, copy));
          }
          return res;
        })
        .catch(() => caches.match(BASE).then((res) => res || caches.match(req)))
    );
    return;
  }

  // Red primero: una versión nueva se ve al momento. Sin conexión, caché.
  const inShell = url.href.startsWith(BASE + "static/") || url.href === BASE + "manifest.webmanifest";
  if (inShell) {
    event.respondWith(
      fetch(req, { cache: "no-cache" })
        .then((res) => {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(VERSION).then((cache) => cache.put(req, copy));
          }
          return res;
        })
        .catch(() => caches.match(req))
    );
  }
});
