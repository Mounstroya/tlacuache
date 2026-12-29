"""Los textos en los dos idiomas. Solo biblioteca estándar, sin Docker:

    python3 servidor/pruebas_textos/test_textos.py

Falla si a un idioma le falta una clave o un {dato}, si un archivo de CUBIERTOS tiene un texto suelto y no una clave, si usa
una clave que no existe, o si los comandos de README.md y README.es.md no son iguales."""
import json
import re
import unittest
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PANEL = RAIZ / "servidor" / "panel"
# Archivos del panel que ya no llevan textos escritos a mano.
CUBIERTOS = ("src/idioma.js", "src/util.jsx", "src/api.js")
# Palabras que no se traducen: la marca y los nombres de teclas.
PERMITIDOS = {"Tlacuache", "STOP", "Enter", "Escape", "Tab", "Home", "End"}
# Atributos que se ven o que lee un lector de pantalla: aquí cualquier palabra cuenta.
VISIBLES = {"aria-label", "aria-description", "aria-roledescription", "aria-valuetext", "title", "placeholder", "alt", "label",
            "titulo", "boton", "sobre", "nombre", "texto"}
SIN_TEXTO = {"className", "style", "d", "viewBox", "points", "transform"}
LETRAS = r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]"


def leer(ruta):
    return Path(ruta).read_text("utf-8")


def catalogo(idioma):
    pares = json.loads(leer(RAIZ / "servidor" / "textos" / f"{idioma}.json"), object_pairs_hook=list)
    repetidas = [k for k, veces in Counter(k for k, _ in pares).items() if veces > 1]
    assert not repetidas, f"{idioma}.json repite {repetidas}"
    return dict(pares)


def datos(frase):
    return Counter(re.findall(r"\{(\w+)\}", frase))


def diferencias(es, en):
    """Qué le falta a cada idioma, en palabras."""
    r = [f"{idioma}: falta {k}" for idioma, tiene, otro in (("en", en, es), ("es", es, en)) for k in sorted(otro.keys() - tiene.keys())]
    r += [f"{k}: los datos no son los mismos" for k in sorted(es.keys() & en.keys()) if set(datos(es[k])) != set(datos(en[k]))]
    return r + [f"{idioma}: {k} está vacía" for idioma, c in (("es", es), ("en", en)) for k, v in c.items() if not str(v).strip()]


# ---------------------------------------------------------------- textos sueltos

class Lector:
    """Recorre JavaScript con JSX y junta lo que podría verse en pantalla: (línea, dónde, texto). No es un compilador: entiende
    comentarios, cadenas, plantillas, expresiones regulares y etiquetas, que es lo que hace falta para no confundirlos."""

    def __init__(self, fuente):
        self.f, self.i, self.r = fuente, 0, []

    def anota(self, inicio, donde, texto):
        self.r.append((self.f.count("\n", 0, inicio) + 1, donde, texto))

    def todo(self):
        while self.i < len(self.f):
            self.codigo("")
            self.i += 1
        return self.r

    def codigo(self, fin, donde="código"):
        """Hasta la llave que cierra, sin consumirla."""
        previo = ""
        while self.i < len(self.f):
            c = self.f[self.i]
            if c == fin:
                return
            if self.f.startswith("//", self.i):
                self.i = (self.f.find("\n", self.i) + 1 or len(self.f) + 1) - 1
            elif self.f.startswith("/*", self.i):
                self.i = self.f.index("*/", self.i) + 2
            elif c in "'\"":
                self.cadena(c, donde)
                previo = c
            elif c == "`":
                self.plantilla(donde)
                previo = c
            elif c == "/" and (not previo or previo in "(,=:[!&|?{};>"):
                self.regex()
                previo = "/"
            elif c == "<" and re.match(r"<(?:[A-Za-z]|>)", self.f[self.i:self.i + 2]) and (not previo or previo in "(,=:[!&|?{};>"):
                self.etiqueta()
                previo = ")"
            elif c == "{":
                self.i += 1
                self.codigo("}", donde)
                self.i += 1
                previo = "}"
            else:
                if not c.isspace():
                    previo = c
                self.i += 1

    def cadena(self, c, donde):
        inicio = self.i
        self.i += 1
        while self.f[self.i] != c:
            self.i += 2 if self.f[self.i] == "\\" else 1
        self.i += 1
        self.anota(inicio, donde, self.f[inicio + 1:self.i - 1])

    def plantilla(self, donde):
        inicio, texto = self.i, ""
        self.i += 1
        while self.f[self.i] != "`":
            if self.f.startswith("${", self.i):
                self.i += 2
                self.codigo("}", donde)
                texto += "\0"
            elif self.f[self.i] == "\\":
                self.i += 1
            else:
                texto += self.f[self.i]
            self.i += 1
        self.i += 1
        self.anota(inicio, donde, texto)

    def regex(self):
        self.i += 1
        clase = False
        while self.f[self.i] != "/" or clase:
            clase = {"[": True, "]": False}.get(self.f[self.i], clase)
            self.i += 2 if self.f[self.i] == "\\" else 1
        self.i += 1

    def etiqueta(self):
        """<x ...>hijos</x>, <x /> o <>hijos</>."""
        self.i += 1
        while self.f[self.i] not in ">/ \n":
            self.i += 1
        while self.f[self.i] != ">" and not self.f.startswith("/>", self.i):
            m = re.compile(r"[\w-]+").match(self.f, self.i)
            if m:
                self.i = m.end()
                if self.f[self.i] == "=":
                    self.i += 1
                    if self.f[self.i] == "{":
                        self.i += 1
                        self.codigo("}", m[0])
                        self.i += 1
                    else:
                        self.cadena(self.f[self.i], m[0])
            elif self.f[self.i] == "{":      # {...resto}
                self.i += 1
                self.codigo("}")
                self.i += 1
            else:
                self.i += 1
        if self.f[self.i] == "/":
            self.i += 2
            return
        self.i += 1
        while not self.f.startswith("</", self.i):
            if self.f[self.i] == "<":
                self.etiqueta()
            elif self.f[self.i] == "{":
                self.i += 1
                self.codigo("}")
                self.i += 1
            else:
                inicio = self.i
                while self.f[self.i] not in "<{":
                    self.i += 1
                self.anota(inicio, "pantalla", " ".join(self.f[inicio:self.i].split()))
        self.i = self.f.index(">", self.i) + 1


