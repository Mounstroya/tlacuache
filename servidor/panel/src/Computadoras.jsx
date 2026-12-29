import { useEffect, useState } from 'react'
import { api } from './api.js'
import { Aviso, Cargando, Confirmar, avisar, hace, plural, useAccion } from './util.jsx'

const LOCAL = ['127.0.0.1', 'localhost'].includes(location.hostname)
const codigo = (token) => btoa(JSON.stringify({ url: location.origin, token })).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '')

export default function Computadoras({ activa }) {
  const [lista, setLista] = useState(null)
  const [nombre, setNombre] = useState('')
  const [pide, setPide] = useState(false)
  const [quita, setQuita] = useState(null)
  const [nueva, setNueva] = useState(null)
  const carga = useAccion()
  const copia = useAccion()
  const traer = () => carga.correr(async () => setLista(await api('GET', '/equipos')))
  useEffect(() => {
    if (!activa) return
    traer()
    const reloj = setInterval(traer, 15000)
    return () => clearInterval(reloj)
  }, [activa])
  if (!lista) return carga.error ? <Aviso tipo="error" titulo="No se pudo cargar la lista" accion={<button onClick={traer}>Reintentar</button>}>{carga.error}</Aviso> : <Cargando />
  return (
    <>
      <p className="tenue">Todas trabajan para este panel. Si una se apaga, otra sigue con lo que llevaba.</p>
      <ul className="renglones">{lista.map((x) => <li key={x.id} className="renglon"><div className="cuerpo">
        <b>{x.nombre}</b> <span className={`etiqueta ${x.conectado ? 'verde' : ''}`}>{x.conectado ? 'Conectada' : x.ultimo_latido ? 'Sin conexión' : 'Sin instalar'}</span>
        <p className="tenue">{[x.ultimo_latido && !x.conectado && `Última señal ${hace(x.ultimo_latido)}`, x.conectado && `Hasta ${plural(x.carriles, 'tarea', 'tareas')} a la vez`,
          x.semanal != null && `semana ${Math.round(x.semanal)}% usada`].filter(Boolean).join(' · ')}</p>
        {x.trabaja_en.length > 0 && <p>Trabaja en: {x.trabaja_en.join(', ')}</p>}
        {x.conectado && !x.trabaja_en.length && x.motivo && <p className="tenue">{x.motivo}</p>}
        {x.faltan?.length > 0 && <>
          <p><b>Le falta:</b> {x.faltan.slice(0, 4).join(', ')}{x.faltan.length > 4 && ` y ${x.faltan.length - 4} más`}.</p>
          <p className="tenue">Sigue trabajando, pero las tareas que lo necesiten pueden fallar ahí. Para arreglarlo, repite el instalador en esa computadora: te dice qué hacer con cada cosa.</p>
        </>}
      </div>{x.id > 0 && <button onClick={() => setQuita(x)}>Quitar<span className="oculto"> {x.nombre}</span></button>}</li>)}</ul>

      {nueva ? <Aviso titulo={`Código de «${nueva.nombre}»`} accion={<button onClick={() => { setNueva(null); traer() }}>Ya lo guardé</button>}>
        <p>Pégalo cuando el instalador lo pida en esa computadora. Se muestra una sola vez y es como una contraseña.</p>
        <textarea readOnly rows="4" aria-label="Código" value={codigo(nueva.token)} onFocus={(e) => e.target.select()} />
        {navigator.clipboard && <button disabled={copia.ocupado} onClick={() => copia.correr(async () => { await navigator.clipboard.writeText(codigo(nueva.token)); avisar('Código copiado') })}>Copiar</button>}
        <p>En esa computadora, desde la carpeta de Tlacuache:</p>
        <pre>vigilante/instalacion/instalar_relevo_usuario.sh</pre>
      </Aviso>
        : LOCAL ? <p className="tenue">Para agregar otra, abre este panel con la dirección que verá esa computadora, por ejemplo la de tu VPN: aquí entraste por una que solo existe en este equipo.</p>
          : <details><summary>Agregar una computadora</summary>
            <form onSubmit={(e) => { e.preventDefault(); setPide(true) }}>
              <label>Nombre<input required maxLength="40" placeholder="Por ejemplo, Casa" value={nombre} onChange={(e) => setNombre(e.target.value)} /></label>
              <p className="tenue">Cada computadora inicia sesión con su propia cuenta de Claude. Si usas la misma en varias, comparten el mismo límite.</p>
              <button className="principal">Crear código</button>
            </form></details>}
      {pide && <Confirmar titulo={`Agregar «${nombre}»`} boton="Crear código" onCerrar={() => setPide(false)}
        onConfirmar={async (clave) => { setNueva(await api('POST', '/equipos', { nombre, clave })); setNombre('') }}>
        <p>Podrá tomar tus corridas y espacios, y recibirá los archivos y los repos compartidos que necesiten.</p></Confirmar>}
      {quita && <Confirmar titulo={`Quitar «${quita.nombre}»`} boton="Quitar" clave={false} peligro onCerrar={() => setQuita(null)}
        onConfirmar={async () => { await api('POST', `/equipos/${quita.id}/quitar`, {}); avisar('Computadora quitada'); await traer() }}>
        <p>Deja de recibir trabajo en este momento. Lo que llevaba vuelve a la fila.</p></Confirmar>}
    </>
  )
}
