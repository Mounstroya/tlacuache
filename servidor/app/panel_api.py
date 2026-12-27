"""API del panel: sesión por cookie, CSRF en cada escritura y contraseña de nuevo solo para aflojar
una protección o quitar el STOP. Aprobar y reanudar usan la sesión abierta."""
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import acciones, avisos, cambios, hallazgos, negocio as n, reporte, seguridad as seg

COOKIE = "sesion_agentes"


def _ip(request):
    return request.client.host if request.client else "desconocida"


def _origen_propio(request: Request):
    origen = request.headers.get("origin")
    if origen and urlsplit(origen).netloc.lower() != request.headers.get("host", "").lower():
        raise HTTPException(403, "Origen no permitido.")
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        raise HTTPException(403, "Origen no permitido.")


def exigir_sesion(request: Request):
    s = request.app.state
    sesion = seg.leer_sesion(s.base, s.cfg, request.cookies.get(COOKIE))
    if not sesion:
        raise HTTPException(401, "Tu sesión terminó. Entra de nuevo.")
    if request.method not in ("GET", "HEAD"):
        _origen_propio(request)
        if not seg.iguales(request.headers.get("x-csrf", ""), sesion["csrf"]):
            raise HTTPException(403, "La página quedó vieja. Recárgala.")
    return sesion


def confirmar_clave(request: Request, clave: str | None):
    s = request.app.state
    try:
        if not clave or not seg.comprobar_clave(s.base, s.cfg, clave, _ip(request)):
            raise HTTPException(403, "La contraseña no es correcta.")
    except seg.DemasiadosIntentos:
        raise HTTPException(429, "Demasiados intentos. Espera 15 minutos.") from None


abiertas = APIRouter(prefix="/api/panel")
rutas = APIRouter(prefix="/api/panel", dependencies=[Depends(exigir_sesion)])


class Clave(BaseModel):
    clave: str | None = Field(None, max_length=500)


class Motivo(BaseModel):
    motivo: str = Field("", max_length=500)


class Tarea(BaseModel):
    agente: str
    titulo: str
    encargo: str
    despues_de: list[int] | None = None


class Respuesta(BaseModel):
    aprobado: bool
    respuesta: str = ""


class Calificacion(BaseModel):
    sirvio: str
    comentario: str = ""


class Resolver(BaseModel):
    accion: str
    nota: str = Field("", max_length=500)


class Pedir(BaseModel):
    texto: str
    tipo: str | None = None
    repo: str | None = None


class Repeticion(BaseModel):
    dias: list[int] = Field(max_length=7)
    hora: str = "09:00"


class Manana(BaseModel):
    activo: bool
    hora: str = "08:00"


class Cambio(Clave):
    tipo: str
    cambio: dict[str, Any]


class Resolucion(Clave):
    aprobar: bool


class Suscripcion(BaseModel):
    endpoint: str = Field(max_length=1000)
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)
    nombre: str = Field("", max_length=200)


class Corrida(BaseModel):
    objetivo: str
    perfil: str
    agentes: list[dict[str, Any]] | None = None
    reserva_semanal: int | None = None
    tope_cinco_horas: int | None = None
    max_turnos: int | None = None
    max_minutos: int | None = None
    horario: dict[str, str] | None = None
    tareas: list[dict[str, Any]] | None = None
    comunicacion: bool = True
    borrador: bool = False


@abiertas.get("/sesion")
def sesion(request: Request):
    s = request.app.state
    x = seg.leer_sesion(s.base, s.cfg, request.cookies.get(COOKIE))
    return {"dentro": bool(x), "csrf": x["csrf"] if x else None}


@abiertas.post("/entrar")
def entrar(datos: Clave, request: Request, response: Response):
    _origen_propio(request)
    s = request.app.state
    confirmar_clave(request, datos.clave)
    token, csrf = seg.abrir_sesion(s.base, s.cfg)
    response.set_cookie(COOKIE, token, max_age=s.cfg.sesion_dias * 86400, httponly=True, samesite="strict",
                        secure=s.cfg.cookie_segura, path="/")
    return {"dentro": True, "csrf": csrf}


