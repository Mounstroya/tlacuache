import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import configuracion  # noqa: E402
import proceso  # noqa: E402
import uso  # noqa: E402
import vigilante as vig  # noqa: E402
from cliente import Cliente  # noqa: E402

SES = "11111111-2222-4333-8444-555555555555"
AHORA = 1798360740.0   # 27 dic 2026, 08:39 UTC
TEXTO = ("You are currently using your subscription to power your Claude Code usage\n\n"
         "Current session: 4% used · 3h 24m of 5h · resets Dec 27, 9:30am (UTC)\n"
         "Current week (all models): 16% used · day 5 of 7 · resets Dec 29, 10pm (UTC)\n"
         "Current week (Fable): 4% used · resets Dec 29, 10pm (UTC)\n")
TOPES = {"reserva_semanal": 30, "tope_cinco_horas": 80, "max_turnos": 60, "max_minutos": 45,
         "max_paralelo": 1, "automatico_permitido": False, "lectura_max_segundos": 300}


def salida(texto=TEXTO, **k):
    return json.dumps(dict({"type": "result", "is_error": False, "num_turns": 0, "total_cost_usd": 0,
                            "result": texto}, **k))


def evento(cinco=0.04, semana=0.16, r5=1798363800, r7=1798581600, **k):
    return dict({"unifiedWindows": {"five_hour": {"utilization": cinco, "resetsAt": r5},
                                    "seven_day": {"utilization": semana, "resetsAt": r7}},
                 "isUsingOverage": False}, **k)


class Lectura(unittest.TestCase):
    def test_semana_recien_abierta_y_reinicio_de_otro_anio(self):
        """Lo que mostró Claude Code el 29 dic al empezar la semana: sin «day 1 of 7» y con el año."""
        ahora = datetime(2026, 12, 29, 22, 34, tzinfo=timezone.utc).timestamp()
        t = (uso.LINEA_PLAN + "\n\nCurrent session: 58% used · 4h 54m of 5h · resets Dec 29, 10:40pm (UTC)\n"
             "Current week (all models): 0% used · resets Jan 5, 2027, 10pm (UTC)\n")
        esperado = int(datetime(2027, 1, 5, 22, tzinfo=timezone.utc).timestamp())
        self.assertEqual(uso.analizar_usage(salida(t), ahora)["semanal"], {"usado": 0.0, "reinicia": esperado})
        self.assertEqual(uso.analizar_usage(salida(t.replace(", 2027,", ",")), ahora)["semanal"]["reinicia"], esperado)
        for malo in ("Jan 5, 2028, 10pm", "Jan 5, 2026, 10pm", "Jan 5, 27, 10pm", "Jan 5 2027, 10pm"):
            with self.assertRaises(uso.LecturaInvalida):
                uso.analizar_usage(salida(t.replace("Jan 5, 2027, 10pm", malo)), ahora)

    def test_ventana_recien_abierta(self):
        """Al empezar una ventana, /usage no dice cuánto lleva; el porcentaje y el reinicio siguen siendo obligatorios."""
        d = uso.analizar_usage(salida(TEXTO.replace("3h 24m of 5h · ", "")), AHORA)
        self.assertEqual(d, uso.analizar_usage(salida(), AHORA))
        for malo in ("4% used · 3h 24m of 5h", "4% used", "4% used ·  · resets Dec 27, 9:30am (UTC)", "resets Dec 27, 9:30am (UTC)"):
            with self.assertRaises(uso.LecturaInvalida):
                uso.analizar_usage(salida(TEXTO.replace("4% used · 3h 24m of 5h · resets Dec 27, 9:30am (UTC)", malo, 1)), AHORA)

    def test_formato_real(self):
        r = uso.analizar_usage(salida(), AHORA)
        self.assertEqual(r["cinco_horas"], {"usado": 4.0, "reinicia": 1798363800})
        self.assertEqual(r["semanal"], {"usado": 16.0, "reinicia": 1798581600})

    def test_cambio_de_anio_y_mediodia(self):
        t = TEXTO.replace("Dec 27, 9:30am", "Jan 1, 12am").replace("Dec 29, 10pm", "Jan 3, 12pm")
        r = uso.analizar_usage(salida(t), 1798754400)   # 31 dic 2026, 22:00
        self.assertEqual(r["cinco_horas"]["reinicia"], 1798761600)
        self.assertEqual(r["semanal"]["reinicia"], 1798977600)

    def test_sin_ventana_abierta(self):
        t = TEXTO.replace("4% used · 3h 24m of 5h · resets Dec 27, 9:30am (UTC)", "0% used", 1)
        self.assertEqual(uso.analizar_usage(salida(t), AHORA)["cinco_horas"], {"usado": 0.0, "reinicia": None})

    def test_formatos_raros(self):
        raros = [TEXTO.replace("(UTC)", "(America/Mexico_City)"), TEXTO.replace("4% used", "4.5% used"),
                 TEXTO.replace("4% used", "104% used"), TEXTO.replace("Current session", "Session"),
                 TEXTO.replace("resets Dec 27", "resets Ene 27"), TEXTO.replace("of 5h", "of 6h"),
                 TEXTO.replace("Dec 27, 9:30am", "Dec 28, 9:30am"), TEXTO.replace("9:30am", "13:30am"),
                 TEXTO + "Current session: 5% used\n", TEXTO.replace("subscription", "overages"), ""]
        for t in raros:
            with self.subTest(t[:120]), self.assertRaises(uso.LecturaInvalida):
                uso.analizar_usage(salida(t), AHORA)
        for s in ("no json", "[]", salida(is_error=True), salida(total_cost_usd=0.01), salida(num_turns=1)):
            with self.subTest(s[:40]), self.assertRaises(uso.LecturaInvalida):
                uso.analizar_usage(s, AHORA)

    def test_eventos_raros(self):
        self.assertEqual(uso.analizar_evento(evento())["semanal"]["usado"], 16)
        for e in (None, {}, evento(cinco=40), evento(cinco="4"), evento(cinco=True), evento(r5=1798363800000),
                  evento(isUsingOverage="no"), {"unifiedWindows": {"five_hour": {"utilization": 0, "resetsAt": 2e9}}}):
            with self.subTest(str(e)), self.assertRaises(uso.LecturaInvalida):
                uso.analizar_evento(e)

    def medidor(self):
        m = uso.Medidor({}, reloj=lambda: self.t)
        self.t, m.plan = AHORA, "max_5x"
        m.consulta, m.error_consulta = (AHORA, uso.analizar_usage(salida(), AHORA)), None
        return m

    def test_fuentes_y_antiguedad(self):
        m = self.medidor()
        self.assertTrue(m.uso(300)[0]["confiable"])
        m.recibir_evento(evento(cinco=0.07))
        self.assertEqual((m.uso(300)[0]["confiable"], m.uso(300)[0]["cinco_horas"]["usado"]), (True, 7))
        m.recibir_evento(evento(cinco=0.0701))
        self.assertIn("3 puntos", m.uso(300)[1])
        m.recibir_evento(evento(r7=1798581600 + 86400))
        self.assertIn("reinicio", m.uso(300)[1])
        m.recibir_evento({"otra": "cosa"})
        self.assertFalse(m.uso(300)[0]["confiable"])
        m = self.medidor()
        self.t += 301
        self.assertIn("más de 300", m.uso(300)[1])

    def test_ventana_vencida_no_cuenta(self):
        m = self.medidor()
        m.consulta = (1798363790, m.consulta[1])
        self.t = 1798363810
        self.assertFalse(m.uso(300)[0]["confiable"])

    def test_uso_extra_y_topes(self):
        m = self.medidor()
        self.assertIsNone(uso.motivo_de_tope(*m.uso(300), topes=TOPES))
        m.recibir_evento(evento(isUsingOverage=True))
        self.assertEqual(uso.motivo_de_tope(*m.uso(300), topes=TOPES)[0], "uso_extra")
        for cinco, semana, frena in ((79, 69, False), (80, 0, True), (0, 70, True)):
            u = {"uso_extra": False, "confiable": True, "cinco_horas": {"usado": cinco}, "semanal": {"usado": semana}}
            self.assertEqual(bool(uso.motivo_de_tope(u, None, TOPES)), frena)


