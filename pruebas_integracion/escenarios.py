#!/usr/bin/env python3
"""Escenarios de punta a punta: servidor real en contenedor + vigilante real con bwrap + claude falso.

  python3 escenarios.py compilar     una vez, y cada vez que cambie servidor/
  python3 escenarios.py 1            un escenario (1 a 9)
  python3 escenarios.py todos
"""
import json
import subprocess
import sys
import time
import unittest

from entorno import CLAVE, Entorno, Respuesta, compilar, pasos

AGENTE = ["dejar_nota", "entregar", "leer_notas", "pedir_aprobacion", "reportar_avance", "ver_mi_tarea"]


class Base(unittest.TestCase):
    con_vigilante = True

    def setUp(self):
        self.e = e = Entorno()
        self.addCleanup(self.cerrar)
        e.servidor()
        e.preparar_vigilante()
        if self.con_vigilante:
            e.vigilante()

    def cerrar(self):
        fallo = any(err for _, err in self._outcome.errors)
        if fallo and (self.e.tmp / "datos" / "vigilante.log").exists():
            print("--- vigilante.log ---\n" + self.e.registro()[-4000:], file=sys.stderr)
        self.e.cerrar()

    def rechaza(self, codigo, f, *args, **k):
        with self.assertRaises(Respuesta) as r:
            f(*args, **k)
        self.assertEqual(r.exception.codigo, codigo, r.exception)
        return str(r.exception)

    def tareas(self, cid):
        return {t["titulo"]: t for t in self.e.corrida(cid)["tareas"]}

    def entregadas(self, cid):
        """Títulos en el orden en que el servidor los entregó al vigilante."""
        return [x["texto"] for x in self.e.corrida(cid)["eventos"] if x["tipo"] == "tarea_entregada"]


class Escenario1(Base):
    """Tres tareas, orden, previas, calificación y resumen."""

    def test(self):
        e = self.e
        self.rechaza(403, e.panel, "POST", "/configuracion", tipo="repo", cambio={"nombre": "proyecto-ficticio"})
        e.panel("POST", "/configuracion", tipo="repo", cambio={"nombre": "proyecto-ficticio"}, clave=CLAVE)
        # sin socat en el equipo, el Programador trabaja sin terminal
        e.panel("POST", "/configuracion", tipo="agente", cambio={"id": "programador", "herramientas": ["Read", "Write", "Edit"]})
        cid = e.proponer({      # el Revisor va primero a propósito: debe esperar a los demás
            "revisor": (20, pasos(["previas"], ["mcp", "leer_notas", {}], ["mcp", "entregar", {"resultado": "Revisado: correcto"}])),
            "programador": (50, pasos(["escribe", "saludo.py", "def saludo():\n    return 'buenas'\n"], ["commit", "Cambia el saludo"],
                                      ["escribe", "nuevo.txt", "sin commit\n"],
                                      ["mcp", "dejar_nota", {"texto": "Cambié saludo.py"}],
                                      ["mcp", "entregar", {"resultado": "Saludo cambiado"}]), "proyecto-ficticio"),
            "vendedor": (30, pasos(["escribe", "textos/anuncio.md", "Anuncio ficticio"],
                                   ["mcp", "entregar", {"resultado": "Un anuncio", "archivos": ["textos/anuncio.md"]}]))})
        e.aprobar(cid)
        c = e.esperar_estado(cid, "terminada", "fallida", limite=40)
        t = self.tareas(cid)
        self.assertEqual((c["estado"], {x["estado"] for x in t.values()}), ("terminada", {"terminada"}), c)
        self.assertEqual(self.entregadas(cid), ["Programador", "Vendedor", "Revisor"])
        prog, vend, rev = (t[n] for n in ("Programador", "Vendedor", "Revisor"))
        s = e.sesion(rev["id"])
        d = s["diario"]
        self.assertEqual(set(d["previas"]), {"{}/cambios.patch".format(prog["id"]), "{}/entrega.bundle".format(prog["id"]),
                                             "{}/textos/anuncio.md".format(vend["id"])})
        parche = d["previas"]["{}/cambios.patch".format(prog["id"])]
        self.assertIn("+    return 'buenas'", parche)
        self.assertIn("nuevo.txt", parche)
        self.assertEqual(set(d["escribir_previas"].values()) | set(d["crear_en_previas"]), {"OSError"}, d)     # solo lectura
        self.assertIn("previas/{}/".format(prog["id"]), s["entrada"])
        self.assertIn("Saludo cambiado", s["entrada"])
        self.assertIn("Cambié saludo.py", json.dumps(d["mcp"][0], ensure_ascii=False))
        # la entrega se puede traer al repo original como dice vigilante/README.md, y nadie lo tocó antes
        rama = "agente/{}".format(prog["id"])
        self.assertEqual((prog["rama"], e.git("branch", "--list", "agente/*")), (rama, ""))
        e.git("fetch", "-q", str(e.tmp / "datos" / "entregas" / str(prog["id"]) / "entrega.bundle"), rama + ":revisar")
        self.assertIn("buenas", e.git("show", "revisar:saludo.py"))
        # calificar y resumen final
        self.assertEqual(len(e.panel("GET", "/resumen")["por_calificar"]), 3)
        for x, n in ((prog, 5), (vend, 4)):
            e.panel("POST", "/tareas/{}/calificar".format(x["id"]), estrellas=n, comentario="Prueba")
        e.admin("calificar", tarea_id=rev["id"], estrellas=3)
        c, r = e.admin("resultados", corrida_id=cid), e.panel("GET", "/resumen")
        self.assertEqual((c["tareas_hechas"], c["tareas_total"], c["calificacion"], c["motivo"]), (3, 3, 4.0, ""))
        self.assertGreater(c["tokens"], 0)
        self.assertEqual((r["corrida"], r["por_calificar"]), (None, []))
        self.assertEqual(e.panel("GET", "/catalogo")["agentes"][0]["id"], "programador")
        self.assertEqual(rev["resultado"], "Revisado: correcto")


