"""API del panel: sesión por cookie, CSRF en cada escritura y contraseña de nuevo solo para aflojar
una protección o quitar el STOP. Aprobar y reanudar usan la sesión abierta."""
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import acciones, avisos, cambios, espacios, hallazgos, llaves, negocio as n, relevos, reporte, seguridad as seg, textos

COOKIE = "sesion_agentes"


class ConClaves(JSONResponse):
    """Toda respuesta del panel lleva `<campo>_t` junto a las frases del sistema, para mostrarlas en otro idioma."""

    def render(self, content):
        return super().render(textos.anotar(content))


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
rutas = APIRouter(prefix="/api/panel", dependencies=[Depends(exigir_sesion)], default_response_class=ConClaves)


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


class AFondo(BaseModel):
    horas: float = Field(ge=0, le=168)
    clave: str | None = Field(None, max_length=500)


class Creditos(BaseModel):
    encender: bool
    clave: str | None = Field(None, max_length=500)


class Varias(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=200)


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


class Espacio(BaseModel):
    nombre: str | None = None
    objetivo: str | None = None
    contexto: str | None = None
    repo: str | None = None
    coordinador: str | None = None
    equipo: list[str] | None = None
    critico: str | None = None
    integrar: str | None = None
    modelos: list[str] | None = Field(None, max_length=20)
    limites: dict[str, int] | None = None


class Encender(Clave):
    version: str = Field(max_length=100)


class Mensaje(BaseModel):
    texto: str


class Suscripcion(BaseModel):
    endpoint: str = Field(max_length=1000)
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)
    nombre: str = Field("", max_length=200)
    idioma: str | None = Field(None, max_length=10)  # sin él, se queda el que tenía o español


class Idioma(BaseModel):
    idioma: str = Field(max_length=10)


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
        cid = n.crear_corrida(con, s.cfg, datos.model_dump(exclude_unset=True), "panel")
        n.aprobar_solas(con)
        return _detalle(con, cid)


@rutas.post("/corridas/{cid}/repetir", status_code=201)
def repetir(cid: int, request: Request):
    s = request.app.state
    with s.base.escribir() as con:
        nueva = n.repetir_corrida(con, s.cfg, cid, "panel")
        n.aprobar_solas(con)
        return _detalle(con, nueva)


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


@rutas.post("/a-fondo")
def poner_a_fondo(datos: AFondo, request: Request):
    if datos.horas:     # afloja los topes un rato: lo decide la persona. Quitarlo no pide nada
        confirmar_clave(request, datos.clave)
    s = request.app.state
    with s.base.escribir() as con:
        n.poner_a_fondo(con, datos.horas)
        return n.resumen(con, s.cfg)


@rutas.post("/creditos")
def poner_creditos(datos: Creditos, request: Request):
    if datos.encender:      # gasta dinero: lo decide la persona. Apagarlo no pide nada
        confirmar_clave(request, datos.clave)
    s = request.app.state
    with s.base.escribir() as con:
        n.poner_creditos(con, datos.encender)
        return n.resumen(con, s.cfg)


class Llave(Clave):
    equipo: int
    llave: str = Field(max_length=1000)


@rutas.post("/creditos/llave")
def poner_llave(datos: Llave, request: Request):
    """La llave solo pasa por aquí: espera en memoria a que su equipo la recoja."""
    confirmar_clave(request, datos.clave)
    s, llave = request.app.state, datos.llave.strip()
    if not llaves.LLAVE.match(llave):
        raise n.ErrorNegocio("Esa no parece una llave de la API: empieza con sk-ant- y no lleva espacios.")
    with s.base.escribir() as con:
        n.anotar_llave(con, datos.equipo)
    llaves.dejar(s, datos.equipo, llave)
    return {"ok": True}


class Equipo(Clave):
    nombre: str = Field(max_length=40)


@rutas.get("/equipos")
def equipos(request: Request):
    s = request.app.state
    with s.base.leer() as con:
        return relevos.listar(con, s.cfg)


@rutas.post("/equipos")
def agregar_equipo(datos: Equipo, request: Request):
    confirmar_clave(request, datos.clave)
    with request.app.state.base.escribir() as con:
        return relevos.agregar(con, datos.nombre)


@rutas.post("/equipos/{eid}/quitar")
def quitar_equipo(eid: int, request: Request):
    with request.app.state.base.escribir() as con:
        relevos.quitar(con, eid)
        return {"ok": True}


