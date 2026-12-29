"""Relevos: otras computadoras con su propio vigilante. Cada una tiene su token, y sus carriles van aparte de los demás.

El equipo 0 es el principal: usa TOKEN_VIGILANTE, tiene los repos y deja las ramas para el integrador. Los relevos no se hablan con él:
los repos y las entregas pasan por aquí, comprobados y con tamaño limitado."""
import hashlib
import os
import re
import secrets
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from .db import ahora, ajuste, guardar_ajuste, registrar
from .seguridad import huella, iguales

POR_EQUIPO = 16                 # carriles de cada equipo: el carril global es equipo * 16 + el suyo
EQUIPOS_MAX = 20
MAX_REPO = 500 * 1024 * 1024
MAX_ENTREGA = 210 * 1024 * 1024
DIAS = 14
MAX_GUARDADO = 3 * 1024 ** 3
SUBIDA = re.compile(r"/api/vigilante/(?:repos/[A-Za-z0-9][A-Za-z0-9._-]{0,99}|tareas/\d{1,12}/entrega)")
_equipo = ContextVar("equipo", default=0)


def equipo():
    return _equipo.get()


@contextmanager
def como(eq):
    """Lo de adentro mira el uso, los topes y lo que acepta ese equipo."""
    marca = _equipo.set(eq)
    try:
        yield
    finally:
        _equipo.reset(marca)


def de_carril(carril):
    return carril // POR_EQUIPO


def de_token(con, cfg, token):
    """El equipo de ese token, o None."""
    if iguales(token, cfg.token_vigilante):
        return 0
    f = con.execute("SELECT id FROM equipos WHERE token_hash=?", (huella(token),)).fetchone() if token else None
    return f["id"] if f else None


def hay(con):
    return bool(con.execute("SELECT 1 FROM equipos LIMIT 1").fetchone())


def nombre(con, eq):
    f = con.execute("SELECT nombre FROM equipos WHERE id=?", (eq,)).fetchone() if eq else None
    return f["nombre"] if f else "Principal" if not eq else "Computadora quitada"


def agregar(con, nombre_):
    """Solo desde el panel, con contraseña. El token se ve una vez: aquí se guarda su huella."""
    from .negocio import ErrorNegocio, _texto
    n = _texto(nombre_, "el nombre", 40)
    if con.execute("SELECT 1 FROM equipos WHERE lower(nombre)=lower(?)", (n,)).fetchone() or n.lower() == "principal":
        raise ErrorNegocio("Ya hay una computadora con ese nombre.")
    if con.execute("SELECT COUNT(*) FROM equipos").fetchone()[0] >= EQUIPOS_MAX:
        raise ErrorNegocio(f"El máximo son {EQUIPOS_MAX} computadoras.")
    token = secrets.token_urlsafe(36)
    eid = con.execute("INSERT INTO equipos(nombre,token_hash,creado) VALUES(?,?,?)", (n, huella(token), ahora())).lastrowid
    registrar(con, "panel", "equipo_agregado", n)
    return {"id": eid, "nombre": n, "token": token}


def quitar(con, eid):
    """Su token deja de servir en ese momento. Lo que llevaba vuelve a la fila."""
    from . import negocio as n
    f = con.execute("SELECT * FROM equipos WHERE id=?", (eid,)).fetchone()
    if not f:
        raise n.ErrorNegocio("Esa computadora no existe.", 404)
    con.execute("DELETE FROM equipos WHERE id=?", (eid,))
    con.execute("DELETE FROM ajustes WHERE clave=?", (f"vigilante:{eid}",))
    bajo, alto = eid * POR_EQUIPO, (eid + 1) * POR_EQUIPO
    guardar_ajuste(con, "carriles", {k: v for k, v in (ajuste(con, "carriles") or {}).items() if not bajo <= int(k) < alto})
    for t in con.execute("SELECT t.* FROM tareas t JOIN corridas c ON c.id=t.corrida_id WHERE t.estado='corriendo' AND c.carril>=? AND c.carril<?",
                         (bajo, alto)).fetchall():
        n._soltar(con, t, f"Se quitó la computadora «{f['nombre']}»")
    con.execute(f"UPDATE corridas SET activada=NULL, estado='aprobada', carril=0 WHERE {n.ACTIVA} AND carril>=? AND carril<?", (bajo, alto))
    registrar(con, "panel", "equipo_quitado", f["nombre"])


