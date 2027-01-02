"""API del vigilante, tal como la describe CONTRATO.md."""
import os
import re
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, BeforeValidator, Field

from . import llaves, negocio as n, relevos
from .db import ahora, ajuste
from .seguridad import bearer


def exigir_vigilante(request: Request):
    s = request.app.state
    with s.base.leer() as con:
        request.state.equipo = relevos.de_token(con, s.cfg, bearer(request.headers.get("authorization")))
    if request.state.equipo is None:
        raise HTTPException(401, "Token del vigilante inválido.", {"WWW-Authenticate": "Bearer"})


rutas = APIRouter(prefix="/api/vigilante", dependencies=[Depends(exigir_vigilante)])


class Ventana(BaseModel):
    usado: float | None = Field(None, ge=0)
    reinicia: float | None = None


class Uso(BaseModel):
    leido_en: float | None = None  # sin lectura todavía
    plan: str | None = None
    fuente: str | None = None
    confiable: bool | None = None
    cinco_horas: Ventana | None = None
    semanal: Ventana | None = None
    uso_extra: bool | None = None


class AFondo(BaseModel):
    reserva_semanal: float = Field(ge=1, le=100)
    tope_cinco_horas: float = Field(ge=0, le=99)


class TopesCreditos(BaseModel):
    usd_tarea: float = Field(gt=0)
    usd_dia: float = Field(gt=0)
    usd_total: float = Field(gt=0)


class Creditos(BaseModel):
    """Cómo van los créditos de la API en ese equipo. De la llave solo llegan sus últimos 4 caracteres."""
    listo: bool = False
    motivo: str | None = Field(None, max_length=300)
    hoy: float | None = Field(None, ge=0)
    total: float | None = Field(None, ge=0)
    llave: str | None = Field(None, max_length=4)


class Topes(BaseModel):
    reserva_semanal: float = Field(30, ge=0, le=100)
    tope_cinco_horas: float = Field(80, ge=0, le=100)
    max_turnos: int = Field(60, ge=1)
    max_minutos: float = Field(45, gt=0)
    max_paralelo: int = 1
    automatico_permitido: bool = False
    lectura_max_segundos: float = Field(300, gt=0)
    a_fondo: AFondo | None = None
    creditos: TopesCreditos | None = None


def _textos(maximo):
    """Listas que solo sirven para avisar: lo que no cabe o viene raro se quita, porque rechazar el latido detendría el trabajo."""
    return BeforeValidator(lambda v: [x for x in v if isinstance(x, str) and x.isprintable() and 0 < len(x) <= 200][:maximo]
                           if isinstance(v, list) else None)


class Acepta(BaseModel):
    modelos: list[str] = Field(max_length=100)
    herramientas: list[str] = Field(max_length=100)
    repos: list[str] | None = Field(None, max_length=1000)  # None: un vigilante anterior, que no los informa
    espacios: bool = False  # sabe montar archivos de rondas anteriores
    compartidos: list[str] = Field([], max_length=1000)  # los repos que el principal deja ir a los relevos
    recibe_repos: bool = False  # un relevo: los repos le llegan por aquí
    comandos: Annotated[list[str] | None, _textos(200)] = None  # del principal: los que piden los repos que comparte
    faltan: Annotated[list[str] | None, _textos(50)] = None  # de un relevo: qué no tiene para hacer esas tareas


class Latido(BaseModel):
    carril: int = Field(0, ge=0, le=15)  # un vigilante anterior tiene uno solo
    uso: Uso | None = None
    corrida_id: int | None = None
    tarea_id: int | None = None
    estado: Literal["libre", "corriendo", "deteniendo", "bloqueado"] | None = None
    motivo: str | None = None
    topes: Topes | None = None
    acepta: Acepta | None = None  # None: un vigilante anterior, que no lo informa
    creditos: Creditos | None = None  # None: ese equipo no los tiene permitidos


class Siguiente(BaseModel):
    corrida_id: int
    commits: dict[str, str] | None = None  # {repo: commit actual}; None: un vigilante anterior


