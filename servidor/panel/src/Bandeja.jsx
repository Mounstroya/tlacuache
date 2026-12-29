import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Turno } from './Corridas.jsx'
import Icono from './Iconos.jsx'
import { Agente, Aviso, Cabeza, Cargando, Confirmar, Error_, Vacio, avisar, hace, numero, useAccion } from './util.jsx'

/* Los textos se arman al dibujar, en frases completas: así se pueden traducir. Lo que promete cada una es lo que hace
   servidor/app/acciones.py; si allá cambia algo, aquí también. */

const DIAS_VISIBLES = 14    // igual que VISIBLES en hallazgos.py
const LARGO = 160           // desde aquí, la explicación del agente se pliega
const LARGO_TEXTO = 420     // y el texto de una publicación

const deEquipo = (h) => Boolean(h.espacio_id) && ['problema', 'idea'].includes(h.tipo)
const esPregunta = (h) => deEquipo(h) && h.titulo.includes('?')
const yaNoSale = (h) => h.creado < Date.now() / 1000 - DIAS_VISIBLES * 86400
const tono = (h) => ({ alta: 'roja', media: 'ambar' })[h.gravedad] || ''

const gravedadDicha = (g) => ({ alta: 'Urgente', media: 'Importante', baja: 'Puede esperar' })[g]

/** Qué es la tarjeta, para quien no conoce el sistema. */
function queEs(h) {
  if (esPregunta(h)) return 'El equipo te pregunta algo'
  return {
    problema: deEquipo(h) ? 'El equipo encontró un problema' : 'Un agente encontró un problema',
    idea: deEquipo(h) ? 'El equipo te propone una idea' : 'Un agente te propone una idea',
    publicacion: 'Un texto listo para publicar o mandar',
    cambio: h.estado === 'nuevo' ? 'Un cambio terminado, en una copia aparte' : 'Un cambio terminado',
    resultado: 'Un trabajo terminado, para leer',
  }[h.tipo]
}

/** Qué conviene hacer y por qué. Son reglas fijas con lo que ya trae la tarjeta: no opina una IA. */
function queRecomendamos(h) {
  return {
    problema: anteProblemaOIdea,
    idea: anteProblemaOIdea,
    publicacion: () => 'Te recomendamos leerlo y, si te gusta, copiarlo para publicarlo o mandarlo tú. No sale solo.',
    cambio: () => 'Te recomendamos decir si te sirve, para que sepan qué repetir. También puedes dejarla.',
    resultado: () => 'Es para leer; puedes dejarla. No hay nada que aprobar.',
  }[h.tipo](h)
}

function anteProblemaOIdea(h) {
  if (esPregunta(h)) return {
    alta: 'Te recomendamos contestar pronto: el equipo la marcó como urgente.',
    media: 'Te recomendamos contestar: el equipo la marcó como importante.',
    baja: 'Contesta cuando quieras: el equipo la marcó como algo que puede esperar.',
  }[h.gravedad] || 'Te recomendamos contestar, para que el equipo sepa qué hacer.'
  if (h.para_equipo) return {
    alta: 'Te recomendamos decirles que sí: lo marcaron como urgente.',
    media: 'Te recomendamos decirles que sí: lo marcaron como importante.',
    baja: 'Puede esperar. Diles que sí solo si quieres que lo hagan.',
  }[h.gravedad] || 'Si estás de acuerdo, te recomendamos decirles que sí: no empiezan sin tu respuesta.'
  if (h.arreglable) return {
    alta: 'Te recomendamos pedir el arreglo: está marcado como urgente.',
    media: 'Te recomendamos pedir el arreglo: está marcado como importante.',
    baja: 'Puede esperar. Pide el arreglo solo si te importa.',
  }[h.gravedad] || 'Si estás de acuerdo, te recomendamos pedir el arreglo.'
  return {
    alta: 'Te recomendamos leerla pronto: está marcada como urgente. Desde aquí no se puede pedir el arreglo.',
    media: 'Te recomendamos leerla: está marcada como importante. Desde aquí no se puede pedir el arreglo.',
  }[h.gravedad] || 'Es para leer; puedes dejarla. Desde aquí no se puede pedir el arreglo.'
}

