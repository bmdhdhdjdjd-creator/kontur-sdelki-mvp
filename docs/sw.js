// Only static, public files can be served offline. Never cache cabinet or API requests.
const prefix = 'kontur-public-';
const version = prefix + '3';
const urls = new Set([
  './', './index.html', './news.html', './style.css?v=6', './refresh.css?v=3',
  './lower.css?v=3', './news.css?v=3', './app.js?v=3', './navigation.js', './engine.js', './controls.js', './controls.css', './lower.js?v=3',
  './photo-2454687.jpg', './photo-8815849.jpg', './photo-8036579.jpg',
  './rules.json', './transaction-hero.webp', './app.webmanifest', './icon.svg',
  './icon-180.png', './icon-192.png', './icon-512.png'
].map(path => new URL(path, self.registration.scope).href));

self.addEventListener('install', event => {
  event.waitUntil(caches.open(version).then(cache => cache.addAll([...urls])));
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key.startsWith(prefix) && key !== version) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || !urls.has(request.url)) return;
  event.respondWith((async () => {
    const cache = await caches.open(version);
    try {
      const response = await fetch(request);
      if (response.ok && !response.redirected) {
        await cache.put(request, response.clone()).catch(() => {});
      }
      return response;
    } catch {
      return (await cache.match(request)) || Response.error();
    }
  })());
});
