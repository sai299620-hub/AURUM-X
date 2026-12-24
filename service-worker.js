const CACHE_NAME = "aurum-x-static-v1";
const STATIC_PREFIX = "/static/";

self.addEventListener("install", event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    await cache.addAll([
      "/static/style.css",
      "/static/glass-ui.css",
      "/static/aurum-x-icon.png",
      "/static/aurum-x-wordmark.png",
      "/static/aurum-x-192.png",
      "/static/aurum-x-512.png",
      "/static/aurum-x-180.png"
    ]);
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(key => key.startsWith("aurum-x-static-") && key !== CACHE_NAME)
      .map(key => caches.delete(key)));
    await self.clients.claim();
  })());
});

// Cache only same-origin static assets. Never cache login pages, member data,
// trading APIs, wallet requests, chat, or other authenticated/dynamic responses.
self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || !url.pathname.startsWith(STATIC_PREFIX)) return;

  event.respondWith((async () => {
    const cache = await caches.open(CACHE_NAME);
    try {
      const fresh = await fetch(request);
      if (fresh.ok) await cache.put(request, fresh.clone());
      return fresh;
    } catch (error) {
      const cached = await cache.match(request);
      if (cached) return cached;
      throw error;
    }
  })());
});
