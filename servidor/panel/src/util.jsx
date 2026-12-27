import { useEffect, useRef, useState } from 'react'

let zona = 'America/Mexico_City'
export const ponerZona = (z) => { zona = z }
export const leerZona = () => zona

export const fecha = (s) => s ? new Intl.DateTimeFormat('es-MX', {
  timeZone: zona, weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
}).format(s * 1000) : '—'

export const dia = (s) => new Intl.DateTimeFormat('es-MX', { timeZone: zona, day: 'numeric', month: 'short' }).format(s * 1000)

export function duracion(s) {
  s = Math.max(0, Math.round(s))
  if (s < 60) return `${s} s`
  if (s < 3600) return `${Math.floor(s / 60)} min`
  if (s < 86400) return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`
  return `${Math.floor(s / 86400)} d ${Math.floor((s % 86400) / 3600)} h`
}

export const numero = (n) => new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1 }).format(n ?? 0)

const ESTADOS = {
  borrador: 'Borrador', propuesta: 'Por aprobar', aprobada: 'Aprobada', en_fila: 'En la fila', corriendo: 'Corriendo', pausada: 'Pausada',
  detenida: 'Detenida', terminada: 'Terminada', fallida: 'Falló', pendiente: 'Pendiente', cancelada: 'Cancelada',
}
export const Estado = ({ de, rechazada }) =>
  <span className={`estado e-${rechazada ? 'cancelada' : de}`}>{rechazada ? 'Rechazada' : ESTADOS[de] || de}</span>

export const Aviso = ({ tipo = 'info', titulo, children, accion }) => (
  <div className={`aviso a-${tipo}`} role={tipo === 'error' ? 'alert' : 'status'}>
    <div><strong>{titulo}</strong>{children && <p>{children}</p>}</div>
    {accion}
  </div>
)

export const Vacio = ({ titulo, children, accion }) => (
  <div className="vacio"><strong>{titulo}</strong><p>{children}</p>{accion}</div>
)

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
  useEffect(() => { ref.current.showModal() }, [])
  const enviar = (e) => {
    e.preventDefault()
    correr(async () => { await onConfirmar(valor); onCerrar() })
  }
  return (
    <dialog ref={ref} onCancel={onCerrar} aria-labelledby="titulo-dialogo">
      <form onSubmit={enviar}>
        <h2 id="titulo-dialogo">{titulo}</h2>
        {children}
        {clave && <label>Tu contraseña
          <input type="password" autoComplete="current-password" required autoFocus value={valor} onChange={(e) => setValor(e.target.value)} />
        </label>}
        {texto && <label>{texto}
          <textarea rows="3" maxLength="500" value={valor} onChange={(e) => setValor(e.target.value)} />
        </label>}
        <Error_ texto={error} />
        <div className="fila fin">
          <button type="button" className="suave" onClick={onCerrar}>Cancelar</button>
          <button className={peligro ? 'peligro' : 'principal'} disabled={ocupado}>{ocupado ? 'Espera…' : boton}</button>
        </div>
      </form>
    </dialog>
  )
}

const RESPUESTAS = [['si', 'Sí'], ['mas_o_menos', 'Más o menos'], ['no', 'No']]

/** «¿Te sirvió?» de una corrida. */
export function Sirvio({ valor, onElegir, disabled, children }) {
  return (
    <div className="sirvio" role="group" aria-label="¿Te sirvió?">
      {RESPUESTAS.map(([id, nombre]) => <button key={id} type="button" disabled={disabled} aria-pressed={valor === id}
        className={valor === id ? 'principal' : ''} onClick={() => onElegir(id)}>{nombre}</button>)}
      {children}
    </div>
  )
}
