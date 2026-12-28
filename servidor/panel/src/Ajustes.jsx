import { useEffect, useState } from 'react'
import { api } from './api.js'
import Avisos from './Avisos.jsx'
import { Aviso, Confirmar, Error_, useAccion } from './util.jsx'

const NOMBRES = {
  reserva_semanal: 'Reserva semanal (%)', tope_cinco_horas: 'Tope en 5 horas (%)', max_turnos: 'Turnos por tarea',
  max_minutos: 'Minutos por tarea', tope_notas: 'Notas por corrida',
}
const CAMPOS = {
  ...NOMBRES, nombre: 'Nombre', descripcion: 'Descripción', instrucciones: 'Instrucciones', modelo: 'Modelo', herramientas: 'Herramientas',
  activo: 'Activo', modo: 'Modo', horario: 'Horario', agentes: 'Agentes', id: 'Identificador',
}
const mostrar = (v) => v == null || v === '' ? 'nada' : v === true ? 'sí' : v === false ? 'no'
  : Array.isArray(v) ? v.map((x) => typeof x === 'object' ? `${x.agente} ${x.porcentaje}%` : x).join(', ')
    : typeof v === 'object' ? `${v.desde} a ${v.hasta}` : String(v)

export const Diferencias = ({ cambios }) => (
  <dl className="diferencias">{cambios.map((c) => <div key={c.campo}><dt>{CAMPOS[c.campo] || c.campo}</dt><dd><del>{mostrar(c.antes)}</del> <ins>{mostrar(c.despues)}</ins></dd></div>)}</dl>
)

export default function Ajustes({ r, recargar, onSalir }) {
  const [cat, setCat] = useState(null)
  const [pide, setPide] = useState(null)
  const carga = useAccion()
  const salida = useAccion()
  const traer = () => carga.correr(async () => setCat(await api('GET', '/catalogo')))
  useEffect(() => { traer() }, [])

  // Si el cambio afloja una protección, el servidor lo rechaza y aquí se pide la contraseña.
  const guardar = async (tipo, cambio) => {
    const listo = async () => { await traer(); await recargar() }
    try { await api('POST', '/configuracion', { tipo, cambio }); await listo(); return true } catch (e) {
      if (e.clave !== 'requiere_clave') throw e
      setPide({ texto: e.message, seguir: async (clave) => { await api('POST', '/configuracion', { tipo, cambio, clave }); await listo() } })
      return false
    }
  }

  if (!cat) return carga.error ? <Aviso tipo="error" titulo="No se pudieron cargar los ajustes" accion={<button onClick={traer}>Reintentar</button>}>{carga.error}</Aviso> : <p className="tenue">Cargando…</p>
  return (
    <>
      <h1>Ajustes</h1>
      <div className="columnas parejas">
        <div>
          <Avisos />
          <Limites key={JSON.stringify(cat.limites)} limites={cat.limites} topes={r.topes} guardar={guardar} />
          <Modo modo={cat.modo} r={r} guardar={guardar} onListo={async () => { await traer(); await recargar() }} />
          <Repeticiones />
          <Horario key={JSON.stringify(cat.horario)} h={cat.horario} guardar={guardar} />
        </div>
        <div>
          <Repos repos={cat.repos} guardar={guardar} />
          <section><h2>Agentes</h2>{cat.agentes.map((a) => <Agente key={a.id + JSON.stringify([a.instrucciones, a.modelo, a.max_turnos, a.max_minutos, a.activo])} a={a} guardar={guardar} />)}</section>
          <section><h2>Apariencia y sesión</h2><Tema />
            <Error_ texto={salida.error} />
            <button className="suave" disabled={salida.ocupado} onClick={() => salida.correr(async () => { await api('POST', '/salir'); onSalir() })}>Cerrar sesión</button></section>
        </div>
      </div>
      {pide && <Confirmar titulo="Confirma el cambio" boton="Confirmar" onCerrar={() => setPide(null)} onConfirmar={pide.seguir}><p>{pide.texto}</p></Confirmar>}
    </>
  )
}

function useGuardar(guardar) {
  const a = useAccion()
  const [listo, setListo] = useState(false)
  return { ...a, listo, enviar: (tipo, cambio) => a.correr(async () => { setListo(false); setListo(await guardar(tipo, cambio)) }) }
}

