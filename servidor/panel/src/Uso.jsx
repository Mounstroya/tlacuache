import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { AjustesCreditos } from './Creditos.jsx'
import { formato } from './fechas.js'
import { Aviso, Bloque, Cabeza, Cara, Cargando, Vacio, colorAgente, duracion, fecha, leerZona, numero, plural, useAccion } from './util.jsx'

const enZona = (s, o) => formato({ timeZone: leerZona(), hourCycle: 'h23', ...o }).format(s * 1000)
const hora = (s) => enZona(s, { hour: '2-digit', minute: '2-digit' })
const deDia = (iso, o) => formato({ timeZone: 'UTC', ...o }).format(new Date(`${iso}T12:00:00Z`))
const pct = (n) => `${numero(n)}\u00a0%`

/** Ancho del contenedor. La referencia es una función porque la gráfica puede aparecer después, al llegar los datos. */
function useAncho() {
  const nodo = useRef(null)
  const [ancho, setAncho] = useState(0)
  const ref = useCallback((n) => {
    nodo.current?.o.disconnect()
    if (!n) { nodo.current = null; return }
    setAncho(n.clientWidth)
    const o = new ResizeObserver(([e]) => setAncho((antes) => Math.floor(e.contentRect.width) || antes))
    o.observe(n)
    nodo.current = { n, o }
  }, [])
  return [ref, ancho]
}

const Globo = ({ x, ancho, children }) => <div className="globo" aria-hidden="true" style={x > ancho / 2 ? { right: ancho - x + 10 } : { left: x + 10 }}>{children}</div>

/** Porcentaje usado a lo largo de una ventana, con el punto donde paran los agentes y, si hay, el pronóstico. */
function Linea({ v, marcas, momento, etiqueta }) {
  const [ref, ancho] = useAncho()
  const [i, setI] = useState(null)
  const alto = 210, izq = 40, der = 14, arr = 14, aba = 26
  const x = (segundo) => izq + (segundo - v.inicia) / (v.reinicia - v.inicia) * (ancho - izq - der)
  const y = (n) => arr + (1 - Math.min(100, n) / 100) * (alto - arr - aba)
  const p = v.puntos
  const ultimo = p.at(-1)
  const f = v.pronostico && !v.pronostico.pronto ? v.pronostico : null
  const fin = f && ultimo && (f.se_acaba ? [Math.max(f.se_acaba, ultimo[0]), 100] : [v.reinicia, f.al_final])
  const mover = (e) => {
    if (!p.length) return
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left
    setI(p.reduce((m, q, k) => Math.abs(x(q[0]) - px) < Math.abs(x(p[m][0]) - px) ? k : m, 0))
  }
  const sel = i !== null && p[i]
  return (
    <div className="grafica" ref={ref} onPointerMove={mover} onPointerDown={mover} onPointerLeave={() => setI(null)}>
      {ancho > 0 && <svg width={ancho} height={alto} role="img" aria-label={etiqueta}>
        {[0, 25, 50, 75, 100].map((n) => <g key={n}><line className="reja" x1={izq} x2={ancho - der} y1={y(n)} y2={y(n)} />
          <text x={izq - 8} y={y(n) + 4} textAnchor="end">{n}%</text></g>)}
        {marcas.map((m) => <g key={m.desde}>{m.raya && <line className="reja" x1={x(m.desde)} x2={x(m.desde)} y1={y(100)} y2={y(0)} />}
          {m.texto && <text x={x(m.en ?? m.desde)} y={alto - 8} textAnchor="middle">{m.texto}</text>}</g>)}
        <line className="limite-raya" x1={izq} x2={ancho - der} y1={y(v.tope)} y2={y(v.tope)} />
        <text className="fuerte" x={izq + 6} y={y(v.tope) - 6}>Los agentes paran en {pct(v.tope)}</text>
        {fin && <><line className="pronostico" x1={x(ultimo[0])} y1={y(ultimo[1])} x2={x(fin[0])} y2={y(fin[1])} />
          <circle className="hueco" cx={x(fin[0])} cy={y(fin[1])} r="4" /></>}
        {p.length > 1 && <polyline className="linea" points={p.map((q) => `${x(q[0]).toFixed(1)},${y(q[1]).toFixed(1)}`).join(' ')} />}
        {ultimo && <circle className="punto" cx={x(ultimo[0])} cy={y(ultimo[1])} r="5" />}
        {sel && <><line className="mira" x1={x(sel[0])} x2={x(sel[0])} y1={arr} y2={alto - aba} /><circle className="punto" cx={x(sel[0])} cy={y(sel[1])} r="5" /></>}
      </svg>}
      {sel && <Globo x={x(sel[0])} ancho={ancho}><b>{pct(sel[1])}</b><br />{momento(sel[0])}</Globo>}
    </div>
  )
}

