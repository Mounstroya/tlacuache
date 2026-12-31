#!/usr/bin/env python3
"""Integrador de Tlacuache: lleva a GitHub las ramas que entregan los agentes.

Por cada rama terminada: la aplica sobre la principal, corre las pruebas aisladas y sin red, abre el PR y, si el espacio lo
pide y las pruebas pasan, lo une. Es un programa aparte porque es el único que conoce la clave de GitHub: ni los agentes, ni el
vigilante, ni el panel la tienen. Solo biblioteca estándar, Python 3.8+.

    integrador.py correr   --config config.local.json     se queda trabajando
    integrador.py una-vez  --config config.local.json     atiende lo pendiente y termina
    integrador.py revisar  --config config.local.json     dice qué falta, sin cambiar nada
    integrador.py espejos  --config config.local.json     baja la rama principal de cada repo
"""
import argparse
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

INICIALES = {
    "servidor_url": "", "archivo_token": "", "carpeta": "/var/lib/agentes-integrador", "entregas": "/var/lib/agentes-salida",
    "github_archivo_token": "", "github_comando_token": [], "github_api": "https://api.github.com", "github_git": "https://github.com",
    "autor": {}, "cada_segundos": 20, "limite_pruebas_segundos": 600, "montar": [], "pruebas_en": {},
    "omitir": [], "repos": {}}
DE_REPO = {"github": "", "rama": "main", "pruebas": [], "no_tocar": [], "al_unir": []}
# Con esto una rama podría ejecutar algo en GitHub, cambiar cómo se lee el repo o subir una clave.
NUNCA = re.compile(r"^\.github/|(^|/)(\.gitmodules|\.gitattributes|\.git|\.netrc|\.git-credentials|\.credentials\.json)(/|$)"
                   r"|(^|/)\.env(?!(\.[^/]*)?\.(example|ejemplo|sample|template)$)(\.[^/]*)?$|\.(pem|key|p12|pfx)$|(^|/)id_(rsa|dsa|ecdsa|ed25519)[^/]*$", re.I)
CLAVE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY|\bsk-[\w-]{20,}|\bgh[pousr]_\w{30,}|\bgithub_pat_\w{30,}|\bAKIA[0-9A-Z]{16}\b|\bAPP_USR-[\w-]{20,}|\bxox[abp]-[\w-]{20,}")
NOMBRE = re.compile(r"[A-Za-z0-9][\w.-]{0,79}")


class Falla(Exception):
    """Algo del equipo o de la red: se vuelve a intentar."""


class SinEquipo(Falla):
    """El equipo de las pruebas no está. No es culpa de la rama: espera sin gastar intentos."""


# ---------------------------------------------------------------- configuración

def leer_config(ruta):
    c = {**INICIALES, **json.loads(Path(ruta).read_text(encoding="utf-8"))}
    sobra = set(c) - set(INICIALES)
    if sobra:
        raise SystemExit("Opciones desconocidas: " + ", ".join(sorted(sobra)))
    for k in ("servidor_url", "archivo_token"):
        if not c[k]:
            raise SystemExit("Falta «{}».".format(k))
    if bool(c["github_archivo_token"]) == bool(c["github_comando_token"]):
        raise SystemExit("Pon «github_archivo_token» o «github_comando_token», uno de los dos.")
    if not c["autor"].get("nombre") or not c["autor"].get("correo"):
        raise SystemExit("«autor» lleva nombre y correo: así firma los commits.")
    otro = c["pruebas_en"]
    if otro and (set(otro) - {"ssh", "carpeta", "limites", "llevar", "montar"} or not otro.get("carpeta") or len(otro.get("ssh") or []) < 2
                 or not all(isinstance(otro.get(k, []), list) for k in ("ssh", "limites", "llevar", "montar"))):
        raise SystemExit("«pruebas_en» lleva «ssh» (el comando, como lista, con el equipo al final), «carpeta» y, si quieres, «limites», «llevar» y «montar».")
    for nombre, r in c["repos"].items():
        if not NOMBRE.fullmatch(nombre) or set(r) - set(DE_REPO):
            raise SystemExit("Revisa el repo «{}»: solo lleva {}.".format(nombre, ", ".join(DE_REPO)))
        r = c["repos"][nombre] = {**DE_REPO, **r}
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", r["github"]) or not re.fullmatch(r"[\w./-]+", r["rama"]):
            raise SystemExit("«{}» necesita «github»: \"dueño/repo\" y «rama».".format(nombre))
    return c


