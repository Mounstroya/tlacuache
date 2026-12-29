import { useEffect, useRef, useState } from 'react'
import Icono from './Iconos.jsx'
import { local, t } from './idioma.js'

let zona = 'America/Mexico_City'
export const ponerZona = (z) => { zona = z }
export const leerZona = () => zona

export const fecha = (s) => s ? new Intl.DateTimeFormat(local(), {
  timeZone: zona, weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
}).format(s * 1000) : '—'

export const dia = (s) => new Intl.DateTimeFormat(local(), { timeZone: zona, day: 'numeric', month: 'short' }).format(s * 1000)

export function duracion(s) {
  s = Math.max(0, Math.round(s))
  if (s < 60) return t('comun.duracion.segundos', { s })
  if (s < 3600) return t('comun.duracion.minutos', { min: Math.floor(s / 60) })
  if (s < 86400) return t('comun.duracion.horas', { h: Math.floor(s / 3600), min: Math.floor((s % 3600) / 60) })
  return t('comun.duracion.dias', { d: Math.floor(s / 86400), h: Math.floor((s % 86400) / 3600) })
}

export const numero = (n) => new Intl.NumberFormat(local(), { maximumFractionDigits: 1 }).format(n ?? 0)

export const plural = (n, una, varias) => `${numero(n)} ${n === 1 ? una : varias}`
export const recortar = (texto, n = 90) => texto.length > n ? `${texto.slice(0, n - 1).trimEnd()}…` : texto
export const hace = (s) => {
  const d = Math.max(0, Date.now() / 1000 - s)
  if (d >= 86400) return dia(s)
  return d < 60 ? t('comun.ahora') : t('comun.hace', { tiempo: d < 3600 ? duracion(d) : t('comun.duracion.solo_horas', { h: Math.floor(d / 3600) }) })
}

/* Agentes: cada uno con su color e inicial, iguales en todas las pantallas. */
const nombres = {}
export const ponerNombres = (lista) => lista.forEach((a) => { nombres[a.id] = a.nombre })
export const nombreAgente = (id) => nombres[id] || (/^[a-z0-9_]+$/.test(id || '') ? (id[0].toUpperCase() + id.slice(1)).replaceAll('_', ' ') : id)
export const idAgente = (nombre) => Object.keys(nombres).find((id) => nombres[id] === nombre) || nombre.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replaceAll(' ', '_')
const COLORES = ['azul', 'verdemar', 'lila', 'ocre', 'rojizo', 'verde', 'pizarra', 'rosa']
const FIJOS = {
  revisor: 'azul', programador: 'verdemar', producto: 'lila', vendedor: 'ocre', marketing: 'rojizo', videos: 'verde',
  directora: 'verdemar', prospectos: 'azul', mensajes: 'ocre', creativo: 'lila', buscador: 'verde', numeros: 'rojizo', cliente_dificil: 'pizarra',
}
const INICIALES = { producto: 'Pr', videos: 'Vi', cliente_dificil: 'Cd' }
export const colorAgente = (id = '') => `q-${FIJOS[id] || COLORES[[...id].reduce((s, l) => s + l.charCodeAt(0), 0) % COLORES.length]}`
export const Cara = ({ id }) => <span className={`cara ${colorAgente(id)}`} aria-hidden="true">{INICIALES[id] || nombreAgente(id)?.slice(0, 1).toUpperCase()}</span>
export const Agente = ({ id }) => <span className="agente"><Cara id={id} />{nombreAgente(id)}</span>

/** Encabezado de cada pantalla: de dónde viene, título y su acción principal. */
export const Cabeza = ({ volver, sobre, titulo, children, accion }) => (
  <div className="cabeza-pagina">
    <div>
      {volver && <a className="enlace" href={volver[0]}><Icono n="atras" t={16} />{volver[1]}</a>}
      {sobre && <p className="sobre">{sobre}</p>}
      <h1>{titulo}</h1>
    </div>
    {accion}
    {children && <div className="sub">{children}</div>}
  </div>
)

export const Bloque = ({ titulo, icono, lado, className = '', children }) => (
  <section className={`tarjeta ${className}`}>
    <div className="cabeza-tarjeta"><h2>{icono && <Icono n={icono} />}{titulo}</h2>{lado}</div>
    {children}
  </section>
)

export const Dato = ({ nombre, valor, children }) => <div className="dato"><dt>{nombre}</dt><dd><strong>{valor}</strong>{children && <small>{children}</small>}</dd></div>

