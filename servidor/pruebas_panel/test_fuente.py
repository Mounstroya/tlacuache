"""Las pantallas del panel están listas para dos idiomas. Solo biblioteca estándar, sin Docker:

    python3 servidor/pruebas_panel/test_fuente.py

Falla si un archivo de CUBIERTOS usa t, tn, local o delServidor para otra cosa que llamar a la traducción, si escribe 'es-MX'
en lugar de usar fechas.js, o si guarda textos visibles al cargar: se quedarían en el idioma con que se abrió la página."""
import re
import unittest
from pathlib import Path

FUENTE = Path(__file__).resolve().parents[1] / "panel" / "src"
CUBIERTOS = ("App.jsx", "Inicio.jsx", "Corridas.jsx", "Semana.jsx", "Espacios.jsx", "Pedir.jsx", "Tema.jsx", "Nueva.jsx", "Uso.jsx",
             "Ajustes.jsx", "Avisos.jsx")
RESERVADOS = {"t", "tn", "local", "delServidor"}
# Constantes que solo guardan ids o colores. Si guardas algo que se lee en pantalla, no va aquí: ármalo en una función.
FIJAS = {"TONO_RAMA", "SIGUIENTE"}
LETRA = "[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]"
# Después de esto empieza una expresión: «/» abre una expresión regular y «<», una etiqueta.
ABREN = set("(,=:[!&|?{};>+") | {"", "return", "typeof", "case", "in", "of", "default"}


class Lector:
    """Recorre JavaScript con JSX. No es un compilador: separa el código de los textos y sabe qué se ejecuta al cargar el archivo.

    nombres: (posición, nombre, lo de antes). textos: (posición, texto, constante, si está dentro de una llamada), solo los que se
    crean al cargar; lo que está dentro de una función se arma después y no cuenta."""

    def __init__(self, fuente):
        self.f, self.i, self.nombres, self.textos = fuente, 0, [], []
        self.codigo("", False, "", False)

    def linea(self, posicion):
        return self.f.count("\n", 0, posicion) + 1

    def texto(self, inicio, texto, tarde, constante, llamada):
        if not tarde:
            self.textos.append((inicio, texto, constante, llamada))

    def codigo(self, fin, tarde, constante, llamada):
        """Hasta el signo que cierra, sin consumirlo. `tarde`: está dentro de una función."""
        previo, aqui = "", tarde
        while self.i < len(self.f):
            c = self.f[self.i]
            if c == fin:
                return
            if not fin and re.match(r"[A-Za-z_]", c) and (self.i == 0 or self.f[self.i - 1] == "\n"):   # otra instrucción
                m = re.compile(r"(?:export\s+)?(?:const|let|var)\s+(\w+|[\[{])").match(self.f, self.i)
                aqui, constante, previo = False, m[1] if m else "", ""
            if c.isspace():
                self.i += 1
            elif self.f.startswith("//", self.i):
                self.i = self.f.find("\n", self.i) if "\n" in self.f[self.i:] else len(self.f)
            elif self.f.startswith("/*", self.i):
                self.i = self.f.index("*/", self.i) + 2
            elif c in "'\"":
                inicio, dicho = self.i, self.cadena()
                if not (previo in ("{", ",") and re.match(r"\s*:", self.f[self.i:])) and not re.match(r"\s+in\b", self.f[self.i:]):
                    self.texto(inicio, dicho, aqui, constante, llamada)
                previo = "'"
            elif c == "`":
                self.plantilla(aqui, constante, llamada)
                previo = "'"
            elif c == "/" and previo in ABREN:
                self.regex()
                previo = "'"
            elif c == "<" and previo in ABREN and re.match(r"<[A-Za-z>]", self.f[self.i:]):
                self.etiqueta(aqui, constante, llamada)
                previo = ")"
            elif c in "([{":
                self.i += 1
                de_llamada = llamada or (c == "(" and (previo == ")" or bool(re.match(r"\w", previo))) and previo not in ABREN)
                self.codigo({"(": ")", "[": "]", "{": "}"}[c], aqui, constante, de_llamada)
                assert self.i < len(self.f), "quedó algo sin cerrar"
                self.i += 1
                previo = ")"
            elif re.match(r"[\w$]", c):
                m = re.compile(r"[\w$]+").match(self.f, self.i)
                self.nombres.append((self.i, m[0], previo))
                aqui = aqui or m[0] == "function"
                previo, self.i = m[0], m.end()
            elif self.f.startswith("=>", self.i):
                aqui, previo, self.i = True, ">", self.i + 2
            elif self.f.startswith("...", self.i):
                previo, self.i = "...", self.i + 3
            else:
                if c in ",;":
                    aqui = tarde
                previo, self.i = c, self.i + 1

    def cadena(self):
        c, inicio = self.f[self.i], self.i + 1
        self.i += 1
        while self.f[self.i] != c:
            self.i += 2 if self.f[self.i] == "\\" else 1
        self.i += 1
        return self.f[inicio:self.i - 1]

    def plantilla(self, tarde, constante, llamada):
        inicio, dicho = self.i, ""
        self.i += 1
        while self.f[self.i] != "`":
            if self.f.startswith("${", self.i):
                self.i += 2
                self.codigo("}", tarde, constante, llamada)
                dicho += "\0"
            else:
                dicho += self.f[self.i]
                self.i += self.f[self.i] == "\\"
            self.i += 1
        self.i += 1
        self.texto(inicio, dicho, tarde, constante, llamada)

    def regex(self):
        self.i += 1
        clase = False
        while self.f[self.i] != "/" or clase:
            clase = {"[": True, "]": False}.get(self.f[self.i], clase)
            self.i += 2 if self.f[self.i] == "\\" else 1
        self.i = re.compile(r"/\w*").match(self.f, self.i).end()

    def etiqueta(self, *donde):
        """<x ...>hijos</x>, <x /> o <>hijos</>."""
        self.i = re.compile(r"<[\w.]*").match(self.f, self.i).end()
        atributo = ""
        while self.f[self.i] != ">" and not self.f.startswith("/>", self.i):
            c = self.f[self.i]
            if c in "'\"":
                inicio, dicho = self.i, self.cadena()
                if atributo not in ("className", "id", "href", "type"):
                    self.texto(inicio, dicho, *donde)
            elif c == "{":
                self.llaves(donde)
            elif re.match(r"[\w-]", c):
                m = re.compile(r"[\w-]+").match(self.f, self.i)
                atributo, self.i = m[0], m.end()
            else:
                self.i += 1
        if self.f[self.i] == "/":
            self.i += 2
            return
        self.i += 1
        while not self.f.startswith("</", self.i):
            if self.f[self.i] == "<":
                self.etiqueta(*donde)
            elif self.f[self.i] == "{":
                self.llaves(donde)
            else:
                inicio = self.i
                while self.f[self.i] not in "<{":
                    self.i += 1
                self.texto(inicio, self.f[inicio:self.i].strip(), *donde)
        self.i = self.f.index(">", self.i) + 1

    def llaves(self, donde):
        self.i += 1
        self.codigo("}", *donde)
        self.i += 1


