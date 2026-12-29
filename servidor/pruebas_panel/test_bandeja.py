"""Cada tarjeta de la Bandeja dice qué es, qué se recomienda y qué pasa con cada botón. Solo biblioteca estándar, sin Docker:

    python3 servidor/pruebas_panel/test_bandeja.py

Lee el código, no lo dibuja. Los tipos, estados y acciones salen del servidor: si allá se agrega uno, aquí falla hasta que la tarjeta
lo explique."""
import ast
import re
import unittest
from pathlib import Path

SERVIDOR = Path(__file__).resolve().parents[1]
FUENTE = (SERVIDOR / "panel" / "src" / "Bandeja.jsx").read_text("utf-8")
FRASE = r"'([^'\n]+)'|`([^`]+)`"


def constante(archivo, nombre):
    """El valor de una constante del servidor, sin importarlo."""
    for x in ast.parse((SERVIDOR / "app" / archivo).read_text("utf-8")).body:
        if isinstance(x, ast.Assign) and getattr(x.targets[0], "id", "") == nombre:
            return ast.literal_eval(x.value)
    raise AssertionError(f"{archivo} ya no tiene {nombre}")


TIPOS = {*constante("hallazgos.py", "TIPOS"), "cambio", "resultado"}
ACCIONES = {*constante("acciones.py", "CAMBIOS"), "arreglar"}    # arreglar tiene su propia ruta
ESTADOS = {hasta for _, hasta in constante("acciones.py", "CAMBIOS").values()} | {"arreglando", "programado"}


def funcion(nombre, fuente=FUENTE):
    """El código de una función del archivo, hasta la siguiente instrucción."""
    m = re.search(rf"^(?:export )?(?:default )?(?:function {nombre}\(|const {nombre} = ).*?(?=^(?:export|function|const|async|/\*\*)|\Z)", fuente, re.M | re.S)
    assert m, f"no está {nombre}"
    return m[0]


def casos(codigo):
    """{clave: lo que le toca} de cada renglón «clave: valor», con los renglones que lo continúan."""
    sangria = min(map(len, re.findall(r"^( +)\w+: ", codigo, re.M)))
    partes = re.split(rf"^ {{{sangria}}}(\w+): ", codigo, flags=re.M)
    return dict(zip(partes[1::2], partes[2::2]))


def frases(codigo):
    return [a or b for a, b in re.findall(FRASE, codigo) if " " in (a or b)]


