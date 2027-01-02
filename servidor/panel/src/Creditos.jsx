import { useState } from 'react'
import { api } from './api.js'
import { Confirmar, Error_, avisar, useAccion } from './util.jsx'

const dolares = (v) => `$${(v ?? 0).toFixed(2)}`

/** Una segunda fuente, de pago: solo cuando el plan llega a su tope y dentro de los topes en dólares de cada equipo. */
export function Creditos({ r, recargar }) {
  const [abierto, setAbierto] = useState(false)
  const { ocupado, error, correr } = useAccion()
  const { encendidos, equipos } = r.creditos
  return (
    <>
      <p>{encendidos && <><span className="etiqueta verde">Encendidos</span>{' '}</>}{encendidos ? 'Cuando tu plan llega a su tope, los agentes siguen con tus créditos de Anthropic.'
        : 'Apagados. Si los enciendes, cuando tu plan llegue a su tope los agentes siguen con tus créditos de Anthropic.'}</p>
      <ul className="renglones">{equipos.map((e) => <li key={e.id} className="renglon"><div className="cuerpo">
        <p className="titulo">{e.nombre}</p>
        <p className="tenue">Hoy {dolares(e.hoy)} de {dolares(e.topes.usd_dia)}. En total {dolares(e.total)} de {dolares(e.topes.usd_total)}. Hasta {dolares(e.topes.usd_tarea)} por tarea.</p>
        {!e.listo && <p className="error">{e.motivo || 'Falta que este equipo informe cómo van.'}</p>}</div></li>)}</ul>
      <Error_ texto={error} />
      <div className="fila suelta botones">{encendidos
        ? <button disabled={ocupado} onClick={() => correr(async () => { await api('POST', '/creditos', { encender: false }); avisar('Créditos apagados'); await recargar() })}>Dejar de usarlos</button>
        : <button disabled={r.paro.activo} onClick={() => setAbierto(true)}>Usar mis créditos</button>}</div>
      {abierto && <Confirmar titulo="Usar créditos de la API" boton="Encender" onCerrar={() => setAbierto(false)}
        onConfirmar={async (clave) => { await api('POST', '/creditos', { encender: true, clave }); avisar('Créditos encendidos'); await recargar() }}>
        <p>Esto gasta dinero de tu cuenta de la API. Primero se usa tu plan; los créditos entran solo cuando llega a su tope.</p>
        <p>Los topes en dólares están en el archivo de cada equipo y desde aquí no se pueden subir. Puedes apagarlos cuando quieras.</p></Confirmar>}
    </>
  )
}

/** En Ajustes: lo mismo y, además, dónde pegar la llave de cada equipo. */
export function AjustesCreditos({ r, recargar }) {
  const equipos = r.creditos?.equipos || []
  if (!equipos.length) return (
    <>
      <p>Si tienes créditos en la consola de Anthropic, los agentes pueden seguir con ellos cuando tu plan llega a su tope.</p>
      <p>Ninguna computadora los tiene permitidos todavía. En la que trabaja, agrega esto al archivo <b>topes.json</b>, con los dólares que aceptas gastar:</p>
      <pre>{'"creditos": {"usd_tarea": 1, "usd_dia": 5, "usd_total": 50}'}</pre>
      <p className="tenue">En unos segundos aparece aquí, con el espacio para pegar tu llave.</p>
    </>
  )
  return (
    <>
      <Creditos r={r} recargar={recargar} />
      {equipos.map((e) => <Llave key={e.id} e={e} recargar={recargar} />)}
    </>
  )
}

function Llave({ e, recargar }) {
  const [llave, setLlave] = useState('')
  const [pide, setPide] = useState(false)
  const [espera, setEspera] = useState(null)      // los últimos 4 de la que va en camino
  const llego = espera && e.llave === espera
  return (
    <section className="separado"><h3>Llave de {e.nombre}</h3>
      <p role="status">{espera && !llego ? 'Enviando la llave a esa computadora. Tarda unos segundos…'
        : e.llave ? <>{llego && 'Lista. '}Hay una llave puesta; termina en <b>{e.llave}</b>.</> : 'Todavía no hay una llave.'}</p>
      <form onSubmit={(x) => { x.preventDefault(); setPide(true) }}>
        <label>{e.llave ? 'Cambiarla por otra' : 'Pega aquí tu llave'}<input type="password" autoComplete="off" spellCheck="false" required placeholder="sk-ant-…" value={llave} onChange={(x) => setLlave(x.target.value)} /></label>
        <p className="tenue">Se crea en la consola de Anthropic (platform.claude.com), en «API keys». Se guarda solo en {e.nombre}: el panel no la conserva ni la vuelve a mostrar.</p>
        <div className="fila suelta botones"><button className="principal" disabled={!llave.trim()}>Guardar llave</button></div>
      </form>
      {pide && <Confirmar titulo={`Guardar la llave en ${e.nombre}`} boton="Guardar" onCerrar={() => setPide(false)}
        onConfirmar={async (clave) => {
          const limpia = llave.trim()
          await api('POST', '/creditos/llave', { equipo: e.id, llave: limpia, clave })
          setLlave(''); setEspera(limpia.slice(-4)); avisar('Llave enviada')
          for (const s of [4, 8, 12, 20]) setTimeout(recargar, s * 1000)
        }}>
        <p>Guardarla no gasta nada: los créditos se usan solo si los enciendes.</p></Confirmar>}
    </section>
  )
}
