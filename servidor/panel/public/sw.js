// Recibe avisos, abre el panel al tocarlos y deja aprobar o rechazar una corrida desde el aviso. No guarda nada.
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()))

// Las frases llegan en el aviso, en el idioma del dispositivo. Estas son las de un aviso que no las trae.
const FRASES = {
  aprobar: 'Aprobar',
  rechazar: 'Rechazar',
  aprobada: 'Aprobaste la corrida {corrida}',
  aprobada_texto: 'Empieza sola cuando le toque y haya uso.',
  rechazada: 'Rechazaste la corrida {corrida}',
  rechazada_texto: 'No se hará.',
  no_aprobada: 'No se pudo aprobar la corrida {corrida}',
  no_rechazada: 'No se pudo rechazar la corrida {corrida}',
  no_se_pudo: 'El panel no lo permitió.',
  sin_conexion: 'No hubo conexión.',
  abrela: 'Tócalo para abrirla.',
}

const mostrar = (titulo, texto, ruta, marca, idioma, mas) => self.registration.showNotification(titulo, {
  body: texto, icon: '/icono-192.png', badge: '/insignia.png', tag: marca, renotify: Boolean(marca), lang: idioma, data: { ruta: ruta || '' }, ...mas })

self.addEventListener('push', (e) => {
  let d = {}
  try { d = e.data.json() } catch { /* aviso sin datos */ }
  const corrida = Number.isInteger(d.decidir) ? d.decidir : null
  const idioma = d.idioma || 'es'
  const frases = { ...FRASES, ...d.frases }
  e.waitUntil(mostrar(d.titulo || 'Tlacuache', d.texto || 'Hay novedades.', d.ruta, d.marca, idioma, corrida && {
    data: { ruta: d.ruta || '', corrida, idioma, frases },
    actions: [{ action: 'aprobar', title: frases.aprobar }, { action: 'rechazar', title: frases.rechazar }] }))
})

async function abrir(ruta) {
  const destino = new URL('/#/' + ruta, self.location.origin).href
  const [abierta] = await self.clients.matchAll({ type: 'window' })
  if (!abierta) return self.clients.openWindow(destino)
  await abierta.focus()
  abierta.postMessage({ ir: destino })
}

// Usa la sesión abierta del panel y su misma protección: sin sesión no decide nada y abre la app.
async function decidir(accion, { corrida, idioma = 'es', frases }) {
  const ruta = `corrida/${corrida}`
  const f = (clave) => ({ ...FRASES, ...frases })[clave].replaceAll('{corrida}', corrida)
  const decir = (titulo, texto) => mostrar(titulo, texto, ruta, ruta, idioma)
  try {
    const s = await (await fetch('/api/panel/sesion', { credentials: 'same-origin', cache: 'no-store' })).json()
    if (!s.dentro) return abrir(ruta)
    const r = await fetch(`/api/panel/corridas/${corrida}/${accion}`, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF': s.csrf }, body: '{}' })
    if (r.status === 401) return abrir(ruta)
    if (!r.ok) throw new Error((await r.json()).detail)
    return accion === 'aprobar' ? decir(f('aprobada'), f('aprobada_texto')) : decir(f('rechazada'), f('rechazada_texto'))
  } catch (error) {
    const sinRed = error instanceof TypeError || typeof error.message !== 'string'
    // El motivo llega en español: en otro idioma se dice que no se pudo y se abre la corrida para verlo.
    const motivo = sinRed ? f('sin_conexion') : idioma === 'es' ? error.message : f('no_se_pudo')
    return decir(f(accion === 'aprobar' ? 'no_aprobada' : 'no_rechazada'), `${motivo} ${f('abrela')}`)
  }
}

self.addEventListener('notificationclick', (e) => {
  e.notification.close()
  const datos = e.notification.data || {}
  e.waitUntil(datos.corrida && ['aprobar', 'rechazar'].includes(e.action) ? decidir(e.action, datos) : abrir(datos.ruta || ''))
})