class Evento(BaseModel):
    evento_id: str = Field(min_length=1, max_length=100)  # el mismo en cada reintento
    tipo: Literal["inicio", "avance", "fin", "error", "pausa"]
    sesion_id: str | None = None
    uso_antes: Any = None
    uso_despues: Any = None
    tokens: int | None = Field(None, ge=0)
    turnos: int | None = Field(None, ge=0)
    minutos: float | None = Field(None, ge=0)
    resultado: str | None = None
    rama: str | None = None
    archivos: list[str] | None = None
    error: str | None = None
    commit_base: str | None = None  # del que partió una tarea con repo


@rutas.post("/latido")
def latido(datos: Latido, request: Request):
    s = request.app.state
    with relevos.como(request.state.equipo), s.base.escribir() as con:
        r = n.recibir_latido(con, s.cfg, datos.model_dump())
    if datos.carril == 0 and datos.creditos:
        llave = llaves.por_entregar(s, request.state.equipo, datos.creditos.llave)
        if llave:
            r["llave_api"] = llave
    return r


@rutas.post("/tareas/siguiente")
def siguiente(datos: Siguiente, request: Request):
    s = request.app.state
    with relevos.como(request.state.equipo), s.base.escribir() as con:
        return n.siguiente_tarea(con, s.cfg, datos.corrida_id, datos.commits)


@rutas.post("/tareas/{tarea_id}/evento")
def evento(tarea_id: int, datos: Evento, request: Request):
    with relevos.como(request.state.equipo), request.app.state.base.escribir() as con:
        return n.recibir_evento(con, tarea_id, datos.model_dump())


@rutas.get("/config")
def config(request: Request):
    s = request.app.state
    with s.base.leer() as con:
        c = n.catalogo(con)
        campos_a = ("id", "nombre", "instrucciones", "modelo", "herramientas", "max_turnos", "max_minutos")
        return {
            "repos": [{"nombre": r["nombre"]} for r in c["repos"] if r["activo"]],
            "perfiles": [{k: p[k] for k in ("id", "nombre", "agentes")} for p in c["perfiles"] if p["activo"]],
            "agentes": [{k: a[k] for k in campos_a} for a in c["agentes"] if a["activo"]],
            "limites": ajuste(con, "limites"), "modo": ajuste(con, "modo"), "zona_horaria": s.cfg.zona_horaria,
            "comandos_pedidos": relevos.comandos_pedidos(con)}


# ---------------------------------------------------------------- archivos entre equipos

def _principal(request):
    if request.state.equipo:
        raise HTTPException(403, "Solo el equipo principal.")


@rutas.put("/repos/{nombre}")
async def subir_repo(nombre: str, request: Request):
    """El principal deja aquí el último commit de un repo que comparte."""
    _principal(request)
    s, commit = request.app.state, request.headers.get("x-commit", "")
    if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
        raise HTTPException(422, "Falta X-Commit.")
    with s.base.leer() as con:
        if not con.execute("SELECT 1 FROM repos WHERE nombre=? AND activo=1", (nombre,)).fetchone():
            raise HTTPException(404, "Ese repo no está encendido en el panel.")
        van = relevos.guardado(con)
    ruta, suma, tam = await relevos.recibir(request, s.cfg, relevos.MAX_REPO, van)
    with s.base.escribir() as con:
        os.replace(ruta, relevos.carpeta(s.cfg, "repos") / f"{nombre}.tgz")
        con.execute("INSERT INTO repos_guardados VALUES(?,?,?,?,?) ON CONFLICT(nombre) DO UPDATE SET commit_=excluded.commit_, "
                    "sha256=excluded.sha256, tam=excluded.tam, creado=excluded.creado", (nombre, commit, suma, tam, ahora()))
    return {"ok": True}