def listar(con, cfg):
    from . import negocio as n
    vivos = n.carriles_vivos(con)
    r = []
    for eid, nom, creado in [(0, "Principal", None)] + [tuple(x) for x in con.execute("SELECT id, nombre, creado FROM equipos ORDER BY id")]:
        with como(eid):
            v, conectado = n.vigilante(con), n.conectado(con, cfg)
        uso = v.get("uso") or {}
        r.append({"id": eid, "nombre": nom, "creado": creado, "conectado": conectado, "ultimo_latido": v.get("recibido"),
                  "carriles": sum(de_carril(k) == eid for k in vivos), "motivo": v.get("motivo") or "", "estado": v.get("estado"),
                  "semanal": (uso.get("semanal") or {}).get("usado"), "cinco_horas": (uso.get("cinco_horas") or {}).get("usado"),
                  "trabaja_en": [x["titulo"] for x in con.execute(
                      "SELECT t.titulo FROM tareas t JOIN corridas c ON c.id=t.corrida_id WHERE t.estado='corriendo' AND c.carril>=? AND c.carril<? ORDER BY t.id",
                      (eid * POR_EQUIPO, (eid + 1) * POR_EQUIPO))],
                  "faltan": (v.get("acepta") or {}).get("faltan") or []})
    return r


def comandos_pedidos(con):
    """Lo último que dijo el principal, o None si no se sabe. Es solo para avisar: no cambia a quién le toca cada tarea."""
    from .negocio import vigilante
    with como(0):
        return (vigilante(con).get("acepta") or {}).get("comandos")


# ---------------------------------------------------------------- qué puede tomar un relevo

def lo_que_acepta(con, acepta):
    """Un relevo no tiene repos propios: recibe los que el principal comparte y siguen encendidos en el panel."""
    if not acepta:
        return acepta
    with como(0):
        from .negocio import vigilante
        compartidos = (vigilante(con).get("acepta") or {}).get("compartidos") or []
    activos = {x["nombre"] for x in con.execute("SELECT nombre FROM repos WHERE activo=1")}
    return {**acepta, "repos": [x for x in compartidos if x in activos] if acepta.get("recibe_repos") else []}


def puede(con, cfg, c):
    """Si el equipo que pregunta se queda con esta corrida. Cuando nadie puede, la toma el principal: ahí se explica qué falta."""
    from . import negocio as n
    if _apto(con, cfg, c):
        return True
    if equipo():
        return False
    for f in con.execute("SELECT id FROM equipos").fetchall():
        with como(f["id"]):
            if n.conectado(con, cfg) and _apto(con, cfg, c):
                return False
    return True


def _apto(con, cfg, c):
    from . import negocio as n
    conf = n.j(c["config"])
    if n.motivo_para_no_iniciar(con, cfg, conf):
        return False
    for a in conf["agentes"]:
        f = con.execute("SELECT * FROM agentes WHERE id=?", (a["agente"],)).fetchone()
        if not f or n.no_aceptado(con, f["nombre"], f["modelo"], n.j(f["herramientas"]), a["repo"]):
            return False
    return conf["modo"] != "automatico" or n.automatico_permitido(con)


def devolver_si_no_puede(con, cfg, carril):
    """Un equipo que llegó a su tope no retiene una corrida que otro puede seguir. Si dejó una tarea a medias, la espera: ahí están sus archivos."""
    from . import negocio as n
    c = n.activa_en(con, carril)
    if c and hay(con) and not con.execute("SELECT 1 FROM tareas WHERE corrida_id=? AND estado IN ('corriendo','pausada')", (c["id"],)).fetchone() \
            and not puede(con, cfg, c):
        con.execute("UPDATE corridas SET activada=NULL, estado='aprobada', carril=0 WHERE id=?", (c["id"],))
        registrar(con, "sistema", "corrida_a_la_fila", f"«{nombre(con, equipo())}» no puede seguirla ahora", c["id"])


# ---------------------------------------------------------------- archivos

def carpeta(cfg, que):
    d = Path(cfg.ruta_datos, "relevos", que)
    d.mkdir(parents=True, exist_ok=True)
    return d


