"""Otras computadoras: su token, sus carriles y los archivos que pasan por el panel."""
import hashlib
import uuid

import pytest

from app import negocio as n
from app.db import ajuste, guardar_ajuste

from .conftest import CLAVE, TOPES, uso
from .test_carriles import FONDO
from .test_espacios import encendido, ver

ACEPTA = {"modelos": ["haiku", "sonnet", "opus"], "herramientas": ["Read", "Glob", "Grep", "Edit", "Write", "Bash", "WebSearch", "WebFetch"], "repos": [], "espacios": True}


class Relevo:
    def __init__(self, m, nombre="Casa", **acepta):
        r = m.panel("POST", "/equipos", nombre=nombre, clave=CLAVE)
        self.m, self.id, self.token, self.acepta = m, r["id"], r["token"], {**ACEPTA, "recibe_repos": True, **acepta}

    def pide(self, metodo, ruta, espera=200, **k):
        r = self.m.c.request(metodo, "/api/vigilante" + ruta, headers={"Authorization": f"Bearer {self.token}", **k.pop("cab", {})}, **k)
        assert r.status_code == espera, r.text
        return r

    def late(self, corrida=None, tarea=None, **k):
        return self.pide("POST", "/latido", json={"uso": uso(), "corrida_id": corrida, "tarea_id": tarea, "estado": "libre", "topes": FONDO, "acepta": self.acepta, **k}).json()

    def sigue(self, cid):
        return self.pide("POST", "/tareas/siguiente", json={"corrida_id": cid}).json()

    def evento(self, tid, tipo, espera=200, **k):
        return self.pide("POST", f"/tareas/{tid}/evento", espera, json={"evento_id": str(uuid.uuid4()), "tipo": tipo, **k})

    def sube(self, ruta, dato=b"hola", espera=200, **cab):
        return self.pide("PUT", ruta, espera, content=dato, cab={"X-SHA256": hashlib.sha256(dato).hexdigest(), **cab})


class Principal(Relevo):
    def __init__(self, m):
        self.m, self.id, self.token, self.acepta = m, 0, "v" * 40, {**ACEPTA, "repos": ["tienda", "privado"], "compartidos": ["tienda"]}


@pytest.fixture
def m(abrir):
    m = abrir().entrar()
    m.p = Principal(m)
    m.p.late()
    return m


def con_repo(m, nombre="tienda"):
    m.panel("POST", "/configuracion", tipo="repo", cambio={"nombre": nombre}, clave=CLAVE)
    cid = m.panel("POST", "/corridas", 201, objetivo="Arreglar", perfil="codigo", agentes=[{"agente": "programador", "porcentaje": 100, "encargo": "a", "repo": nombre}])["id"]
    m.panel("POST", f"/corridas/{cid}/aprobar", clave=CLAVE)
    return cid


def caido(m, *carriles):
    """Pasa el tiempo sin que esos carriles laten."""
    with m.base.escribir() as con:
        if 0 in carriles:
            guardar_ajuste(con, "vigilante", {**ajuste(con, "vigilante"), "recibido": n.ahora() - 100})
        c = ajuste(con, "carriles") or {}
        guardar_ajuste(con, "carriles", {k: {**v, "recibido": n.ahora() - 100} if int(k) in carriles else v for k, v in c.items()})
        con.execute("UPDATE tareas SET iniciada=iniciada-1000 WHERE estado='corriendo'")


def test_agregar_pide_contrasena_y_el_token_se_ve_una_vez(m):
    m.panel("POST", "/equipos", 403, nombre="Casa", clave="otra-clave-mala")
    r = Relevo(m)
    assert len(r.token) >= 40 and r.token not in str(m.panel("GET", "/equipos"))
    with m.base.leer() as con:
        assert r.token not in "".join(map(str, con.execute("SELECT token_hash FROM equipos").fetchone()))
    m.panel("POST", "/equipos", 409, nombre="casa", clave=CLAVE)
    m.panel("POST", "/equipos", 409, nombre="Principal", clave=CLAVE)
    r.late()
    x = m.panel("GET", "/equipos")
    assert [(e["nombre"], e["conectado"], e["carriles"]) for e in x] == [("Principal", True, 1), ("Casa", True, 1)]


def test_sin_relevos_no_cambia_el_latido(m):
    assert "relevos" not in m.p.late()
    Relevo(m)
    assert m.p.late()["relevos"] == {"repos": {}, "subir": [], "traer": []}


def test_se_sabe_que_le_falta_a_un_relevo(m):
    r = Relevo(m)
    r.late()
    pedidos = lambda: r.pide("GET", "/config").json()["comandos_pedidos"]
    assert pedidos() is None and [x["faltan"] for x in m.panel("GET", "/equipos")] == [[], []]     # vigilantes anteriores
    m.p.acepta["comandos"] = ["npm test *", "git status *"]
    m.p.late()
    assert pedidos() == ["npm test *", "git status *"]
    r.acepta["faltan"] = ["el programa npm"]
    r.late()
    assert [x["faltan"] for x in m.panel("GET", "/equipos")] == [[], ["el programa npm"]]
    assert pedidos() == ["npm test *", "git status *"]        # lo que diga un relevo no cambia lo que se pide
    r.acepta["faltan"] = []
    r.late()
    assert m.panel("GET", "/equipos")[1]["faltan"] == []
    del m.p.acepta["comandos"]      # dejó de compartir
    m.p.late()
    assert pedidos() is None


