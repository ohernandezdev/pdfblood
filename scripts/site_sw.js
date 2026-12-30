// The build prefixes a content version and an explicit list of public assets.
// There is no runtime cache. Never store a request, a query or a local document.
const prefix = 'pdfblood-static-'
const cacheName = prefix + version
const allowed = new Set(paths)
self.addEventListener('install', event => event.waitUntil((async () => {
  const cache = await caches.open(cacheName)
  await cache.addAll(paths.map(path => new Request(path, { cache: 'reload', credentials: 'omit' })))
  await self.skipWaiting()
})()))
self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const name of await caches.keys()) {
    if (name.startsWith(prefix) && name !== cacheName) await caches.delete(name)
  }
  await self.clients.claim()
})()))
self.addEventListener('fetch', event => {
  const request = event.request
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== self.location.origin || url.search) return
  if (allowed.has(url.pathname)) {
    event.respondWith(caches.open(cacheName).then(cache => cache.match(url.pathname)).then(hit => hit || fetch(request)))
  } else if (allowed.has(url.pathname + '/')) {
    event.respondWith(Response.redirect(url.href + '/', 308))
  }
})
