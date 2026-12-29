import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { ir } from './App.jsx'
import { Tarjeta } from './Bandeja.jsx'
import Semana from './Semana.jsx'
import Icono from './Iconos.jsx'
import { Aviso, Bloque, Cabeza, Cara, Cargando, Confirmar, Dato, Error_, Estado, Sirvio, Vacio, avisar, colorAgente, duracion, fecha, nombreAgente, numero, plural, recortar, useAccion } from './util.jsx'

const comoSirvio = () => ({ si: 'te sirvió', mas_o_menos: 'te sirvió más o menos', no: 'no te sirvió' })
const nombrar = (l) => l.slice(0, 3).map((x) => x.titulo).join(', ') + (l.length > 3 ? ` y ${l.length - 3} más` : '')

const Marca = ({ tarea }) => tarea.estado === 'terminada' && !tarea.bloqueada ? <span className="cara hecha"><Icono n="listo" t={16} /></span> : <Cara id={tarea.agente} />

export function Tareas({ c, compacto, onQuitar }) {
  return (
    <ol className="tareas">
      {c.tareas.map((tarea) => {
        const cabeza = <><Marca tarea={tarea} /><span className="cuerpo"><span className="titulo">{tarea.titulo}</span>
          <span className="tenue">{nombreAgente(tarea.agente)}{tarea.minutos > 0 && ` · ${numero(tarea.minutos)} min`}{tarea.tokens > 0 && ` · ${numero(tarea.tokens)} tokens`}{tarea.espera_a.length > 0 && ` · espera a: ${tarea.espera_a.length > 1 ? `${tarea.espera_a.length} tareas` : recortar(nombrar(tarea.espera_a), 60)}`}</span></span>
          <Estado de={tarea.estado} /></>
        return (
          <li key={tarea.id}>
            {compacto ? <div className="tarea">{cabeza}</div> : <details><summary className="tarea">{cabeza}</summary><Tarea tarea={tarea} c={c} onQuitar={onQuitar} /></details>}
            {tarea.error && <p className="nota-estado">{tarea.error}</p>}
            {!compacto && tarea.bloqueada && <p className="nota-estado">El agente terminó sin poder hacer el trabajo. Mira qué le faltó en su resultado.</p>}
          </li>)
      })}
    </ol>
  )
}

function Tarea({ tarea, c, onQuitar }) {
  const antes = c.estado === 'borrador' || c.estado === 'propuesta'
  return (
    <div className="interior">
      {tarea.encargo && <p className="texto">{tarea.encargo}</p>}
      {tarea.resultado && <><h4>Resultado</h4><pre tabIndex="0">{tarea.resultado}</pre></>}
      {tarea.mensaje_final && <details><summary>Mensaje final del agente</summary><pre>{tarea.mensaje_final}</pre></details>}
      {(tarea.rama || tarea.archivos.length > 0) && <p className="tenue">{tarea.rama && <>Rama <code>{tarea.rama}</code>. </>}
        {tarea.archivos.length > 0 && <>Archivos en <code>entregas/{tarea.id}/</code>: {tarea.archivos.map((a) => <code key={a}>{a}</code>)}</>}</p>}
      <details>
        <summary>Instrucciones y herramientas</summary>
        <p className="texto">{tarea.rol}</p>
        <p className="tenue">Puede usar: {tarea.herramientas.join(', ')}{tarea.repo && `. Repo: ${tarea.repo}`}</p>
      </details>
      <p className="tenue">{tarea.modelo} · hasta {tarea.max_turnos} turnos y {tarea.max_minutos} min
        {tarea.tokens > 0 && ` · usó ${numero(tarea.tokens)} tokens, ${tarea.turnos} turnos y ${numero(tarea.minutos)} min`}</p>
      {tarea.calificacion && <p className="tenue">Le diste {tarea.calificacion} de 5.{tarea.comentario && ` ${tarea.comentario}`}</p>}
      {antes && c.tareas.length > 1 && <button className="enlace rojo" onClick={() => onQuitar(tarea)}>Quitar tarea</button>}
    </div>
  )
}

function Calificar({ c, onListo }) {
  const [comentario, setComentario] = useState(c.comentario)
  const { ocupado, error, correr } = useAccion()
  const guardar = (sirvio) => correr(async () => { await api('POST', `/corridas/${c.id}/calificar`, { sirvio, comentario }); avisar('Gracias, quedó guardado'); await onListo() })
  const contestada = c.sirvio && c.sirvio !== 'saltar'
  return (
    <Bloque titulo="¿Te sirvió?">
      <Sirvio valor={c.sirvio} disabled={ocupado} onElegir={guardar} />
      {!c.sirvio && c.calificacion && <p className="tenue">Antes le diste {numero(c.calificacion)} de 5 en promedio.</p>}
      {contestada && <div className="junto"><input aria-label="Comentario" placeholder="Por qué (opcional)" maxLength="2000" value={comentario} onChange={(e) => setComentario(e.target.value)} />
        <button disabled={ocupado || comentario === c.comentario} onClick={() => guardar(c.sirvio)}>Guardar</button></div>}
      <Error_ texto={error} />
    </Bloque>
  )
}

