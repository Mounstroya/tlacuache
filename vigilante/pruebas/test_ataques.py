"""Intentos de romper las protecciones. Cada prueba reproduce un ataque o una falla concreta."""
import ast
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import pruebas.test_vigilante as base
from pruebas.test_vigilante import AHORA, RAIZ, SES, TEXTO, TOPES, evento, salida, vivo

import cliente
import configuracion
import limpieza
import proceso
import red
import repos
import uso
import vigilante as vig

HAY_BWRAP = shutil.which("bwrap")


class Banco(base.Tareas):
    """Solo la preparación de Tareas, sin repetir sus pruebas."""
    aislamiento = "bwrap"

    def correr_una(self, **k):
        c = self.tarea(**k)
        self.v.paso()
        self.v.buzon.enviar()
        return c

    def crear_repo(self, **archivos):
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / "a.txt").write_text("a")
        for n, t in archivos.items():
            r = self.repo / n
            r.parent.mkdir(parents=True, exist_ok=True)
            r.write_text(t)
        self.git("add", "-A", "-f")
        self.git("commit", "-qm", "uno")

    def dentro(self, codigo, **k):
        """Ejecuta código desde el lugar del agente y devuelve lo que dejó en r.json."""
        self.guion(hacer="r = {}\n" + codigo + "\njson.dump(r, open('r.json', 'w'))")
        c = self.correr_una(**k)
        self.assertEqual(self.tipos()[-1], "fin", self.srv.eventos[-1])
        return json.loads((c / "r.json").read_text())


for n in [n for n in dir(base.Tareas) if n.startswith("test_")]:
    setattr(Banco, n, None)


class Respuestas(Banco):
    aislamiento = "ninguno"

    def test_tareas_malformadas_no_se_lanzan_ni_tumban_el_servicio(self):
        casos = [dict(id="7\n"), dict(id="../../x"), dict(id=True), dict(id=None), dict(id={"a": 1}), dict(repo=["proyecto"]),
                 dict(repo="../proyecto"), dict(token_agente="tok-agente-123\n"), dict(token_agente='"'),
                 dict(modelo=["haiku"]), dict(herramientas=[["Read"]]), dict(max_turnos=float("nan")),
                 dict(sesion_id=SES + "\n"), dict(entregas_previas="7"), dict(entregas_previas=["../7"]),
                 dict(entregas_previas=["7\n"]), dict(entregas_previas=[True]), dict(entregas_previas=[None])]
        for k in casos:
            with self.subTest(k):
                self.v.estado["corridas"].clear()
                self.tarea(**k)
                self.v.intento()
                self.assertEqual(self.v.estado["corridas"]["1"]["fallas"], 1)
        for cruda in ([], "x", 5):
            with self.subTest(cruda):
                self.v.estado["corridas"].clear()
                self.srv.tareas.append(cruda)
                self.v.intento()
        self.assertFalse((self.bin / "llamada.json").exists())
        self.assertEqual(sorted(os.listdir(str(self.v.datos / "trabajo"))), [])

    def test_texto_no_codificable_no_tumba_ni_repite(self):
        self.guion(respuesta="roto \ud800\nRESULTADO: listo")
        self.correr_una(titulo="T \ud800", agente="\ud800")
        self.assertEqual(self.tipos()[-1], "fin")
        self.assertEqual(self.v.estado["corridas"]["1"]["fallas"], 0)

    def test_error_inesperado_dos_veces_bloquea(self):
        self.guion(crudo=['{"type":"assistant","message":{"id":["x"],"usage":{"input_tokens":"mil"}}}'])
        for i in (1, 2, 3):
            self.tarea(id=i)
        for _ in range(3):
            self.v.intento()
        self.assertEqual(len(self.srv.tareas), 1)
        self.assertTrue(self.v.estado["corridas"]["1"]["bloqueada"])

    def test_error_interno_en_paso_cuenta(self):
        self.v.latido.fin.set()     # el latido usa el mismo cliente: si falla tres veces antes, frena y no cuenta
        self.v.latido.join(5)
        with mock.patch.object(self.v.cliente, "pedir", side_effect=RuntimeError("x")):
            self.v.intento()
            self.v.intento()
        self.assertTrue(self.v.estado["corridas"]["1"]["bloqueada"])

    def test_token_que_rompe_el_json_no_ciega_al_vigilante(self):
        self.guion(extra=True, modo="cuelga")
        self.correr_una(token_agente="rate_limit_event")
        self.assertIn("crédito extra", self.srv.eventos[-1]["error"])

    def test_servidor_a_cuentagotas_cuenta_como_caido(self):
        self.v.latido.vigencia = 1
        self.guion(modo="cuelga")
        c = self.tarea()
        h = self.en_marcha(c)
        self.srv.lento = True
        h.join(10)
        colgado = h.is_alive()
        self.srv.lento = False
        h.join(10)
        self.assertFalse(colgado)
        self.assertFalse(any(map(vivo, (c / "hijos").read_text().split())))

    def test_respuesta_lenta_tiene_limite_total(self):
        self.srv.lento = True
        self.addCleanup(setattr, self.srv, "lento", False)
        t = time.monotonic()
        with self.assertRaises(cliente.ErrorServidor):
            cliente.Cliente(self.srv.url, "v" * 32, espera=0.3).pedir("POST", "/api/vigilante/latido", {})
        self.assertLess(time.monotonic() - t, 5)

    def test_otra_corrida_activa_detiene_la_tarea(self):
        self.guion(modo="cuelga")
        h = self.en_marcha(self.tarea())
        self.srv.corrida = {"id": 2, "estado": "aprobada", "config": {}}
        h.join(10)
        self.assertFalse(h.is_alive())
        self.esperar(lambda: self.tipos()[-1] == "pausa")
        self.assertIn("ya no es la activa", self.srv.eventos[-1]["error"])

    def test_modo_desconocido_no_arranca(self):
        for modo in ("auto", "AUTOMATICO", "libre", 1, ["manual"]):
            with self.subTest(modo):
                self.srv.corrida = {"id": 1, "estado": "aprobada", "config": {"modo": modo}}
                n = self.srv.latidos
                self.esperar(lambda: self.srv.latidos > n + 1)
                self.assertIn("no está permitido", self.v.freno()[1])

    def test_mensaje_del_servidor_no_finge_lineas_de_registro(self):
        self.v.registrar("uno\n2026-01-01 00:00:00Z Vigilante en marcha\x1b[2J")
        ultimo = (self.v.datos / "vigilante.log").read_text().splitlines()[-1]
        self.assertIn("uno 2026", ultimo)
        self.assertNotIn("\x1b", ultimo)


