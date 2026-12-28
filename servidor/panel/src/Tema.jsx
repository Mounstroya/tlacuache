import { useSyncExternalStore } from 'react'
import Icono from './Iconos.jsx'

const NOMBRES = { '': 'como el sistema', claro: 'claro', oscuro: 'oscuro' }
const SIGUIENTE = { '': 'claro', claro: 'oscuro', oscuro: '' }
const sistema = matchMedia('(prefers-color-scheme: dark)')
const oyentes = new Set()
let tema = ''
try { tema = localStorage.getItem('tema') || '' } catch { /* sin almacenamiento */ }
if (!(tema in NOMBRES)) tema = ''

function pintar() {
  if (tema) document.documentElement.dataset.tema = tema; else delete document.documentElement.dataset.tema
  const oscuro = tema ? tema === 'oscuro' : sistema.matches
  document.querySelector('meta[name=theme-color]')?.setAttribute('content', oscuro ? '#1a2927' : '#ffffff')
}
sistema.addEventListener('change', pintar)
pintar()

export function ponerTema(t) {
  tema = t; pintar()
  try { localStorage.setItem('tema', t) } catch { /* sin almacenamiento */ }
  oyentes.forEach((f) => f())
}
const useTema = () => useSyncExternalStore((f) => { oyentes.add(f); return () => oyentes.delete(f) }, () => tema)

export function BotonTema() {
  const t = useTema()
  return <button className="cuadro" onClick={() => ponerTema(SIGUIENTE[t])} title={`Tema: ${NOMBRES[t]}`}
    aria-label={`Tema: ${NOMBRES[t]}. Cambiar a ${NOMBRES[SIGUIENTE[t]]}`}><Icono n={t || 'sistema'} /></button>
}

export function ElegirTema() {
  const t = useTema()
  return <label>Tema<select value={t} onChange={(e) => ponerTema(e.target.value)}>
    <option value="">Como el sistema</option><option value="claro">Claro</option><option value="oscuro">Oscuro</option></select></label>
}
