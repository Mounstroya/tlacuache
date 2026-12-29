"""Idiomas: el catálogo reconoce las frases que guarda y manda el servidor, y cada dispositivo recibe sus avisos en el suyo.

Las clases usan solo biblioteca estándar: también corren con `python3 -m unittest pruebas.test_idiomas`. Las funciones de
abajo recorren la API y necesitan la imagen de pruebas."""
import ast
import json
import re
import tempfile
import unittest
from itertools import product
from pathlib import Path
from types import SimpleNamespace

from app import acciones, db, espacios, hallazgos, integraciones, negocio as n, textos
from app.textos import DATO, GRUPOS, PATRONES, TEXTOS, anotar, reconocer, t

APP = Path(textos.__file__).parent
VIGILANTE = APP.parent.parent / "vigilante"
CFG = SimpleNamespace(zona_horaria="America/Mexico_City", latido_max=40, ruta_datos="", codigo_minutos=5)
SERVIDOR = {k: v for k, v in TEXTOS["es"].items() if k.startswith("servidor.")}


def grupo(clave):
    parte = clave.split(".")[1]
    return parte if parte in GRUPOS else ""


def muestra(nombre):
    """Un valor que cabe en ese dato y no se confunde con una frase del sistema."""
    if nombre in ("hora", "desde", "hasta"):
        return "07:30"
    if nombre == "estado":
        return "rara"
    return "Dato7" if PATRONES.get(nombre, "") != textos._NUMERO else "7"


# ---------------------------------------------------------------- las frases que hay en el código

class Frases:
    """Saca del código las frases que se pasan a ciertas funciones o que ciertas funciones devuelven."""

    def __init__(self, archivos):
        self.arboles = {a: ast.parse(a.read_text("utf-8")) for a in archivos}
        self.constantes = {x.targets[0].id: x.value.value for arbol in self.arboles.values() for x in arbol.body
                           if isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name) and isinstance(x.value, ast.Constant)
                           and isinstance(x.value.value, str)}

    def valores(self, x):
        """Las frases que puede valer una expresión. «Dato7» es lo que solo se sabe al correr."""
        if isinstance(x, ast.Constant):
            return [str(x.value)] if x.value else [""]
        if isinstance(x, ast.JoinedStr):
            return ["".join(p) for p in product(*map(self.valores, x.values))]
        if isinstance(x, ast.FormattedValue):
            if isinstance(x.value, ast.Name) and (self.archivo, x.value.id) in VARIABLES:
                return VARIABLES[self.archivo, x.value.id]
            return [v or "Dato7" for v in self.valores(x.value)] if isinstance(x.value, ast.IfExp) else [self.dato(x.value)]
        if isinstance(x, ast.IfExp):
            return self.valores(x.body) + self.valores(x.orelse)
        if isinstance(x, ast.BinOp) and isinstance(x.op, ast.Add):
            return [a + b for a, b in product(self.valores(x.left), self.valores(x.right))]
        if isinstance(x, ast.BoolOp):
            return [v for y in x.values for v in self.valores(y) if v] or [""]
        if isinstance(x, ast.Name) and x.id in self.constantes:
            return [self.constantes[x.id]]
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr == "format":
            return [re.sub(r"\{[^{}]*\}", "7", v) for v in self.valores(x.func.value)]
        if isinstance(x, ast.Subscript):
            return self.valores(x.value)
        return ["Dato7"]

    @staticmethod
    def dato(x):
        """Los datos que llevan un formato propio."""
        codigo = ast.unparse(x)
        return ("" if "_a_las" in codigo else "07:30" if "h['" in codigo else "rara" if "['estado']" in codigo or "['et']" in codigo else
                "7" if any(p in codigo for p in PALABRAS_DE_NUMERO) else "Dato7")

    def de_llamadas(self, *nombres):
        """{función: qué argumento lleva la frase}"""
        quienes = dict(nombres)
        for archivo, arbol in self.arboles.items():
            self.archivo = archivo.name
            for x in ast.walk(arbol):
                if isinstance(x, ast.Call):
                    f = x.func.attr if isinstance(x.func, ast.Attribute) else getattr(x.func, "id", "")
                    if f in quienes and len(x.args) > quienes[f]:
                        for v in self.valores(x.args[quienes[f]]):
                            yield f"{archivo.name}:{x.lineno}", v

    def de_respuestas(self, *funciones):
        for archivo, arbol in self.arboles.items():
            self.archivo = archivo.name
            for f in ast.walk(arbol):
                if isinstance(f, ast.FunctionDef) and f.name in funciones:
                    for x in ast.walk(f):
                        if isinstance(x, ast.Return) and x.value is not None:
                            y = x.value.elts[1 if len(x.value.elts) > 1 and isinstance(x.value.elts[0], ast.Constant) else 0] \
                                if isinstance(x.value, ast.Tuple) else x.value
                            for v in self.valores(y):
                                yield f"{archivo.name}:{x.lineno}", v


