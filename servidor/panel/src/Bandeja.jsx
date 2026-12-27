import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { Turno } from './Corridas.jsx'
import { Aviso, Confirmar, Error_, Vacio, fecha, useAccion } from './util.jsx'

const TIPOS = { problema: 'Problema', idea: 'Idea', publicacion: 'Publicación', cambio: 'Cambio en una rama', resultado: 'Resultado' }
const ESTADOS = { usado: 'Usada', descartado: 'Descartada', arreglando: 'En arreglo', por_programar: 'Por programar', programado: 'Programada' }
const ARREGLO = { propuesta: 'espera tu aprobación', aprobada: 'está en turno', corriendo: 'está trabajando', pausada: 'está en pausa', detenida: 'se detuvo', fallida: 'falló', terminada: 'ya terminó' }

/** Una cosa que decidir. `r` es el resumen, para decir cuándo empezaría el arreglo. */
export function Tarjeta({ h, r, alCambiar, conCorrida = true }) {
  const [dialogo, setDialogo] = useState('')
  const [copiado, setCopiado] = useState(false)
  const a = useAccion()
  const mandar = async (accion, nota) => { await api('POST', `/bandeja/${h.id}`, { accion, nota }); await alCambiar() }
  const nuevo = h.estado === 'nuevo'
  const largo = h.detalle.length > 260
  return (
    <li className="tarjeta hallazgo">
      <p className="tenue fila">
        <span>{h.gravedad && <b className={`gravedad g-${h.gravedad}`}>{h.gravedad}</b>}{TIPOS[h.tipo]}{h.medio && ` · ${h.medio}`} · {h.agente}</span>
        {!nuevo && <span className="estado">{ESTADOS[h.estado]}</span>}
      </p>
      <p className="titulo">{h.titulo}</p>
      {h.lugar && <p><code>{h.lugar}</code></p>}
      {h.texto && <blockquote className="texto">{h.texto}</blockquote>}
      {h.detalle && (largo ? <details><summary>{h.detalle.slice(0, 160)}…</summary><p className="texto">{h.detalle}</p></details> : <p className="texto">{h.detalle}</p>)}
      {h.estado === 'arreglando' && <p className="nota-estado">El arreglo es la corrida <a href={`#/corrida/${h.corrida_arreglo}`}>#{h.corrida_arreglo}</a> y {ARREGLO[h.arreglo_estado] || h.arreglo_estado}.</p>}
      {h.nota && <p className="nota-estado">{h.nota}</p>}
      {nuevo && h.no_arreglable && <p className="tenue">{h.no_arreglable}</p>}
      <div className="fila">
        {nuevo && h.arreglable && <button className="principal" disabled={a.ocupado} onClick={() => setDialogo('arreglar')}>Arréglalo</button>}
        {nuevo && h.tipo === 'publicacion' && <button className="principal" disabled={a.ocupado} onClick={() => setDialogo('programar')}>Aprobar para programar</button>}
        {nuevo && <button disabled={a.ocupado} onClick={() => a.correr(() => mandar('usar'))}>Usar</button>}
        {nuevo && <button className="suave" disabled={a.ocupado} onClick={() => a.correr(() => mandar('descartar'))}>Descartar</button>}
        {(['usado', 'descartado', 'por_programar'].includes(h.estado) || (h.estado === 'arreglando' && ['fallida', 'detenida'].includes(h.arreglo_estado)))
          && <button className="suave" disabled={a.ocupado} onClick={() => a.correr(() => mandar('regresar'))}>Regresar a nuevas</button>}
        {h.texto && navigator.clipboard && <button className="suave" onClick={() => a.correr(async () => { await navigator.clipboard.writeText(h.texto); setCopiado(true) })}>{copiado ? 'Copiado' : 'Copiar'}</button>}
        {conCorrida && <a className="tenue" href={`#/corrida/${h.corrida_id}`}>Corrida #{h.corrida_id}</a>}
      </div>
      <Error_ texto={a.error} />
      {dialogo === 'arreglar' && <Confirmar titulo="Arreglarlo" boton="Arréglalo" clave={false} onCerrar={() => setDialogo('')}
        onConfirmar={async () => { await api('POST', `/bandeja/${h.id}/arreglar`); await alCambiar() }}>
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
  const { error, correr } = useAccion()
  const traer = useCallback(() => correr(async () => setLista(await api('GET', `/bandeja?estado=${filtro}&limite=100`))), [filtro])
  useEffect(() => { setLista(null); traer() }, [traer])
  return (
    <>
      <h1>Bandeja</h1>
      <div className="filtros" role="group" aria-label="Qué tarjetas ver">{FILTROS.map(([id, nombre]) =>
        <button key={id} className={filtro === id ? 'principal' : 'suave'} aria-pressed={filtro === id} onClick={() => setFiltro(id)}>{nombre}</button>)}</div>
      {error && <Aviso tipo="error" titulo="No se pudo cargar" accion={<button onClick={traer}>Reintentar</button>}>{error}</Aviso>}
      {!lista && !error && <p className="tenue">Cargando…</p>}
      {lista?.length === 0 && <Vacio titulo="Nada por aquí">{VACIOS[filtro]}</Vacio>}
      {filtro === 'nuevo' && lista?.length > 0 && <p className="tenue">Usar y descartar le enseñan qué te sirve. Las que no toques salen de «Nuevas» a los 14 días y no cuentan.</p>}
      <ul className="lista angosta">{lista?.map((h) => <Tarjeta key={h.id} h={h} r={r} alCambiar={() => Promise.all([traer(), recargar()])} />)}</ul>
    </>
  )
}
