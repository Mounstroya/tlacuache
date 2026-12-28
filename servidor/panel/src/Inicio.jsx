import { useState } from 'react'
import { api } from './api.js'
import { Aviso, Confirmar, Estado, Error_, Sirvio, Vacio, duracion, fecha, numero, useAccion } from './util.jsx'
import { Tareas } from './Corridas.jsx'
import { Diferencias } from './Ajustes.jsx'
import { Tarjeta } from './Bandeja.jsx'
import Pedir from './Pedir.jsx'

const ORIGEN = { admin: 'propuesta por Claude', repeticion: 'la que se repite cada semana' }
const EN_ESPACIO = { encendido: 'Encendido', pausa: 'En pausa' }
const TIPOS = { limites: 'límites', espacio: 'espacio', repo: 'repo permitido' }

export default function Inicio({ r, recargar }) {
  const hay = r.propuestas.length + r.pedidos.length + r.cambios.length > 0
  return (
    <>
      <h1 className="oculto">Inicio</h1>
      {!r.vigilante.conectado && <Aviso tipo="alerta" titulo="Vigilante desconectado">
        {r.vigilante.ultimo_latido ? `Su última señal fue hace ${duracion(r.ahora - r.vigilante.ultimo_latido)}. ` : 'Todavía no se ha conectado. '}
        Sin él no corre ninguna tarea. Revisa que su servicio esté encendido en el equipo.</Aviso>}
      {r.vigilante.conectado && r.vigilante.estado === 'bloqueado' && <Aviso tipo="alerta" titulo="El vigilante está bloqueado"
        accion={r.vigilante.corrida_id && <a className="boton" href={`#/corrida/${r.vigilante.corrida_id}`}>Ver la corrida</a>}>
        {r.vigilante.motivo || 'No informó el motivo; está en su registro.'} Revísalo y, si quieres insistir, aprueba la corrida otra vez.</Aviso>}
      {r.sobrante && <Sobrante s={r.sobrante} ahora={r.ahora} automatico={r.modo === 'automatico'} />}
      <div className="columnas">
        <div>
          <Pedir recargar={recargar} automatico={r.modo === 'automatico'} />
          {hay && <PorDecidir r={r} recargar={recargar} />}
          {r.bandeja.total > 0 && <section>
            <h2>Resultados por ver</h2>
            <ul className="lista">{r.bandeja.lista.slice(0, 3).map((h) => <Tarjeta key={h.id} h={h} r={r} alCambiar={recargar} />)}</ul>
            {r.bandeja.total > 3 && <p><a className="boton suave" href="#/bandeja">Ver las {r.bandeja.total}</a></p>}
          </section>}
          <section>
            <h2>Corrida actual</h2>
            {r.corrida ? <Actual c={r.corrida} /> :
              <Vacio titulo="No hay ninguna corrida en marcha" accion={<a className="boton principal" href="#/nueva">Crear una corrida</a>}>
                Pídela arriba con tus palabras o créala a mano. {r.modo === 'automatico' ? 'Empieza sola: el modo Automático está encendido.' : 'No arranca hasta que la apruebes.'}</Vacio>}
          </section>
          {r.espacios.some((e) => e.estado !== 'apagado') && <section>
            <h2>Espacios</h2>
            <ul className="lista">{r.espacios.filter((e) => e.estado !== 'apagado').map((e) => <li key={e.id} className="tarjeta">
              <div className="fila arriba"><a className="titulo" href={`#/espacios/${e.id}`}>{e.nombre}</a><span className={`estado ${e.estado === 'pausa' ? 'e-pausada' : 'e-terminada'}`}>{EN_ESPACIO[e.estado]}</span></div>
              <p className="tenue">{e.situacion}</p></li>)}</ul>
          </section>}
          {r.fila.length > 0 && <section>
            <h2>En la fila</h2>
            <p className="tenue">Ya están aprobadas. Empiezan solas, una tras otra.</p>
            <ol className="lista">{r.fila.map((c) => <li key={c.id} className="tarjeta"><div className="fila arriba">
              <a className="titulo" href={`#/corrida/${c.id}`}>{c.objetivo}</a><Estado de="en_fila" /></div></li>)}</ol>
          </section>}
          {r.por_calificar.length > 0 && <PorCalificar lista={r.por_calificar} recargar={recargar} />}
        </div>
        <Uso r={r} />
      </div>
    </>
  )
}

// «Ahora no» guarda la hora del reinicio semanal: el aviso no vuelve antes en este navegador.
const ocultoHasta = () => { try { return Number(localStorage.getItem('aviso_oculto_hasta')) || 0 } catch { return 0 } }
const recortar = (t) => t.length > 90 ? `${t.slice(0, 89)}…` : t

