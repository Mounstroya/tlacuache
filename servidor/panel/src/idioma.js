/* Textos del panel en dos idiomas. Los catálogos los comparte el servidor; si a uno le falta una frase, sale en español. */
import { useSyncExternalStore } from 'react'
import en from '../../textos/en.json'
import es from '../../textos/es.json'

const TEXTOS = { es, en }
const LOCALES = { es: 'es-MX', en: 'en-US' }
const GUARDADO = 'idioma'

/** Los idiomas que la persona puede elegir. */
export const DISPONIBLES = ['es']

const permitido = (id) => DISPONIBLES.includes(id) ? id : null

function inicial() {
  try {
    const guardado = permitido(localStorage.getItem(GUARDADO))
    if (guardado) return guardado
  } catch { /* almacenamiento bloqueado: se decide por el navegador */ }
  return permitido(/^es\b/i.test(navigator.language || '') ? 'es' : 'en') || DISPONIBLES[0]
}

let actual = inicial()
const oyentes = new Set()
const marcar = () => { document.documentElement.lang = actual }
marcar()

export const leerIdioma = () => actual

export function ponerIdioma(id) {
  if (!permitido(id)) return
  actual = id
  try { localStorage.setItem(GUARDADO, id) } catch { /* vale hasta cerrar la página */ }
  marcar()
  oyentes.forEach((f) => f())
}

const escuchar = (f) => { oyentes.add(f); return () => oyentes.delete(f) }

/** El idioma actual. Quien lo usa se vuelve a dibujar cuando cambia. */
export const useIdioma = () => useSyncExternalStore(escuchar, leerIdioma)

export const local = () => LOCALES[actual]

const frase = (clave) => TEXTOS[actual][clave] ?? es[clave]

/** t('clave', { x }): un dato puede ser otra frase, { clave, datos }. */
export function t(clave, datos = {}) {
  return (frase(clave) ?? clave).replace(/\{(\w+)\}/g, (hueco, k) => {
    const v = datos?.[k]
    return v == null ? hueco : typeof v === 'object' ? t(v.clave, v.datos) : String(v)
  })
}

/** Con cantidad: usa clave.uno o clave.otros y pone {n} con el formato del idioma. */
export const tn = (clave, n, datos) =>
  t(`${clave}.${n === 1 ? 'uno' : 'otros'}`, { n: new Intl.NumberFormat(local(), { maximumFractionDigits: 1 }).format(n), ...datos })

/** Una frase del servidor. `m` es su <campo>_t; sin él, o en español, se muestra tal como llegó. */
export const delServidor = (texto, m) => actual === 'es' || !m || !TEXTOS[actual][m.clave] ? texto : t(m.clave, m.datos)