def secreto(ruta):
    return Path(ruta).read_text(encoding="utf-8").strip()


def token_github(cfg):
    if cfg["github_archivo_token"]:
        return secreto(cfg["github_archivo_token"])
    r = subprocess.run(cfg["github_comando_token"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=20)
    if r.returncode or not r.stdout.strip():
        raise Falla("el comando que da la clave de GitHub no respondió")
    return r.stdout.decode().strip()


# ---------------------------------------------------------------- red

class _SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None     # la clave no viaja a otra dirección


def pedir(metodo, url, token, cuerpo=None, espera=30, directo=False):
    cab = {"Authorization": "Bearer " + token, "Content-Type": "application/json", "User-Agent": "integrador", "Accept": "application/json"}
    abre = urllib.request.build_opener(_SinRedireccion(), *([urllib.request.ProxyHandler({})] if directo else []))
    try:
        with abre.open(urllib.request.Request(url, None if cuerpo is None else json.dumps(cuerpo).encode(), cab, method=metodo), timeout=espera) as r:
            t = r.read(8 * 1024 * 1024)
            return r.status, json.loads(t.decode("utf-8")) if t.strip() else None
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read(100000).decode("utf-8"))
        except ValueError:
            d = None
        return e.code, d
    except (OSError, ValueError) as e:
        raise Falla("sin respuesta de {}: {}".format(url.split("/")[2], e))


class GitHub:
    def __init__(self, cfg, token, repo):
        self.base, self.token, self.repo = "{}/repos/{}".format(cfg["github_api"], repo), token, repo

    def _pedir(self, metodo, ruta, cuerpo=None, bien=(200, 201, 204)):
        codigo, d = pedir(metodo, self.base + ruta, self.token, cuerpo)
        if codigo not in bien:
            detalle = [str(x.get("message", x) if isinstance(x, dict) else x) for x in (d or {}).get("errors", [])] if isinstance(d, dict) else []
            raise Falla("GitHub respondió {} a {}: {}".format(codigo, ruta.split("?")[0], " ".join([str((d or {}).get("message", ""))] + detalle)[:300]))
        return d

    def pr(self, rama, principal, titulo, cuerpo):
        """Abre el PR, o devuelve el que ya estaba abierto si un intento anterior se quedó a medias."""
        ya = self._pedir("GET", "/pulls?state=open&head={}:{}".format(self.repo.split("/")[0], rama))
        return ya[0] if ya else self._pedir("POST", "/pulls", {"title": titulo, "head": rama, "base": principal, "body": cuerpo})

    def estado(self, numero):
        d = self._pedir("GET", "/pulls/{}".format(numero))
        return "unido" if d.get("merged") else "abierto" if d.get("state") == "open" else "cerrado"

    def unir(self, numero, commit):
        # «rebase» conserva el autor del commit; «squash» le agrega coautores. La rama trae un solo commit. `sha`: solo lo que se probó.
        self._pedir("PUT", "/pulls/{}/merge".format(numero), {"merge_method": "rebase", "sha": commit})

    def borrar_rama(self, rama):
        self._pedir("DELETE", "/git/refs/heads/" + rama, bien=(204, 404, 422))


# ---------------------------------------------------------------- git