/** De un vistazo: lo usado, lo que queda para los agentes y tu reserva. La leyenda va aparte para que nada se encime. */
const Tramos = ({ v, reserva }) => (
  <>
    <div className="barra gruesa" aria-hidden="true"><i style={{ width: `${Math.min(100, v.usado)}%` }} /><i className="reserva" style={{ width: `${100 - v.tope}%` }} /></div>
    <p className="leyenda"><span><i className="l-usado" />Usado: {pct(v.usado)}</span><span><i className="l-libre" />Para los agentes: {pct(Math.max(0, v.tope - v.usado))}</span><span><i className="l-reserva" />{reserva}: {pct(100 - v.tope)}</span></p>
  </>
)

const Tabla = ({ titulo, cabezas, filas }) => (
  <details><summary>{titulo}</summary><div className="tabla"><table><thead><tr>{cabezas.map((c) => <th key={c}>{c}</th>)}</tr></thead>
    <tbody>{filas.map((f, i) => <tr key={i}>{f.map((c, k) => k ? <td key={k}>{c}</td> : <th key={k} scope="row">{c}</th>)}</tr>)}</tbody></table></div></details>
)

/** Medianoches de la ventana, con el nombre del día a la mitad de cada uno. */
function dias(inicia, reinicia) {
  const cortes = []
  for (let corte = Math.ceil(inicia / 1800) * 1800; corte < reinicia; corte += 1800) if (hora(corte) === '00:00') cortes.push(corte)
  const bordes = [inicia, ...cortes, reinicia]
  return bordes.slice(0, -1).map((desde, i) => ({ desde, raya: i > 0, en: (desde + bordes[i + 1]) / 2,
    texto: bordes[i + 1] - desde > 43200 ? enZona(desde + 60, { weekday: 'short' }) : '' }))
}
function horas(inicia, reinicia) {
  const r = []
  for (let desde = Math.ceil(inicia / 3600) * 3600; desde <= reinicia; desde += 3600) if (desde - inicia > 600 && reinicia - desde > 600) r.push({ desde, texto: hora(desde) })
  return r
}
const resumidos = (p) => p.filter((_, i) => i % Math.ceil(p.length / 24) === 0 || i === p.length - 1)

function Semana({ s }) {
  if (!s) return <Vacio icono="uso" titulo="Sin lectura de la semana">Aparece cuando el vigilante lea tu uso.</Vacio>
  const f = s.pronostico
  return (
    <>
      {!f || f.pronto ? <><p className="cifra">{pct(s.usado)} <span>usado</span></p><p className="tenue">La semana apenas empieza: el pronóstico sale después de medio día.</p></> : <>
        <p className="cifra">{f.se_acaba ? 'Se acaba antes' : <>Te va a sobrar {pct(Math.round(f.sobra))}</>}</p>
        <p>{f.se_acaba ? `A este ritmo llegas a 100 % ${fecha(f.se_acaba)}, antes del reinicio.` : `A este ritmo terminas la semana en ${pct(Math.round(f.al_final))}.`} {f.sobra > 0 && (f.al_final < s.tope
          ? `De lo que sobra, ${numero(Math.round(s.tope - f.al_final))} puntos son para los agentes y el resto es tu reserva.` : 'Todo eso es tu reserva: los agentes ya no trabajarían.')}</p>
        <p className="tenue">Vas a {numero(f.por_dia)} puntos por día. Si gastaras parejo, hoy irías en {pct(Math.round(f.parejo))} y vas en {pct(s.usado)}. Es una estimación con tu promedio de la semana.</p></>}
      <Tramos v={s} reserva="Reserva para ti" />
      <Linea v={s} marcas={dias(s.inicia, s.reinicia)} momento={fecha} etiqueta={`Uso de la semana: ${pct(s.usado)}. Los agentes paran en ${pct(s.tope)}.`} />
      {f && !f.pronto && <p className="leyenda"><span><i className="l-uso" />Usado</span><span><i className="l-pronostico" />Al ritmo actual</span></p>}
      <p className="tenue">Se reinicia {fecha(s.reinicia)}.</p>
      {s.puntos.length < 3 && <p className="tenue">La línea se va dibujando con cada lectura. Lo anterior a la primera no se conoce.</p>}
      <Tabla titulo="Ver en tabla" cabezas={['Momento', 'Usado']} filas={[...resumidos(s.puntos).map((p) => [fecha(p[0]), pct(p[1])]), ['Tope de los agentes', pct(s.tope)],
        ...(f && !f.pronto ? [['Al final, a este ritmo', f.se_acaba ? '100 %' : pct(f.al_final)]] : [])]} />
    </>
  )
}