PALABRAS_DE_NUMERO = ("minimo", "maximo", "MAX", "TOPE", "tope", "suma", "lim[", "lim['", "MARGEN", "generales[", "len(van)", "cid", "tid", "ronda",
                      "falta", "['id']", "POR_EQUIPO", "cuantas", "sum(", "MINIMO")


# Lo que pueden valer las variables que llevan un pedazo de la frase.
VARIABLES = {("espacios.py", "que"): ["El agente", "El coordinador", "El crítico"], ("integraciones.py", "ramas"): ["una rama", "7 ramas"]}


def sin_reconocer(frases):
    """Una frase que es toda un dato, o vacía, viene de otro lado y ahí se revisa."""
    return [(donde, v) for donde, v in frases if v.strip() and v.strip() != "Dato7" and not reconocer(v, "", "evento", "titulo")]


class Catalogo(unittest.TestCase):
    def test_cada_plantilla_se_reconoce_a_si_misma_y_no_a_otra(self):
        for clave, frase in SERVIDOR.items():
            datos = {k: muestra(k) for k in DATO.findall(frase)}
            self.assertEqual(reconocer(t("es", clave, datos), grupo(clave)), {"clave": clave, "datos": datos})

    def test_no_hay_dos_claves_con_la_misma_frase(self):
        vistas = {}
        for clave, frase in SERVIDOR.items():
            self.assertNotIn((grupo(clave), frase), vistas, clave)
            vistas[grupo(clave), frase] = clave

    def test_los_pedazos_no_se_reconocen_solos(self):
        for frase in ("terminada", "el objetivo", "Principal", "Arreglar: la puerta", "automática"):
            self.assertIsNone(reconocer(frase), frase)

    def test_desconocida_sale_tal_cual(self):
        for frase in ("Ya no lo necesito, gracias.", "", None, 7, "Falta", "x" * 100_000):
            self.assertIsNone(reconocer(frase))
        self.assertEqual(anotar({"motivo": "Ya no lo necesito"}), {"motivo": "Ya no lo necesito", "motivo_t": None})

    def test_datos_que_son_otra_frase(self):
        casos = {
            "Falta el objetivo.": "Missing: the goal.",
            "Rechazada: ya lo hice yo": "Rejected: ya lo hice yo",
            "El vigilante se bloqueó: Corrida 4 bloqueada: Dos fallas seguidas. Última: Se acabó el tiempo de la tarea":
                "The watcher got blocked: Run 4 blocked: Two failures in a row. Last one: The task ran out of time",
            "No se arranca: Lectura no confiable: la lectura tiene más de 300 s":
                "Not starting: Unreliable reading: the reading is more than 300 s old",
            "Una corrida terminada no se puede pausar.": "This run is finished, so it can't be paused.",
            "Ronda 3. Trabajando en: Ana: reparte la ronda 3": "Round 3. Working on: Ana: hands out round 3",
            "Reserva semanal queda menos estricto. Tope de 5 horas queda menos estricto. Confirma con tu contraseña.":
                "Weekly reserve becomes less strict. 5-hour limit becomes less strict. Confirm with your password.",
            "Este equipo no acepta la herramienta Bash de «Ana». Acepta: Read. Cambia al agente en Ajustes o permítelo en la "
            "configuración del vigilante (Bash además necesita socat).":
                "This computer doesn't accept the tool Bash for “Ana”. It accepts: Read. Change the agent in Settings or allow it in "
                "the watcher's configuration (Bash also needs socat).",
            "Ana no terminó: ": "Ana didn't finish: "}
        for es, en in casos.items():
            m = reconocer(es)
            self.assertIsNotNone(m, es)
            self.assertEqual(t("en", m["clave"], m["datos"]), en)
            self.assertEqual(t("es", m["clave"], m["datos"]), es)

    def test_sin_traduccion_sale_en_espanol(self):
        TEXTOS["es"]["comun.solo_es"] = "Solo {n}"
        try:
            self.assertEqual(t("en", "comun.solo_es", {"n": 2}), "Solo 2")
        finally:
            del TEXTOS["es"]["comun.solo_es"]


