// Only static, public files can be served offline. Never cache cabinet or API requests.
const prefix = 'kontur-public-';
const version = prefix + '10';
const urls = new Set([
  './', './index.html', './news.html', './style.css?v=6', './refresh.css?v=3',
  './lower.css?v=3', './news.css?v=3', './app.js?v=5', './navigation.js', './engine.js', './controls.js?v=4', './controls.css?v=4', './advisor.js', './draft-store.js', './access.js', './access.css', './lower.js?v=6', './landing.css?v=2', './pwa.js',
  './photo-2454687.jpg', './photo-8815849.jpg', './photo-8036579.jpg',
  './theme.css', './plan.svg', './guide.js', './demo-stage.css', './rules.json', './transaction-hero.webp', './app.webmanifest', './icon.svg',
  './icon-180.png', './icon-192.png', './icon-512.png'
].map(path => new URL(path, self.registration.scope).href));

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(version);
    await cache.addAll([...urls].map(url => new Request(url, {cache: 'reload'})));
    // Switch only after all public assets are ready. Leave open forms untouched.
    await self.skipWaiting();
  })());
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

self.addEventListener('push',event=>{
  const code=event.data?.json()?.code;
  if(typeof code!=='string'||!/^\d{6}$/.test(code))return;
  event.waitUntil(self.registration.showNotification('Контур сделки · Код входа',{
    body:code+' · Действует 5 минут. Никому не сообщайте код.',
    tag:'kontur-login',icon:'./icon-192.png'
  }));
});