function Cinco({ s, ahora }) {
  if (!s) return <Vacio icono="reloj" titulo="Sin ventana abierta">Empieza con tu próximo mensaje a Claude o la próxima tarea.</Vacio>
  return (
    <>
      <p className="cifra">{pct(s.usado)} <span>usado</span></p>
      <p>Se reinicia a las {hora(s.reinicia)}, en {duracion(s.reinicia - ahora)}.</p>
      <Tramos v={s} reserva="Donde ya no trabajan" />
      <Linea v={s} marcas={horas(s.inicia, s.reinicia)} momento={hora} etiqueta={`Ventana de 5 horas: ${pct(s.usado)}. Los agentes paran en ${pct(s.tope)}.`} />
      <Tabla titulo="Ver en tabla" cabezas={['Hora', 'Usado']} filas={[...resumidos(s.puntos).map((p) => [hora(p[0]), pct(p[1])]), ['Tope de los agentes', pct(s.tope)]]} />
    </>
  )
}

const series = () => [['tu', 'Tú'], ['agentes', 'Con agentes trabajando'], ['sin_dato', 'Sin lecturas: no se sabe']]

function PorDia({ lista, desde }) {
  const [ref, ancho] = useAncho()
  const [i, setI] = useState(null)
  const total = (d) => d.tu + d.agentes + d.sin_dato
  const hay = lista.some((d) => total(d) > 0)
  if (!hay) return <Vacio icono="uso" titulo="Todavía no hay historial">{desde ? `Se guarda desde ${fecha(desde)}. Aquí aparece en cuanto se mueva tu uso.` : 'Empieza a llenarse con la primera lectura del vigilante.'}</Vacio>
  const alto = 200, izq = 32, arr = 12, aba = 26
  const mayor = Math.max(...lista.map(total))
  const paso = [1, 2, 5, 10, 20, 25, 50].find((n) => mayor / n <= 4) || 50
  const tope = Math.ceil(mayor / paso) * paso
  const banda = (ancho - izq) / lista.length, grueso = Math.min(24, banda - 6)
  const y = (n) => arr + (1 - n / tope) * (alto - arr - aba)
  const usadas = series().filter(([k]) => lista.some((d) => d[k] > 0))
  const sel = i !== null && lista[i]
  return (
    <>
      <p className="leyenda">{usadas.map(([k, n]) => <span key={k}><i className={`s-${k}`} />{n}</span>)}</p>
      <div className="grafica" ref={ref} onPointerLeave={() => setI(null)}>
        {ancho > 0 && <svg width={ancho} height={alto} role="img" aria-label="Puntos de la semana gastados por día">
          {Array.from({ length: Math.round(tope / paso) + 1 }, (_, k) => k * paso).map((n) => <g key={n}>
            <line className="reja" x1={izq} x2={ancho} y1={y(n)} y2={y(n)} /><text x={izq - 8} y={y(n) + 4} textAnchor="end">{n}</text></g>)}
          {lista.map((d, k) => {
            const x = izq + banda * k + (banda - grueso) / 2
            const partes = series().map(([s]) => [s, d[s]]).filter(([, n]) => n > 0)
            let base = 0
            return (
              <g key={d.dia} onPointerEnter={() => setI(k)} onPointerDown={() => setI(k)}>
                <rect className={i === k ? 'banda activa' : 'banda'} x={izq + banda * k} y={arr} width={banda} height={alto - arr - aba} />
                {partes.map(([s, n], q) => {
                  const y0 = y(base), y1 = y(base += n), alta = Math.max(1, y0 - y1 - (q ? 2 : 0)), r = q === partes.length - 1 ? Math.min(4, alta) : 0
                  return <path key={s} className={`s-${s}`} d={`M${x} ${y1 + alta}V${y1 + r}q0 ${-r} ${r} ${-r}h${grueso - 2 * r}q${r} 0 ${r} ${r}V${y1 + alta}z`} />
                })}
                {(lista.length - 1 - k) % (banda < 34 ? 2 : 1) === 0 && <text x={izq + banda * (k + .5)} y={alto - 8} textAnchor="middle">{deDia(d.dia, { day: 'numeric' })}</text>}
              </g>)
          })}
        </svg>}
        {sel && <Globo x={izq + banda * (i + .5)} ancho={ancho}><b>{deDia(sel.dia, { weekday: 'long', day: 'numeric', month: 'short' })}</b>
          {sel.lecturas ? usadas.map(([k, n]) => <span key={k} className="renglon-globo"><i className={`s-${k}`} />{n}: {numero(sel[k])}</span>) : <><br />Sin lecturas</>}</Globo>}
      </div>
      <p className="tenue">Puntos de tu semana gastados cada día. Mientras trabaja un agente, lo que tú uses también cae en su parte: Claude da un solo número.{desde && ` Historial desde ${fecha(desde)}.`}</p>
      <Tabla titulo="Ver en tabla" cabezas={['Día', ...usadas.map(([, n]) => n)]} filas={lista.filter((d) => d.lecturas).map((d) => [deDia(d.dia, { weekday: 'short', day: 'numeric', month: 'short' }), ...usadas.map(([k]) => numero(d[k]))])} />
    </>
  )
}

