let csrf = ''
let alSalir = () => {}

export const ponerCsrf = (v) => { csrf = v || '' }
export const cuandoVenza = (f) => { alSalir = f }

export class ErrorApi extends Error {
  constructor(mensaje, codigo, clave) { super(mensaje); this.codigo = codigo; this.clave = clave }
}

export async function api(metodo, ruta, cuerpo) {
  let r
  try {
    r = await fetch('/api/panel' + ruta, {
      method: metodo,
      credentials: 'same-origin',
      headers: { ...(metodo !== 'GET' && { 'Content-Type': 'application/json', 'X-CSRF': csrf }) },
      body: metodo === 'GET' ? undefined : JSON.stringify(cuerpo || {}),
      signal: AbortSignal.timeout(15000),
    })
  } catch {
    throw new ErrorApi('No hay conexión con el servidor. Revisa tu red y vuelve a intentar.', 0)
  }
  let datos = null
  try { datos = await r.json() } catch { /* sin cuerpo */ }
  if (r.ok) return datos
  if (r.status === 401) alSalir()
  const detalle = typeof datos?.detail === 'string' ? datos.detail : `El servidor respondió con un error (${r.status}).`
  throw new ErrorApi(detalle, r.status, datos?.clave)
}
