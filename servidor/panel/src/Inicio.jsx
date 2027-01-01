import { useState } from 'react'
import { api } from './api.js'
import { Bloque, Cabeza, Cara, Confirmar, Estado, Error_, Sirvio, Vacio, avisar, duracion, fecha, nombreAgente, numero, plural, recortar, useAccion } from './util.jsx'
import { formato } from './fechas.js'
import Icono from './Iconos.jsx'
import { EstadoEspacio } from './Espacios.jsx'
import { Tareas } from './Corridas.jsx'
import { Diferencias } from './Ajustes.jsx'
import { Tarjeta } from './Bandeja.jsx'
import Pedir from './Pedir.jsx'

const origenes = () => ({ admin: 'propuesta por Claude', repeticion: 'la que se repite cada semana' })
const tiposDeCambio = () => ({ limites: 'límites', espacio: 'espacio', repo: 'repo permitido' })

export default function Inicio({ r, recargar }) {
  const automatico = r.modo === 'automatico'
  const pendientes = r.propuestas.length + r.pedidos.length + r.cambios.length
  const encendidos = r.espacios.filter((e) => e.estado !== 'apagado')
  return (
    <>
      <Cabeza sobre={formato({ timeZone: r.zona_horaria, weekday: 'long', day: 'numeric', month: 'long' }).format(r.ahora * 1000)} titulo="Inicio"
        accion={<a className="boton" href="#/nueva"><Icono n="mas" t={18} />Nueva corrida</a>} />
      <div className="inicio">
        <div className="columna">
          <Bloque className="en-actual" titulo="Qué está pasando ahora" icono="reloj" lado={r.corrida && <Estado de={r.corrida.estado} rechazada={r.corrida.rechazada} />}>
            {r.corrida ? <Actual c={r.corrida} ahora={r.ahora} /> :
              <Vacio icono="reloj" titulo="No hay ninguna corrida en marcha" accion={<a className="boton principal" href="#/nueva">Crear una corrida</a>}>
                Pídela con tus palabras o créala a mano. {automatico ? 'Empieza sola: el modo Automático está encendido.' : 'No arranca hasta que la apruebes.'}</Vacio>}
            {r.tambien?.length > 0 && <><p className="tenue">Al mismo tiempo:</p>
              <ul className="renglones">{r.tambien.map((c) => <li key={c.corrida_id} className="renglon">{c.agente && <Cara id={c.agente} />}<div className="cuerpo">
                <a className="titulo" href={`#/corrida/${c.corrida_id}`}>{recortar(c.objetivo, 90)}</a><p className="tenue">{c.titulo ? recortar(c.titulo, 120) : 'Por empezar la siguiente tarea.'}{c.equipo && ` · En ${c.equipo}`}</p></div></li>)}</ul></>}
          </Bloque>
          {pendientes > 0 && <PorDecidir r={r} pendientes={pendientes} recargar={recargar} />}
          {r.fila.length > 0 && <Bloque className="en-fila" titulo="En la fila" icono="fila" lado={<span className="etiqueta ambar">{r.fila.length} esperando</span>}>
            <p className="tenue">Ya están aprobadas. Empiezan solas, una tras otra.</p>
            <ol className="renglones">{r.fila.map((c) => <li key={c.id} className="renglon"><span className="etiqueta">#{c.id}</span>
              <div className="cuerpo"><a className="titulo" href={`#/corrida/${c.id}`}>{recortar(c.objetivo, 140)}</a><p className="tenue">{plural(c.tareas_total, 'tarea', 'tareas')}</p></div></li>)}</ol>
          </Bloque>}
          {encendidos.length > 0 && <Bloque className="en-espacios" titulo="Espacios" icono="espacios" lado={<a className="enlace" href="#/espacios">Ver todos</a>}>
            <ul className="renglones">{encendidos.map((e) => <li key={e.id} className="renglon"><div className="cuerpo">
              <div className="fila arriba"><a className="titulo" href={`#/espacios/${e.id}`}>{e.nombre}</a><EstadoEspacio e={e} r={r} /></div>
              <p className="tenue">{e.situacion}</p></div></li>)}</ul>
          </Bloque>}
        </div>
        <div className="columna">
          <Pedir recargar={recargar} automatico={automatico} />
          <Uso r={r} />
          {(r.a_fondo_permitido || r.a_fondo) && <AFondo r={r} recargar={recargar} />}
          {r.creditos?.equipos.length > 0 && <Creditos r={r} recargar={recargar} />}
          {r.bandeja.total > 0 && <Bloque className="en-resultados" titulo="Resultados por ver" icono="bandeja" lado={<a className="enlace" href="#/bandeja">{r.bandeja.total > 3 ? `Ver las ${r.bandeja.total}` : 'Ver bandeja'}<Icono n="adelante" t={16} /></a>}>
            <ul className="hallazgos">{r.bandeja.lista.slice(0, 3).map((h) => <Tarjeta key={h.id} h={h} r={r} alCambiar={recargar} />)}</ul>
          </Bloque>}
          {r.por_calificar.length > 0 && <PorCalificar lista={r.por_calificar} recargar={recargar} />}
        </div>
      </div>
      {r.sobrante && <Sobrante s={r.sobrante} ahora={r.ahora} automatico={automatico} />}
    </>
  )
}