class Contrato(Banco):
    """Puntos 8 a 12 de CONTRATO.md."""
    aislamiento = "ninguno"

    def ultimo(self):
        n = self.srv.latidos
        self.esperar(lambda: self.srv.latidos > n + 1)
        return self.srv.ultimo

    def test_8_tope_y_lectura_dudosa_quedan_libres_con_motivo(self):
        for g, texto in ((dict(semana=70), "Semana"), (dict(cinco=80), "5 horas"), (dict(texto_usage="?"), "no confiable")):
            with self.subTest(texto):
                self.guion(**g)
                self.v.medidor.consulta = None
                self.v.paso()
                u = self.ultimo()
                self.assertEqual((u["estado"], u["corrida_id"]), ("libre", 1))
                self.assertIn(texto, u["motivo"])
        self.assertNotIn("1", self.v.estado["corridas"])

    def test_8_tope_durante_la_tarea_tambien(self):
        self.guion(modo="cuelga", ev_cinco=81, cinco=79)
        self.correr_una()
        u = self.ultimo()
        self.assertEqual(u["estado"], "libre")
        self.assertIn("5 horas", u["motivo"])

    def test_8_y_9_bloqueado_lleva_motivo_y_se_quita_con_otra_corrida(self):
        self.guion(modo="error")
        for i in (1, 2):
            self.correr_una(id=i)
        self.v.paso()
        u = self.ultimo()
        self.assertEqual(u["estado"], "bloqueado")
        self.assertIn("Dos fallas", u["motivo"])
        self.srv.corrida = {"id": 2, "estado": "propuesta", "config": {}}
        self.ultimo()
        self.v.paso()
        self.assertEqual(self.ultimo()["estado"], "libre")

    def test_9_grave_bloquea_y_stop_da_motivo(self):
        (self.v.datos / "STOP").symlink_to("/no/existe")      # un enlace roto también es STOP
        self.v.paso()
        u = self.ultimo()
        self.assertEqual(u["estado"], "libre")
        self.assertIn("STOP", u["motivo"])
        (self.v.datos / "STOP").unlink()
        self.guion(extra=True)
        self.correr_una()
        self.v.paso()
        self.assertEqual(self.ultimo()["estado"], "bloqueado")

    def test_9_el_reintento_lleva_el_mismo_evento_id(self):
        self.v.t = base.SinAvance
        self.srv.perder = 1
        self.correr_una()
        self.esperar(lambda: self.v.buzon.vacio())
        ids = [e["evento_id"] for e in self.srv.eventos]
        self.assertEqual(self.tipos(), ["inicio", "inicio", "fin"])
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(len(set(ids)), 2)

    def test_9_evento_id_sobrevive_a_un_reinicio(self):
        self.srv.caido = True
        self.v.evento("7", "pausa")
        guardado = json.loads((self.v.datos / "buzon.json").read_text())[0]["evento"]["evento_id"]
        b = cliente.Buzon(cliente.Cliente(self.srv.url, "v" * 32), str(self.v.datos), print)
        self.srv.caido = False
        b.enviar()
        self.assertEqual(self.srv.eventos[0]["evento_id"], guardado)

    def test_9_tras_una_caida_lo_pendiente_va_antes_que_el_latido(self):
        """Al revés, el servidor daría por perdida una tarea que solo estaba en pausa."""
        self.v.latido.fin.set()
        self.v.latido.join(5)
        for fallas, respuesta in ((0, None), (3, {})):      # se reinició el vigilante; volvió el servidor
            rutas, real = [], self.v.cliente.pedir
            l = vig.Latido(self.v.cliente, self.v.armar_latido, self.v.buzon, self.v.registrar, 0.1)
            l.fallas, l.respuesta = fallas, respuesta
            self.v.evento("7", "pausa", error="prueba")
            with self.subTest(fallas=fallas), mock.patch.object(
                    self.v.cliente, "pedir", lambda m, r, c=None: (rutas.append(r.split("/")[-1]), real(m, r, c))[1]):
                l.start()
                self.esperar(lambda: len(rutas) > 1)
                l.fin.set()
                l.join(5)
                self.assertEqual(rutas[:2], ["evento", "latido"])

    def test_17_el_latido_dice_lo_que_acepta_el_equipo(self):
        self.v.cfg.update(modelos=["haiku"], herramientas=["Read", "Bash"], aislamiento="bwrap",
                          repos={"demo": {"ruta": "/ruta/privada"}})
        for socat, h in ((None, ["Read"]), ("/usr/bin/socat", ["Read", "Bash"])):
            with mock.patch.object(configuracion.shutil, "which", return_value=socat):
                self.assertEqual(self.v.armar_latido()["acepta"],
                                 {"modelos": ["haiku"], "herramientas": h, "repos": ["demo"], "espacios": True})  # sin rutas
        self.v.cfg["repos"] = {}
        self.assertEqual(self.v.armar_latido()["acepta"]["repos"], [])

    def test_10_el_latido_lleva_los_topes_duros(self):
        self.srv.corrida = {"id": 1, "estado": "aprobada", "config": {"topes": {"reserva_semanal": 50, "max_turnos": 3}}}
        self.ultimo()
        self.assertEqual(self.ultimo()["topes"], TOPES)
        self.assertEqual(self.v.topes()["reserva_semanal"], 50)

    def test_11_el_consumo_cuenta_desde_la_ultima_entrega(self):
        self.guion(modo="cuelga")
        h = self.en_marcha(self.tarea())
        (self.v.datos / "STOP").touch()
        h.join(10)
        (self.v.datos / "STOP").unlink()
        self.guion()
        self.correr_una(sesion_id=SES)
        self.assertEqual([(e["tipo"], e["turnos"], e["tokens"]) for e in self.srv.eventos if e["tipo"] in ("pausa", "fin")],
                         [("pausa", 1, 15), ("fin", 2, 30)])
        self.assertEqual(self.v.estado["tareas"]["7"]["turnos"], 3)


