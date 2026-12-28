import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { ir } from './App.jsx'
import { Tarjeta } from './Bandeja.jsx'
import { Aviso, Confirmar, Error_, Vacio, fecha, numero, useAccion } from './util.jsx'

const ESTADOS = { apagado: ['Apagado', ''], encendido: ['Encendido', 'e-terminada'], pausa: ['En pausa', 'e-pausada'] }
const Estado = ({ de }) => <span className={`estado ${ESTADOS[de][1]}`}>{ESTADOS[de][0]}</span>
const PAPELES = { coordina: 'Coordina', trabaja: 'Trabaja', critica: 'Critica al final' }
const LIMITES = [
  ['rondas_dia', 'Rondas por día', 1, 48], ['tareas_dia', 'Tareas por día', 3, 200], ['max_encargos', 'Encargos por ronda', 1, 10],
  ['pausa_minutos', 'Minutos de descanso entre rondas', 5, 1440], ['reserva_semanal', 'Reserva semanal para ti (%)', 0, 95], ['tope_cinco_horas', 'Tope de la ventana de 5 horas (%)', 1, 100],
  ['max_turnos', 'Turnos por tarea', 1, 500], ['max_minutos', 'Minutos por tarea', 1, 480]]
const plural = (n, una, varias) => `${numero(n)} ${n === 1 ? una : varias}`
const gastado = (h) => `Hoy: ${plural(h.rondas, 'ronda', 'rondas')}, ${plural(h.tareas, 'tarea', 'tareas')} y cerca de ${plural(h.puntos, 'punto', 'puntos')} de tu semana.`

export default function Espacios({ ruta, r, recargar }) {
  if (ruta === 'nuevo') return <Formulario />
  return ruta ? <Espacio key={ruta} id={ruta} r={r} recargar={recargar} /> : <Lista />
}

function Lista() {
  const [d, setD] = useState(null)
  const { error, correr } = useAccion()
  const traer = () => correr(async () => setD(await api('GET', '/espacios')))
  useEffect(() => { traer(); const t = setInterval(() => { if (!document.hidden) traer() }, 10000); return () => clearInterval(t) }, [])
  return (
    <>
      <div className="fila arriba"><h1>Espacios</h1>{d?.espacios.length > 0 && <a className="boton" href="#/espacios/nuevo">Crear otro</a>}</div>
      <p className="angosta">Un equipo que platica, se reparte el trabajo y sigue solo, ronda tras ronda. Lo enciendes una vez y se detiene en tus topes.</p>
      {error && <Aviso tipo="error" titulo="No se pudo cargar" accion={<button onClick={traer}>Reintentar</button>}>{error}</Aviso>}
      {!d && !error && <p className="tenue">Cargando…</p>}
      {d?.espacios.length === 0 && <Vacio titulo="Todavía no hay espacios" accion={<a className="boton principal" href="#/espacios/nuevo">Crear un espacio</a>}>
        También puedes pedirle a Claude que lo prepare. Queda apagado hasta que tú lo enciendas aquí.</Vacio>}
      <ul className="lista angosta">{d?.espacios.map((e) => (
        <li key={e.id} className="renglon"><a href={`#/espacios/${e.id}`}>
          <span className="fila arriba"><span className="titulo">{e.nombre}</span><Estado de={e.estado} /></span>
          <span className="tenue">{e.situacion}</span></a></li>))}</ul>
    </>
  )
}

