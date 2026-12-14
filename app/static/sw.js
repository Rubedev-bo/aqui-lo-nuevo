const CACHE = "rutafacil-v3";
const ASSETS = [
  "/",
  "/static/index.html",
  "/static/app.js",
  "/static/sw.js",
  "/static/css/theme.css",
  "/static/manifest.webmanifest",
  "/static/vendor/bootstrap/css/bootstrap.min.css",
  "/static/vendor/fonts/inter/inter-latin-400-normal.woff2",
  "/static/vendor/fonts/inter/inter-latin-500-normal.woff2",
  "/static/vendor/fonts/inter/inter-latin-600-normal.woff2",
  "/static/vendor/fonts/inter/inter-latin-700-normal.woff2",
  "/static/vendor/fonts/jetbrains-mono/jetbrains-mono-latin-400-normal.woff2"
];

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(ASSETS)));
  self.skipWaiting();
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", event => {
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);
  if (
    url.origin !== self.location.origin ||
    (url.pathname !== "/" &&
      url.pathname !== "/static/index.html" &&
      !url.pathname.startsWith("/static/"))
  ) return;
  event.respondWith(fetch(event.request).then(response => {
    const copy = response.clone();
    caches.open(CACHE).then(cache => cache.put(event.request, copy));
    return response;
  }).catch(() => caches.match(event.request)));
});
