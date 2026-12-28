import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { ir } from './App.jsx'
import { Tarjeta } from './Bandeja.jsx'
import Semana from './Semana.jsx'
import { Aviso, Confirmar, Error_, Estado, Sirvio, Vacio, duracion, fecha, numero, useAccion } from './util.jsx'

const SIRVIO = { si: 'te sirvió', mas_o_menos: 'te sirvió más o menos', no: 'no te sirvió' }
const nombrar = (l) => l.slice(0, 3).map((x) => x.titulo).join(', ') + (l.length > 3 ? ` y ${l.length - 3} más` : '')

export function Tareas({ c, compacto, onQuitar }) {
  return (
    <ol className="tareas">
      {c.tareas.map((t) => (
        <li key={t.id}>
          <div className="fila arriba"><span className="titulo">{t.titulo}</span><Estado de={t.estado} /></div>
          {t.error && <p className="nota-estado">{t.error}</p>}
          {t.espera_a.length > 0 && <p className="tenue">Espera a: {nombrar(t.espera_a)}</p>}
          {!compacto && <Tarea t={t} c={c} onQuitar={onQuitar} />}
        </li>))}
    </ol>
  )
}

function Tarea({ t, c, onQuitar }) {
  const antes = c.estado === 'borrador' || c.estado === 'propuesta'
  return (
    <>
      <p className="tenue">
        {t.agente} · {t.modelo} · hasta {t.max_turnos} turnos y {t.max_minutos} min
        {t.tokens > 0 && ` · usó ${numero(t.tokens)} tokens, ${t.turnos} turnos y ${numero(t.minutos)} min`}
      </p>
      {t.encargo && <p className="texto">{t.encargo}</p>}
      <details>
        <summary>Instrucciones y herramientas</summary>
        <p className="texto">{t.rol}</p>
        <p className="tenue">Puede usar: {t.herramientas.join(', ')}{t.repo && `. Repo: ${t.repo}`}</p>
      </details>
      {t.resultado && <details open={c.tareas.length === 1}><summary>Resultado</summary><pre>{t.resultado}</pre></details>}
      {t.bloqueada && <p className="nota-estado">El agente terminó sin poder hacer el trabajo. Mira qué le faltó en su resultado.</p>}
      {t.mensaje_final && <details><summary>Mensaje final del agente</summary><pre>{t.mensaje_final}</pre></details>}
      {(t.rama || t.archivos.length > 0) && <p className="tenue">{t.rama && <>Rama <code>{t.rama}</code>. </>}
        {t.archivos.length > 0 && <>Archivos en <code>entregas/{t.id}/</code>: {t.archivos.map((a) => <code key={a}>{a}</code>)}</>}</p>}
      {t.calificacion && <p className="tenue">Le diste {t.calificacion} de 5.{t.comentario && ` ${t.comentario}`}</p>}
      {antes && c.tareas.length > 1 && <button className="enlace" onClick={() => onQuitar(t)}>Quitar tarea</button>}
    </>
  )
}

function Calificar({ c, onListo }) {
  const [comentario, setComentario] = useState(c.comentario)
  const { ocupado, error, correr } = useAccion()
  const guardar = (sirvio) => correr(async () => { await api('POST', `/corridas/${c.id}/calificar`, { sirvio, comentario }); await onListo() })
  const contestada = c.sirvio && c.sirvio !== 'saltar'
  return (
    <section className="tarjeta calificar">
      <h2>¿Te sirvió?</h2>
      <Sirvio valor={c.sirvio} disabled={ocupado} onElegir={guardar} />
      {!c.sirvio && c.calificacion && <p className="tenue">Antes le diste {numero(c.calificacion)} de 5 en promedio.</p>}
      {contestada && <div className="fila"><input aria-label="Comentario" placeholder="Por qué (opcional)" maxLength="2000" value={comentario} onChange={(e) => setComentario(e.target.value)} />
        <button className="suave" disabled={ocupado || comentario === c.comentario} onClick={() => guardar(c.sirvio)}>Guardar</button></div>}
      <Error_ texto={error} />
    </section>
  )
}

