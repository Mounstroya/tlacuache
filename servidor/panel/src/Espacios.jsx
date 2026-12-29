import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { ir } from './App.jsx'
import { Tarjeta } from './Bandeja.jsx'
import Icono from './Iconos.jsx'
import { Aviso, Bloque, Cabeza, Cara, Cargando, Confirmar, Dato, Error_, Vacio, avisar, colorAgente, fecha, nombreAgente, numero, plural, recortar, useAccion } from './util.jsx'

/** La tarea que un espacio tiene en marcha en este momento, según el resumen. */
const enMarcha = (e, r) => r?.corrida?.espacio_id === e.id ? r.corrida.tareas : []
/** Encendido no siempre es trabajando: puede esperar turno, el reinicio del uso o el descanso entre rondas. */
export function EstadoEspacio({ e, r }) {
  const trabaja = enMarcha(e, r).some((tarea) => tarea.estado === 'corriendo') || r?.tambien?.some((tarea) => tarea.espacio_id === e.id && tarea.agente)
  const [texto, clase] = e.estado === 'apagado' ? ['Apagado', ''] : e.estado === 'pausa' ? ['En pausa', 'ambar'] : trabaja ? ['Trabajando', 'verde'] : ['Encendido, en espera', 'azul']
  return <span className={`etiqueta ${clase}`}>{clase && <i className="luz" />}{texto}</span>
}
const papeles = () => ({ coordina: 'Coordina', trabaja: 'Trabaja', critica: 'Critica al final' })
const modosDeIntegrar = () => [['no', 'Nada: la rama se queda en este equipo'], ['pr', 'Abrir un PR y yo lo uno en GitHub'], ['unir', 'Abrir el PR y unirlo si pasan las pruebas']]
const TONO_RAMA = { unido: 'verde', abierto: 'azul', pendiente: 'ambar', choque: 'roja', pruebas: 'roja', rechazado: 'roja' }
const camposDeLimites = () => [
  ['rondas_dia', 'Rondas por día', 1, 48], ['tareas_dia', 'Tareas por día', 3, 200], ['max_encargos', 'Encargos por ronda', 1, 10],
  ['pausa_minutos', 'Minutos de descanso entre rondas', 5, 1440], ['reserva_semanal', 'Reserva semanal para ti (%)', 0, 95], ['tope_cinco_horas', 'Tope de la ventana de 5 horas (%)', 1, 100],
  ['max_turnos', 'Turnos por tarea', 1, 500], ['max_minutos', 'Minutos por tarea', 1, 480]]
const partesDelEspacio = () => [['conversacion', 'Conversación'], ['tablero', 'Tablero'], ['entregado', 'Entregado'], ['ramas', 'Ramas'], ['equipo', 'Equipo'], ['ajustes', 'Ajustes']]

export default function Espacios({ ruta, parte, r, recargar }) {
  if (ruta === 'nuevo') return <><Cabeza volver={['#/espacios', 'Espacios']} sobre="Equipo nuevo" titulo="Crear un espacio" /><div className="tarjeta formulario"><Formulario /></div></>
  return ruta ? <Espacio key={ruta} id={ruta} parte={partesDelEspacio().some(([p]) => p === parte) ? parte : 'conversacion'} r={r} recargar={recargar} /> : <Lista r={r} />
}