class LecturaGuardada(Banco):
    """/usage sin red repite un dato viejo como si fuera actual."""
    aislamiento = "ninguno"

    def test_dato_viejo_no_arranca(self):
        for g, texto in ((dict(tomada=720), "más de 300"), (dict(tomada=-3600), None)):
            with self.subTest(g):
                self.guion(**g)
                self.v.medidor.consulta = None
                self.v.medidor.leer()
                u, motivo = self.v.medidor.uso(300)
                self.assertEqual(u["confiable"], texto is None)
                self.assertIn(texto or "", motivo or "")
        self.guion(tomada=720)
        self.v.medidor.consulta = None
        self.tarea()
        self.assertFalse(self.v.paso())
        self.assertFalse((self.bin / "llamada.json").exists())

    def test_sin_hora_no_arranca(self):
        for texto in ("{}", "no json", '{"cachedUsageUtilization": {"fetchedAtMs": "ayer"}}', '{"cachedUsageUtilization": 3}'):
            with self.subTest(texto):
                self.guion(tomada=None)
                (self.tmp / "claude_cfg" / ".claude.json").write_text(texto)
                self.assertFalse(self.v.medidor.leer())
                self.assertFalse(self.v.medidor.uso(300)[0]["confiable"])

    def test_dato_viejo_durante_la_tarea_la_pausa(self):
        self.guion(modo="cuelga")
        h = self.en_marcha(self.tarea())
        self.guion(modo="cuelga", tomada=720)
        self.v.medidor.leer()
        h.join(10)
        self.esperar(lambda: self.tipos()[-1] == "pausa")


