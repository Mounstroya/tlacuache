import { useEffect, useState } from 'react'
import { api } from './api.js'
import { Error_, Interruptor, avisar, fecha, useAccion } from './util.jsx'

const seguro = window.isSecureContext
const compatible = seguro && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
const guardado = (id) => { try { if (id === undefined) return Number(localStorage.getItem('avisos')) || null; if (id) localStorage.setItem('avisos', id); else localStorage.removeItem('avisos') } catch { /* sin almacenamiento */ } return null }

if (compatible) {
  navigator.serviceWorker.register('/sw.js').catch(() => {})
  navigator.serviceWorker.addEventListener('message', (e) => { if (e.data?.ir) location.hash = new URL(e.data.ir).hash })
}

let evento = null   // Android y computadora: el navegador ofrece instalar la app
addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); evento = e; dispatchEvent(new Event('se-puede-instalar')) })
const instalada = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true

const bytes = (llave) => Uint8Array.from(atob(llave.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0))
const nombre = () => {
  const a = navigator.userAgent
  const equipo = /iPhone|iPad/.exec(a)?.[0] || (/Android/.test(a) ? 'Android' : /Windows/.test(a) ? 'Windows' : /Mac/.test(a) ? 'Mac' : 'Linux')
  return `${equipo}, ${/Edg/.test(a) ? 'Edge' : /SamsungBrowser/.test(a) ? 'Samsung Internet' : /Firefox/.test(a) ? 'Firefox' : /Chrome/.test(a) ? 'Chrome' : 'Safari'}`
}

async function suscribir(clave) {
  if (await Notification.requestPermission() !== 'granted') throw new Error('Este navegador tiene bloqueados los avisos. Permítelos en los ajustes del sitio y vuelve a intentar.')
  const sw = await navigator.serviceWorker.ready
  await (await sw.pushManager.getSubscription())?.unsubscribe()   // una vieja podría ser de otra llave
  let s
  try { s = await sw.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(clave) }) } catch {
    throw new Error('El navegador no pudo conectarse a su servicio de avisos. Revisa tu conexión e intenta de nuevo.')
  }
  const { endpoint, keys } = s.toJSON()
  return api('POST', '/avisos', { endpoint, p256dh: keys.p256dh, auth: keys.auth, nombre: nombre() })
}

export default function Avisos() {
  const [d, setD] = useState(null)
  const [mio, setMio] = useState(guardado)
  const [puede, setPuede] = useState(Boolean(evento))
  const [enviado, setEnviado] = useState(false)
  const a = useAccion()
  const traer = async () => setD(await api('GET', '/avisos'))
  useEffect(() => {
    a.correr(traer)
    const ver = () => setPuede(true)
    addEventListener('se-puede-instalar', ver)
    return () => removeEventListener('se-puede-instalar', ver)
  }, [])

  const activo = compatible && Notification.permission === 'granted' && d?.dispositivos.some((x) => x.id === mio)
  const activar = () => a.correr(async () => { const { id } = await suscribir(d.clave); guardado(id); setMio(id); await traer() })
  const quitar = (id) => a.correr(async () => {
    await api('DELETE', `/avisos/${id}`)
    if (id === mio) { guardado(null); setMio(null); await (await (await navigator.serviceWorker?.ready)?.pushManager.getSubscription())?.unsubscribe() }
    await traer()
  })

  return (
    <>
      <p>Te avisa cuando una corrida termina o se detiene, cuando algo espera tu aprobación y cuando te sobra uso.</p>
      {!seguro && <p className="nota-estado">Aquí no se pueden activar: el navegador solo permite avisos en páginas con HTTPS, y este panel está abierto con HTTP.</p>}
      {seguro && !compatible && <p className="nota-estado">Este navegador no los permite. En iPhone, primero agrega Tlacuache a la pantalla de inicio desde Compartir y ábrelo desde ahí.</p>}
      <div className="fila suelta botones">
        {puede && !instalada() && <button onClick={async () => { await evento.prompt(); evento = null; setPuede(false) }}>Instalar la app</button>}
        {compatible && d && !activo && <button className="principal" disabled={a.ocupado} onClick={activar}>Activar avisos aquí</button>}
        {activo && <button disabled={a.ocupado} onClick={() => a.correr(async () => { setEnviado(false); await api('POST', `/avisos/${mio}/probar`); setEnviado(true); await traer() })}>Mandar uno de prueba</button>}
      </div>
      {enviado && !a.error && <p role="status">Enviado. Debe llegar en unos segundos.</p>}
      <Error_ texto={a.error} />
      {d?.dispositivos.length > 0 && <><h3>Dispositivos</h3><ul className="renglones">{d.dispositivos.map((x) => <li key={x.id} className="renglon">
        <div className="cuerpo"><b>{x.nombre}</b>{x.id === mio && ' (este)'}<p className="tenue">{x.ultimo_ok ? `Último aviso: ${fecha(x.ultimo_ok)}` : 'Todavía sin avisos'}</p></div>
        <button className="chico" disabled={a.ocupado} onClick={() => quitar(x.id)}>Quitar<span className="oculto"> {x.nombre}</span></button></li>)}</ul></>}
      {d && <Manana key={JSON.stringify(d.manana)} m={d.manana} onListo={traer} />}
      <details><summary>Qué dice cada aviso</summary><p className="tenue">El aviso solo dice qué pasó, el número de la corrida y cuántas cosas hay, sin su contenido. En Android y computadora puedes aprobar o rechazar desde el mismo aviso; en iPhone, tócalo para abrirla.</p></details>
    </>
  )
}

function Manana({ m, onListo }) {
  const [d, setD] = useState(m)
  const { ocupado, error, correr } = useAccion()
  return (
    <form className="separado" onSubmit={(e) => { e.preventDefault(); correr(async () => { await api('POST', '/avisos/manana', d); avisar('Resumen guardado'); await onListo() }) }}>
      <Interruptor nombre="Resumen de la mañana" valor={d.activo} onCambio={(activo) => setD({ ...d, activo })}>
        Desde las 22:00 guarda las corridas que terminan y el uso que te sobra, y te lo cuenta en un solo aviso. Lo que espera tu aprobación y lo que falla sí llega de noche. Si no hubo nada, no avisa.</Interruptor>
      {d.activo && <label>A qué hora<input type="time" min="04:00" max="12:00" required value={d.hora} onChange={(e) => setD({ ...d, hora: e.target.value })} /></label>}
      <Error_ texto={error} />
      {(d.activo !== m.activo || d.hora !== m.hora) && <button className="principal" disabled={ocupado}>Guardar resumen</button>}
    </form>
  )
}