function Sobrante({ s, ahora, automatico }) {
  const [hasta, setHasta] = useState(ocultoHasta)
  if (ahora < hasta) return null
  const ocultar = () => {
    setHasta(s.reinicia)
    try { localStorage.setItem('aviso_oculto_hasta', s.reinicia) } catch { /* sin almacenamiento */ }
  }
  return (
    <div className="aviso a-info" role="status">
      <div>
        <strong>Te sobra uso esta semana</strong>
        <p>Quedan {numero(s.puntos)} puntos antes de tu tope y la semana se reinicia {fecha(s.reinicia)}. {s.corridas.length > 0
          ? 'Puedes aprovecharlo con:' : <>Puedes aprovecharlo: <a href="#/nueva">crea una corrida</a>.</>}</p>
        {s.corridas.length > 0 && <ul>{s.corridas.map((c) => <li key={c.id}>
          <a className="titulo" href={`#/corrida/${c.id}`}>{recortar(c.objetivo)}</a>{' '}
          <span className="tenue">{c.accion === 'aprobar' ? 'por aprobar' : `para repetir: te sirvió`}</span></li>)}</ul>}
        {!automatico && <p>Nada arranca sin que lo apruebes.</p>}
      </div>
      <button onClick={ocultar}>Ahora no</button>
    </div>
  )
}

function Uso({ r }) {
  const { uso, limites_efectivos: lim } = r
  if (!uso) return <section><h2>Uso del plan</h2><Vacio titulo="Sin lecturas todavía">
    Aparecerán cuando el vigilante se conecte y lea tu uso.</Vacio></section>
  const edad = uso.leido_en ? r.ahora - uso.leido_en : Infinity
  const vieja = edad > r.lectura_max_segundos
  const problema = !r.uso_vigente ? 'La última lectura falló; se muestra la anterior.' : !uso.confiable ? 'El vigilante marcó esta lectura como no confiable.'
    : vieja ? 'La lectura es demasiado vieja para iniciar tareas.' : ''
  return (
    <section>
      <h2>Uso del plan</h2>
      <Medidor nombre="Semana" v={uso.semanal} tope={100 - lim.reserva_semanal} nota={`Reserva para ti: ${numero(lim.reserva_semanal)}%`} ahora={r.ahora} />
      <Medidor nombre="Ventana de 5 horas" v={uso.cinco_horas} tope={lim.tope_cinco_horas} nota={`No empiezan otra tarea desde ${numero(lim.tope_cinco_horas - r.margen_arranque)}% y paran en ${numero(lim.tope_cinco_horas)}%`} ahora={r.ahora} />
      <p className={problema ? 'error' : 'tenue'}>{uso.leido_en ? `Leído hace ${duracion(edad)}` : 'Sin hora de lectura'}{uso.plan ? ` · ${uso.plan}` : ''}. {problema}</p>
      {r.vigilante.conectado && <p className="tenue">Vigilante conectado{r.vigilante.estado ? ` · ${r.vigilante.estado}` : ''}.</p>}
      <p><a href="#/uso">Ver gráficas y pronóstico</a></p>
      {uso.uso_extra && <p className="error">El uso extra está encendido y podría generar cobros. No se iniciará nada.</p>}
    </section>
  )
}

function Medidor({ nombre, v, tope, nota, ahora }) {
  const usado = v?.usado
  if (usado == null) return <div className="medidor"><div className="fila"><span>{nombre}</span><b>Sin dato</b></div></div>
  const libre = Math.max(0, tope - usado)
  return (
    <div className="medidor">
      <div className="fila"><span>{nombre}</span><b>{numero(usado)}%</b></div>
      <div className="barra" role="img" aria-label={`${nombre}: usado ${numero(usado)}%, límite de los agentes ${numero(tope)}%`}>
        <i className={usado >= tope ? 'usado lleno' : 'usado'} style={{ width: `${Math.min(100, usado)}%` }} />
        <i className="reserva" style={{ width: `${100 - tope}%` }} />
      </div>
      <p>{libre > 0 ? `Quedan ${numero(libre)} puntos para los agentes.` : 'Ya no queda uso para los agentes.'} {nota}.</p>
      {v.reinicia && <p>Reinicia {fecha(v.reinicia)}{v.reinicia > ahora ? `, en ${duracion(v.reinicia - ahora)}` : ''}.</p>}
    </div>
  )
}

function Actual({ c }) {
  return (
    <div className="tarjeta">
      <div className="fila arriba"><a className="titulo" href={`#/corrida/${c.id}`}>{c.objetivo}</a><Estado de={c.estado} /></div>
      {c.motivo && <p className="nota-estado">{c.motivo}</p>}
      <p className="tenue">{c.tareas_hechas} de {c.tareas_total} tareas · {numero(c.tokens)} tokens · {numero(c.minutos)} min</p>
      <Tareas c={c} compacto />
      <a className="boton suave" href={`#/corrida/${c.id}`}>Ver detalle, notas y controles</a>
    </div>
  )
}

