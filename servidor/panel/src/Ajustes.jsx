import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import Avisos from './Avisos.jsx'
import Computadoras from './Computadoras.jsx'
import { AjustesCreditos } from './Creditos.jsx'
import { ElegirTema } from './Tema.jsx'
import { Aviso, Bloque, Cabeza, Cara, Cargando, Confirmar, Error_, Interruptor, avisar, useAccion } from './util.jsx'

const nombresDeLimites = () => ({
  reserva_semanal: 'Reserva semanal (%)', tope_cinco_horas: 'Tope en 5 horas (%)', max_turnos: 'Turnos por tarea',
  max_minutos: 'Minutos por tarea', tope_notas: 'Notas por corrida',
})
const nombresDeCampos = () => ({
  ...nombresDeLimites(), nombre: 'Nombre', descripcion: 'Descripción', instrucciones: 'Instrucciones', modelo: 'Modelo', herramientas: 'Herramientas',
  activo: 'Activo', modo: 'Modo', horario: 'Horario', agentes: 'Agentes', id: 'Identificador',
})
const mostrar = (v) => v == null || v === '' ? 'nada' : v === true ? 'sí' : v === false ? 'no'
  : Array.isArray(v) ? v.map((x) => typeof x === 'object' ? `${x.agente} ${x.porcentaje}%` : x).join(', ')
    : typeof v === 'object' ? `${v.desde} a ${v.hasta}` : String(v)

export const Diferencias = ({ cambios }) => (
  <dl className="diferencias">{cambios.map((c) => <div key={c.campo}><dt>{nombresDeCampos()[c.campo] || c.campo}</dt><dd><del>{mostrar(c.antes)}</del> <ins>{mostrar(c.despues)}</ins></dd></div>)}</dl>
)

const partesDeAjustes = () => [['avisos', 'Avisos'], ['limites', 'Límites'], ['creditos', 'Créditos de la API'], ['modo', 'Modo de trabajo'], ['programacion', 'Programación'], ['repos', 'Repos'], ['computadoras', 'Computadoras'], ['agentes', 'Agentes'], ['apariencia', 'Apariencia'], ['cuenta', 'Cuenta']]

