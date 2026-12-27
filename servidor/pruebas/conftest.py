import time
import uuid

import pytest
from starlette.testclient import TestClient

from app.config import Config
from app.main import crear_app
from app.seguridad import crear_hash

CLAVE = "clave-de-prueba-123"
HASH = crear_hash(CLAVE, n=2 ** 10)  # costo bajo solo en pruebas
VIG, ADM = "v" * 40, "a" * 40
TOPES = {"reserva_semanal": 30, "tope_cinco_horas": 80, "max_turnos": 60, "max_minutos": 45, "max_paralelo": 1,
         "automatico_permitido": False, "lectura_max_segundos": 300}


def uso(semanal=10, cinco=5, **mas):
    t = time.time()
    return {"leido_en": t, "plan": "demo", "fuente": "prueba", "confiable": True, "uso_extra": False,
            "cinco_horas": {"usado": cinco, "reinicia": t + 3600}, "semanal": {"usado": semanal, "reinicia": t + 86400}, **mas}


class Mundo:
    """Un cliente de cada tipo contra la misma aplicación."""

    def __init__(self, cliente, app):
        self.c, self.app, self.base, self.csrf = cliente, app, app.state.base, ""

    def entrar(self):
        r = self.c.post("/api/panel/entrar", json={"clave": CLAVE})
        assert r.status_code == 200, r.text
        self.csrf = r.json()["csrf"]
        return self

    def panel(self, metodo, ruta, espera=200, **cuerpo):
        r = self.c.request(metodo, "/api/panel" + ruta, headers={"X-CSRF": self.csrf},
                           **({"json": cuerpo} if metodo != "GET" else {}))
        assert r.status_code == espera, r.text
        return r.json()

    def vig(self, ruta, espera=200, **cuerpo):
        if ruta.endswith("/evento"):
            cuerpo.setdefault("evento_id", str(uuid.uuid4()))
        r = self.c.post("/api/vigilante" + ruta, headers={"Authorization": f"Bearer {VIG}"}, json=cuerpo)
        assert r.status_code == espera, r.text
        return r.json()

    def latido(self, corrida=None, tarea=None, **mas):
        return self.vig("/latido", **{"uso": uso(), "corrida_id": corrida, "tarea_id": tarea, "estado": "libre",
                                      "topes": TOPES, **mas})

    def mcp_crudo(self, ruta, token, metodo, params=None):
        return self.c.post(ruta, headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream",
                                          "MCP-Protocol-Version": "2025-06-18"},
                           json={"jsonrpc": "2.0", "id": 1, "method": metodo, "params": params or {}})

    def mcp(self, quien, token, herramienta, **args):
        r = self.mcp_crudo(f"/mcp/{quien}", token, "tools/call", {"name": herramienta, "arguments": args})
        assert r.status_code == 200, r.text
        d = r.json()
        if "error" in d:
            return True, d["error"]["message"]
        d = d["result"]
        return bool(d.get("isError")), d.get("structuredContent") or d["content"][0]["text"]

    def admin(self, herramienta, **args):
        return self.mcp("admin", ADM, herramienta, **args)

    def corrida_aprobada(self, **mas):
        c = self.panel("POST", "/corridas", 201, objetivo="Probar", perfil="codigo", **mas)
        self.panel("POST", f"/corridas/{c['id']}/aprobar", clave=CLAVE)
        return c["id"]

    def terminar(self, cid):
        """Cierra bien lo que le falte a una corrida."""
        while t := self.vig("/tareas/siguiente", corrida_id=cid):
            self.vig(f"/tareas/{t['id']}/evento", tipo="fin")

    def tarea_en_marcha(self, **mas):
        self.latido()
        cid = self.corrida_aprobada(**mas)
        t = self.vig("/tareas/siguiente", corrida_id=cid)
        assert t
        return cid, t


def config(ruta, **mas):
    return Config(**{"ruta_datos": str(ruta), "token_vigilante": VIG, "token_admin": ADM, "clave_hash": HASH,
                     "hosts": ("testserver",), **mas})


@pytest.fixture
def abrir(tmp_path):
    """Permite cerrar y volver a abrir el servidor sobre los mismos datos."""
    abiertos = []

    def _abrir(**mas):
        app = crear_app(config(tmp_path, **mas))
        cliente = TestClient(app)
        cliente.__enter__()
        abiertos.append(cliente)
        return Mundo(cliente, app)

    yield _abrir
    for c in abiertos:
        c.__exit__(None, None, None)


@pytest.fixture
def m(abrir):
    return abrir().entrar()
