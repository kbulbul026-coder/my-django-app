const CACHE_NAME = 'kiraya-pwa-v1';
const PRECACHE_URLS = [
  '{{ offline_url }}',
  '{{ manifest_url }}',
  '{{ icon_192_url }}',
  '{{ icon_512_url }}'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE_URLS))
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') {
    return;
  }

  // Never cache authenticated HTML pages; fall back to the public offline page only on network failure.
  if (event.request.mode === 'navigate') {
    event.respondWith(
      fetch(event.request).catch(() => caches.match('{{ offline_url }}'))
    );
    return;
  }

  // Cache-first only for our static PWA icons/manifest.
  const url = new URL(event.request.url);
  if (url.origin === self.location.origin && PRECACHE_URLS.includes(url.pathname)) {
    event.respondWith(
      caches.match(event.request).then((cached) => cached || fetch(event.request))
    );
  }
});
