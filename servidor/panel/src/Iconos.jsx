const DIBUJOS = {
  inicio: 'M4 11.2 12 4.5l8 6.7M6.2 9.6v9.9h11.6V9.6M10 19.5v-5h4v5',
  espacios: 'M9 11.2a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4ZM3.2 19.2c.4-3.2 2.7-5 5.8-5s5.4 1.8 5.8 5M15.6 5.2a3 3 0 0 1 0 5.7M17.4 14.5c1.9.6 3.1 2.2 3.4 4.7',
  bandeja: 'M4 13.5 6.4 5.5h11.2L20 13.5v5H4v-5ZM4 13.5h4.6c.3 1.7 1.6 2.6 3.4 2.6s3.1-.9 3.4-2.6H20',
  uso: 'M4.6 17.5a8.6 8.6 0 1 1 14.8 0M12 14l3.6-4.6M12 15.2a1.2 1.2 0 1 0 0-2.4 1.2 1.2 0 0 0 0 2.4Z',
  historial: 'M4.6 9.2A8 8 0 1 1 4 12.6M4.2 4.8v4.6h4.6M12 8v4.4l3 1.8',
  ajustes: 'M4 7h9.5M17.5 7H20M4 12h2.5M10.5 12H20M4 17h7.5M15.5 17H20M15.5 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM8.5 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM13.5 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z',
  claro: 'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 2.8v2M12 19.2v2M2.8 12h2M19.2 12h2M5.5 5.5l1.4 1.4M17.1 17.1l1.4 1.4M18.5 5.5l-1.4 1.4M6.9 17.1l-1.4 1.4',
  oscuro: 'M19.8 14.2A8 8 0 0 1 9.8 4.2a8 8 0 1 0 10 10Z',
  sistema: 'M4 5h16v10.5H4zM9 19.5h6M12 15.5v4',
  mas: 'M12 5v14M5 12h14',
  adelante: 'M5 12h14M13 6l6 6-6 6',
  atras: 'M19 12H5M11 6l-6 6 6 6',
  listo: 'm5 12.5 4.5 4.5L19 7.5',
  problema: 'M12 4.2 3.6 18.8h16.8L12 4.2ZM12 10v4M12 16.4v.1',
  idea: 'M9.2 16.5c0-1.6-2.7-2.9-2.7-6.2a5.5 5.5 0 0 1 11 0c0 3.3-2.7 4.6-2.7 6.2H9.2ZM10 20h4',
  publicacion: 'M4.5 10v4h3l8 4V6l-8 4h-3ZM18.5 9.5a4 4 0 0 1 0 5',
  cambio: 'M7 8.5v7M7 8.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM7 19.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM17 8.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM17 8.5c0 4-3 4.5-10 5.5',
  resultado: 'M6 3.8h8l4 4v12.4H6zM13.6 4v4.2h4.2M9 12.5h6M9 16h4.5',
  reloj: 'M12 20.2a8.2 8.2 0 1 0 0-16.4 8.2 8.2 0 0 0 0 16.4ZM12 7.6V12l3 2',
  automatico: 'M13 3.5 5.5 13.5H11l-1 7 7.5-10H12l1-7Z',
  fila: 'M5 6.5h14M5 12h14M5 17.5h8',
  decidir: 'M12 20.2a8.2 8.2 0 1 0 0-16.4 8.2 8.2 0 0 0 0 16.4ZM9.6 9.6a2.4 2.4 0 1 1 3.5 2.2c-.8.4-1.1.9-1.1 1.7M12 16.2v.1',
  baja: 'm6 9.5 6 6 6-6',
}

/** Dibujos propios de trazo parejo; toman el color del texto. Siempre acompañan a una palabra o a un aria-label. */
export default function Icono({ n, t = 20 }) {
  return <svg className="icono" width={t} height={t} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {n === 'stop' ? <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none" /> : <path d={DIBUJOS[n]} />}</svg>
}