class Copia:
    """Un espejo del repo, que también es de donde parten los agentes, y una carpeta de trabajo que se rehace en cada rama."""

    def __init__(self, cfg, nombre, token):
        self.cfg, self.r, self.token = cfg, cfg["repos"][nombre], token
        raiz = Path(cfg["carpeta"])
        self.espejo, self.trabajo = raiz / "espejos" / (nombre + ".git"), raiz / "trabajo" / nombre
        self.pregunta = raiz / "pregunta.sh"
        self.remoto = "{}/{}.git".format(cfg["github_git"], self.r["github"])

    def git(self, *orden, en=None, red=False, falla=True):
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": self.cfg["carpeta"], "LANG": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
        for q in ("AUTHOR", "COMMITTER"):
            env["GIT_{}_NAME".format(q)], env["GIT_{}_EMAIL".format(q)] = self.cfg["autor"]["nombre"], self.cfg["autor"]["correo"]
        if red:     # la clave va en el entorno de este git y no en sus argumentos ni en ningún archivo
            env.update(GIT_ASKPASS=str(self.pregunta), INTEGRADOR_CLAVE=self.token)
        r = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "credential.helper=", "-c", "gc.auto=0", "-c", "core.fsmonitor=",
                            "-c", "commit.gpgSign=false", "-C", str(en or self.trabajo), *orden], env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        t = r.stdout.decode("utf-8", "replace").strip().replace(self.token, "[CLAVE]")
        if falla and r.returncode:
            raise Falla("git {} falló: {}".format(orden[0], t[-400:]))
        return (r.returncode, t) if not falla else t

    def al_dia(self):
        """Trae la rama principal. Si alguien la reescribió, se detiene en vez de pisarla."""
        self.pregunta.parent.mkdir(parents=True, exist_ok=True)
        self.pregunta.write_text('#!/bin/sh\ncase "$1" in Username*) echo x-access-token ;; *) printf "%s\\n" "$INTEGRADOR_CLAVE" ;; esac\n')
        self.pregunta.chmod(0o700)
        if not (self.espejo / "HEAD").exists():
            self.espejo.mkdir(parents=True, exist_ok=True)
            self.git("init", "-q", "--bare", en=self.espejo)
            self.git("symbolic-ref", "HEAD", "refs/heads/" + self.r["rama"], en=self.espejo)
        self.git("fetch", "-q", "--no-tags", self.remoto, "refs/heads/{0}:refs/heads/{0}".format(self.r["rama"]), en=self.espejo, red=True)
        return self.git("rev-parse", "refs/heads/" + self.r["rama"], en=self.espejo)

    def preparar(self, base):
        if self.trabajo.exists():
            shutil.rmtree(str(self.trabajo))
        self.trabajo.parent.mkdir(parents=True, exist_ok=True)
        self.git("clone", "-q", "--no-checkout", str(self.espejo), str(self.trabajo), en=self.trabajo.parent)
        self.git("checkout", "-q", "--detach", base)


def probar(cfg, carpeta, orden):
    """Corre las pruebas en una copia, aquí o en el equipo de «pruebas_en». (pasan, salida)."""
    if not orden:
        return True, "Este repo no tiene pruebas configuradas."
    if cfg["pruebas_en"]:
        return probar_lejos(cfg, carpeta, orden)
    with tempfile.TemporaryDirectory(prefix="integrar-") as t:
        copia = Path(t, "trabajo")
        shutil.copytree(str(carpeta), str(copia), symlinks=True, ignore=shutil.ignore_patterns(".git"))
        return aislar(copia, orden, cfg["montar"], cfg["limite_pruebas_segundos"])