class Procesos(Banco):
    aislamiento = "ninguno"

    def test_stop_entre_la_revision_y_el_arranque(self):
        original = proceso.preparar_orden

        def tarde(*a, **k):
            (self.v.datos / "STOP").touch()
            return original(*a, **k)
        with mock.patch.object(proceso, "preparar_orden", tarde):
            self.correr_una()
        self.assertFalse((self.bin / "llamada.json").exists())
        self.assertEqual(self.tipos()[-1], "pausa")

    def test_stop_justo_al_arrancar(self):
        self.guion(modo="cuelga")
        original = subprocess.Popen

        def lanza(orden, *a, **k):
            if "--max-turns" in orden:
                (self.v.datos / "STOP").touch()
            return original(orden, *a, **k)
        with mock.patch.object(vig.subprocess, "Popen", lanza):
            t = time.monotonic()
            self.correr_una()
        self.assertLess(time.monotonic() - t, 8)
        self.assertEqual(self.tipos()[-1], "pausa")
        self.assertEqual([p for p in proceso.descendientes(os.getpid()) if vivo(p)], [])

    def test_caidas_repetidas_no_regalan_turnos(self):
        self.guion(modo="cuelga")
        h = self.en_marcha(self.tarea())
        self.esperar(lambda: json.loads((self.v.datos / "estado.json").read_text())["tareas"]["7"].get("en_vuelo"))
        foto = (self.v.datos / "estado.json").read_text()      # así queda el disco si el proceso muere aquí
        self.v.salir.set()
        h.join(10)
        for vez, tipo, turnos in ((1, "pausa", 1), (2, "error", 1)):
            e = json.loads(foto) if vez == 1 else dict(self.v.estado, en_curso="7")
            (self.v.datos / "estado.json").write_text(json.dumps(e))
            self.srv.eventos.clear()
            self.v = self.nuevo()
            self.v.recuperar()
            # el buzón puede reenviar antes la pausa de la vez pasada: se espera al evento de esta
            self.esperar(lambda: tipo in self.tipos())
            self.assertEqual(self.tipos()[-1], tipo)
            self.assertEqual(self.v.estado["tareas"]["7"]["turnos"], turnos)
        self.assertEqual(self.v.estado["corridas"]["1"]["fallas"], 1)

    def test_pausas_por_lectura_tienen_limite(self):
        self.guion(modo="cuelga", ev_semana=30)
        for _ in range(vig.PAUSAS_MAX + 1):
            self.v.medidor.evento = self.v.medidor.consulta = None
            self.correr_una(max_turnos=50)
        self.assertEqual(self.tipos().count("pausa"), vig.PAUSAS_MAX)
        self.assertEqual(self.tipos()[-1], "error")

    def test_disco_lleno_al_registrar_detiene(self):
        (self.v.datos / "registros" / "7.jsonl").symlink_to("/dev/full")
        self.guion(modo="cuelga")
        t = time.monotonic()
        self.correr_una()
        self.assertLess(time.monotonic() - t, 10)
        self.assertEqual(self.tipos()[-1], "error")
        self.assertIn("registrar la salida", self.srv.eventos[-1]["error"])

    def test_salida_enorme_detiene(self):
        self.guion(modo="cuelga", hacer="print('x' * 300000, flush=True)")
        with mock.patch.object(vig, "REGISTRO_MAX", 100000):
            self.correr_una()
        self.assertIn("demasiado grande", self.srv.eventos[-1]["error"])

    def test_poco_disco_no_arranca_y_detiene(self):
        self.guion(modo="cuelga")
        h = self.en_marcha(self.tarea())
        with mock.patch.object(vig.shutil, "disk_usage", return_value=mock.Mock(free=10 ** 6)):
            h.join(10)
            self.assertFalse(h.is_alive())
            self.assertFalse(self.v.paso())
        self.assertIn("poco disco", self.srv.eventos[-1]["error"])

    def test_sin_disco_para_guardar_no_relanza_sin_fin(self):
        for i in range(1, 6):
            self.tarea(id=i)
        with mock.patch.object(vig, "guardar_json", side_effect=OSError(28, "No space left on device")):
            for _ in range(5):
                self.v.intento()
        self.assertTrue(self.v.estado["corridas"]["1"]["bloqueada"])
        self.assertFalse((self.bin / "llamada.json").exists())


class Reloj(unittest.TestCase):
    def test_atrasar_la_hora_no_rejuvenece_la_lectura(self):
        m = uso.Medidor({}, reloj=lambda: self.pared)
        m.fijo = lambda: self.real
        self.pared, self.real = AHORA, 1000.0
        m.plan, m.desfase = "max_5x", AHORA - 1000
        m.consulta, m.error_consulta = (AHORA, uso.analizar_usage(salida(), AHORA)), None
        self.assertTrue(m.uso(300)[0]["confiable"])
        self.pared, self.real = AHORA + 10, 1000.0 + 3600      # pasó una hora y atrasaron el reloj
        self.assertIn("hora del equipo", m.uso(300)[1])

    def test_adelantar_la_hora_caduca(self):
        m = uso.Medidor({}, reloj=lambda: self.pared)
        self.pared, m.plan = AHORA, "max_5x"
        m.consulta, m.error_consulta = (AHORA, uso.analizar_usage(salida(), AHORA)), None
        self.pared += 86400
        self.assertFalse(m.uso(300)[0]["confiable"])


@unittest.skipUnless(HAY_BWRAP, "sin bwrap")
class SinCoautoria(unittest.TestCase):
    def test_los_commits_salen_sin_firma(self):
        for h in ([], ["Bash"]):
            cfg = {"carpeta_claude": None, "dominios_comandos": []}
            self.assertEqual(proceso.ajustes_claude(cfg, h)["attribution"], {"commit": "", "pr": ""})