def parece_texto(donde, texto):
    """En pantalla o en un atributo visible, cualquier palabra. En el código, lo que tiene forma de frase o empieza con mayúscula."""
    limpio = re.sub(r"&\w+;|\0", " ", texto).strip()
    if donde in SIN_TEXTO or limpio in PERMITIDOS or not re.search(LETRAS, limpio) or re.fullmatch(r"[a-z]+(?:\.[\w\0]+)+\.?", texto):
        return False
    if donde == "pantalla" or donde in VISIBLES:
        return bool(re.search(LETRAS + "{2,}", limpio))
    return bool(re.search(r"[ÁÉÍÓÚÜÑáéíóúüñ¿¡…]", limpio) or re.match(r"[A-Z][a-z]{2,}(?:[\s.,:!?]|$)", limpio)
                or re.search(LETRAS + r"{2,}[,.:]?\s+" + LETRAS + "{2,}", limpio))


def sueltos(fuente):
    sin_imports = re.sub(r"^import .*$", "", fuente, flags=re.M)
    return [(linea, texto) for linea, donde, texto in Lector(sin_imports).todo() if parece_texto(donde, texto)]


def claves_usadas(fuente):
    """Las que se piden a t() y tn(). Una armada con `clave.${x}` se busca por su comienzo."""
    fuente = re.sub(r"/\*.*?\*/", "", fuente, flags=re.S)
    fijas = {(m[1], m[3]) for m in re.finditer(r"\b(tn?)\((['\"])([\w.]+)\2", fuente)}
    return fijas, set(re.findall(r"\bt\(`([\w.]+\.)\$\{", fuente))


def faltan_claves(fuente, textos):
    fijas, comienzos = claves_usadas(fuente)
    pedidas = {k for f, clave in fijas for k in ([clave] if f == "t" else [clave + ".uno", clave + ".otros"])}
    return sorted(pedidas - textos.keys()) + sorted(c for c in comienzos if not any(k.startswith(c) for k in textos))


# ---------------------------------------------------------------- README

def bloques(texto):
    """Los bloques de comandos, sin la sangría de la lista donde estén."""
    r = []
    for m in re.finditer(r"^([ \t]*)```(\w*)\n(.*?)^\1```", texto, re.S | re.M):
        r.append((m[2], "\n".join(x[len(m[1]):] for x in m[3].splitlines())))
    return r


def ordenes_en_linea(texto):
    """`así`, si es un comando o una ruta. Las palabras sueltas pueden repetirse más en un idioma."""
    return {x for x in re.findall(r"`([^`\n]+)`", re.sub(r"```.*?```", "", texto, flags=re.S)) if re.search(r"[ /=]", x)}


