"""Qué le falta a un relevo para hacer las tareas de los repos: comandos, programas y el navegador del taller. Solo avisa.

La lista de comandos llega del panel, así que es un dato ajeno: ningún comando se ejecuta ni se agrega a la configuración. De cada uno se
busca el programa dentro del aislamiento de una tarea. Lo único que se abre es el navegador de un taller que ya es de esta computadora.
"""
import fnmatch
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path

import configuracion
import proceso
from cliente import ErrorServidor

COMANDOS_MAX, LARGO_MAX, FALTAN_MAX = 200, 200, 50
LIMITE_BUSCAR, LIMITE_NAVEGADOR = 30, 60
TALLER = "/opt/agentes/taller"      # donde lo deja taller/instalar.sh
DE_LA_TERMINAL = {"cd", "export", "set", "source", "type", "umask", "unset"}      # no son archivos: los trae la propia terminal

BUSCAR = """for p in "$@"; do
  hay=0
  case "$p" in
    /*) if [ -f "$p" ] && [ -x "$p" ]; then hay=1; fi ;;
    *) IFS=:; for d in $PATH; do if [ -f "$d/$p" ] && [ -x "$d/$p" ]; then hay=1; fi; done; unset IFS ;;
  esac
  echo "$hay"
done"""

# Como lo abre taller/lib/taller.py.
ABRIR = """from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
    b.new_page().goto("about:blank")
    print("ABRE", flush=True)
    b.close()
"""


def limpio(texto, largo=LARGO_MAX):
    """Una sola línea que no puede mover el cursor, borrar la pantalla ni fingir otra línea."""
    return "".join(c if c.isprintable() else " " for c in str(texto))[:largo].strip()


def separar(pedidos):
    """(los que tienen forma de comando, cuántos no). Los que no, ni se buscan ni se muestran."""
    buenos, malos = [], max(0, len(pedidos) - COMANDOS_MAX)
    for c in pedidos[:COMANDOS_MAX]:
        if isinstance(c, str) and len(c) <= LARGO_MAX and configuracion.comando_valido(c):
            buenos.append(c)
        else:
            malos += 1
    return list(dict.fromkeys(buenos)), malos


def _igualar(comando):
    return comando[:-2] + " *" if comando.endswith(":*") else comando


def permitido(comando, propios):
    """Si la lista de aquí ya deja hacer todo lo que ese comando pide: «npm *» incluye «npm test *», y no al revés."""
    return any(fnmatch.fnmatchcase(_igualar(comando), _igualar(p)) for p in propios)


def _dentro(ruta, carpetas):
    ruta = os.path.normpath(ruta)
    return any(ruta == c or ruta.startswith(c.rstrip("/") + "/") for c in map(os.path.normpath, carpetas))


def _de_taller(programa):
    return os.path.isabs(programa) and re.search(r"/taller/(ver|probar)$", programa)


def _prueba(cfg):
    d = Path(cfg["carpeta_datos"], "privada", "prueba-aislamiento")
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def buscar(cfg, programas):
    """Los que no se pueden ejecutar dentro del aislamiento, o None si el aislamiento no abre."""
    if not programas:
        return []
    d = _prueba(cfg)
    try:
        rc, sal = proceso.ejecutar_corto(proceso.aislar(cfg, ["/bin/sh", "-c", BUSCAR, "sh"] + programas, d, escritura=[d]),
                                         proceso.entorno_limpio(cfg), LIMITE_BUSCAR, d)
    except (OSError, subprocess.SubprocessError):
        return None
    hay = sal.split()
    if rc or len(hay) != len(programas):
        return None
    return [p for p, h in zip(programas, hay) if h != "1"]