@rutas.get("/repos/{nombre}")
def bajar_repo(nombre: str, request: Request):
    s, eq = request.app.state, request.state.equipo
    with s.base.leer() as con:
        if not any(t["repo"] == nombre for t in relevos.en_curso(con, eq)):
            raise HTTPException(403, "Ninguna tarea de este equipo usa ese repo.")
        f = con.execute("SELECT * FROM repos_guardados WHERE nombre=?", (nombre,)).fetchone()
        ruta = relevos.carpeta(s.cfg, "repos") / f"{nombre}.tgz"
        if not f or not ruta.is_file():
            return JSONResponse({"espera": True}, 202)     # el principal lo sube en su siguiente vuelta
    if request.headers.get("x-tengo") == f["commit_"]:
        return Response(headers={"X-Igual": "1", "X-Commit": f["commit_"]})
    return FileResponse(ruta, media_type="application/gzip", headers={"X-SHA256": f["sha256"], "X-Commit": f["commit_"]})


@rutas.put("/tareas/{tarea_id}/entrega")
async def subir_entrega(tarea_id: int, request: Request):
    s, eq = request.app.state, request.state.equipo
    with s.base.leer() as con:
        t = con.execute("SELECT equipo, estado FROM tareas WHERE id=?", (tarea_id,)).fetchone()
        if not t or t["equipo"] != eq or t["estado"] not in ("corriendo", "terminada", "pausada"):
            raise HTTPException(409, "Esa tarea no es de este equipo.")
        van = relevos.guardado(con)
    ruta, suma, tam = await relevos.recibir(request, s.cfg, relevos.MAX_ENTREGA, van)
    with s.base.escribir() as con:
        # Pudo pasar a otro equipo mientras subía.
        if not con.execute("SELECT 1 FROM tareas WHERE id=? AND equipo=?", (tarea_id, eq)).fetchone():
            os.unlink(ruta)
            raise HTTPException(409, "Esa tarea ya la tiene otro equipo.")
        os.replace(ruta, relevos.carpeta(s.cfg, "entregas") / f"{tarea_id}.tgz")
        con.execute("INSERT INTO entregas_guardadas VALUES(?,?,?,?,?,0) ON CONFLICT(tarea_id) DO UPDATE SET equipo=excluded.equipo, "
                    "sha256=excluded.sha256, tam=excluded.tam, creada=excluded.creada, traida=0", (tarea_id, eq, suma, tam, ahora()))
        pedidas = ajuste(con, "entregas_pedidas") or {}
        if pedidas.pop(str(tarea_id), None):
            n.guardar_ajuste(con, "entregas_pedidas", pedidas)
    return {"ok": True}


@rutas.get("/tareas/{tarea_id}/entrega")
def bajar_entrega(tarea_id: int, request: Request):
    s, eq = request.app.state, request.state.equipo
    with s.base.escribir() as con:
        if eq and not relevos.le_toca(con, eq, tarea_id):
            raise HTTPException(403, "La tarea en curso de este equipo no usa esa entrega.")
        t = con.execute("SELECT t.*, c.espacio_id FROM tareas t JOIN corridas c ON c.id=t.corrida_id WHERE t.id=? AND t.estado='terminada'",
                        (tarea_id,)).fetchone()
        f = con.execute("SELECT * FROM entregas_guardadas WHERE tarea_id=?", (tarea_id,)).fetchone()
        ruta = relevos.carpeta(s.cfg, "entregas") / f"{tarea_id}.tgz"
        if not t or not (f and ruta.is_file()) and (t["equipo"] or not eq):
            raise HTTPException(404, "Esa entrega no está guardada.")
        if not f or not ruta.is_file():
            relevos.pedir(con, tarea_id)
            return JSONResponse({"espera": True}, 202)
    return FileResponse(ruta, media_type="application/gzip", headers={
        "X-SHA256": f["sha256"], "X-Corrida": str(t["corrida_id"]), "X-Espacio": str(t["espacio_id"] or ""),
        "X-Repo": t["repo"] or "", "X-Base": t["commit_base"] or ""})


@rutas.post("/tareas/{tarea_id}/entrega/traida")
def entrega_traida(tarea_id: int, request: Request):
    _principal(request)
    with request.app.state.base.escribir() as con:
        con.execute("UPDATE entregas_guardadas SET traida=1 WHERE tarea_id=?", (tarea_id,))
    return {"ok": True}
