"""Levanta el servidor real (servidor/compose.yaml) y el vigilante real sobre una carpeta temporal propia."""
import atexit
import fcntl
import http.cookiejar
import ipaddress
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
IMAGEN, PROYECTO = "tlacuache-prueba-servidor:local", "tlacuache-prueba"
SUBRED = os.environ.get("TLACUACHE_PRUEBA_SUBRED", "10.213.62.0/24")
TOPES = {"reserva_semanal": 30, "tope_cinco_horas": 80, "max_turnos": 60, "max_minutos": 45, "max_paralelo": 1,
         "automatico_permitido": False, "lectura_max_segundos": 300}
CLAVE = "clave-ficticia-de-prueba"


def orden(*args, **k):
    r = subprocess.run(["nice", "-n", "10"] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, **k)
    if r.returncode:
        raise RuntimeError("{} falló: {}".format(" ".join(args[:4]), (r.stderr or r.stdout)[-1500:]))
    return r.stdout


def compilar():
    orden("docker", "build", "-q", "--target", "final", "-t", IMAGEN, str(RAIZ / "servidor"))


def exigir_subred_libre():
    mia = ipaddress.ip_network(SUBRED)
    ocupadas = [l.split()[0] for l in orden("ip", "-4", "route").splitlines()]
    ids = orden("docker", "network", "ls", "-q").split()
    ocupadas += orden("docker", "network", "inspect", "-f", "{{range .IPAM.Config}}{{.Subnet}} {{end}}", *ids).split()
    for o in ocupadas:
        try:
            red = ipaddress.ip_network(o, strict=False)
        except ValueError:
            continue
        if red.version == 4 and red.prefixlen and red.overlaps(mia):
            raise RuntimeError("La subred {} ya está en uso ({}). Elige otra con TLACUACHE_PRUEBA_SUBRED".format(SUBRED, o))


class Respuesta(Exception):
    def __init__(self, codigo, dato):
        super().__init__("{} {}".format(codigo, dato))
        self.codigo, self.dato = codigo, dato