function PorDecidir({ r, recargar }) {
  const [dialogo, setDialogo] = useState(null)
  const { error, correr, ocupado } = useAccion()
  const hacer = async (ruta, cuerpo) => { await api('POST', ruta, cuerpo); await recargar() }
  return (
    <section>
      <h2>Por decidir</h2>
      <Error_ texto={error} />
      <ul className="lista">
        {r.propuestas.map((c) => (
          <li key={`c${c.id}`} className="tarjeta">
            <div className="fila arriba"><a className="titulo" href={`#/corrida/${c.id}`}>{c.objetivo}</a><Estado de={c.estado} /></div>
            <p className="tenue">{c.tareas_total} {c.tareas_total === 1 ? 'tarea' : 'tareas'} · reserva {c.config.topes.reserva_semanal}% · {ORIGEN[c.origen] || 'creada por ti'}</p>
            <a className="boton principal" href={`#/corrida/${c.id}`}>Revisar y decidir</a>
          </li>))}
        {r.pedidos.map((p) => (
          <li key={`p${p.id}`} className="tarjeta">
            <p className="tenue">{p.agente} pide permiso en la corrida <a href={`#/corrida/${p.corrida_id}`}>#{p.corrida_id}</a></p>
            <p className="texto">{p.texto}</p>
            <div className="fila">
              <button onClick={() => setDialogo({ p, aprobado: true })}>Aprobar</button>
              <button className="suave" onClick={() => setDialogo({ p, aprobado: false })}>Rechazar</button>
            </div>
          </li>))}
        {r.cambios.map((x) => (
          <li key={`x${x.id}`} className="tarjeta">
            <strong>Cambio de configuración: {TIPOS[x.tipo] || x.tipo}</strong>
            <p className="nota-estado">{x.razones.join(' ')}</p>
            <Diferencias cambios={x.resumen} />
            <div className="fila">
              <button onClick={() => setDialogo({ x })}>Aprobar</button>
              <button className="suave" disabled={ocupado} onClick={() => correr(() => hacer(`/cambios/${x.id}`, { aprobar: false }))}>Rechazar</button>
            </div>
          </li>))}
      </ul>
      {dialogo?.p && <Confirmar titulo={dialogo.aprobado ? 'Aprobar el pedido' : 'Rechazar el pedido'} clave={false} texto="Respuesta para el agente (opcional)"
        boton={dialogo.aprobado ? 'Aprobar' : 'Rechazar'} onCerrar={() => setDialogo(null)}
        onConfirmar={(respuesta) => hacer(`/pedidos/${dialogo.p.id}`, { aprobado: dialogo.aprobado, respuesta })}>
        <p className="texto">{dialogo.p.texto}</p></Confirmar>}
      {dialogo?.x && <Confirmar titulo="Aprobar el cambio" boton="Aprobar" onCerrar={() => setDialogo(null)}
        onConfirmar={(clave) => hacer(`/cambios/${dialogo.x.id}`, { aprobar: true, clave })}>
        <p>{dialogo.x.razones.join(' ')}</p></Confirmar>}
    </section>
  )
}

function PorCalificar({ lista, recargar }) {
  const { error, correr, ocupado } = useAccion()
  const mandar = (ruta, cuerpo) => correr(async () => { await api('POST', ruta, cuerpo); await recargar() })
  return (
    <section>
      <div className="fila"><h2>¿Te sirvió?</h2>
        {lista.length > 1 && <button className="enlace neutro" disabled={ocupado} onClick={() => mandar('/calificar/saltar')}>Saltar todas</button>}</div>
      <p className="tenue">Así aprende qué te conviene. Si no contestas, se quitan solas a los 3 días y no cuentan.</p>
      <Error_ texto={error} />
      <ul className="lista">{lista.slice(0, 3).map((c) => (
        <li key={c.id} className="tarjeta">
          <a className="titulo" href={`#/corrida/${c.id}`}>{recortar(c.objetivo)}</a>
          <Sirvio disabled={ocupado} onElegir={(sirvio) => mandar(`/corridas/${c.id}/calificar`, { sirvio })}>
            <button className="suave" disabled={ocupado} onClick={() => mandar(`/corridas/${c.id}/calificar`, { sirvio: 'saltar' })}>Saltar</button></Sirvio>
        </li>))}</ul>
      {lista.length > 3 && <p className="tenue">Y {lista.length - 3} más.</p>}
    </section>
  )
}
