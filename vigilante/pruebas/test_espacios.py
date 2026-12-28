"""Rondas de un espacio e internet: archivos de rondas anteriores, qué red ve cada tarea y qué no recibe quien navega."""
import json
import socket
import unittest
from unittest import mock

from pruebas.test_ataques import Banco
from pruebas.test_vigilante import TOPES

import configuracion
import proceso
import red
import vigilante as vig

RONDA = {"modo": "espacio", "agentes": [], "espacio": {"id": 3}}


class Rondas(Banco):
    def setUp(self):
        super().setUp()
        self.cfg["herramientas"] += ["WebSearch", "WebFetch"]

    def permitir(self, si=True):
        (self.tmp / "topes.json").write_text(json.dumps(dict(TOPES, automatico_permitido=si)))

    def ronda(self, n):
        self.srv.corrida = {"id": n, "estado": "aprobada", "config": RONDA}
        self.esperar(lambda: self.v.latido.corrida()["id"] == n)

    def previas(self, **k):
        return self.dentro("""
for raiz, _, fs in os.walk("previas"):
    for f in fs:
        r[os.path.join(raiz, f)] = open(os.path.join(raiz, f), errors="replace").read()[:20]
        try:
            open(os.path.join(raiz, f), "a"); r["ESCRIBE"] = 1
        except OSError:
            pass
""", **k)

    def test_una_ronda_exige_automatico_permitido(self):
        self.guion()
        self.ronda(10)
        self.tarea(id=7, espacio=3)
        self.assertFalse(self.v.paso())
        self.assertIn("no está permitido en los topes", self.v.situacion["motivo"])
        self.permitir()
        self.assertTrue(self.v.paso())

    def test_archivos_de_la_ronda_anterior_en_solo_lectura(self):
        self.permitir()
        self.guion()
        self.ronda(10)
        self.correr_una(id=7, espacio=3)
        self.ronda(11)
        r = self.previas(id=8, espacio=3, previas_espacio=[7])
        self.assertEqual((r.get("previas/7/texto.txt"), r.get("ESCRIBE")), ("hola", None))

    def test_nunca_de_otro_espacio_ni_a_una_corrida_normal(self):
        self.permitir()
        self.guion()
        self.ronda(10)
        self.correr_una(id=7, espacio=3)
        self.ronda(11)
        for n, espacio in ((8, 4), (9, None)):
            self.v.estado["corridas"].clear()
            self.correr_una(id=n, espacio=espacio, previas_espacio=[7])
            self.assertIn("es de otro espacio", self.srv.eventos[-1]["error"])
        self.v.estado["corridas"].clear()
        self.correr_una(id=12, espacio=3, entregas_previas=[7])     # como de la misma corrida tampoco
        self.assertIn("es de otra corrida", self.srv.eventos[-1]["error"])

    def test_quien_navega_no_recibe_codigo(self):
        self.permitir()
        self.crear_repo()
        self.guion()
        self.ronda(10)
        self.correr_una(id=6, espacio=3)
        self.correr_una(id=7, espacio=3, repo="proyecto")
        self.ronda(11)
        r = self.previas(id=8, espacio=3, previas_espacio=[6, 7], herramientas=["Read", "WebFetch"])
        self.assertEqual([k for k in r if "/7/" in k], [])
        self.assertIn("previas/6/texto.txt", r)
        self.assertIn("no recibe la entrega 7", (self.v.datos / "vigilante.log").read_text())
        self.assertTrue([k for k in self.previas(id=9, espacio=3, previas_espacio=[6, 7]) if "/7/" in k])      # sin internet, sí

    def test_quien_navega_no_ve_repos_ni_secretos(self):
        self.crear_repo()
        ocultos = [str(self.repo), self.cfg["archivo_token"], self.cfg["archivo_topes"], str(self.v.datos / "estado.json"),
                   str(self.v.datos / "entregas"), "/etc/agentes", "/var/run/docker.sock"]
        r = self.dentro("r['ve'] = [x for x in {!r} if os.path.exists(x)]\nr['env'] = sorted(os.environ)".format(ocultos),
                        id=8, herramientas=["Read", "WebSearch", "WebFetch"])
        self.assertEqual(r["ve"], [])
        self.assertFalse([k for k in r["env"] if "ANTHROPIC" in k or "VIGILANTE" in k])

    def test_red_de_cada_tarea(self):
        """Desde dentro, por el mismo proxy que usa claude."""
        codigo = """
import socket
def pide(d):
    s = socket.create_connection(("127.0.0.1", {}), 5); s.settimeout(5)
    s.sendall(("CONNECT " + d + " HTTP/1.1\\r\\n\\r\\n").encode())
    return s.recv(100).decode().split(" ")[1]
for d in ("sitio.example:443", "10.0.0.5:443", "169.254.169.254:443", "100.100.1.1:443", "127.0.0.1:443", "interno.example:443", "sitio.example:80"):
    r[d] = pide(d)
try:
    socket.create_connection(("1.1.1.1", 443), 2); r["directo"] = "ABIERTO"
except OSError:
    r["directo"] = "cerrado"
""".format(red.PUERTO_SALIDA)
        real = socket.getaddrinfo
        falso = {"sitio.example": "1.1.1.1", "interno.example": "192.168.1.1"}

        def resolver(h, *a, **k):
            return [(0, 0, 0, "", (falso[h], 443))] if h in falso else real(h, *a, **k)

        conecta = socket.create_connection

        def conectar(destino, *a, **k):     # nunca sale a internet de verdad
            if destino[0] != "1.1.1.1":
                return conecta(destino, *a, **k)
            self.salio = True
            raise OSError("prueba")

        with mock.patch.object(red.socket, "getaddrinfo", resolver), mock.patch.object(red.socket, "create_connection", conectar):
            con = self.dentro(codigo, id=8, herramientas=["Read", "WebFetch"])
            self.assertTrue(self.salio)
            self.salio = False
            solo_busca = self.dentro(codigo, id=9, herramientas=["Read", "WebSearch"])
            sin = self.dentro(codigo, id=10, herramientas=["Read"])
        self.assertEqual(con.pop("sitio.example:443"), "502")       # permitido: llegó a intentar la conexión
        self.assertEqual((set(con.values()), con["directo"]), ({"403", "cerrado"}, "cerrado"))
        self.assertFalse(self.salio)
        for r in (sin, solo_busca):
            self.assertEqual((set(r.values()), r["directo"]), ({"403", "cerrado"}, "cerrado"))


