"""Varias corridas a la vez y el modo A fondo."""
import pytest

from app import negocio as n
from app.db import guardar_ajuste

from .conftest import CLAVE, TOPES, uso
from .test_espacios import IDEA, completa, descansar, encendido, fin, sigue, ver

AUTO = {**TOPES, "automatico_permitido": True, "max_paralelo": 3}
FONDO = {**AUTO, "a_fondo": {"reserva_semanal": 3, "tope_cinco_horas": 97}}


@pytest.fixture
def m(abrir):
    m = abrir().entrar()
    m.late = lambda corrida=None, tarea=None, **k: m.latido(corrida, tarea, **{"topes": FONDO, **k})
    m.late()
    return m


def ronda(m, carril=0, **k):
    c = m.late(carril=carril, **k)["corrida"]
    return c and c["id"]


def test_dos_espacios_a_la_vez(m):
    a, b = encendido(m), encendido(m, nombre="B")
    x, y = ronda(m), ronda(m, 1)
    assert [m.panel("GET", f"/corridas/{c}")["espacio_id"] for c in (x, y)] == [a, b]
    assert ronda(m, 2) is None                      # no hay un tercero
    tx, ty = sigue(m, x), sigue(m, y)
    assert tx and ty and sigue(m, x) is None        # dentro de una ronda siguen de una en una
    assert not m.late(x, tx["id"])["parar"] and not m.late(y, ty["id"], carril=1)["parar"]
    r = m.panel("GET", "/resumen")
    assert r["carriles"] == 3 and len(r["tambien"]) == 1
    fin(m, ty, entrega={"encargos": [{"agente": "mensajes", "encargo": "b"}]})
    assert sigue(m, y)["agente"] == "mensajes"


def test_un_solo_carril_no_cambia_nada(m):
    encendido(m), encendido(m, nombre="B")
    x = ronda(m)
    assert ronda(m) == x and "va antes" in ver(m, 2)["situacion"]


def test_la_aprobada_a_mano_usa_el_carril_libre(m):
    encendido(m)
    x = ronda(m)
    cid = m.corrida_aprobada()
    assert ronda(m) == x and ronda(m, 1) == cid


def test_si_un_carril_se_cae_otro_termina_su_corrida(m):
    encendido(m)
    x = ronda(m, 1)
    t = sigue(m, x)
    assert ronda(m, 2) is None
    with m.base.escribir() as con:
        guardar_ajuste(con, "carriles", {"1": {"recibido": n.ahora() - 100}})
        con.execute("UPDATE tareas SET iniciada=iniciada-1000 WHERE id=?", (t["id"],))
    assert ronda(m) == x
    assert sigue(m, x)["id"] == t["id"]


def test_lo_gastado_se_reparte_entre_las_que_corrian(m):
    encendido(m), encendido(m, nombre="B")
    x, y = ronda(m), ronda(m, 1)
    a, _ = sigue(m, x), sigue(m, y)
    fin(m, a, entrega={"encargos": []}, uso_antes=uso(10), uso_despues=uso(14))
    with m.base.leer() as con:
        assert con.execute("SELECT consumo_semanal FROM tareas WHERE id=?", (a["id"],)).fetchone()[0] == 2


def a_fondo(m, horas=2, espera=200, clave=CLAVE):
    return m.panel("POST", "/a-fondo", espera, horas=horas, clave=clave)


def test_a_fondo_pasa_la_reserva_sin_descanso_y_se_quita(m):
    eid = encendido(m, limites={"rondas_dia": 1, "pausa_minutos": 240})
    lleno = {"uso": uso(80, 85)}
    assert ronda(m, **lleno) is None
    a_fondo(m)
    x = ronda(m, **lleno)
    c = m.late(x, **lleno)
    assert c["a_fondo"] and c["corrida"]["config"]["topes"]["reserva_semanal"] == 3
    completa(m, x, ("mensajes", "a"), hallazgos=[IDEA])
    assert ronda(m, **lleno) not in (None, x)       # ni la ronda del día ni el descanso lo frenan
    a_fondo(m, 0, clave=None)
    assert "a_fondo" not in m.late(**lleno)
    assert "reserva" in n_motivo(m, lleno)
    assert ver(m, eid)["estado"] == "encendido"


def n_motivo(m, lleno):
    m.late(**lleno)
    with m.base.leer() as con:
        return n.motivo_para_no_iniciar(con, m.app.state.cfg, {})


def test_a_fondo_lo_pone_la_persona_si_el_equipo_lo_permite(m):
    a_fondo(m, espera=403, clave="mala")
    m.latido(topes=AUTO)
    a_fondo(m, espera=409)
    m.late()
    a_fondo(m)
    m.latido(topes=AUTO)                            # lo quitaron del archivo: deja de valer
    with m.base.leer() as con:
        assert n.a_fondo(con) is None


def test_a_fondo_termina_con_la_semana_y_con_el_stop(m):
    r = a_fondo(m, 168)
    assert r["a_fondo"]["hasta"] <= r["uso"]["semanal"]["reinicia"]
    m.panel("POST", "/stop", motivo="")
    assert m.panel("GET", "/resumen")["a_fondo"] is None


def test_a_fondo_despierta_a_los_que_descansaban(m):
    eid = encendido(m)
    for _ in range(2):
        completa(m, ronda(m), hallazgos=[])
        descansar(m, eid)
    assert ver(m, eid)["estado"] == "pausa"
    a_fondo(m)
    assert ver(m, eid)["estado"] == "encendido" and ronda(m)
