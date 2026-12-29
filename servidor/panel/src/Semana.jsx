import { useEffect, useState } from 'react'
import { api } from './api.js'
import { Aviso, Bloque, Cara, Cargando, Vacio, dia, duracion, numero, plural, ponerZona, useAccion } from './util.jsx'

const nota = (x) => x.calificacion == null ? 'Sin calificar' : `${numero(x.calificacion)} de 5`
const tiempo = (x) => duracion(x.minutos * 60)

const filasDeTabla = () => [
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
// Las seis que se ven de un vistazo: nombre, número para comparar, texto y si más es mejor (1), peor (-1) o da igual (0).
const deUnVistazo = () => [
  ['Corridas terminadas', (p) => p.corridas.terminadas, numero, 1], ['Corridas que fallaron', (p) => p.corridas.fallidas, numero, -1],
  ['Calificación', (p) => p.tareas.calificacion, (n) => n == null ? '—' : `${numero(n)} de 5`, 1], ['Tareas terminadas', (p) => p.tareas.terminadas, numero, 1],
  ['Tiempo de trabajo', (p) => p.tareas.minutos, (n) => duracion(n * 60), 0], ['Uso de tu semana', (p) => p.tareas.puntos_aprox, (n) => plural(n, 'punto', 'puntos'), 0],
]

export default function Semana() {
  const [d, setD] = useState(null)
  const { ocupado, error, correr } = useAccion()
  const traer = () => correr(async () => { const x = await api('GET', '/reporte'); ponerZona(x.zona_horaria); setD(x) })
  useEffect(() => { traer() }, [])
  return (
    <>
      {error && <Aviso tipo="error" titulo="No se pudo cargar el reporte" accion={<button onClick={traer}>Reintentar</button>}>{error}</Aviso>}
      {ocupado && !d && <Cargando />}
      {d && <Contenido a={d.actual} b={d.anterior} />}
    </>
  )
}

function Contenido({ a, b }) {
  const listas = a.mejores.length + a.fallas.length > 0
  return (
    <>
      <Bloque titulo="Esta semana" lado={<span className="tenue">Del {dia(a.desde)} al {dia(a.hasta - 1)}</span>}>
        {a.vacio && <Vacio icono="historial" titulo="Sin actividad en estos 7 días">Cuando cierre una corrida, aquí verás qué se hizo, cuánto gastó y qué te sirvió.</Vacio>}
        {!(a.vacio && b.vacio) && <>
          <dl className="datos de-seis">{deUnVistazo().map(([nombre, leer, decir, sentido]) => {
            const x = leer(a), y = leer(b), d = (x ?? 0) - (y ?? 0), hay = x != null && y != null && Math.abs(d) >= .05
            return <div key={nombre} className="dato"><dt>{nombre}</dt><dd><strong>{decir(x)}</strong>
              <small className={hay && sentido ? d * sentido > 0 ? 'bien' : 'mal' : ''}>{hay && (d > 0 ? '↑ ' : '↓ ')}antes: {decir(y)}</small></dd></div>
          })}</dl>
          <details><summary>Ver todo en tabla</summary>
            <p className="tenue">Últimos 7 días, contando hoy. Cada tarea cuenta el día en que cerró.</p>
            <div className="tabla"><table>
              <thead><tr><th scope="col"><span className="oculto">Dato</span></th><th scope="col">Últimos 7 días</th><th scope="col">7 anteriores</th></tr></thead>
              <tbody>{filasDeTabla().map(([nombre, valor]) => <tr key={nombre}><th scope="row">{nombre}</th><td>{valor(a)}</td><td>{valor(b)}</td></tr>)}</tbody>
            </table></div>
            <p className="tenue">Los puntos son aproximados: se miden enteros, así que una tarea corta puede marcar 0, e incluyen lo que tú usaste al mismo tiempo.</p>
          </details>
        </>}
        {a.a_medias.tareas > 0 && <p className="tenue">Sin sumar arriba: {plural(a.a_medias.tareas, 'tarea sigue', 'tareas siguen')} a
          medias, con {numero(a.a_medias.tokens)} tokens y unos {plural(a.a_medias.puntos_aprox, 'punto', 'puntos')} hasta ahora.</p>}
      </Bloque>
      {(a.agentes.length > 0 || listas) && <div className={a.agentes.length > 0 && listas ? 'columnas' : ''}>
        {a.agentes.length > 0 && <Bloque titulo="Por agente"><ul className="renglones">{a.agentes.map((x) => (
          <li key={x.agente} className="renglon"><Cara id={x.agente} /><div className="cuerpo">
            <div className="fila arriba"><strong>{x.nombre}</strong><span className="tenue">{nota(x)}</span></div>
            <p className="tenue">{plural(x.terminadas, 'terminada', 'terminadas')}{x.bloqueadas > 0 && ` · ${plural(x.bloqueadas, 'bloqueada', 'bloqueadas')}`}{x.detenidas > 0 && ` · ${plural(x.detenidas, 'detenida', 'detenidas')}`}{x.fallidas > 0 && ` · ${plural(x.fallidas, 'falló', 'fallaron')}`} · {tiempo(x)} · {numero(x.tokens)} tokens
              · aprox. {plural(x.puntos_aprox, 'punto', 'puntos')}</p></div>
          </li>))}</ul></Bloque>}
        {listas && <div className="columna">
          <Lista titulo="Lo mejor calificado" tareas={a.mejores} detalle={(tarea) => `${tarea.nombre} · ${nota(tarea)}`} />
          <Lista titulo="Lo que falló" tareas={a.fallas} total={a.fallas_total} detalle={(tarea) => tarea.motivo || 'No informó el motivo.'} />
        </div>}
      </div>}
    </>
  )
}

function Lista({ titulo, tareas, total = tareas.length, detalle }) {
  if (!tareas.length) return null
  return (
    <Bloque titulo={titulo}>
      <ul className="renglones">{tareas.map((tarea) => (
        <li key={tarea.tarea_id ?? `c${tarea.corrida_id}`} className="renglon"><div className="cuerpo"><a className="titulo" href={`#/corrida/${tarea.corrida_id}`}>{tarea.titulo}</a>
          <p className="tenue">Corrida #{tarea.corrida_id} · {detalle(tarea)}</p></div></li>))}</ul>
      {total > tareas.length && <p className="tenue">Y {total - tareas.length} más en el historial.</p>}
    </Bloque>
  )
}