class Textos(unittest.TestCase):
    def test_mismas_claves_y_datos(self):
        self.assertEqual(diferencias(catalogo("es"), catalogo("en")), [])

    def test_los_plurales_van_en_pareja(self):
        es = catalogo("es")
        for k in es:
            if k.endswith((".uno", ".otros")):
                raiz = k.rsplit(".", 1)[0]
                self.assertTrue(f"{raiz}.uno" in es and f"{raiz}.otros" in es, k)

    def test_sin_textos_sueltos(self):
        for ruta in CUBIERTOS:
            self.assertEqual(sueltos(leer(PANEL / ruta)), [], ruta)

    def test_las_claves_que_se_usan_existen(self):
        es = catalogo("es")
        for ruta in CUBIERTOS:
            self.assertEqual(faltan_claves(leer(PANEL / ruta), es), [], ruta)
        self.assertTrue(claves_usadas(leer(PANEL / "src/util.jsx"))[0])

    def test_el_aviso_sin_frases_usa_las_mismas_en_espanol(self):
        """sw.js no pasa por el compilador y no puede leer el catálogo: su respaldo debe decir lo mismo."""
        cuerpo = re.search(r"const FRASES = \{\n(.*?)\n\}", leer(PANEL / "public/sw.js"), re.S)[1]
        suyas = dict(re.findall(r"^  (\w+): '(.*)',$", cuerpo, re.M))
        raiz = "aviso.decidir."
        self.assertEqual(suyas, {k[len(raiz):]: v for k, v in catalogo("es").items() if k.startswith(raiz)})

    def test_mismos_comandos_en_los_dos_readme(self):
        en, es = leer(RAIZ / "README.md"), leer(RAIZ / "README.es.md")
        self.assertGreater(len(bloques(es)), 5)
        self.assertEqual(bloques(en), bloques(es))
        self.assertEqual(ordenes_en_linea(en), ordenes_en_linea(es))


class LaPruebaSiFalla(unittest.TestCase):
    """Con un descuido a propósito, cada revisión lo encuentra."""

    def test_una_clave_de_menos(self):
        es, en = catalogo("es"), catalogo("en")
        del en["comun.cancelar"]
        self.assertEqual(diferencias(es, en), ["en: falta comun.cancelar"])

    def test_un_dato_de_menos(self):
        es, en = catalogo("es"), catalogo("en")
        en["comun.hace"] = "ago"
        self.assertEqual(diferencias(es, en), ["comun.hace: los datos no son los mismos"])

    def test_un_texto_suelto(self):
        fuente = leer(PANEL / "src/util.jsx")
        for bien, mal, texto in (
                ("{t('comun.cancelar')}</button>", "Cancelar</button>", "Cancelar"),
                ("aria-label={t('comun.te_sirvio')}", 'aria-label="Te gusta"', "Te gusta"),
                ("aria-label={t('comun.te_sirvio')}", "aria-label={valor ? 'respuesta' : undefined}", "respuesta"),
                ("t('comun.espera')", "'Espera…'", "Espera…")):
            self.assertIn(bien, fuente)
            self.assertEqual([x for _, x in sueltos(fuente.replace(bien, mal, 1))], [texto])
        for mal, texto in (("throw new Error('No se pudo guardar')", "No se pudo guardar"), ("const x = `Van ${n} de 3 tareas`", "Van \0 de 3 tareas"),
                           ("const x = a < b && c > 3 ? <p title=\"hola\">{y}</p> : null", "hola"), ("const x = () => <>listo</>", "listo"),
                           ("const x = <input placeholder='escribe aquí' />", "escribe aquí")):
            self.assertEqual([x for _, x in sueltos(mal)], [texto], mal)

    def test_lo_que_no_es_texto_no_estorba(self):
        self.assertEqual(sueltos("const a = <p className={x ? 'nota-estado tenue' : 'nota'}>{t('comun.hace', { tiempo: 3 })} · {n}%</p>\n"
                                 "// Un comentario\nif (s < 60 && b > 2) f(/['\"]/g, 'X-CSRF', 'same-origin', `corrida/${id}`)"), [])

    def test_una_clave_que_no_existe(self):
        self.assertEqual(faltan_claves("t('comun.nada'); tn('comun.van', 2); t(`otro.${x}`)", catalogo("es")),
                         ["comun.nada", "comun.van.otros", "comun.van.uno", "otro."])

    def test_un_comando_distinto(self):
        es = leer(RAIZ / "README.es.md")
        self.assertNotEqual(bloques(es), bloques(es.replace("--target final", "--target otro", 1)))


if __name__ == "__main__":
    unittest.main()