class LoQueDiceElCodigo(unittest.TestCase):
    """Si alguien agrega un mensaje y no lo pone en el catálogo, falla aquí con el archivo y la línea."""

    def test_errores(self):
        f = Frases(sorted(APP.glob("*.py")))
        frases = list(f.de_llamadas(("ErrorNegocio", 0), ("HTTPException", 1), ("_error", 1)))
        frases += Frases([APP / "hallazgos.py"]).de_llamadas(("ValueError", 0))
        self.assertGreater(len(frases), 150)
        self.assertEqual(sin_reconocer(frases), [])

    def test_motivos_y_situaciones(self):
        f = Frases(sorted(APP.glob("*.py")))
        frases = list(f.de_llamadas(("pausar", 2), ("apagar", 3), ("pausar_corrida", 3), ("_pausar_fila", 1), ("_soltar", 2)))
        frases += f.de_respuestas("motivo_para_no_iniciar", "no_aceptado", "impedimento", "motivo_ronda", "situacion", "espera",
                                  "motivo_no_arreglable", "sobra_para_repetir")
        self.assertGreater(len(frases), 45)
        self.assertEqual(sin_reconocer(frases), [])

    def test_nombres_que_pone_el_sistema(self):
        nombres = [*integraciones.NOMBRES.values(), *(c[0] for c in acciones.CLASES.values()), "Principal", "Computadora quitada", "Dispositivo"]
        self.assertEqual([x for x in nombres if not reconocer(x, "nombre")], [])
        from app import cambios
        campos = [x[3] for x in espacios.LIMITES.values()] + list(cambios.NOMBRES.values())
        self.assertEqual([x for x in campos if not reconocer(x, "campo")], [])

    @unittest.skipUnless(VIGILANTE.is_dir(), "la imagen de pruebas no trae el vigilante")
    def test_lo_que_manda_el_vigilante(self):
        f = Frases([VIGILANTE / x for x in ("vigilante.py", "uso.py", "repos.py", "relevos.py", "cliente.py")])
        frases = list(f.de_llamadas(("ErrorTarea", 0), ("ErrorRepo", 0), ("ErrorServidor", 0), ("LecturaInvalida", 0), ("LecturaFallida", 0),
                                    ("_aviso", 0)))
        frases += f.de_respuestas("freno", "motivo_de_tope", "impedimento")
        g = Frases([VIGILANTE / "configuracion.py"])
        g.arboles = {a: ast.Module([x for x in arbol.body if getattr(x, "name", "") in ("leer_json", "_numero", "cargar_topes", "combinar_topes")], [])
                     for a, arbol in g.arboles.items()}
        frases += g.de_llamadas(("ErrorConfiguracion", 0))
        self.assertGreater(len(frases), 70)
        self.assertEqual(sin_reconocer(frases), [])


