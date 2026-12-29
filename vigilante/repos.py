"""Copias de trabajo sin remoto y entregas como bundle y diff. El repo original solo se lee.

Derivado de leftover (MIT, (c) su autor original; aviso completo en LICENSE.leftover).
"""
import os
import re
import shutil
import stat
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

import proceso

EXCLUIDOS = "\n".join((".env", ".env.*", "*.pem", "*.key", "id_rsa*", "id_ed25519*", ".credentials.json",
                       "node_modules/", "__pycache__/", ".venv/", "/previas/", "")) 
LIMITE_ARCHIVOS = 200 * 1024 * 1024
CANTIDAD_ARCHIVOS = 2000
LIMITE_PARCHE = 20 * 1024 * 1024
DIAS_SALIDA = 30
CLAVE = re.compile(r"(?:^|/)(?:\.env(?!(?:\.[^/]*)?\.(?:example|ejemplo|sample|template|dist)$)(?:\.[^/]*)?|[^/]*\.(?:pem|key|p12|pfx)"
                   r"|id_(?:rsa|dsa|ecdsa|ed25519)[^/]*|\.credentials\.json|\.git-credentials|\.netrc)$", re.I)


class ErrorRepo(Exception):
    pass


def _correr(orden, env, cwd, salida=None, limite=600):
    try:
        r = subprocess.run(orden, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=salida or subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=limite)
    except subprocess.TimeoutExpired:
        raise ErrorRepo("git tardó demasiado")
    if r.returncode:
        raise ErrorRepo("git falló: " + r.stderr.decode("utf-8", "replace").strip()[-500:])
    return "" if salida else r.stdout.decode("utf-8", "replace").strip()


def _hooks_fuera():
    return ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=", "-c", "gc.auto=0",
            "-c", "submodule.recurse=false", "-c", "diff.ignoreSubmodules=all"]


def _entorno_lectura(cfg, repo, casa):
    """git exige declarar de confianza un repo cuyo dueño es otro usuario; solo este."""
    casa.mkdir(exist_ok=True)
    (casa / ".gitconfig").write_text('[safe]\n\tdirectory = "{0}"\n\tdirectory = "{0}/.git"\n'.format(
        cfg["repos"][repo]["ruta"].replace("\\", "\\\\").replace('"', '\\"')), encoding="utf-8")
    return proceso.entorno_limpio(cfg, HOME=str(casa))


def commit_actual(cfg, repo, casa):
    """El commit del que partiría una copia hecha ahora. Solo lee el original."""
    origen = cfg["repos"][repo]
    nombre = "refs/heads/" + origen["rama"] if origen.get("rama") else "HEAD"
    env = _entorno_lectura(cfg, repo, Path(casa))
    return _correr(_hooks_fuera() + ["-C", origen["ruta"], "rev-parse", "--verify", nombre + "^{commit}"], env,
                   str(casa), limite=10)


def exigir_sin_claves(origen, env, copia):
    nombres = _correr(_hooks_fuera() + ["ls-tree", "-r", "--name-only", "-z", "HEAD"], env, str(copia)).split("\0")
    claves = [n for n in nombres if CLAVE.search(n) and n not in origen.get("permitir", [])]
    if claves:
        raise ErrorRepo("el repo guarda posibles claves: {}. Quítalas del repo o, si no lo son, agrégalas a "
                        "«permitir» en la configuración".format(", ".join(claves[:10])))


def clonar(cfg, repo, destino, rama, privada):
    """Clona solo el último commit, quita el remoto y crea la rama. Devuelve el commit base.

    Con file:// git arma un paquete nuevo. Copiar la carpeta de objetos se llevaría además el historial,
    otras ramas, lo guardado con stash y archivos que alguna vez se agregaron por error.
    """
    origen = cfg["repos"][repo]
    casa = Path(privada, "casa_git")
    env = _entorno_lectura(cfg, repo, casa)
    orden = _hooks_fuera() + ["clone", "-q", "--depth", "1", "--template=",
                               "--config", "core.symlinks=false", "--single-branch", "--no-tags"]
    if origen.get("rama"):
        orden += ["--branch", origen["rama"]]
    try:
        _correr(orden + ["--", "file://" + quote(origen["ruta"]), str(destino)], env, str(casa))
        git = _hooks_fuera()
        exigir_sin_claves(origen, env, destino)
        for r in _correr(git + ["remote"], env, str(destino)).split():
            _correr(git + ["remote", "remove", r], env, str(destino))
        _correr(git + ["checkout", "-q", "-b", rama], env, str(destino))
        info = Path(destino, ".git", "info")
        info.mkdir(exist_ok=True)
        (info / "exclude").write_text(EXCLUIDOS, encoding="utf-8")
        shutil.copyfile(str(Path(destino, ".git", "config")), str(Path(privada, "config_git")))
        return _correr(git + ["rev-parse", "HEAD"], env, str(destino))
    except ErrorRepo:
        shutil.rmtree(str(destino), ignore_errors=True)
        raise


