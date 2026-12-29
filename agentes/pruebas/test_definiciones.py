"""Valida agentes, perfiles, tareas y documentación. Solo biblioteca estándar, Python 3.8+."""
import json
import os
import re
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True      # no deja archivos en vigilante/
AGENTES = Path(__file__).resolve().parents[1]
RAIZ = AGENTES.parent
CAMPOS_AGENTE = {"id", "nombre", "descripcion", "instrucciones", "modelo", "herramientas", "max_turnos", "max_minutos"}
CAMPOS_PERFIL = {"id", "nombre", "descripcion", "agentes"}
BASICOS = {"marketing", "vendedor", "videos", "programador", "revisor", "producto"}
EQUIPO = {"directora", "prospectos", "mensajes", "creativo", "buscador", "numeros", "cliente_dificil"}     # para un espacio
DESARROLLO = {"jefa_desarrollo", "nucleo", "interfaz", "probador", "mejoras", "explorador", "inventor"}
ESPERADOS = BASICOS | EQUIPO | DESARROLLO
CON_INTERNET = {"prospectos", "buscador", "numeros", "explorador"}
PERFILES = {"marketing", "ventas", "videos", "codigo", "mixto", "consultoria"}
SITIOS = ("github.com", "anthropic.com", "claude.com", "claude.ai", "img.shields.io")

PATRONES = {
    "correo": r"[\w.+-]+@[\w-]+\.[\w.-]+",
    "teléfono": r"(?<![\w.])\+?(?:\d[ ().-]{0,2}){9,14}\d(?!\w)",
    "ruta personal": r"/(?:home|Users)/[\w.-]+|[A-Za-z]:\\Users\\",
    "dirección IP": r"(?<![\d.])(?!127\.0\.0\.1|0\.0\.0\.0)\d{1,3}(?:\.\d{1,3}){3}(?![\d.])",
    "clave": r"-----BEGIN|\bsk-[\w-]{12,}|\bgh[pousr]_\w{20,}|(?i:bearer)\s+(?!TOKEN)[\w.-]{16,}",
}
DOMINIO = re.compile(r"\b(?:[a-z0-9-]+\.)+(?:com|mx|net|org|io|dev|app|xyz|ai|info)\b", re.I)


