"""El idioma y el service worker en un navegador de verdad. Se salta si no hay Playwright con Chromium."""
import json
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

SERVIDOR = Path(__file__).resolve().parent.parent
ORIGEN = "http://panel.prueba"


def leer(ruta):
    return (SERVIDOR / ruta).read_text("utf-8")


# Lo mínimo para cargar los módulos sin compilar: los catálogos como módulos y un React que no se usa aquí.
ARCHIVOS = {
    "/": ("text/html", "<!doctype html><html lang=es><title>x</title>"),
    "/panel/src/idioma.js": ("text/javascript", leer("panel/src/idioma.js").replace("'react'", "'/react.js'")),
    "/panel/src/api.js": ("text/javascript", leer("panel/src/api.js")),
    # La parte de util.jsx que no dibuja nada: el resto necesita compilarse.
    "/util.js": ("text/javascript", "import { local, t } from '/panel/src/idioma.js'\nlet zona"
                 + leer("panel/src/util.jsx").split("\nlet zona", 1)[1].split("/* Agentes", 1)[0]),
    "/react.js": ("text/javascript", "export const useSyncExternalStore = (escuchar, leer) => leer()"),
    **{f"/textos/{i}.json": ("text/javascript", f"export default {leer(f'textos/{i}.json')}") for i in ("es", "en")},
}
AMBOS = ("export const DISPONIBLES = ['es']", "export const DISPONIBLES = ['es', 'en']")
# Un service worker de mentira: guarda lo que se registra y lo que se muestra.
TRABAJADOR = """async ({ codigo, aviso, accion, respuesta }) => {
  const oyentes = {}, avisos = []
  let espera
  const self = { addEventListener: (n, f) => { oyentes[n] = f }, location: { origin: 'http://panel.prueba' },
    registration: { showNotification: async (titulo, o) => { avisos.push({ titulo, ...o }) } }, clients: {} }
  const fetch = async (ruta) => {
    if (respuesta === 'sin red') throw new TypeError('x')
    return ruta.endsWith('/sesion') ? { json: async () => ({ dentro: true, csrf: 'c' }) }
      : { ok: respuesta === 'bien', status: respuesta === 'bien' ? 200 : 409, json: async () => ({ detail: 'Hay un STOP puesto.' }) }
  }
  new Function('self', 'fetch', codigo)(self, fetch)
  oyentes.push({ data: { json: () => aviso }, waitUntil: (p) => { espera = p } })
  await espera
  oyentes.notificationclick({ action: accion, notification: { data: avisos[0].data, close() {} }, waitUntil: (p) => { espera = p } })
  await espera
  return avisos.map((a) => [a.titulo, a.body, a.lang, (a.actions || []).map((x) => x.title)])
}"""


