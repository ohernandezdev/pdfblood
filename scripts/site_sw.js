// The build prefixes a content version and an explicit list of public assets.
// Only fixed paths can be cached. Never store a visitor request or query.
const prefix = 'pdfblood-static-'
const cacheName = prefix + version
const allowed = new Set(paths)
self.addEventListener('install', event => event.waitUntil((async () => {
  const cache = await caches.open(cacheName)
  // Avoid flooding the origin with the whole bilingual directory at once.
  // The new content version becomes visible only after all batches succeed.
  try {
    for (let i = 0; i < paths.length; i += 4) {
      await cache.addAll(paths.slice(i, i + 4).map(path => new Request(path, { cache: 'reload', credentials: 'omit' })))
    }
  } catch (error) {
    await caches.delete(cacheName)
    throw error
  }
  await self.skipWaiting()
})()))
self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const name of await caches.keys()) {
    if (name.startsWith(prefix) && name !== cacheName) await caches.delete(name)
  }
  await self.clients.claim()
})()))
// A navigation from the home page can finish between activation and claim.
// In that case the new document asks the active worker to claim it again.
self.addEventListener('message', event => {
  if (event.data === 'claim' && event.origin === self.location.origin) {
    event.waitUntil(self.clients.claim())
  }
})
self.addEventListener('fetch', event => {
  const request = event.request
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== self.location.origin || url.search) return
  if (allowed.has(url.pathname)) {
    event.respondWith(caches.open(cacheName).then(cache => cache.match(url.pathname)).then(hit => hit || fetch(request)))
  } else if (optional.includes(url.pathname)) {
    event.respondWith((async () => {
      const cache = await caches.open(cacheName)
      const hit = await cache.match(url.pathname)
      if (hit) return hit
      const response = await fetch(url.pathname, { credentials: 'omit', redirect: 'error' })
      if (response.ok) await cache.put(url.pathname, response.clone())
      return response
    })())
  } else if (allowed.has(url.pathname + '/')) {
    event.respondWith(Response.redirect(url.href + '/', 308))
  }
})