def test_un_aviso_raro_no_detiene_el_latido_ni_cambia_el_reparto(m):
    r = Relevo(m, faltan=["bien", "mal\x1b[2J", "", "x" * 201, 5] + ["otro"] * 80, comandos=["no soy el principal"])
    cid = con_repo(m)
    caido(m, 0)
    assert r.late()["corrida"]["id"] == cid
    assert m.panel("GET", "/equipos")[1]["faltan"] == ["bien"] + ["otro"] * 49
    assert r.pide("GET", "/config").json()["comandos_pedidos"] is None
    r.acepta["faltan"] = "no es una lista"
    r.late(cid)
    assert m.panel("GET", "/equipos")[1]["faltan"] == []


def test_cada_equipo_lleva_su_espacio_y_no_chocan(m):
    encendido(m), encendido(m, nombre="B")
    r = Relevo(m)
    x, y = m.p.late(topes=FONDO)["corrida"]["id"], r.late()["corrida"]["id"]
    assert x != y and r.late(carril=1)["corrida"] is None
    tx, ty = m.p.sigue(x), r.sigue(y)
    assert tx and ty and r.sigue(x) is None and m.p.sigue(y) is None
    r.evento(tx["id"], "avance", 409)
    m.p.evento(ty["id"], "fin", 409)
    r.evento(ty["id"], "inicio", sesion_id="s")
    assert m.panel("GET", "/equipos")[1]["trabaja_en"] == [ty["titulo"]]
    assert "Casa" in [t["equipo"] for t in m.panel("GET", "/resumen")["tambien"]] or m.panel("GET", "/resumen")["corrida"]["id"] == y


def test_su_uso_y_sus_topes_son_los_suyos(m):
    encendido(m)
    r = Relevo(m)
    assert r.late(uso=uso(75))["corrida"] is None       # llegó a su reserva
    assert m.panel("GET", "/resumen")["uso"]["semanal"]["usado"] == 10
    assert r.late(topes=TOPES)["corrida"] is None       # sus topes no permiten trabajar sin aprobación
    m.p.late(uso=uso(75), topes=FONDO)
    assert r.late()["corrida"]                          # el principal está lleno, pero él no


def test_el_principal_lleno_no_acapara(m):
    r = Relevo(m)
    r.late()
    cid = m.corrida_aprobada()
    assert m.p.late(uso=uso(75))["corrida"] is None
    assert r.late()["corrida"]["id"] == cid
    m.panel("POST", f"/equipos/{r.id}/quitar")
    assert m.p.late(uso=uso(75))["corrida"]["id"] == cid        # nadie más puede: la toma y explica por qué espera


def test_el_que_llega_a_su_tope_suelta_lo_que_no_ha_empezado(m):
    r = Relevo(m)
    cid = m.corrida_aprobada()
    assert m.p.late()["corrida"]["id"] == cid
    r.late()
    assert m.p.late(uso=uso(75))["corrida"] is None
    assert r.late()["corrida"]["id"] == cid


def test_si_se_apaga_otro_sigue_su_corrida_y_al_volver_no_estorba(m):
    encendido(m)
    r = Relevo(m)
    m.p.late(uso=uso(75), topes=FONDO)
    x = r.late()["corrida"]["id"]
    t = r.sigue(x)
    caido(m, 16)
    assert m.p.late(topes=FONDO)["corrida"]["id"] == x
    t2 = m.p.sigue(x)
    assert t2["id"] == t["id"]
    d = r.late(x, t["id"])
    assert d["parar"] and d["corrida"] is None
    r.evento(t["id"], "fin", 409, resultado="tarde")
    assert r.sigue(x) is None
    m.p.evento(t["id"], "inicio", sesion_id="s")


def test_si_se_apaga_el_principal_sigue_el_relevo(m):
    encendido(m)
    r = Relevo(m)
    x = m.p.late(topes=FONDO)["corrida"]["id"]
    m.p.sigue(x)
    caido(m, 0)
    assert r.late()["corrida"]["id"] == x and r.sigue(x)


def test_quitarlo_cierra_su_puerta_y_devuelve_lo_que_llevaba(m):
    encendido(m)
    r = Relevo(m)
    x = r.late()["corrida"]["id"]
    r.sigue(x)
    m.panel("POST", f"/equipos/{r.id}/quitar")
    r.pide("POST", "/latido", 401, json={})
    assert m.p.late(topes=FONDO)["corrida"]["id"] == x and m.p.sigue(x)
    assert len(m.panel("GET", "/equipos")) == 1