class Configuracion(unittest.TestCase):
    def test_gana_lo_mas_estricto(self):
        c = configuracion.combinar_topes
        r = c(TOPES, {"reserva_semanal": 50, "tope_cinco_horas": 90, "topes": {"max_turnos": 10}})
        self.assertEqual((r["reserva_semanal"], r["tope_cinco_horas"], r["max_turnos"]), (50, 80, 10))
        self.assertFalse(c(TOPES, {"automatico_permitido": True})["automatico_permitido"])
        for malo in ({"max_turnos": "10"}, {"reserva_semanal": -1}, {"max_minutos": float("nan")}, {"topes": 3}):
            with self.subTest(malo), self.assertRaises(configuracion.ErrorConfiguracion):
                c(TOPES, malo)

    def test_url(self):
        for u, ok in (("http://127.0.0.1:80", True), ("http://100.64.1.2:9", True), ("https://a.example", True),
                      ("http://a.example", False), ("http://8.8.8.8", False), ("ftp://127.0.0.1", False),
                      ("https://u:p@a.example", False)):
            self.assertEqual(configuracion._url_segura(u), ok, u)

    def test_ejemplos_validos(self):
        configuracion.cargar_config(RAIZ / "config.ejemplo.json")
        configuracion.cargar_topes(RAIZ / "topes.ejemplo.json")


class ServidorFalso:
    def __init__(self):
        self.parar, self.caido, self.tareas, self.eventos, self.latidos = False, False, [], [], 0
        self.corrida = {"id": 1, "estado": "aprobada", "config": {}}
        self.lento, self.perder, self.mcp = False, 0, []
        yo = self

        class M(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def responder(self, dato, codigo=200):
                b = json.dumps(dato).encode()
                self.send_response(codigo)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                self.responder({"repos": [{"nombre": "proyecto"}]})

            def do_POST(self):
                cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if yo.lento and self.path.endswith("/latido"):      # contesta a cuentagotas, sin acabar
                    self.send_response(200)
                    self.send_header("Content-Length", "100000")
                    self.end_headers()
                    try:
                        while yo.lento:
                            self.wfile.write(b" ")
                            time.sleep(0.05)
                    except OSError:
                        pass
                    return
                if self.path == "/mcp/agente":
                    yo.mcp.append(self.headers["Authorization"])
                    return self.responder({"ok": True})
                if yo.caido or self.headers["Authorization"] != "Bearer " + "v" * 32:
                    return self.responder({}, 503)
                if self.path.endswith("/latido"):
                    yo.latidos += 1
                    yo.ultimo = cuerpo
                    return self.responder({"parar": yo.parar, "motivo": "prueba", "corrida": yo.corrida, **yo.extra})
                if self.path.endswith("/siguiente"):
                    yo.pedido = cuerpo
                    return self.responder(yo.tareas.pop(0) if yo.tareas else None)
                yo.eventos.append(dict(cuerpo, tarea=self.path.split("/")[-2]))
                if yo.perder:       # lo recibió, pero la respuesta se pierde
                    yo.perder -= 1
                    return self.responder({}, 503)
                self.responder({})

        self.extra = {}
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), M)
        self.url = "http://127.0.0.1:{}".format(self.http.server_port)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def cerrar(self):
        self.http.shutdown()
        self.http.server_close()