def aislar(copia, orden, montar, limite, limites=()):
    """Sin red, sin variables y sin ver nada más del equipo. `limites`: propiedades de systemd, como MemoryMax=4G.
    `montar`: rutas, o pares [dónde está, dónde se ve]."""
    b = ["bwrap", "--die-with-parent", "--new-session", "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-net",
         "--ro-bind", "/usr", "/usr", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for d in ("bin", "sbin", "lib", "lib64"):
        if os.path.islink("/" + d):
            b += ["--symlink", os.readlink("/" + d), "/" + d]
        elif os.path.isdir("/" + d):
            b += ["--ro-bind", "/" + d, "/" + d]
    for r in ["/etc/fonts", "/etc/alternatives", "/etc/ld.so.cache", "/etc/passwd", "/etc/localtime"] + list(montar):
        de, en = (r, r) if isinstance(r, str) else r
        if os.path.exists(de):
            b += ["--ro-bind", os.path.realpath(de), en]
    b += ["--bind", str(copia), "/trabajo", "--chdir", "/trabajo", "--"] + list(orden)
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": "/tmp"}
    if limites:     # systemd-run necesita las variables de la sesión; las pruebas no las ven
        b = con_limites(limites) + ["env", "-i"] + ["{}={}".format(*x) for x in env.items()] + b
        env = None
    with tempfile.TemporaryFile() as f:
        p = subprocess.Popen(b, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, start_new_session=True, env=env)
        try:
            codigo, extra = p.wait(limite), ""
        except BaseException as e:      # también si se corta la conexión: nada se queda corriendo
            os.killpg(p.pid, signal.SIGKILL)
            codigo, extra = p.wait() or 1, "\nLas pruebas pasaron del tiempo permitido."
            time.sleep(0.5)     # lo de adentro muere un instante después que bwrap
            if not isinstance(e, subprocess.TimeoutExpired):
                raise
        f.seek(max(0, f.tell() - 6000) if f.seek(0, 2) else 0)
        salida = f.read().decode("utf-8", "replace").strip()[-4000:] + extra
        if codigo and salida.startswith("bwrap: "):      # falló el aislamiento, no el trabajo del agente
            raise Falla("no se pudieron aislar las pruebas: " + salida[:300])
        return codigo == 0, salida


def con_limites(limites):
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect"] + [y for x in limites for y in ("-p", x)] + ["--"]


# ---------------------------------------------------------------- pruebas en otro equipo

# Allá no se instala nada: este mismo archivo viaja por la conexión, así el aislamiento es siempre el de esta versión.
ARRANQUE = ("import sys;e=sys.stdin.buffer;n=int(e.readline());m={'__name__':'integrador'};"
            "exec(compile(e.read(n),'integrador.py','exec'),m);m['del_otro_lado'](e)")


def probar_lejos(cfg, carpeta, orden):
    """Manda la carpeta ya armada, sin .git, y espera el resultado. Ni la clave de GitHub ni el historial salen de aquí."""
    otro, limite = cfg["pruebas_en"], cfg["limite_pruebas_segundos"]
    programa = Path(__file__).read_bytes()
    pedido = {"carpeta": otro["carpeta"], "limites": otro.get("limites", []), "orden": list(orden), "montar": otro.get("montar", cfg["montar"]),
              "llevar": otro.get("llevar", []), "limite": limite}
    ssh = otro["ssh"][:-1] + ["-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4", otro["ssh"][-1]]
    with tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as caja:
        with tarfile.open(fileobj=caja, mode="w:gz", compresslevel=3) as tar:
            tar.add(str(carpeta), "trabajo", filter=lambda x: None if x.name.split("/")[-1] == ".git" else x)
            for n, ruta in enumerate(pedido["llevar"]):
                tar.add(os.path.realpath(ruta), "llevar/{}".format(n))
        pedido["bytes"] = caja.tell()
        caja.seek(0)
        p = subprocess.Popen(ssh + ["exec python3 -I -c " + shlex.quote(ARRANQUE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, start_new_session=True)
        reloj = threading.Timer(limite + 300, p.kill)       # allá hay otro reloj, con el límite exacto
        reloj.daemon = True
        reloj.start()
        try:
            try:
                p.stdin.write(b"%d\n" % len(programa) + programa + json.dumps(pedido).encode() + b"\n")
                shutil.copyfileobj(caja, p.stdin)
                p.stdin.flush()
            except BrokenPipeError:
                pass        # colgó antes de recibir todo: el motivo viene en su respuesta
            # La entrada se queda abierta a propósito: si este programa muere, allá se dan cuenta y paran.
            dicho = p.stdout.read(1024 * 1024).decode("utf-8", "replace").splitlines()
        finally:
            reloj.cancel()
            p.kill()
            p.wait()
            for x in (p.stdin, p.stdout):
                try:
                    x.close()
                except OSError:
                    pass
        try:
            r = json.loads(dicho[-1])
            if "falla" in r:
                raise SinEquipo("el equipo de pruebas no pudo: {}".format(r["falla"]))
            return bool(r["pasan"]), str(r["salida"])
        except (IndexError, ValueError, KeyError, TypeError):
            err.seek(0)
            motivo = err.read(4000).decode("utf-8", "replace").strip()[-300:] or "se cortó la conexión"
        # Si ya habían empezado cuenta como intento: una rama que tumba al equipo no se puede repetir sin fin.
        raise (Falla if "empezaron" in dicho else SinEquipo)("el equipo de pruebas no respondió: " + motivo)


def del_otro_lado(entrada):
    """Corre en el equipo de las pruebas. Contesta un renglón al empezar y otro, en JSON, al terminar."""
    def salir(*_):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)       # la limpieza no se interrumpe
        raise SystemExit(1)

    def vigilar():
        while os.read(0, 65536):
            pass
        os.kill(os.getpid(), signal.SIGTERM)        # colgaron

    for s in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, salir)
    try:
        d = json.loads(entrada.readline().decode("utf-8"))
        os.nice(15)
        raiz = Path(d["carpeta"]).expanduser()
        raiz.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(str(raiz / "candado"), "w") as candado:
            try:
                fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise Falla("todavía corre otra prueba")
            for vieja in raiz.glob("corrida-*"):        # por si se apagó a media prueba
                shutil.rmtree(str(vieja), ignore_errors=True)
            montar = [[m, m] if isinstance(m, str) else [os.path.expanduser(m[0]), m[1]] for m in d["montar"]]
            falta = [m[0] for m in montar if not os.path.exists(m[0])]
            if falta:
                raise Falla("no tiene " + ", ".join(falta))
            if d["limites"]:
                os.environ.setdefault("XDG_RUNTIME_DIR", "/run/user/{}".format(os.getuid()))
                r = subprocess.run(con_limites(d["limites"]) + ["true"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
                if r.returncode:
                    raise Falla("no acepta los límites: " + r.stdout.decode("utf-8", "replace")[-300:])
            with tempfile.TemporaryDirectory(prefix="corrida-", dir=str(raiz)) as t:
                with tempfile.TemporaryFile(dir=t) as caja:
                    while caja.tell() < d["bytes"]:
                        trozo = entrada.read(min(65536, d["bytes"] - caja.tell()))
                        if not trozo:
                            raise Falla("la carpeta llegó incompleta")
                        caja.write(trozo)
                    caja.seek(0)
                    with tarfile.open(fileobj=caja, mode="r:gz") as tar:
                        tar.extractall(t, **({"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}))
                threading.Thread(target=vigilar, daemon=True).start()
                print("empezaron", flush=True)
                montar += [[str(Path(t, "llevar", str(n))), ruta] for n, ruta in enumerate(d["llevar"])]
                pasan, salida = aislar(Path(t, "trabajo"), d["orden"], montar, d["limite"], d["limites"])
        r = {"pasan": pasan, "salida": salida}
    except Exception as e:
        r = {"falla": "{}".format(e)[:500] or type(e).__name__}
    print("\n" + json.dumps(r), flush=True)


# ---------------------------------------------------------------- una rama

def sin_omitidos(cfg, texto):
    """Quita los renglones con palabras que la persona no quiere en su repo."""
    return "\n".join(l for l in (texto or "").splitlines() if not any(p.lower() in l.lower() for p in cfg["omitir"]))


def titulo_de(x):
    t = re.split(r"(?<=[.:;])\s", " ".join((x["titulo"] or "").split()))
    t = (t[1] if len(t) > 1 and len(t[0]) < 12 else t[0]).rstrip(".:; ") or "Cambios de {}".format(x["agente"])
    return t[:88].rstrip() + "…" if len(t) > 89 else t


def cuerpo_de(x, salida):
    cola = "\n".join(salida.splitlines()[-15:])[-1200:].replace("```", "'''")
    return "**{}** · tarea {}\n\n{}\n\n### Pruebas\n```\n{}\n```\n".format(
        x["agente"], x["tarea"], x["entrega"].strip() or "Sin descripción.", cola)


def integrar(cfg, x, registrar):
    """Devuelve (estado, url, detalle). Falla: se vuelve a intentar después."""
    r, tid = cfg["repos"].get(x["repo"]), int(x["tarea"])
    x = dict(x, titulo=sin_omitidos(cfg, x["titulo"]), entrega=sin_omitidos(cfg, x["entrega"]))
    if not r:
        return "rechazado", None, "El integrador no conoce el repo «{}». Agrégalo a su configuración.".format(x["repo"])
    token = token_github(cfg)
    gh = GitHub(cfg, token, r["github"])
    c = Copia(cfg, x["repo"], token)
    if x["estado"] == "abierto":
        e = gh.estado(int(re.search(r"/pull/(\d+)$", x["url"]).group(1)))
        if e == "unido":
            c.al_dia()
            al_unir(r, registrar)
        return e, x["url"], ""
    bundle = Path(cfg["entregas"], "{}.bundle".format(tid))
    if not bundle.is_file():
        raise Falla("todavía no está {}. Revisa «carpeta_salida» del vigilante".format(bundle.name))
    base = c.al_dia()
    c.preparar(base)
    c.git("-c", "fetch.fsckObjects=true", "fetch", "-q", "--no-tags", str(bundle), "agente/{0}:refs/agentes/{0}".format(tid))
    codigo, salida = c.git("merge", "--squash", "--no-commit", "refs/agentes/{}".format(tid), falla=False)
    if codigo:
        chocan = c.git("diff", "--name-only", "--diff-filter=U")
        return "choque", None, "Tocó lo mismo que otra rama que ya se juntó: " + (", ".join(chocan.splitlines()) or salida[-500:])
    archivos = [a for a in c.git("diff", "--cached", "--name-only", "-z").split("\0") if a]
    if not archivos:
        return "sin_cambios", None, "Lo que trae ya estaba en la rama principal."
    malos = [a for a in archivos if NUNCA.search(a) or any(Path(a).match(p) or a.startswith(p.rstrip("/") + "/") for p in r["no_tocar"])]
    if malos:
        return "rechazado", None, "Cambia archivos que no se aceptan de un agente: " + ", ".join(malos[:20])
    if CLAVE.search("\n".join(l for l in c.git("diff", "--cached", "--no-ext-diff", "--no-textconv").splitlines() if l.startswith("+"))):
        return "rechazado", None, "Parece traer una clave escrita en el código. No se subió a GitHub."
    titulo = titulo_de(x)
    c.git("commit", "-q", "--no-verify", "-m", titulo)
    commit = c.git("rev-parse", "HEAD")
    inicio = time.monotonic()
    pasan, salida = probar(cfg, c.trabajo, r["pruebas"])
    if cfg["pruebas_en"]:
        registrar("tarea {}: pruebas en el otro equipo, {:.0f} s".format(tid, time.monotonic() - inicio))
    if not pasan:       # no se sube: el equipo ve la salida y lo arregla en la siguiente ronda
        return "pruebas", None, salida
    rama = "agente/{}".format(tid)
    c.git("push", "-q", "--force", c.remoto, "HEAD:refs/heads/" + rama, red=True)
    pr = gh.pr(rama, r["rama"], titulo, cuerpo_de(x, salida))
    if x["modo"] != "unir":
        return "abierto", pr["html_url"], ""
    gh.unir(pr["number"], commit)
    gh.borrar_rama(rama)
    c.al_dia()
    al_unir(r, registrar)
    return "unido", pr["html_url"], ""


def al_unir(r, registrar):
    """Un comando de la persona, por ejemplo para actualizar una vista previa. Si falla se anota: la rama ya se unió."""
    if r["al_unir"]:
        try:
            p = subprocess.run(r["al_unir"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
            if p.returncode:
                registrar("al_unir salió con {}: {}".format(p.returncode, p.stdout.decode("utf-8", "replace")[-300:]))
        except (OSError, subprocess.TimeoutExpired) as e:
            registrar("al_unir no corrió: {}".format(e))


# ---------------------------------------------------------------- servicio

class Servicio:
    INTENTOS = 5

    def __init__(self, cfg):
        self.cfg, self.token, self.fallas, self.fin, self.visto = cfg, secreto(cfg["archivo_token"]), {}, threading.Event(), {}

    def registrar(self, texto):
        print("{:%Y-%m-%d %H:%M:%SZ} {}".format(__import__("datetime").datetime.utcnow(), texto), flush=True)

    def panel(self, metodo, ruta, cuerpo=None):
        codigo, d = pedir(metodo, self.cfg["servidor_url"].rstrip("/") + "/api/integrador" + ruta, self.token, cuerpo, directo=True)
        if codigo != 200:
            raise Falla("el panel respondió {}".format(codigo))
        return d

    def latir(self):
        """Mientras las pruebas corren, el panel sigue sabiendo que esto está vivo."""
        while not self.fin.wait(60):
            try:
                self.panel("GET", "/ramas")
            except Falla:
                pass

    def vuelta(self):
        for x in self.panel("GET", "/ramas"):
            if self.fin.is_set():
                return
            tid = x["tarea"]
            espera = self.visto.get(tid, 0)
            if time.monotonic() < espera:
                continue
            try:
                estado, url, detalle = integrar(self.cfg, x, self.registrar)
                self.fallas.pop(tid, None)
            except SinEquipo as e:
                self.visto[tid] = time.monotonic() + 300
                self.registrar("tarea {}: {}. Espera y se repite en 5 minutos".format(tid, e))
                continue
            except (Falla, OSError, subprocess.SubprocessError, KeyError, AttributeError) as e:
                self.fallas[tid] = self.fallas.get(tid, 0) + 1
                self.visto[tid] = time.monotonic() + min(900, 60 * self.fallas[tid])
                self.registrar("tarea {}: {} (intento {})".format(tid, e, self.fallas[tid]))
                if self.fallas[tid] < self.INTENTOS or x["estado"] == "abierto":
                    continue
                estado, url, detalle = "rechazado", None, "No se pudo juntar después de {} intentos: {}".format(self.INTENTOS, e)
            if estado == "abierto":
                self.visto[tid] = time.monotonic() + 300      # un PR abierto se revisa cada 5 minutos
            if estado != x["estado"]:
                self.panel("POST", "/ramas/{}".format(tid), {"estado": estado, "url": url, "detalle": detalle[-15000:]})
                self.registrar("tarea {} ({}, {}): {} {}".format(tid, x["agente"], x["repo"], estado, url or detalle[:200]))

    def correr(self):
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda *_: self.fin.set())
        threading.Thread(target=self.latir, daemon=True).start()
        self.registrar("Integrador en marcha: " + ", ".join(self.cfg["repos"]))
        while not self.fin.is_set():
            try:
                self.vuelta()
            except Falla as e:
                self.registrar(str(e))
            self.fin.wait(self.cfg["cada_segundos"])


def revisar(cfg):
    bien = True

    def decir(ok, que, como=""):
        nonlocal bien
        bien = bien and ok
        print("{} {}{}".format("bien " if ok else "FALTA", que, "" if ok or not como else ". " + como))

    decir(bool(shutil.which("git")), "git")
    if cfg["pruebas_en"]:
        try:
            with tempfile.TemporaryDirectory() as t:
                decir(probar(cfg, t, ["true"])[0], "correr pruebas en el otro equipo")
        except (Falla, OSError) as e:
            decir(False, "correr pruebas en el otro equipo", str(e))
    else:
        decir(bool(shutil.which("bwrap")), "bwrap", "Instala bubblewrap: las pruebas corren aisladas")
    decir(os.access(cfg["entregas"], os.R_OK | os.X_OK), "leer las entregas", "Este usuario debe estar en el grupo de los agentes")
    try:
        codigo, _ = pedir("GET", cfg["servidor_url"].rstrip("/") + "/api/integrador/ramas", secreto(cfg["archivo_token"]), directo=True)
        decir(codigo == 200, "entrar al panel", "Respondió {}: revisa TOKEN_INTEGRADOR en servidor/.env".format(codigo))
    except (Falla, OSError) as e:
        decir(False, "entrar al panel", str(e))
    try:
        token = token_github(cfg)
    except (Falla, OSError) as e:
        decir(False, "clave de GitHub", str(e))
        return False
    for nombre, r in cfg["repos"].items():
        try:
            codigo, d = pedir("GET", "{}/repos/{}".format(cfg["github_api"], r["github"]), token)
            decir(codigo == 200 and bool((d.get("permissions") or {}).get("push")), "escribir en " + r["github"],
                  "La clave necesita permiso de contenido y de pull requests en ese repo")
            if codigo == 200 and not d.get("private"):
                print("ojo   {} es público: lo que entreguen los agentes se verá en cada PR".format(r["github"]))
        except Falla as e:
            decir(False, "GitHub", str(e))
        if not r["pruebas"]:
            print("ojo   {} no tiene pruebas: con «unir» se juntaría todo lo que no choque".format(nombre))
    return bien


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("que", choices=("correr", "una-vez", "revisar", "espejos"))
    p.add_argument("--config", required=True)
    a = p.parse_args()
    os.umask(0o022)     # el vigilante lee los espejos con otro usuario; aquí no se guarda ninguna clave
    cfg = leer_config(a.config)
    if a.que == "revisar":
        return 0 if revisar(cfg) else 1
    if a.que == "espejos":
        for nombre in cfg["repos"]:
            print(nombre, Copia(cfg, nombre, token_github(cfg)).al_dia()[:12])
        return 0
    s = Servicio(cfg)
    s.vuelta() if a.que == "una-vez" else s.correr()
    return 0


if __name__ == "__main__":
    sys.exit(main())