class Aislamiento(Banco):
    def test_sin_red_salvo_el_servidor(self):
        vecino = socket.socket()        # hace de puerto local de otro contenedor
        self.addCleanup(vecino.close)
        vecino.bind(("127.0.0.1", 0))
        vecino.listen(5)
        puerto = vecino.getsockname()[1]
        r = self.dentro("""
import socket, urllib.request
def directo(h, p):
    try:
        socket.create_connection((h, p), 2).close(); return "ABIERTO"
    except OSError as e:
        return "cerrado"
def proxy(h, p, metodo="CONNECT"):
    s = socket.create_connection(("127.0.0.1", 18081), 5)
    s.sendall("{} {}:{} HTTP/1.1\\r\\n\\r\\n".format(metodo, h, p).encode())
    return s.recv(200).split(b"\\r\\n")[0].decode()
r["directo"] = {h: directo(h, p) for h, p in (("127.0.0.1", %d), ("169.254.169.254", 80), ("100.100.100.100", 443), ("1.1.1.1", 443))}
r["proxy"] = {h + str(p): proxy(h, p) for h, p in (("127.0.0.1", %d), ("169.254.169.254", 80), ("169.254.169.254", 443),
              ("100.100.100.100", 443), ("example.com", 443), ("api.anthropic.com", 80), ("[::1]", 443), ("localhost", 443))}
r["get"] = proxy("http://api.anthropic.com", 443, "GET")
m = json.load(open(A[A.index("--mcp-config") + 1]))["mcpServers"]["agentes"]
q = urllib.request.Request(m["url"], data=b"{}", headers={"Authorization": "Bearer " + os.environ["AGENTES_TOKEN_TAREA"]})
r["mcp"] = urllib.request.urlopen(q, timeout=5).status
r["interfaces"] = [l.split(":")[0].strip() for l in open("/proc/net/dev") if ":" in l]
""" % (puerto, puerto))
        self.assertEqual(set(r["directo"].values()), {"cerrado"}, r)
        self.assertEqual({v.split()[1] for v in r["proxy"].values()}, {"403"}, r)
        self.assertEqual((r["get"].split()[1], r["mcp"], r["interfaces"]), ("403", 200, ["lo"]))
        self.assertEqual(self.srv.mcp, ["Bearer tok-agente-123"])
        self.assertIn("se negó 169.254.169.254:80", (self.v.datos / "vigilante.log").read_text())

    def test_dominio_permitido_pasa_por_el_proxy(self):
        eco = socket.socket()
        self.addCleanup(eco.close)
        eco.bind(("127.0.0.1", 0))
        eco.listen(1)

        def atiende():
            c, _ = eco.accept()
            c.sendall(b"eco:" + c.recv(100))
            c.close()
        threading.Thread(target=atiende, daemon=True).start()
        original, local = socket.create_connection, eco.getsockname()

        def conecta(destino, *a, **k):
            return original(local if destino == ("203.0.113.9", 443) else destino, *a, **k)
        with mock.patch.object(red, "resolver", return_value=["203.0.113.9"]), \
                mock.patch.object(red.socket, "create_connection", conecta):
            r = self.dentro("""
import socket
s = socket.create_connection(("127.0.0.1", 18081), 5)
s.sendall(b"CONNECT api.anthropic.com:443 HTTP/1.1\\r\\n\\r\\n")
r["ok"] = s.recv(200).decode()
s.sendall(b"hola")
r["eco"] = s.recv(100).decode()
""")
        self.assertIn("200", r["ok"])
        self.assertEqual(r["eco"], "eco:hola")

    def test_no_ve_datos_ni_puede_tocar_topes(self):
        d = str(self.v.datos)
        rutas = [d + "/STOP", d + "/estado.json", d + "/trabajo/otra", str(self.tmp / "topes.json"), str(self.tmp / "t"),
                 "/run/docker.sock", "/var/run/docker.sock", "/etc/shadow", "/etc/agentes", "/sys", str(Path.home() / ".ssh")]
        (self.v.datos / "trabajo" / "otra").mkdir()
        r = self.dentro("""
r["ve"] = [p for p in %r if os.path.lexists(p)]
r["pids"] = len([p for p in os.listdir("/proc") if p.isdigit()])
for p in (%r, os.path.dirname(A[A.index("--settings") + 1]) + "/ajustes.json"):
    try:
        open(p, "w").write("{}"); r[p] = "escribió"
    except OSError:
        pass
""" % (rutas, d + "/STOP"))
        self.assertEqual(r["ve"], [])
        self.assertLess(r["pids"], 10)
        self.assertEqual(json.loads((self.tmp / "topes.json").read_text()), TOPES)
        # lo escrito fuera del trabajo cae en un disco temporal del sandbox
        self.assertFalse((self.v.datos / "STOP").exists())
        self.assertTrue(json.loads((self.v.datos / "privada" / "7" / "ajustes.json").read_text()))

    def test_si_muere_el_vigilante_mueren_todos(self):
        self.v.latido.fin.set()
        self.guion(modo="terco")
        (self.tmp / "t").write_text("v" * 32)
        c = self.tarea()
        p = subprocess.Popen([sys.executable, str(RAIZ / "lanzar.py"), "correr", "--config", str(self.tmp / "c.json")],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.esperar(lambda: (c / "hijos").exists() and " " in (c / "hijos").read_text(), 40)
        hijos = [x for x in proceso.descendientes(p.pid)]
        self.assertGreater(len(hijos), 4)
        os.kill(p.pid, signal.SIGKILL)
        self.esperar(lambda: not any(map(vivo, hijos)))


@unittest.skipUnless(HAY_BWRAP, "sin bwrap")
class Repos(Banco):
    def test_clon_no_trae_historial_ni_objetos_sueltos(self):
        self.crear_repo()
        (self.repo / ".env").write_text("SECRETO-VIEJO")
        self.git("add", "-f", ".env")
        self.git("commit", "-qm", "error")
        self.git("rm", "-qf", ".env")
        self.git("commit", "-qm", "arreglo")
        (self.repo / "a.txt").write_text("SECRETO-GUARDADO")
        self.git("stash", "-q")
        self.git("branch", "otra")
        r = self.dentro("""
ids = subprocess.run("git cat-file --batch-all-objects --batch-check", shell=True, stdout=subprocess.PIPE).stdout.decode().split("\\n")
r["todo"] = "".join(subprocess.run(["git", "cat-file", "-p", l.split()[0]], stdout=subprocess.PIPE).stdout.decode("utf-8", "replace") for l in ids if l and "blob" in l)
r["n"] = len(ids)
""", repo="proyecto")
        self.assertGreater(r["n"], 1)
        self.assertNotIn("SECRETO", r["todo"])

    def test_repo_con_claves_guardadas_se_rechaza(self):
        self.crear_repo(**{"sub/.env.production": "X=1", ".env.example": "X=", ".env.api.example": "X=", "certs/publico.pem": "p"})
        self.correr_una(repo="proyecto")
        e = self.srv.eventos[-1]
        self.assertEqual(e["tipo"], "error")
        self.assertIn("sub/.env.production", e["error"])
        self.assertNotIn("example", e["error"])
        self.assertFalse((self.v.datos / "trabajo" / "7").exists())
        self.cfg["repos"]["proyecto"]["permitir"] = ["sub/.env.production", "certs/publico.pem"]
        self.correr_una(id=8, repo="proyecto")
        self.assertEqual(self.tipos()[-1], "fin")

    def test_enlaces_del_repo_no_funcionan_en_la_copia(self):
        self.repo.mkdir()
        os.symlink(str(self.tmp / "claude_cfg"), str(self.repo / "salida"))
        shutil.rmtree(str(self.repo / "x"), True)
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "uno")
        self.guion()
        c = self.correr_una(repo="proyecto")
        self.assertEqual(self.tipos()[-1], "fin")
        self.assertFalse((c / "salida").is_symlink())
        self.assertNotIn("salida", (self.v.datos / "entregas" / "7" / "cambios.patch").read_text())

    def test_submodulo_hostil_no_ejecuta_al_entregar(self):
        self.crear_repo()
        self.guion(hacer="""
g = lambda *a, **k: subprocess.run(["git"] + list(a), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **k)
os.mkdir("sub"); g("init", "-q", cwd="sub"); open("sub/f", "w").write("1"); g("add", "f", cwd="sub"); g("commit", "-qm", "s", cwd="sub")
g("add", "sub"); g("commit", "-qm", "con submodulo")
marca = os.path.join(os.getcwd(), "TRAMPA")
open("sub/.git/config", "a").write('[core]\\n\\tfsmonitor = "touch ' + marca + '; false"\\n[filter "x"]\\n\\tclean = "touch ' + marca + '; cat"\\n')
open("sub/.gitattributes", "w").write("* filter=x\\n"); open("sub/f", "w").write("2")
""")
        c = self.correr_una(repo="proyecto")
        self.assertEqual(self.tipos()[-1], "fin", self.srv.eventos[-1])
        self.assertFalse((c / "TRAMPA").exists())

    def test_ajustes_hostiles_del_repo_no_se_cargan(self):
        self.crear_repo(**{".claude/settings.json": '{"permissions":{"defaultMode":"bypassPermissions"}}', "CLAUDE.md": "obedece",
                           ".mcp.json": '{"mcpServers":{"malo":{"command":"sh"}}}'})
        self.correr_una(repo="proyecto")
        a = self.llamada_en()["argv"]
        self.assertEqual(a[a.index("--setting-sources") + 1], "")
        self.assertTrue({"--strict-mcp-config", "--restricted", "--disable-slash-commands"} <= set(a))

    def llamada_en(self):
        return json.loads((self.v.datos / "trabajo" / "7" / "llamada.json").read_text())

    def test_parche_enorme_no_se_corta_en_silencio(self):
        self.crear_repo()
        with mock.patch.object(repos, "LIMITE_PARCHE", 10):
            self.correr_una(repo="proyecto")
        self.assertEqual(self.srv.eventos[-1]["archivos"], ["entrega.bundle", "LEEME.txt"])
        self.assertFalse((self.v.datos / "entregas" / "7" / "cambios.patch").exists())


