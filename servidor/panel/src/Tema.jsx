import { useSyncExternalStore } from 'react'
import Icono from './Iconos.jsx'

const nombresDeTema = () => ({ '': 'como el sistema', claro: 'claro', oscuro: 'oscuro' })
const SIGUIENTE = { '': 'claro', claro: 'oscuro', oscuro: '' }
const sistema = matchMedia('(prefers-color-scheme: dark)')
const oyentes = new Set()
let tema = ''
try { tema = localStorage.getItem('tema') || '' } catch { /* sin almacenamiento */ }
if (!(tema in SIGUIENTE)) tema = ''

function pintar() {
  if (tema) document.documentElement.dataset.tema = tema; else delete document.documentElement.dataset.tema
  const oscuro = tema ? tema === 'oscuro' : sistema.matches
  document.querySelector('meta[name=theme-color]')?.setAttribute('content', oscuro ? '#1a2927' : '#ffffff')
}
sistema.addEventListener('change', pintar)
pintar()

export function ponerTema(nuevo) {
  tema = nuevo; pintar()
  try { localStorage.setItem('tema', nuevo) } catch { /* sin almacenamiento */ }
  oyentes.forEach((f) => f())
}
const useTema = () => useSyncExternalStore((f) => { oyentes.add(f); return () => oyentes.delete(f) }, () => tema)

export function BotonTema() {
  const elegido = useTema(), nombres = nombresDeTema()
  return <button className="cuadro" onClick={() => ponerTema(SIGUIENTE[elegido])} title={`Tema: ${nombres[elegido]}`}
    aria-label={`Tema: ${nombres[elegido]}. Cambiar a ${nombres[SIGUIENTE[elegido]]}`}><Icono n={elegido || 'sistema'} /></button>
}

export function ElegirTema() {
  const elegido = useTema()
  return <label>Tema<select value={elegido} onChange={(e) => ponerTema(e.target.value)}>
    <option value="">Como el sistema</option><option value="claro">Claro</option><option value="oscuro">Oscuro</option></select></label>
}