class Entorno:
    automatico = False

    def __init__(self):
        self.candado = open(os.path.join(tempfile.gettempdir(), "tlacuache-prueba-{}.lock".format(os.getuid())), "w")
        fcntl.flock(self.candado, fcntl.LOCK_EX)      # un escenario a la vez: comparten subred y proyecto
        self.tmp = Path(tempfile.mkdtemp(prefix="tlacuache-prueba-"))
        self.p, self.csrf, self.arriba = None, "", False
        atexit.register(self.cerrar)
        for s in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(s, lambda *_: sys.exit(1))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.puerto = s.getsockname()[1]
        self.url = "http://127.0.0.1:{}".format(self.puerto)
        self.abre = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    # ---- arranque y cierre ----

    def servidor(self):
        exigir_subred_libre()
        sal = orden("docker", "run", "--rm", "-i", "--network", "none", "--memory", "200m", "--cpus", "1",
                    "--name", PROYECTO + "-preparar", IMAGEN, "python", "-m", "app.preparar", input=CLAVE + "\n")
        self.secretos = dict(l.split("=", 1) for l in sal.splitlines() if "=" in l)
        (self.tmp / "imagen.yaml").write_text("services:\n  servidor:\n    image: {}\n    restart: \"no\"\n".format(IMAGEN))
        (self.tmp / "vacio.env").write_text("")
        self.arriba = True
        self.compose("up", "-d", "--no-build")
        self.contenedor = self.compose("ps", "-q", "servidor").strip()
        self.esperar(self.sano, 30, "que el servidor responda")
        self.csrf = self.panel("POST", "/entrar", clave=CLAVE)["csrf"]

    def compose(self, *args):
        env = {k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ}
        env.update(self.secretos, SUBRED=SUBRED, PUERTO=str(self.puerto))
        # --env-file vacío: nunca se lee el .env de una instalación
        return orden("docker", "compose", "-p", PROYECTO, "--env-file", str(self.tmp / "vacio.env"), "-f",
                     str(RAIZ / "servidor" / "compose.yaml"), "-f", str(self.tmp / "imagen.yaml"), *args, env=env)

    def sano(self):
        try:
            return self.http("GET", "/salud")["ok"]
        except (OSError, Respuesta):
            return False

    def apagar_servidor(self):
        orden("docker", "stop", "-t", "5", self.contenedor)

    def encender_servidor(self):
        orden("docker", "start", self.contenedor)
        self.esperar(self.sano, 30, "que el servidor vuelva")

    def preparar_vigilante(self, **config):
        """Un repo ficticio, un claude falso y la configuración, todo dentro de la carpeta temporal."""
        for d in ("bin", "claude_cfg", "repo"):
            (self.tmp / d).mkdir()
        shutil.copy(str(AQUI / "claude_falso.py"), str(self.tmp / "bin" / "claude"))
        (self.tmp / "bin" / "claude").chmod(0o755)
        self.guion()
        self.git("init", "-q")
        (self.tmp / "repo" / "saludo.py").write_text("def saludo():\n    return 'hola'\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "Primer commit")
        (self.tmp / "topes.json").write_text(json.dumps(dict(TOPES, automatico_permitido=self.automatico)))
        (self.tmp / "token").write_text(self.secretos["TOKEN_VIGILANTE"])
        (self.tmp / "token").chmod(0o600)
        self.config(**config)

    def config(self, **k):
        (self.tmp / "config.json").write_text(json.dumps(dict({
            "servidor_url": self.url, "archivo_token": "token", "archivo_topes": "topes.json", "carpeta_datos": "datos",
            "claude": str(self.tmp / "bin" / "claude"), "carpeta_claude": str(self.tmp / "claude_cfg"),
            "aislamiento": "bwrap", "rutas_solo_lectura": [str(self.tmp / "bin")], "dominios_claude": [],
            "disco_libre_min_mb": 200, "repos": {"proyecto-ficticio": {"ruta": str(self.tmp / "repo")}}}, **k)))

    def git(self, *args, en=None):
        return orden("git", "-c", "user.name=Prueba", "-c", "user.email=prueba@localhost", *args,
                     cwd=str(en or self.tmp / "repo"))

    def vigilante(self):
        self.salida = open(str(self.tmp / "vigilante.salida"), "a")
        self.p = subprocess.Popen(["nice", "-n", "10", sys.executable, "-B", str(AQUI / "lanzador.py"), "correr", "--config",
                                   str(self.tmp / "config.json")], stdout=self.salida, stderr=subprocess.STDOUT)
        self.esperar(lambda: self.panel("GET", "/resumen")["uso_vigente"] and
                     (self.panel("GET", "/resumen")["uso"] or {}).get("confiable"), 20, "la primera lectura del uso")

    def parar_vigilante(self):
        if self.p and self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(25)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        if self.p:
            self.salida.close()
        self.p = None

    def cerrar(self):
        atexit.unregister(self.cerrar)
        try:
            self.parar_vigilante()
        finally:
            if self.arriba:
                self.arriba = False
                self.compose("down", "-v", "-t", "3")     # por nombre de proyecto: solo lo de esta prueba
            if os.environ.get("TLACUACHE_PRUEBA_CONSERVAR"):
                print("Datos en", self.tmp)
            else:
                shutil.rmtree(str(self.tmp), ignore_errors=True)
            self.candado.close()

    # ---- servidor ----

    def http(self, metodo, ruta, cuerpo=None, **cab):
        q = urllib.request.Request(self.url + ruta, method=metodo, headers=dict({"Content-Type": "application/json"}, **cab),
                                   data=None if cuerpo is None else json.dumps(cuerpo).encode())
        try:
            with self.abre.open(q, timeout=10) as r:
                return json.loads(r.read().decode() or "null")
        except urllib.error.HTTPError as e:
            t = e.read().decode()
            raise Respuesta(e.code, json.loads(t) if t.startswith("{") else t)

    def panel(self, metodo, ruta, **cuerpo):
        """Lo mismo que hace el navegador: cookie de sesión y CSRF."""
        return self.http(metodo, "/api/panel" + ruta, None if metodo == "GET" else cuerpo, **{"X-CSRF": self.csrf})

    def admin(self, herramienta, **args):
        r = self.http("POST", "/mcp/admin", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                             "params": {"name": herramienta, "arguments": args}},
                      Authorization="Bearer " + self.secretos["TOKEN_ADMIN"],
                      Accept="application/json, text/event-stream", **{"MCP-Protocol-Version": "2025-06-18"})["result"]
        texto = r["content"][0]["text"] if r.get("content") else ""
        if r.get("isError"):
            raise Respuesta("MCP", texto)
        return r.get("structuredContent") or texto

    def sql(self, consulta, *valores):
        """Solo para fingir el paso del tiempo o un servidor alterado."""
        orden("docker", "exec", self.contenedor, "python", "-c",
              "import json,sqlite3,sys; c=sqlite3.connect('/datos/agentes.db',timeout=10); "
              "c.execute(sys.argv[1], json.loads(sys.argv[2])); c.commit()", consulta, json.dumps(valores))

    def proponer(self, agentes, tareas=None, **k):
        """agentes: {id: porcentaje} o {id: (porcentaje, encargo, repo)}."""
        lista = [dict(zip(("agente", "porcentaje", "encargo", "repo"), (a,) + (v if isinstance(v, tuple) else (v,))))
                 for a, v in agentes.items()]
        return self.panel("POST", "/corridas", objetivo="Prueba con datos ficticios", perfil="codigo", agentes=lista,
                          **dict({"tareas": tareas} if tareas else {}, **k))["id"]

    def aprobar(self, cid):
        return self.panel("POST", "/corridas/{}/aprobar".format(cid), clave=CLAVE)

    def reanudar(self, cid):
        return self.panel("POST", "/corridas/{}/reanudar".format(cid), clave=CLAVE)

    def corrida(self, cid):
        return self.panel("GET", "/corridas/{}".format(cid))

    def esperar_estado(self, cid, *estados, limite=25):
        return self.esperar(lambda: (lambda c: c["estado"] in estados and c)(self.corrida(cid)), limite,
                            "que la corrida {} quede {}".format(cid, "/".join(estados)))

    # ---- claude falso y observación ----

    def guion(self, cinco=4, semana=16, **k):
        r = self.tmp / "bin" / "guion.json"
        r.with_suffix(".tmp").write_text(json.dumps(dict(k, cinco=cinco, semana=semana)))
        os.replace(str(r.with_suffix(".tmp")), str(r))

    def equipo(self, **agentes):
        """Lo que hará cada agente de un espacio: {agente: {ronda: [pasos]}}."""
        r = self.tmp / "bin" / "equipo.json"
        r.with_suffix(".nuevo").write_text(json.dumps(agentes))
        os.replace(str(r.with_suffix(".nuevo")), str(r))

    def seguir(self, nombre="seguir"):
        (self.tmp / "bin" / nombre).touch()

    def sesion(self, tid):
        """Lo que anotó el claude falso de esa tarea, o None."""
        r = [json.loads(f.read_text()) for f in (self.tmp / "claude_cfg" / "sesiones").glob("*.json")] \
            if (self.tmp / "claude_cfg" / "sesiones").exists() else []
        r = [s for s in r if s["tarea"] == str(tid)]
        assert len(r) < 2, "la tarea {} abrió {} sesiones".format(tid, len(r))
        return r[0] if r else None

    def en_paso(self, tid, paso="espera", limite=20):
        return self.esperar(lambda: (lambda s: s and s["diario"].get("pasos", [])[-1:] == [paso] and s)(self.sesion(tid))
                            if self.vivos(tid) else None, limite, "que la tarea {} llegue a «{}»".format(tid, paso))

    def vivos(self, tid):
        """Procesos del claude falso de esa tarea, vistos desde el equipo."""
        marca, r = str(self.tmp / "datos" / "privada" / str(tid)).encode(), []
        for d in os.listdir("/proc"):
            if d.isdigit():
                try:
                    if marca + b"/" in Path("/proc", d, "cmdline").read_bytes():
                        r.append(int(d))
                except OSError:
                    pass
        return r

    def lanzadas(self):
        r = self.tmp / "datos" / "registros"
        return sorted(f.stem for f in r.glob("*.jsonl")) if r.exists() else []

    def registro(self):
        return (self.tmp / "datos" / "vigilante.log").read_text()

    def esperar(self, f, limite=20, que="la condición"):
        fin = time.monotonic() + limite
        while time.monotonic() < fin:
            r = f()
            if r:
                return r
            time.sleep(0.25)
        raise AssertionError("No ocurrió en {} s: {}".format(limite, que))