def nombres_ocupados(fuente):
    """Los nombres de la traducción solo se pueden llamar: t(…). Otra cosa es una variable que la taparía."""
    # El import de la traducción es la única manera de traerlos.
    fuente = re.sub(r"^import [^\n]* from '\./idioma\.js'", lambda m: " " * len(m[0]), fuente, flags=re.M)
    lector, r = Lector(fuente), []
    for posicion, nombre, previo in lector.nombres:
        sigue = fuente[posicion + len(nombre):].lstrip()
        propiedad = previo in (".", "?.") or (previo in ("", ",", "{") and sigue.startswith(":"))
        llamada = sigue.startswith("(") and previo != "function"
        if nombre in RESERVADOS and not propiedad and not llamada:
            r.append((lector.linea(posicion), nombre))
    return r


def textos_al_cargar(fuente):
    """En una constante, cualquier palabra: no se distingue «lunes» de un id. En lo demás, solo lo que parece una frase."""
    lector, r = Lector(re.sub(r"^import .*$", "", fuente, flags=re.M)), []
    for posicion, texto, constante, llamada in lector.textos:
        frase = (re.match(LETRA + "|[¿¡]", texto) and (re.search(r"[ÁÉÍÓÚÜÑáéíóúüñ¿¡…]", texto) or re.match(r"[A-Z][a-z]+(?:[\s.,:!?]|$)", texto)
                 or re.search(LETRA + r"{2,}[,.:]?\s+" + LETRA, texto)))
        if constante not in FIJAS and (frase or (constante and not llamada and re.search(LETRA, texto))):
            r.append((lector.linea(posicion), texto))
    return r


def leer(nombre):
    return (FUENTE / nombre).read_text("utf-8")


class Pantallas(unittest.TestCase):
    def test_los_nombres_de_la_traduccion_estan_libres(self):
        for nombre in CUBIERTOS:
            with self.subTest(nombre):
                self.assertEqual(nombres_ocupados(leer(nombre)), [])

    def test_el_idioma_de_las_fechas_esta_en_un_solo_lugar(self):
        for nombre in CUBIERTOS:
            with self.subTest(nombre):
                self.assertNotIn("es-MX", leer(nombre))
        self.assertLessEqual(leer("fechas.js").count("es-MX"), 1)

    def test_ningun_texto_se_guarda_al_cargar(self):
        for nombre in CUBIERTOS:
            with self.subTest(nombre):
                self.assertEqual(textos_al_cargar(leer(nombre)), [])