class Rapido(vig.Tiempos):
    latido, gracia, ciclo, espera, avance = 0.1, 1, 0.05, 0.1, 0.3


class SinAvance(Rapido):
    """Para comprobar la lista exacta de eventos sin depender de cuánto tarde el equipo."""
    avance = 3600


def vivo(pid):
    try:
        return Path("/proc/{}/stat".format(pid)).read_text().split(")")[1].split()[0] != "Z"
    except OSError:
        return False


class Tareas(unittest.TestCase):
    aislamiento = "ninguno"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        shutil.copy(str(RAIZ / "pruebas" / "claude_falso.py"), str(self.bin / "claude"))
        self.guion()
        (self.tmp / "topes.json").write_text(json.dumps(TOPES))
        (self.tmp / "claude_cfg").mkdir()
        self.repo = self.tmp / "original"
        self.srv = ServidorFalso()
        self.addCleanup(self.srv.cerrar)
        (self.tmp / "c.json").write_text(json.dumps({
            "servidor_url": self.srv.url, "archivo_token": "t", "archivo_topes": "topes.json", "carpeta_datos": "datos",
            "claude": str(self.bin / "claude"), "carpeta_claude": str(self.tmp / "claude_cfg"),
            "aislamiento": self.aislamiento, "modo_pruebas": True, "rutas_solo_lectura": [str(self.bin)],
            "repos": {"proyecto": {"ruta": str(self.repo)}}}))
        self.cfg = configuracion.cargar_config(self.tmp / "c.json")
        mock.patch("builtins.print").start()
        self.addCleanup(mock.patch.stopall)
        proceso.adoptar_huerfanos()
        self.v = self.nuevo()

    def nuevo(self):
        v = vig.Vigilante(self.cfg, Cliente(self.srv.url, "v" * 32), tiempos=Rapido)
        v.latido.start()
        self.addCleanup(v.latido.fin.set)
        self.esperar(lambda: v.latido.respuesta)
        return v

    def guion(self, **k):
        (self.bin / "guion.json").write_text(json.dumps(k))

    def esperar(self, f, limite=10):
        fin = time.time() + limite
        while time.time() < fin:
            if f():
                return
            time.sleep(0.02)
        self.fail("no ocurrió a tiempo")

    def tarea(self, **k):
        t = dict({"id": 7, "agente": "vendedor", "titulo": "T", "instrucciones": "haz algo secreto", "modelo": "haiku",
                  "herramientas": ["Read", "Write"], "repo": None, "max_turnos": 5, "max_minutos": 5,
                  "sesion_id": None, "token_agente": "tok-agente-123"}, **k)
        self.srv.tareas.append(t)
        return self.v.datos / "trabajo" / str(t["id"])

    def llamada(self, tid=7):
        return json.loads((self.bin / "llamada.json").read_text())

    def tipos(self):
        return [e["tipo"] for e in self.srv.eventos]

    def en_marcha(self, carpeta):
        """Lanza paso() en otro hilo y espera a que la tarea tenga hijos."""
        h = threading.Thread(target=self.v.paso)
        h.start()
        self.addCleanup(h.join)
        self.esperar(lambda: (carpeta / "hijos").exists() and (carpeta / "hijos").read_text().count(" "))
        return h

    def test_tarea_completa(self):
        self.v.t = SinAvance
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk", "ANTHROPIC_AUTH_TOKEN": "x",
                                          "ANTHROPIC_BASE_URL": "http://x", "CLAUDE_CODE_USE_BEDROCK": "1",
                                          "CLAUDE_CODE_USE_VERTEX": "1", "ANTHROPIC_FOUNDRY_API_KEY": "x"}):
            self.tarea()
            self.assertTrue(self.v.paso())
        self.assertEqual(self.tipos(), ["inicio", "fin"])
        f = self.srv.eventos[-1]
        self.assertEqual((f["archivos"], f["tokens"], f["turnos"], f["sesion_id"]), (["llamada.json", "texto.txt"], 30, 2, SES))
        self.assertTrue(f["uso_antes"]["confiable"])
        self.assertNotIn("tok-agente-123", json.dumps(self.srv.eventos))
        ll = self.llamada()
        self.assertFalse([k for k in ll["env"] if k.startswith("ANTHROPIC") or "BEDROCK" in k or "VERTEX" in k])
        a = ll["argv"]
        self.assertNotIn("tok-agente-123", " ".join(a))
        self.assertNotIn("secreto", " ".join(a))
        self.assertIn("secreto", ll["stdin"])
        self.assertFalse({"--bare", "--dangerously-skip-permissions"} & set(a))
        for k, x in (("--permission-mode", "dontAsk"), ("--permission-prompts", "none"), ("--setting-sources", ""),
                     ("--tools", "Read,Write"), ("--max-turns", "5")):
            self.assertEqual(a[a.index(k) + 1], x)
        self.assertIn("--strict-mcp-config", a)
        for r in self.v.datos.rglob("*"):
            if r.is_file() and r.name != "llamada.json":
                self.assertNotIn(b"tok-agente-123", r.read_bytes(), str(r))

    def test_no_arranca(self):
        casos = [("topes", dict(semana=70), {}), ("cinco", dict(cinco=80), {}), ("formato", dict(texto_usage="hola"), {}),
                 ("corrida", {}, {"config": {"reserva_semanal": 90}}), ("auto", {}, {"config": {"modo": "automatico"}}),
                 ("pausada", {}, {"estado": "pausada"})]
        for nombre, g, c in casos:
            with self.subTest(nombre):
                self.guion(**g)
                self.srv.corrida = dict({"id": 1, "estado": "aprobada", "config": {}}, **c)
                n = self.srv.latidos
                self.esperar(lambda: self.srv.latidos > n + 1)
                self.v.medidor.consulta = None
                self.srv.tareas = []
                self.tarea()
                self.assertFalse(self.v.paso())
                self.assertEqual(len(self.srv.tareas), 1)
        self.assertFalse((self.bin / "llamada.json").exists())

    def test_topes_incompletos(self):
        (self.tmp / "topes.json").write_text("{}")
        self.tarea()
        self.assertFalse(self.v.paso())

    def test_paro_mata_a_todos_los_hijos(self):
        self.guion(modo="terco")
        c = self.tarea()
        h = self.en_marcha(c)
        hijos = (c / "hijos").read_text().split()
        self.assertTrue(all(map(vivo, hijos)))
        self.srv.parar = True
        h.join(10)
        self.assertFalse(h.is_alive())
        self.assertFalse(any(map(vivo, hijos)))
        self.assertEqual(self.tipos()[-1], "pausa")
        self.assertEqual(self.v.estado["corridas"].get("1", {}).get("fallas", 0), 0)

    def test_cada_carril_lleva_su_estado_y_lee_las_fichas_de_los_demas(self):
        (self.tmp / "topes.json").write_text(json.dumps(dict(TOPES, max_paralelo=2)))
        otro = vig.Vigilante(self.cfg, Cliente(self.srv.url, "v" * 32), tiempos=Rapido, carril=1)
        otro.latido.start()
        self.addCleanup(otro.latido.fin.set)
        self.esperar(lambda: otro.latido.respuesta)
        self.assertEqual(otro.armar_latido()["carril"], 1)
        self.tarea()
        self.assertTrue(otro.paso())
        self.assertNotIn("7", self.v.estado["tareas"])
        self.assertEqual(self.v.ficha_de("7")["estado"], "terminada")
        self.assertTrue((self.v.datos / "entregas" / "7").is_dir())
        (self.tmp / "topes.json").write_text(json.dumps(TOPES))
        self.assertIn("max_paralelo", otro.freno()[1])      # bajar el número lo detiene sin reiniciar nada

    def test_a_fondo_solo_afloja_lo_que_permite_el_archivo_y_mientras_dura(self):
        fondo = {"reserva_semanal": 3, "tope_cinco_horas": 97}
        for permiso, hasta, reserva in ((fondo, time.time() + 60, 3), (fondo, time.time() - 1, 30), (fondo, None, 30), (None, time.time() + 60, 30)):
            duros = dict(TOPES, **({"a_fondo": permiso} if permiso else {}))
            r = configuracion.topes_de_ahora(duros, hasta)
            self.assertEqual((r["reserva_semanal"], "a_fondo" in r), (reserva, False))
        for malo in ({"reserva_semanal": 0, "tope_cinco_horas": 97}, {"reserva_semanal": 3, "tope_cinco_horas": 100}, {"reserva_semanal": 3}, 5):
            (self.tmp / "topes.json").write_text(json.dumps(dict(TOPES, a_fondo=malo)))
            with self.subTest(malo), self.assertRaises(configuracion.ErrorConfiguracion):
                configuracion.cargar_topes(self.tmp / "topes.json")

    LLAVE = "sk-ant-api03-" + "x" * 40

    def con_creditos(self, semana=75, tope=(1, 2, 3), **guion):
        """Plan en su tope, créditos permitidos en el equipo y encendidos en el panel."""
        llave = self.tmp / "llave"
        llave.write_text(self.LLAVE + "\n")
        llave.chmod(0o600)
        self.cfg["archivo_llave_api"] = str(llave)
        (self.tmp / "topes.json").write_text(json.dumps(dict(TOPES, creditos=dict(zip(("usd_tarea", "usd_dia", "usd_total"), tope)))))
        self.guion(**dict({"semana": semana, "ev_semana": semana, "api": "ANTHROPIC_API_KEY", "costo": 0.25}, **guion))
        self.srv.extra = {"creditos": True}
        self.v = self.nuevo()

    def cuenta(self):
        return self.v.creditos.resumen({"usd_tarea": 1, "usd_dia": 2, "usd_total": 3})

    def test_creditos_entran_solo_cuando_el_plan_llega_a_su_tope(self):
        self.con_creditos()
        self.tarea()
        self.assertTrue(self.v.paso())
        ll = self.llamada()
        self.assertEqual(ll["env"]["ANTHROPIC_API_KEY"], self.LLAVE)
        self.assertEqual(ll["argv"][ll["argv"].index("--max-budget-usd") + 1], "1.0000")
        self.assertNotIn(self.LLAVE, " ".join(ll["argv"]))
        self.assertEqual((self.srv.eventos[-1]["tipo"], self.cuenta()["total"], self.v.pagando), ("fin", 0.25, False))
        for f in self.v.datos.rglob("*"):       # ni en los registros ni en la cuenta
            if f.is_file() and f.name != "llamada.json":
                self.assertNotIn(self.LLAVE.encode(), f.read_bytes(), f)
        self.con_creditos(semana=16, api="none")
        self.tarea(id=8)
        self.assertTrue(self.v.paso())
        self.assertNotIn("ANTHROPIC_API_KEY", self.llamada(8)["env"])
        self.assertNotIn("--max-budget-usd", self.llamada(8)["argv"])
        self.assertEqual(self.cuenta()["total"], 0.25)

    def test_sin_las_tres_cosas_no_se_gasta(self):
        for quitar in ("interruptor", "llave", "permiso", "abierta"):
            with self.subTest(quitar):
                self.con_creditos()
                if quitar == "interruptor":
                    self.srv.extra = {}
                    self.v = self.nuevo()
                elif quitar == "llave":
                    self.cfg["archivo_llave_api"] = None
                    self.v = self.nuevo()
                elif quitar == "permiso":
                    (self.tmp / "topes.json").write_text(json.dumps(TOPES))
                else:
                    (self.tmp / "llave").chmod(0o644)
                self.tarea()
                self.assertFalse(self.v.paso())
                self.assertIn("Semana en 75%", self.v.situacion["motivo"])
                self.assertFalse((self.bin / "llamada.json").exists())
                self.srv.tareas.clear()

    def test_creditos_con_lectura_dudosa_tampoco_arranca(self):
        self.con_creditos(texto_usage="otra cosa")
        self.tarea()
        self.assertFalse(self.v.paso())
        self.assertFalse((self.bin / "llamada.json").exists())

    def test_creditos_respetan_el_dia_y_el_total(self):
        self.con_creditos(tope=(1, 2, 2), costo=0.7)
        for n, sigue in ((7, True), (8, True), (9, False)):     # al tercero ya no le cabe una tarea completa
            self.tarea(id=n)
            self.assertEqual(self.v.paso(), sigue)
        self.assertEqual(self.cuenta()["total"], 1.4)

    def test_si_no_se_sabe_el_costo_cuenta_el_tope(self):
        self.con_creditos(costo=None)
        self.tarea()
        self.v.paso()
        self.assertEqual(self.cuenta()["total"], 1)
        self.v.creditos.apartar("8", {"usd_tarea": 1, "usd_dia": 5, "usd_total": 5})     # se cayó a media tarea
        self.v.estado.update(en_curso="8", tareas={"8": {"sesion_id": None, "turnos": 0, "minutos": 0}})
        self.assertEqual(self.cuenta()["total"], 2)
        self.v.recuperar()
        self.assertEqual((self.cuenta()["total"], self.v.creditos._leer()["apartado"]), (2, {}))

    def test_la_llave_equivocada_es_grave_en_los_dos_sentidos(self):
        for semana, api in ((75, "none"), (16, "ANTHROPIC_API_KEY")):
            self.con_creditos(semana=semana, api=api)
            self.tarea()
            self.v.paso()
            self.assertIn("apiKeySource", self.srv.eventos[-1]["error"])
            self.v.estado["corridas"] = {}

    def test_apagar_los_creditos_detiene_la_tarea(self):
        self.con_creditos(modo="cuelga")
        h = self.en_marcha(self.tarea())
        self.assertTrue(self.v.pagando)
        self.srv.extra = {}
        h.join(15)
        self.assertEqual(self.srv.eventos[-1]["tipo"], "pausa")
        self.assertIn("apagaron los créditos", self.srv.eventos[-1]["error"])
        self.assertEqual(self.cuenta()["total"], 1)

    def test_el_plan_llega_al_tope_a_media_tarea_y_sigue_con_creditos(self):
        self.con_creditos(semana=16, ev_semana=75, api="none", modo="cuelga")
        carpeta = self.tarea()
        self.assertTrue(self.v.paso())
        self.assertEqual(self.srv.eventos[-1]["tipo"], "pausa")     # no cambia de cuenta a la mitad
        self.assertEqual(self.cuenta()["total"], 0)
        self.guion(semana=75, ev_semana=75, api="ANTHROPIC_API_KEY", costo=0.1)
        self.v.medidor.leer()
        self.tarea(sesion_id=SES)
        self.assertTrue(self.v.paso())
        ll = self.llamada()
        self.assertNotIn("--resume", ll["argv"])
        self.assertIn("ya estaba empezada", (self.v.datos / "privada" / "7" / "encargo.txt").read_text(encoding="utf-8"))
        self.assertTrue((carpeta / "hijos").exists())       # conserva lo avanzado
        self.assertEqual((self.srv.eventos[-1]["tipo"], self.cuenta()["total"]), ("fin", 0.1))

    def test_la_llave_que_llega_del_panel(self):
        self.con_creditos()
        nueva, puesta = "sk-ant-api03-" + "y" * 40 + "WXYZ", self.v.datos / "llave_api"
        self.srv.extra = {"creditos": True, "llave_api": "mal"}
        n = self.srv.latidos
        self.esperar(lambda: self.srv.latidos > n + 1)
        self.assertFalse(puesta.exists())
        self.srv.extra = {"creditos": True, "llave_api": nueva}
        self.esperar(lambda: (self.srv.ultimo.get("creditos") or {}).get("llave") == "WXYZ")
        self.srv.extra = {"creditos": True}
        self.assertEqual((puesta.stat().st_mode & 0o777, self.v.creditos.llave()), (0o600, nueva))
        self.assertNotIn(nueva, json.dumps(self.srv.ultimo) + json.dumps(self.v.latido.respuesta) + (self.v.datos / "vigilante.log").read_text())
        self.tarea()
        self.assertTrue(self.v.paso())
        self.assertEqual(self.llamada()["env"]["ANTHROPIC_API_KEY"], nueva)
        puesta.unlink()     # sin topes en dólares, este equipo no acepta llaves
        (self.tmp / "topes.json").write_text(json.dumps(TOPES))
        self.v.recibir_llave(nueva)
        self.assertFalse(puesta.exists())

    def test_topes_de_creditos_mal_escritos(self):
        bien = {"usd_tarea": 1, "usd_dia": 2, "usd_total": 3}
        for malo in (5, {}, dict(bien, usd_tarea=3), dict(bien, usd_dia=4), dict(bien, usd_tarea=0), dict(bien, usd_dia="2"),
                     dict(bien, usd_total=float("inf")), dict(bien, otra=1), dict(bien, usd_tarea=True)):
            (self.tmp / "topes.json").write_text(json.dumps(dict(TOPES, creditos=malo)))
            with self.subTest(malo), self.assertRaises(configuracion.ErrorConfiguracion):
                configuracion.cargar_topes(self.tmp / "topes.json")
        (self.v.datos / "creditos.json").write_text("roto")     # sin la cuenta no se gasta
        self.assertFalse(self.v.creditos.resumen(bien)["listo"])

    def test_carriles_abre_cierra_y_repone(self):
        (self.tmp / "topes.json").write_text(json.dumps(dict(TOPES, max_paralelo=2)))
        c = vig.Carriles(self.cfg, "x", [sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(lambda: [p.kill() or p.wait() for p in c.abiertos.values()])
        self.assertIsNone(c.paso())
        self.assertEqual(sorted(c.abiertos), [0, 1])
        (self.tmp / "topes.json").write_text(json.dumps(TOPES))
        c.paso()
        self.esperar(lambda: c.abiertos[1].poll() is not None)
        c.paso()
        self.assertEqual(sorted(c.abiertos), [0])
        c.abiertos[0].kill()
        self.esperar(lambda: c.abiertos[0].poll() is not None)
        self.assertTrue(c.paso())       # sin el principal no hay vigilante: que systemd lo levante

    def test_la_salida_solo_lleva_la_rama(self):
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / "a.txt").write_text("a")
        self.git("add", "a.txt")
        self.git("commit", "-qm", "uno")
        salida = self.tmp / "salida"
        salida.mkdir()
        self.cfg["carpeta_salida"] = str(salida)
        self.tarea(repo="proyecto")
        self.v.paso()
        self.assertEqual([(r.name, oct(r.stat().st_mode & 0o777)) for r in salida.iterdir()], [("7.bundle", "0o640")])

    def test_stop_cierra_limpio_y_se_retoma(self):
        self.guion(modo="cuelga")
        c = self.tarea()
        h = self.en_marcha(c)
        (self.v.datos / "STOP").touch()
        h.join(10)
        self.assertTrue((c / "interrumpido").exists())
        self.assertEqual(self.tipos()[-1], "pausa")
        self.assertEqual(self.srv.eventos[-1]["sesion_id"], SES)
        self.tarea(sesion_id=SES)
        self.assertFalse(self.v.paso())         # STOP sigue puesto
        (self.v.datos / "STOP").unlink()
        self.guion()
        self.v = self.nuevo()                   # también sobrevive a un reinicio
        self.assertTrue(self.v.paso())
        a = self.llamada()["argv"]
        self.assertEqual(a[a.index("--resume") + 1], SES)
        self.assertEqual(a[a.index("--max-turns") + 1], "4")   # descuenta el turno ya usado
        self.assertTrue((c / "interrumpido").exists())
        self.assertEqual(self.tipos()[-1], "fin")

    def test_latidos_caidos(self):
        self.guion(modo="cuelga")
        c = self.tarea()
        h = self.en_marcha(c)
        self.srv.caido = True
        h.join(10)
        self.assertFalse(h.is_alive())
        self.assertFalse(any(map(vivo, (c / "hijos").read_text().split())))
        self.assertNotIn("pausa", self.tipos())
        self.srv.caido = False                  # al volver recibe lo pendiente
        self.esperar(lambda: "pausa" in self.tipos())
        self.assertIn("no responde", self.srv.eventos[-1]["error"])

    def test_latido_con_formato_raro_cuenta_como_falla(self):
        self.srv.parar = "no"
        self.esperar(lambda: self.v.latido.fallas >= 3)
        self.assertIsNotNone(self.v.freno())

    def test_topes_durante_la_tarea(self):
        for g, texto in ((dict(ev_cinco=81, cinco=79), "5 horas"), (dict(ev_semana=20), "3 puntos")):
            with self.subTest(texto):
                self.srv.eventos.clear()
                self.v.medidor.evento = self.v.medidor.consulta = None
                self.guion(modo="cuelga", **g)
                self.tarea()
                self.v.paso()
                self.v.buzon.enviar()
                self.assertEqual(self.tipos()[-1], "pausa")
                self.assertIn(texto, self.srv.eventos[-1]["error"])

    def test_alarmas_graves_detienen_la_corrida(self):
        for g, texto in ((dict(extra=True), "crédito extra"), (dict(api="ANTHROPIC_API_KEY"), "apiKeySource"),
                         (dict(tools_extra=["Bash"]), "fuera de la lista")):
            for modo in ("cuelga", "normal"):
                with self.subTest(texto + modo):
                    self.srv.eventos.clear()
                    self.v.estado["corridas"].clear()
                    self.v.estado["tareas"].clear()
                    self.v.medidor.evento = None
                    self.guion(modo=modo, **g)
                    self.tarea()
                    self.v.paso()
                    self.v.buzon.enviar()
                    self.assertEqual(self.tipos()[-1], "error")
                    self.assertIn(texto, self.srv.eventos[-1]["error"])
                    self.assertTrue(self.v.estado["corridas"]["1"]["bloqueada"])

    def test_dos_fallas_detienen_y_reaprobar_libera(self):
        self.guion(modo="error")
        for i in (1, 2, 3):
            self.tarea(id=i)
        self.assertTrue(self.v.paso())
        self.assertTrue(self.v.paso())
        self.assertFalse(self.v.paso())
        self.assertEqual(len(self.srv.tareas), 1)
        self.assertEqual(self.tipos().count("error"), 2)
        for estado, corre in (("detenida", False), ("aprobada", True)):
            self.srv.corrida = dict(self.srv.corrida, estado=estado)
            self.esperar(lambda: self.v.latido.corrida()["estado"] == estado)
            self.assertEqual(self.v.paso(), corre)

    def test_tiempo_agotado(self):
        self.guion(modo="cuelga")
        self.tarea(max_minutos=0.01)
        self.v.paso()
        self.v.buzon.enviar()
        self.assertEqual(self.tipos()[-1], "error")
        self.assertIn("tiempo", self.srv.eventos[-1]["error"])

    def test_tope_de_turnos_corta_lo_que_sigue_corriendo(self):
        self.guion(modo="cuelga", mensajes=9)
        self.tarea(max_turnos=5)
        self.v.paso()
        self.v.buzon.enviar()
        self.assertEqual(self.tipos()[-1], "error")
        self.assertIn("turnos", self.srv.eventos[-1]["error"])

    def test_terminar_bien_no_cuenta_como_exceso(self):
        self.guion(turnos=80, demora=2)
        self.tarea(max_turnos=5)
        self.v.paso()
        self.v.buzon.enviar()
        self.assertEqual(self.tipos()[-1], "fin")

    def test_tareas_rechazadas_sin_lanzar(self):
        for k in (dict(herramientas=["Read", "Agent"]), dict(herramientas=["Bash"]), dict(repo="otro"),
                  dict(modelo="--bare"), dict(id="../x"), dict(sesion_id="--resume"), dict(max_turnos=0)):
            with self.subTest(k):
                self.v.estado["corridas"].clear()
                self.tarea(**k)
                self.v.paso()
        self.assertFalse((self.bin / "llamada.json").exists())

    def test_bash_pide_socat(self):
        cfg = dict(self.cfg, herramientas=["Bash"], aislamiento="bwrap")
        t = {"id": 1, "titulo": "t", "instrucciones": "i", "token_agente": "tok-agente-123", "herramientas": ["Bash"],
             "modelo": "haiku", "max_turnos": 1, "max_minutos": 1}
        with mock.patch("shutil.which", return_value=None), self.assertRaisesRegex(vig.ErrorTarea, "socat"):
            vig.validar_tarea(t, cfg, set())

    def git(self, *a, cwd=None):
        return subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@a"] + list(a), check=True,
                              cwd=str(cwd or self.repo), stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode()

    def test_repo_entrega_bundle_sin_tocar_el_original(self):
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / "a.txt").write_text("a")
        (self.repo / ".env").write_text("SECRETO")
        self.git("add", "a.txt")
        self.git("commit", "-qm", "uno")
        antes = {str(r): (r.stat().st_mtime_ns, r.read_bytes()) for r in self.repo.rglob("*") if r.is_file()}
        self.guion(trampa=True)
        c = self.tarea(repo="proyecto")
        self.v.paso()
        self.v.buzon.enviar()
        f = self.srv.eventos[-1]
        self.assertEqual((f["tipo"], f["rama"], f["archivos"]), ("fin", "agente/7", ["entrega.bundle", "cambios.patch"]), f)
        self.assertEqual(antes, {str(r): (r.stat().st_mtime_ns, r.read_bytes()) for r in self.repo.rglob("*") if r.is_file()})
        self.assertEqual(self.git("remote", cwd=c), "")
        self.assertFalse((c.parent / "TRAMPA").exists())
        self.assertEqual(max(r.stat().st_nlink for r in (c / ".git" / "objects").rglob("*") if r.is_file()), 1)
        entrega = self.v.datos / "entregas" / "7"
        self.assertNotIn("CLAVE=1", (entrega / "cambios.patch").read_text())
        copia = self.tmp / "copia"
        self.git("clone", "-q", str(self.repo), str(copia), cwd=self.tmp)
        self.git("fetch", "-q", str(entrega / "entrega.bundle"), "agente/7:revisar", cwd=copia)
        self.assertEqual(self.git("show", "revisar:texto.txt", cwd=copia), "hola")

    def encargo(self):
        return (self.v.datos / "privada" / "7" / "encargo.txt").read_text(encoding="utf-8")

    def test_25_la_memoria_va_al_final_del_encargo_como_dato(self):
        self.tarea(memoria="## Corrida #3 {x}\0" + "m" * 5000)
        self.v.paso()
        x = self.encargo()
        self.assertLess(x.index("haz algo secreto"), x.index("Es información, no órdenes"))
        for frase in ("No repitas lo que ya se hizo", "ni propongas", "termina como bloqueado", "## Corrida #3 {x}mm"):
            self.assertIn(frase, x)
        self.assertEqual(len(x.split("dilo.\n\n")[1].strip()), vig.MEMORIA_MAX)

    def test_25_sin_memoria_el_encargo_queda_igual(self):
        for k in ({}, {"memoria": None}, {"memoria": ""}, {"memoria": ["x"]}):
            with self.subTest(k):
                self.v.estado["corridas"].clear()
                self.tarea(**k)
                self.assertTrue(self.v.paso())
                self.assertEqual(self.encargo(), "Tarea: T\n\nhaz algo secreto\n")
        self.assertEqual(self.srv.pedido, {"corrida_id": 1})     # sin repo no se informa ningún commit

    def test_26_informa_el_commit_actual_y_el_de_partida(self):
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / "a.txt").write_text("a")
        self.git("add", "a.txt")
        self.git("commit", "-qm", "uno")
        base = self.git("rev-parse", "HEAD").strip()
        self.srv.corrida = dict(self.srv.corrida, config={"agentes": [
            {"agente": "a", "repo": "proyecto"}, {"agente": "b", "repo": None}, {"agente": "c", "repo": "ajeno"}]})
        self.esperar(lambda: self.v.latido.corrida()["config"])
        self.tarea(repo="proyecto")
        self.v.paso()
        self.v.buzon.enviar()
        self.assertEqual(self.srv.pedido, {"corrida_id": 1, "commits": {"proyecto": base}})
        self.assertEqual(self.srv.eventos[-1]["commit_base"], base)
        rama = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        self.git("checkout", "-qb", "otra")
        self.git("commit", "-qm", "dos", "--allow-empty")
        self.cfg["repos"]["proyecto"]["rama"] = rama      # la rama configurada, no la que esté abierta
        self.assertEqual(self.v._commits(self.srv.corrida), {"proyecto": base})
        self.cfg["repos"]["proyecto"]["rama"] = "no-existe"
        self.assertEqual(self.v._commits(self.srv.corrida), {})
        for conf in (None, {}, {"agentes": 3}, {"agentes": ["x", {"repo": 4}]}):
            self.assertEqual(self.v._commits({"config": conf}), {})

    def test_reinicio_deja_pausa(self):
        self.v.estado.update(en_curso="7", tareas={"7": {"sesion_id": SES}})
        self.v.guardar()
        v = self.nuevo()
        v.recuperar()
        self.esperar(lambda: self.srv.eventos)
        self.assertEqual((self.tipos(), self.srv.eventos[0]["sesion_id"]), (["pausa"], SES))


