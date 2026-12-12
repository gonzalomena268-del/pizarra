// Guarda solo la interfaz. Los datos nunca se sirven de la caché: podrían estar desactualizados.
const C = 'pizarra-v2', ROOT = new URL('./', self.location).pathname
self.addEventListener('install', e => { e.waitUntil(caches.open(C).then(c => c.add(ROOT))); self.skipWaiting() })
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x !== C).map(x => caches.delete(x)))).then(() => self.clients.claim())))
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url)
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith(ROOT + 'api') || u.pathname.startsWith(ROOT + 'd/')) return
  if (u.pathname.startsWith(ROOT + 'assets/')) {
    e.respondWith(caches.open(C).then(async c => (await c.match(e.request)) || fetch(e.request).then(r => { if (r.ok) c.put(e.request, r.clone()); return r })))
  } else if (e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).then(r => { if (r.ok) { const k = r.clone(); caches.open(C).then(c => c.put(ROOT, k)) } return r }).catch(() => caches.match(ROOT)))
  }
})