class Respuestas(unittest.TestCase):
    """Sobre una base de verdad, con lo mismo que devuelve el panel."""

    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.con = db.Base(carpeta.name)._abrir()
        self.addCleanup(self.con.close)

    def corrida(self, objetivo="Probar", **mas):
        return n.crear_corrida(self.con, CFG, {"objetivo": objetivo, "perfil": "codigo", **mas}, "panel")

    def ver(self, cid):
        return anotar(n.ver_corrida(self.con, n.fila_corrida(self.con, cid)))

    def test_un_registro_viejo_trae_su_clave(self):
        cid = self.corrida()
        self.con.execute("UPDATE corridas SET estado='pausada', motivo='La lectura del uso es muy antigua.' WHERE id=?", (cid,))
        self.con.execute("UPDATE tareas SET error='El vigilante se reinició' WHERE corrida_id=?", (cid,))
        db.registrar(self.con, "sistema", "corrida_pausada", "Pausada a mano", cid)
        db.registrar(self.con, "agente", "avance", "Pausada a mano", cid)
        c = self.ver(cid)
        self.assertEqual((c["motivo"], c["motivo_t"]), ("La lectura del uso es muy antigua.", {"clave": "servidor.lectura_antigua", "datos": {}}))
        self.assertEqual(c["tareas"][0]["error_t"]["clave"], "servidor.vigilante.reinicio")
        self.assertEqual([e["texto_t"] and e["texto_t"]["clave"] for e in c["eventos"]],
                         ["servidor.evento.propuesta", "servidor.pausada_a_mano", None])     # lo que escribió un agente no se toca
        guardado = self.con.execute("SELECT motivo FROM corridas WHERE id=?", (cid,)).fetchone()[0]
        self.assertEqual(guardado, "La lectura del uso es muy antigua.")

    def test_no_cambia_lo_que_ya_iba(self):
        """Quitando los _t, la respuesta es la de siempre."""
        def quitar(x):
            if isinstance(x, list):
                return [quitar(v) for v in x]
            return {k: quitar(v) for k, v in x.items() if not k.endswith("_t")} if isinstance(x, dict) else x
        self.corrida()
        for d in (n.resumen(self.con, CFG), n.catalogo(self.con), n.historial(self.con), acciones.interpretar(self.con, "Escribe un reel")):
            d = json.loads(json.dumps(d))
            self.assertEqual(quitar(anotar(d)), d)

    def test_el_resumen_sigue_ligero(self):
        """El celular lo pide cada 5 segundos."""
        self.corrida()
        d = n.resumen(self.con, CFG)
        self.assertLess(len(json.dumps(anotar(d))) - len(json.dumps(d)), 3000)

    def test_titulos_del_sistema_y_de_la_persona(self):
        d = anotar([{"id": 1, "objetivo": "Ronda 2 · Ventas"}, {"id": 2, "objetivo": "Vender más"},
                    {"titulo": "Cambio listo: Arreglar: la puerta", "tipo": "cambio", "arreglable": False},
                    {"titulo": "Arreglar: la puerta", "tipo": "idea", "arreglable": True},
                    {"titulo": "Arreglar: la puerta", "nombre": "por juntar", "url": None, "detalle": ""}])
        self.assertEqual(d[0]["objetivo_t"], {"clave": "servidor.titulo.ronda", "datos": {"ronda": "2", "nombre": "Ventas"}})
        self.assertIsNone(d[1]["objetivo_t"])
        self.assertEqual(t("en", d[2]["titulo_t"]["clave"], d[2]["titulo_t"]["datos"]), "Change ready: Fix: la puerta")
        self.assertIsNone(d[3]["titulo_t"])
        self.assertEqual((d[4]["titulo_t"], d[4]["nombre_t"]["clave"]), (None, "servidor.nombre.pendiente"))

    def test_listas_alineadas(self):
        d = anotar({"razones": ["Reserva semanal queda menos estricto.", "otra cosa"], "trabaja_en": ["Ana: revisa la ronda", "Hacer pan"],
                    "nombre": "Principal", "espera_a": [{"id": 1, "titulo": "Hacer pan"}], "config": {"motivo": "STOP"}})
        self.assertEqual([bool(x) for x in d["razones_t"]], [True, False])
        self.assertEqual([bool(x) for x in d["trabaja_en_t"]], [True, False])
        self.assertEqual((d["espera_a"], d["espera_a_t"], d["config"]), ([{"id": 1, "titulo": "Hacer pan"}], [None], {"motivo": "STOP"}))

    def test_espacio_en_pausa(self):
        c = espacios.validar(self.con, {"nombre": "Ventas", "objetivo": "Vender", "coordinador": "directora", "equipo": ["vendedor"]})
        eid = espacios.guardar(self.con, c, None, "panel")
        self.con.execute("UPDATE espacios SET estado='encendido' WHERE id=?", (eid,))
        espacios.pausar(self.con, eid, "Dos fallas seguidas. Última: algo raro")
        d = anotar(espacios.ver(self.con, CFG, espacios.fila(self.con, eid), True))
        self.assertEqual(t("en", d["situacion_t"]["clave"], d["situacion_t"]["datos"]),
                         "Two failures in a row. Last one: algo raro Review it and turn it on again to continue.")
        self.assertNotIn("objetivo_t", d)
        self.assertEqual(anotar(espacios.conversacion(self.con, eid))[0]["texto_t"]["clave"], "servidor.dos_fallas")

    def test_no_arreglable_y_tipos(self):
        cid = self.corrida()
        tid = self.con.execute("SELECT id FROM tareas WHERE corrida_id=?", (cid,)).fetchone()[0]
        self.con.execute("UPDATE tareas SET rama='agente/9' WHERE id=?", (tid,))
        self.con.execute("INSERT INTO hallazgos(corrida_id,tarea_id,agente,tipo,titulo,repo,creado) VALUES(?,?,'revisor','problema','X','demo',?)",
                         (cid, tid, db.ahora()))
        h = anotar(hallazgos.listar(self.con))[0]
        self.assertEqual(h["no_arreglable_t"], {"clave": "servidor.no_arreglable_rama", "datos": {"rama": "agente/9"}})
        x = anotar(acciones.interpretar(self.con, "Escribe un reel"))
        self.assertTrue(all(y["nombre_t"] for y in x["tipos"]))

    def test_una_base_anterior_gana_la_columna(self):
        with tempfile.TemporaryDirectory() as carpeta:
            con = db.Base(carpeta)._abrir()
            con.execute("ALTER TABLE dispositivos DROP COLUMN idioma")
            con.execute("INSERT INTO dispositivos(endpoint,p256dh,auth,nombre,creado) VALUES('e','p','a','Android',1)")
            con.close()
            con = db.Base(carpeta)._abrir()
            self.assertEqual(con.execute("SELECT idioma FROM dispositivos").fetchone()[0], "es")
            con.close()