const DIAS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']

function Semanal({ c, modo, onListo }) {
  const [d, setD] = useState(c.repeticion || { dias: [], hora: '09:00' })
  const { ocupado, error, correr } = useAccion()
  const guardar = (dias) => correr(async () => { const n = await api('POST', `/corridas/${c.id}/repeticion`, { dias, hora: d.hora }); setD(n.repeticion || { ...d, dias: [] }); onListo(n) })
  const igual = JSON.stringify([c.repeticion?.dias || [], c.repeticion?.hora]) === JSON.stringify([d.dias, d.dias.length ? d.hora : undefined])
  return (
    <details open={Boolean(c.repeticion)}><summary>{c.repeticion ? `Se repite: ${c.repeticion.dias.map((x) => DIAS[x]).join(', ')} a las ${c.repeticion.hora}` : 'Repetir cada semana'}</summary>
      <p className="tenue">Ese día, si te sobra uso, {modo === 'automatico' ? 'la propone y empieza sola.' : 'deja lista la propuesta y te avisa. No empieza hasta que la apruebes.'}</p>
      {modo === 'manual' && <p className="nota-estado">Estás en modo Manual: no propone nada hasta que actives Aviso en Ajustes.</p>}
      {c.repeticion?.motivo && <p className="nota-estado">La última vez no se propuso: {c.repeticion.motivo}</p>}
      <div className="dias" role="group" aria-label="Días">{DIAS.map((n, i) => <button key={n} type="button" aria-pressed={d.dias.includes(i)} className={d.dias.includes(i) ? 'principal' : 'suave'}
        onClick={() => setD({ ...d, dias: d.dias.includes(i) ? d.dias.filter((x) => x !== i) : [...d.dias, i].sort() })}>{n}</button>)}</div>
      <label>Desde las<input type="time" required value={d.hora} onChange={(e) => setD({ ...d, hora: e.target.value })} /></label>
      <Error_ texto={error} />
      <div className="fila acciones"><button disabled={ocupado || igual} onClick={() => guardar(d.dias)}>Guardar</button>
        {c.repeticion && <button className="suave" disabled={ocupado} onClick={() => guardar([])}>Dejar de repetir</button>}</div>
    </details>
  )
}

/** Qué va a pasar al aprobar o reanudar: arrancar, entrar a la fila o esperar a que se reinicie la ventana. */
export function Turno({ c, r }) {
  if (!r) return null
  const delante = [r.corrida, ...r.fila].filter((x) => x && x.id !== c.id && ['aprobada', 'corriendo'].includes(x.estado))
  const cinco = r.uso?.cinco_horas
  const arranque = Math.min(c.config.topes.tope_cinco_horas, r.limites_efectivos.tope_cinco_horas) - r.margen_arranque
  if (delante.length) return <p>Entra a la fila: empieza sola cuando {delante.length === 1 ? `termine la #${delante[0].id}` : `terminen las ${delante.length} que van antes`}.</p>
  if (cinco?.usado >= arranque) return <p>Tu ventana de 5 horas va en {numero(cinco.usado)}%. Empieza sola cuando se reinicie{cinco.reinicia ? `: ${fecha(cinco.reinicia)}` : ''}.</p>
  return null
}

