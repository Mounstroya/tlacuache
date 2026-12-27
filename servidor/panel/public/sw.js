// Solo recibe avisos y abre el panel al tocarlos. No guarda nada: el panel siempre se carga del servidor.
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()))

self.addEventListener('push', (e) => {
  let d = {}
  try { d = e.data.json() } catch { /* aviso sin datos */ }
  e.waitUntil(self.registration.showNotification(d.titulo || 'Tlacuache', {
    body: d.texto || 'Hay novedades.', icon: '/icono-192.png', badge: '/insignia.png',
    tag: d.marca, renotify: Boolean(d.marca), data: { ruta: d.ruta || '' },
  }))
})

self.addEventListener('notificationclick', (e) => {
  e.notification.close()
  const destino = new URL('/#/' + (e.notification.data?.ruta || ''), self.location.origin).href
  e.waitUntil((async () => {
    const [abierta] = await self.clients.matchAll({ type: 'window' })
    if (!abierta) return self.clients.openWindow(destino)
    await abierta.focus()
    abierta.postMessage({ ir: destino })
  })())
})