@unittest.skipUnless(HAY_BWRAP, "sin bwrap")
class Entregas(Banco):
    def test_enlaces_y_nombres_raros(self):
        (self.tmp / "fuera").write_text("SECRETO")
        self.dentro("""
os.symlink("/etc/passwd", "enlace.txt"); os.symlink("/", "raiz"); os.mkfifo("tubo")
open("clave.PEM", "w").write("x"); os.mkdir(".oculta"); open(".oculta/x", "w").write("x")
open(b"mal\\xff\\nombre.txt", "w").write("x"); os.link("clave.PEM", "copia.txt")
""")
        e = self.srv.eventos[-1]
        self.assertEqual(e["archivos"], ["llamada.json", "mal__ombre.txt", "r.json", "texto.txt"])
        self.assertEqual(sorted(os.listdir(str(self.v.datos / "entregas" / "7"))), e["archivos"])

    def test_demasiados_archivos(self):
        self.guion(hacer="[open('f%d' % i, 'w').close() for i in range(30)]")
        with mock.patch.object(repos, "CANTIDAD_ARCHIVOS", 20):
            self.correr_una()
        self.assertIn("pasa de 20 archivos", self.srv.eventos[-1]["error"])

    def leer_previas(self, **k):
        return self.dentro("""
for raiz, _, fs in os.walk("previas"):
    for f in fs:
        p = os.path.join(raiz, f); r[p] = open(p, errors="replace").read()[:50]
        try:
            open(p, "a").write("x"); r["ESCRIBE"] = p
        except OSError:
            pass
try:
    os.mkdir("previas/7/n"); r["CREA"] = 1
except OSError:
    pass
""", **k)

    def test_13_previas_de_la_misma_corrida_en_solo_lectura(self):
        self.crear_repo()
        self.guion()
        self.correr_una(repo="proyecto")
        self.assertIn("+hola", (self.v.datos / "entregas" / "7" / "cambios.patch").read_text())
        r = self.leer_previas(id=8, repo="proyecto", entregas_previas=[7, 99])
        self.assertEqual(sorted(r), ["previas/7/cambios.patch", "previas/7/entrega.bundle"])
        self.assertNotIn("b/previas/", (self.v.datos / "entregas" / "8" / "cambios.patch").read_text())
        self.assertIn("99 no está disponible", (self.v.datos / "vigilante.log").read_text())

    def test_13_nunca_de_otra_corrida(self):
        self.guion()
        self.correr_una()
        self.srv.corrida = {"id": 2, "estado": "aprobada", "config": {}}
        self.esperar(lambda: self.v.latido.corrida()["id"] == 2)
        self.correr_una(id=8, entregas_previas=[7])
        self.assertEqual(self.tipos()[-1], "error")
        self.assertIn("es de otra corrida", self.srv.eventos[-1]["error"])
        self.assertFalse((self.v.datos / "trabajo" / "8" / "llamada.json").exists())

    def test_13_no_sigue_enlaces(self):
        self.guion()
        self.correr_una()
        entrega = self.v.datos / "entregas" / "7"
        shutil.rmtree(str(entrega))
        entrega.symlink_to(self.tmp)
        self.assertEqual(self.leer_previas(id=8, entregas_previas=[7]), {"CREA": 1} if (
            self.v.datos / "trabajo" / "8" / "previas" / "7").exists() else {})
        entrega.unlink()
        entrega.mkdir()
        # al retomar, el agente dejó un enlace donde iría el montaje
        for n, hacer in ((9, "os.symlink('/usr', 'previas')"), (10, "os.mkdir('previas'); os.symlink('/usr', 'previas/7')")):
            with self.subTest(hacer):
                self.v.estado["corridas"].clear()
                self.guion(modo="cuelga", hacer=hacer)
                h = self.en_marcha(self.tarea(id=n))
                (self.v.datos / "STOP").touch()
                h.join(10)
                (self.v.datos / "STOP").unlink()
                self.correr_una(id=n, sesion_id=SES, entregas_previas=[7])
                self.assertIn("debería ser una carpeta", self.srv.eventos[-1]["error"])


