import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Turno } from './Corridas.jsx'
import Icono from './Iconos.jsx'
import { Agente, Aviso, Cabeza, Cargando, Confirmar, Error_, Vacio, avisar, hace, plural, useAccion } from './util.jsx'

const TIPOS = { problema: 'Problema', idea: 'Idea', publicacion: 'Publicación', cambio: 'Cambio en una rama', resultado: 'Resultado' }
const TONOS = { problema: 'roja', idea: 'azul', publicacion: 'ambar', cambio: 'azul', resultado: '' }
const GRAVEDAD = { alta: 'roja', media: 'ambar', baja: '' }
const ESTADOS = { usado: 'Me sirvió', descartado: 'Descartada', arreglando: 'En arreglo', por_programar: 'Por programar', programado: 'Programada' }
const ARREGLO = { propuesta: 'espera tu aprobación', aprobada: 'está en turno', corriendo: 'está trabajando', pausada: 'está en pausa', detenida: 'se detuvo', fallida: 'falló', terminada: 'ya terminó' }
const HECHO = { hacer: 'El equipo lo hace en su siguiente ronda', ya_no: 'Salió de Nuevas', usar: 'Quedó en Me sirvió', descartar: 'Quedó en Descartadas', regresar: 'Regresó a Nuevas', programar: 'Quedó en Por programar' }

/** Qué hacer con cada tarjeta, dicho para quien no conoce el sistema. */
function queHacer(h) {
  if (h.para_equipo) return 'Si te gusta, toca «Sí, háganlo»: el equipo lo hace en su siguiente ronda. No se publica ni se cobra nada. Si es una pregunta, escribe ahí tu respuesta.'
  if (h.tipo === 'publicacion') return 'Lee el texto. Si te gusta, cópialo, mándalo o publícalo tú y toca «Ya la usé».'
  if (h.tipo === 'cambio') return 'Es trabajo terminado en una copia aparte: no cambia tu sistema. Solo dile al equipo si te sirve.'
  if (h.tipo === 'resultado') return 'Es para leer. No tienes que aprobar nada.'
  return h.arreglable ? 'Si quieres que se corrija, toca «Arréglalo»: se hace en una copia aparte y no cambia tu sistema.' : 'Léelo y dile al equipo si te sirve.'
}