function Espacio({ id, r, recargar }) {
  const [e, setE] = useState(null)
  const [chat, setChat] = useState([])
  const [viejos, setViejos] = useState([])
  const [tarjetas, setTarjetas] = useState([])
  const [fallo, setFallo] = useState('')
  const [dialogo, setDialogo] = useState('')
  const [editar, setEditar] = useState(false)
  const accion = useAccion()
  const traer = useCallback(async () => {
    const eid = encodeURIComponent(id)
    try {
      const [a, b, c] = await Promise.all([api('GET', `/espacios/${eid}`), api('GET', `/espacios/${eid}/mensajes`), api('GET', `/bandeja?limite=50&espacio=${eid}`)])
      setE(a); setChat(b); setTarjetas(c); setFallo('')
    } catch (x) { setFallo(x.message) }
  }, [id])
  useEffect(() => { traer(); const t = setInterval(() => { if (!document.hidden) traer() }, 5000); return () => clearInterval(t) }, [traer])
  if (!e) return fallo ? <Aviso tipo="error" titulo="No se pudo abrir el espacio" accion={<a className="boton" href="#/espacios">Ver los espacios</a>}>{fallo}</Aviso> : <p className="tenue">Cargando…</p>
  if (editar) return <Formulario e={e} onListo={() => { setEditar(false); traer() }} />

  const todos = [...viejos.filter((v) => v.id < (chat[0]?.id ?? Infinity)), ...chat]
  const cambiar = () => Promise.all([traer(), recargar()])
  const anteriores = () => accion.correr(async () => setViejos([...await api('GET', `/espacios/${e.id}/mensajes?antes_de=${todos[0].id}`), ...todos]))
  return (
    <>
      <p className="tenue"><a href="#/espacios">Espacios</a></p>
      <div className="fila arriba"><h1>{e.nombre}</h1><Estado de={e.estado} /></div>
      {fallo && <Aviso tipo="error" titulo="Los datos pueden estar viejos">{fallo}</Aviso>}
      <p className={e.estado === 'pausa' ? 'grande nota-estado' : 'grande'} role="status">{e.situacion}</p>
      <p className="tenue">{gastado(e.hoy)}{e.corrida_id && <> <a href={`#/corrida/${e.corrida_id}`}>Ver la ronda en marcha</a></>}</p>
      <div className="fila acciones">
        {e.estado !== 'encendido' && <button className="principal" disabled={!e.permitido || r?.paro.activo} onClick={() => setDialogo(e.version)}>Encender</button>}
        {e.estado !== 'apagado' && <button className="suave" disabled={accion.ocupado} onClick={() => accion.correr(async () => { setE(await api('POST', `/espacios/${e.id}/apagar`)); await cambiar() })}>Apagar</button>}
        <button className="suave" onClick={() => setEditar(true)}>Editar</button>
      </div>
      {e.estado !== 'encendido' && !e.permitido && <p className="tenue">Para encenderlo, el archivo de topes del equipo debe llevar «automatico_permitido» en true y el vigilante estar conectado.</p>}
      {e.estado !== 'encendido' && r?.paro.activo && <p className="tenue">Quita el STOP para encenderlo.</p>}
      <Error_ texto={accion.error} />
      <div className="columnas">
        <section>
          <h2>Conversación</h2>
          <Chat lista={todos} e={e} onAnteriores={todos.length >= 60 && todos[0].id > 1 ? anteriores : null} ocupado={accion.ocupado} />
          <Escribir e={e} onListo={setChat} />
        </section>
        <div>
          <section>
            <h2>Tablero</h2>
            {e.tablero ? <div className="tarjeta"><p className="texto tablon">{e.tablero}</p><p className="tenue">Lo escribió quien coordina, {fecha(e.tablero_en)}.</p></div>
              : <p className="tenue">Quien coordina lo llena en la primera ronda: qué se decidió, qué se probó y qué sigue.</p>}
          </section>
          <section>
            <h2>Lo entregado</h2>
            {tarjetas.length === 0 && <p className="tenue">Aquí aparecen las tarjetas nuevas de este equipo. Usarlas o descartarlas le enseña qué te sirve.</p>}
            <ul className="lista">{tarjetas.map((h) => <Tarjeta key={h.id} h={h} r={r} alCambiar={cambiar} />)}</ul>
          </section>
          <section>
            <h2>Equipo</h2>
            <ul>{e.agentes.map((a, i) => <li key={a.id} className="miembro"><Cara i={i} nombre={a.nombre} /><div>
              <b>{a.nombre}</b> <span className="tenue">{PAPELES[a.papel]}{a.navega && ' · consulta internet'}{!a.activo && ' · apagado'}</span><p className="tenue">{a.descripcion}</p></div></li>)}</ul>
          </section>
          <details><summary>Objetivo y límites</summary>
            <p className="texto">{e.objetivo}</p>{e.contexto && <p className="texto tenue">{e.contexto}</p>}
            <dl><dt>Repo</dt><dd>{e.repo || 'Ninguno'}</dd>{LIMITES.map(([k, n]) => <div key={k}><dt>{n}</dt><dd>{e.topes[k] ?? e.limites[k]}</dd></div>)}</dl></details>
        </div>
      </div>
      {dialogo && <Confirmar titulo={`Encender «${e.nombre}»`} boton="Encender" onCerrar={() => setDialogo('')}
        onConfirmar={async (clave) => { await api('POST', `/espacios/${e.id}/encender`, { clave, version: dialogo }); await cambiar() }}>
        <p>Trabaja sin pedirte permiso en cada ronda: hasta {plural(e.limites.rondas_dia, 'ronda', 'rondas')} y {e.limites.tareas_dia} tareas por día.</p>
        <p>Se detiene si tu semana llega a {100 - e.topes.reserva_semanal}% usado, contando lo tuyo. Si se llena la ventana de 5 horas, espera y sigue al reiniciarse.</p>
        <p className="tenue">Vale solo para este espacio y tal como está. Nada se publica ni se envía: llega a tu bandeja.</p></Confirmar>}
    </>
  )
}

