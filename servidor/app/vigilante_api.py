"""API del vigilante, tal como la describe CONTRATO.md."""
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import negocio as n
from .db import ajuste
from .seguridad import bearer, iguales


def exigir_vigilante(request: Request):
    if not iguales(bearer(request.headers.get("authorization")), request.app.state.cfg.token_vigilante):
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


class Topes(BaseModel):
    reserva_semanal: float = Field(30, ge=0, le=100)
    tope_cinco_horas: float = Field(80, ge=0, le=100)
    max_turnos: int = Field(60, ge=1)
    max_minutos: float = Field(45, gt=0)
    max_paralelo: int = 1
    automatico_permitido: bool = False
    lectura_max_segundos: float = Field(300, gt=0)
    a_fondo: AFondo | None = None


class Acepta(BaseModel):
    modelos: list[str] = Field(max_length=100)
    herramientas: list[str] = Field(max_length=100)
    repos: list[str] | None = Field(None, max_length=1000)  # None: un vigilante anterior, que no los informa
    espacios: bool = False  # sabe montar archivos de rondas anteriores


class Latido(BaseModel):
    carril: int = Field(0, ge=0, le=15)  # un vigilante anterior tiene uno solo
    uso: Uso | None = None
    corrida_id: int | None = None
    tarea_id: int | None = None
    estado: Literal["libre", "corriendo", "deteniendo", "bloqueado"] | None = None
    motivo: str | None = None
    topes: Topes | None = None
    acepta: Acepta | None = None  # None: un vigilante anterior, que no lo informa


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
    with s.base.escribir() as con:
        return n.recibir_latido(con, s.cfg, datos.model_dump())


@rutas.post("/tareas/siguiente")
def siguiente(datos: Siguiente, request: Request):
    s = request.app.state
    with s.base.escribir() as con:
        return n.siguiente_tarea(con, s.cfg, datos.corrida_id, datos.commits)


@rutas.post("/tareas/{tarea_id}/evento")
def evento(tarea_id: int, datos: Evento, request: Request):
    with request.app.state.base.escribir() as con:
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
            "limites": ajuste(con, "limites"), "modo": ajuste(con, "modo"), "zona_horaria": s.cfg.zona_horaria}