@rutas.post("/salir")
def salir(request: Request, response: Response):
    seg.cerrar_sesion(request.app.state.base, request.cookies[COOKIE])
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
    return {"dentro": False}


@rutas.get("/resumen")
def resumen(request: Request):
    s = request.app.state
    with s.base.leer() as con:
        return n.resumen(con, s.cfg)


@rutas.get("/reporte")
def ver_reporte(request: Request):
    s = request.app.state
    with s.base.leer() as con:
        return {"zona_horaria": s.cfg.zona_horaria, **reporte.reporte(con, ZoneInfo(s.cfg.zona_horaria), n.ahora())}


@rutas.get("/catalogo")
def catalogo(request: Request):
    with request.app.state.base.leer() as con:
        return n.catalogo(con)


@rutas.get("/corridas")
def corridas(request: Request, antes_de: int | None = None, limite: int = 20):
    with request.app.state.base.leer() as con:
        return n.historial(con, limite, antes_de)


def _detalle(con, cid):
    return n.ver_corrida(con, n.fila_corrida(con, cid))


@rutas.get("/corridas/{cid}")
def corrida(cid: int, request: Request):
    with request.app.state.base.leer() as con:
        return _detalle(con, cid)


@rutas.post("/corridas", status_code=201)
def crear(datos: Corrida, request: Request):
    s = request.app.state
    with s.base.escribir() as con:
        return _detalle(con, n.crear_corrida(con, s.cfg, datos.model_dump(exclude_unset=True), "panel"))


@rutas.post("/corridas/{cid}/repetir", status_code=201)
def repetir(cid: int, request: Request):
    s = request.app.state
    with s.base.escribir() as con:
        return _detalle(con, n.repetir_corrida(con, s.cfg, cid, "panel"))


@rutas.post("/corridas/{cid}/aprobar")
def aprobar(cid: int, request: Request):
    with request.app.state.base.escribir() as con:
        n.aprobar_corrida(con, cid)
        return _detalle(con, cid)


@rutas.post("/corridas/{cid}/rechazar")
def rechazar(cid: int, datos: Motivo, request: Request):
    with request.app.state.base.escribir() as con:
        n.rechazar_corrida(con, cid, datos.motivo)
        return _detalle(con, cid)


@rutas.post("/corridas/{cid}/pausar")
def pausar(cid: int, request: Request):
    with request.app.state.base.escribir() as con:
        n.pausar_corrida(con, cid, "panel")
        return _detalle(con, cid)


@rutas.post("/corridas/{cid}/reanudar")
def reanudar(cid: int, request: Request):
    with request.app.state.base.escribir() as con:
        n.reanudar_corrida(con, cid)
        return _detalle(con, cid)


@rutas.post("/corridas/{cid}/tareas", status_code=201)
def agregar_tarea(cid: int, datos: Tarea, request: Request):
    with request.app.state.base.escribir() as con:
        n.agregar_tarea(con, cid, datos.model_dump(), "panel")
        return _detalle(con, cid)


@rutas.delete("/corridas/{cid}/tareas/{tid}")
def quitar_tarea(cid: int, tid: int, request: Request):
    with request.app.state.base.escribir() as con:
        n.quitar_tarea(con, cid, tid, "panel")
        return _detalle(con, cid)


@rutas.post("/corridas/{cid}/calificar")
def calificar(cid: int, datos: Calificacion, request: Request):
    with request.app.state.base.escribir() as con:
        n.calificar(con, cid, datos.sirvio, datos.comentario, "panel")
        return {"ok": True}


@rutas.post("/calificar/saltar")
def saltar_todas(request: Request):
    with request.app.state.base.escribir() as con:
        n.saltar_todas(con)
        return {"ok": True}


@rutas.get("/graficas")
def graficas(request: Request):
    s = request.app.state
    with s.base.leer() as con:
        return n.graficas(con, s.cfg)


@rutas.get("/bandeja")
def bandeja(request: Request, estado: str = "nuevo", limite: int = 50, antes_de: int | None = None):
    with request.app.state.base.leer() as con:
        return hallazgos.listar(con, estado, limite=limite, antes_de=antes_de)