# ---------------------------------------------------------------- por la API

def test_errores_del_panel_y_del_vigilante(m):
    e = m.panel("GET", "/corridas/99", 404)
    assert e == {"detail": "Esa corrida no existe.", "clave": None, "mensaje": {"clave": "servidor.corrida_no_existe", "datos": {}}}
    e = m.panel("POST", "/configuracion", 403, tipo="limites", cambio={"reserva_semanal": 5})
    assert e["clave"] == "requiere_clave" and e["mensaje"]["clave"] == "servidor.confirma"
    assert m.panel("POST", "/stop/quitar", 403, clave="mala")["mensaje"]["clave"] == "servidor.contrasena_mal"
    assert m.panel("GET", "/corridas/abc", 422)["mensaje"]["clave"] == "servidor.datos_no_validos"
    assert m.c.post("/api/panel/stop", json={}).json()["mensaje"]["clave"] == "servidor.pagina_vieja"
    assert "mensaje" not in m.vig("/tareas/99/evento", 404, tipo="fin")
    assert m.c.get("/api/vigilante/config").json() == {"detail": "Token del vigilante inválido."}
    assert m.c.get("/api/vigilante/config").headers["www-authenticate"] == "Bearer"


def test_el_panel_lleva_t_y_el_mcp_no(m):
    m.latido()
    cid = m.corrida_aprobada()
    m.panel("POST", f"/corridas/{cid}/pausar")
    assert m.panel("GET", f"/corridas/{cid}")["motivo_t"] == {"clave": "servidor.pausada_a_mano", "datos": {}}
    assert m.panel("GET", "/resumen")["corrida"]["motivo_t"]["clave"] == "servidor.pausada_a_mano"
    assert "_t'" not in str(m.admin("estado")[1]) and "_t'" not in str(m.admin("resultados", corrida_id=cid)[1])


