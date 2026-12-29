import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { ir } from './App.jsx'
import Icono from './Iconos.jsx'
import { Aviso, Cabeza, Cara, Cargando, Error_, Estado, fecha, recortar, useAccion } from './util.jsx'

/** Escala a 100 conservando la proporción; lo que falta por redondeo va a los de mayor residuo. */
export function ajustar(partes) {
  const suma = partes.reduce((s, p) => s + p, 0) || 1
  const exactas = partes.map((p) => Math.max(1, (p * 100) / suma))
  const r = exactas.map(Math.floor)
  const orden = exactas.map((e, i) => [e - r[i], i]).sort((a, b) => b[0] - a[0])
  let falta = 100 - r.reduce((s, p) => s + p, 0)
  for (let i = 0; falta > 0; i++, falta--) r[orden[i % orden.length][1]]++
  while (falta++ < 0) r[r.indexOf(Math.max(...r))]--
  return r
}

const pasos = () => ['¿Qué quieres lograr?', '¿Quién trabaja?', 'Límites y horario']

export default function Nueva({ recargar, automatico }) {
  const [cat, setCat] = useState(null)
  const [previas, setPrevias] = useState([])
  const [f, setF] = useState(null)
  const carga = useAccion()
  const envio = useAccion()
  const [paso, setPaso] = useState(0)
  const titulo = useRef(null)
  const mover = (n) => { setPaso(n); envio.setError(''); requestAnimationFrame(() => { window.scrollTo(0, 0); titulo.current?.focus({ preventScroll: true }) }) }

  const cargar = () => carga.correr(async () => {
    const [c, p] = await Promise.all([api('GET', '/catalogo'), api('GET', '/corridas?limite=5')])
    c.agentes = c.agentes.filter((a) => a.activo); c.perfiles = c.perfiles.filter((x) => x.activo); c.repos = c.repos.filter((x) => x.activo)
    setCat(c); setPrevias(p)
    const primero = c.perfiles[0]
    setF({ objetivo: '', perfil: primero?.id, agentes: primero ? reparto(c, primero) : {}, reserva: c.limites.reserva_semanal,
      conHorario: !!c.horario, desde: c.horario?.desde || '22:00', hasta: c.horario?.hasta || '07:00', comunicacion: true })
  })
  useEffect(() => { cargar() }, [])

  if (carga.error) return <Aviso tipo="error" titulo="No se pudo preparar la corrida" accion={<button onClick={cargar}>Reintentar</button>}>{carga.error}</Aviso>
  if (!f) return <Cargando />
  if (!cat.perfiles.length) return <Aviso tipo="alerta" titulo="No hay perfiles activos">Activa o crea uno con el MCP administrador.</Aviso>

  const elegidos = cat.agentes.filter((a) => f.agentes[a.id])
  const suma = elegidos.reduce((s, a) => s + (Number(f.agentes[a.id].porcentaje) || 0), 0)
  const cambiar = (id, campos) => setF({ ...f, agentes: { ...f.agentes, [id]: { ...f.agentes[id], ...campos } } })
  const alternar = (id) => {
    const a = { ...f.agentes }
    if (a[id]) delete a[id]; else a[id] = { porcentaje: 20, encargo: '', repo: '' }
    setF({ ...f, agentes: a })
  }
  const cuadrar = () => {
    const r = ajustar(elegidos.map((a) => Number(f.agentes[a.id].porcentaje) || 0))
    const a = { ...f.agentes }
    elegidos.forEach((x, i) => { a[x.id] = { ...a[x.id], porcentaje: r[i] } })
    setF({ ...f, agentes: a })
  }
  // El orden de trabajo es el del perfil; los agregados a mano van al final.
  const orden = Object.keys(f.agentes)
  const enviar = (e) => {
    e.preventDefault()
    if (paso < 2) return mover(paso + 1)
    envio.correr(async () => {
      const c = await api('POST', '/corridas', {
        objetivo: f.objetivo, perfil: f.perfil, reserva_semanal: Number(f.reserva), comunicacion: f.comunicacion,
        horario: f.conHorario ? { desde: f.desde, hasta: f.hasta } : null,
        agentes: orden.map((id) => ({ agente: id, porcentaje: Number(f.agentes[id].porcentaje), encargo: f.agentes[id].encargo, repo: f.agentes[id].repo || null })),
      })
      await recargar(); ir(`corrida/${c.id}`)
    })
  }

  const siguiente = <button className="principal" disabled={paso === 1 && suma !== 100}>Siguiente<Icono n="adelante" t={16} /></button>
  return (
    <>
      <Cabeza volver={['#/', 'Inicio']} sobre="Encargo nuevo" titulo="Nueva corrida" />
      {paso === 0 && previas.length > 0 && <details className="tarjeta formulario plegado"><summary>Repetir una anterior</summary>
        <ul className="renglones">{previas.map((c) => (
          <li key={c.id} className="renglon">
            <div className="cuerpo"><p className="titulo">{recortar(c.objetivo, 120)}</p><p className="tenue">{fecha(c.creada)} <Estado de={c.estado} rechazada={c.rechazada} /></p></div>
            <button type="button" className="chico" disabled={envio.ocupado} onClick={() => envio.correr(async () => {
              const n = await api('POST', `/corridas/${c.id}/repetir`); await recargar(); ir(`corrida/${n.id}`)
            })}>Repetir</button>
          </li>))}</ul></details>}
      <form className="tarjeta formulario" onSubmit={enviar}>
        <div className="pasos" aria-hidden="true">{pasos().map((p, i) => <i key={p} className={i <= paso ? 'hecho' : ''} />)}</div>
        <div className="cabeza-tarjeta"><h2 tabIndex="-1" ref={titulo}>{pasos()[paso]}</h2><span className="tenue">Paso {paso + 1} de 3</span></div>

        {paso === 0 && <>
          <label>Objetivo
            <textarea rows="4" required maxLength="4000" value={f.objetivo} onChange={(e) => setF({ ...f, objetivo: e.target.value })}
              placeholder="Por ejemplo: tres borradores de publicaciones sobre el punto de venta, sin precios." />
          </label>
          <fieldset><legend>Perfil</legend>
            <p className="tenue">{cat.como_se_ordena}</p>
            <div className="opciones">{cat.perfiles.map((p) => (
              <label key={p.id} className="opcion">
                <input type="radio" name="perfil" checked={f.perfil === p.id} onChange={() => setF({ ...f, perfil: p.id, agentes: reparto(cat, p) })} />
                <span><b>{p.nombre}</b><span>{p.descripcion}</span><span className="tenue">{p.explicacion}</span></span>
              </label>))}</div>
          </fieldset>
          <Error_ texto={envio.error} />
          <div className="fila fin">{siguiente}</div></>}

        {paso === 1 && <>
          <p className="tenue">Trabajan uno a la vez. El porcentaje reparte los tokens de la corrida: quien ya gastó su parte espera mientras otro tenga tareas.</p>
          {cat.agentes.map((a) => {
            const x = f.agentes[a.id]
            return (
              <div key={a.id} className="reparto">
                <div className="fila">
                  <label className="casilla"><input type="checkbox" checked={!!x} onChange={() => alternar(a.id)} /><Cara id={a.id} /><span><b>{a.nombre}</b><span className="tenue">{a.descripcion}</span></span></label>
                  {x && <span className="porcentaje"><input type="number" inputMode="numeric" min="1" max="100" required aria-label={`Porcentaje de ${a.nombre}`} value={x.porcentaje} onChange={(e) => cambiar(a.id, { porcentaje: e.target.value })} />%</span>}
                </div>
                {x && <details><summary>{x.encargo || x.repo ? 'Encargo particular, con cambios' : 'Darle un encargo particular'}</summary>
                  <label>Qué le toca<textarea rows="3" maxLength="8000" value={x.encargo} onChange={(e) => cambiar(a.id, { encargo: e.target.value })} /></label>
                  {cat.repos.length > 0 && <label>Repo<select value={x.repo} onChange={(e) => cambiar(a.id, { repo: e.target.value })}><option value="">Ninguno</option>{cat.repos.map((r) => <option key={r.nombre}>{r.nombre}</option>)}</select></label>}
                </details>}
              </div>)
          })}
          <div className="fila suma"><span className={suma === 100 ? 'bien' : 'error'} role="status">Suman {suma}%{suma !== 100 && '; deben sumar 100%'}</span>
            {suma !== 100 && elegidos.length > 0 && <button type="button" onClick={cuadrar}>Ajustar a 100%</button>}</div>
          <div className="fila"><button type="button" onClick={() => mover(0)}><Icono n="atras" t={16} />Atrás</button>{siguiente}</div></>}

        {paso === 2 && <>
          <label>Reserva semanal para ti
            <span className="porcentaje"><input type="number" inputMode="numeric" min={cat.limites.reserva_semanal} max="95" required value={f.reserva} onChange={(e) => setF({ ...f, reserva: e.target.value })} />%</span>
            <span className="tenue">Los agentes no tocan esta parte: paran cuando tu semana llega a {100 - (Number(f.reserva) || 0)}% usado. Sugerida: {cat.limites.reserva_semanal}%. Aquí puedes subirla; bajarla se hace en Ajustes.</span>
          </label>
          <fieldset><legend>Horario</legend>
            <label className="casilla"><input type="checkbox" checked={f.conHorario} onChange={(e) => setF({ ...f, conHorario: e.target.checked })} /><span>Trabajar solo en un horario</span></label>
            {f.conHorario && <div className="pareja">
              <label>Desde<input type="time" required value={f.desde} onChange={(e) => setF({ ...f, desde: e.target.value })} /></label>
              <label>Hasta<input type="time" required value={f.hasta} onChange={(e) => setF({ ...f, hasta: e.target.value })} /></label></div>}
          </fieldset>
          <label className="casilla"><input type="checkbox" checked={f.comunicacion} onChange={(e) => setF({ ...f, comunicacion: e.target.checked })} />
            <span>Que se comuniquen<span className="tenue">Leen los resultados y notas de los demás. Hasta {cat.limites.tope_notas} notas.</span></span></label>
          <Error_ texto={envio.error} />
          <p className="tenue">{automatico ? 'Empieza sola: el modo Automático está encendido.' : 'Todavía no arranca: en el siguiente paso la revisas y la apruebas.'}</p>
          <div className="fila"><button type="button" onClick={() => mover(1)}><Icono n="atras" t={16} />Atrás</button>
            <button className="principal" disabled={envio.ocupado || suma !== 100}>{envio.ocupado ? 'Guardando…' : automatico ? 'Crear corrida' : 'Guardar propuesta'}</button></div></>}
      </form>
    </>
  )
}

function reparto(cat, perfil) {
  const activos = perfil.agentes.filter((p) => cat.agentes.some((a) => a.id === p.agente))
  return Object.fromEntries(activos.map((p) => [p.agente, { porcentaje: p.porcentaje, encargo: '', repo: '' }]))
}
