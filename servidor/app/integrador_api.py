"""API del integrador. Con su token solo se ven las ramas por juntar y se dice en qué quedaron."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import integraciones
from .seguridad import bearer, iguales


def exigir_integrador(request: Request):
    token = request.app.state.cfg.token_integrador
    if not token or not iguales(bearer(request.headers.get("authorization")), token):
        raise HTTPException(401, "Token del integrador inválido.", {"WWW-Authenticate": "Bearer"})


rutas = APIRouter(prefix="/api/integrador", dependencies=[Depends(exigir_integrador)])


class Resultado(BaseModel):
    estado: Literal["abierto", "unido", "cerrado", "choque", "pruebas", "rechazado", "sin_cambios"]
    url: str | None = Field(None, max_length=500, pattern=r"^https://[^\s\"'<>]+$")
    detalle: str = Field("", max_length=20000)


@rutas.get("/ramas")
def ramas(request: Request):
    with request.app.state.base.escribir() as con:
        return integraciones.por_hacer(con)


@rutas.post("/ramas/{tarea_id}")
def resultado(tarea_id: int, datos: Resultado, request: Request):
    with request.app.state.base.escribir() as con:
        integraciones.resolver(con, tarea_id, datos.estado, datos.url, datos.detalle)
        return {"ok": True}