/** Las respuestas posibles: la primera es la recomendada, la segunda queda a la vista y las demás se pliegan. */
function respuestas(h) {
  if (h.estado !== 'nuevo') {
    const fallo = h.estado === 'arreglando' && ['fallida', 'detenida'].includes(h.arreglo_estado)
    return [...(fallo || ['usado', 'descartado', 'por_programar'].includes(h.estado) ? ['regresar'] : []), ...(h.texto ? ['copiar'] : [])]
  }
  if (h.tipo === 'publicacion') return ['copiar', 'usar', 'programar', 'descartar', 'ya_no']
  const copiar = h.texto ? ['copiar'] : []
  if (h.para_equipo) return ['hacer', 'descartar', 'usar', 'ya_no', ...copiar]
  if (h.arreglable) return ['arreglar', 'descartar', 'usar', 'ya_no', ...copiar]
  return ['usar', 'descartar', 'ya_no', ...copiar]
}

const nombreDe = (accion, h, copiado) => ({
  hacer: 'Sí, háganlo',
  arreglar: 'Arréglalo',
  programar: 'Aprobar para programar',
  usar: h.tipo === 'publicacion' ? 'Ya la usé' : 'Me sirve',
  descartar: 'No me sirve',
  ya_no: 'Ya no aplica',
  regresar: 'Regresar a nuevas',
  copiar: copiado ? 'Copiado' : 'Copiar',
})[accion]

/** Qué pasa al tocar cada botón. */
function quePasa(accion, h, copiado) {
  return {
    hacer: () => esPregunta(h) ? 'Le dices que sí al equipo. Antes de mandarlo puedes escribir tu respuesta; la recibe en su siguiente ronda.'
      : 'El equipo lo recibe como instrucción en su siguiente ronda. Antes de mandarlo puedes agregar algo.',
    arreglar: () => 'Un agente lo corrige en una copia aparte y otro lo revisa. El cambio no se instala solo. Antes de empezar te pide confirmar.',
    programar: () => 'La apruebas y queda en «Por programar», donde Claude puede leerla para programarla. Desde aquí no se publica.',
    usar: () => ({
      publicacion: 'Anota que ya la publicaste o la mandaste. Pasa a «Me sirvió».',
      cambio: 'Solo les enseña qué te gusta: no lo instala ni lo junta con tu sistema. Pasa a «Me sirvió».',
      resultado: 'Solo les enseña qué te gusta. Pasa a «Me sirvió».',
    })[h.tipo] || 'Solo les enseña qué te gusta: no pide que se haga nada. Pasa a «Me sirvió».',
    descartar: () => 'Solo les enseña qué no te gusta. Sale de Nuevas y pasa a «Descartadas».',
    ya_no: () => 'La quita de Nuevas sin calificar a nadie. Pasa a «Descartadas».',
    regresar: () => yaNoSale(h) ? 'Puedes contestarla otra vez, pero tiene más de 14 días y ya no sale en Nuevas: solo la verás en su corrida.'
      : deEquipo(h) && h.estado === 'usado' ? 'Vuelve a Nuevas para que contestes otra vez. Si ya se lo pediste al equipo, eso no se cancela.'
        : 'Vuelve a Nuevas para que contestes otra vez.',
    copiar: () => copiado ? 'Ya está copiado: pégalo donde lo vayas a publicar o mandar.' : 'Copia el texto para que lo pegues donde quieras. No se manda ni se publica.',
  }[accion]()
}

