"""Arma la aplicación: cabeceras de seguridad, validación de Host, API, MCP y panel compilado."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from . import avisos, integrador_api, mcps, panel_api, relevos, textos, vigilante_api
from .config import Config, desde_entorno
from .db import Base
from .negocio import ErrorNegocio
from .seguridad import cerrar_sesiones_si_cambio_la_clave

MAX_CUERPO = 2 * 1024 * 1024
PANEL = "/api/panel/"
CABECERAS = [
    (b"content-security-policy", b"default-src 'none'; script-src 'self'; style-src 'self'; "
     b"img-src 'self' data:; font-src 'self'; connect-src 'self'; manifest-src 'self'; form-action 'self'; "
     b"base-uri 'none'; frame-ancestors 'none'"),
    (b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"), (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
]


class Borde:
    """Primera capa: Host permitido, tamaño del cuerpo, cabeceras y reparto a los MCP."""

    def __init__(self, app, hosts, mcp):
        self.app, self.hosts, self.mcp = app, set(hosts), mcp

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cab = {k.lower(): v for k, v in scope["headers"]}
        ruta = scope["path"]

        async def enviar(m):
            if m["type"] == "http.response.start":
                extra = list(CABECERAS)
                if not ruta.startswith("/assets/"):
                    extra.append((b"cache-control", b"no-store"))
                m = {**m, "headers": [*m.get("headers", []), *extra]}
            await send(m)

        host = cab.get(b"host", b"").decode("latin-1").lower()
        nombre = host.rsplit(":", 1)[0] if not host.endswith("]") else host
        if nombre not in self.hosts:
            return await JSONResponse(_error(ruta, "Host no permitido. Agrégalo a HOSTS_PERMITIDOS."), 400)(scope, receive, enviar)
        if scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            largo = cab.get(b"content-length", b"")
            if b"transfer-encoding" in cab or (largo and (not largo.isdigit() or int(largo) > (
                    relevos.MAX_REPO if scope["method"] == "PUT" and relevos.SUBIDA.fullmatch(ruta) else MAX_CUERPO))):
                return await JSONResponse(_error(ruta, "La petición es demasiado grande."), 413)(scope, receive, enviar)
        await self.mcp.get(ruta, self.app)(scope, receive, enviar)


def _error(ruta, detalle, **mas):
    """Los del panel llevan además `mensaje`, para mostrarlos en su idioma. Los del vigilante y el integrador no cambian."""
    return textos.error(detalle, mas.get("clave")) if ruta.startswith(PANEL) else {"detail": detalle, **mas}


def _archivo(ruta):
    return lambda: FileResponse(ruta)


def crear_app(cfg: Config | None = None):
    cfg = cfg or desde_entorno()
    base = Base(cfg.ruta_datos)
    cerrar_sesiones_si_cambio_la_clave(base, cfg)
    app_admin, puerta_admin = mcps.crear_admin(base, cfg)
    app_agente, puerta_agente = mcps.crear_agente(base, cfg)

    @asynccontextmanager
    async def vida(_):
        async with AsyncExitStack() as pila:
            for a in (app_admin, app_agente):
                await pila.enter_async_context(a.router.lifespan_context(a))
            tarea = asyncio.create_task(avisos.vigilar(base, cfg))
            yield
            tarea.cancel()
            with suppress(asyncio.CancelledError):
                await tarea

    app = FastAPI(title="Tlacuache", lifespan=vida, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cfg, app.state.base, app.state.llaves = cfg, base, {}

    @app.exception_handler(ErrorNegocio)
    async def negocio(p: Request, e: ErrorNegocio):
        return JSONResponse(_error(p.url.path, e.mensaje, clave=e.clave), e.codigo)

    @app.exception_handler(HTTPException)
    async def http(p: Request, e: HTTPException):
        return JSONResponse(_error(p.url.path, e.detail), e.status_code, e.headers) if p.url.path.startswith(PANEL) \
            else await http_exception_handler(p, e)

    @app.exception_handler(RequestValidationError)
    async def validacion(p: Request, e: RequestValidationError):
        # Sin devolver los valores recibidos: podrían incluir una contraseña.
        campos = ", ".join(sorted({".".join(map(str, x["loc"][1:])) or "el contenido" for x in e.errors()[:5]}))
        return JSONResponse(_error(p.url.path, f"Hay datos que faltan o no son válidos: {campos}."), 422)

    @app.exception_handler(OverflowError)
    async def desborde(p: Request, e: OverflowError):
        return JSONResponse(_error(p.url.path, "Un número está fuera de rango."), 422)

    @app.get("/salud")
    def salud():
        with base.leer() as con:
            con.execute("SELECT 1 FROM ajustes LIMIT 1").fetchone()
        return {"ok": True}

    app.include_router(vigilante_api.rutas)
    app.include_router(integrador_api.rutas)
    app.include_router(panel_api.abiertas)
    app.include_router(panel_api.rutas)

    panel = Path(cfg.ruta_panel)
    if (panel / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=panel / "assets"))

        @app.get("/")
        def inicio():
            return FileResponse(panel / "index.html")

        for nombre in ("logo.png", "cabeza.png", "favicon.png", "icono-192.png", "icono-512.png", "icono-lleno.png", "insignia.png"):
            app.add_api_route(f"/{nombre}", _archivo(panel / nombre), methods=["GET"])

        @app.get("/sw.js")
        def avisos_en_segundo_plano():
            return FileResponse(panel / "sw.js", media_type="text/javascript")

        @app.get("/manifiesto.json")
        def manifiesto():
            return FileResponse(panel / "manifiesto.json", media_type="application/manifest+json")

    borde = Borde(app, cfg.hosts, {"/mcp/admin": puerta_admin, "/mcp/agente": puerta_agente})
    borde.state = app.state
    return borde