@unittest.skipUnless(sync_playwright, "no hay Playwright")
class Navegador(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        try:
            cls.chromium = cls.pw.chromium.launch()
        except Exception as e:      # noqa: BLE001 - sin navegador instalado no hay nada que probar
            raise unittest.SkipTest(f"no abrió Chromium: {str(e)[:200]}")
        cls.addClassCleanup(cls.chromium.close)

    def abrir(self, locale, ambos=True, antes=None):
        contexto = self.chromium.new_context(locale=locale)
        self.addCleanup(contexto.close)

        def servir(ruta):
            tipo, cuerpo = ARCHIVOS.get(ruta.request.url.removeprefix(ORIGEN), (None, None))
            if tipo is None:
                return ruta.fulfill(status=404, body="")
            if ambos and ruta.request.url.endswith("/idioma.js"):
                cuerpo = cuerpo.replace(*AMBOS)
            return ruta.fulfill(status=200, content_type=tipo, body=cuerpo)
        contexto.route("**/*", servir)
        if antes:
            contexto.add_init_script(antes)
        p = contexto.new_page()
        p.goto(ORIGEN + "/")
        return p

    @staticmethod
    def idioma(p, codigo):
        return p.evaluate("async (codigo) => { const i = await import('/panel/src/idioma.js');"
                          " return new Function('i', 'return ' + codigo)(i) }", codigo)

    def test_primera_vez(self):
        for locale, ambos, espera in (("es-MX", True, "es"), ("en-GB", True, "en"), ("fr-FR", True, "en"), ("en-US", False, "es")):
            p = self.abrir(locale, ambos)
            self.assertEqual(self.idioma(p, "[i.leerIdioma(), document.documentElement.lang]"), [espera, espera], (locale, ambos))

    def test_cambiar_y_recordar(self):
        p = self.abrir("es-MX")
        self.assertEqual(self.idioma(p, "[i.t('comun.cancelar'), i.ponerIdioma('en'), i.t('comun.cancelar'), i.local(), document.documentElement.lang]"),
                         ["Cancelar", None, "Cancel", "en-US", "en"])
        p.reload()
        self.assertEqual(self.idioma(p, "[i.leerIdioma(), i.ponerIdioma('fr'), i.leerIdioma()]"), ["en", None, "en"])

    def test_almacenamiento_bloqueado(self):
        p = self.abrir("en-US", antes="Object.defineProperty(window, 'localStorage', { get() { throw new Error('bloqueado') } })")
        self.assertEqual(self.idioma(p, "[i.leerIdioma(), i.ponerIdioma('es'), i.leerIdioma()]"), ["en", None, "es"])

    def test_frases_del_servidor(self):
        p = self.abrir("en-US")
        falta = {"clave": "servidor.evento.falta", "datos": {"campo": {"clave": "servidor.campo.objetivo", "datos": {}}}}
        self.assertEqual(self.idioma(p, "[i.delServidor('Algo', null), i.delServidor('Algo', { clave: 'no.existe' }), i.t('no.existe'),"
                                        " i.delServidor('Pausada a mano', { clave: 'servidor.pausada_a_mano', datos: {} })]"),
                         ["Algo", "Algo", "no.existe", json.loads(leer("textos/en.json"))["servidor.pausada_a_mano"]])
        self.assertNotIn("[object", self.idioma(p, f"i.t('servidor.no_arranca', {{ motivo: {json.dumps(falta)} }})"))

    def test_error_de_la_api(self):
        p = self.abrir("en-US")
        self.assertEqual(p.evaluate("""async () => { const { api } = await import('/panel/src/api.js');
          return api('GET', '/nada').catch((e) => [e.message, e.codigo]) }"""), ["The server returned an error (404).", 404])

    def test_fechas_numeros_y_duraciones(self):
        codigo = """async () => { const { t, local } = await import('/panel/src/idioma.js'); const u = await import('/util.js'); const ya = Date.now() / 1000;
          return [...[5, 125, 3700, 90061].map(u.duracion), u.numero(12345.67), u.fecha(1767225600), u.dia(1767225600), u.fecha(0),
            ...[10, 125, 7300].map((s) => u.hace(ya - s))].map((x) => x.replaceAll('\\u202f', ' ')) }"""
        # La forma exacta de la fecha cambia con la versión del navegador: se compara con la que él da para ese idioma.
        fecha = """(idioma) => new Intl.DateTimeFormat(idioma, { timeZone: 'America/Mexico_City', weekday: 'short', day: 'numeric', month: 'short',
          hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(1767225600 * 1000).replaceAll('\\u202f', ' ')"""
        es, en = self.abrir("es-MX"), self.abrir("en-US")
        self.assertEqual(es.evaluate(codigo), ["5 s", "2 min", "1 h 1 min", "1 d 1 h", "12,345.7", es.evaluate(fecha, "es-MX"), "31 dic", "—",
                                               "ahora", "hace 2 min", "hace 2 h"])
        self.assertEqual(en.evaluate(codigo)[4:8], ["12,345.7", en.evaluate(fecha, "en-US"), "Dec 31", "—"])

    def decidir(self, aviso, respuesta, accion="aprobar"):
        return self.abrir("es-MX").evaluate(TRABAJADOR, {"codigo": leer("panel/public/sw.js"), "aviso": aviso, "accion": accion,
                                                         "respuesta": respuesta})

    def test_aviso_sin_frases_en_espanol(self):
        aviso = {"titulo": "Corrida 7 por aprobar", "texto": "No empieza.", "ruta": "corrida/7", "decidir": 7}
        self.assertEqual(self.decidir(aviso, "bien"), [["Corrida 7 por aprobar", "No empieza.", "es", ["Aprobar", "Rechazar"]],
                                                      ["Aprobaste la corrida 7", "Empieza sola cuando le toque y haya uso.", "es", []]])
        self.assertEqual(self.decidir(aviso, "mal")[1][:2], ["No se pudo aprobar la corrida 7", "Hay un STOP puesto. Tócalo para abrirla."])

    def test_aviso_en_ingles(self):
        en = {k.removeprefix("aviso.decidir."): v.replace("{corrida}", "7") for k, v in json.loads(leer("textos/en.json")).items()
              if k.startswith("aviso.decidir.")}
        aviso = {"titulo": "Run 7", "texto": "x", "ruta": "corrida/7", "decidir": 7, "idioma": "en", "frases": en}
        self.assertEqual(self.decidir(aviso, "bien", "rechazar"), [["Run 7", "x", "en", [en["aprobar"], en["rechazar"]]],
                                                                  [en["rechazada"], en["rechazada_texto"], "en", []]])
        self.assertEqual(self.decidir(aviso, "mal")[1][:2], [en["no_aprobada"], f"{en['no_se_pudo']} {en['abrela']}"])
        self.assertEqual(self.decidir(aviso, "sin red")[1][1], f"{en['sin_conexion']} {en['abrela']}")


if __name__ == "__main__":
    unittest.main()