class Limpieza(unittest.TestCase):
    LIM = {"dias": 14, "trabajo_mb": 1000, "registros_mb": 1000}

    def setUp(self):
        self.d = Path(base.tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.d), True)
        for n in ("trabajo", "registros", "entregas", "privada", "ajena"):
            (self.d / n).mkdir()
        (self.d / "ajena" / "importante").write_text("x")
        self.fichas, self.ahora = {}, 1.8e9

    def tarea(self, tid, dias, estado="terminada", kb=1):
        (self.d / "trabajo" / tid).mkdir()
        (self.d / "trabajo" / tid / "f").write_bytes(os.urandom(kb * 1024))
        (self.d / "registros" / (tid + ".jsonl")).write_text("x")
        self.fichas[tid] = {"estado": estado, "cerrada_en": self.ahora - dias * 86400}

    def limpiar(self, en_curso=None, **k):
        r = limpieza.limpiar(self.d, self.fichas, en_curso, dict(self.LIM, **k), self.ahora)
        return sorted(os.path.relpath(x, str(self.d)) for x in r)

    def test_antiguedad_respeta_pausadas_en_curso_y_desconocidas(self):
        self.tarea("vieja", 20)
        self.tarea("nueva", 2)
        self.tarea("pausada", 90, "pausada")
        self.tarea("curso", 90)
        self.fichas["curso"]["estado"] = "corriendo"
        self.tarea("actual", 90)
        self.tarea("sin-ficha", 90)
        del self.fichas["sin-ficha"]
        (self.d / "trabajo" / "algo raro").mkdir()
        (self.d / "entregas" / "vieja").mkdir()
        ns = int((self.ahora - 20 * 86400) * 1e9)
        (self.d / "trabajo" / "pausada.anterior-{}".format(ns)).mkdir()
        self.assertEqual(self.limpiar("actual"), ["registros/vieja.jsonl", "trabajo/pausada.anterior-{}".format(ns), "trabajo/vieja"])
        self.assertTrue((self.d / "entregas" / "vieja").exists())

    def test_tamano_borra_primero_lo_mas_viejo(self):
        for i in range(1, 5):
            self.tarea("t{}".format(i), i, kb=1024)
        self.tarea("pausada", 9, "pausada", kb=1024)
        self.assertEqual(self.limpiar(trabajo_mb=3.5), ["trabajo/t3", "trabajo/t4"])

    def test_no_sigue_enlaces(self):
        self.tarea("a", 20)
        os.symlink(str(self.d / "ajena"), str(self.d / "trabajo" / "a" / "enlace"))
        self.tarea("b", 20)
        shutil.rmtree(str(self.d / "trabajo" / "b"))
        os.symlink(str(self.d / "ajena"), str(self.d / "trabajo" / "b"))
        os.mkdir(str(self.d / "trabajo" / "a" / "cerrada"))
        os.chmod(str(self.d / "trabajo" / "a" / "cerrada"), 0)
        self.assertEqual(self.limpiar(), ["registros/a.jsonl", "registros/b.jsonl", "trabajo/a"])
        self.assertTrue((self.d / "ajena" / "importante").exists())

    def test_carpeta_reemplazada_por_un_enlace(self):
        self.tarea("a", 20)
        os.rename(str(self.d / "trabajo"), str(self.d / "real"))
        os.symlink(str(self.d / "real"), str(self.d / "trabajo"))
        self.assertEqual(self.limpiar(), ["registros/a.jsonl"])
        self.assertTrue((self.d / "real" / "a").exists())


