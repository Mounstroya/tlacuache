// Recibe avisos, abre el panel al tocarlos y deja aprobar o rechazar una corrida desde el aviso. No guarda nada.
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()))

const mostrar = (titulo, texto, ruta, marca, mas) => self.registration.showNotification(titulo, {
  body: texto, icon: '/icono-192.png', badge: '/insignia.png', tag: marca, renotify: Boolean(marca), data: { ruta: ruta || '' }, ...mas })

self.addEventListener('push', (e) => {
  let d = {}
  try { d = e.data.json() } catch { /* aviso sin datos */ }
  const corrida = Number.isInteger(d.decidir) ? d.decidir : null
  e.waitUntil(mostrar(d.titulo || 'Tlacuache', d.texto || 'Hay novedades.', d.ruta, d.marca, corrida && {
    data: { ruta: d.ruta || '', corrida }, actions: [{ action: 'aprobar', title: 'Aprobar' }, { action: 'rechazar', title: 'Rechazar' }] }))
})

async function abrir(ruta) {
  const destino = new URL('/#/' + ruta, self.location.origin).href
  const [abierta] = await self.clients.matchAll({ type: 'window' })
  if (!abierta) return self.clients.openWindow(destino)
  await abierta.focus()
  abierta.postMessage({ ir: destino })
}

// Usa la sesión abierta del panel y su misma protección: sin sesión no decide nada y abre la app.
async function decidir(accion, corrida) {
  const ruta = `corrida/${corrida}`
  try {
    const s = await (await fetch('/api/panel/sesion', { credentials: 'same-origin', cache: 'no-store' })).json()
    if (!s.dentro) return abrir(ruta)
    const r = await fetch(`/api/panel/corridas/${corrida}/${accion}`, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF': s.csrf }, body: '{}' })
    if (r.status === 401) return abrir(ruta)
    if (!r.ok) throw new Error((await r.json()).detail)
    return mostrar(accion === 'aprobar' ? `Aprobaste la corrida ${corrida}` : `Rechazaste la corrida ${corrida}`,
      accion === 'aprobar' ? 'Empieza sola cuando le toque y haya uso.' : 'No se hará.', ruta, ruta)
  } catch (error) {
    const motivo = error instanceof TypeError || typeof error.message !== 'string' ? 'No hubo conexión.' : error.message
    return mostrar(`No se pudo ${accion} la corrida ${corrida}`, `${motivo} Tócalo para abrirla.`, ruta, ruta)
  }
}

self.addEventListener('notificationclick', (e) => {
  e.notification.close()
  const { ruta = '', corrida } = e.notification.data || {}
  e.waitUntil(corrida && ['aprobar', 'rechazar'].includes(e.action) ? decidir(e.action, corrida) : abrir(ruta))
})
