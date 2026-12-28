import { useCallback, useEffect, useState } from 'react'
import { api, cuandoVenza, ponerCsrf } from './api.js'
import { Aviso, Confirmar, Error_, ponerZona, useAccion } from './util.jsx'
import Inicio from './Inicio.jsx'
import Nueva from './Nueva.jsx'
import { Detalle, Historial } from './Corridas.jsx'
import Bandeja from './Bandeja.jsx'
import Espacios from './Espacios.jsx'
import Uso from './Uso.jsx'
import Ajustes from './Ajustes.jsx'

const leerRuta = () => location.hash.replace(/^#\/?/, '').split('/')
export const ir = (r) => { location.hash = '/' + r; window.scrollTo(0, 0) }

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
        <p className="tenue">Trabajan con el uso que te sobra. Tú decides qué hacen.</p>
        <label>Contraseña
          <input type="password" autoComplete="current-password" required autoFocus value={clave} onChange={(e) => setClave(e.target.value)} />
        </label>
        <Error_ texto={error} />
        <button className="principal" disabled={ocupado}>{ocupado ? 'Entrando…' : 'Entrar'}</button>
      </form>
    </main>
  )
}

function Panel({ onSalir }) {
  const [ruta, setRuta] = useState(leerRuta)
  const [r, setR] = useState(null)
  const [sinRed, setSinRed] = useState('')
  const [quitando, setQuitando] = useState(false)
  const stop = useAccion()

  const cargar = useCallback(async () => {
    try {
      const d = await api('GET', '/resumen')
      ponerZona(d.zona_horaria); setR(d); setSinRed('')
    } catch (e) { setSinRed(e.message) }
  }, [])

  useEffect(() => {
    const cambio = () => setRuta(leerRuta())
    addEventListener('hashchange', cambio)
    return () => removeEventListener('hashchange', cambio)
  }, [])
  useEffect(() => {
    cargar()
    const t = setInterval(() => { if (!document.hidden) cargar() }, 5000)
    const ver = () => { if (!document.hidden) cargar() }
    document.addEventListener('visibilitychange', ver)
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', ver) }
  }, [cargar])

  const parado = r?.paro.activo
  const pestana = ['nueva', 'espacios', 'bandeja', 'uso', 'historial', 'corrida', 'ajustes'].includes(ruta[0]) ? ruta[0] : 'inicio'
  const pendientes = r ? r.propuestas.length + r.pedidos.length + r.cambios.length : 0
  const enlaces = [['inicio', 'Inicio', ''], ['espacios', 'Espacios', 'espacios'], ['bandeja', 'Bandeja', 'bandeja'], ['uso', 'Uso', 'uso'], ['historial', 'Historial', 'historial'], ['ajustes', 'Ajustes', 'ajustes']]

  return (
    <div className="marco">
      <header>
        <a className="marca" href="#/"><span className="cabeza" aria-hidden="true" />Tlacuache</a>
        <nav aria-label="Secciones">
          {enlaces.map(([id, nombre, destino]) => (
            <a key={id} href={`#/${destino}`} aria-current={pestana === id || (id === 'historial' && pestana === 'corrida') ? 'page' : undefined}>
              {nombre}{id === 'inicio' && pendientes > 0 && <span className="cuenta" aria-label={`${pendientes} por decidir`}>{pendientes}</span>}
              {id === 'bandeja' && r?.bandeja.total > 0 && <span className="cuenta" aria-label={`${r.bandeja.total} nuevas`}>{r.bandeja.total}</span>}
            </a>
          ))}
        </nav>
        {r?.modo === 'automatico' && <a className="automatico" href="#/ajustes" title="Lo que se propone empieza solo">Automático</a>}
        <button className="stop" disabled={stop.ocupado || parado}
          onClick={() => stop.correr(async () => { await api('POST', '/stop'); await cargar() })}>
          {parado ? 'STOP puesto' : stop.ocupado ? 'Parando…' : 'STOP'}
        </button>
      </header>
      <main>
        {stop.error && <Aviso tipo="error" titulo="El STOP no se guardó">{stop.error} Lo que esté corriendo puede seguir. Toca STOP otra vez.</Aviso>}
        {sinRed && <Aviso tipo="error" titulo={r ? 'Los datos pueden estar viejos' : 'No se pudieron cargar los datos'} accion={<button onClick={cargar}>Reintentar</button>}>{sinRed}</Aviso>}
        {parado && <Aviso tipo="stop" titulo="STOP puesto: no se inicia nada" accion={<button onClick={() => setQuitando(true)}>Quitar STOP</button>}>
          {r.paro.motivo || 'Lo que corría se está cerrando y se podrá reanudar.'}</Aviso>}
        {r && pestana === 'inicio' && <Inicio r={r} recargar={cargar} />}
        {r && pestana === 'bandeja' && <Bandeja r={r} recargar={cargar} />}
        {pestana === 'espacios' && <Espacios ruta={ruta[1]} r={r} recargar={cargar} />}
        {pestana === 'uso' && <Uso />}
        {pestana === 'nueva' && <Nueva recargar={cargar} automatico={r?.modo === 'automatico'} />}
        {pestana === 'historial' && <Historial />}
        {pestana === 'corrida' && <Detalle id={ruta[1]} key={ruta[1]} recargar={cargar} parado={parado} r={r} />}
        {r && pestana === 'ajustes' && <Ajustes r={r} recargar={cargar} onSalir={onSalir} />}
        {!r && !sinRed && <p className="tenue">Cargando…</p>}
      </main>
      {quitando && <Confirmar titulo="Quitar el STOP" boton="Quitar STOP" onCerrar={() => setQuitando(false)}
        onConfirmar={async (clave) => { await api('POST', '/stop/quitar', { clave }); await cargar() }}>
        <p>Quitar el STOP no reanuda nada. Después eliges qué corrida continúa.{r?.modo === 'automatico' && ' El modo Automático sigue encendido: lo que esté por aprobar empezará solo.'}</p></Confirmar>}
    </div>
  )
}