async def recibir(request, cfg, maximo, ya_guardado=0):
    """Escribe el cuerpo en un archivo temporal. Devuelve (ruta, sha256, tamaño) solo si llegó completo y coincide."""
    from .negocio import ErrorNegocio
    esperado = request.headers.get("x-sha256", "")
    largo = request.headers.get("content-length", "")
    if not re.fullmatch(r"[0-9a-f]{64}", esperado) or not largo.isdigit():
        raise ErrorNegocio("Falta X-SHA256 o Content-Length.", 422)
    if int(largo) > maximo or ya_guardado + int(largo) > MAX_GUARDADO:
        raise ErrorNegocio("El archivo es demasiado grande.", 413)
    fd, ruta = tempfile.mkstemp(dir=carpeta(cfg, "parcial"))
    suma, total = hashlib.sha256(), 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for trozo in request.stream():
                total += len(trozo)
                if total > maximo:
                    raise ErrorNegocio("El archivo es demasiado grande.", 413)
                suma.update(trozo)
                f.write(trozo)
        if suma.hexdigest() != esperado or total != int(largo):
            raise ErrorNegocio("El archivo llegó incompleto. Envíalo otra vez.", 422)
        return ruta, esperado, total
    except BaseException:
        os.unlink(ruta)
        raise


def guardado(con):
    return con.execute("SELECT COALESCE(SUM(tam),0) FROM (SELECT tam FROM entregas_guardadas UNION ALL SELECT tam FROM repos_guardados)").fetchone()[0]


def limpiar(con, cfg):
    """Lo viejo se borra, y lo más antiguo si ya casi no cabe. Los originales siguen en el equipo que los hizo."""
    total = guardado(con)
    for f in con.execute("SELECT * FROM entregas_guardadas ORDER BY creada").fetchall():
        if f["creada"] > ahora() - DIAS * 86400 and total < MAX_GUARDADO * 0.8:
            break
        con.execute("DELETE FROM entregas_guardadas WHERE tarea_id=?", (f["tarea_id"],))
        (carpeta(cfg, "entregas") / f"{f['tarea_id']}.tgz").unlink(missing_ok=True)
        total -= f["tam"]
    for r in carpeta(cfg, "parcial").iterdir():     # de una subida que se cortó
        if r.stat().st_mtime < ahora() - 3600:
            r.unlink(missing_ok=True)


def para_principal(con):
    """Lo que el principal tiene que mover para los relevos. Va en su latido."""
    if equipo() or not hay(con):
        return None
    pedidas = [t for t, cuando in (ajuste(con, "entregas_pedidas") or {}).items() if cuando > ahora() - 600]
    return {"repos": {x["nombre"]: x["commit_"] for x in con.execute("SELECT nombre, commit_ FROM repos_guardados")},
            "subir": [int(t) for t in pedidas],
            "traer": [x["tarea_id"] for x in con.execute(
                "SELECT g.tarea_id FROM entregas_guardadas g JOIN tareas t ON t.id=g.tarea_id WHERE g.equipo<>0 AND g.traida=0 "
                "AND t.repo IS NOT NULL AND t.rama IS NOT NULL AND t.estado='terminada' ORDER BY g.tarea_id LIMIT 20")]}


def pedir(con, tid):
    p = {k: v for k, v in (ajuste(con, "entregas_pedidas") or {}).items() if v > ahora() - 600}
    if str(tid) not in p:
        guardar_ajuste(con, "entregas_pedidas", {**p, str(tid): ahora()})


def en_curso(con, eq):
    """Las tareas que ese equipo tiene corriendo: solo por ellas puede pedir archivos."""
    return con.execute("SELECT * FROM tareas WHERE estado='corriendo' AND equipo=?", (eq,)).fetchall()


def le_toca(con, eq, tid):
    """Un relevo solo baja las entregas que su tarea en curso puede leer."""
    from . import espacios, negocio as n
    for t in en_curso(con, eq):
        c = n.fila_corrida(con, t["corrida_id"])
        if tid in {p["id"] for p in n._previas(con, t, n.j(c["config"]))} or \
                c["espacio_id"] and tid in {p["id"] for p in espacios.previas(con, t, c)}:
            return True
    return False
