/* Never cache navigation, private scouting, strategy results, forms or requests. */
'use strict';
const CACHE = 'ronin-public-shell-v2';
const PUBLIC_ASSETS = new Set([
  '/pwa/offline.html', '/pwa/shell.css', '/pwa/icon-192.png',
  '/pwa/icon-512.png', '/pwa/icon-maskable-512.png', '/pwa/apple-touch-icon.png'
]);
self.addEventListener('install', event => {
  // Only public shell assets are versioned, so replacing this worker cannot
  // replay forms or swap a cached private application response.
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll([...PUBLIC_ASSETS]))
    .then(() => self.skipWaiting()));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(key => key.startsWith('ronin-public-shell-') && key !== CACHE).map(key => caches.delete(key))
  )).then(() => self.clients.claim()));
});
self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (!url.search && PUBLIC_ASSETS.has(url.pathname)) {
    event.respondWith(caches.open(CACHE).then(async cache => {
      const saved = await cache.match(request);
      return saved || fetch(request, {cache: 'no-store'});
    }));
  } else if (request.mode === 'navigate' && url.pathname === '/' &&
             [...url.searchParams.keys()].every(key => key === 'view') &&
             url.searchParams.getAll('view').length <= 1 &&
             ['', 'hub'].includes(url.searchParams.get('view') || '')) {
    // Only the public entry page gets a reconnect fallback. Leave all private
    // routes, profile pages and query-bearing workflows to native navigation.
    // No response here is saved: an authenticated Hub is not cached either.
    event.respondWith(fetch(request, {cache: 'no-store'}).catch(async error => {
      // A superseded navigation is not proof of losing the connection.
      if (request.signal?.aborted || error?.name === 'AbortError') throw error;
      const cache = await caches.open(CACHE);
      return await cache.match('/pwa/offline.html') || Response.error();
    }));
  }
});