/** Una cosa que decidir. `r` es el resumen, para decir cuándo empezaría el arreglo. */
export function Tarjeta({ h, r, alCambiar, conCorrida = true }) {
  const [dialogo, setDialogo] = useState('')
  const [copiado, setCopiado] = useState(false)
  const a = useAccion()
  const mandar = async (accion, nota) => { await api('POST', `/bandeja/${h.id}`, { accion, nota }); avisar(HECHO[accion]); await alCambiar() }
  const nuevo = h.estado === 'nuevo'
  const corto = !h.texto && h.detalle.length > 0 && h.detalle.length <= 120
  return (
    <li className="hallazgo">
      <span className={`cuadro-icono ${TONOS[h.tipo]}`}><Icono n={h.tipo} /></span>
      <div className="cuerpo">
        <div className="fila suelta">
          <span className={`etiqueta ${h.gravedad ? GRAVEDAD[h.gravedad] : TONOS[h.tipo]}`}>{TIPOS[h.tipo]}{h.gravedad && ` · ${h.gravedad}`}{h.medio && ` · ${h.medio}`}</span>
          <Agente id={h.agente} />
          {!nuevo && <span className="etiqueta">{h.neutra ? 'Ya no aplica' : ESTADOS[h.estado]}</span>}
        </div>
        <h3>{h.titulo}</h3>
        <p className="tenue">{h.lugar && <><code>{h.lugar}</code> </>}{hace(h.creado)}{conCorrida && h.espacio && <> · <a href={`#/espacios/${h.espacio_id}`}>{h.espacio}</a></>}{conCorrida && <> · <a href={`#/corrida/${h.corrida_id}`}>Corrida #{h.corrida_id}</a></>}</p>
        {corto && <p className="texto">{h.detalle}</p>}
        {!corto && (h.texto || h.detalle) && <details><summary>{h.texto ? h.detalle ? 'Ver texto y detalle' : 'Ver texto' : 'Ver detalle'}</summary>
          {h.texto && <blockquote className="texto">{h.texto}</blockquote>}{h.detalle && <p className="texto">{h.detalle}</p>}</details>}
        {h.estado === 'arreglando' && <p className="nota-estado">El arreglo es la corrida <a href={`#/corrida/${h.corrida_arreglo}`}>#{h.corrida_arreglo}</a> y {ARREGLO[h.arreglo_estado] || h.arreglo_estado}.</p>}
        {h.nota && <p className="nota-estado">{h.nota}</p>}
        {nuevo && h.no_arreglable && !h.para_equipo && <p className="tenue">{h.no_arreglable}</p>}
        {nuevo && <p className="tenue"><b>Qué hacer:</b> {queHacer(h)}</p>}
        <div className="fila suelta botones">
          {h.para_equipo && <button className="principal" disabled={a.ocupado} onClick={() => setDialogo('hacer')}>Sí, háganlo</button>}
          {nuevo && h.arreglable && !h.para_equipo && <button className="principal" disabled={a.ocupado} onClick={() => setDialogo('arreglar')}>Arréglalo</button>}
          {nuevo && h.tipo === 'publicacion' && <button className="principal" disabled={a.ocupado} onClick={() => setDialogo('programar')}>Aprobar para programar</button>}
          {nuevo && <button className="tono" disabled={a.ocupado} onClick={() => a.correr(() => mandar('usar'))}>{h.tipo === 'publicacion' ? 'Ya la usé' : 'Me sirve'}</button>}
          {nuevo && <button disabled={a.ocupado} onClick={() => a.correr(() => mandar('descartar'))}>No me sirve</button>}
          {nuevo && <button disabled={a.ocupado} onClick={() => a.correr(() => mandar('ya_no'))}>Ya no aplica</button>}
          {(['usado', 'descartado', 'por_programar'].includes(h.estado) || (h.estado === 'arreglando' && ['fallida', 'detenida'].includes(h.arreglo_estado)))
            && <button disabled={a.ocupado} onClick={() => a.correr(() => mandar('regresar'))}>Regresar a nuevas</button>}
          {h.texto && navigator.clipboard && <button onClick={() => a.correr(async () => { await navigator.clipboard.writeText(h.texto); setCopiado(true); avisar('Texto copiado') })}>{copiado ? 'Copiado' : 'Copiar'}</button>}
        </div>
        <Error_ texto={a.error} />
      </div>
      {dialogo === 'hacer' && <Confirmar titulo="Que lo haga el equipo" boton="Sí, háganlo" clave={false} texto="Algo que deban tomar en cuenta (opcional)"
        onCerrar={() => setDialogo('')} onConfirmar={(nota) => mandar('hacer', nota)}>
        <p><b>{h.titulo}</b></p>
        <p>Se lo pasa a «{h.espacio}» y lo toman en su siguiente ronda. Si el espacio está apagado, espera a que lo enciendas.</p></Confirmar>}
      {dialogo === 'arreglar' && <Confirmar titulo="Arreglarlo" boton="Arréglalo" clave={false} onCerrar={() => setDialogo('')}
        onConfirmar={async () => { await api('POST', `/bandeja/${h.id}/arreglar`); avisar('Quedó en En arreglo'); await alCambiar() }}>
        <p><b>{h.titulo}</b></p>
        <p>El Programador hace el cambio en una rama aparte de <b>{h.repo}</b> y el Revisor lo revisa. No se integra solo: al terminar lo ves aquí.</p>
        <p className="tenue">Con este botón queda aprobado y respeta tus mismos topes.</p>
        {r && <Turno c={{ id: null, config: { topes: r.limites_efectivos } }} r={r} />}</Confirmar>}
      {dialogo === 'programar' && <Confirmar titulo="Aprobar para programar" boton="Aprobar" clave={false} texto="Cuándo o dónde (opcional)"
        onCerrar={() => setDialogo('')} onConfirmar={(nota) => mandar('programar', nota)}>
        <p>Queda en la lista «Por programar», que Claude puede leer para dejarla programada en tus redes. Desde aquí no se publica nada.</p></Confirmar>}
    </li>
  )
}

const FILTROS = [['nuevo', 'Nuevas'], ['arreglando', 'En arreglo'], ['por_programar', 'Por programar'], ['programado', 'Programadas'], ['usado', 'Me sirvió'], ['descartado', 'Descartadas']]
const VACIOS = {
  nuevo: 'Cuando una corrida termine, aquí aparece cada cosa que encontró para que la uses, la arregles o la descartes.',
  arreglando: 'Lo que mandes con «Arréglalo» aparece aquí.', por_programar: 'Las publicaciones que apruebes esperan aquí hasta quedar programadas.',
  programado: 'Aquí queda cuándo y dónde se programó cada una.', usado: 'Lo que pidas con «Sí, háganlo» o marques con «Me sirve» aparece aquí.', descartado: 'Lo que descartes aparece aquí por si te arrepientes.',
}

const QUE = [['', 'Todo'], ['decidir', 'Por decidir'], ['publicaciones', 'Textos listos'], ['trabajo', 'Trabajo hecho']]

export default function Bandeja({ r, recargar }) {
  const [filtro, setFiltro] = useState('nuevo')
  const [lista, setLista] = useState(null)
  const [que, setQue] = useState('decidir')
  const elegido = useRef('')
  const { error, correr } = useAccion()
  const traer = useCallback(() => correr(async () => {
    const l = await api('GET', `/bandeja?estado=${filtro}&limite=100${que && `&que=${que}`}`)
    if (elegido.current === filtro + que) setLista(l)   // una respuesta tardía no pisa otro filtro
  }), [filtro, que])
  useEffect(() => { elegido.current = filtro + que; setLista(null); traer() }, [traer])
  // Si llegan tarjetas mientras está abierta, se agregan sin cerrar las que ya se están leyendo.
  const total = r.bandeja.total
  const antes = useRef(total)
  useEffect(() => { if (antes.current !== total) { antes.current = total; if (lista && filtro === 'nuevo') traer() } }, [total])
  return (
    <>
      <Cabeza sobre="Lo que el equipo encontró" titulo={<>Bandeja {total > 0 && <span className="etiqueta ambar">{plural(total, 'nueva', 'nuevas')}</span>}</>}>
        Contesta solo lo que quieras: nada de aquí se publica, se cobra ni se manda solo. Cada tarjeta dice qué hacer. Las que no toques salen a los 14 días.</Cabeza>
      <div className="filtros" role="group" aria-label="Qué tarjetas ver">{FILTROS.map(([id, nombre]) =>
        <button key={id} aria-pressed={filtro === id} onClick={(e) => { setFiltro(id); e.currentTarget.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }}>{nombre}</button>)}</div>
      <div className="filtros" role="group" aria-label="De qué tipo">{QUE.map(([id, nombre]) =>
        <button key={id} aria-pressed={que === id} onClick={() => setQue(id)}>{nombre}</button>)}</div>
      {error && <Aviso tipo="error" titulo="No se pudo cargar" accion={<button onClick={traer}>Reintentar</button>}>{error}</Aviso>}
      {!lista && !error && <Cargando />}
      {lista?.length === 0 && <div className="tarjeta"><Vacio titulo="Nada por aquí">{VACIOS[filtro]}</Vacio></div>}
      {lista?.length > 0 && <ul className="tarjeta hallazgos">{lista.map((h) => <Tarjeta key={h.id} h={h} r={r} alCambiar={() => Promise.all([traer(), recargar()])} />)}</ul>}
    </>
  )
}