const diasCortos = () => ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']

function Semanal({ c, modo, onListo }) {
  const [d, setD] = useState(c.repeticion || { dias: [], hora: '09:00' })
  const { ocupado, error, correr } = useAccion()
  const guardar = (dias) => correr(async () => { const n = await api('POST', `/corridas/${c.id}/repeticion`, { dias, hora: d.hora }); setD(n.repeticion || { ...d, dias: [] }); avisar('Guardado'); onListo(n) })
  const igual = JSON.stringify([c.repeticion?.dias || [], c.repeticion?.hora]) === JSON.stringify([d.dias, d.dias.length ? d.hora : undefined])
  return (
    <details open={Boolean(c.repeticion)}><summary>{c.repeticion ? `Se repite: ${c.repeticion.dias.map((x) => diasCortos()[x]).join(', ')} a las ${c.repeticion.hora}` : 'Repetir cada semana'}</summary>
      <p className="tenue">Ese día, si te sobra uso, {modo === 'automatico' ? 'la propone y empieza sola.' : 'deja lista la propuesta y te avisa. No empieza hasta que la apruebes.'}</p>
      {modo === 'manual' && <p className="nota-estado">Estás en modo Manual: no propone nada hasta que actives Aviso en Ajustes.</p>}
      {c.repeticion?.motivo && <p className="nota-estado">La última vez no se propuso: {c.repeticion.motivo}</p>}
      <div className="dias" role="group" aria-label="Días">{diasCortos().map((n, i) => <button key={n} type="button" aria-pressed={d.dias.includes(i)} className={d.dias.includes(i) ? 'principal' : ''}
        onClick={() => setD({ ...d, dias: d.dias.includes(i) ? d.dias.filter((x) => x !== i) : [...d.dias, i].sort() })}>{n}</button>)}</div>
      <label>Desde las<input type="time" required value={d.hora} onChange={(e) => setD({ ...d, hora: e.target.value })} /></label>
      <Error_ texto={error} />
      <div className="fila suelta botones"><button className="tono" disabled={ocupado || igual} onClick={() => guardar(d.dias)}>Guardar</button>
        {c.repeticion && <button disabled={ocupado} onClick={() => guardar([])}>Dejar de repetir</button>}</div>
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
    const reloj = setInterval(() => { if (!document.hidden) cargar() }, 5000)
    return () => clearInterval(reloj)
  }, [cargar, parado])
  if (!c) return fallo ? <Aviso tipo="error" titulo="No se pudo abrir la corrida" accion={<a className="boton" href="#/historial">Ir al historial</a>}>{fallo}</Aviso> : <Cargando />

  const hacer = async (ruta, cuerpo) => { await api('POST', `/corridas/${c.id}${ruta}`, cuerpo); await Promise.all([cargar(), recargar()]) }
  const refrescar = () => Promise.all([cargar(), recargar()])
  const antes = c.estado === 'borrador' || c.estado === 'propuesta'
  const viva = c.estado === 'aprobada' || c.estado === 'corriendo'
  const cerrando = !viva && c.tareas.some((tarea) => tarea.estado === 'corriendo')
  const reanudable = ['pausada', 'detenida', 'fallida'].includes(c.estado) && c.aprobada && (!c.espacio_id || c.estado === 'pausada') && c.tareas.some((tarea) => ['pausada', 'pendiente'].includes(tarea.estado))
  const k = c.config
  const lista = <Bloque titulo="Tareas" lado={<span className="tenue">{c.tareas_hechas} de {c.tareas_total}</span>}>
    <Tareas c={c} onQuitar={(tarea) => accion.correr(async () => { setC(await api('DELETE', `/corridas/${c.id}/tareas/${tarea.id}`)) })} />
    {antes && <AgregarTarea c={c} onListo={setC} />}</Bloque>
  return (
    <>
      <Cabeza volver={c.espacio_id ? [`#/espacios/${c.espacio_id}`, k.espacio?.nombre || 'Espacio'] : antes || viva ? ['#/', 'Inicio'] : ['#/historial', 'Historial']} sobre={`Corrida #${c.id}`} titulo={recortar(c.objetivo, 110)}
        accion={<Estado de={c.en_fila ? 'en_fila' : c.estado} rechazada={c.rechazada} />}>
        {k.espacio && <p>Es la ronda {k.espacio.ronda} del espacio {k.espacio.nombre}.</p>}
        {c.arregla && <p>Arregla algo que se encontró en la corrida <a href={`#/corrida/${c.arregla.corrida_id}`}>#{c.arregla.corrida_id}</a>.</p>}
        {c.objetivo.length > 110 && <details><summary>Ver el objetivo completo</summary><p className="texto">{c.objetivo}</p></details>}
      </Cabeza>
      {fallo && <Aviso tipo="error" titulo="Los datos pueden estar viejos">{fallo}</Aviso>}
      {cerrando && <Aviso tipo="info" titulo="Cerrando la tarea">El vigilante guarda la sesión antes de terminar. Puede tardar un minuto.</Aviso>}
      <section className="tarjeta" aria-label="Estado de la corrida">
        {c.motivo && <p className="nota-estado">{c.motivo}</p>}
        <div className="fila suelta botones">
          {antes && <button className="principal" disabled={parado} onClick={() => setDialogo('aprobar')}>Aprobar</button>}
          {antes && <button onClick={() => setDialogo('rechazar')}>Rechazar</button>}
          {viva && <button disabled={accion.ocupado} onClick={() => accion.correr(() => hacer('/pausar'))}>Pausar</button>}
          {reanudable && <button className="principal" disabled={parado || cerrando} onClick={() => setDialogo('reanudar')}>{c.estado === 'fallida' ? 'Aprobar otra vez' : 'Reanudar'}</button>}
          {!antes && !c.espacio_id && <button disabled={accion.ocupado} onClick={() => accion.correr(async () => {
            const n = await api('POST', `/corridas/${c.id}/repetir`); await recargar(); ir(`corrida/${n.id}`)
          })}>Repetir</button>}
        </div>
        {parado && (antes || reanudable) && <p className="tenue">Quita el STOP para continuar.</p>}
        <Error_ texto={accion.error} />
        <dl className="datos">
          <Dato nombre="Avance" valor={`${c.tareas_hechas} de ${c.tareas_total}`}>{c.tareas_total === 1 ? 'tarea terminada' : 'tareas terminadas'}</Dato>
          {antes ? <Dato nombre="Agentes" valor={k.agentes.length}>{k.agentes.map((a) => nombreAgente(a.agente)).join(', ')}</Dato>
            : <Dato nombre="Trabajo" valor={`${numero(c.minutos)} min`}>{numero(c.tokens)} tokens</Dato>}
          {antes ? <Dato nombre="Horario" valor={k.horario ? `${k.horario.desde} a ${k.horario.hasta}` : 'Libre'}>{k.horario ? 'solo entonces' : 'a cualquier hora'}</Dato>
            : <Dato nombre="Uso" valor={plural(c.consumo_semanal, 'punto', 'puntos')}>de tu semana, aprox.</Dato>}
          <Dato nombre="Los agentes paran" valor={`${100 - k.topes.reserva_semanal}%`}>de tu semana usada</Dato>
        </dl>
      </section>
      <div className="columnas">
        <div className="columna">
          {antes && lista}
          {c.hallazgos.length > 0 && <Bloque titulo="Lo que entregaron"><ul className="hallazgos">{c.hallazgos.map((h) => <Tarjeta key={h.id} h={h} r={r} conCorrida={false} alCambiar={refrescar} />)}</ul></Bloque>}
          {!antes && lista}
        </div>
        <div className="columna">
          {['terminada', 'fallida'].includes(c.estado) && !c.espacio_id && <Calificar c={c} onListo={refrescar} />}
          {c.pedidos.length > 0 && <Bloque titulo="Pedidos de permiso"><ul className="renglones">{c.pedidos.map((p) => (
            <li key={p.id} className="renglon"><Cara id={p.agente} /><div className="cuerpo"><p className="tenue"><b>{nombreAgente(p.agente)}</b> · {p.estado}</p><p className="texto">{p.texto}</p>{p.respuesta && <p className="tenue">Respondiste: {p.respuesta}</p>}</div></li>))}</ul></Bloque>}
          <Bloque titulo="Notas entre agentes">
            {c.notas.length ? <ul className="notas">{c.notas.map((n) => (
              <li key={n.id} className={`mensaje ${colorAgente(n.agente)}`}><Cara id={n.agente} /><div className="globo-chat"><p className="de"><b>{nombreAgente(n.agente)}</b>{n.para && ` a ${nombreAgente(n.para)}`} · {fecha(n.creada)}</p><p className="texto">{n.texto}</p></div></li>))}</ul>
              : <p className="tenue">{k.comunicacion ? 'Todavía no hay notas.' : 'En esta corrida no se comunican.'}</p>}
          </Bloque>
          <section className="tarjeta plegados">
            <details><summary>Configuración</summary>
              <dl className="lista-datos">
                <dt>Reparto de tokens</dt><dd>{k.agentes.map((a) => `${nombreAgente(a.agente)} ${a.porcentaje}%`).join(', ')}</dd>
                <dt>Reserva semanal</dt><dd>{k.topes.reserva_semanal}%</dd>
                <dt>Tope de 5 horas</dt><dd>{k.topes.tope_cinco_horas}%</dd>
                <dt>Horario</dt><dd>{k.horario ? `${k.horario.desde} a ${k.horario.hasta}` : 'Cualquier hora'}</dd>
                <dt>Se comunican</dt><dd>{k.comunicacion ? `Sí, hasta ${k.tope_notas} notas` : 'No'}</dd>
                <dt>Creada</dt><dd>{fecha(c.creada)}{c.repetida_de && <>, repite la <a href={`#/corrida/${c.repetida_de}`}>#{c.repetida_de}</a></>}</dd>
                {c.iniciada && <><dt>Inició</dt><dd>{fecha(c.iniciada)}</dd></>}
                {c.terminada && <><dt>Terminó</dt><dd>{fecha(c.terminada)}{c.iniciada && `, duró ${duracion(c.terminada - c.iniciada)}`}</dd></>}
                {c.iniciada && <><dt>Uso semanal aproximado</dt><dd>{plural(c.consumo_semanal, 'punto', 'puntos')}. Incluye lo que tú usaste al mismo tiempo.</dd></>}
              </dl></details>
            {!c.rechazada && !c.espacio_id && c.estado !== 'borrador' && r && <Semanal c={c} modo={r.modo} onListo={setC} />}
            {c.tareas.some((tarea) => tarea.memoria) && <details><summary>Lo que ya sabía</summary>
              <p className="tenue">Resumen de corridas anteriores que recibió cada tarea.</p>
              {c.tareas.filter((tarea) => tarea.memoria).map((tarea) => <div key={tarea.id}><p><b>{tarea.titulo}</b></p><pre>{tarea.memoria}</pre></div>)}</details>}
            <details><summary>Bitácora</summary><ul className="bitacora">{c.eventos.map((e) => (
              <li key={e.id}><span className="tenue">{fecha(e.creado)}</span> {e.actor}: {e.tipo.replaceAll('_', ' ')}{e.texto && ` · ${e.texto}`}</li>))}</ul></details>
          </section>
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
        <label>Agente<select value={d.agente} onChange={poner('agente')}>{c.config.agentes.map((a) => <option key={a.agente} value={a.agente}>{nombreAgente(a.agente)}</option>)}</select></label>
        <label>Título<input required maxLength="200" value={d.titulo} onChange={poner('titulo')} /></label>
        <label>Qué debe hacer<textarea required rows="4" maxLength="8000" value={d.encargo} onChange={poner('encargo')} /></label>
        <fieldset><legend>Espera a (opcional)</legend>
          <p className="tenue">Sin marcar nada, el Revisor espera a todos los demás y el resto no espera a nadie.</p>
          {c.tareas.map((tarea) => <label key={tarea.id} className="casilla"><input type="checkbox" checked={d.despues_de.includes(tarea.id)}
            onChange={(e) => setD({ ...d, despues_de: e.target.checked ? [...d.despues_de, tarea.id] : d.despues_de.filter((x) => x !== tarea.id) })} /><span>{tarea.titulo}</span></label>)}
        </fieldset>
        <Error_ texto={error} />
        <button className="tono" disabled={ocupado}>Agregar tarea</button>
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
      <Cabeza sobre="Actividad y resultados" titulo="Historial" />
      <Semana />
      <Bloque titulo="Corridas anteriores">
        {error && <Aviso tipo="error" titulo="No se pudo cargar" accion={<button onClick={() => traer(lista || [])}>Reintentar</button>}>{error}</Aviso>}
        {lista?.length === 0 && <Vacio icono="historial" titulo="Aún no hay corridas" accion={<a className="boton principal" href="#/nueva">Crear la primera</a>}>Aquí quedarán los resultados, su costo aproximado y tus calificaciones.</Vacio>}
        <ul className="cajas">{lista?.map((c) => (
          <li key={c.id}><a href={`#/corrida/${c.id}`}>
            <span className="cuerpo"><span className="titulo">{recortar(c.objetivo, 160)}</span>
              <span className="tenue">#{c.id} · {c.espacio_id ? 'ronda de un espacio' : c.perfil} · {fecha(c.creada)} · {c.tareas_hechas} de {c.tareas_total} tareas{c.calificacion ? ` · ${comoSirvio()[c.sirvio] || `calificación ${numero(c.calificacion)}`}` : ''}</span></span>
            <Estado de={c.en_fila ? 'en_fila' : c.estado} rechazada={c.rechazada} />
          </a></li>))}</ul>
        {ocupado && <Cargando />}
        {lista?.length > 0 && mas && !ocupado && <button className="ver-mas" onClick={() => traer(lista)}>Ver más</button>}
      </Bloque>
    </>
  )
}