def navegador_abre(cfg, taller):
    d = _prueba(cfg)
    lectura = [] if _dentro(taller, cfg["rutas_solo_lectura"]) else [taller]       # para saberlo todo de una vez
    tmp = "/tmp" if cfg["aislamiento"] == "bwrap" else tempfile.gettempdir()        # dentro, /tmp es suyo y se borra al cerrar
    try:
        rc, sal = proceso.ejecutar_corto(
            proceso.aislar(cfg, [taller + "/env/bin/python", "-I", "-c", ABRIR], d, escritura=[d], lectura=lectura),
            proceso.entorno_limpio(cfg, HOME=tmp, TMPDIR=tmp, PLAYWRIGHT_BROWSERS_PATH=taller + "/navegador"), LIMITE_NAVEGADOR, d)
    except (OSError, subprocess.SubprocessError):
        return False
    return rc == 0 and "ABRE" in sal


def _falta(que, tareas, arreglo):
    return {"falta": limpio(que, 120), "tareas": limpio(tareas, 300), "arreglo": limpio(arreglo, 500)}


def calcular(cfg, pedidos, navegador=None):
    """Una ficha {falta, tareas, arreglo} por cosa que falta. `navegador(taller)` dice si abre, o None si todavía no se sabe."""
    navegador = navegador or (lambda taller: navegador_abre(cfg, taller))
    pedidos, _ = separar(pedidos)
    if not pedidos:
        return []
    r, propios = [], cfg["comandos"]
    if "Bash" not in configuracion.aceptadas(cfg)["herramientas"]:
        r.append(_falta("permiso para usar la terminal (Bash)", "las que corren pruebas o cualquier otro comando",
                        "agrega \"Bash\" a «herramientas» en config.local.json" if "Bash" not in cfg["herramientas"]
                        else "instala el programa socat"))
    usos = {}
    for c in pedidos:
        usos.setdefault(c.split()[0], c)
    talleres = list(dict.fromkeys(os.path.dirname(p) for p in usos if _de_taller(p)))
    # Un programa con ruta relativa viene dentro del repo: aquí no se puede saber.
    programas = [p for p in usos if p not in DE_LA_TERMINAL and ("/" not in p or os.path.isabs(p))]
    ausentes = buscar(cfg, programas)
    if ausentes is None:
        ninguna = "ninguna, porque el aislamiento no abre. Tampoco se pudo revisar lo demás"
        perdidas = [x for x in cfg["rutas_solo_lectura"] if not os.path.exists(x)]
        r += [_falta("la carpeta " + x, ninguna, "créala o quítala de «rutas_solo_lectura» en config.local.json") for x in perdidas]
        if not perdidas:
            r.append(_falta("el aislamiento de las tareas (bwrap)", ninguna, "corrige los renglones FALTA de «revisar» y repítelo"))
        ausentes, talleres = [], []
    for p in ausentes:
        if os.path.dirname(p) not in talleres:
            r.append(_falta("el programa " + p, "las que usan «{}»".format(usos[p]),
                            "instálalo para todo el equipo, no solo en tu carpeta personal. Si ningún repo lo usa, "
                            "quita ese comando en el equipo principal"))
    # Solo se abre un taller que ya es de aquí: el de siempre, o el que está en los comandos de esta computadora.
    propias = {TALLER} | {os.path.dirname(c.split()[0]) for c in propios if _de_taller(c.split()[0])}
    for t in talleres:
        para = "las que corren pruebas o miran pantallas con el taller"
        if not os.path.isdir(t):
            r.append(_falta("el taller, con su navegador", para, "instala el taller en {}: ve taller/README.md".format(t)))
            continue
        visible = _dentro(t, cfg["rutas_solo_lectura"])
        if not visible:
            r.append(_falta("permiso para leer la carpeta del taller", para,
                            "agrega \"{}\" a «rutas_solo_lectura» en config.local.json".format(t)))
        elif any(os.path.dirname(p) == t for p in ausentes):
            r.append(_falta("una parte del taller", para, "repite taller/instalar.sh: ve taller/README.md"))
        if t in propias and navegador(t) is False:
            r.append(_falta("el navegador del taller", para, "repite taller/instalar.sh: ve taller/README.md"))
    for c in pedidos:
        if not permitido(c, propios):
            r.append(_falta("permiso para «{}»".format(c), "las que usan ese comando",
                            "agrega \"{}\" a «comandos» en config.local.json, si confías en él".format(c)))
    return r