export function Detalle({ id, recargar, parado, r }) {
  const [c, setC] = useState(null)
  const [fallo, setFallo] = useState('')
  const [dialogo, setDialogo] = useState('')
  const accion = useAccion()
  const cargar = useCallback(async () => {
    try { setC(await api('GET', `/corridas/${encodeURIComponent(id)}`)); setFallo('') } catch (e) { setFallo(e.message) }
  }, [id])
  useEffect(() => {
    cargar()
    const t = setInterval(() => { if (!document.hidden) cargar() }, 5000)
    return () => clearInterval(t)
  }, [cargar, parado])
  if (!c) return fallo ? <Aviso tipo="error" titulo="No se pudo abrir la corrida" accion={<a className="boton" href="#/historial">Ir al historial</a>}>{fallo}</Aviso> : <p className="tenue">Cargando…</p>

  const hacer = async (ruta, cuerpo) => { await api('POST', `/corridas/${c.id}${ruta}`, cuerpo); await Promise.all([cargar(), recargar()]) }
  const refrescar = () => Promise.all([cargar(), recargar()])
  const antes = c.estado === 'borrador' || c.estado === 'propuesta'
  const viva = c.estado === 'aprobada' || c.estado === 'corriendo'
  const cerrando = !viva && c.tareas.some((t) => t.estado === 'corriendo')
  const reanudable = ['pausada', 'detenida', 'fallida'].includes(c.estado) && c.aprobada && (!c.espacio_id || c.estado === 'pausada') && c.tareas.some((t) => ['pausada', 'pendiente'].includes(t.estado))
  const k = c.config
  return (
    <>
      <div className="fila arriba"><h1>Corrida #{c.id}</h1><Estado de={c.en_fila ? 'en_fila' : c.estado} rechazada={c.rechazada} /></div>
      {fallo && <Aviso tipo="error" titulo="Los datos pueden estar viejos">{fallo}</Aviso>}
      <p className="texto grande">{c.objetivo}</p>
      {k.espacio && <p className="tenue">Es la ronda {k.espacio.ronda} del espacio <a href={`#/espacios/${c.espacio_id}`}>{k.espacio.nombre}</a>.</p>}
      {c.arregla && <p className="tenue">Arregla algo que se encontró en la corrida <a href={`#/corrida/${c.arregla.corrida_id}`}>#{c.arregla.corrida_id}</a>.</p>}
      {c.motivo && <p className="nota-estado">{c.motivo}</p>}
      {cerrando && <Aviso tipo="info" titulo="Cerrando la tarea">El vigilante guarda la sesión antes de terminar. Puede tardar un minuto.</Aviso>}
      <div className="fila acciones">
        {antes && <button className="principal" disabled={parado} onClick={() => setDialogo('aprobar')}>Aprobar</button>}
        {antes && <button className="suave" onClick={() => setDialogo('rechazar')}>Rechazar</button>}
        {viva && <button disabled={accion.ocupado} onClick={() => accion.correr(() => hacer('/pausar'))}>Pausar</button>}
        {reanudable && <button className="principal" disabled={parado || cerrando} onClick={() => setDialogo('reanudar')}>{c.estado === 'fallida' ? 'Aprobar otra vez' : 'Reanudar'}</button>}
        {!antes && !c.espacio_id && <button className="suave" disabled={accion.ocupado} onClick={() => accion.correr(async () => {
          const n = await api('POST', `/corridas/${c.id}/repetir`); await recargar(); ir(`corrida/${n.id}`)
        })}>Repetir</button>}
      </div>
      {parado && (antes || reanudable) && <p className="tenue">Quita el STOP para continuar.</p>}
      <Error_ texto={accion.error} />
      <div className="columnas">
        <section>
          {['terminada', 'fallida'].includes(c.estado) && !c.espacio_id && <Calificar c={c} onListo={refrescar} />}
          {c.hallazgos.length > 0 && <><h2>Lo que entregaron</h2><ul className="lista separada">{c.hallazgos.map((h) => <Tarjeta key={h.id} h={h} r={r} conCorrida={false} alCambiar={refrescar} />)}</ul></>}
          <h2>Tareas</h2>
          <Tareas c={c} onQuitar={(t) => accion.correr(async () => { setC(await api('DELETE', `/corridas/${c.id}/tareas/${t.id}`)) })} />
          {antes && <AgregarTarea c={c} onListo={setC} />}
        </section>
        <div>
          <section>
            <h2>Configuración</h2>
            <dl>
              <dt>Reparto de tokens</dt><dd>{k.agentes.map((a) => `${a.agente} ${a.porcentaje}%`).join(', ')}</dd>
              <dt>Reserva semanal</dt><dd>{k.topes.reserva_semanal}%</dd>
              <dt>Tope de 5 horas</dt><dd>{k.topes.tope_cinco_horas}%</dd>
              <dt>Horario</dt><dd>{k.horario ? `${k.horario.desde} a ${k.horario.hasta}` : 'Cualquier hora'}</dd>
              <dt>Se comunican</dt><dd>{k.comunicacion ? `Sí, hasta ${k.tope_notas} notas` : 'No'}</dd>
              <dt>Creada</dt><dd>{fecha(c.creada)}{c.repetida_de && <>, repite la <a href={`#/corrida/${c.repetida_de}`}>#{c.repetida_de}</a></>}</dd>
              {c.iniciada && <><dt>Inició</dt><dd>{fecha(c.iniciada)}</dd></>}
              {c.terminada && <><dt>Terminó</dt><dd>{fecha(c.terminada)}{c.iniciada && `, duró ${duracion(c.terminada - c.iniciada)}`}</dd></>}
              {c.iniciada && <><dt>Uso semanal aproximado</dt><dd>{numero(c.consumo_semanal)} puntos. Incluye lo que tú usaste al mismo tiempo.</dd></>}
            </dl>
            {!c.rechazada && !c.espacio_id && c.estado !== 'borrador' && r && <Semanal c={c} modo={r.modo} onListo={setC} />}
          </section>
          {c.pedidos.length > 0 && <section><h2>Pedidos de permiso</h2><ul className="lista">{c.pedidos.map((p) => (
            <li key={p.id} className="nota"><b>{p.agente}</b> · {p.estado}<p className="texto">{p.texto}</p>{p.respuesta && <p className="tenue">Respondiste: {p.respuesta}</p>}</li>))}</ul></section>}
          <section>
            <h2>Notas entre agentes</h2>
            {c.notas.length ? <ul className="lista">{c.notas.map((n) => (
              <li key={n.id} className="nota"><b>{n.agente}</b>{n.para && ` a ${n.para}`} <span className="tenue">{fecha(n.creada)}</span><p className="texto">{n.texto}</p></li>))}</ul>
              : <p className="tenue">{k.comunicacion ? 'Todavía no hay notas.' : 'En esta corrida no se comunican.'}</p>}
          </section>
          {c.tareas.some((t) => t.memoria) && <details><summary>Lo que ya sabía</summary>
            <p className="tenue">Resumen de corridas anteriores que recibió cada tarea.</p>
            {c.tareas.filter((t) => t.memoria).map((t) => <div key={t.id}><p><b>{t.titulo}</b></p><pre>{t.memoria}</pre></div>)}</details>}
          <details><summary>Bitácora</summary><ul className="bitacora">{c.eventos.map((e) => (
            <li key={e.id}><span className="tenue">{fecha(e.creado)}</span> {e.actor}: {e.tipo.replaceAll('_', ' ')}{e.texto && ` · ${e.texto}`}</li>))}</ul></details>
        </div>
      </div>
      {dialogo === 'aprobar' && <Confirmar titulo="Aprobar la corrida" boton="Aprobar" clave={false} onCerrar={() => setDialogo('')} onConfirmar={() => hacer('/aprobar')}>
        <p>{c.tareas.length === 1 ? 'Es una tarea' : `Son ${c.tareas.length} tareas, una por una`}. Solo {c.tareas.length === 1 ? 'gasta' : 'gastan'} lo que {c.tareas.length === 1 ? 'necesite' : 'necesiten'}.</p>
        <p className="tenue">Freno de seguridad: si tu semana llega a {100 - k.topes.reserva_semanal}% usado, contando lo tuyo, los agentes paran.</p><Turno c={c} r={r} /></Confirmar>}
      {dialogo === 'reanudar' && <Confirmar titulo="Reanudar la corrida" boton="Reanudar" clave={false} onCerrar={() => setDialogo('')} onConfirmar={() => hacer('/reanudar')}>
        <p>Continúa con las tareas que faltan.</p><Turno c={c} r={r} /></Confirmar>}
      {dialogo === 'rechazar' && <Confirmar titulo="Rechazar la corrida" boton="Rechazar" peligro clave={false} texto="Motivo (opcional)" onCerrar={() => setDialogo('')} onConfirmar={(motivo) => hacer('/rechazar', { motivo })} />}
    </>
  )
}

function AgregarTarea({ c, onListo }) {
  const vacia = { agente: c.config.agentes[0].agente, titulo: '', encargo: '', despues_de: [] }
  const [d, setD] = useState(vacia)
  const { ocupado, error, correr } = useAccion()
  const poner = (k) => (e) => setD({ ...d, [k]: e.target.value })
  return (
    <details className="agregar"><summary>Agregar otra tarea</summary>
      <form onSubmit={(e) => { e.preventDefault(); correr(async () => { onListo(await api('POST', `/corridas/${c.id}/tareas`, { ...d, despues_de: d.despues_de.length ? d.despues_de : null })); setD(vacia) }) }}>
        <label>Agente<select value={d.agente} onChange={poner('agente')}>{c.config.agentes.map((a) => <option key={a.agente}>{a.agente}</option>)}</select></label>
        <label>Título<input required maxLength="200" value={d.titulo} onChange={poner('titulo')} /></label>
        <label>Qué debe hacer<textarea required rows="4" maxLength="8000" value={d.encargo} onChange={poner('encargo')} /></label>
        <fieldset><legend>Espera a (opcional)</legend>
          <p className="tenue">Sin marcar nada, el Revisor espera a todos los demás y el resto no espera a nadie.</p>
          {c.tareas.map((t) => <label key={t.id} className="casilla"><input type="checkbox" checked={d.despues_de.includes(t.id)}
            onChange={(e) => setD({ ...d, despues_de: e.target.checked ? [...d.despues_de, t.id] : d.despues_de.filter((x) => x !== t.id) })} /><span>{t.titulo}</span></label>)}
        </fieldset>
        <Error_ texto={error} />
        <button disabled={ocupado}>Agregar tarea</button>
      </form>
    </details>
  )
}

export function Historial() {
  const [lista, setLista] = useState(null)
  const [mas, setMas] = useState(true)
  const { ocupado, error, correr } = useAccion()
  const traer = (previas) => correr(async () => {
    const ultimo = previas.at(-1)?.id
    const n = await api('GET', `/corridas?limite=20${ultimo ? `&antes_de=${ultimo}` : ''}`)
    setLista([...previas, ...n]); setMas(n.length === 20)
  })
  useEffect(() => { traer([]) }, [])
  return (
    <>
      <Semana />
      <h1>Historial</h1>
      {error && <Aviso tipo="error" titulo="No se pudo cargar" accion={<button onClick={() => traer(lista || [])}>Reintentar</button>}>{error}</Aviso>}
      {lista?.length === 0 && <Vacio titulo="Aún no hay corridas" accion={<a className="boton principal" href="#/nueva">Crear la primera</a>}>Aquí quedarán los resultados, su costo aproximado y tus calificaciones.</Vacio>}
      <ul className="lista">{lista?.map((c) => (
        <li key={c.id} className="renglon"><a href={`#/corrida/${c.id}`}>
          <span className="fila arriba"><span className="titulo">{c.objetivo}</span><Estado de={c.estado} rechazada={c.rechazada} /></span>
          <span className="tenue">#{c.id} · {c.espacio_id ? 'ronda de un espacio' : c.perfil} · {fecha(c.creada)} · {c.tareas_hechas} de {c.tareas_total} tareas{c.calificacion ? ` · ${SIRVIO[c.sirvio] || `calificación ${numero(c.calificacion)}`}` : ''}</span>
        </a></li>))}</ul>
      {ocupado && <p className="tenue">Cargando…</p>}
      {lista?.length > 0 && mas && !ocupado && <button className="suave" onClick={() => traer(lista)}>Ver más</button>}
    </>
  )
}