def _avisos(m, monkeypatch):
    from app import avisos
    salidas = []
    monkeypatch.setattr(avisos, "CADA", 3600)
    monkeypatch.setattr(avisos, "_enviar", lambda llave, contacto, disp, aviso: salidas.append((disp["id"], aviso)) or 201)
    m.panel("POST", "/avisos/manana", activo=False)
    return avisos, salidas


def _suscribir(m, extremo, **mas):
    from .test_avisos import SUB
    return m.panel("POST", "/avisos", 201, **{**SUB, "endpoint": SUB["endpoint"] + extremo, **mas})["id"]


def test_cada_dispositivo_recibe_su_idioma(m, monkeypatch):
    avisos, salidas = _avisos(m, monkeypatch)
    es, en = _suscribir(m, "1"), _suscribir(m, "2", idioma="en")
    avisos.revisar(m.base, m.app.state.cfg)
    m.latido()
    m.admin("proponer_corrida", objetivo="SECRETO", perfil="codigo")
    avisos.revisar(m.base, m.app.state.cfg)
    x = dict(salidas)
    assert (x[es]["titulo"], x[en]["titulo"]) == ("Corrida 1 por aprobar", "Run 1 needs your approval")
    assert (x[es]["frases"]["aprobar"], x[en]["frases"]["aprobar"]) == ("Aprobar", "Approve")
    assert x[en]["decidir"] == 1 and x[en]["frases"]["aprobada"] == "You approved run 1" and "SECRETO" not in json.dumps(salidas)
    assert x[en]["idioma"] == "en" and len(json.dumps(x[en]).encode()) < 3000   # el cuerpo cifrado no pasa de 4096
    salidas.clear()
    m.panel("POST", f"/avisos/{en}/probar")
    assert salidas[0][1]["titulo"] == "Test notification" and "frases" not in salidas[0][1]


def test_cambiar_el_idioma_de_un_dispositivo(m, monkeypatch):
    _avisos(m, monkeypatch)
    i = _suscribir(m, "1")
    idioma = lambda: m.panel("GET", "/avisos")["dispositivos"][0]["idioma"]
    assert idioma() == "es"
    m.panel("POST", f"/avisos/{i}/idioma", idioma="en")
    assert idioma() == "en"
    assert _suscribir(m, "1") == i and idioma() == "en"         # activarlos otra vez sin decir idioma no lo cambia
    m.panel("POST", f"/avisos/{i}/idioma", 422, idioma="fr")
    m.panel("POST", "/avisos/99/idioma", 404, idioma="en")
    assert m.c.post(f"/api/panel/avisos/{i}/idioma", json={"idioma": "es"}).status_code == 403     # sin X-CSRF
    assert idioma() == "en"


def test_resumen_de_la_manana_en_los_dos(m):
    from app import avisos
    a = avisos._aviso("manana", partes=[avisos._cuantos(2, "terminadas"), avisos._cuantos(1, "por_aprobar")])
    assert avisos.en_idioma(a, "es")["texto"] == "2 corridas terminaron, 1 corrida por aprobar."
    assert avisos.en_idioma(a, "en")["texto"] == "2 runs finished, 1 run to approve."