function Limites({ limites, topes, guardar }) {
  const [d, setD] = useState(limites)
  const g = useGuardar(guardar)
  const cambio = Object.fromEntries(Object.entries(d).filter(([k, v]) => Number(v) !== limites[k]).map(([k, v]) => [k, Number(v)]))
  return (
    <section><h2>Límites</h2>
      <p className="tenue">Se aplica siempre el más estricto entre estos y los topes del equipo. Aflojarlos pide tu contraseña.</p>
      <form onSubmit={(e) => { e.preventDefault(); g.enviar('limites', cambio) }}>
        <table><thead><tr><th>Límite</th><th>Aquí</th><th>Tope del equipo</th></tr></thead>
          <tbody>{Object.keys(NOMBRES).map((k) => <tr key={k}><th scope="row">{NOMBRES[k]}</th>
            <td><input type="number" inputMode="numeric" min="0" required aria-label={NOMBRES[k]} value={d[k]} onChange={(e) => setD({ ...d, [k]: e.target.value })} /></td>
            <td>{topes[k] ?? '—'}</td></tr>)}</tbody></table>
        <p className="tenue">Los topes del equipo se editan en el archivo del vigilante, no aquí.</p>
        <Error_ texto={g.error} />
        <button disabled={g.ocupado || !Object.keys(cambio).length}>Guardar límites</button>
      </form>
    </section>
  )
}

const MODOS = {
  manual: 'Manual: nada arranca sin que lo apruebes.',
  aviso: 'Aviso: si te sobra uso cerca del reinicio semanal, Inicio te propone qué correr. Nada arranca sin que lo apruebes.',
  automatico: 'Automático: lo que se propone se aprueba y empieza solo, dentro de tus topes.',
}

function Modo({ modo, r, guardar, onListo }) {
  const g = useGuardar(guardar)
  const [pide, setPide] = useState(false)
  const [tambien, setTambien] = useState(false)
  const permitido = r.topes.automatico_permitido
  const esperan = r.propuestas.filter((c) => c.estado === 'propuesta').length
  return (
    <section><h2>Modo</h2>
      <p>{MODOS[modo]}</p>
      {modo !== 'aviso' && <p className="tenue">{MODOS.aviso}</p>}
      {modo !== 'automatico' && <p className="tenue">{MODOS.automatico}{!permitido && ' Para encenderlo, el archivo de topes del equipo debe llevar «automatico_permitido» en true y el vigilante estar conectado.'}</p>}
      {modo === 'automatico' && <p className="tenue">Al apagarlo, lo que no ha empezado vuelve a esperar tu aprobación. Lo que ya empezó termina.</p>}
      <Error_ texto={g.error} />
      <div className="fila acciones">
        {modo !== 'manual' && <button disabled={g.ocupado} onClick={() => g.enviar('modo', { modo: 'manual' })}>{modo === 'automatico' ? 'Apagar Automático' : 'Volver a Manual'}</button>}
        {modo !== 'aviso' && <button className="suave" disabled={g.ocupado} onClick={() => g.enviar('modo', { modo: 'aviso' })}>Activar Aviso</button>}
        {modo !== 'automatico' && permitido && <button className="suave" disabled={g.ocupado} onClick={() => { setTambien(false); setPide(true) }}>Encender Automático</button>}
      </div>
      {pide && <Confirmar titulo="Encender el modo Automático" boton="Encender" onCerrar={() => setPide(false)}
        onConfirmar={async (clave) => { await api('POST', '/configuracion', { tipo: 'modo', cambio: { modo: 'automatico', aprobar_pendientes: tambien }, clave }); await onListo() }}>
        <p>Las corridas que proponga Claude, las que se repiten cada semana y las que pidas aquí empiezan solas, una por una, sin preguntarte.</p>
        <p>Siguen tus topes: paran si tu semana llega a {100 - r.limites_efectivos.reserva_semanal}% usado, esperan si se llena la ventana de 5 horas y nunca usan el uso extra. El STOP y las dos fallas seguidas también las paran.</p>
        <p className="tenue">El código queda en ramas aparte y nada se publica. Todavía te preguntan: aflojar un límite, los permisos que pida un agente y encender un espacio.</p>
        {esperan > 0 && <label className="casilla"><input type="checkbox" checked={tambien} onChange={(e) => setTambien(e.target.checked)} />
          <span>{esperan === 1 ? 'Aprobar también la que ya espera' : `Aprobar también las ${esperan} que ya esperan`}<span className="tenue">Si no la marcas, {esperan === 1 ? 'esa sigue' : 'esas siguen'} esperando tu decisión.</span></span></label>}</Confirmar>}
    </section>
  )
}

const DIAS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']

function Repeticiones() {
  const [lista, setLista] = useState(null)
  const a = useAccion()
  useEffect(() => { a.correr(async () => setLista(await api('GET', '/repeticiones'))) }, [])
  return (
    <section><h2>Se repiten cada semana</h2>
      <Error_ texto={a.error} />
      {lista?.length === 0 && <p className="tenue">Ninguna. Se activa dentro de una corrida, en «Repetir cada semana».</p>}
      <ul className="lista">{lista?.map((x) => <li key={x.corrida_id}><a className="titulo" href={`#/corrida/${x.corrida_id}`}>{x.objetivo}</a>
        <p className="tenue">{x.dias.map((d) => DIAS[d]).join(', ')}, desde las {x.hora}</p>{x.motivo && <p className="nota-estado">{x.motivo}</p>}</li>)}</ul>
    </section>
  )
}