/** El recado al terminar: qué pasó y dónde quedó. */
const queQuedo = (accion, h) => ({
  hacer: 'Se lo pasamos al equipo. Quedó en «Me sirvió».',
  arreglar: 'Arreglo aprobado. Quedó en «En arreglo».',
  programar: 'Aprobada, sin publicar. Quedó en «Por programar».',
  usar: 'Anotado. Quedó en «Me sirvió».',
  descartar: 'Anotado. Quedó en «Descartadas».',
  ya_no: 'La quitamos sin calificar a nadie. Quedó en «Descartadas».',
  regresar: yaNoSale(h) ? 'Ya puedes contestarla otra vez, en su corrida.' : 'Regresó a «Nuevas».',
  copiar: 'Texto copiado.',
})[accion]

/** En qué quedó una tarjeta que ya se contestó. */
const enQueQuedo = (h) => ({
  usado: h.neutra ? 'Ya está incluido' : 'Me sirvió',
  descartado: h.neutra ? 'Ya no aplica' : 'Descartada',
  arreglando: 'En arreglo',
  por_programar: 'Por programar',
  programado: 'Programada',
})[h.estado]

const comoVaElArreglo = (estado) => ({
  propuesta: 'El arreglo espera a que lo apruebes.',
  aprobada: 'El arreglo está aprobado y empieza solo cuando le toque.',
  corriendo: 'Los agentes están trabajando en el arreglo.',
  pausada: 'El arreglo está en pausa.',
  detenida: 'El arreglo se detuvo antes de terminar. Si todavía lo quieres, regresa la tarjeta a Nuevas y pídelo otra vez.',
  fallida: 'El arreglo falló. Si todavía lo quieres, regresa la tarjeta a Nuevas y pídelo otra vez.',
  terminada: 'El arreglo ya terminó. Ábrelo para ver en qué quedó.',
})[estado] || 'Abre el arreglo para ver cómo va.'

/** También sirve sin conexión segura (http), donde el navegador no ofrece el portapapeles. */
async function copiarTexto(texto) {
  try { await navigator.clipboard.writeText(texto); return } catch { /* no hay o no dio permiso: se intenta a la antigua */ }
  const antes = document.activeElement
  const caja = document.createElement('textarea')
  caja.value = texto
  caja.readOnly = true
  caja.className = 'oculto'
  document.body.append(caja)
  caja.select()
  const listo = document.execCommand('copy')
  caja.remove()
  antes?.focus?.()
  if (!listo) throw new Error('No se pudo copiar. Selecciona el texto y cópialo a mano.')
}

const Respuesta = ({ id, nombre, pasa, clase, ocupado, onTocar }) => (
  <li>
    <button className={clase} disabled={ocupado} aria-describedby={id} onClick={onTocar}>{nombre}</button>
    <p id={id}>{pasa}</p>
  </li>
)

