import { useState } from 'react'
import { api } from './api.js'
import { ir } from './App.jsx'
import { Agente, Error_, idAgente, useAccion } from './util.jsx'

/** Escribes lo que necesitas y dice qué entendió. Son reglas del servidor, no una IA: no gasta uso. */
export default function Pedir({ recargar, automatico }) {
  const [texto, setTexto] = useState('')
  const [x, setX] = useState(null)
  const { ocupado, error, correr } = useAccion()
  const entender = (mas = {}) => correr(async () => setX(await api('POST', '/pedir/entender', { texto, ...mas })))
  const listo = x && !x.falta
  return (
    <section className="tarjeta en-pedir">
      <form className="pedir" onSubmit={(e) => {
        e.preventDefault()
        if (!listo) return entender()
        correr(async () => {
          const { corrida_id } = await api('POST', '/pedir', { texto, tipo: x.tipo, repo: x.repo })
          await recargar(); ir(`corrida/${corrida_id}`)
        })
      }}>
        <div className="cabeza-tarjeta"><h2><label htmlFor="que-necesitas">¿Qué necesitas?</label></h2></div>
        <textarea id="que-necesitas" rows="3" required maxLength="2000" value={texto} onChange={(e) => { setTexto(e.target.value); setX(null) }}
          placeholder="Escribe o dicta. Por ejemplo: revisa por qué la tienda tarda en abrir." />
        {x && <div className="entendido">
          <p><strong>{x.falta === 'tipo' ? 'No supe qué tipo de trabajo es. Elígelo:' : x.falta === 'repo' ? 'Falta saber en qué repo:' : 'Esto entendí. Cámbialo si no es así:'}</strong></p>
          <div className="pareja">
            <label>Trabajo<select value={x.tipo || ''} onChange={(e) => entender({ tipo: e.target.value, ...(x.repo && { repo: x.repo }) })}>
              {!x.tipo && <option value="" disabled>Elige…</option>}{x.tipos.map((tipo) => <option key={tipo.id} value={tipo.id}>{tipo.nombre}</option>)}</select></label>
            {x.usa_repo && <label>Repo<select value={x.repo || ''} onChange={(e) => entender({ tipo: x.tipo, repo: e.target.value })}>
              {!x.repo && <option value="" disabled>Elige…</option>}{x.repos.map((r) => <option key={r}>{r}</option>)}</select></label>}
          </div>
          {x.usa_repo && !x.repos.length && <p className="error">No hay repos permitidos. <a href="#/ajustes/repos">Agrega uno en Ajustes</a>.</p>}
          {listo && <div className="fila suelta"><span className="tenue">Trabajan:</span>{x.agentes.map((a) => <Agente key={a} id={idAgente(a)} />)}</div>}
        </div>}
        <Error_ texto={error} />
        <div className="fila suelta pie-pedir"><button className="principal" disabled={ocupado || !texto.trim() || (x && !listo)}>{!listo ? 'Continuar' : automatico ? 'Pedir' : 'Preparar propuesta'}</button>
          <a className="enlace" href="#/nueva">Elegir todo a mano</a></div>
        {listo && <p className="tenue">{automatico ? 'Empieza sola: el modo Automático está encendido.' : 'Todavía no empieza: la revisas y la apruebas.'}</p>}
      </form>
    </section>
  )
}
