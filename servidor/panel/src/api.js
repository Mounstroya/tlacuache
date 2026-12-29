import { delServidor, t } from './idioma.js'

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
    throw new ErrorApi(t('comun.sin_conexion'), 0)
  }
  let datos = null
  try { datos = await r.json() } catch { /* sin cuerpo */ }
  if (r.ok) return datos
  if (r.status === 401) alSalir()
  const detalle = typeof datos?.detail === 'string' ? delServidor(datos.detail, datos.mensaje) : t('comun.error_servidor', { codigo: r.status })
  throw new ErrorApi(detalle, r.status, datos?.clave)
}
