/* Mise service worker: app shell + static assets work offline. API data is NOT cached here
   (it is per-user and authenticated); the grocery list is kept per user by GroceriesService. */
const VERSION = 'mise-v1';
// Holds one file shared to Mise from another app until the add-recipe page takes it
// (src/app/utils/share-target.ts). Kept across service worker updates.
const SHARE_CACHE = 'mise-share';
const SHARE_FIELDS = ['title', 'text', 'url'];
const SHELL = ['/', '/manifest.webmanifest', '/icon-192.png', '/favicon.ico', '/default-recipe.svg'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION && k !== SHARE_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Web Share Target (manifest "share_target"): a link or a video/photo shared to the installed
// app arrives here as a form post. The file waits in SHARE_CACHE; the page gets the rest.
async function receiveShare(req) {
  const form = await req.formData();
  const params = new URLSearchParams({ shared: '1' });
  for (const key of SHARE_FIELDS) {
    const value = form.get(key);
    if (typeof value === 'string' && value) params.set(key, value.slice(0, 2000));
  }
  const file = form.get('media');
  if (file && typeof file !== 'string' && file.size) {
    const cache = await caches.open(SHARE_CACHE);
    await cache.put('/shared-file', new Response(file, {
      headers: {
        'Content-Type': file.type || 'application/octet-stream',
        'X-File-Name': encodeURIComponent(file.name || 'shared'),
      },
    }));
    params.set('file', '1');
  }
  return Response.redirect('/recipes/new?' + params.toString(), 303);
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method === 'POST' && new URL(req.url).pathname === '/share-target') {
    event.respondWith(receiveShare(req).catch(() => Response.redirect('/recipes/new', 303)));
    return;
  }
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return; // API + Cloudinary go straight to the network

  // Page navigations: network first, fall back to the cached app shell (SPA routes).
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req)
        .then((res) => {
          const copy = res.clone();
          caches.open(VERSION).then((c) => c.put('/', copy));
          return res;
        })
        .catch(() => caches.match('/'))
    );
    return;
  }

  // Hashed build files and static assets: cache first, fill on miss.
  event.respondWith(
    caches.match(req).then(
      (hit) =>
        hit ||
        fetch(req).then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(VERSION).then((c) => c.put(req, copy));
          }
          return res;
        })
    )
  );
});