export default function Ajustes({ r, parte, recargar, onSalir }) {
  const [cat, setCat] = useState(null)
  const [pide, setPide] = useState(null)
  const carga = useAccion()
  const salida = useAccion()
  const traer = () => carga.correr(async () => setCat(await api('GET', '/catalogo')))
  useEffect(() => { traer() }, [])

  // Si el cambio afloja una protección, el servidor lo rechaza y aquí se pide la contraseña.
  const guardar = async (tipo, cambio) => {
    const listo = async () => { avisar('Guardado'); await traer(); await recargar() }
    try { await api('POST', '/configuracion', { tipo, cambio }); await listo(); return true } catch (e) {
      if (e.clave !== 'requiere_clave') throw e
      setPide({ texto: e.message, seguir: async (clave) => { await api('POST', '/configuracion', { tipo, cambio, clave }); await listo() } })
      return false
    }
  }

  const activa = partesDeAjustes().some(([p]) => p === parte) ? parte : 'avisos'
  const nav = useRef(null)
  useEffect(() => { nav.current?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' }) }, [activa, !cat])
  if (!cat) return carga.error ? <Aviso tipo="error" titulo="No se pudieron cargar los ajustes" accion={<button onClick={traer}>Reintentar</button>}>{carga.error}</Aviso> : <Cargando />
  const refrescar = async () => { await traer(); await recargar() }
  // Todas quedan montadas: cambiar de parte no borra lo que se estaba escribiendo.
  const contenido = {
    avisos: ['Avisos en tu celular', <Avisos />],
    limites: ['Límites', <Limites key={JSON.stringify(cat.limites)} limites={cat.limites} topes={r.topes} guardar={guardar} />],
    creditos: ['Créditos de la API', <AjustesCreditos r={r} recargar={recargar} />],
    modo: ['Modo de trabajo', <Modo modo={cat.modo} r={r} guardar={guardar} onListo={refrescar} />],
    programacion: ['Programación', <><Repeticiones /><Horario key={JSON.stringify(cat.horario)} h={cat.horario} guardar={guardar} /></>],
    repos: ['Repos permitidos', <Repos key={cat.repos.length} repos={cat.repos} guardar={guardar} />],
    computadoras: ['Computadoras', <Computadoras activa={activa === 'computadoras'} />],
    agentes: ['Agentes', <ul className="renglones">{cat.agentes.map((a) => <Agente modelos={cat.modelos || []} key={a.id + JSON.stringify([a.instrucciones, a.modelo, a.max_turnos, a.max_minutos])} a={a} guardar={guardar} />)}</ul>],
    apariencia: ['Apariencia', <><p className="tenue">Se guarda en este dispositivo.</p><ElegirTema /></>],
    cuenta: ['Cuenta', <><p>Tu sesión está abierta en este dispositivo.</p><Error_ texto={salida.error} />
      <button disabled={salida.ocupado} onClick={() => salida.correr(async () => { await api('POST', '/salir'); onSalir() })}>Cerrar sesión</button></>],
  }
  return (
    <>
      <Cabeza sobre="Tu panel, tus reglas" titulo="Ajustes" />
      {carga.error && <Aviso tipo="error" titulo="Los ajustes pueden estar viejos" accion={<button onClick={traer}>Reintentar</button>}>{carga.error}</Aviso>}
      <div className="ajustes">
        <nav className="menu-ajustes" aria-label="Partes de los ajustes" ref={nav}>{partesDeAjustes().map(([p, nombre]) => <a key={p} href={`#/ajustes/${p}`} aria-current={activa === p ? 'true' : undefined}>{nombre}</a>)}</nav>
        <div>{partesDeAjustes().map(([p]) => <Bloque key={p} titulo={contenido[p][0]} className={activa === p ? '' : 'escondida'}>{contenido[p][1]}</Bloque>)}</div>
      </div>
      {pide && <Confirmar titulo="Confirma el cambio" boton="Confirmar" onCerrar={() => setPide(null)} onConfirmar={pide.seguir}><p>{pide.texto}</p></Confirmar>}
    </>
  )
}

function useGuardar(guardar) {
  const a = useAccion()
  return { ...a, enviar: (tipo, cambio) => a.correr(() => guardar(tipo, cambio)) }
}

function Limites({ limites, topes, guardar }) {
  const [d, setD] = useState(limites)
  const g = useGuardar(guardar)
  const cambio = Object.fromEntries(Object.entries(d).filter(([k, v]) => Number(v) !== limites[k]).map(([k, v]) => [k, Number(v)]))
  return (
    <>
      <p className="tenue">Se aplica siempre el más estricto entre estos y los topes del equipo. Aflojarlos pide tu contraseña.</p>
      <p>Los agentes paran cuando tu semana llega a <b>{100 - Math.max(limites.reserva_semanal, topes.reserva_semanal ?? 0)}%</b> usado o la ventana de 5 horas a <b>{Math.min(limites.tope_cinco_horas, topes.tope_cinco_horas ?? 100)}%</b>.</p>
      <form onSubmit={(e) => { e.preventDefault(); g.enviar('limites', cambio) }}>
        {Object.entries(nombresDeLimites()).map(([k, nombre]) => <label key={k} className="fila limite"><span>{nombre}<span className="tenue">Tope del equipo: {topes[k] ?? 'sin dato'}</span></span>
          <input type="number" inputMode="numeric" min="0" required value={d[k]} onChange={(e) => setD({ ...d, [k]: e.target.value })} /></label>)}
        <p className="tenue">Los topes del equipo se editan en el archivo del vigilante, no aquí.</p>
        <Error_ texto={g.error} />
        <button className="principal" disabled={g.ocupado || !Object.keys(cambio).length}>Guardar límites</button>
      </form>
    </>
  )
}

const modos = () => [
  ['manual', 'Manual', 'Nada arranca sin que lo apruebes.'],
  ['aviso', 'Aviso', 'Si te sobra uso cerca del reinicio semanal, Inicio te propone qué correr. Nada arranca sin que lo apruebes.'],
  ['automatico', 'Automático', 'Lo que se propone se aprueba y empieza solo, dentro de tus topes.'],
]

function Modo({ modo, r, guardar, onListo }) {
  const g = useGuardar(guardar)
  const [pide, setPide] = useState(false)
  const [tambien, setTambien] = useState(false)
  const permitido = r.topes.automatico_permitido
  const esperan = r.propuestas.filter((c) => c.estado === 'propuesta').length
  return (
    <>
      <ul className="modos">{modos().map(([id, nombre, dice]) => (
        <li key={id} className={modo === id ? 'opcion elegida' : 'opcion'}>
          <div className="cuerpo"><b>{nombre}</b>{modo === id && <span className={`etiqueta ${id === 'automatico' ? 'ambar' : 'verde'}`}>Activo</span>}
            <p className="tenue">{dice}{id === 'automatico' && modo !== id && !permitido && ' Para encenderlo, el archivo de topes del equipo debe llevar «automatico_permitido» en true y el vigilante estar conectado.'}
              {id === 'automatico' && modo === id && ' Al apagarlo, lo que no ha empezado vuelve a esperar tu aprobación. Lo que ya empezó termina.'}</p></div>
          {id === 'manual' && modo !== id && <button disabled={g.ocupado} onClick={() => g.enviar('modo', { modo: 'manual' })}>{modo === 'automatico' ? 'Apagar Automático' : 'Volver a Manual'}</button>}
          {id === 'aviso' && modo !== id && <button disabled={g.ocupado} onClick={() => g.enviar('modo', { modo: 'aviso' })}>Activar Aviso</button>}
          {id === 'automatico' && modo !== id && permitido && <button disabled={g.ocupado} onClick={() => { setTambien(false); setPide(true) }}>Encender Automático</button>}
        </li>))}</ul>
      <Error_ texto={g.error} />
      {pide && <Confirmar titulo="Encender el modo Automático" boton="Encender" peligro onCerrar={() => setPide(false)}
        onConfirmar={async (clave) => { await api('POST', '/configuracion', { tipo: 'modo', cambio: { modo: 'automatico', aprobar_pendientes: tambien }, clave }); avisar('Automático encendido'); await onListo() }}>
        <p>Las corridas que proponga Claude, las que se repiten cada semana y las que pidas aquí empiezan solas, una por una, sin preguntarte.</p>
        <p>Siguen tus topes: paran si tu semana llega a {100 - r.limites_efectivos.reserva_semanal}% usado, esperan si se llena la ventana de 5 horas y nunca usan el uso extra. El STOP y las dos fallas seguidas también las paran.</p>
        <p className="tenue">El código queda en ramas aparte y nada se publica. Todavía te preguntan: aflojar un límite, los permisos que pida un agente y encender un espacio.</p>
        {esperan > 0 && <label className="casilla"><input type="checkbox" checked={tambien} onChange={(e) => setTambien(e.target.checked)} />
          <span>{esperan === 1 ? 'Aprobar también la que ya espera' : `Aprobar también las ${esperan} que ya esperan`}<span className="tenue">Si no la marcas, {esperan === 1 ? 'esa sigue' : 'esas siguen'} esperando tu decisión.</span></span></label>}</Confirmar>}
    </>
  )
}

const diasDeLaSemana = () => ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']

function Repeticiones() {
  const [lista, setLista] = useState(null)
  const a = useAccion()
  useEffect(() => { a.correr(async () => setLista(await api('GET', '/repeticiones'))) }, [])
  return (
    <section><h3>Se repiten cada semana</h3>
      <Error_ texto={a.error} />
      {lista?.length === 0 && <p className="tenue">Ninguna. Se activa dentro de una corrida, en «Repetir cada semana».</p>}
      <ul className="renglones">{lista?.map((x) => <li key={x.corrida_id} className="renglon"><div className="cuerpo"><a className="titulo" href={`#/corrida/${x.corrida_id}`}>{x.objetivo}</a>
        <p className="tenue">{x.dias.map((d) => diasDeLaSemana()[d]).join(', ')}, desde las {x.hora}</p>{x.motivo && <p className="nota-estado">{x.motivo}</p>}</div></li>)}</ul>
    </section>
  )
}

function Horario({ h, guardar }) {
  const [d, setD] = useState(h || { desde: '22:00', hasta: '07:00' })
  const g = useGuardar(guardar)
  return (
    <section className="separado"><h3>Horario sugerido</h3>
      <p className="tenue">{h ? `Las corridas nuevas proponen de ${h.desde} a ${h.hasta}.` : 'Las corridas nuevas no proponen horario.'}</p>
      <form onSubmit={(e) => { e.preventDefault(); g.enviar('horario', d) }}>
        <div className="pareja"><label>Desde<input type="time" required value={d.desde} onChange={(e) => setD({ ...d, desde: e.target.value })} /></label>
          <label>Hasta<input type="time" required value={d.hasta} onChange={(e) => setD({ ...d, hasta: e.target.value })} /></label></div>
        <Error_ texto={g.error} />
        <div className="fila suelta botones"><button className="principal" disabled={g.ocupado || (h && h.desde === d.desde && h.hasta === d.hasta)}>Guardar horario</button>
          {h && <button type="button" disabled={g.ocupado} onClick={() => g.enviar('horario', {})}>Quitarlo</button>}</div>
      </form>
    </section>
  )
}

function Repos({ repos, guardar }) {
  const [d, setD] = useState({ nombre: '' })
  const g = useGuardar(guardar)
  return (
    <>
      <p className="tenue">{repos.length ? 'Los agentes solo entran a los que tengas encendidos.' : 'Ninguno. Los agentes trabajan sin acceso a código hasta que agregues uno.'}</p>
      <ul className="renglones">{repos.map((x) => <li key={x.nombre}>
        <Interruptor nombre={x.nombre} valor={x.activo} disabled={g.ocupado} onCambio={(activo) => g.enviar('repo', { nombre: x.nombre, activo })}>{x.activo ? 'Acceso permitido' : 'Sin acceso'}</Interruptor></li>)}</ul>
      <Error_ texto={g.error} />
      <details><summary>Agregar un repo</summary>
        <form onSubmit={(e) => { e.preventDefault(); g.enviar('repo', d) }}>
          <label>Nombre<input required value={d.nombre} onChange={(e) => setD({ ...d, nombre: e.target.value })} /></label>
          <p className="tenue">Usa el mismo nombre que en la configuración del vigilante. La ruta solo existe allá.</p>
          <button className="principal" disabled={g.ocupado}>Agregar repo</button>
        </form></details>
    </>
  )
}

function Agente({ a, modelos, guardar }) {
  const inicial = { instrucciones: a.instrucciones, modelo: a.modelo, max_turnos: a.max_turnos, max_minutos: a.max_minutos }
  const [d, setD] = useState(inicial)
  const g = useGuardar(guardar)
  const poner = (k) => (e) => setD({ ...d, [k]: e.target.value })
  const cambio = Object.fromEntries(Object.entries(d).filter(([k, v]) => String(v) !== String(inicial[k])).map(([k, v]) => [k, k.startsWith('max') ? Number(v) : v]))
  return (
    <li className="ajuste-agente"><Interruptor nombre={<><Cara id={a.id} />{a.nombre}</>} valor={a.activo} disabled={g.ocupado} onCambio={(activo) => g.enviar('agente', { id: a.id, activo })}>
      {a.activo ? a.explicacion : 'Apagado'}</Interruptor>
    <details><summary>Instrucciones, modelo y límites<span className="oculto"> de {a.nombre}</span></summary>
      <form onSubmit={(e) => { e.preventDefault(); g.enviar('agente', { id: a.id, ...cambio }) }}>
        <label>Instrucciones<textarea rows="8" required maxLength="8000" value={d.instrucciones} onChange={poner('instrucciones')} /></label>
        <p className="tenue">El sistema siempre agrega sus reglas fijas: no publicar, no enviar, no desplegar y no inventar datos.</p>
        <label>Modelo<select value={d.modelo} onChange={poner('modelo')}>{[...new Set([...modelos, a.modelo])].map((m) => <option key={m}>{m}</option>)}</select></label>
        <div className="pareja"><label>Turnos<input type="number" min="1" max="500" required value={d.max_turnos} onChange={poner('max_turnos')} /></label>
          <label>Minutos<input type="number" min="1" max="480" required value={d.max_minutos} onChange={poner('max_minutos')} /></label></div>
        <p className="tenue">Herramientas: {a.herramientas.join(', ')}</p>
        <button className="principal" disabled={g.ocupado || !Object.keys(cambio).length}>Guardar agente</button>
      </form>
    </details><Error_ texto={g.error} /></li>
  )
}
