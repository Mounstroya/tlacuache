"""Archivos entre equipos. Todo pasa por el servidor: los equipos no se hablan entre sí.

El principal sube el último commit de los repos que comparte y recoge las ramas que hizo un relevo. Un relevo baja el repo de su
tarea y sube siempre su entrega, porque puede apagarse. Lo que llega se trata como ajeno: se comprueba la suma y solo se sacan
archivos normales, dentro de su carpeta y con tamaño limitado.
"""
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import tarfile
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

import repos
from cliente import ErrorServidor, guardar_json

MAX_REPO = 500 * 1024 * 1024
MAX_ENTREGA = 210 * 1024 * 1024
ARCHIVOS_MAX = repos.CANTIDAD_ARCHIVOS + 10
ESPERA_REPO, ESPERA_PREVIA = 150, 45
NOMBRE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
COMMIT = re.compile(r"[0-9a-f]{40,64}")


def suma(ruta):
    s = hashlib.sha256()
    with open(str(ruta), "rb") as f:
        for trozo in iter(lambda: f.read(1 << 20), b""):
            s.update(trozo)
    return s.hexdigest()


def empacar(carpeta, destino):
    """Un .tgz con los archivos normales de la carpeta, sin dueño, fecha ni permisos."""
    with tarfile.open(str(destino), "w:gz", compresslevel=6) as t:
        for raiz, carpetas, archivos in os.walk(str(carpeta), followlinks=False):
            carpetas.sort()
            for n in sorted(archivos):
                r = Path(raiz, n)
                s = r.lstat()
                if stat.S_ISREG(s.st_mode):
                    i = tarfile.TarInfo(str(r.relative_to(str(carpeta))))
                    i.size, i.mode = s.st_size, 0o600
                    with open(str(r), "rb") as f:
                        t.addfile(i, f)


def desempacar(paquete, destino, maximo, permitido=None):
    """Saca los archivos a una carpeta nueva. Ante cualquier cosa rara no deja nada."""
    destino = Path(destino)
    destino.mkdir()
    total = 0
    try:
        with tarfile.open(str(paquete), "r:gz") as t:
            for n, i in enumerate(t):
                partes = i.name.split("/")
                if n >= ARCHIVOS_MAX or not i.isreg() or i.name.startswith("/") or "\\" in i.name or not i.name.isprintable() \
                        or any(p in ("", ".", "..") for p in partes) or permitido and not permitido.fullmatch(i.name) \
                        or not permitido and (".git" in partes or repos.CLAVE.search(i.name)):
                    raise repos.ErrorRepo("el paquete trae algo que no se acepta: {!r}".format(i.name[:100]))
                total += i.size
                if total > maximo:
                    raise repos.ErrorRepo("el paquete es demasiado grande")
                ruta = destino.joinpath(*partes)
                ruta.parent.mkdir(parents=True, exist_ok=True)
                with open(str(ruta), "xb") as f:
                    shutil.copyfileobj(t.extractfile(i), f)
    except (tarfile.TarError, EOFError, OSError, ValueError) as e:
        shutil.rmtree(str(destino), ignore_errors=True)
        raise repos.ErrorRepo("el paquete no se pudo abrir: {}".format(e))
    except repos.ErrorRepo:
        shutil.rmtree(str(destino), ignore_errors=True)
        raise


REPO = re.compile(r"HEAD|packed-refs|shallow|objects/pack/pack-[0-9a-f]{40,64}\.pack")


def empacar_repo(cfg, repo, temporal, destino):
    """Solo el último commit de su rama, sin historial. Se niega si el repo guarda claves. Devuelve el commit."""
    origen, copia = cfg["repos"][repo], Path(temporal, "copia.git")
    env, git = repos._entorno_lectura(cfg, repo, Path(temporal, "casa")), repos._hooks_fuera()
    orden = git + ["clone", "-q", "--bare", "--depth", "1", "--template=", "--single-branch", "--no-tags"]
    if origen.get("rama"):
        orden += ["--branch", origen["rama"]]
    repos._correr(orden + ["--", "file://" + quote(origen["ruta"]), str(copia)], env, str(temporal))
    repos.exigir_sin_claves(origen, env, copia)
    repos._correr(git + ["pack-refs", "--all"], env, str(copia))
    repos._correr(git + ["repack", "-q", "-a", "-d"], env, str(copia))
    commit = repos._correr(git + ["rev-parse", "HEAD"], env, str(copia))
    for raiz, _, archivos in os.walk(str(copia)):
        for n in archivos:
            r = Path(raiz, n)
            if not REPO.fullmatch(str(r.relative_to(str(copia)))):
                r.unlink()
    empacar(copia, destino)
    return commit


