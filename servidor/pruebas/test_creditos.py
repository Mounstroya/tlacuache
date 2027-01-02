"""Créditos de la API: una segunda fuente de pago para cuando el plan llega a su tope."""
import pytest

from app import negocio as n

from .conftest import CLAVE, TOPES, uso

PERMISO = {**TOPES, "creditos": {"usd_tarea": 1, "usd_dia": 5, "usd_total": 50}}
LISTO = {"listo": True, "motivo": None, "hoy": 0.5, "total": 3}
LLENO = uso(75, 79)


@pytest.fixture
def m(abrir):
    m = abrir().entrar()
    m.latido(topes=PERMISO, creditos=LISTO)
    return m


def poner(m, encender=True, espera=200, clave=CLAVE):
    return m.panel("POST", "/creditos", espera, encender=encender, clave=clave)


def motivo(m, **k):
    m.latido(**{"topes": PERMISO, "creditos": LISTO, "uso": LLENO, **k})
    with m.base.leer() as con:
        return n.motivo_para_no_iniciar(con, m.app.state.cfg, {})


def test_apagados_de_inicio_y_los_enciende_la_persona(m):
    assert "reserva" in motivo(m) and "creditos" not in m.latido()
    poner(m, espera=403, clave="mala")
    m.latido(topes=PERMISO, creditos=LISTO)
    r = poner(m)["creditos"]
    assert r["encendidos"] and r["equipos"][0]["topes"]["usd_dia"] == 5 and r["equipos"][0]["hoy"] == 0.5
    assert m.latido(topes=PERMISO, creditos=LISTO)["creditos"] is True
    assert motivo(m) is None
    poner(m, False, clave=None)
    assert "reserva" in motivo(m)


def test_sin_permiso_del_equipo_no_se_encienden(m):
    m.latido()
    poner(m, espera=409)
    assert m.panel("GET", "/resumen")["creditos"] == {"encendidos": False, "equipos": []}


def test_solo_quitan_el_tope_del_plan(m):
    poner(m)
    assert "reserva" in motivo(m, creditos={**LISTO, "listo": False, "motivo": "Se llegó al tope de créditos de la API de hoy"})
    assert "reserva" in motivo(m, creditos=None) and "reserva" in motivo(m, topes=TOPES)
    assert "confiable" in motivo(m, uso=uso(75, 79, confiable=False))
    assert "uso extra" in motivo(m, uso=uso(75, 79, uso_extra=True))


def test_una_tarea_sale_con_el_plan_en_su_tope(m):
    cid = m.corrida_aprobada()
    m.latido(topes=PERMISO, creditos=LISTO, uso=LLENO)
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None
    poner(m)
    m.latido(topes=PERMISO, creditos=LISTO, uso=LLENO)
    assert m.vig("/tareas/siguiente", corrida_id=cid)


BUENA = "sk-ant-api03-" + "x" * 40 + "WXYZ"


def mandar(m, llave=BUENA, espera=200, clave=CLAVE, equipo=0):
    return m.panel("POST", "/creditos/llave", espera, equipo=equipo, llave=llave, clave=clave)


def test_la_llave_pasa_al_equipo_y_el_panel_no_la_guarda(m, caplog):
    mandar(m, espera=403, clave="mala")
    for mala in ("hola", "sk-ant-admin01-" + "x" * 40, BUENA + " x"):
        mandar(m, mala, espera=409)
    mandar(m, equipo=9, espera=409)
    assert "llave_api" not in m.latido(topes=PERMISO, creditos=LISTO)
    mandar(m, f" {BUENA}\n")
    assert m.latido(topes=PERMISO, creditos=LISTO)["llave_api"] == BUENA
    assert m.latido(topes=PERMISO, creditos=LISTO)["llave_api"] == BUENA       # la respuesta pudo perderse
    assert "llave_api" not in m.latido(topes=PERMISO, creditos={**LISTO, "llave": "WXYZ"})
    assert "llave_api" not in m.latido(topes=PERMISO, creditos=LISTO) and not m.app.state.llaves
    r = m.panel("GET", "/resumen")
    assert BUENA not in str(r) and BUENA not in caplog.text
    with m.base.leer() as con:
        assert BUENA not in "\n".join(con.iterdump())
    m.latido(topes=PERMISO, creditos={**LISTO, "llave": "WXYZ"})
    assert m.panel("GET", "/resumen")["creditos"]["equipos"][0]["llave"] == "WXYZ"


def test_la_llave_que_nadie_recoge_se_olvida(m, monkeypatch):
    from app import llaves
    monkeypatch.setattr(llaves, "VIGENCIA", -1)
    mandar(m)
    assert "llave_api" not in m.latido(topes=PERMISO, creditos=LISTO) and not m.app.state.llaves
