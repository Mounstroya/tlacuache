import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Turno } from './Corridas.jsx'
import Icono from './Iconos.jsx'
import { Agente, Aviso, Cabeza, Cargando, Confirmar, Error_, Vacio, avisar, hace, plural, useAccion } from './util.jsx'

const TIPOS = { problema: 'Problema', idea: 'Idea', publicacion: 'Publicación', cambio: 'Cambio en una rama', resultado: 'Resultado' }
const TONOS = { problema: 'roja', idea: 'azul', publicacion: 'ambar', cambio: 'azul', resultado: '' }
const GRAVEDAD = { alta: 'roja', media: 'ambar', baja: '' }
const ESTADOS = { usado: 'Usada', descartado: 'Descartada', arreglando: 'En arreglo', por_programar: 'Por programar', programado: 'Programada' }
const ARREGLO = { propuesta: 'espera tu aprobación', aprobada: 'está en turno', corriendo: 'está trabajando', pausada: 'está en pausa', detenida: 'se detuvo', fallida: 'falló', terminada: 'ya terminó' }
const HECHO = { usar: 'Quedó en Usadas', descartar: 'Quedó en Descartadas', regresar: 'Regresó a Nuevas', programar: 'Quedó en Por programar' }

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
          {!nuevo && <span className="etiqueta">{ESTADOS[h.estado]}</span>}
        </div>
        <h3>{h.titulo}</h3>
        <p className="tenue">{h.lugar && <><code>{h.lugar}</code> </>}{hace(h.creado)}{conCorrida && <> · <a href={`#/corrida/${h.corrida_id}`}>Corrida #{h.corrida_id}</a></>}</p>
        {corto && <p className="texto">{h.detalle}</p>}
        {!corto && (h.texto || h.detalle) && <details><summary>{h.texto ? h.detalle ? 'Ver texto y detalle' : 'Ver texto' : 'Ver detalle'}</summary>
          {h.texto && <blockquote className="texto">{h.texto}</blockquote>}{h.detalle && <p className="texto">{h.detalle}</p>}</details>}
        {h.estado === 'arreglando' && <p className="nota-estado">El arreglo es la corrida <a href={`#/corrida/${h.corrida_arreglo}`}>#{h.corrida_arreglo}</a> y {ARREGLO[h.arreglo_estado] || h.arreglo_estado}.</p>}
        {h.nota && <p className="nota-estado">{h.nota}</p>}
        {nuevo && h.no_arreglable && <p className="tenue">{h.no_arreglable}</p>}
        <div className="fila suelta botones">
          {nuevo && h.arreglable && <button className="principal" disabled={a.ocupado} onClick={() => setDialogo('arreglar')}>Arréglalo</button>}
          {nuevo && h.tipo === 'publicacion' && <button className="principal" disabled={a.ocupado} onClick={() => setDialogo('programar')}>Aprobar para programar</button>}
          {nuevo && <button className="tono" disabled={a.ocupado} onClick={() => a.correr(() => mandar('usar'))}>Usar</button>}
          {nuevo && <button disabled={a.ocupado} onClick={() => a.correr(() => mandar('descartar'))}>Descartar</button>}
          {(['usado', 'descartado', 'por_programar'].includes(h.estado) || (h.estado === 'arreglando' && ['fallida', 'detenida'].includes(h.arreglo_estado)))
            && <button disabled={a.ocupado} onClick={() => a.correr(() => mandar('regresar'))}>Regresar a nuevas</button>}
          {h.texto && navigator.clipboard && <button onClick={() => a.correr(async () => { await navigator.clipboard.writeText(h.texto); setCopiado(true); avisar('Texto copiado') })}>{copiado ? 'Copiado' : 'Copiar'}</button>}
        </div>
        <Error_ texto={a.error} />
      </div>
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

const FILTROS = [['nuevo', 'Nuevas'], ['arreglando', 'En arreglo'], ['por_programar', 'Por programar'], ['programado', 'Programadas'], ['usado', 'Usadas'], ['descartado', 'Descartadas']]
const VACIOS = {
  nuevo: 'Cuando una corrida termine, aquí aparece cada cosa que encontró para que la uses, la arregles o la descartes.',
  arreglando: 'Lo que mandes con «Arréglalo» aparece aquí.', por_programar: 'Las publicaciones que apruebes esperan aquí hasta quedar programadas.',
  programado: 'Aquí queda cuándo y dónde se programó cada una.', usado: 'Lo que marques con «Usar» aparece aquí.', descartado: 'Lo que descartes aparece aquí por si te arrepientes.',
}

export default function Bandeja({ r, recargar }) {
  const [filtro, setFiltro] = useState('nuevo')
  const [lista, setLista] = useState(null)
  const elegido = useRef(filtro)
  const { error, correr } = useAccion()
  const traer = useCallback(() => correr(async () => {
    const l = await api('GET', `/bandeja?estado=${filtro}&limite=100`)
    if (elegido.current === filtro) setLista(l)   // una respuesta tardía no pisa otro filtro
  }), [filtro])
  useEffect(() => { elegido.current = filtro; setLista(null); traer() }, [traer])
  // Si llegan tarjetas mientras está abierta, se agregan sin cerrar las que ya se están leyendo.
  const total = r.bandeja.total
  useEffect(() => { if (lista && filtro === 'nuevo' && total !== lista.length && lista.length < 100) traer() }, [total])
  return (
    <>
      <Cabeza sobre="Lo que el equipo encontró" titulo={<>Bandeja {total > 0 && <span className="etiqueta ambar">{plural(total, 'nueva', 'nuevas')}</span>}</>}>
        Usar y descartar le enseñan qué te sirve. Las que no toques salen de «Nuevas» a los 14 días y no cuentan.</Cabeza>
      <div className="filtros" role="group" aria-label="Qué tarjetas ver">{FILTROS.map(([id, nombre]) =>
        <button key={id} aria-pressed={filtro === id} onClick={(e) => { setFiltro(id); e.currentTarget.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }}>{nombre}</button>)}</div>
      {error && <Aviso tipo="error" titulo="No se pudo cargar" accion={<button onClick={traer}>Reintentar</button>}>{error}</Aviso>}
      {!lista && !error && <Cargando />}
      {lista?.length === 0 && <div className="tarjeta"><Vacio titulo="Nada por aquí">{VACIOS[filtro]}</Vacio></div>}
      {lista?.length > 0 && <ul className="tarjeta hallazgos">{lista.map((h) => <Tarjeta key={h.id} h={h} r={r} alCambiar={() => Promise.all([traer(), recargar()])} />)}</ul>}
    </>
  )
}
