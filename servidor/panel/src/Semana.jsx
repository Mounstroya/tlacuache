import { useEffect, useState } from 'react'
import { api } from './api.js'
import { Aviso, Vacio, dia, duracion, numero, ponerZona, useAccion } from './util.jsx'

const nota = (x) => x.calificacion == null ? 'Sin calificar' : `${numero(x.calificacion)} de 5`
const tiempo = (x) => duracion(x.minutos * 60)
const plural = (n, uno, varios) => `${numero(n)} ${n === 1 ? uno : varios}`

const FILAS = [
  ['Corridas terminadas', (p) => numero(p.corridas.terminadas)],
  ['Corridas que fallaron', (p) => numero(p.corridas.fallidas)],
  ['Propuestas rechazadas', (p) => numero(p.corridas.rechazadas)],
  ['Corridas detenidas', (p) => numero(p.corridas.detenidas)],
  ['Tareas terminadas', (p) => numero(p.tareas.terminadas)],
  ['Tareas bloqueadas', (p) => numero(p.tareas.bloqueadas)],
  ['Tareas detenidas a medias', (p) => numero(p.tareas.detenidas)],
  ['Tareas que fallaron', (p) => numero(p.tareas.fallidas)],
  ['Calificación promedio', (p) => nota(p.tareas)],
  ['Tiempo de trabajo', (p) => tiempo(p.tareas)],
  ['Tokens', (p) => numero(p.tareas.tokens)],
  ['Puntos del uso semanal, aprox.', (p) => numero(p.tareas.puntos_aprox)],
]

export default function Semana() {
  const [d, setD] = useState(null)
  const { ocupado, error, correr } = useAccion()
  const traer = () => correr(async () => { const x = await api('GET', '/reporte'); ponerZona(x.zona_horaria); setD(x) })
  useEffect(() => { traer() }, [])
  return (
    <section className="semana">
      <h1>Esta semana</h1>
      {error && <Aviso tipo="error" titulo="No se pudo cargar el reporte" accion={<button onClick={traer}>Reintentar</button>}>{error}</Aviso>}
      {ocupado && !d && <p className="tenue">Cargando…</p>}
      {d && <Contenido a={d.actual} b={d.anterior} />}
    </section>
  )
}

function Contenido({ a, b }) {
  return (
    <>
      <p className="tenue">Últimos 7 días, contando hoy: del {dia(a.desde)} al {dia(a.hasta - 1)}. Cada tarea cuenta el día en que cerró.</p>
      {a.vacio && <Vacio titulo="Sin actividad en estos 7 días">Cuando cierre una corrida, aquí verás qué se hizo, cuánto gastó y qué te sirvió.</Vacio>}
      {!(a.vacio && b.vacio) && <>
        <table>
          <thead><tr><th scope="col"><span className="oculto">Dato</span></th><th scope="col">Últimos 7 días</th><th scope="col">7 anteriores</th></tr></thead>
          <tbody>{FILAS.map(([nombre, valor]) => <tr key={nombre}><th scope="row">{nombre}</th><td>{valor(a)}</td><td>{valor(b)}</td></tr>)}</tbody>
        </table>
        <p className="tenue">Los puntos son aproximados: se miden enteros, así que una tarea corta puede marcar 0, e incluyen lo que tú usaste al mismo tiempo.</p>
      </>}
      {a.a_medias.tareas > 0 && <p className="tenue">Sin sumar arriba: {plural(a.a_medias.tareas, 'tarea sigue', 'tareas siguen')} a
        medias, con {numero(a.a_medias.tokens)} tokens y unos {plural(a.a_medias.puntos_aprox, 'punto', 'puntos')} hasta ahora.</p>}
      {a.agentes.length > 0 && <>
        <h2>Por agente</h2>
        <ul className="lista">{a.agentes.map((x) => (
          <li key={x.agente} className="tarjeta">
            <div className="fila arriba"><span className="titulo">{x.nombre}</span><span>{nota(x)}</span></div>
            <p className="tenue">{plural(x.terminadas, 'terminada', 'terminadas')}{x.bloqueadas > 0 && ` · ${plural(x.bloqueadas, 'bloqueada', 'bloqueadas')}`}{x.detenidas > 0 && ` · ${plural(x.detenidas, 'detenida', 'detenidas')}`}{x.fallidas > 0 && ` · ${plural(x.fallidas, 'falló', 'fallaron')}`} · {tiempo(x)} · {numero(x.tokens)} tokens
              · aprox. {plural(x.puntos_aprox, 'punto', 'puntos')}</p>
          </li>))}</ul>
      </>}
      <Lista titulo="Lo mejor calificado" tareas={a.mejores} detalle={(t) => `${t.nombre} · ${nota(t)}`} />
      <Lista titulo="Lo que falló" tareas={a.fallas} total={a.fallas_total} detalle={(t) => t.motivo || 'No informó el motivo.'} />
    </>
  )
}

function Lista({ titulo, tareas, total = tareas.length, detalle }) {
  if (!tareas.length) return null
  return (
    <>
      <h2>{titulo}</h2>
      <ul className="lista">{tareas.map((t) => (
        <li key={t.tarea_id ?? `c${t.corrida_id}`} className="renglon"><a href={`#/corrida/${t.corrida_id}`}>
          <span className="titulo">{t.titulo}</span> <span className="tenue">#{t.corrida_id}</span>
          {detalle && <p className="tenue">{detalle(t)}</p>}
        </a></li>))}</ul>
      {total > tareas.length && <p className="tenue">Y {total - tareas.length} más en el historial.</p>}
    </>
  )
}