def test_no_toma_repos_que_no_se_comparten(m):
    r = Relevo(m)
    cid = con_repo(m, "privado")
    caido(m, 0)
    assert r.late()["corrida"] is None
    encendido(m)
    assert r.late()["corrida"]["id"] != cid             # lo que no puede tomar no lo detiene


def test_sin_recibir_repos_no_le_tocan(m):
    r = Relevo(m, recibe_repos=False)
    con_repo(m)
    caido(m, 0)
    assert r.late()["corrida"] is None


def test_repo_y_rama_viajan_por_el_panel(m):
    r = Relevo(m)
    cid = con_repo(m)
    r.sube("/repos/tienda", espera=403, **{"X-Commit": "a" * 40})
    r.pide("GET", "/repos/tienda", 403)
    caido(m, 0)
    assert r.late()["corrida"]["id"] == cid
    t = r.sigue(cid)
    assert t["repo"] == "tienda" and r.pide("GET", "/repos/tienda", 202).json() == {"espera": True}
    m.p.sube("/repos/privado", espera=404, **{"X-Commit": "a" * 40})
    m.p.sube("/repos/tienda", b"paquete", **{"X-Commit": "a" * 40})
    d = r.pide("GET", "/repos/tienda")
    assert d.content == b"paquete" and d.headers["x-commit"] == "a" * 40
    assert m.p.late()["relevos"]["repos"] == {"tienda": "a" * 40}
    r.sube(f"/tareas/{t['id']}/entrega", b"entrega")
    r.evento(t["id"], "fin", resultado="Listo", rama=f"agente/{t['id']}", archivos=["entrega.bundle"], commit_base="a" * 40)
    assert m.p.late()["relevos"]["traer"] == [t["id"]]
    d = m.p.pide("GET", f"/tareas/{t['id']}/entrega")
    assert d.content == b"entrega" and d.headers["x-repo"] == "tienda" and d.headers["x-base"] == "a" * 40
    r.pide("POST", f"/tareas/{t['id']}/entrega/traida", 403)
    m.p.pide("POST", f"/tareas/{t['id']}/entrega/traida")
    assert m.p.late()["relevos"]["traer"] == []


def test_las_entregas_solo_las_ve_quien_las_necesita(m):
    r, otro = Relevo(m), Relevo(m, "Oficina")
    cid = m.corrida_aprobada(agentes=[{"agente": "marketing", "porcentaje": 50, "encargo": "a"}, {"agente": "revisor", "porcentaje": 50, "encargo": "b"}])
    m.p.late()
    a = m.p.sigue(cid)
    m.p.evento(a["id"], "fin", resultado="Listo", archivos=["a.md"])
    otro.pide("GET", f"/tareas/{a['id']}/entrega", 403)
    caido(m, 0)
    assert r.late()["corrida"]["id"] == cid
    b = r.sigue(cid)
    assert b["entregas_previas"] == [a["id"]]
    assert r.pide("GET", f"/tareas/{a['id']}/entrega", 202).json() == {"espera": True}
    assert m.p.late()["relevos"]["subir"] == [a["id"]]
    r.sube(f"/tareas/{a['id']}/entrega", espera=409)
    m.p.sube(f"/tareas/{a['id']}/entrega", b"datos")
    assert m.p.late()["relevos"]["subir"] == []
    d = r.pide("GET", f"/tareas/{a['id']}/entrega")
    assert d.content == b"datos" and d.headers["x-corrida"] == str(cid)


def test_archivo_cortado_o_enorme_no_se_guarda(m, monkeypatch):
    con_repo(m)
    m.p.pide("PUT", "/repos/tienda", 422, content=b"x", cab={"X-SHA256": "0" * 64, "X-Commit": "a" * 40})
    m.p.pide("PUT", "/repos/tienda", 422, content=b"x", cab={"X-Commit": "a" * 40})
    monkeypatch.setattr("app.relevos.MAX_REPO", 3)
    m.p.sube("/repos/tienda", b"cuatro", 413, **{"X-Commit": "a" * 40})
    m.p.pide("POST", "/latido", 413, content=b"x" * (3 << 20))
    assert m.c.put("/api/vigilante/repos/tienda", content=b"x").status_code == 401
    from pathlib import Path
    assert not list(Path(m.app.state.cfg.ruta_datos, "relevos").rglob("*.*"))


def test_su_token_no_abre_nada_mas(m):
    r = Relevo(m)
    m.c.cookies.clear()
    cab = {"Authorization": f"Bearer {r.token}", "Accept": "application/json, text/event-stream"}
    for metodo, ruta in (("GET", "/api/panel/equipos"), ("POST", "/api/panel/equipos"), ("POST", "/mcp/admin"), ("POST", "/mcp/agente")):
        assert m.c.request(metodo, ruta, headers={**cab, "X-CSRF": m.csrf}, json={"nombre": "x", "clave": CLAVE}).status_code == 401, ruta