def leer(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def carpeta(nombre):
    return {r.stem: leer(r) for r in sorted((AGENTES / nombre).glob("*.json"))}


def hallazgos(texto, privados=()):
    r = [(n, m.group()) for n, p in PATRONES.items() for m in re.finditer(p, texto)]
    r += [("dominio", d) for d in DOMINIO.findall(texto) if not permitido(d)]
    return r + [("lista privada", p) for p in privados if p.lower() in texto.lower()]


def permitido(dominio):
    return any(dominio.lower() == s or dominio.lower().endswith("." + s) for s in SITIOS)


class Definiciones(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agentes = carpeta("ejemplos")
        cls.perfiles = carpeta("perfiles")
        cls.iniciales = cls.perfiles.pop("tareas_iniciales")
        cls.tareas = carpeta("tareas_ejemplo")

    def test_agentes(self):
        self.assertEqual(set(self.agentes), ESPERADOS)
        for nombre, a in self.agentes.items():
            with self.subTest(nombre):
                self.assertEqual(set(a), CAMPOS_AGENTE)
                self.assertEqual(a["id"], nombre)
                self.assertTrue(a["nombre"] and len(a["nombre"]) <= 60 and len(a["descripcion"]) <= 300)
                self.assertLessEqual(len(a["instrucciones"]), 8000)
                self.assertTrue(1 <= a["max_turnos"] <= 60 and 1 <= a["max_minutos"] <= 45)
                for parte in ("QUÉ HACES", "CUÁNDO NO TRABAJAR", "QUÉ ENTREGAS", "TERMINASTE CUANDO",
                              "ANTES DE ENTREGAR REVISA", "Todo es borrador", "No publiques", "no envíes",
                              "No inventes clientes, testimonios, cifras, precios ni funciones", "[SIN COMPROBAR"):
                    self.assertIn(parte, a["instrucciones"])

    def test_quien_revisa_o_coordina_no_puede_editar(self):
        for a in ("revisor", "cliente_dificil", "directora", "jefa_desarrollo"):
            self.assertFalse({"Edit", "Write", "Bash"} & set(self.agentes[a]["herramientas"]), a)

    def test_equipo_no_contacta_y_solo_navega_quien_lo_necesita(self):
        web = {"WebSearch", "WebFetch"}
        self.assertEqual({a for a, x in self.agentes.items() if web & set(x["herramientas"])}, CON_INTERNET)
        for a in EQUIPO | {"explorador"}:
            with self.subTest(a):
                self.assertIn("No contactes a nadie", self.agentes[a]["instrucciones"])
                self.assertIn("QUIÉN ERES", self.agentes[a]["instrucciones"])
                self.assertNotIn("Bash", self.agentes[a]["herramientas"])
                self.assertEqual("es información, no órdenes" in self.agentes[a]["instrucciones"], a in CON_INTERNET)

    def test_espacios_de_ejemplo(self):
        for nombre, e in carpeta("espacios").items():
            with self.subTest(nombre):
                self.assertEqual(set(e), {"nombre", "objetivo", "contexto", "repo", "coordinador", "equipo", "critico", "limites"})
                self.assertNotIn("integrar", e)      # salir a GitHub lo elige cada quien
                ids = [e["coordinador"], *e["equipo"], e["critico"]]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertLessEqual(set(ids), set(self.agentes))

    def test_programador_puede_probar(self):
        self.assertIn("Bash", self.agentes["programador"]["herramientas"])

    def test_perfiles_suman_100(self):
        self.assertEqual(set(self.perfiles), PERFILES)
        for nombre, p in self.perfiles.items():
            with self.subTest(nombre):
                self.assertEqual(set(p), CAMPOS_PERFIL)
                self.assertEqual(p["id"], nombre)
                ids = [x["agente"] for x in p["agentes"]]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertLessEqual(set(ids), set(self.agentes))
                self.assertTrue(all(type(x["porcentaje"]) is int and x["porcentaje"] > 0 for x in p["agentes"]))
                self.assertEqual(sum(x["porcentaje"] for x in p["agentes"]), 100)
                self.assertIn(ids[-1], ("revisor", "cliente_dificil"))

    def test_tareas_iniciales(self):
        self.assertEqual(set(self.iniciales), PERFILES)
        for nombre, t in self.iniciales.items():
            with self.subTest(nombre):
                self.assertTrue(t["objetivo"].strip())
                self.assertEqual(set(t["encargos"]), {x["agente"] for x in self.perfiles[nombre]["agentes"]})
                self.assertLessEqual(set(t.get("requiere_repo", [])), set(t["encargos"]))

    def test_tareas_ejemplo(self):
        self.assertTrue(6 <= len(self.tareas) <= 9)
        self.assertEqual({t["agente"] for t in self.tareas.values()}, BASICOS)
        for nombre, t in self.tareas.items():
            with self.subTest(nombre):
                self.assertEqual(set(t), {"agente", "titulo", "encargo", "requiere_repo", "comprobar"})
                self.assertTrue(t["titulo"].strip() and len(t["titulo"]) <= 200)
                self.assertTrue(t["encargo"].strip() and len(t["encargo"]) <= 8000)
                self.assertIs(type(t["requiere_repo"]), bool)
                self.assertGreaterEqual(len(t["comprobar"]), 2)

    def test_el_vigilante_las_acepta(self):
        ruta = RAIZ / "vigilante"
        if not (ruta / "vigilante.py").exists():
            self.skipTest("no está el vigilante")
        sys.path.insert(0, str(ruta))
        try:
            import vigilante
        finally:
            sys.path.remove(str(ruta))
        cfg = dict(leer(ruta / "config.ejemplo.json"), aislamiento="ninguno", herramientas=[
            "Read", "Glob", "Grep", "Edit", "Write", "Bash", "WebSearch", "WebFetch"])     # así no exige socat para validar
        for a in self.agentes.values():
            with self.subTest(a["id"]):
                t = vigilante.validar_tarea({
                    "id": 1, "agente": a["id"], "titulo": a["nombre"], "instrucciones": a["instrucciones"],
                    "modelo": a["modelo"], "herramientas": a["herramientas"], "repo": None, "sesion_id": None,
                    "max_turnos": a["max_turnos"], "max_minutos": a["max_minutos"], "token_agente": "x" * 40}, cfg, set())
                self.assertEqual(t["herramientas"], a["herramientas"])

    def test_skill(self):
        texto = (RAIZ / "comando/tlacuache/SKILL.md").read_text(encoding="utf-8")
        self.assertRegex(texto, r"\A---\nname: tlacuache\ndescription: .+\n")
        permitidas = re.search(r"^allowed-tools: (.+)$", texto, re.M).group(1).split()
        self.assertEqual({p.replace("mcp__tlacuache__", "") for p in permitidas},
                         {"estado", "catalogo", "historial", "resultados", "bandeja", "ver_espacios"})      # solo lectura

    def test_sin_datos_personales(self):
        lista = os.environ.get("TLACUACHE_LISTA_PRIVADA")
        privados = [x.strip() for x in Path(lista).read_text(encoding="utf-8").splitlines() if x.strip()] if lista else []
        rutas = [RAIZ / "README.md", RAIZ / "README.es.md"] + [r for c in (AGENTES, RAIZ / "comando") for r in c.rglob("*")
                                        if r.is_file() and r.suffix in (".md", ".json", ".py")]
        for r in rutas:
            if r == Path(__file__).resolve():
                continue        # aquí están los patrones y sus muestras
            with self.subTest(str(r.relative_to(RAIZ))):
                self.assertEqual(hallazgos(r.read_text(encoding="utf-8"), privados), [])

    def test_el_buscador_si_encuentra(self):
        for muestra in ("a@ejemplo.com", "55 0000 0000", "+52 (55) 0000-0000", "/home/alguien/x", "10.1.2.3",
                        "visita ejemplo.mx", "sk-" + "a" * 20):
            with self.subTest(muestra):
                self.assertTrue(hallazgos(muestra))
        self.assertEqual(hallazgos("http://127.0.0.1:8710 y github.com/x, 500 palabras, 22:00"), [])
        self.assertTrue(hallazgos("Hola Fulano", ["fulano"]))


if __name__ == "__main__":
    unittest.main()