class LaPruebaSiFalla(unittest.TestCase):
    """Con un descuido a propósito, cada revisión lo encuentra."""

    def test_un_nombre_ocupado(self):
        for mal in ("const t = 1", "let a = 1, t = 2", "const f = (t) => 1", "const f = t => 1", "function f({ t, c }) {}", "function f(a, t) {}",
                    "const { a: t } = b", "const [t, setT] = useState()", "for (const t of l) {}", "for (let t = 0; ;) {}", "function t() {}",
                    "try { f() } catch (t) { g() }", "const M = ({ t = 3 }) => 1", "const M = ({ ...t }) => 1", "import { x as t } from './otro.js'",
                    "const a = <ul>{l.map((t) => <li key={1}>x</li>)}</ul>", "const a = `${l.map((t) => 1)}`", "l.push({ t, texto: 'x' })",
                    "function F() {\n  return <b>{l.find((t) => 1)}</b>\n}"):
            self.assertIn("t", [n for _, n in nombres_ocupados(mal)], mal)
        for nombre in RESERVADOS:
            self.assertEqual(nombres_ocupados(f"\nconst f = ({nombre}) => 1"), [(2, nombre)])

    def test_un_nombre_que_no_estorba(self):
        for bien in ("import { t, tn } from './idioma.js'\nconst f = () => t('a.b') + tn('a.c', 2)", "const I = () => <Icono n=\"mas\" t={18} />",
                     "const I = () => <p>t de tamaño, {t('a')}</p>", "f(m.t, m?.t, { t: 5 })", "// const t = 1\n/* let t */ f('const t = 1', /(t)/g)",
                     "const tarea = 1, total = 2"):
            self.assertEqual(nombres_ocupados(bien), [], bien)

    def test_un_texto_guardado_al_cargar(self):
        for mal, texto in (("const DIAS = ['lunes']", "lunes"), ("const N = { a: 'Nombre' }", "Nombre"), ("export const T = 'guardar'", "guardar"),
                           ("const F = [\n  ['Tareas', (p) => numero(p.tareas)],\n]", "Tareas"), ("const F = [[(n) => 'no cuenta', 'cuenta']]", "cuenta"),
                           ("const M = new Map([['si', 'te sirvió']])", "te sirvió"), ("const V = <p>Hola</p>", "Hola"), ("const P = `Van ${n}`", "Van \0"),
                           ("const f = () => 'a'\nconst G = ['Lun']", "Lun"), ("function f() { return 'a' }\nconst G = ['Lun']", "Lun"),
                           ("let x = null\nx = f('No se pudo guardar')", "No se pudo guardar"), ("const A = ok ? 'Sí' : 1", "Sí")):
            self.assertIn(texto, [x for _, x in textos_al_cargar(mal)], mal)

    def test_un_texto_que_si_se_arma_al_dibujar(self):
        for bien in ("const dias = () => ['lunes', 'martes']", "const n = () => ({ a: 'Nombre' })", "function F() {\n  const N = ['Lunes']\n  return <p>Hola</p>\n}",
                     "export const F = ({ a }) => (\n  <p title=\"Hola\">Adiós</p>\n)", "const SIGUIENTE = { claro: 'oscuro' }", "const m = matchMedia('(prefers-color-scheme: dark)')",
                     "const hay = 'Notification' in window", "addEventListener('message', () => { f('Hola a todos') })", "let x = ''"):
            self.assertEqual(textos_al_cargar(bien), [], bien)

    def test_lo_de_antes_en_las_pantallas_de_verdad(self):
        for nombre, bien, mal, revisa in (
                ("Uso.jsx", "r.push({ desde,", "r.push({ t,", nombres_ocupados), ("Corridas.jsx", "Marca = ({ tarea })", "Marca = ({ t })", nombres_ocupados),
                ("App.jsx", "const secciones = () => [", "const SECCIONES = [", textos_al_cargar),
                ("Tema.jsx", "const nombresDeTema = () => (", "const NOMBRES = (", textos_al_cargar)):
            fuente = leer(nombre)
            self.assertTrue(bien in fuente, f"{nombre} ya no dice {bien!r}")
            self.assertTrue(revisa(fuente.replace(bien, mal, 1)), nombre)


if __name__ == "__main__":
    unittest.main()