class Permisos(unittest.TestCase):
    CFG = {"carpeta_claude": "/c", "servidor_url": "http://100.64.1.2:8710", "dominios_comandos": []}

    def test_internet_solo_con_su_herramienta(self):
        self.assertFalse([x for x in proceso.reglas_permiso(["Read", "Write"], []) if x.startswith("Web")])
        self.assertIn("WebFetch", proceso.reglas_permiso(["Read", "WebFetch"], []))
        f = proceso.Flujo(["Read"], False)
        f.linea(json.dumps({"type": "system", "subtype": "init", "apiKeySource": "none", "permissionMode": "dontAsk",
                            "tools": ["Read", "WebFetch"], "mcp_servers": [{"name": "agentes", "status": "connected"}]}))
        self.assertIn("WebFetch", f.alarma)

    def test_webfetch_no_abre_el_propio_servidor(self):
        niega = proceso.ajustes_claude(self.CFG, ["WebFetch"])["permissions"]["deny"]
        self.assertTrue({"WebFetch(domain:localhost)", "WebFetch(domain:127.0.0.1)", "WebFetch(domain:100.64.1.2)"} <= set(niega))
        self.assertFalse([x for x in proceso.ajustes_claude(self.CFG, ["Read"])["permissions"]["deny"] if x.startswith("Web")])

    def test_no_hay_herramientas_que_publiquen(self):
        self.assertEqual(set(configuracion.HERRAMIENTAS), {"Read", "Glob", "Grep", "Edit", "Write", "WebSearch", "WebFetch", "Bash"})
        self.assertEqual(set(proceso.MCP_HERRAMIENTAS), {"ver_mi_tarea", "reportar_avance", "entregar", "dejar_nota", "leer_notas", "pedir_aprobacion"})

    def test_tarea_con_datos_de_espacio_malos(self):
        base = {"id": 1, "titulo": "T", "instrucciones": "x", "token_agente": "x" * 20, "modelo": "haiku", "herramientas": ["Read"],
                "max_turnos": 1, "max_minutos": 1}
        cfg = dict(configuracion.PREDETERMINADOS)
        self.assertEqual(vig.validar_tarea(base, cfg, set())["previas_espacio"], [])        # servidor anterior
        for mal in ({"espacio": "3"}, {"espacio": True}, {"previas_espacio": ["../7"]}, {"previas_espacio": "7"}):
            with self.subTest(mal), self.assertRaises(vig.ErrorTarea):
                vig.validar_tarea(dict(base, **mal), cfg, set())


del Banco   # aquí solo es base: sus pruebas ya corren en test_ataques

if __name__ == "__main__":
    unittest.main()