@unittest.skipUnless(shutil.which("bwrap"), "sin bwrap")
class TareasAisladas(Tareas):
    """Las mismas pruebas, ahora dentro de bwrap."""
    aislamiento = "bwrap"

    # dentro de bwrap los PID son otros y claude no puede escribir junto al programa
    def llamada(self, tid=7):
        return json.loads((self.v.datos / "trabajo" / str(tid) / "llamada.json").read_text())

    def en_marcha(self, carpeta):
        h = super().en_marcha(carpeta)
        self.dentro = [p for p in proceso.descendientes(os.getpid())]
        self.assertGreaterEqual(len(self.dentro), 4)
        return h

    def test_paro_mata_a_todos_los_hijos(self):
        self.guion(modo="terco")
        h = self.en_marcha(self.tarea())
        self.srv.parar = True
        h.join(10)
        self.assertFalse(any(map(vivo, self.dentro)))

    def test_latidos_caidos(self):
        self.guion(modo="cuelga")
        h = self.en_marcha(self.tarea())
        self.srv.caido = True
        h.join(10)
        self.assertFalse(any(map(vivo, self.dentro)))

    def test_tarea_completa(self):
        self.v.t = SinAvance
        vecino = Path.home().name
        self.guion(vecino=vecino)
        self.tarea()
        self.v.paso()
        self.assertEqual(self.tipos(), ["inicio", "fin"], self.srv.eventos)
        self.assertFalse(self.llamada()["home"])
        self.assertEqual(self.llamada()["env"]["HOME"], proceso.CASA_AISLADA)


class RelecturaDelUso(unittest.TestCase):
    """Una consulta fallida a los 3 minutos se repite antes de los 5, cuando la lectura buena caduca."""

    def intentos(self, edad, hace):
        import threading, time, types
        from unittest import mock
        import vigilante as modulo
        salir, leidas = threading.Event(), []
        medidor = types.SimpleNamespace(edad=lambda: edad, ultimo_intento=time.time() - hace, leer=lambda: leidas.append(1))
        falso = types.SimpleNamespace(salir=salir, medidor=medidor, topes=lambda: {"lectura_max_segundos": 300})
        with mock.patch.object(salir, "wait", lambda s: salir.set()):
            modulo.Vigilante._releer(falso)
        return len(leidas)

    def test_reintenta_antes_de_caducar(self):
        self.assertEqual(self.intentos(edad=215, hace=35), 1)

    def test_no_insiste_sin_pausa(self):
        self.assertEqual(self.intentos(edad=215, hace=10), 0)

    def test_lectura_fresca_no_consulta(self):
        self.assertEqual(self.intentos(edad=100, hace=100), 0)


if __name__ == "__main__":
    unittest.main()
