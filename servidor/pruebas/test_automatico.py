"""Modo Automático: qué aprueba solo, qué sigue pidiendo a la persona y cómo se apaga."""
import json

import pytest

from app import avisos
from app.db import Base, guardar_ajuste

from .conftest import CLAVE, TOPES, uso
from .test_avisos import SUB

AUTO = {**TOPES, "automatico_permitido": True}


@pytest.fixture
def m(abrir):
    m = abrir().entrar()
    m.late = lambda corrida=None, tarea=None, **k: m.latido(corrida, tarea, **{"topes": AUTO, **k})
    m.late()
    return m


def modo(m, a="automatico", espera=200, clave=CLAVE, **mas):
    return m.panel("POST", "/configuracion", espera, tipo="modo", cambio={"modo": a, **mas}, clave=clave)


def proponer(m, objetivo="Algo"):
    mal, r = m.admin("proponer_corrida", objetivo=objetivo, perfil="codigo")
    assert not mal, r
    return r


def ver(m, cid):
    return m.panel("GET", f"/corridas/{cid}")


def test_encenderlo_pide_contrasena_y_topes(m):
    m.latido()
    modo(m, espera=403)
    m.late()
    modo(m, espera=403, clave=None)
    modo(m, espera=403, clave="otra-clave-mala")
    assert m.panel("GET", "/resumen")["modo"] == "manual"
    modo(m)
    assert m.panel("GET", "/resumen")["modo"] == "automatico"
    modo(m, "manual", clave=None)       # apagarlo es un toque


def test_lo_propuesto_se_aprueba_solo_y_queda_en_la_bitacora(m):
    modo(m)
    r = proponer(m)
    assert r["estado"] == "aprobada" and "sola" in r["siguiente_paso"]
    c = ver(m, r["corrida_id"])
    assert c["config"]["modo"] == "automatico"       # el vigilante vuelve a exigir automatico_permitido
    assert [(e["actor"], e["texto"]) for e in c["eventos"] if e["tipo"] == "corrida_aprobada"] == [("sistema", "automática")]
    otra = proponer(m, "Otra")["corrida_id"]
    assert ver(m, otra)["en_fila"] and m.late()["corrida"]["id"] == r["corrida_id"]
    m.terminar(r["corrida_id"])
    assert m.late()["corrida"]["id"] == otra
    # lo que la persona pide en el panel también; un borrador no
    assert m.panel("POST", "/corridas", 201, objetivo="Mía", perfil="codigo")["estado"] == "aprobada"
    assert m.panel("POST", f"/corridas/{r['corrida_id']}/repetir", 201)["estado"] == "aprobada"
    assert m.panel("POST", "/corridas", 201, objetivo="B", perfil="codigo", borrador=True)["estado"] == "borrador"


def test_pregunta_por_las_que_ya_esperan(m):
    vieja = proponer(m)["corrida_id"]
    modo(m)
    m.late()
    assert ver(m, vieja)["estado"] == "propuesta" and proponer(m, "Nueva")["estado"] == "aprobada"
    modo(m, "manual")
    modo(m, aprobar_pendientes=True)
    assert ver(m, vieja)["estado"] == "aprobada"


def test_por_mcp_no_se_enciende_ni_aprueba_pendientes(m):
    assert m.admin("previsualizar", tipo="modo", cambio={"modo": "automatico", "aprobar_pendientes": True})[0]
    vieja = proponer(m)["corrida_id"]
    _, p = m.admin("previsualizar", tipo="modo", cambio={"modo": "automatico"})
    assert m.admin("aplicar", codigo=p["codigo"])[1]["estado"] == "espera_panel"
    assert proponer(m, "X")["estado"] == "propuesta"
    x = m.panel("GET", "/resumen")["cambios"][0]
    m.panel("POST", f"/cambios/{x['id']}", aprobar=True, clave=CLAVE)
    assert proponer(m, "Y")["estado"] == "aprobada" and ver(m, vieja)["estado"] == "propuesta"


def test_apagarlo_regresa_lo_que_no_ha_empezado(m):
    modo(m)
    a, b = proponer(m)["corrida_id"], proponer(m, "B")["corrida_id"]
    m.late(a)
    assert m.vig("/tareas/siguiente", corrida_id=a)
    modo(m, "manual", clave=None)
    assert (ver(m, a)["estado"], ver(m, b)["estado"]) == ("corriendo", "propuesta")
    m.panel("POST", f"/corridas/{b}/aprobar")
    assert ver(m, b)["config"]["modo"] == "manual"