@rutas.get("/bandeja")
def bandeja(request: Request, estado: str = "nuevo", limite: int = 50, antes_de: int | None = None, espacio: int | None = None,
            que: str | None = None):
    with request.app.state.base.leer() as con:
        return hallazgos.listar(con, estado, limite=limite, antes_de=antes_de, espacio=espacio, que=que)


@rutas.post("/bandeja/ya-no")
def ya_no_aplican(datos: Varias, request: Request):
    with request.app.state.base.escribir() as con:
        for hid in datos.ids:
            acciones.resolver(con, hid, "ya_no")
        return {"ok": True}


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
        cid = acciones.pedir(con, s.cfg, datos.texto, datos.tipo, datos.repo)
        n.aprobar_solas(con)
        return {"corrida_id": cid}


@rutas.get("/repeticiones")
def repeticiones(request: Request):
    with request.app.state.base.leer() as con:
        return acciones.repeticiones(con)


@rutas.post("/corridas/{cid}/repeticion")
def repeticion(cid: int, datos: Repeticion, request: Request):
    with request.app.state.base.escribir() as con:
        acciones.guardar_repeticion(con, cid, datos.dias, datos.hora)
        return _detalle(con, cid)


@rutas.get("/espacios")
def ver_espacios(request: Request):
    s = request.app.state
    with s.base.leer() as con:
        return {"espacios": espacios.listar(con, s.cfg), "iniciales": espacios.iniciales(con), "permitido": espacios._permitido(con)}


def _espacio(s, con, eid):
    return espacios.ver(con, s.cfg, espacios.fila(con, eid), True)


@rutas.get("/espacios/{eid}")
def ver_espacio(eid: int, request: Request):
    s = request.app.state
    with s.base.leer() as con:
        return _espacio(s, con, eid)


@rutas.get("/espacios/{eid}/mensajes")
def ver_mensajes(eid: int, request: Request, antes_de: int | None = None):
    with request.app.state.base.leer() as con:
        return espacios.conversacion(con, eid, antes_de)


@rutas.post("/espacios", status_code=201)
def crear_espacio(datos: Espacio, request: Request):
    s = request.app.state
    with s.base.escribir() as con:
        return _espacio(s, con, espacios.guardar(con, espacios.validar(con, datos.model_dump(exclude_unset=True)), None, "panel"))


@rutas.post("/espacios/{eid}")
def cambiar_espacio(eid: int, datos: Espacio, request: Request):
    s = request.app.state
    with s.base.escribir() as con:
        antes = n.j(espacios.fila(con, eid)["config"])
        espacios.guardar(con, espacios.validar(con, datos.model_dump(exclude_unset=True), antes), eid, "panel")
        return _espacio(s, con, eid)


@rutas.post("/espacios/{eid}/encender")
def encender_espacio(eid: int, datos: Encender, request: Request):
    """Es la aprobación de la persona para las rondas de este espacio: siempre pide la contraseña."""
    confirmar_clave(request, datos.clave)
    s = request.app.state
    with s.base.escribir() as con:
        espacios.encender(con, eid, datos.version)
        return _espacio(s, con, eid)


@rutas.post("/espacios/{eid}/apagar")
def apagar_espacio(eid: int, request: Request):
    s = request.app.state
    with s.base.escribir() as con:
        espacios.apagar(con, eid, "panel")
        return _espacio(s, con, eid)


@rutas.post("/espacios/{eid}/ya")
def empezar_ya(eid: int, request: Request):
    s = request.app.state
    with s.base.escribir() as con:
        espacios.sin_descanso(con, eid)
        return _espacio(s, con, eid)


@rutas.post("/espacios/{eid}/mensajes", status_code=201)
def escribir_mensaje(eid: int, datos: Mensaje, request: Request):
    with request.app.state.base.escribir() as con:
        espacios.escribir(con, eid, datos.texto)
        return espacios.conversacion(con, eid)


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


@rutas.post("/avisos/{id_}/idioma")
def idioma_de_avisos(id_: int, datos: Idioma, request: Request):
    with request.app.state.base.escribir() as con:
        avisos.poner_idioma(con, id_, datos.idioma)
        return {"ok": True}


@rutas.post("/avisos/{id_}/probar")
def probar_aviso(id_: int, request: Request):
    s = request.app.state
    if not avisos.mandar(s.base, s.cfg, [avisos._aviso("prueba")], id_):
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