class Escenario2(Base):
    """STOP desde el panel a media tarea y reanudar con la misma sesión."""

    def test(self):
        e = self.e
        cid = e.proponer({"vendedor": (100, pasos(["escribe", "antes.txt", "1"], ["espera", "seguir"], ["escribe", "despues.txt", "2"]))})
        tid = e.corrida(cid)["tareas"][0]["id"]
        e.aprobar(cid)
        ses = e.en_paso(tid)
        inicio = time.monotonic()
        e.panel("POST", "/stop", motivo="prueba")
        e.esperar(lambda: not e.vivos(tid), 15, "que el agente se cierre")
        print("  el agente se cerró {:.1f} s después del STOP".format(time.monotonic() - inicio))
        e.esperar(lambda: e.corrida(cid)["tareas"][0]["estado"] == "pausada", 10, "que la tarea quede en pausa")
        self.assertEqual(e.corrida(cid)["estado"], "detenida")
        self.assertIn("STOP", self.rechaza(409, e.reanudar, cid))
        self.rechaza(403, e.panel, "POST", "/stop/quitar", clave="otra-clave-cualquiera")
        e.panel("POST", "/stop/quitar", clave=CLAVE)
        time.sleep(4)
        self.assertEqual((e.vivos(tid), e.corrida(cid)["estado"]), ([], "detenida"))      # quitarlo no reanuda nada
        e.seguir()
        e.reanudar(cid)
        c = e.esperar_estado(cid, "terminada", "fallida")
        s = e.sesion(tid)       # falla si se hubiera abierto otra sesión
        self.assertEqual(c["estado"], "terminada", c)
        self.assertEqual(s["argv"][s["argv"].index("--resume") + 1], c["tareas"][0]["retomable"] and
                         json.loads((e.tmp / "datos" / "estado.json").read_text())["tareas"][str(tid)]["sesion_id"])
        self.assertEqual((s["lanzamientos"], s["diario"]["pasos"]), (2, ["escribe", "espera", "espera", "escribe"]))
        self.assertEqual(ses["cwd"], s["cwd"])
        self.assertTrue({"antes.txt", "despues.txt"} <= set(c["tareas"][0]["archivos"]), c["tareas"][0])