def test_si_los_topes_lo_quitan_no_aprueba_ni_entrega(m):
    modo(m)
    cid = proponer(m)["corrida_id"]
    m.latido(cid)
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None and "automatico_permitido" in ver(m, cid)["motivo"]
    assert proponer(m, "Otra")["estado"] == "propuesta"
    m.panel("POST", f"/corridas/{cid}/pausar")
    m.panel("POST", f"/corridas/{cid}/reanudar")    # la persona sí puede: ya es aprobación suya
    m.latido(cid)
    assert m.vig("/tareas/siguiente", corrida_id=cid)


@pytest.mark.parametrize("lectura", [uso(semanal=70), uso(cinco=79), uso(uso_extra=True), uso(confiable=False), None])
def test_respeta_los_mismos_topes(m, lectura):
    modo(m)
    cid = proponer(m)["corrida_id"]
    m.late(cid, uso=lectura)
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None
    m.late(cid)
    assert m.vig("/tareas/siguiente", corrida_id=cid)


def test_stop_y_lo_detenido_no_revive(m):
    modo(m)
    cid = proponer(m)["corrida_id"]
    m.panel("POST", "/stop")
    assert proponer(m, "Durante")["estado"] == "propuesta"
    m.panel("POST", "/stop/quitar", clave=CLAVE)
    m.late()
    assert ver(m, cid)["estado"] == "detenida" and ver(m, cid + 1)["estado"] == "aprobada"


def test_despues_de_un_bloqueo_espera_a_la_persona(m):
    modo(m)
    cid = proponer(m)["corrida_id"]
    with m.base.escribir() as con:
        con.execute("UPDATE corridas SET activada=1 WHERE id=?", (cid,))
    m.late(cid, estado="bloqueado", motivo="Dos fallas seguidas")
    assert ver(m, cid)["estado"] == "fallida" and proponer(m, "Otra")["estado"] == "propuesta"
    m.late(cid, estado="bloqueado")
    assert ver(m, cid + 1)["estado"] == "propuesta"
    m.panel("POST", f"/corridas/{cid + 1}/aprobar")
    m.late()
    assert proponer(m, "Tercera")["estado"] == "aprobada"


def test_no_aprueba_permisos_cambios_ni_espacios(m):
    modo(m)
    cid = proponer(m)["corrida_id"]
    m.late(cid)
    t = m.vig("/tareas/siguiente", corrida_id=cid)
    m.mcp("agente", t["token_agente"], "pedir_aprobacion", que_y_por_que="Permiso")
    _, p = m.admin("previsualizar", tipo="limites", cambio={"max_minutos": 90})
    m.admin("aplicar", codigo=p["codigo"])
    _, p = m.admin("previsualizar", tipo="espacio", cambio={"nombre": "E", "objetivo": "O", "coordinador": "directora", "equipo": ["mensajes"]})
    m.admin("aplicar", codigo=p["codigo"])
    m.late(cid, t["id"])
    r = m.panel("GET", "/resumen")
    assert (len(r["pedidos"]), len(r["cambios"]), r["espacios"][0]["estado"]) == (1, 1, "apagado")


def test_avisos(m, monkeypatch):
    salidas = []
    monkeypatch.setattr(avisos, "_enviar", lambda l, c, d, a: salidas.append(a["titulo"]) or 201)
    m.panel("POST", "/avisos", 201, **SUB)
    m.panel("POST", "/avisos/manana", activo=False)
    revisar = lambda: avisos.revisar(m.base, m.app.state.cfg)
    revisar()
    cid = proponer(m)["corrida_id"]
    revisar()
    assert salidas == [f"Corrida {cid} por aprobar"]
    salidas.clear()
    modo(m)
    otra = proponer(m, "Sola")["corrida_id"]
    revisar()
    assert salidas == []
    m.terminar(otra)
    revisar()
    assert salidas == [f"Terminó la corrida {otra}", "Te sobra uso esta semana"]


def test_el_modo_guardado_antes_no_cobra_vida_al_actualizar(tmp_path):
    """En la versión anterior «automatico» solo quedaba guardado."""
    with Base(str(tmp_path)).escribir() as con:
        guardar_ajuste(con, "modo", "automatico")
    with Base(str(tmp_path)).leer() as con:
        assert json.loads(con.execute("SELECT valor FROM ajustes WHERE clave='modo'").fetchone()[0]) == "manual"
