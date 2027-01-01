"""Lanzar claude aislado y detenerlo sin dejar hijos vivos.

Derivado de leftover (MIT, (c) su autor original; aviso completo en LICENSE.leftover).
"""
import ctypes
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import red

VAR_TOKEN = "AGENTES_TOKEN_TAREA"
VAR_LLAVE = "ANTHROPIC_API_KEY"     # solo la reciben las tareas que se pagan con créditos
MCP = "agentes"
MCP_HERRAMIENTAS = ("ver_mi_tarea", "reportar_avance", "entregar", "dejar_nota", "leer_notas", "pedir_aprobacion")
# Lista de lo que SÍ pasa: así no se cuela ninguna clave de API, URL base ni variable de otro proveedor.
VARIABLES_PERMITIDAS = ("PATH", "USER", "LOGNAME", "HOME")
CASA_AISLADA = "/tmp/casa"
RED_AISLADA, PUENTE_AISLADO, PYTHON = "/tmp/red", "/tmp/puente.py", "/usr/bin/python3"
ETC_VISIBLE = ("ssl", "ca-certificates", "passwd", "group", "nsswitch.conf", "hosts", "resolv.conf",
               "ld.so.cache", "ld.so.conf", "ld.so.conf.d", "alternatives", "localtime", "mime.types", "fonts")

_candado = threading.RLock()
_propios = set()    # consultas cortas del vigilante, que no se deben matar al cerrar una tarea


def ruta_claude(cfg):
    ruta = shutil.which(os.path.expanduser(cfg["claude"]))
    if not ruta:
        raise FileNotFoundError("No se encontró el programa claude: {}".format(cfg["claude"]))
    return os.path.realpath(ruta)


