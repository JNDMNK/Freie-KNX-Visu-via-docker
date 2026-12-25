// Shows a notice when the server is out of reach. Nothing else is kept: an old page or an old
// value must never look current.
const PAGE = '/offline.html';

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open('offline')
      .then((cache) => cache.add(new Request(PAGE, { cache: 'reload' })))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

self.addEventListener('fetch', (event) => {
  const { pathname } = new URL(event.request.url);
  if (event.request.mode !== 'navigate' || pathname.startsWith('/panel')) return;
  event.respondWith(fetch(event.request).catch(() => caches.match(PAGE)));
});