class Tarjetas(unittest.TestCase):
    def test_cada_tipo_dice_que_es(self):
        dichos = casos(funcion("queEs"))
        self.assertEqual(set(dichos), TIPOS)
        for tipo, codigo in dichos.items():
            self.assertTrue(frases(codigo), tipo)

    def test_cada_tipo_tiene_su_recomendacion(self):
        dichos = casos(funcion("queRecomendamos"))
        self.assertEqual(set(dichos), TIPOS)
        for tipo, codigo in dichos.items():
            propia = re.match(r"(\w+),", codigo)
            self.assertTrue(frases(funcion(propia[1]) if propia else codigo), tipo)

    def test_problemas_e_ideas_recomiendan_en_cada_caso(self):
        codigo = funcion("anteProblemaOIdea")
        for caso in ("esPregunta(h)", "h.para_equipo", "h.arreglable"):
            self.assertIn(f"if ({caso}) return", codigo)
        # Con cualquier gravedad, y sin ella, hay algo que decir.
        self.assertEqual((codigo.count("}[h.gravedad] || '"), codigo.count("alta: '"), codigo.count("media: '")), (4, 4, 4))

    def test_la_gravedad_va_en_palabras(self):
        for nivel in constante("hallazgos.py", "GRAVEDADES"):
            self.assertRegex(funcion("gravedadDicha"), rf"{nivel}: '[A-Z][^']+'")

    def test_cada_accion_tiene_boton_explicacion_y_recado(self):
        for nombre in ("nombreDe", "quePasa", "queQuedo"):
            with self.subTest(nombre):
                dichos = casos(funcion(nombre))
                self.assertEqual(set(dichos), ACCIONES | {"copiar"})
                for accion, codigo in dichos.items():
                    self.assertTrue(re.search(FRASE, codigo), accion)

    def test_ninguna_respuesta_se_perdio(self):
        codigo = funcion("respuestas")
        listas = {m[1]: re.findall(r"'(\w+)'", m[2]) for m in re.finditer(r"if \((.+?)\) return \[(.*)\]", codigo)}
        self.assertEqual(listas["h.tipo === 'publicacion'"], ["copiar", "usar", "programar", "descartar", "ya_no"])
        self.assertEqual(listas["h.para_equipo"], ["hacer", "descartar", "usar", "ya_no"])
        self.assertEqual(listas["h.arreglable"], ["arreglar", "descartar", "usar", "ya_no"])
        self.assertIn("return ['usar', 'descartar', 'ya_no', ...copiar]", codigo)
        self.assertIn("'regresar'", codigo)
        tarjeta = funcion("Tarjeta")
        self.assertIn("todas.slice(0, 2)", tarjeta)
        self.assertIn("todas.slice(2)", tarjeta)

    def test_regresar_se_ofrece_donde_el_servidor_lo_acepta(self):
        desde = constante("acciones.py", "CAMBIOS")["regresar"][0]
        m = re.search(r"fallo \|\| \[(.*?)\]\.includes\(h\.estado\)", funcion("respuestas"))
        self.assertEqual(set(re.findall(r"\w+", m[1])), set(desde))

    def test_lo_que_compromete_se_confirma(self):
        tarjeta = funcion("Tarjeta")
        self.assertIn("['hacer', 'arreglar', 'programar'].includes(accion)) setDialogo(accion)", tarjeta)
        for accion in ("hacer", "arreglar", "programar"):
            self.assertIn(f"dialogo === '{accion}' && <Confirmar", tarjeta)

    def test_me_sirve_no_promete_instalar(self):
        self.assertIn("no lo instala ni lo junta", re.search(r"cambio: '(.*)'", funcion("quePasa"))[1])

    def test_cada_estado_tiene_nombre_filtro_y_vacio(self):
        self.assertEqual(set(casos(funcion("enQueQuedo"))), ESTADOS - {"nuevo"})
        self.assertEqual(set(casos(funcion("siNoHay"))), ESTADOS)
        nombres = dict(re.findall(r"\['(\w+)', '([^']+)'\]", funcion("filtros")))
        self.assertEqual(set(nombres), ESTADOS)
        # «Quedó en …» y «pasa a …» llevan a un filtro que existe con ese nombre.
        for lugar in re.findall(r"(?:Quedó en|[Pp]asa a|queda en|Regresó a) «([^»]+)»", FUENTE):
            self.assertIn(lugar, nombres.values())

    def test_los_dias_son_los_del_servidor(self):
        dias = int(re.search(r"^const DIAS_VISIBLES = (\d+)", FUENTE, re.M)[1])
        self.assertIn(f"VISIBLES = {dias} * 86400", (SERVIDOR / "app" / "hallazgos.py").read_text("utf-8"))
        self.assertEqual(set(re.findall(r"(\d+) días", FUENTE)), {str(dias)})

    def test_lo_tecnico_queda_plegado(self):
        antes, plegado = funcion("Tarjeta").split('<details className="tecnico">')
        plegado, _ = plegado.split("</details>", 1)
        for campo in ("{h.lugar}", "{h.repo}", "{motivo}"):
            self.assertIn(campo, plegado)
            self.assertNotIn(campo, antes)
        for nombre in ("queEs", "queRecomendamos", "anteProblemaOIdea", "quePasa", "queQuedo"):
            for frase in frases(funcion(nombre)):
                self.assertNotRegex(frase, r"(?i)\b(rama|repo|commit|PR|GitHub|hallazgo)\b")

    def test_lista_para_dos_idiomas(self):
        self.assertNotRegex(FUENTE, r"\b(?:const|let|function) (?:t|tn|local|delServidor)\b|\((?:t|tn|local|delServidor)\) =>")
        # Una constante con texto se quedaría en el idioma con que se abrió la página.
        for nombre, valor in re.findall(r"^const (\w+) = (.*)", FUENTE, re.M):
            self.assertTrue("=>" in valor or re.match(r"\d", valor), nombre)
        self.assertNotIn("es-MX", FUENTE)


if __name__ == "__main__":
    unittest.main()
