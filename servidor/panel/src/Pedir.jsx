import { useState } from 'react'
import { api } from './api.js'
import { ir } from './App.jsx'
import { Error_, useAccion } from './util.jsx'

/** Escribes lo que necesitas y dice qué entendió. Son reglas del servidor, no una IA: no gasta uso. */
export default function Pedir({ recargar, automatico }) {
  const [texto, setTexto] = useState('')
  const [x, setX] = useState(null)
  const { ocupado, error, correr } = useAccion()
  const entender = (mas = {}) => correr(async () => setX(await api('POST', '/pedir/entender', { texto, ...mas })))
  const listo = x && !x.falta
  return (
    <section>
      <form className="pedir" onSubmit={(e) => {
        e.preventDefault()
        if (!listo) return entender()
        correr(async () => {
          const { corrida_id } = await api('POST', '/pedir', { texto, tipo: x.tipo, repo: x.repo })
          await recargar(); ir(`corrida/${corrida_id}`)
        })
      }}>
        <label>¿Qué necesitas?
          <textarea rows="2" required maxLength="2000" value={texto} onChange={(e) => { setTexto(e.target.value); setX(null) }}
            placeholder="Escribe o dicta. Por ejemplo: revisa por qué la tienda tarda en abrir." /></label>
        {x && <div className="entendido">
          <p>{x.falta === 'tipo' ? 'No supe qué tipo de trabajo es. Elígelo:' : x.falta === 'repo' ? 'Falta saber en qué repo:' : 'Esto entendí. Cámbialo si no es así:'}</p>
          <div className="fila horas">
            <label>Trabajo<select value={x.tipo || ''} onChange={(e) => entender({ tipo: e.target.value, ...(x.repo && { repo: x.repo }) })}>
              {!x.tipo && <option value="" disabled>Elige…</option>}{x.tipos.map((t) => <option key={t.id} value={t.id}>{t.nombre}</option>)}</select></label>
            {x.usa_repo && <label>Repo<select value={x.repo || ''} onChange={(e) => entender({ tipo: x.tipo, repo: e.target.value })}>
              {!x.repo && <option value="" disabled>Elige…</option>}{x.repos.map((r) => <option key={r}>{r}</option>)}</select></label>}
          </div>
          {x.usa_repo && !x.repos.length && <p className="error">No hay repos permitidos. Agrega uno en Ajustes.</p>}
          {listo && <p className="tenue">Trabajan: {x.agentes.join(' y ')}.</p>}
        </div>}
        <Error_ texto={error} />
        <div className="fila"><button className={listo ? 'principal' : ''} disabled={ocupado || !texto.trim() || (x && !listo)}>{!listo ? 'Continuar' : automatico ? 'Pedir' : 'Preparar propuesta'}</button>
          <span className="tenue">{listo ? automatico ? 'Empieza sola: el modo Automático está encendido.' : 'Todavía no empieza: la revisas y la apruebas.' : <>O <a href="#/nueva">elige todo a mano</a>.</>}</span></div>
      </form>
    </section>
  )
}