function Lista({ r }) {
  const [d, setD] = useState(null)
  const { error, correr } = useAccion()
  const traer = () => correr(async () => setD(await api('GET', '/espacios')))
  useEffect(() => { traer(); const reloj = setInterval(() => { if (!document.hidden) traer() }, 10000); return () => clearInterval(reloj) }, [])
  return (
    <>
      <Cabeza sobre="Equipos que siguen solos" titulo="Espacios" accion={d?.espacios.length > 0 && <a className="boton" href="#/espacios/nuevo"><Icono n="mas" t={18} />Crear otro</a>}>
        Un equipo que platica, se reparte el trabajo y sigue solo, ronda tras ronda. Lo enciendes una vez y se detiene en tus topes.</Cabeza>
      {error && <Aviso tipo="error" titulo={d ? 'Los datos pueden estar viejos' : 'No se pudo cargar'} accion={<button onClick={traer}>Reintentar</button>}>{error}</Aviso>}
      {!d && !error && <Cargando />}
      {d?.espacios.length === 0 && <div className="tarjeta"><Vacio icono="espacios" titulo="Todavía no hay espacios" accion={<a className="boton principal" href="#/espacios/nuevo">Crear un espacio</a>}>
        También puedes pedirle a Claude que lo prepare. Queda apagado hasta que tú lo enciendas aquí.</Vacio></div>}
      <ul className="espacios">{d?.espacios.map((e) => {
        const equipo = [e.coordinador, ...e.equipo, e.critico].filter(Boolean)
        return (
          <li key={e.id} className="tarjeta espacio">
            <div className="fila arriba"><h2>{e.nombre}</h2><EstadoEspacio e={e} r={r} /></div>
            <p className="tenue">{recortar(e.objetivo, 120)}</p>
            <p className="caras">{equipo.map((a) => <Cara key={a} id={a} />)}<span className="oculto">Equipo: {equipo.map(nombreAgente).join(', ')}</span></p>
            <p className="avance-espacio">{e.rondas > 0 && <b>{plural(e.rondas, 'ronda', 'rondas')}. </b>}{e.situacion}</p>
            <a className={e.estado === 'apagado' ? 'boton' : 'boton tono'} href={`#/espacios/${e.id}`}>Entrar al espacio<span className="oculto"> {e.nombre}</span><Icono n="adelante" t={16} /></a>
          </li>)
      })}</ul>
    </>
  )
}