/** Encendido o apagado, con su explicación. Todo el renglón es el botón. */
export const Interruptor = ({ nombre, valor, disabled, onCambio, children }) => (
  <button type="button" role="switch" aria-checked={valor} className="interruptor" disabled={disabled} onClick={() => onCambio(!valor)}>
    <span className="cuerpo"><b>{nombre}</b>{children && <span className="tenue">{children}</span>}</span><i aria-hidden="true" /></button>
)

/** Mensaje breve que se va solo, para confirmar algo que ya se hizo. */
let decir = () => {}
export const avisar = (texto) => decir(texto)
export function Recado() {
  const [recado, setRecado] = useState(null)
  useEffect(() => { decir = (texto) => setRecado({ texto }); return () => { decir = () => {} } }, [])
  useEffect(() => { if (!recado) return undefined; const x = setTimeout(() => setRecado(null), 3200); return () => clearTimeout(x) }, [recado])
  return <div className="recado" role="status">{recado && <span>{recado.texto}</span>}</div>
}

const ESTADOS = ['borrador', 'propuesta', 'aprobada', 'en_fila', 'corriendo', 'pausada', 'detenida', 'terminada', 'fallida', 'pendiente', 'cancelada']
export const Estado = ({ de, rechazada }) =>
  <span className={`estado e-${rechazada ? 'cancelada' : de}`}>{rechazada ? t('comun.estado.rechazada') : ESTADOS.includes(de) ? t(`comun.estado.${de}`) : de}</span>

export const Aviso = ({ tipo = 'info', titulo, children, accion }) => (
  <div className={`aviso a-${tipo}`} role={tipo === 'error' ? 'alert' : 'status'}>
    <Icono n={tipo === 'stop' ? 'stop' : tipo === 'info' ? 'idea' : 'problema'} />
    <div><strong>{titulo}</strong>{children && <div>{children}</div>}</div>
    {accion}
  </div>
)

export const Vacio = ({ titulo, children, accion, icono = 'bandeja' }) => (
  <div className="vacio"><span className="cuadro-icono"><Icono n={icono} /></span><strong>{titulo}</strong><p>{children}</p>{accion}</div>
)
export const Cargando = () => <p className="cargando" role="status">{t('comun.cargando')}</p>

/** Ejecuta una acción, bloquea el botón mientras tanto y muestra el error debajo. */
export function useAccion() {
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState('')
  const correr = async (f) => {
    setOcupado(true); setError('')
    try { return await f() } catch (e) { setError(e.message); return undefined } finally { setOcupado(false) }
  }
  return { ocupado, error, correr, setError }
}

export const Error_ = ({ texto }) => texto ? <p className="error" role="alert">{texto}</p> : null

/** Ventana de confirmación. Con `clave` pide la contraseña otra vez. */
export function Confirmar({ titulo, children, boton, clave = true, peligro, texto, onConfirmar, onCerrar }) {
  const ref = useRef(null)
  const [valor, setValor] = useState('')
  const { ocupado, error, correr } = useAccion()
  useEffect(() => {
    ref.current.showModal()
    ref.current.querySelector(clave ? 'input[type=password]' : 'h2').focus()
  }, [])
  const enviar = (e) => {
    e.preventDefault()
    correr(async () => { await onConfirmar(valor); onCerrar() })
  }
  return (
    <dialog ref={ref} className={peligro ? 'de-peligro' : undefined} onCancel={onCerrar} aria-labelledby="titulo-dialogo">
      <form onSubmit={enviar}>
        <h2 id="titulo-dialogo" tabIndex="-1">{titulo}</h2>
        {children}
        {clave && <label>{t('comun.tu_contrasena')}
          <input type="password" autoComplete="current-password" required value={valor} onChange={(e) => setValor(e.target.value)} />
        </label>}
        {texto && <label>{texto}
          <textarea rows="3" maxLength="500" value={valor} onChange={(e) => setValor(e.target.value)} />
        </label>}
        <Error_ texto={error} />
        <div className="fila fin">
          <button type="button" onClick={onCerrar}>{t('comun.cancelar')}</button>
          <button className={peligro ? 'peligro' : 'principal'} disabled={ocupado}>{ocupado ? t('comun.espera') : boton}</button>
        </div>
      </form>
    </dialog>
  )
}

const RESPUESTAS = ['si', 'mas_o_menos', 'no']

/** «¿Te sirvió?» de una corrida. */
export function Sirvio({ valor, onElegir, disabled, children }) {
  return (
    <div className="sirvio" role="group" aria-label={t('comun.te_sirvio')}>
      {RESPUESTAS.map((id) => <button key={id} type="button" disabled={disabled} aria-pressed={valor === id}
        className={valor === id ? 'principal chico' : 'chico'} onClick={() => onElegir(id)}>{t(`comun.respuesta.${id}`)}</button>)}
      {children}
    </div>
  )
}