class Escenario3(Base):
    """El contenedor se cae a media tarea."""

    def test(self):
        e = self.e
        cid = e.proponer({"vendedor": (100, pasos(["espera", "seguir"], ["mcp", "entregar", {"resultado": "Listo"}]))})
        tid = e.corrida(cid)["tareas"][0]["id"]
        e.aprobar(cid)
        e.en_paso(tid)
        # como si llevara más de 90 s y ya se hubiera pausado dos veces: al volver, la pausa debe llegar antes que el
        # primer latido o el servidor la daría por perdida, y a la tercera entrega eso es una falla definitiva
        e.sql("UPDATE tareas SET iniciada=iniciada-300, entregas=3 WHERE id=?", tid)
        e.apagar_servidor()
        inicio = time.monotonic()
        e.esperar(lambda: not e.vivos(tid), 25, "que el agente se detenga sin servidor")
        print("  el agente se cerró {:.1f} s después de la caída (3 latidos de 1.5 s)".format(time.monotonic() - inicio))
        self.assertIsNone(e.p.poll())
        self.assertIn("latidos fallidos", e.registro())
        time.sleep(3)
        self.assertEqual(e.vivos(tid), [])
        e.seguir()
        e.encender_servidor()
        c = e.esperar_estado(cid, "terminada", "fallida")
        self.assertEqual((c["estado"], c["tareas"][0]["resultado"]), ("terminada", "Listo"), c)
        self.assertEqual(e.sesion(tid)["lanzamientos"], 2)
        self.assertEqual(json.loads((e.tmp / "datos" / "buzon.json").read_text()), [])
        self.assertFalse((e.tmp / "datos" / "rechazados.jsonl").exists())


