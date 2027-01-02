import { useCallback, useEffect, useRef, useState } from 'react'
import { api, cuandoVenza, ponerCsrf } from './api.js'
import Icono from './Iconos.jsx'
import { BotonTema } from './Tema.jsx'
import { Aviso, Cargando, Confirmar, Error_, Recado, duracion, ponerNombres, ponerZona, useAccion } from './util.jsx'
import Inicio from './Inicio.jsx'
import Nueva from './Nueva.jsx'
import { Detalle, Historial } from './Corridas.jsx'
import Bandeja from './Bandeja.jsx'
import Espacios from './Espacios.jsx'
import Uso from './Uso.jsx'
import Ajustes from './Ajustes.jsx'

const leerRuta = () => location.hash.replace(/^#\/?/, '').split('/')
export const ir = (r) => { location.hash = '/' + r }

export default function App() {
  const [dentro, setDentro] = useState(null)
  const [fallo, setFallo] = useState('')
  const revisar = useCallback(() => {
    setFallo('')
    api('GET', '/sesion').then((s) => { ponerCsrf(s.csrf); setDentro(s.dentro) }).catch((e) => setFallo(e.message))
  }, [])
  useEffect(() => { cuandoVenza(() => setDentro(false)); revisar() }, [revisar])
  if (fallo) return <main className="solo"><Aviso tipo="error" titulo="No se pudo abrir el panel"
    accion={<button onClick={revisar}>Reintentar</button>}>{fallo}</Aviso></main>
  if (dentro === null) return <main className="solo"><p className="tenue">Abriendo…</p></main>
  return dentro ? <Panel onSalir={() => setDentro(false)} /> : <Entrar onEntrar={() => setDentro(true)} />
}

function Entrar({ onEntrar }) {
  const [clave, setClave] = useState('')
  const { ocupado, error, correr } = useAccion()
  return (
    <main className="solo">
      <form className="entrar" onSubmit={(e) => {
        e.preventDefault()
        correr(async () => { ponerCsrf((await api('POST', '/entrar', { clave })).csrf); onEntrar() })
      }}>
        <span className="logo" aria-hidden="true" />
        <h1>Tlacuache</h1>
        <p className="sub">Trabajan con el uso que te sobra. Tú decides qué hacen.</p>
        <label>Contraseña
          <input type="password" autoComplete="current-password" required autoFocus value={clave} onChange={(e) => setClave(e.target.value)} />
        </label>
        <Error_ texto={error} />
        <button className="principal ancho" disabled={ocupado}>{ocupado ? 'Entrando…' : 'Entrar'}</button>
      </form>
    </main>
  )
}

const secciones = () => [['inicio', 'Inicio', ''], ['espacios', 'Espacios', 'espacios'], ['bandeja', 'Bandeja', 'bandeja'], ['uso', 'Uso', 'uso'], ['historial', 'Historial', 'historial'], ['ajustes', 'Ajustes', 'ajustes']]
const titulos = () => ({ nueva: 'Nueva corrida', corrida: 'Corrida', ...Object.fromEntries(secciones()) })

/** Los mismos enlaces a un lado en computadora y abajo en celular; el CSS muestra solo uno. */
const Enlaces = ({ clase, pestana, cuentas }) => (
  <nav className={clase} aria-label="Secciones">
    {secciones().map(([id, nombre, destino]) => (
      <a key={id} href={`#/${destino}`} aria-current={pestana === id || (id === 'historial' && pestana === 'corrida') || (id === 'inicio' && pestana === 'nueva') ? 'page' : undefined}>
        <Icono n={id} t={21} /><span>{nombre}</span>
        {cuentas[id] > 0 && <span className="cuenta"><span aria-hidden="true">{cuentas[id] > 99 ? '99+' : cuentas[id]}</span><span className="oculto">{cuentas[id]} {id === 'inicio' ? 'por decidir' : 'nuevas'}</span></span>}
      </a>))}
  </nav>
)

function Panel({ onSalir }) {
  const [ruta, setRuta] = useState(leerRuta)
  const [r, setR] = useState(null)
  const [sinRed, setSinRed] = useState('')
  const [quitando, setQuitando] = useState(false)
  const contenido = useRef(null)
  const stop = useAccion()

  const cargar = useCallback(async () => {
    try {
      const d = await api('GET', '/resumen')
      ponerZona(d.zona_horaria); setR(d); setSinRed('')
    } catch (e) { setSinRed(e.message) }
  }, [])

  useEffect(() => {
    let antes = leerRuta()
    const cambio = () => {
      const n = leerRuta()
      setRuta(n)
      // Cambiar de pestaña dentro de la misma pantalla no mueve la página.
      if (n[0] !== antes[0] || (n[0] !== 'ajustes' && n[1] !== antes[1])) { window.scrollTo(0, 0); contenido.current?.focus({ preventScroll: true }) }
      antes = n
    }
    addEventListener('hashchange', cambio)
    return () => removeEventListener('hashchange', cambio)
  }, [])
  useEffect(() => {
    cargar()
    // Nombres de los agentes. Mientras llegan, o si fallan, se arman con su identificador.
    api('GET', '/catalogo').then((c) => { ponerNombres(c.agentes); setR((x) => x && { ...x }) }).catch(() => {})
    const reloj = setInterval(() => { if (!document.hidden) cargar() }, 5000)
    const ver = () => { if (!document.hidden) cargar() }
    document.addEventListener('visibilitychange', ver)
    return () => { clearInterval(reloj); document.removeEventListener('visibilitychange', ver) }
  }, [cargar])

  const parado = r?.paro.activo
  const automatico = r?.modo === 'automatico'
  const pestana = ['nueva', 'espacios', 'bandeja', 'uso', 'historial', 'corrida', 'ajustes'].includes(ruta[0]) ? ruta[0] : 'inicio'
  const cuentas = r ? { inicio: r.propuestas.length + r.pedidos.length + r.cambios.length, bandeja: r.bandeja.total } : {}
  const v = r?.vigilante
  const enlaces = { pestana, cuentas }
  const boton = <button className="stop" disabled={stop.ocupado || parado}
    onClick={() => stop.correr(async () => { await api('POST', '/stop'); await cargar() })}>
    <Icono n="stop" t={18} />{parado ? 'STOP puesto' : stop.ocupado ? 'Parando…' : 'STOP'}</button>

  return (
    <div className={`marco${automatico ? ' en-automatico' : ''}`}>
      <a className="saltar" href="#contenido" onClick={(e) => { e.preventDefault(); contenido.current.focus() }}>Ir al contenido</a>
      <aside className="lateral">
        <a className="marca" href="#/"><span className="sello"><span className="cabeza" aria-hidden="true" /></span><span>Tlacuache<small>Con el uso que te sobra</small></span></a>
        <Enlaces clase="nav-lateral" {...enlaces} />
        {boton}
      </aside>
      <header className="barra-alta">
        <a className="marca" href="#/" aria-label="Tlacuache, ir a Inicio"><span className="sello"><span className="cabeza" aria-hidden="true" /></span><span>Tlacuache</span></a>
        <p className="miga">{titulos()[pestana]}{pestana === 'corrida' && ruta[1] && ` #${ruta[1]}`}</p>
        {automatico && <a className="automatico" href="#/ajustes/modo" title="Lo que se propone empieza solo"><Icono n="automatico" t={16} />Automático<span className="mas-ancho"> encendido</span></a>}
        {v && <span className={`etiqueta vigilante ${v.conectado ? 'verde' : 'roja'}`}><i className="luz" />Vigilante {v.conectado ? 'conectado' : 'desconectado'}</span>}
        <BotonTema />
        {boton}
      </header>
      <main id="contenido" tabIndex="-1" ref={contenido}>
        {stop.error && <Aviso tipo="error" titulo="El STOP no se guardó">{stop.error} Lo que esté corriendo puede seguir. Toca STOP otra vez.</Aviso>}
        {sinRed && <Aviso tipo="error" titulo={r ? 'Los datos pueden estar viejos' : 'No se pudieron cargar los datos'} accion={<button onClick={cargar}>Reintentar</button>}>{sinRed}</Aviso>}
        {parado && <Aviso tipo="stop" titulo="STOP puesto: no se inicia nada" accion={<button onClick={() => setQuitando(true)}>Quitar STOP</button>}>
          {r.paro.motivo || 'Lo que corría se está cerrando y se podrá reanudar.'}</Aviso>}
        {v && !v.conectado && <Aviso tipo="alerta" titulo="Vigilante desconectado">
          {v.ultimo_latido ? `Su última señal fue hace ${duracion(r.ahora - v.ultimo_latido)}. ` : 'Todavía no se ha conectado. '}
          Sin él no corre ninguna tarea. Revisa que su servicio esté encendido en el equipo.</Aviso>}
        {v?.conectado && v.estado === 'bloqueado' && <Aviso tipo="alerta" titulo="El vigilante está bloqueado"
          accion={v.corrida_id && <a className="boton" href={`#/corrida/${v.corrida_id}`}>Ver la corrida</a>}>
          {v.motivo || 'No informó el motivo; está en su registro.'} Revísalo y, si quieres insistir, aprueba la corrida otra vez.</Aviso>}
        {r && pestana === 'inicio' && <Inicio r={r} recargar={cargar} />}
        {r && pestana === 'bandeja' && <Bandeja r={r} recargar={cargar} />}
        {pestana === 'espacios' && <Espacios ruta={ruta[1]} parte={ruta[2]} r={r} recargar={cargar} />}
        {pestana === 'uso' && <Uso r={r} recargar={cargar} />}
        {pestana === 'nueva' && <Nueva recargar={cargar} automatico={automatico} />}
        {pestana === 'historial' && <Historial />}
        {pestana === 'corrida' && <Detalle id={ruta[1]} key={ruta[1]} recargar={cargar} parado={parado} r={r} />}
        {r && pestana === 'ajustes' && <Ajustes r={r} parte={ruta[1]} recargar={cargar} onSalir={onSalir} />}
        {!r && !sinRed && ['inicio', 'bandeja', 'ajustes'].includes(pestana) && <Cargando />}
      </main>
      <Enlaces clase="nav-abajo" {...enlaces} />
      <Recado />
      {quitando && <Confirmar titulo="Quitar el STOP" boton="Quitar STOP" peligro onCerrar={() => setQuitando(false)}
        onConfirmar={async (clave) => { await api('POST', '/stop/quitar', { clave }); await cargar() }}>
        <p>Quitar el STOP no reanuda nada. Después eliges qué corrida continúa.{automatico && ' El modo Automático sigue encendido: lo que esté por aprobar empezará solo.'}</p></Confirmar>}
    </div>
  )
}