const Cara = ({ i, nombre }) => <span className={`cara c-${i % 8}`} aria-hidden="true">{nombre.slice(0, 1)}</span>

function Chat({ lista, e, onAnteriores, ocupado }) {
  const caja = useRef(null)
  const abajo = useRef(true)
  const ultimo = lista.at(-1)?.id
  useEffect(() => { if (abajo.current && caja.current) caja.current.scrollTop = caja.current.scrollHeight }, [ultimo])
  if (!lista.length) return <Vacio titulo="Aún no platican">Cuando lo enciendas, aquí lees lo que se dicen y en qué no están de acuerdo.</Vacio>
  const quien = (id) => e.agentes.find((a) => a.id === id)?.nombre || (id === 'persona' ? 'ti' : id)
  let ronda = null
  return (
    <div className="chat" ref={caja} tabIndex="0" role="log" aria-label="Conversación del equipo"
      onScroll={(x) => { const c = x.currentTarget; abajo.current = c.scrollHeight - c.scrollTop - c.clientHeight < 60 }}>
      {onAnteriores && <button className="suave" disabled={ocupado} onClick={onAnteriores}>Ver anteriores</button>}
      {lista.map((m) => {
        const i = e.agentes.findIndex((a) => a.id === m.autor)
        const separa = m.ronda && m.ronda !== ronda && m.tipo !== 'persona'
        if (separa) ronda = m.ronda
        return [separa && <p key={`r${m.id}`} className="corte">Ronda {m.ronda}</p>,
          m.tipo === 'sistema' ? <p key={m.id} className="corte nota-estado">{m.texto}</p>
            : <div key={m.id} className={`mensaje ${m.tipo === 'persona' ? 'mio' : `c-${i < 0 ? 'x' : i % 8}`}`}>
              <p className="de"><b>{m.tipo === 'persona' ? 'Tú' : quien(m.autor)}</b>{m.tipo === 'encargo' ? ` le encarga a ${quien(m.para)}` : m.tipo === 'entrega' ? ' entregó' : m.para ? ` a ${quien(m.para)}` : ''} <span>{fecha(m.creado)}</span></p>
              {m.texto.length > 420 ? <details><summary>{m.texto.slice(0, 280)}…</summary><p className="texto">{m.texto}</p></details> : <p className="texto">{m.texto}</p>}
              {m.tipo === 'persona' && !m.corrida_id && <p className="de">Lo leen en la siguiente ronda</p>}</div>]
      })}
    </div>
  )
}

function Escribir({ e, onListo }) {
  const [texto, setTexto] = useState('')
  const { ocupado, error, correr } = useAccion()
  return (
    <form className="escribir" onSubmit={(x) => { x.preventDefault(); correr(async () => { onListo(await api('POST', `/espacios/${e.id}/mensajes`, { texto })); setTexto('') }) }}>
      <label>Escríbele al equipo<textarea rows="3" required maxLength="4000" value={texto} onChange={(x) => setTexto(x.target.value)} placeholder="Enfóquense en talleres. No hablen de precios." /></label>
      <Error_ texto={error} />
      <div className="fila"><button className="principal" disabled={ocupado || !texto.trim()}>{ocupado ? 'Enviando…' : 'Enviar'}</button>
        <span className="tenue">Es una instrucción para la siguiente ronda.</span></div>
    </form>
  )
}