class Relevo:
    """Otro vigilante con su carpeta, su token, su claude falso y sus topes. Con el principal solo comparte el servidor."""

    def __init__(self, e, nombre="Casa"):
        self.e, self.tmp, self.p = e, e.tmp / "relevo", None
        r = e.panel("POST", "/equipos", nombre=nombre, clave=CLAVE)
        self.id = r["id"]
        for d in ("bin", "claude_cfg"):
            (self.tmp / d).mkdir(parents=True)
        shutil.copy(str(AQUI / "claude_falso.py"), str(self.tmp / "bin" / "claude"))
        (self.tmp / "bin" / "claude").chmod(0o755)
        self.guion()
        (self.tmp / "topes.json").write_text(json.dumps(dict(TOPES, automatico_permitido=True)))
        (self.tmp / "token").write_text(r["token"])
        (self.tmp / "token").chmod(0o600)
        (self.tmp / "config.json").write_text(json.dumps({
            "servidor_url": e.url, "archivo_token": "token", "archivo_topes": "topes.json", "carpeta_datos": "datos",
            "claude": str(self.tmp / "bin" / "claude"), "carpeta_claude": str(self.tmp / "claude_cfg"), "relevo": True,
            "aislamiento": "bwrap", "rutas_solo_lectura": [str(self.tmp / "bin")], "dominios_claude": [], "disco_libre_min_mb": 200}))

    guion, equipo, seguir, sesion, vivos, en_paso = (getattr(Entorno, n) for n in ("guion", "equipo", "seguir", "sesion", "vivos", "en_paso"))

    def esperar(self, *a):
        return self.e.esperar(*a)

    def ver(self):
        return next(x for x in self.e.panel("GET", "/equipos") if x["id"] == self.id)

    def encender(self):
        self.salida = open(str(self.tmp / "vigilante.salida"), "a")
        self.p = subprocess.Popen(["nice", "-n", "10", sys.executable, "-B", str(AQUI / "lanzador.py"), "correr", "--config",
                                   str(self.tmp / "config.json")], stdout=self.salida, stderr=subprocess.STDOUT)
        self.esperar(lambda: self.ver()["conectado"] and self.ver()["semanal"] is not None, 20, "que se conecte el relevo")

    def matar(self):
        """Como si se fuera la luz: sin cierre limpio y con todo lo suyo."""
        hijos = [d for d in os.listdir("/proc") if d.isdigit() and str(self.tmp).encode() in self._orden(d)]
        for d in [str(self.p.pid)] + hijos:
            try:
                os.kill(int(d), signal.SIGKILL)
            except OSError:
                pass
        self.p.wait()

    @staticmethod
    def _orden(d):
        try:
            return Path("/proc", d, "cmdline").read_bytes()
        except OSError:
            return b""

    def cerrar(self):
        if self.p and self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(25)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        if self.p:
            self.salida.close()


def pasos(*p):
    return "@@ " + json.dumps(p, ensure_ascii=False)