class Escenario4(Base):
    """Tope de uso antes de arrancar y a media tarea."""
    con_vigilante = False

    def espera_visible(self, cid, texto):
        """El motivo que pinta la tarjeta del inicio y el detalle de la corrida."""
        def f():
            r = self.e.panel("GET", "/resumen")
            c = r["corrida"]
            return c and c["id"] == cid and texto in c["motivo"] and r["vigilante"]["estado"] == "libre" and c
        return self.e.esperar(f, 20, "que el panel muestre «{}»".format(texto))

    def en_navegador(self, texto):
        """La página de verdad, si el equipo tiene Playwright."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("  sin Playwright: el motivo se comprobó solo en los datos del panel")
            return
        with sync_playwright() as p:
            b = p.chromium.launch()
            try:
                h = b.new_page()
                h.goto(self.e.url)
                h.fill("input[type=password]", CLAVE)
                h.press("input[type=password]", "Enter")
                h.locator(".nota-estado", has_text=texto).first.wait_for(state="visible", timeout=15000)
                print("  motivo visible en la página: " + h.locator(".nota-estado", has_text=texto).first.inner_text())
            finally:
                b.close()

    def test(self):
        e = self.e
        cid = e.proponer({"vendedor": (100, pasos(["espera", "seguir"], ["escribe", "a.txt", "a"]))})
        tid = e.corrida(cid)["tareas"][0]["id"]
        e.guion(semana=72)
        e.vigilante()
        e.aprobar(cid)
        c = self.espera_visible(cid, "reserva semanal de 30%")
        self.assertEqual((c["estado"], e.lanzadas()), ("aprobada", []))
        self.en_navegador("reserva semanal de 30%")
        e.guion(semana=16)
        e.en_paso(tid)
        # a media tarea la ventana de 5 horas llega al tope, y se reinicia unos segundos después
        e.guion(cinco=85, reinicia_cinco=time.time() + 14)
        e.esperar(lambda: not e.vivos(tid), 12, "que la tarea se pause por el tope")
        c = self.espera_visible(cid, "tope de 80% en 5 horas")
        self.assertIn(c["estado"], ("aprobada", "corriendo"))
        self.assertEqual(c["tareas"][0]["estado"], "pausada")
        e.seguir()
        c = e.esperar_estado(cid, "terminada", "fallida", limite=30)
        self.assertEqual((c["estado"], c["motivo"], c["tareas"][0]["error"]), ("terminada", "", None), c)
        self.assertEqual(e.sesion(tid)["lanzamientos"], 2)
        self.assertFalse([x for x in c["eventos"] if "fallida" in x["tipo"] or x["tipo"] == "tarea_error"], c["eventos"])


class Escenario5(Base):
    """Dos fallas bloquean; se libera deteniendo y aprobando otra vez."""

    def corrida_que_falla(self):
        e = self.e
        cid = e.proponer({"vendedor": 100}, tareas=[
            {"agente": "vendedor", "titulo": "Uno", "encargo": pasos(["falla", "se rompió uno"])},
            {"agente": "vendedor", "titulo": "Dos", "encargo": pasos(["falla", "se rompió dos"])},
            {"agente": "vendedor", "titulo": "Tres", "encargo": pasos(["escribe", "a.txt", "a"])}])
        e.aprobar(cid)
        e.esperar(lambda: "Corrida {} detenida: Dos fallas seguidas".format(cid) in e.registro(), 20, "el bloqueo")
        return cid

    def termina_la_tercera(self, cid):
        c = self.e.esperar_estado(cid, "terminada", "fallida")
        self.assertEqual((c["estado"], [t["estado"] for t in c["tareas"]]), ("terminada", ["fallida", "fallida", "terminada"]), c)

    def test(self):
        e = self.e
        cid = self.corrida_que_falla()
        # tras aprobar, el servidor ignora el bloqueo 60 s: se adelanta el reloj de esa corrida
        e.sql("UPDATE corridas SET activada=activada-61 WHERE id=?", cid)
        c = e.esperar_estado(cid, "fallida")
        self.assertIn("Dos fallas seguidas", c["motivo"])
        self.assertIn("se rompió dos", c["motivo"])
        self.assertEqual(c["tareas"][2]["estado"], "pendiente")
        v = e.panel("GET", "/resumen")["vigilante"]
        self.assertEqual((v["estado"], "se rompió dos" in v["motivo"]), ("bloqueado", True), v)
        time.sleep(3)
        self.assertEqual(len(e.lanzadas()), 2)       # bloqueada: no sale la tercera
        e.reanudar(cid)
        self.termina_la_tercera(cid)
        # la otra forma: STOP mientras está bloqueada
        cid = self.corrida_que_falla()
        e.panel("POST", "/stop", motivo="")
        e.esperar(lambda: json.loads((e.tmp / "datos" / "estado.json").read_text())["corridas"][str(cid)]["vista_parada"],
                  10, "que el vigilante vea la corrida detenida")
        e.panel("POST", "/stop/quitar", clave=CLAVE)
        self.assertEqual(e.corrida(cid)["estado"], "detenida")
        e.reanudar(cid)
        self.termina_la_tercera(cid)


class Escenario6(Base):
    """Dependencia fallida, reparto agotado y entregas de otra corrida."""

    def test(self):
        e = self.e
        ve = lambda titulo, *p, **k: dict({"agente": "vendedor", "titulo": titulo, "encargo": pasos(*p)}, **k)
        # 6a. dependencia fallida
        uno = e.proponer({"vendedor": 100}, tareas=[
            ve("Falla", ["falla", "a propósito"]), ve("Bien", ["escribe", "bien.txt", "bien"]),
            ve("Con una", ["previas"], despues_de=[1, 2]), ve("Con ninguna", ["previas"], despues_de=[1])])
        e.aprobar(uno)
        c = e.esperar_estado(uno, "terminada", "fallida")
        t = self.tareas(uno)
        self.assertEqual({k: x["estado"] for k, x in t.items()},
                         {"Falla": "fallida", "Bien": "terminada", "Con una": "terminada", "Con ninguna": "cancelada"}, c)
        self.assertIn("sin gastar", t["Con ninguna"]["error"])
        s = e.sesion(t["Con una"]["id"])
        self.assertEqual(s["diario"]["previas"], {"{}/bien.txt".format(t["Bien"]["id"]): "bien"})
        self.assertIn("NO TERMINARON BIEN\n- Falla", s["entrada"])
        self.assertIsNone(e.sesion(t["Con ninguna"]["id"]))
        # 6b. quien gastó su parte cede el turno, y al final sale igual
        dos = e.proponer({"vendedor": 50, "producto": 50}, tareas=[
            ve("V1", ["gasta", 1000]), ve("V2", ["gasta", 10]),
            {"agente": "producto", "titulo": "P1", "encargo": pasos(["gasta", 10])},
            {"agente": "producto", "titulo": "P2", "encargo": pasos(["gasta", 10])}])
        e.aprobar(dos)
        self.assertEqual(e.esperar_estado(dos, "terminada", "fallida")["estado"], "terminada")
        self.assertEqual(self.entregadas(dos), ["V1", "P1", "P2", "V2"])
        # 6c. un servidor alterado ofrece la entrega de otra corrida: el vigilante la reconoce y no lanza nada
        tres = e.proponer({"vendedor": (100, pasos(["previas"]))})
        e.sql("UPDATE tareas SET corrida_id=? WHERE id=?", tres, t["Bien"]["id"])
        e.aprobar(tres)
        x = e.esperar(lambda: next((x for x in e.corrida(tres)["tareas"] if x["estado"] == "fallida"), None), 20, "el rechazo")
        self.assertIn("La entrega {} es de otra corrida".format(t["Bien"]["id"]), x["error"])
        self.assertIsNone(e.sesion(x["id"]))


class Escenario7(Base):
    """El MCP del agente desde dentro del aislamiento."""

    def test(self):
        e = self.e
        rutas = [str(e.tmp / x) for x in ("datos/estado.json", "token", "topes.json", "config.json", "repo")] + \
            ["/run/docker.sock", "/var/run/docker.sock", "/home", "/root"]
        cid = e.proponer({"vendedor": (100, pasos(
            ["mira", {"rutas": rutas, "puertos": [e.puerto]}], ["guarda_token"], ["mcp", "ver_mi_tarea", {}],
            ["mcp", "reportar_avance", {"texto": "Voy a la mitad"}], ["mcp", "dejar_nota", {"texto": "Nota de prueba"}],
            ["mcp", "leer_notas", {}], ["mcp", "pedir_aprobacion", {"que_y_por_que": "Permiso ficticio"}], ["espera", "seguir"],
            ["mcp", "ver_mi_tarea", {}], ["mcp", "entregar", {"resultado": "Entrega por MCP"}]))})
        e.aprobar(cid)
        tid = e.corrida(cid)["tareas"][0]["id"]
        e.en_paso(tid)
        pedido = e.panel("GET", "/resumen")["pedidos"][0]
        self.assertEqual(pedido["texto"], "Permiso ficticio")
        e.panel("POST", "/pedidos/{}".format(pedido["id"]), aprobado=True, respuesta="Adelante")
        e.seguir()
        c = e.esperar_estado(cid, "terminada", "fallida")
        self.assertEqual((c["estado"], c["tareas"][0]["resultado"]), ("terminada", "Entrega por MCP"), c)
        d = e.sesion(tid)["diario"]
        self.assertEqual(d["herramientas_mcp"], AGENTE)
        self.assertEqual({(n, codigo, bool(r.get("isError"))) for n, codigo, r in d["mcp"]}, {(n, 200, False) for n in AGENTE})
        self.assertIn("Adelante", json.dumps(d["mcp"][-2], ensure_ascii=False))
        self.assertEqual([n["texto"] for n in c["notas"]], ["Nota de prueba"])
        self.assertIn("Voy a la mitad", [x["texto"] for x in c["eventos"] if x["tipo"] == "avance"])
        # la única salida es el puente: ni el puerto publicado, ni internet, ni el MCP administrador
        self.assertEqual((d["ve"], d["puertos"], d["internet"], d["interfaces"], d["admin"]),
                         ([], {str(e.puerto): "cerrado"}, "cerrado", ["lo"], 401))
        # al terminar, su token deja de servir y no quedó en ningún registro
        self.rechaza(401, e.http, "POST", "/mcp/agente", {}, Authorization="Bearer " + d["token"])
        r = subprocess.run(["grep", "-rlF", d["token"], str(e.tmp / "datos")], stdout=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(r.stdout, "")


class Escenario8(Base):
    """En modo Manual nada arranca sin aprobación."""

    def nada(self, segundos=4):
        time.sleep(segundos)
        self.assertEqual((self.e.lanzadas(), (self.e.tmp / "claude_cfg" / "sesiones").exists()), ([], False))

    def test(self):
        e = self.e
        self.assertEqual(e.panel("GET", "/resumen")["modo"], "manual")
        cid = e.proponer({"vendedor": (100, pasos(["escribe", "a.txt", "a"]))})
        otra = e.admin("proponer_corrida", objetivo="Desde el MCP", perfil="codigo", agentes=[{"agente": "vendedor", "porcentaje": 100}])
        self.assertEqual(otra["estado"], "propuesta")
        self.nada()
        # ni pidiendo la tarea con el token del vigilante, ni con mala contraseña, ni sin CSRF, ni por MCP
        vig = {"Authorization": "Bearer " + e.secretos["TOKEN_VIGILANTE"]}
        self.assertIsNone(e.http("POST", "/api/vigilante/tareas/siguiente", {"corrida_id": cid}, **vig))
        self.rechaza(403, e.panel, "POST", "/corridas/{}/aprobar".format(cid), clave="otra-clave-cualquiera")
        self.rechaza(403, e.panel, "POST", "/corridas/{}/aprobar".format(cid))
        self.rechaza(403, e.http, "POST", "/api/panel/corridas/{}/aprobar".format(cid), {"clave": CLAVE})
        self.rechaza("MCP", e.admin, "aprobar", corrida_id=cid)
        self.rechaza(409, e.reanudar, cid)
        self.assertIn("no permite", self.rechaza(403, e.panel, "POST", "/configuracion", tipo="modo", cambio={"modo": "automatico"}, clave=CLAVE))
        self.nada()
        # aunque la base dijera Automático, topes.json lo impide en el equipo
        e.sql("UPDATE corridas SET config=json_set(config,'$.modo','automatico'), estado='aprobada', activada=0 WHERE id=?", otra["corrida_id"])
        e.esperar(lambda: "no está permitido en los topes" in e.registro(), 10, "que el vigilante rechace el modo")
        self.nada(2)
        e.panel("POST", "/corridas/{}/pausar".format(otra["corrida_id"]))
        e.aprobar(cid)
        self.assertEqual(e.esperar_estado(cid, "terminada", "fallida")["estado"], "terminada")
        self.assertEqual(e.lanzadas(), [str(e.corrida(cid)["tareas"][0]["id"])])


class Escenario9(Base):
    """Un modelo o herramienta que el equipo no acepta se rechaza al crear y nunca cuenta como falla."""

    def test(self):
        e = self.e
        acepta = e.panel("GET", "/resumen")["vigilante"]["acepta"]
        self.assertEqual(acepta, {"modelos": ["haiku", "sonnet", "opus"], "herramientas": ["Read", "Glob", "Grep", "Edit", "Write"],
                                  "repos": ["proyecto-ficticio"]})
        m = self.rechaza(422, e.proponer, {"programador": 100})
        self.assertIn("no acepta la herramienta Bash de «Programador»", m)
        self.assertIn("Bash", self.rechaza("MCP", e.admin, "proponer_corrida", objetivo="x", perfil="codigo"))
        e.panel("POST", "/configuracion", tipo="agente", cambio={"id": "producto", "modelo": "modelo-raro"})
        self.assertIn("modelo-raro", self.rechaza(422, e.proponer, {"producto": 100}))
        # aprobada con lo que había, y después el equipo deja de aceptar el modelo de las dos tareas
        cid = e.proponer({"vendedor": 100}, tareas=[{"agente": "vendedor", "titulo": x, "encargo": pasos(["escribe", "a", "a"])}
                                                    for x in ("Uno", "Dos")])
        e.parar_vigilante()
        e.config(modelos=["haiku"], modelo="haiku")
        e.vigilante()
        e.aprobar(cid)
        c = e.esperar(lambda: (lambda c: "no acepta el modelo «sonnet»" in c["motivo"] and c)(e.panel("GET", "/resumen")["corrida"]),
                      10, "el motivo en el panel")
        time.sleep(4)
        c = e.panel("GET", "/resumen")["corrida"]
        self.assertIn("no acepta el modelo «sonnet»", c["motivo"])
        self.assertEqual((c["estado"], [t["estado"] for t in c["tareas"]], e.lanzadas()), ("aprobada", ["pendiente"] * 2, []))
        self.assertNotIn("Tarea rechazada", e.registro())
        e.parar_vigilante()
        e.config()
        e.vigilante()
        self.assertEqual(e.esperar_estado(cid, "terminada", "fallida")["estado"], "terminada")


if __name__ == "__main__":
    que = sys.argv[1] if len(sys.argv) == 2 else ""
    if que == "compilar":
        compilar()
    elif que == "todos":
        unittest.main(argv=[sys.argv[0], "-v"])
    elif que.isdigit() and "Escenario" + que in globals():
        unittest.main(argv=[sys.argv[0], "-v", "Escenario" + que])
    else:
        sys.exit(__doc__)