function Horario({ h, guardar }) {
  const [d, setD] = useState(h || { desde: '22:00', hasta: '07:00' })
  const g = useGuardar(guardar)
  return (
    <section><h2>Horario sugerido</h2>
      <p className="tenue">{h ? `Las corridas nuevas proponen de ${h.desde} a ${h.hasta}.` : 'Las corridas nuevas no proponen horario.'}</p>
      <form onSubmit={(e) => { e.preventDefault(); g.enviar('horario', d) }}>
        <div className="fila horas"><label>Desde<input type="time" required value={d.desde} onChange={(e) => setD({ ...d, desde: e.target.value })} /></label>
          <label>Hasta<input type="time" required value={d.hasta} onChange={(e) => setD({ ...d, hasta: e.target.value })} /></label></div>
        <Error_ texto={g.error} />
        <div className="fila"><button disabled={g.ocupado || (h && h.desde === d.desde && h.hasta === d.hasta)}>Guardar horario</button>
          {h && <button type="button" className="suave" onClick={() => g.enviar('horario', {})}>Quitarlo</button>}</div>
      </form>
    </section>
  )
}

function Repos({ repos, guardar }) {
  const [d, setD] = useState({ nombre: '' })
  const g = useGuardar(guardar)
  return (
    <section><h2>Repos permitidos</h2>
      {repos.length === 0 && <p className="tenue">Ninguno. Los agentes trabajan sin acceso a código hasta que agregues uno.</p>}
      <ul className="lista">{repos.map((x) => <li key={x.nombre} className="fila arriba"><span><b>{x.nombre}</b></span>
        <button className="suave" disabled={g.ocupado} onClick={() => g.enviar('repo', { nombre: x.nombre, activo: !x.activo })}>{x.activo ? 'Quitar acceso' : 'Permitir'}</button></li>)}</ul>
      <details><summary>Agregar un repo</summary>
        <form onSubmit={(e) => { e.preventDefault(); g.enviar('repo', d) }}>
          <label>Nombre<input required value={d.nombre} onChange={(e) => setD({ ...d, nombre: e.target.value })} /></label>
          <p className="tenue">Usa el mismo nombre que en la configuración del vigilante. La ruta solo existe allá.</p>
          <button disabled={g.ocupado}>Agregar repo</button>
        </form></details>
      <Error_ texto={g.error} />
    </section>
  )
}

function Agente({ a, guardar }) {
  const inicial = { instrucciones: a.instrucciones, modelo: a.modelo, max_turnos: a.max_turnos, max_minutos: a.max_minutos }
  const [d, setD] = useState(inicial)
  const g = useGuardar(guardar)
  const poner = (k) => (e) => setD({ ...d, [k]: e.target.value })
  const cambio = Object.fromEntries(Object.entries(d).filter(([k, v]) => String(v) !== String(inicial[k])).map(([k, v]) => [k, k.startsWith('max') ? Number(v) : v]))
  return (
    <details className="renglon"><summary><b>{a.nombre}</b> <span className="tenue">{a.activo ? a.explicacion : 'Apagado'}</span></summary>
      <form onSubmit={(e) => { e.preventDefault(); g.enviar('agente', { id: a.id, ...cambio }) }}>
        <label>Instrucciones<textarea rows="8" required maxLength="8000" value={d.instrucciones} onChange={poner('instrucciones')} /></label>
        <p className="tenue">El sistema siempre agrega sus reglas fijas: no publicar, no enviar, no desplegar y no inventar datos.</p>
        <label>Modelo<input required value={d.modelo} onChange={poner('modelo')} /></label>
        <div className="fila horas"><label>Turnos<input type="number" min="1" max="500" required value={d.max_turnos} onChange={poner('max_turnos')} /></label>
          <label>Minutos<input type="number" min="1" max="480" required value={d.max_minutos} onChange={poner('max_minutos')} /></label></div>
        <p className="tenue">Herramientas: {a.herramientas.join(', ')}</p>
        <Error_ texto={g.error} />
        <div className="fila"><button disabled={g.ocupado || !Object.keys(cambio).length}>Guardar agente</button>
          <button type="button" className="suave" disabled={g.ocupado} onClick={() => g.enviar('agente', { id: a.id, activo: !a.activo })}>{a.activo ? 'Apagar' : 'Encender'}</button></div>
      </form>
    </details>
  )
}

const aplicarTema = (t) => { if (t) document.documentElement.dataset.tema = t; else delete document.documentElement.dataset.tema }
const temaGuardado = () => { try { return localStorage.getItem('tema') || '' } catch { return '' } }
aplicarTema(temaGuardado())

function Tema() {
  const [t, setT] = useState(temaGuardado)
  return <label>Tema<select value={t} onChange={(e) => {
    setT(e.target.value); aplicarTema(e.target.value)
    try { localStorage.setItem('tema', e.target.value) } catch { /* sin almacenamiento */ }
  }}><option value="">Como el sistema</option><option value="claro">Claro</option><option value="oscuro">Oscuro</option></select></label>
}