def nombres(fichas):
    """Lo que va en el latido: textos cortos y no más de 50."""
    return [f["falta"] for f in fichas][:FALTAN_MAX]


def pedir(cliente):
    """Los comandos que piden los repos, o None si no se sabe: el panel es anterior o el principal todavía no lo dice."""
    c = cliente.pedir("GET", "/api/vigilante/config")
    v = c.get("comandos_pedidos") if isinstance(c, dict) else None
    return v if isinstance(v, list) else None


def mostrar(cfg, cliente):
    """La parte de «revisar» que es solo de un relevo. No cambia su código de salida."""
    try:
        pedidos = pedir(cliente)
    except ErrorServidor as e:
        print("NOTA  no se pudo preguntar al panel qué comandos piden los repos ({}). Repite «revisar» más tarde".format(limpio(e)))
        return
    if pedidos is None:
        print("NOTA  todavía no se sabe qué comandos piden los repos. Repite «revisar» con el equipo principal encendido y actualizado")
        return
    malos, fichas = separar(pedidos)[1], calcular(cfg, pedidos)
    if malos:
        print("NOTA  no se revisaron {} de los comandos pedidos: no tienen la forma de un comando permitido".format(malos))
    if not fichas:
        print("OK    tiene los comandos y programas que piden los repos")
        return
    for f in fichas:
        print("AVISO le falta {falta}\n        No podrá hacer: {tareas}\n        Arreglo: {arreglo}".format(**f))
    faltan = nombres(fichas)
    print("RESUMEN Puede trabajar, pero le falta: {}{}. Las tareas que lo usen pueden fallar aquí".format(
        ", ".join(faltan[:6]), " y {} más".format(len(fichas) - 6) if len(fichas) > 6 else ""))


class Revision(threading.Thread):
    """En marcha: al arrancar y de vez en cuando, en su propio hilo para no retrasar el latido. El navegador se abre una sola vez."""

    def __init__(self, cfg, cliente, registrar, salir, cada=1800, reintento=60):
        super().__init__(daemon=True)
        self.cfg, self.cliente, self.registrar, self.salir = cfg, cliente, registrar, salir
        self.cada, self.reintento = cada, reintento
        self.faltan = None      # None: no se sabe, y no va en el latido
        self._abre = {}

    def _navegador(self, taller):
        if taller not in self._abre:
            self._abre[taller] = navegador_abre(self.cfg, taller)
        return self._abre[taller]

    def paso(self):
        """Los segundos que faltan para la siguiente vuelta."""
        if os.path.lexists(os.path.join(self.cfg["carpeta_datos"], "STOP")):
            return self.reintento       # con STOP no se abre nada
        try:
            pedidos = pedir(self.cliente)
        except ErrorServidor:
            return self.reintento       # sigue valiendo lo último
        if pedidos is None:
            self.faltan = None
            return self.reintento
        antes, self.faltan = self.faltan, nombres(calcular(self.cfg, pedidos, self._navegador))
        if self.faltan != (antes or []):
            self.registrar("A esta computadora le falta: {}. Detalles con «revisar»".format(", ".join(self.faltan))
                           if self.faltan else "Ya tiene los comandos y programas que piden los repos")
        return self.cada

    def run(self):
        while not self.salir.is_set():
            try:
                espera = self.paso()
            except Exception as e:      # es solo un aviso: no debe detener nada
                self.registrar("No se pudo revisar qué falta: {!r}".format(e))
                espera = self.cada
            self.salir.wait(espera)