def _restaurar_git(trabajo, privada):
    """El agente pudo cambiar .git: se quitan hooks, filtros y configuración antes de usar git."""
    g = Path(trabajo, ".git")
    if g.is_symlink() or not g.is_dir():
        raise ErrorRepo("la carpeta .git fue reemplazada")
    for n in ("hooks", "config.worktree", "config", "info", "commondir"):
        r = g / n
        if r.is_symlink() or r.is_file():
            r.unlink()
        elif r.is_dir():
            shutil.rmtree(str(r))
    # Un repo dentro del repo trae su propia configuración y git la usa al revisar submódulos.
    for raiz, carpetas, archivos in os.walk(str(trabajo), followlinks=False):
        if raiz == str(trabajo):
            carpetas.remove(".git")
        for n in [n for n in carpetas + archivos if n == ".git"]:
            r = Path(raiz, n)
            shutil.rmtree(str(r)) if r.is_dir() and not r.is_symlink() else r.unlink()
        carpetas[:] = [c for c in carpetas if c != ".git"]
    shutil.copyfile(str(Path(privada, "config_git")), str(g / "config"))
    (g / "info").mkdir()
    (g / "info" / "exclude").write_text(EXCLUIDOS, encoding="utf-8")


def entregar_repo(cfg, trabajo, privada, entrega, rama, base):
    """Guarda los cambios sueltos en un commit y deja bundle y parche. Devuelve la lista de archivos."""
    _restaurar_git(trabajo, privada)
    env = proceso.entorno_limpio(cfg, HOME=proceso.CASA_AISLADA)
    env.pop("CLAUDE_CONFIG_DIR", None)

    def git(*args, **k):
        # sin red, sin credenciales y con solo estas dos carpetas a la vista
        return _correr(proceso.aislar(cfg, _hooks_fuera() + list(args), str(trabajo),
                                      escritura=[str(trabajo), str(entrega)]), env, str(trabajo), **k)

    if git("rev-parse", "--abbrev-ref", "HEAD") != rama:
        raise ErrorRepo("el agente cambió de rama; la copia queda en la carpeta de trabajo")
    git("add", "-A")
    if git("status", "--porcelain", "--ignore-submodules=all"):
        git("commit", "-q", "--no-verify", "--no-gpg-sign", "-m", "Cambios sin guardar al terminar la tarea")
    if git("rev-parse", "HEAD") == base:
        return []
    git("merge-base", "--is-ancestor", base, "HEAD")
    bundle, parche = Path(entrega, "entrega.bundle"), Path(entrega, "cambios.patch")
    git("bundle", "create", str(bundle), "{}..{}".format(base, rama))
    git("bundle", "verify", str(bundle))
    with open(str(parche), "wb") as f:
        git("diff", "--ignore-submodules=none", "--submodule=short", "--no-ext-diff", "--no-textconv", "--binary", base, rama, salida=f)
    if parche.stat().st_size > LIMITE_PARCHE:      # cortado a la mitad engañaría a quien lo revise
        parche.unlink()
        aviso = Path(entrega, "LEEME.txt")
        aviso.write_text("El parche pasa de {} MB y no se guardó. Los cambios completos están en {}.\n".format(
            LIMITE_PARCHE // (1024 * 1024), bundle.name), encoding="utf-8")
        return [bundle.name, aviso.name]
    return [bundle.name, parche.name]


def dejar_salida(carpeta, entrega, tid):
    """Copia el bundle a donde lo lee el integrador, y nada más: las entregas, los registros y la sesión siguen cerrados."""
    origen, destino = Path(entrega, "entrega.bundle"), Path(carpeta, tid + ".bundle")
    if origen.is_file():
        parcial = Path(carpeta, "." + tid + ".parcial")
        shutil.copyfile(str(origen), str(parcial))
        os.chmod(str(parcial), 0o640)
        os.replace(str(parcial), str(destino))
    for f in Path(carpeta).glob("*.bundle"):
        if time.time() - f.stat().st_mtime > DIAS_SALIDA * 86400:
            f.unlink()


def entregar_archivos(trabajo, entrega):
    """Tarea sin repo: copia los archivos normales, sin seguir enlaces ni llevarse claves."""
    r, total = [], 0
    for raiz, carpetas, archivos in os.walk(str(trabajo), followlinks=False):
        carpetas[:] = [c for c in carpetas if not c.startswith(".") and c != "node_modules"
                       and not os.path.islink(os.path.join(raiz, c))]
        for n in archivos:
            origen = Path(raiz, n)
            s = origen.lstat()
            if n.startswith(".") or CLAVE.search(n) or not stat.S_ISREG(s.st_mode) or s.st_nlink > 1:
                continue
            total += s.st_size
            if total > LIMITE_ARCHIVOS:
                raise ErrorRepo("la entrega pasa de 200 MB; queda en la carpeta de trabajo")
            if len(r) >= CANTIDAD_ARCHIVOS:
                raise ErrorRepo("la entrega pasa de {} archivos; queda en la carpeta de trabajo".format(CANTIDAD_ARCHIVOS))
            rel = Path(*[re.sub(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", "_", x)
                         for x in origen.relative_to(str(trabajo)).parts])
            Path(entrega, rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(str(origen), str(Path(entrega, rel)))
            r.append(str(rel))
    return sorted(r)