function Formulario({ e, onListo }) {
  const [cat, setCat] = useState(null)
  const [f, setF] = useState(e && { ...e, critico: e.critico || '', repo: e.repo || '' })
  const carga = useAccion()
  const envio = useAccion()
  const cargar = () => carga.correr(async () => {
    const [c, d] = await Promise.all([api('GET', '/catalogo'), e ? null : api('GET', '/espacios')])
    setCat({ agentes: c.agentes.filter((a) => a.activo), repos: c.repos.filter((x) => x.activo) })
    const hay = (id) => c.agentes.some((a) => a.id === id && a.activo) ? id : ''
    if (!e) setF({ nombre: '', objetivo: '', contexto: '', repo: '', coordinador: hay('directora'), equipo: [], critico: hay('cliente_dificil'), limites: d.iniciales })
  })
  useEffect(() => { cargar() }, [])
  if (carga.error) return <Aviso tipo="error" titulo="No se pudo preparar" accion={<button onClick={cargar}>Reintentar</button>}>{carga.error}</Aviso>
  if (!cat || !f) return <p className="tenue">Cargando…</p>
  const poner = (k) => (x) => setF({ ...f, [k]: x.target.value, ...(['coordinador', 'critico'].includes(k) && { equipo: f.equipo.filter((a) => a !== x.target.value) }) })
  const enviar = (x) => {
    x.preventDefault()
    envio.correr(async () => {
      const { nombre, objetivo, contexto, coordinador, equipo, critico, repo } = f
      const d = await api('POST', e ? `/espacios/${e.id}` : '/espacios', { nombre, objetivo, contexto, coordinador, equipo, critico: critico || null, repo: repo || null,
        limites: Object.fromEntries(LIMITES.map(([k]) => [k, Number(f.limites[k])])) })
      if (onListo) onListo(); else ir(`espacios/${d.id}`)
    })
  }
  const opciones = (otro) => cat.agentes.filter((a) => a.id !== otro).map((a) => <option key={a.id} value={a.id}>{a.nombre}</option>)
  return (
    <form className="nueva" onSubmit={enviar}>
      <h1>{e ? `Editar «${e.nombre}»` : 'Crear un espacio'}</h1>
      {e && e.estado !== 'apagado' && <Aviso tipo="alerta" titulo="Está encendido">Si cambias algo más que el nombre, se apaga y corta la ronda en marcha. Después lo enciendes otra vez.</Aviso>}
      <label>Nombre<input required maxLength="60" value={f.nombre} onChange={poner('nombre')} /></label>
      <label>Qué quieres lograr<textarea required rows="3" maxLength="4000" value={f.objetivo} onChange={poner('objetivo')} placeholder="Diez conversaciones de venta con talleres de Puebla en enero." /></label>
      <label>Lo que deben saber<span className="tenue">Qué vendes, precios que se pueden decir, qué ya probaste. No pongas claves.</span>
        <textarea rows="6" maxLength="12000" value={f.contexto} onChange={poner('contexto')} /></label>
      <label>Quién coordina<select required value={f.coordinador} onChange={poner('coordinador')}><option value="">Elige</option>{opciones(f.critico)}</select></label>
      <fieldset><legend>Quiénes trabajan</legend>
        {cat.agentes.filter((a) => a.id !== f.coordinador && a.id !== f.critico).map((a) => <label key={a.id} className="casilla">
          <input type="checkbox" checked={f.equipo.includes(a.id)} onChange={(x) => setF({ ...f, equipo: x.target.checked ? [...f.equipo, a.id] : f.equipo.filter((y) => y !== a.id) })} />
          <span>{a.nombre}<span className="tenue">{a.descripcion}</span></span></label>)}</fieldset>
      <label>Quién critica (opcional)<select value={f.critico} onChange={poner('critico')}><option value="">Nadie</option>{opciones(f.coordinador)}</select></label>
      <label>Repo (opcional)<span className="tenue">Quien consulta internet no lo recibe.</span>
        <select value={f.repo} onChange={poner('repo')}><option value="">Ninguno</option>{cat.repos.map((x) => <option key={x.nombre}>{x.nombre}</option>)}</select></label>
      <details><summary>Límites</summary>
        <p className="tenue">Los cuatro últimos nunca pasan de los generales, que están en Ajustes.</p>
        {LIMITES.map(([k, n, min, max]) => <label key={k} className="fila limite-espacio"><span>{n}</span>
          <input type="number" required min={min} max={max} value={f.limites[k]} onChange={(x) => setF({ ...f, limites: { ...f.limites, [k]: x.target.value } })} /></label>)}</details>
      <Error_ texto={envio.error} />
      <div className="fila"><button className="principal" disabled={envio.ocupado || !f.equipo.length || !f.coordinador}>{envio.ocupado ? 'Guardando…' : e ? 'Guardar' : 'Crear apagado'}</button>
        {e ? <button type="button" className="suave" onClick={onListo}>Cancelar</button> : <a className="boton suave" href="#/espacios">Cancelar</a>}</div>
    </form>
  )
}