/** Una cosa que decidir. `r` es el resumen, para decir cuándo empezaría el arreglo. */
export function Tarjeta({ h, r, alCambiar, conCorrida = true }) {
  const [dialogo, setDialogo] = useState('')
  const [copiado, setCopiado] = useState(false)
  const a = useAccion()
  const nuevo = h.estado === 'nuevo'
  const mandar = async (accion, nota) => {
    await (accion === 'arreglar' ? api('POST', `/bandeja/${h.id}/arreglar`) : api('POST', `/bandeja/${h.id}`, { accion, nota }))
    avisar(queQuedo(accion, h))
    await alCambiar()
  }
  // Sin apagar el botón mientras copia: quien usa el teclado perdería el lugar.
  const copiar = async () => {
    a.setError('')
    try { await copiarTexto(h.texto); setCopiado(true); avisar(queQuedo('copiar', h)) } catch (e) { a.setError(e.message) }
  }
  const tocar = (accion) => {
    if (['hacer', 'arreglar', 'programar'].includes(accion)) setDialogo(accion)
    else if (accion === 'copiar') copiar()
    else a.correr(() => mandar(accion))
  }
  const todas = respuestas(h)
  // Después de copiar una publicación, lo que sigue es decir que ya se usó.
  const principal = !nuevo ? '' : h.tipo === 'publicacion' && copiado ? 'usar' : todas[0]
  const respuesta = (accion) => <Respuesta key={accion} id={`pasa-${h.id}-${accion}`} nombre={nombreDe(accion, h, copiado)} pasa={quePasa(accion, h, copiado)}
    clase={accion === principal ? 'principal' : undefined} ocupado={a.ocupado} onTocar={() => tocar(accion)} />
  const motivo = nuevo && !h.para_equipo && h.no_arreglable
  return (
    <li className="hallazgo">
      <div className="cuerpo">
        <div className="que-es">
          <span className={`cuadro-icono ${tono(h)}`}><Icono n={esPregunta(h) ? 'decidir' : h.tipo} t={18} /></span>
          <b>{queEs(h)}</b>
          {h.gravedad && <span className={`etiqueta ${tono(h)}`}>{gravedadDicha(h.gravedad)}</span>}
          {h.medio && <span className="etiqueta">{h.medio}</span>}
          {!nuevo && <span className="etiqueta">{enQueQuedo(h)}</span>}
        </div>
        <h3>{h.titulo}</h3>
        <p className="tenue origen"><Agente id={h.agente} /><span>{hace(h.creado)}</span>{conCorrida && h.espacio && <a href={`#/espacios/${h.espacio_id}`}>{h.espacio}</a>}{conCorrida && <a href={`#/corrida/${h.corrida_id}`}>Corrida #{h.corrida_id}</a>}</p>
        {h.texto && (h.texto.length <= LARGO_TEXTO ? <blockquote className="texto">{h.texto}</blockquote>
          : <details><summary>Leer el texto completo</summary><blockquote className="texto">{h.texto}</blockquote></details>)}
        {h.detalle && (h.detalle.length <= LARGO ? <p className="texto">{h.detalle}</p>
          : <details><summary>Leer la explicación</summary><p className="texto">{h.detalle}</p></details>)}
        {h.estado === 'arreglando' && <p className="nota-estado">{comoVaElArreglo(h.arreglo_estado)} <a href={`#/corrida/${h.corrida_arreglo}`}>Ver el arreglo</a></p>}
        {h.nota && <p className="nota-estado">{h.nota}</p>}
        {nuevo && <p className="consejo">{queRecomendamos(h)}</p>}
        {todas.length > 0 && <ul className="respuestas">{todas.slice(0, 2).map(respuesta)}</ul>}
        <Error_ texto={a.error} />
        {todas.length > 2 && <details><summary>Otras respuestas</summary><ul className="respuestas">{todas.slice(2).map(respuesta)}</ul></details>}
        {(h.lugar || h.repo || motivo) && <details className="tecnico"><summary>Detalle técnico</summary>
          <dl className="lista-datos">
            {h.lugar && <><dt>{h.tipo === 'cambio' ? 'Rama' : 'Lugar'}</dt><dd><code>{h.lugar}</code></dd></>}
            {h.repo && <><dt>Repo</dt><dd><code>{h.repo}</code></dd></>}
            {motivo && <><dt>Por qué no se puede pedir el arreglo</dt><dd>{motivo}</dd></>}
            <dt>Número de tarjeta</dt><dd>#{h.id}</dd>
          </dl></details>}
      </div>
      {dialogo === 'hacer' && <Confirmar titulo={esPregunta(h) ? 'Contestar que sí' : 'Que lo haga el equipo'} boton="Sí, háganlo" clave={false}
        texto={esPregunta(h) ? 'Tu respuesta o algo que deban tomar en cuenta (opcional)' : 'Algo que deban tomar en cuenta (opcional)'}
        onCerrar={() => setDialogo('')} onConfirmar={(nota) => mandar('hacer', nota)}>
        <p><b>{h.titulo}</b></p>
        <p>{`Se lo pasamos a «${h.espacio}» y lo toman en su siguiente ronda. Si el espacio está apagado, espera a que lo enciendas.`}</p></Confirmar>}
      {dialogo === 'arreglar' && <Confirmar titulo="Pedir el arreglo" boton="Arréglalo" clave={false} onCerrar={() => setDialogo('')} onConfirmar={() => mandar('arreglar')}>
        <p><b>{h.titulo}</b></p>
        <p>{`El Programador hace el cambio en una copia aparte de «${h.repo}» y el Revisor lo revisa. No se instala solo: al terminar lo ves aquí.`}</p>
        <p className="tenue">Con este botón queda aprobado. Gasta de tu plan y respeta tus mismos topes.</p>
        {r && <Turno c={{ id: null, config: { topes: r.limites_efectivos } }} r={r} />}</Confirmar>}
      {dialogo === 'programar' && <Confirmar titulo="Aprobar para programar" boton="Aprobar" clave={false} texto="Cuándo o dónde (opcional)"
        onCerrar={() => setDialogo('')} onConfirmar={(nota) => mandar('programar', nota)}>
        <p>Queda en «Por programar», que Claude puede leer para dejarla programada en tus redes. Desde aquí no se publica nada.</p></Confirmar>}
    </li>
  )
}

const filtros = () => [['nuevo', 'Nuevas'], ['arreglando', 'En arreglo'], ['por_programar', 'Por programar'], ['programado', 'Programadas'], ['usado', 'Me sirvió'], ['descartado', 'Descartadas']]
const tipos = () => [['', 'Todo'], ['decidir', 'Problemas e ideas'], ['publicaciones', 'Textos listos'], ['trabajo', 'Trabajo terminado']]

const siNoHay = (filtro) => ({
  nuevo: 'Cuando los agentes terminen algo, aquí te decimos qué es y qué te recomendamos hacer.',
  arreglando: 'Lo que pidas con «Arréglalo» aparece aquí.',
  por_programar: 'Los textos que apruebes con «Aprobar para programar» esperan aquí hasta quedar programados.',
  programado: 'Aquí queda cuándo y dónde se programó cada texto.',
  usado: 'Lo que pidas con «Sí, háganlo» o marques con «Me sirve» o «Ya la usé» aparece aquí.',
  descartado: 'Lo que marques con «No me sirve» o «Ya no aplica» aparece aquí, por si te arrepientes.',
})[filtro]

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
  const hayOtras = que !== '' && filtro === 'nuevo' && total > 0
  return (
    <>
      <Cabeza sobre="Lo que entregaron los agentes" titulo={<>Bandeja {total > 0 && <span className="etiqueta ambar">{total === 1 ? '1 nueva' : `${numero(total)} nuevas`}</span>}</>}>
        Cada tarjeta dice qué es, qué te recomendamos y qué pasa con cada botón. Contesta solo las que quieras: contestar no publica ni cobra nada. Las que no toques salen de Nuevas a los 14 días.</Cabeza>
      <div className="filtros" role="group" aria-label="Qué tarjetas ver">{filtros().map(([id, nombre]) =>
        <button key={id} aria-pressed={filtro === id} onClick={(e) => { setFiltro(id); e.currentTarget.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }}>{nombre}</button>)}</div>
      <div className="filtros" role="group" aria-label="De qué tipo">{tipos().map(([id, nombre]) =>
        <button key={id} aria-pressed={que === id} onClick={() => setQue(id)}>{nombre}</button>)}</div>
      {error && <Aviso tipo="error" titulo="No se pudo cargar" accion={<button onClick={traer}>Reintentar</button>}>{error}</Aviso>}
      {!lista && !error && <Cargando />}
      {lista?.length === 0 && <div className="tarjeta">{hayOtras
        ? <Vacio titulo="No hay nuevas de este tipo" accion={<button onClick={() => setQue('')}>Ver todo</button>}>Tienes otras tarjetas nuevas en «Todo».</Vacio>
        : <Vacio titulo="No hay tarjetas aquí">{siNoHay(filtro)}</Vacio>}</div>}
      {lista?.length > 0 && <ul className="tarjeta hallazgos">{lista.map((h) => <Tarjeta key={h.id} h={h} r={r} alCambiar={() => Promise.all([traer(), recargar()])} />)}</ul>}
    </>
  )
}