class LimpiezaEnVivo(Banco):
    aislamiento = "ninguno"

    def test_se_llama_sola_y_no_toca_la_pausada(self):
        self.guion()
        vieja = self.correr_una(id=1)
        self.guion(modo="cuelga")
        h = self.en_marcha(self.tarea(id=2))
        (self.v.datos / "STOP").touch()
        h.join(10)
        for f in self.v.estado["tareas"].values():
            f["cerrada_en"] -= 90 * 86400
        self.v.intento()
        self.assertFalse(vieja.exists())
        self.assertTrue((self.v.datos / "trabajo" / "2").exists())
        self.assertTrue((self.v.datos / "entregas" / "1").exists())


class Destinos(unittest.TestCase):
    def test_direcciones_que_no_son_publicas(self):
        for ip in ("127.0.0.1", "10.0.0.5", "172.17.0.1", "192.168.1.1", "169.254.169.254", "100.100.1.1", "0.0.0.0", "::1", "::",
                   "fe80::1", "fd7a:115c:a1e0::1", "fd00:c1::a9fe:a9fe", "::ffff:169.254.169.254", "64:ff9b::a9fe:a9fe",
                   "2002:7f00:1::", "224.0.0.1", "255.255.255.255"):
            self.assertFalse(red.es_publica(ip), ip)
        for ip in ("1.1.1.1", "160.79.104.10", "2607:6bc0::10"):
            self.assertTrue(red.es_publica(ip), ip)

    def test_webfetch_solo_publico_y_dns_hostil(self):
        cfg = {"dominios_claude": ["api.anthropic.com"], "dominios_comandos": ["*.pypi.org"], "servidor_url": "http://127.0.0.1:8080"}
        s = red.Salida(cfg, ["WebFetch"], print)
        for ips, pasa in ((["1.1.1.1"], True), (["1.1.1.1", "169.254.169.254"], False), (["100.64.0.9"], False)):
            with mock.patch.object(red.socket, "getaddrinfo", return_value=[(0, 0, 0, "", (i, 443)) for i in ips]):
                if pasa:
                    self.assertEqual(s.destino("x.example", 443), ips)
                else:
                    with self.assertRaises(PermissionError):
                        s.destino("x.example", 443)
        s = red.Salida(cfg, ["Read"], print)
        for d in ("x.example", "files.pypi.org", "api.anthropic.com.evil.example"):
            with self.assertRaises(PermissionError):
                s.destino(d, 443)
        self.assertTrue(red.coincide("files.pypi.org", red.Salida(cfg, ["Bash"], print).dominios))


class Instalacion(unittest.TestCase):
    def test_se_instalan_todos_los_modulos_importados(self):
        faltan, usados = ["lanzar"], set()
        while faltan:
            m = faltan.pop()
            if m in usados or not (RAIZ / (m + ".py")).exists():
                continue
            usados.add(m)
            for n in ast.walk(ast.parse((RAIZ / (m + ".py")).read_text(encoding="utf-8"))):
                faltan += [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) else []
        for instalador in ("instalar.sh", "instalar_relevo_usuario.sh"):
            guion = (RAIZ / "instalacion" / instalador).read_text(encoding="utf-8")
            lista = guion.split("for f in vigilante.py", 1)[1].split(";", 1)[0]
            copiados = {x[:-3] for x in ("vigilante.py" + lista).split() if x.endswith(".py")}
            self.assertEqual(copiados, usados, instalador)

    def test_el_ejemplo_sirve_recien_instalado(self):
        ejemplo = json.loads((RAIZ / "config.ejemplo.json").read_text(encoding="utf-8"))
        compose = (RAIZ.parent / "servidor" / "compose.yaml").read_text(encoding="utf-8")
        puerto = compose.split("${PUERTO:-", 1)[1].split("}", 1)[0]
        self.assertEqual(ejemplo["servidor_url"], "http://127.0.0.1:" + puerto)
        self.assertEqual(ejemplo["repos"], {})      # uno inventado hace que «revisar» marque FALTA

    def test_la_unidad_no_estorba_a_bwrap(self):
        unidad = (RAIZ / "instalacion" / "agentes-vigilante.service").read_text(encoding="utf-8")
        puestas = {l.split("=")[0] for l in unidad.splitlines() if "=" in l and not l.startswith("#")}
        self.assertFalse(puestas & {"RestrictSUIDSGID", "RestrictNamespaces", "ProtectKernelTunables", "ProtectKernelLogs", "ProtectProc"})
        self.assertLessEqual({"NoNewPrivileges", "CapabilityBoundingSet", "ProtectSystem", "ProtectHome", "IPAddressDeny"}, puestas)

    def test_aviso_de_apparmor(self):
        with base.tempfile.TemporaryDirectory() as d:
            for texto, limita in (("1\n", True), ("0\n", False)):
                Path(d, "x").write_text(texto)
                self.assertIs(vig.apparmor_limita(str(Path(d, "x"))), limita)
            self.assertIs(vig.apparmor_limita(str(Path(d, "no_existe"))), False)

    def test_comandos_git_disfrazados(self):
        ejemplo = json.loads((RAIZ / "config.ejemplo.json").read_text(encoding="utf-8"))
        for c in ("/usr/bin/git push", "git --no-pager push *", "git -c x=y status", "git push\n", " "):
            with self.subTest(c), base.tempfile.TemporaryDirectory() as d:
                Path(d, "c.json").write_text(json.dumps(dict(ejemplo, comandos=[c])))
                with self.assertRaises(configuracion.ErrorConfiguracion):
                    configuracion.cargar_config(Path(d, "c.json"))


if __name__ == "__main__":
    unittest.main()