def abrir_repo(cfg, repo, paquete, destino, commit):
    """Arma un repo de solo lectura. git comprueba el contenido y el commit al rehacer el índice."""
    parcial = Path(str(destino) + ".parcial")
    shutil.rmtree(str(parcial), ignore_errors=True)
    desempacar(paquete, parcial, 3 * MAX_REPO, REPO)
    (parcial / "refs").mkdir()
    (parcial / "config").write_text("[core]\n\trepositoryformatversion = 0\n\tbare = true\n", encoding="utf-8")
    env = repos._entorno_lectura(dict(cfg, repos={repo: {"ruta": str(parcial)}}), repo, Path(cfg["carpeta_datos"], "privada", "casa_relevo"))
    git = repos._hooks_fuera()
    for p in parcial.glob("objects/pack/*.pack"):
        repos._correr(git + ["index-pack", str(p)], env, str(parcial))
    if repos._correr(git + ["rev-parse", "--verify", "HEAD^{commit}"], env, str(parcial)) != commit:
        raise repos.ErrorRepo("el repo que llegó no es del commit anunciado")
    shutil.rmtree(str(destino), ignore_errors=True)
    os.replace(str(parcial), str(destino))


class Relevos:
    """Una por vigilante. En el principal, `atender` corre en su propio hilo; en un relevo todo pasa dentro de la tarea."""

    def __init__(self, cfg, cliente, registrar, latido, salir, propio):
        self.cfg, self.cliente, self.registrar, self.latido, self.salir = cfg, cliente, registrar, latido, salir
        self.datos = Path(cfg["carpeta_datos"])
        self.relevo = cfg["relevo"]
        self.traidas = self.datos / "traidas.json"      # fichas de lo que hizo otro equipo
        self.origenes = Path(propio) / "origenes"       # de cada carril: git los lee mientras otro baja uno nuevo
        self._fallas = {}

    def activo(self):
        """Si hay con quién compartir. Sin relevos, el principal no hace nada de esto."""
        return self.relevo or self.pendiente() is not None

    def pendiente(self):
        with self.latido.candado:
            return (self.latido.respuesta or {}).get("relevos")

    def ficha(self, tid):
        try:
            return json.loads(self.traidas.read_text(encoding="utf-8")).get(tid)
        except (OSError, ValueError):
            return None

    def _temporal(self):
        (self.datos / "privada").mkdir(exist_ok=True)
        return tempfile.TemporaryDirectory(prefix="relevo-", dir=str(self.datos / "privada"))

    # ---- entregas ----

    def subir(self, tid):
        with self._temporal() as tmp:
            paquete = Path(tmp, "entrega.tgz")
            empacar(self.datos / "entregas" / tid, paquete)
            self.cliente.subir("/api/vigilante/tareas/{}/entrega".format(tid), paquete, {"X-SHA256": suma(paquete)})

    def traer(self, tid, espera=0):
        """Deja la entrega de otro equipo en entregas/<tarea> y anota su ficha. None si no está."""
        fin = time.monotonic() + espera
        with self._temporal() as tmp:
            paquete = Path(tmp, "entrega.tgz")
            while True:
                cab = self.cliente.bajar("/api/vigilante/tareas/{}/entrega".format(tid), paquete, MAX_ENTREGA)
                if cab is not None or time.monotonic() >= fin or self.salir.is_set():
                    break
                self.salir.wait(3)
            if cab is None:
                return None
            if suma(paquete) != cab.get("x-sha256"):
                raise repos.ErrorRepo("la entrega {} llegó dañada".format(tid))
            nueva, destino = Path(tmp, "entrega"), self.datos / "entregas" / tid
            desempacar(paquete, nueva, repos.LIMITE_ARCHIVOS + repos.LIMITE_PARCHE)
            with open(str(self.datos / "relevos.lock"), "w") as candado:
                fcntl.flock(candado, fcntl.LOCK_EX)     # los demás carriles son otros procesos
                if destino.is_symlink() or destino.exists():
                    raise repos.ErrorRepo("ya hay una entrega {} en este equipo".format(tid))
                f = {"corrida": int(cab["x-corrida"]), "espacio": int(cab["x-espacio"]) if cab.get("x-espacio") else None,
                     "repo": cab.get("x-repo") or None, "base": cab.get("x-base") or None, "estado": "terminada",
                     "cerrada_en": int(time.time())}
                try:
                    todas = json.loads(self.traidas.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    todas = {}
                todas[tid] = f
                guardar_json(self.traidas, dict(list(todas.items())[-2000:]))
                os.rename(str(nueva), str(destino))
        return f

    # ---- repos ----

    def traer_repo(self, nombre):
        """El repo de la tarea, en origenes/. No se baja otra vez si no ha cambiado."""
        self.origenes.mkdir(exist_ok=True)
        destino, marca = self.origenes / (nombre + ".git"), self.origenes / (nombre + ".commit")
        fin = time.monotonic() + ESPERA_REPO
        with self._temporal() as tmp:
            paquete = Path(tmp, "repo.tgz")
            while True:
                cab = self.cliente.bajar("/api/vigilante/repos/{}".format(quote(nombre)), paquete, MAX_REPO,
                                         {"X-Tengo": marca.read_text() if marca.is_file() and destino.is_dir() else ""})
                if cab is not None or time.monotonic() >= fin or self.salir.is_set():
                    break
                self.salir.wait(3)
            if cab is None:
                raise repos.ErrorRepo("el equipo principal todavía no comparte el repo {}".format(nombre))
            commit = cab.get("x-commit") or ""
            if not COMMIT.fullmatch(commit):
                raise repos.ErrorRepo("el repo {} llegó sin su commit".format(nombre))
            if not cab.get("x-igual"):
                if suma(paquete) != cab.get("x-sha256"):
                    raise repos.ErrorRepo("el repo {} llegó dañado".format(nombre))
                if marca.exists():
                    marca.unlink()
                abrir_repo(self.cfg, nombre, paquete, destino, commit)
                marca.write_text(commit)

    def compartir(self, nombre, guardado):
        """Sube el repo si cambió desde la última vez."""
        casa = self.datos / "privada" / "casa_compartir"
        casa.mkdir(parents=True, exist_ok=True)
        if repos.commit_actual(self.cfg, nombre, casa) == guardado:
            return
        with self._temporal() as tmp:
            paquete = Path(tmp, "repo.tgz")
            commit = empacar_repo(self.cfg, nombre, tmp, paquete)
            if commit != guardado:
                self.cliente.subir("/api/vigilante/repos/{}".format(quote(nombre)), paquete, {"X-SHA256": suma(paquete), "X-Commit": commit})
                self.registrar("Se compartió el repo {} ({}) con las otras computadoras".format(nombre, commit[:8]))

    # ---- hilo del principal ----

    def _intento(self, que, f):
        """Una cosa que falla no detiene a las demás, y se anota una sola vez."""
        try:
            f()
            self._fallas.pop(que, None)
        except (ErrorServidor, repos.ErrorRepo, OSError, KeyError, ValueError) as e:
            if self._fallas.get(que) != str(e):
                self._fallas[que] = str(e)
                self.registrar("Relevos, {}: {}".format(que, e))

    def recoger(self, tid):
        if not (self.ficha(tid) and (self.datos / "entregas" / tid).is_dir()) and not self.traer(tid):
            return
        if self.cfg["carpeta_salida"]:
            repos.dejar_salida(self.cfg["carpeta_salida"], self.datos / "entregas" / tid, tid)
        self.cliente.pedir("POST", "/api/vigilante/tareas/{}/entrega/traida".format(tid), {})
        self.registrar("Llegó la rama agente/{} de otra computadora".format(tid))

    def atender(self):
        p = self.pendiente()
        if not isinstance(p, dict) or self.relevo:
            return
        guardados = p.get("repos") if isinstance(p.get("repos"), dict) else {}
        for n, r in self.cfg["repos"].items():
            if r.get("relevos") and not self.salir.is_set():
                self._intento("compartir " + n, lambda n=n: self.compartir(n, guardados.get(n)))
        for clave, f in (("subir", self.subir), ("traer", self.recoger)):
            for x in p.get(clave) or []:
                if type(x) is int and x > 0 and not self.salir.is_set():
                    self._intento("{} la entrega {}".format(clave, x), lambda f=f, x=x: f(str(x)))

    def correr(self, cada=10):
        while not self.salir.is_set():
            try:
                self.atender()
            except Exception as e:      # este hilo no debe morir
                self.registrar("Relevos: {!r}".format(e))
            self.salir.wait(cada)