def entorno_limpio(cfg, **extra):
    env = {k: os.environ[k] for k in VARIABLES_PERMITIDAS if k in os.environ}
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    env.update(LANG="C.UTF-8", TZ="UTC", DISABLE_AUTOUPDATER="1", CLAUDE_CODE_DISABLE_ARTIFACT="1",
               CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", CLAUDE_CODE_DISABLE_BACKGROUND_TASKS="1",
               GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1")
    if cfg.get("carpeta_claude"):
        env["CLAUDE_CONFIG_DIR"] = cfg["carpeta_claude"]
    i = cfg["identidad_git"]
    for quien in ("AUTHOR", "COMMITTER"):
        env["GIT_{}_NAME".format(quien)], env["GIT_{}_EMAIL".format(quien)] = i["nombre"], i["correo"]
    env.update(extra)
    return env


def ejecutar_corto(orden, env, limite, cwd):
    """Comando breve y de confianza. Devuelve (código, salida)."""
    with _candado:
        p = subprocess.Popen(orden, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        _propios.add(p.pid)
    try:
        salida, _ = p.communicate(timeout=limite)
        return p.returncode, salida.decode("utf-8", "replace")
    finally:
        if p.poll() is None:
            _matar_grupo(p.pid)
            p.wait()
        p.stdout.close()
        with _candado:
            _propios.discard(p.pid)


# ---- aislamiento ---------------------------------------------------------------------------

def aislar(cfg, orden, cwd, escritura=(), lectura=(), sockets=None, montar=()):
    """Envuelve la orden con bwrap: solo existe lo que se monta aquí.

    /home, /root, /run (socket de Docker), /etc/agentes y los datos del vigilante no aparecen.
    Nunca hay red: solo un `lo` vacío. Con `sockets` la orden sale por el proxy del vigilante (red.py).
    """
    if cfg["aislamiento"] == "ninguno":
        return list(orden)
    b = ["bwrap", "--die-with-parent", "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
         "--unshare-net",
         "--ro-bind", "/usr", "/usr", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--dir", CASA_AISLADA]
    for d in ("bin", "sbin", "lib", "lib64", "lib32"):
        if os.path.islink("/" + d):
            b += ["--symlink", os.readlink("/" + d), "/" + d]
        elif os.path.isdir("/" + d):
            b += ["--ro-bind", "/" + d, "/" + d]
    for n in ETC_VISIBLE:
        r = "/etc/" + n
        if os.path.exists(r):
            b += ["--ro-bind", os.path.realpath(r), r]
    for r in list(cfg["rutas_solo_lectura"]) + list(lectura):
        b += ["--ro-bind", r, r]
    for r in escritura:
        b += ["--bind", r, r]
    for origen, destino in montar:      # al final: van dentro de la carpeta de trabajo
        b += ["--ro-bind", origen, destino]
    if sockets:
        b += ["--ro-bind", sockets, RED_AISLADA,
              "--ro-bind", str(Path(__file__).resolve().parent / "puente.py"), PUENTE_AISLADO]
        orden = [PYTHON, "-I", "-S", PUENTE_AISLADO, RED_AISLADA, str(red.PUERTO_SALIDA), str(red.PUERTO_SERVIDOR),
                 "--"] + list(orden)
    return b + ["--chdir", cwd, "--"] + list(orden)


def entorno_red():
    """Variables para que claude use el proxy. Los puertos locales del sandbox van directo al puente."""
    r = {"CLAUDE_CODE_PROXY_RESOLVES_HOSTS": "1"}
    for n, v in (("HTTPS_PROXY", "http://127.0.0.1:{}".format(red.PUERTO_SALIDA)), ("NO_PROXY", "127.0.0.1,localhost")):
        r[n] = r[n.lower()] = v
    return r


def url_servidor(cfg):
    """Dirección del servidor vista desde la tarea."""
    if cfg["aislamiento"] == "bwrap" and urlsplit(cfg["servidor_url"]).scheme == "http":
        return "http://127.0.0.1:{}".format(red.PUERTO_SERVIDOR)
    return cfg["servidor_url"]


# ---- orden de claude -----------------------------------------------------------------------

def reglas_permiso(herramientas, comandos):
    """--allowedTools. Edit(*) y Write(*) solo valen dentro de la carpeta de trabajo; el nombre
    a secas valdría en todo el disco. Read, Glob y Grep ya funcionan en la carpeta y no se amplían."""
    r = ["{}(*)".format(h) for h in herramientas if h in ("Edit", "Write")]
    r += [h for h in herramientas if h in ("WebSearch", "WebFetch")]
    if "Bash" in herramientas:
        r += ["Bash({})".format(c) for c in comandos]
    return r + ["mcp__{}__{}".format(MCP, h) for h in MCP_HERRAMIENTAS]


def ajustes_claude(cfg, herramientas):
    a = {"enableArtifact": False,
         "attribution": {"commit": "", "pr": ""},   # los commits salen sin firma de coautoría
         "permissions": {"disableBypassPermissionsMode": "disable", "deny": [
             "Read(**/.env)", "Read(**/.env.*)", "Read(**/*.pem)", "Read(**/*.key)", "Read(**/id_rsa*)",
             "Read(**/id_ed25519*)", "Read(**/.credentials.json)", "Edit(**/.git/**)",
             "Bash(git push *)", "Bash(git remote *)", "Bash(sudo *)", "Bash(docker *)"]}}
    if cfg["carpeta_claude"]:       # «//» es ruta absoluta; con «**/» solo valdría dentro del trabajo
        a["permissions"]["deny"] += ["Read(/{}/.credentials.json)".format(cfg["carpeta_claude"]),
                                     "Edit(/{}/**)".format(cfg["carpeta_claude"])]
    if "WebFetch" in herramientas:      # el proxy ya niega la red interna; los puertos del propio sandbox no pasan por él
        a["permissions"]["deny"] += ["WebFetch(domain:{})".format(d) for d in dict.fromkeys(
            ("localhost", "127.0.0.1", urlsplit(cfg["servidor_url"]).hostname))]
    if "Bash" in herramientas:
        a["sandbox"] = {
            "enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False,
            "autoAllowBashIfSandboxed": False, "excludedCommands": [],
            "network": {"allowedDomains": cfg["dominios_comandos"], "strictAllowlist": True},
            "credentials": {"envVars": [{"name": n, "mode": "deny"} for n in (VAR_TOKEN, VAR_LLAVE)]}}
        if cfg["carpeta_claude"]:
            a["sandbox"]["credentials"]["files"] = [
                {"path": os.path.join(cfg["carpeta_claude"], ".credentials.json"), "mode": "deny"}]
    return a


def preparar_orden(cfg, privada, trabajo, herramientas, modelo, max_turnos, sesion_id, reglas, sockets=None, montar=(),
                   tope_usd=None):
    """Escribe los archivos privados de la tarea y devuelve la orden completa.

    El token no va en ningún argumento ni archivo: mcp.json lo toma de una variable de entorno.
    El encargo entra por stdin.
    """
    archivos = {
        "mcp.json": {"mcpServers": {MCP: {"type": "http", "url": url_servidor(cfg) + "/mcp/agente",
                                          "headers": {"Authorization": "Bearer ${" + VAR_TOKEN + "}"}}}},
        "ajustes.json": ajustes_claude(cfg, herramientas)}
    for nombre, dato in archivos.items():
        Path(privada, nombre).write_text(json.dumps(dato, indent=1), encoding="utf-8")
    Path(privada, "reglas.txt").write_text(reglas, encoding="utf-8")
    claude = ruta_claude(cfg)
    orden = [claude, "-p", "--output-format", "stream-json", "--verbose",
             "--permission-mode", "dontAsk", "--permission-prompts", "none", "--restricted",
             "--setting-sources", "", "--settings", str(Path(privada, "ajustes.json")),
             "--strict-mcp-config", "--mcp-config", str(Path(privada, "mcp.json")),
             "--disable-slash-commands", "--no-chrome", "--model", modelo, "--max-turns", str(max_turnos),
             "--append-system-prompt-file", str(Path(privada, "reglas.txt")),
             "--tools", ",".join(herramientas),
             "--allowedTools", ",".join(reglas_permiso(herramientas, cfg["comandos"]))]
    if tope_usd is not None:
        orden += ["--max-budget-usd", "{:.4f}".format(tope_usd)]
    if sesion_id:
        orden += ["--resume", sesion_id]
    return aislar(cfg, orden, str(trabajo), escritura=[str(trabajo)] + (
        [cfg["carpeta_claude"]] if cfg["carpeta_claude"] else []), lectura=[claude, str(privada)], sockets=sockets, montar=montar)


# ---- árbol de procesos ---------------------------------------------------------------------

def adoptar_huerfanos():
    """Los nietos que pierden a su padre pasan a ser hijos del vigilante y se pueden cerrar."""
    try:
        ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0)   # PR_SET_CHILD_SUBREAPER
    except (OSError, AttributeError):
        pass


def morir_con_el_padre():
    """Si el proceso que abre los carriles muere de golpe, ninguno se queda trabajando solo."""
    padre = os.getppid()
    try:
        ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0)     # PR_SET_PDEATHSIG
    except (OSError, AttributeError):
        pass
    if os.getppid() != padre:       # murió justo antes de pedirlo
        os._exit(1)


def _procesos():
    """{pid: (padre, estado, nombre)}"""
    r = {}
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                t = Path("/proc", d, "stat").read_text(errors="replace")
            except OSError:
                continue
            resto = t[t.rindex(")") + 2:].split()
            r[int(d)] = (int(resto[1]), resto[0], t[t.index("(") + 1:t.rindex(")")])
    return r


def descendientes(raiz, tabla=None):
    tabla = _procesos() if tabla is None else tabla
    hijos = {}
    for pid, (padre, _, _) in tabla.items():
        hijos.setdefault(padre, []).append(pid)
    r, cola = [], list(hijos.get(raiz, []))
    while cola:
        p = cola.pop()
        r.append(p)
        cola += hijos.get(p, [])
    return r


def _matar(pid):
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _matar_grupo(pgid):
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def pedir_cierre(p):
    """SIGINT a claude. Si va dentro de bwrap se avisa a claude y no a bwrap, que moriría al instante."""
    tabla, pid = _procesos(), p.pid
    while tabla.get(pid, (0, "", ""))[2] == "bwrap":
        hijos = [h for h, (padre, _, _) in tabla.items() if padre == pid]
        if not hijos:
            break
        pid = min(hijos)
    try:
        os.kill(pid, signal.SIGINT)
    except ProcessLookupError:
        pass


def matar_todo(p):
    """SIGKILL al grupo completo y a los hijos que se salieron de él. Devuelve cuántos quedaban."""
    with _candado:
        vistos = set()
        for _ in range(20):
            tabla = _procesos()
            ajenos = set(_propios)
            for x in _propios:
                ajenos.update(descendientes(x, tabla))
            vivos = [x for x in descendientes(os.getpid(), tabla) if x not in ajenos and tabla[x][1] != "Z"]
            if not vivos and p.poll() is not None:
                break
            vistos.update(vivos)
            _matar_grupo(p.pid)
            for x in vivos:
                _matar(x)
            time.sleep(0.05)
        for x, (padre, estado, _) in _procesos().items():   # recoger zombis adoptados
            if padre == os.getpid() and estado == "Z" and x not in _propios and x != p.pid:
                try:
                    os.waitpid(x, os.WNOHANG)
                except ChildProcessError:
                    pass
        return len(vistos - {p.pid})


# ---- lectura del flujo ---------------------------------------------------------------------

UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z", re.I)


class Flujo:
    """Acumula lo que dice el stream-json de una tarea."""

    def __init__(self, herramientas, exige_sandbox, con_creditos=False):
        self.permitidas = set(herramientas) | {"mcp__{}__{}".format(MCP, h) for h in MCP_HERRAMIENTAS} | {
            "EndConversation"}
        self.exige_sandbox, self.con_creditos = exige_sandbox, con_creditos
        self.costo = None       # dólares, según Claude Code; None si no lo dijo
        self.sesion_id = self.version = self.resultado = self.subtipo = None
        self.iniciado = self.es_error = False
        self.alarma = None      # motivo grave: se detiene la corrida
        self.limites = []       # rate_limit_info pendientes de entregar al medidor
        self._mensajes, self._final = {}, None
        self._turnos_final = None

    def linea(self, texto):
        try:
            o = json.loads(texto)
        except ValueError:
            return
        if not isinstance(o, dict):
            return
        t = o.get("type")
        if t == "system" and o.get("subtype") == "init":
            self._inicio(o)
        elif t == "rate_limit_event":
            self.limites.append(o.get("rate_limit_info"))
        elif t == "assistant" and isinstance(o.get("message"), dict):
            if not self.iniciado:
                self.alarma = self.alarma or "Claude respondió sin el evento de inicio"
            m = o["message"]
            self._mensajes[m.get("id") or len(self._mensajes)] = (
                self._tokens(m.get("usage")), not o.get("parent_tool_use_id"))
        elif t == "result":
            self.resultado = o.get("result") if isinstance(o.get("result"), str) else ""
            self.es_error, self.subtipo = o.get("is_error") is not False, o.get("subtype")
            self._final = self._tokens(o.get("usage"))
            c = o.get("total_cost_usd")
            self.costo = c if isinstance(c, (int, float)) and not isinstance(c, bool) and 0 <= c < 1e6 else None
            self._turnos_final = o.get("num_turns") if isinstance(o.get("num_turns"), int) else None

    def _inicio(self, o):
        self.iniciado = True
        self.version = o.get("claude_code_version")
        if UUID.match(str(o.get("session_id"))):
            self.sesion_id = o["session_id"]
        servidores = o.get("mcp_servers") if isinstance(o.get("mcp_servers"), list) else []
        estado = {s.get("name"): s.get("status") for s in servidores if isinstance(s, dict)}
        sobran = set(o.get("tools") or []) - self.permitidas
        if self.con_creditos and o.get("apiKeySource") != VAR_LLAVE:
            self.alarma = "Claude no usa la llave de la API (apiKeySource: {})".format(o.get("apiKeySource"))
        elif not self.con_creditos and o.get("apiKeySource") != "none":
            self.alarma = "Claude no usa la suscripción (apiKeySource: {})".format(o.get("apiKeySource"))
        elif o.get("permissionMode") != "dontAsk":
            self.alarma = "Modo de permisos inesperado: {}".format(o.get("permissionMode"))
        elif sobran:
            self.alarma = "Herramientas fuera de la lista: " + ", ".join(sorted(map(str, sobran)))
        elif set(estado) != {MCP} or estado[MCP] not in ("connected", "pending"):
            self.alarma = "MCP inesperado o sin conexión: {}".format(estado)
        elif self.exige_sandbox and o.get("sandbox_enabled") is not True:
            self.alarma = "El sandbox de comandos no está activo"

    @staticmethod
    def _tokens(u):
        """Tokens nuevos: entrada, salida y escritura de caché. No suma lecturas de caché."""
        u = u if isinstance(u, dict) else {}
        return sum(u.get(k) or 0 for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens"))

    @property
    def tokens(self):
        return max(self._final or 0, sum(t for t, _ in self._mensajes.values()))

    @property
    def turnos(self):
        """Al interrumpirla, Claude informa num_turns contado de otra forma, varias veces mayor. Con ese número la tarea
        no podría retomarse, así que ahí vale la cuenta de mensajes."""
        contados = sum(1 for _, principal in self._mensajes.values() if principal)
        if self._turnos_final is None or contados and self.subtipo not in ("success", "error_max_turns"):
            return contados
        return self._turnos_final