@rutas.post("/bandeja/{hid}")
def resolver_tarjeta(hid: int, datos: Resolver, request: Request):
    with request.app.state.base.escribir() as con:
        acciones.resolver(con, hid, datos.accion, datos.nota)
        return {"ok": True}


@rutas.post("/bandeja/{hid}/arreglar", status_code=201)
def arreglar(hid: int, request: Request):
    s = request.app.state
    with s.base.escribir() as con:
        return {"corrida_id": acciones.arreglar(con, s.cfg, hid)}


@rutas.post("/pedir/entender")
def entender(datos: Pedir, request: Request):
    with request.app.state.base.leer() as con:
        return acciones.interpretar(con, datos.texto, datos.tipo, datos.repo)


@rutas.post("/pedir", status_code=201)
def pedir(datos: Pedir, request: Request):
    s = request.app.state
    with s.base.escribir() as con:
        return {"corrida_id": acciones.pedir(con, s.cfg, datos.texto, datos.tipo, datos.repo)}


@rutas.get("/repeticiones")
def repeticiones(request: Request):
    with request.app.state.base.leer() as con:
        return acciones.repeticiones(con)


@rutas.post("/corridas/{cid}/repeticion")
def repeticion(cid: int, datos: Repeticion, request: Request):
    with request.app.state.base.escribir() as con:
        acciones.guardar_repeticion(con, cid, datos.dias, datos.hora)
        return _detalle(con, cid)


@rutas.post("/avisos/manana")
def manana(datos: Manana, request: Request):
    with request.app.state.base.escribir() as con:
        return avisos.guardar_manana(con, datos.activo, datos.hora)


@rutas.post("/pedidos/{pid}")
def pedido(pid: int, datos: Respuesta, request: Request):
    with request.app.state.base.escribir() as con:
        n.resolver_pedido(con, pid, datos.aprobado, datos.respuesta)
        return {"ok": True}


@rutas.get("/avisos")
def ver_avisos(request: Request):
    with request.app.state.base.escribir() as con:  # la primera vez crea la llave
        return avisos.estado(con)


@rutas.post("/avisos", status_code=201)
def activar_avisos(datos: Suscripcion, request: Request):
    with request.app.state.base.escribir() as con:
        return {"id": avisos.suscribir(con, **datos.model_dump())}


@rutas.delete("/avisos/{id_}")
def quitar_avisos(id_: int, request: Request):
    with request.app.state.base.escribir() as con:
        avisos.quitar(con, id_)
        return {"ok": True}


@rutas.post("/avisos/{id_}/probar")
def probar_aviso(id_: int, request: Request):
    s = request.app.state
    if not avisos.mandar(s.base, s.cfg, [avisos._aviso("Aviso de prueba", "Los avisos funcionan en este dispositivo.")], id_):
        raise n.ErrorNegocio("El servicio de avisos no lo aceptó. Apaga y vuelve a activar los avisos.", 502)
    return {"ok": True}


@rutas.post("/stop")
def stop(datos: Motivo, request: Request):
    with request.app.state.base.escribir() as con:
        n.detener_todo(con, "panel", datos.motivo)
        return n.paro(con)


@rutas.post("/stop/quitar")
def quitar_stop(datos: Clave, request: Request):
    confirmar_clave(request, datos.clave)
    with request.app.state.base.escribir() as con:
        n.quitar_paro(con)
        return n.paro(con)


@rutas.post("/configuracion")
def configuracion(datos: Cambio, request: Request):
    if datos.clave is not None:
        confirmar_clave(request, datos.clave)
    with request.app.state.base.escribir() as con:
        return {"cambios": cambios.aplicar_desde_panel(con, datos.tipo, datos.cambio, datos.clave is not None)}


@rutas.post("/cambios/{id_}")
def resolver_cambio(id_: int, datos: Resolucion, request: Request):
    if datos.aprobar:
        confirmar_clave(request, datos.clave)
    with request.app.state.base.escribir() as con:
        cambios.resolver_en_panel(con, id_, datos.aprobar)
        return {"ok": True}
