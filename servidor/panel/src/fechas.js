/* El idioma de las fechas que cada pantalla arma a su modo. Se escribe solo aquí. */
const idioma = () => 'es-MX'

export const formato = (opciones) => new Intl.DateTimeFormat(idioma(), opciones)
