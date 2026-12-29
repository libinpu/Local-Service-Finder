const CACHE = 'localmate-shell-v4';
const SHELL = ['/offline', '/static/css/app.css', '/static/js/app.js', '/static/js/theme.js', '/static/manifest.webmanifest', '/static/icon.svg'];
self.addEventListener('install', (event) => event.waitUntil(Promise.all([
  caches.open(CACHE).then((cache) => cache.addAll(SHELL)),
  self.skipWaiting(),
])));
self.addEventListener('activate', (event) => event.waitUntil(Promise.all([
  caches.keys().then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)))),
  self.clients.claim(),
])));
self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;
  if (event.request.mode === 'navigate') {
    event.respondWith(fetch(event.request).catch(() => caches.match('/offline')));
  } else if (url.pathname.startsWith('/static/')) {
    // Network first keeps JS and CSS current during development while retaining
    // an offline fallback. Clone while the response body is still unused.
    event.respondWith(fetch(event.request).then(async (response) => {
      if (response.ok) {
        const cachedResponse = response.clone();
        const cache = await caches.open(CACHE);
        await cache.put(event.request, cachedResponse);
      }
      return response;
    }).catch(() => caches.match(event.request)));
  }
});
