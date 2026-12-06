/*
 * Service worker: lets the gate register open without a signal (ADR-035).
 *
 * - Pages: network first, then the cached copy, then the cached gate page.
 * - Build files (/_next/static, hashed names): cache first.
 * - Never touches the API (another origin): people and check-ins live in IndexedDB.
 * The pages themselves hold no personal data; it all arrives from the API after sign-in.
 */
const VERSION = "bhma-shell-v1";
const SHELL = ["/gate", "/login", "/"];

async function precache() {
  const cache = await caches.open(VERSION);
  for (const path of SHELL) {
    try {
      const res = await fetch(path, { cache: "no-store" });
      if (!res.ok) continue;
      await cache.put(path, res.clone());
      // Also the build files the page needs, so it can start offline.
      const html = await res.text();
      const assets = new Set(html.match(/\/_next\/static\/[^"'\s)]+/g) || []);
      await Promise.all([...assets].map((a) => cache.add(a).catch(() => undefined)));
    } catch {
      // Offline while installing: the next visit fills the cache.
    }
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(precache().then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

async function networkFirst(request, fallbackPath) {
  const cache = await caches.open(VERSION);
  try {
    const res = await fetch(request);
    if (res.ok && res.type === "basic") cache.put(request, res.clone());
    return res;
  } catch (err) {
    const hit =
      (await cache.match(request, { ignoreSearch: false })) ||
      (fallbackPath ? await cache.match(fallbackPath) : undefined);
    if (hit) return hit;
    throw err;
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(VERSION);
  const hit = await cache.match(request);
  if (hit) return hit;
  const res = await fetch(request);
  if (res.ok) cache.put(request, res.clone());
  return res;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return; // the API and anything else: untouched
  if (url.pathname.startsWith("/_next/static/")) {
    event.respondWith(cacheFirst(request));
    return;
  }
  if (request.mode === "navigate") {
    event.respondWith(networkFirst(request, "/gate"));
    return;
  }
  // Client navigation data, icons, manifest.
  event.respondWith(networkFirst(request, null));
});