function Espacio({ id, parte, r, recargar }) {
  const [e, setE] = useState(null)
  const [chat, setChat] = useState([])
  const [viejos, setViejos] = useState([])
  const [tarjetas, setTarjetas] = useState([])
  const [fallo, setFallo] = useState('')
  const [dialogo, setDialogo] = useState('')
  const [editado, setEditado] = useState(0)
  const [abierto, setAbierto] = useState(parte === 'ajustes')   // el formulario se carga al abrirlo y ya no se pierde
  const accion = useAccion()
  const traer = useCallback(async () => {
    const eid = encodeURIComponent(id)
    try {
      const [a, b, c] = await Promise.all([api('GET', `/espacios/${eid}`), api('GET', `/espacios/${eid}/mensajes`), api('GET', `/bandeja?limite=50&espacio=${eid}`)])
      setE(a); setChat(b); setTarjetas(c); setFallo('')
    } catch (x) { setFallo(x.message) }
  }, [id])
  useEffect(() => { traer(); const reloj = setInterval(() => { if (!document.hidden) traer() }, 5000); return () => clearInterval(reloj) }, [traer])
  const pestanas = useRef(null)
  useEffect(() => {
    if (parte === 'ajustes') setAbierto(true)
    pestanas.current?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [parte])
  if (!e) return fallo ? <Aviso tipo="error" titulo="No se pudo abrir el espacio" accion={<a className="boton" href="#/espacios">Ver los espacios</a>}>{fallo}</Aviso> : <Cargando />

  const todos = [...viejos.filter((v) => v.id < (chat[0]?.id ?? Infinity)), ...chat]
  const cambiar = () => Promise.all([traer(), recargar()])
  const anteriores = () => accion.correr(async () => setViejos([...await api('GET', `/espacios/${e.id}/mensajes?antes_de=${todos[0].id}`), ...todos]))
  const tareas = enMarcha(e, r)
  const tablero = e.tablero ? <><p className="texto tablon">{e.tablero}</p><p className="tenue">Lo escribió quien coordina, {fecha(e.tablero_en)}.</p></>
    : <p className="tenue">Quien coordina lo llena en la primera ronda: qué se decidió, qué se probó y qué sigue.</p>
  const equipo = (breve) => <ul className="renglones">{e.agentes.map((a) => {
    const suya = tareas.find((tarea) => tarea.agente === a.id && tarea.estado === 'corriendo') || tareas.find((tarea) => tarea.agente === a.id && ['pendiente', 'pausada'].includes(tarea.estado))
    return <li key={a.id} className="renglon"><Cara id={a.id} /><div className="cuerpo">
      <strong>{a.nombre}</strong> <span className="tenue">{papeles()[a.papel]}{a.navega && ' · consulta internet'}{!a.activo && ' · apagado'}</span>
      {suya && <p className={suya.estado === 'corriendo' ? 'ahora' : 'tenue'}>{suya.estado === 'corriendo' ? 'Ahora: ' : 'Le toca: '}{suya.titulo}</p>}
      {!breve && <p className="tenue">{a.descripcion}</p>}</div></li>
  })}</ul>
  return (
    <>
      <Cabeza volver={['#/espacios', 'Espacios']} sobre={e.rondas > 0 ? `Espacio · ${plural(e.rondas, 'ronda', 'rondas')}` : 'Espacio'} titulo={e.nombre}
        accion={<div className="fila suelta">
          {e.estado !== 'encendido' && <button className="principal" disabled={!e.permitido || r?.paro.activo} onClick={() => setDialogo(e.version)}>Encender</button>}
          {e.estado === 'encendido' && !e.corrida_id && e.rondas > 0 && <button disabled={accion.ocupado} onClick={() => accion.correr(async () => { setE(await api('POST', `/espacios/${e.id}/ya`)); avisar('Empieza en cuanto se pueda'); await cambiar() })}>Empezar ya</button>}
          {e.estado !== 'apagado' && <button disabled={accion.ocupado} onClick={() => accion.correr(async () => { setE(await api('POST', `/espacios/${e.id}/apagar`)); avisar('Espacio apagado'); await cambiar() })}>Apagar</button>}
        </div>}>{recortar(e.objetivo, 200)}</Cabeza>
      {fallo && <Aviso tipo="error" titulo="Los datos pueden estar viejos">{fallo}</Aviso>}
      <Error_ texto={accion.error} />
      <section className="tarjeta situacion" aria-label="Estado del espacio">
        <EstadoEspacio e={e} r={r} />
        <p className={e.estado === 'pausa' ? 'nota-estado' : ''} role="status">{e.situacion}</p>
        {e.corrida_id && <a className="enlace" href={`#/corrida/${e.corrida_id}`}>Ver la ronda en marcha<Icono n="adelante" t={16} /></a>}
        {e.estado !== 'encendido' && !e.permitido && <p className="tenue">Para encenderlo, el archivo de topes del equipo debe llevar «automatico_permitido» en true y el vigilante estar conectado.</p>}
        {e.estado !== 'encendido' && r?.paro.activo && <p className="tenue">Quita el STOP para encenderlo.</p>}
        <dl className="datos">
          <Dato nombre="Rondas hoy" valor={numero(e.hoy.rondas)}>de {e.limites.rondas_dia} por día</Dato>
          <Dato nombre="Tareas hoy" valor={numero(e.hoy.tareas)}>de {e.limites.tareas_dia} por día</Dato>
          <Dato nombre="Uso hoy" valor={plural(e.hoy.puntos, 'punto', 'puntos')}>de tu semana, aprox.</Dato>
          <Dato nombre="Equipo" valor={plural(e.agentes.length, 'agente', 'agentes')}>coordina {nombreAgente(e.coordinador)}</Dato>
        </dl>
      </section>
      <nav className="pestanas" ref={pestanas} aria-label="Partes del espacio">{partesDelEspacio().filter(([p]) => p !== 'ramas' || e.integrar !== 'no' || e.integraciones.length > 0).map(([p, nombre]) =>
        <a key={p} href={`#/espacios/${e.id}/${p}`} aria-current={parte === p ? 'true' : undefined}>{nombre}{p === 'entregado' && tarjetas.length > 0 && <span className="cuenta">{tarjetas.length}</span>}</a>)}</nav>
      <div className="con-lado">
        <div>
          <Bloque titulo="Conversación del equipo" className={parte === 'conversacion' ? 'charla' : 'charla escondida'}>
            <Chat visible={parte === 'conversacion'} lista={todos} e={e} onAnteriores={todos.length >= 60 && todos[0].id > 1 ? anteriores : null} ocupado={accion.ocupado} />
            <Escribir e={e} onListo={setChat} />
          </Bloque>
          {parte === 'tablero' && <Bloque titulo="Tablero">{tablero}</Bloque>}
          <Bloque titulo="Entregado" className={parte === 'entregado' ? '' : 'escondida'}>
            {tarjetas.length === 0 && <Vacio titulo="Nada por decidir">Aquí aparecen las tarjetas nuevas de este equipo. Con «Sí, háganlo» se lo pides en la siguiente ronda.</Vacio>}
            <ul className="hallazgos">{tarjetas.map((h) => <Tarjeta key={h.id} h={h} r={r} alCambiar={cambiar} />)}</ul>
          </Bloque>
          {parte === 'ramas' && <Bloque titulo="Ramas y PR">
            {!e.integraciones.length && <Vacio titulo="Todavía no hay ramas">Cuando un agente termine un cambio en {e.repo}, aquí ves si se unió y su PR en GitHub.</Vacio>}
            <ul className="hallazgos">{e.integraciones.map((x) => <li key={x.tarea_id} className="hallazgo"><div className="cuerpo">
              <div className="fila suelta"><span className={`etiqueta ${TONO_RAMA[x.estado] || ''}`}>{x.nombre}</span><b>{nombreAgente(x.agente)}</b></div>
              <p>{recortar(x.titulo, 160)}</p>
              <p className="tenue"><a href={`#/corrida/${x.corrida_id}`}>Tarea {x.tarea_id}</a> · {fecha(x.actualizada)}{x.url && <> · <a href={x.url} target="_blank" rel="noopener noreferrer">Ver el PR</a></>}</p>
              {x.detalle && <details><summary>Qué pasó</summary><p className="texto">{x.detalle}</p></details>}</div></li>)}</ul></Bloque>}
          {parte === 'equipo' && <Bloque titulo="Equipo">{equipo(false)}</Bloque>}
          {abierto && <Bloque titulo="Ajustes del espacio" className={parte === 'ajustes' ? '' : 'escondida'}>
            <Formulario key={editado} e={e} onDeshacer={() => setEditado(editado + 1)}
              onListo={async () => { avisar('Espacio guardado'); await cambiar(); setEditado(editado + 1) }} /></Bloque>}
        </div>
        <aside className="lado" aria-label="Tablero y equipo">
          {parte !== 'tablero' && <Bloque titulo="Tablero">{tablero}</Bloque>}
          {parte !== 'equipo' && <Bloque titulo="Equipo">{equipo(true)}</Bloque>}
        </aside>
      </div>
      {dialogo && <Confirmar titulo={`Encender «${e.nombre}»`} boton="Encender" onCerrar={() => setDialogo('')}
        onConfirmar={async (clave) => { await api('POST', `/espacios/${e.id}/encender`, { clave, version: dialogo }); avisar('Espacio encendido'); await cambiar() }}>
        <p>Trabaja sin pedirte permiso en cada ronda: hasta {plural(e.limites.rondas_dia, 'ronda', 'rondas')} y {e.limites.tareas_dia} tareas por día.</p>
        <p>Se detiene si tu semana llega a {100 - e.topes.reserva_semanal}% usado, contando lo tuyo. Si se llena la ventana de 5 horas, espera y sigue al reiniciarse.</p>
        <p className="tenue">Vale solo para este espacio y tal como está. {e.integrar === 'no' ? 'Nada se publica ni se envía: llega a tu bandeja.' : e.integrar === 'pr' ? `Cada cambio que pase las pruebas abre un PR en GitHub, en el repo ${e.repo}. Tú decides cuáles unir.` : `Los cambios que pasen las pruebas se unen solos a la rama principal de ${e.repo} en GitHub.`}</p></Confirmar>}
    </>
  )
}

function Chat({ lista, e, onAnteriores, ocupado, visible }) {
  const caja = useRef(null)
  const abajo = useRef(true)
  const ultimo = lista.at(-1)?.id
  useEffect(() => { if (visible && abajo.current && caja.current) caja.current.scrollTop = caja.current.scrollHeight }, [ultimo, visible])
  if (!lista.length) return <Vacio icono="espacios" titulo="Aún no platican">Cuando lo enciendas, aquí lees lo que se dicen y en qué no están de acuerdo.</Vacio>
  const quien = (id) => e.agentes.find((a) => a.id === id)?.nombre || (id === 'persona' ? 'ti' : nombreAgente(id))
  let ronda = null
  return (
    <div className="chat" ref={caja} tabIndex="0" role="log" aria-label="Conversación del equipo"
      onScroll={(x) => { const c = x.currentTarget; if (c.clientHeight) abajo.current = c.scrollHeight - c.scrollTop - c.clientHeight < 60 }}>
      {onAnteriores && <button className="chico" disabled={ocupado} onClick={onAnteriores}>Ver anteriores</button>}
      {lista.map((m) => {
        const mio = m.tipo === 'persona'
        const separa = m.ronda && m.ronda !== ronda && !mio
        if (separa) ronda = m.ronda
        return [separa && <p key={`r${m.id}`} className="corte"><span>Ronda {m.ronda}</span></p>,
          m.tipo === 'sistema' ? <p key={m.id} className="corte nota-estado">{m.texto}</p>
            : <div key={m.id} className={`mensaje ${mio ? 'mio' : colorAgente(m.autor)}`}>
              {!mio && <Cara id={m.autor} />}
              <div className="globo-chat">
                <p className="de"><b>{mio ? 'Tú' : quien(m.autor)}</b>{m.tipo === 'encargo' ? ` le encarga a ${quien(m.para)}` : m.tipo === 'entrega' ? ' entregó' : m.para ? ` a ${quien(m.para)}` : ''} <span>· {fecha(m.creado)}</span></p>
                {m.texto.length > 420 ? <details><summary>{m.texto.slice(0, 280)}…</summary><p className="texto">{m.texto}</p></details> : <p className="texto">{m.texto}</p>}
                {mio && !m.corrida_id && <p className="de">Lo leen en la siguiente ronda</p>}</div></div>]
      })}
    </div>
  )
}

function Escribir({ e, onListo }) {
  const [texto, setTexto] = useState('')
  const { ocupado, error, correr } = useAccion()
  return (
    <form className="escribir" onSubmit={(x) => { x.preventDefault(); correr(async () => { onListo(await api('POST', `/espacios/${e.id}/mensajes`, { texto })); setTexto('') }) }}>
      <div className="junto"><textarea aria-label="Escríbele al equipo" aria-describedby="para-la-siguiente" rows="2" required maxLength="4000" value={texto} onChange={(x) => setTexto(x.target.value)} placeholder="Escríbele al equipo…" />
        <button className="principal" disabled={ocupado || !texto.trim()}>{ocupado ? 'Enviando…' : 'Enviar'}</button></div>
      <p className="tenue" id="para-la-siguiente">Es una instrucción para la siguiente ronda.</p>
      <Error_ texto={error} />
    </form>
  )
}

function Formulario({ e, onListo, onDeshacer }) {
  const [cat, setCat] = useState(null)
  const [f, setF] = useState(e && { ...e, critico: e.critico || '', repo: e.repo || '', integrar: e.integrar || 'no', modelos: e.modelos || [] })
  const carga = useAccion()
  const envio = useAccion()
  const cargar = () => carga.correr(async () => {
    const [c, d] = await Promise.all([api('GET', '/catalogo'), e ? null : api('GET', '/espacios')])
    setCat({ agentes: c.agentes.filter((a) => a.activo), repos: c.repos.filter((x) => x.activo), modelos: c.modelos || [], paraQue: c.para_que || {} })
    const hay = (id) => c.agentes.some((a) => a.id === id && a.activo) ? id : ''
    if (!e) setF({ nombre: '', objetivo: '', contexto: '', repo: '', integrar: 'no', coordinador: hay('directora'), equipo: [], modelos: [], critico: hay('cliente_dificil'), limites: d.iniciales })
  })
  useEffect(() => { cargar() }, [])
  if (carga.error) return <Aviso tipo="error" titulo="No se pudo preparar" accion={<button onClick={cargar}>Reintentar</button>}>{carga.error}</Aviso>
  if (!cat || !f) return <Cargando />
  const poner = (k) => (x) => setF({ ...f, [k]: x.target.value, ...(['coordinador', 'critico'].includes(k) && { equipo: f.equipo.filter((a) => a !== x.target.value) }) })
  const enviar = (x) => {
    x.preventDefault()
    envio.correr(async () => {
      const { nombre, objetivo, contexto, coordinador, equipo, critico, repo } = f
      const d = await api('POST', e ? `/espacios/${e.id}` : '/espacios', { nombre, objetivo, contexto, coordinador, equipo, critico: critico || null, repo: repo || null, integrar: repo ? f.integrar : 'no', modelos: f.modelos,
        limites: Object.fromEntries(camposDeLimites().map(([k]) => [k, Number(f.limites[k])])) })
      if (onListo) await onListo(); else ir(`espacios/${d.id}`)
    })
  }
  const opciones = (otro) => cat.agentes.filter((a) => a.id !== otro).map((a) => <option key={a.id} value={a.id}>{a.nombre}</option>)
  return (
    <form onSubmit={enviar}>
      {e && e.estado !== 'apagado' && <Aviso tipo="alerta" titulo="Está encendido">Si cambias algo más que el nombre, se apaga y corta la ronda en marcha. Después lo enciendes otra vez.</Aviso>}
      <label>Nombre<input required maxLength="60" value={f.nombre} onChange={poner('nombre')} /></label>
      <label>Qué quieres lograr<textarea required rows="3" maxLength="4000" value={f.objetivo} onChange={poner('objetivo')} placeholder="Diez conversaciones de venta con talleres de Puebla en enero." /></label>
      <label>Lo que deben saber<span className="tenue">Qué vendes, precios que se pueden decir, qué ya probaste. No pongas claves.</span>
        <textarea rows="6" maxLength="12000" value={f.contexto} onChange={poner('contexto')} /></label>
      <div className="pareja"><label>Quién coordina<select required value={f.coordinador} onChange={poner('coordinador')}><option value="">Elige</option>{opciones(f.critico)}</select></label>
        <label>Quién critica (opcional)<select value={f.critico} onChange={poner('critico')}><option value="">Nadie</option>{opciones(f.coordinador)}</select></label></div>
      <fieldset><legend>Quiénes trabajan</legend>
        <div className="opciones">{cat.agentes.filter((a) => a.id !== f.coordinador && a.id !== f.critico).map((a) => <label key={a.id} className="opcion">
          <input type="checkbox" checked={f.equipo.includes(a.id)} onChange={(x) => setF({ ...f, equipo: x.target.checked ? [...f.equipo, a.id] : f.equipo.filter((y) => y !== a.id) })} />
          <Cara id={a.id} /><span><b>{a.nombre}</b><span className="tenue">{a.descripcion}</span></span></label>)}</div></fieldset>
      <fieldset><legend>Modelos que puede elegir quien coordina</legend>
        <p className="tenue">Marca varios y en cada tarea sugerirá el que convenga, por ejemplo uno más capaz para hacer pruebas, y dirá por qué. Sin marcar, cada agente usa el suyo.</p>
        <div className="opciones">{[...new Set([...cat.modelos, ...f.modelos])].map((m) => <label key={m} className="opcion">
          <input type="checkbox" checked={f.modelos.includes(m)} onChange={(x) => setF({ ...f, modelos: x.target.checked ? [...f.modelos, m] : f.modelos.filter((y) => y !== m) })} />
          <span><b>{m}</b><span className="tenue">{cat.paraQue[m]}</span></span></label>)}</div></fieldset>
      <label>Repo (opcional)<span className="tenue">Quien consulta internet no lo recibe.</span>
        <select value={f.repo} onChange={poner('repo')}><option value="">Ninguno</option>{cat.repos.map((x) => <option key={x.nombre}>{x.nombre}</option>)}</select></label>
      {f.repo && <label>Qué pasa con cada cambio terminado<span className="tenue">Lo hace el integrador, un programa aparte que se instala una vez. Los agentes nunca ven la clave de GitHub.</span>
        <select value={f.integrar} onChange={poner('integrar')}>{modosDeIntegrar().map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></label>}
      <details><summary>Límites</summary>
        <p className="tenue">Los cuatro últimos nunca pasan de los generales, que están en Ajustes.{e && ` Hoy se aplican: reserva de ${e.topes.reserva_semanal}%, ventana de 5 horas hasta ${e.topes.tope_cinco_horas}%, ${e.topes.max_turnos} turnos y ${e.topes.max_minutos} minutos.`}</p>
        {camposDeLimites().map(([k, n, min, max]) => <label key={k} className="fila limite"><span>{n}</span>
          <input type="number" required min={min} max={max} value={f.limites[k]} onChange={(x) => setF({ ...f, limites: { ...f.limites, [k]: x.target.value } })} /></label>)}</details>
      <Error_ texto={envio.error} />
      <div className="fila suelta botones"><button className="principal" disabled={envio.ocupado || !f.equipo.length || !f.coordinador}>{envio.ocupado ? 'Guardando…' : e ? 'Guardar' : 'Crear apagado'}</button>
        {e ? <button type="button" disabled={envio.ocupado} onClick={onDeshacer}>Deshacer cambios</button> : <a className="boton" href="#/espacios">Cancelar</a>}</div>
    </form>
  )
}