// «Ahora no» guarda la hora del reinicio semanal: el aviso no vuelve antes en este navegador.
const ocultoHasta = () => { try { return Number(localStorage.getItem('aviso_oculto_hasta')) || 0 } catch { return 0 } }

function Sobrante({ s, ahora, automatico }) {
  const [hasta, setHasta] = useState(ocultoHasta)
  if (ahora < hasta) return null
  const ocultar = () => {
    setHasta(s.reinicia)
    try { localStorage.setItem('aviso_oculto_hasta', s.reinicia) } catch { /* sin almacenamiento */ }
  }
  return (
    <div className="aviso a-sobra" role="status">
      <Icono n="idea" />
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
  const mas = <a className="enlace" href="#/uso" aria-label="Ver gráficas y pronóstico del uso">Ver uso<Icono n="adelante" t={16} /></a>
  if (!uso) return <Bloque className="en-uso" titulo="Uso del plan" icono="uso" lado={mas}><Vacio icono="uso" titulo="Sin lecturas todavía">
    Aparecerán cuando el vigilante se conecte y lea tu uso.</Vacio></Bloque>
  const edad = uso.leido_en ? r.ahora - uso.leido_en : Infinity
  const vieja = edad > r.lectura_max_segundos
  const problema = !r.uso_vigente ? 'La última lectura falló; se muestra la anterior.' : !uso.confiable ? 'El vigilante marcó esta lectura como no confiable.'
    : vieja ? 'La lectura es demasiado vieja para iniciar tareas.' : ''
  return (
    <Bloque className="en-uso" titulo="Uso del plan" icono="uso" lado={mas}>
      <div className="medidores">
        <Medidor nombre="Semana" v={uso.semanal} tope={100 - lim.reserva_semanal} nota={`Reserva para ti: ${numero(lim.reserva_semanal)}%`} ahora={r.ahora} />
        <Medidor nombre="Ventana de 5 horas" v={uso.cinco_horas} tope={lim.tope_cinco_horas} nota={`No empiezan otra tarea desde ${numero(lim.tope_cinco_horas - r.margen_arranque)}%`} ahora={r.ahora} />
      </div>
      <p className={problema ? 'error' : 'tenue'}>{uso.leido_en ? `Leído hace ${duracion(edad)}` : 'Sin hora de lectura'}{uso.plan ? ` · ${uso.plan}` : ''}. {problema}</p>
      {uso.uso_extra && <p className="error">El uso extra está encendido y podría generar cobros. No se iniciará nada.</p>}
    </Bloque>
  )
}

const ratos = () => [[2, '2 horas'], [5, '5 horas'], [10, '10 horas'], [168, 'Hasta que se reinicie la semana']]

/** «Ya no voy a usar Claude»: los agentes gastan lo que sobra, sin reserva ni descansos. */
function AFondo({ r, recargar }) {
  const [abierto, setAbierto] = useState(false)
  const [horas, setHoras] = useState(5)
  const { ocupado, error, correr } = useAccion()
  const encendidos = r.espacios.filter((e) => e.estado !== 'apagado').length
  return (
    <Bloque titulo="A fondo" icono="uso" lado={r.a_fondo && <span className="etiqueta verde">Encendido</span>}>
      <p>{r.a_fondo ? `Trabajan sin descanso hasta ${fecha(r.a_fondo.hasta)} o hasta usar el ${numero(100 - r.a_fondo.reserva_semanal)}% de tu semana.`
        : 'Para cuando ya no vayas a usar Claude: los equipos trabajan sin descansos ni reserva y gastan lo que te sobra.'}</p>
      <Error_ texto={error} />
      <div className="fila suelta botones">{r.a_fondo
        ? <button disabled={ocupado} onClick={() => correr(async () => { await api('POST', '/a-fondo', { horas: 0 }); avisar('A fondo apagado'); await recargar() })}>Volver a lo normal</button>
        : <button className="principal" disabled={r.paro.activo} onClick={() => setAbierto(true)}>Ya no voy a usar Claude</button>}</div>
      {abierto && <Confirmar titulo="Trabajar a fondo" boton="Empezar" onCerrar={() => setAbierto(false)}
        onConfirmar={async (clave) => { await api('POST', '/a-fondo', { horas, clave }); avisar('A fondo encendido'); await recargar() }}>
        <label>¿Por cuánto tiempo?<select value={horas} onChange={(e) => setHoras(Number(e.target.value))}>{ratos().map(([h, n]) => <option key={h} value={h}>{n}</option>)}</select></label>
        <p>{encendidos > 0 ? `Trabajan los ${plural(encendidos, 'espacio encendido', 'espacios encendidos')}, hasta ${plural(r.carriles || 1, 'a la vez', 'a la vez')}.` : 'No tienes espacios encendidos: enciende alguno para que haya trabajo.'} Si se llena la ventana de 5 horas, esperan y siguen al reiniciarse.</p>
        <p>Mientras dure, te queda muy poco uso para ti. Puedes quitarlo cuando quieras y se apaga solo al reiniciarse la semana.</p>
        <p className="tenue">El uso extra de pago sigue prohibido.</p></Confirmar>}
    </Bloque>
  )
}

const dolares = (v) => `$${(v ?? 0).toFixed(2)}`

/** Una segunda fuente, de pago: solo cuando el plan llega a su tope y dentro de los topes en dólares de cada equipo. */
function Creditos({ r, recargar }) {
  const [abierto, setAbierto] = useState(false)
  const { ocupado, error, correr } = useAccion()
  const { encendidos, equipos } = r.creditos
  return (
    <Bloque titulo="Créditos de la API" icono="uso" lado={encendidos && <span className="etiqueta verde">Encendidos</span>}>
      <p>{encendidos ? 'Cuando tu plan llega a su tope, los agentes siguen con tus créditos de Anthropic.'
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
    </Bloque>
  )
}

function Medidor({ nombre, v, tope, nota, ahora }) {
  const usado = v?.usado
  if (usado == null) return <div className="medidor"><span className="anillo vacio-anillo"><b>—</b></span><div><strong>{nombre}</strong><p>Sin dato</p></div></div>
  const libre = Math.max(0, tope - usado)
  return (
    <div className="medidor">
      <span className={usado >= tope ? 'anillo lleno' : 'anillo'} role="img" aria-label={`${nombre}: usado ${numero(usado)}%, límite de los agentes ${numero(tope)}%`}
        style={{ '--usado': Math.min(100, usado), '--tope': Math.max(tope, Math.min(100, usado)) }}><b>{numero(usado)}%</b></span>
      <div><strong>{nombre}</strong>
        <p>{libre > 0 ? `Los agentes paran en ${numero(tope)}%: quedan ${numero(libre)} puntos.` : `Ya no queda uso para los agentes: paran en ${numero(tope)}%.`}</p>
        <p>{nota}.</p>
        {v.reinicia && <p>Reinicia {fecha(v.reinicia)}{v.reinicia > ahora ? `, en ${duracion(v.reinicia - ahora)}` : ''}.</p>}
      </div>
    </div>
  )
}

function Actual({ c, ahora }) {
  const trabaja = c.tareas.find((tarea) => tarea.estado === 'corriendo')
  const avance = c.tareas_total ? Math.round(c.tareas_hechas / c.tareas_total * 100) : 0
  return (
    <>
      <p className="tenue">Corrida #{c.id}{c.config.espacio && ` · ronda ${c.config.espacio.ronda} de ${c.config.espacio.nombre}`}</p>
      <a className="objetivo" href={`#/corrida/${c.id}`}>{recortar(c.objetivo, 180)}</a>
      {c.motivo && <p className="nota-estado">{c.motivo}</p>}
      <div className="fila suelta tenue">
        {trabaja && <span className="etiqueta azul"><i className="luz" />{nombreAgente(trabaja.agente)} {c.estado === 'corriendo' ? 'trabajando' : 'cerrando'}</span>}
        {c.iniciada && <span>Empezó hace {duracion(ahora - c.iniciada)}</span>}
        <span>{numero(c.tokens)} tokens</span>
      </div>
      <div className="fila avance"><b>Avance</b><span>{c.tareas_hechas} de {c.tareas_total} tareas</span></div>
      <div className="barra" role="img" aria-label={`Avance: ${avance}%`}><i style={{ width: `${avance}%` }} /></div>
      <Tareas c={c} compacto />
      <a className="enlace" href={`#/corrida/${c.id}`}>Ver detalle, notas y controles<Icono n="adelante" t={16} /></a>
    </>
  )
}

function PorDecidir({ r, pendientes, recargar }) {
  const [dialogo, setDialogo] = useState(null)
  const { error, correr, ocupado } = useAccion()
  const hacer = async (ruta, cuerpo, dicho) => { await api('POST', ruta, cuerpo); avisar(dicho); await recargar() }
  return (
    <Bloque className="en-decidir" titulo="Por decidir" icono="decidir" lado={<span className="etiqueta ambar">{plural(pendientes, 'pendiente', 'pendientes')}</span>}>
      <Error_ texto={error} />
      <ul className="renglones">
        {r.propuestas.map((c) => (
          <li key={`c${c.id}`} className="renglon">
            <Cara id={c.config.agentes[0]?.agente} />
            <div className="cuerpo">
              <p className="tenue">{c.estado === 'borrador' ? 'Borrador' : 'Propuesta'} #{c.id} · {origenes()[c.origen] || 'creada por ti'}</p>
              <a className="titulo" href={`#/corrida/${c.id}`}>{recortar(c.objetivo, 160)}</a>
              <p className="tenue">{plural(c.tareas_total, 'tarea', 'tareas')} · reserva {c.config.topes.reserva_semanal}%</p>
              <a className="boton principal" href={`#/corrida/${c.id}`}>Revisar y decidir</a>
            </div>
          </li>))}
        {r.pedidos.map((p) => (
          <li key={`p${p.id}`} className="renglon">
            <Cara id={p.agente} />
            <div className="cuerpo">
              <p className="tenue">{nombreAgente(p.agente)} pide permiso en la corrida <a href={`#/corrida/${p.corrida_id}`}>#{p.corrida_id}</a></p>
              <p className="texto">{p.texto}</p>
              <div className="fila suelta botones">
                <button className="tono" onClick={() => setDialogo({ p, aprobado: true })}>Aprobar</button>
                <button onClick={() => setDialogo({ p, aprobado: false })}>Rechazar</button>
              </div>
            </div>
          </li>))}
        {r.cambios.map((x) => (
          <li key={`x${x.id}`} className="renglon">
            <span className="cuadro-icono"><Icono n="ajustes" t={18} /></span>
            <div className="cuerpo">
              <strong>Cambio de configuración: {tiposDeCambio()[x.tipo] || x.tipo}</strong>
              <p className="nota-estado">{x.razones.join(' ')}</p>
              <Diferencias cambios={x.resumen} />
              <div className="fila suelta botones">
                <button className="tono" onClick={() => setDialogo({ x })}>Aprobar</button>
                <button disabled={ocupado} onClick={() => correr(() => hacer(`/cambios/${x.id}`, { aprobar: false }, 'Cambio rechazado'))}>Rechazar</button>
              </div>
            </div>
          </li>))}
      </ul>
      {dialogo?.p && <Confirmar titulo={dialogo.aprobado ? 'Aprobar el pedido' : 'Rechazar el pedido'} clave={false} texto="Respuesta para el agente (opcional)"
        boton={dialogo.aprobado ? 'Aprobar' : 'Rechazar'} onCerrar={() => setDialogo(null)}
        onConfirmar={(respuesta) => hacer(`/pedidos/${dialogo.p.id}`, { aprobado: dialogo.aprobado, respuesta }, dialogo.aprobado ? 'Permiso aprobado' : 'Permiso rechazado')}>
        <p className="texto">{dialogo.p.texto}</p></Confirmar>}
      {dialogo?.x && <Confirmar titulo="Aprobar el cambio" boton="Aprobar" onCerrar={() => setDialogo(null)}
        onConfirmar={(clave) => hacer(`/cambios/${dialogo.x.id}`, { aprobar: true, clave }, 'Cambio aprobado')}>
        <p>{dialogo.x.razones.join(' ')}</p></Confirmar>}
    </Bloque>
  )
}

function PorCalificar({ lista, recargar }) {
  const { error, correr, ocupado } = useAccion()
  const mandar = (ruta, cuerpo) => correr(async () => { await api('POST', ruta, cuerpo); await recargar() })
  return (
    <Bloque className="en-sirvio" titulo="¿Te sirvió?" lado={lista.length > 1 && <button className="enlace" disabled={ocupado} onClick={() => mandar('/calificar/saltar')}>Saltar todas</button>}>
      <p className="tenue">Así aprende qué te conviene. Si no contestas, se quitan solas a los 3 días y no cuentan.</p>
      <Error_ texto={error} />
      <ul className="renglones">{lista.slice(0, 3).map((c) => (
        <li key={c.id} className="renglon"><div className="cuerpo">
          <a className="titulo" href={`#/corrida/${c.id}`}>{recortar(c.objetivo)}</a>
          <Sirvio disabled={ocupado} onElegir={(sirvio) => mandar(`/corridas/${c.id}/calificar`, { sirvio })}>
            <button className="chico callado" disabled={ocupado} onClick={() => mandar(`/corridas/${c.id}/calificar`, { sirvio: 'saltar' })}>Saltar</button></Sirvio>
        </div></li>))}</ul>
      {lista.length > 3 && <p className="tenue">Y {lista.length - 3} más.</p>}
    </Bloque>
  )
}