function Agentes({ lista }) {
  if (!lista.length) return <Vacio icono="espacios" titulo="Todavía no hay tareas terminadas">Aquí verás qué agente te sirve más y cuánto gasta.</Vacio>
  const con = lista.filter((a) => a.sirve !== null)
  return (
    <>
      {con.length ? <ul className="renglones">{con.map((a) => (
        <li key={a.agente} className={`renglon ${colorAgente(a.agente)}`}><Cara id={a.agente} /><div className="cuerpo">
          <div className="fila"><b>{a.nombre}</b><b>{a.sirve} %</b></div>
          <div className="barra suya" aria-hidden="true"><i style={{ width: `${a.sirve}%` }} /></div>
          <p className="tenue">{a.respuestas} {a.respuestas === 1 ? 'respuesta' : 'respuestas'}{a.respuestas < 3 && ', aún son pocas'} · gastó {plural(a.puntos, 'punto', 'puntos')}</p></div>
        </li>))}</ul> : <p>Todavía no hay respuestas tuyas. Se llena cuando contestas «¿Te sirvió?» o usas y descartas tarjetas.</p>}
      {con.length > 0 && <p className="tenue">100 % es que todo te sirvió. Cuenta tus respuestas y las tarjetas que usas o descartas.</p>}
      <Tabla titulo="Ver en tabla cuánto gasta cada uno" cabezas={['Agente', 'Terminadas', 'Fallaron', 'Puntos', 'Minutos']} filas={lista.map((a) => [a.nombre, a.terminadas, a.fallidas, numero(a.puntos), numero(a.minutos)])} />
      <p className="tenue">Últimos 90 días. Los puntos son aproximados e incluyen lo que tú usaste al mismo tiempo.</p>
    </>
  )
}

export default function Uso({ r, recargar }) {
  const [g, setG] = useState(null)
  const { error, correr } = useAccion()
  const traer = () => correr(async () => setG(await api('GET', '/graficas')))
  useEffect(() => {
    traer()
    const reloj = setInterval(() => { if (!document.hidden) traer() }, 60000)
    return () => clearInterval(reloj)
  }, [])
  return (
    <>
      <Cabeza sobre="Consumo del plan" titulo="Uso">Lo que llevas, lo que queda y hasta dónde pueden llegar los agentes.</Cabeza>
      {error && <Aviso tipo="error" titulo={g ? 'Los datos pueden estar viejos' : 'No se pudo cargar'} accion={<button onClick={traer}>Reintentar</button>}>{error}</Aviso>}
      {!g && !error && <Cargando />}
      {g && <div className="graficas">
        <Bloque titulo="Tu semana"><Semana s={g.semana} /></Bloque>
        <Bloque titulo="Ventana de 5 horas"><Cinco s={g.cinco_horas} ahora={g.ahora} /></Bloque>
        {r && <Bloque titulo="Créditos de la API"><AjustesCreditos r={r} recargar={recargar} /></Bloque>}
        <Bloque titulo="Quién lo gastó"><PorDia lista={g.dias} desde={g.desde} /></Bloque>
        <Bloque titulo="Qué agente te sirve más"><Agentes lista={g.agentes} /></Bloque>
      </div>}
    </>
  )
}
