import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app import avisos
from app.db import ajuste

from .conftest import uso


def _privada(b):
    return ec.derive_private_key(int.from_bytes(avisos.de_b64(b), "big"), ec.SECP256R1())


P256DH = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
SUB = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "p256dh": P256DH, "auth": AUTH, "nombre": "Android"}


@pytest.fixture
def m(abrir, monkeypatch):
    m = abrir().entrar()
    m.panel("POST", "/avisos/manana", activo=False)  # si no, de noche se guardan los avisos
    m.salidas, m.codigo = [], 201
    monkeypatch.setattr(avisos, "CADA", 3600)
    monkeypatch.setattr(avisos.time, "sleep", lambda _: None)

    def enviar(llave, contacto, disp, aviso):
        m.salidas.append((disp["id"], aviso))
        return m.codigo
    monkeypatch.setattr(avisos, "_enviar", enviar)
    m.revisar = lambda: avisos.revisar(m.base, m.app.state.cfg)
    m.titulos = lambda: [a["titulo"] for _, a in m.salidas]
    return m


def test_cifrado_igual_al_ejemplo_del_estandar():
    """RFC 8291, sección 5."""
    r = avisos.cifrar(b"When I grow up, I want to be a watermelon", P256DH, AUTH,
                      _privada("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), avisos.de_b64("DGv6ra1nlYgDCS1FRnbzlw"))
    assert avisos.b64(r) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6"
                             "PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_peticion_firmada(monkeypatch):
    visto = {}

    class R:
        status = 201
        def __enter__(self): return self
        def __exit__(self, *_): pass

    monkeypatch.setattr(avisos._red, "open", lambda p, timeout: visto.update(p=p) or R())
    llave = ec.generate_private_key(ec.SECP256R1())
    assert avisos._enviar(llave, "https://example.com", SUB, {"titulo": "x"}) == 201
    t = visto["p"].get_header("Authorization").split("t=")[1].split(",")[0]
    d = jwt.decode(t, llave.public_key(), ["ES256"], audience="https://fcm.googleapis.com")
    assert d["sub"] == "https://example.com" and d["exp"] <= time.time() + 24 * 3600
    assert b"titulo" not in visto["p"].data


def test_exige_sesion_y_csrf(abrir):
    m = abrir()
    assert m.c.get("/api/panel/avisos").status_code == 401
    m.entrar()
    assert m.c.post("/api/panel/avisos", json=SUB).status_code == 403


def test_alta_baja_y_llave_estable(m):
    a = m.panel("GET", "/avisos")
    assert len(avisos.de_b64(a["clave"])) == 65 and a["dispositivos"] == []
    i = m.panel("POST", "/avisos", 201, **SUB)["id"]
    assert m.panel("POST", "/avisos", 201, **SUB)["id"] == i
    b = m.panel("GET", "/avisos")
    assert b["clave"] == a["clave"] and len(b["dispositivos"]) == 1
    assert "abc" not in json.dumps(b) and AUTH not in json.dumps(b)
    m.panel("DELETE", f"/avisos/{i}")
    assert m.panel("GET", "/avisos")["dispositivos"] == []


@pytest.mark.parametrize("mal", [
    {"endpoint": "http://fcm.googleapis.com/x"}, {"endpoint": "https://127.0.0.1/x"}, {"endpoint": "https://fcm.googleapis.com.malo.mx/x"},
    {"endpoint": "https://yo@fcm.googleapis.com/x"}, {"endpoint": "https://fcm.googleapis.com:8443/x"}, {"p256dh": "AAAA"}, {"auth": "AA"}, {"p256dh": "ñ"}])
def test_rechaza_destinos_y_llaves_raras(m, mal):
    m.panel("POST", "/avisos", 422, **{**SUB, **mal})


def test_tope_de_dispositivos(m):
    for k in range(avisos.MAX_DISPOSITIVOS):
        m.panel("POST", "/avisos", 201, **{**SUB, "endpoint": SUB["endpoint"] + str(k)})
    m.panel("POST", "/avisos", 409, **SUB)


def test_no_avisa_lo_anterior_ni_dos_veces(m):
    m.latido()
    m.admin("proponer_corrida", objetivo="Vieja", perfil="codigo")
    m.panel("POST", "/avisos", 201, **SUB)
    m.revisar()
    assert m.salidas == []
    m.admin("proponer_corrida", objetivo="SECRETO del cliente", perfil="codigo")
    m.revisar(), m.revisar()
    assert m.titulos() == ["Corrida 2 por aprobar"]
    assert "SECRETO" not in json.dumps(m.salidas)


def test_lo_que_hace_la_persona_no_avisa(m):
    m.panel("POST", "/avisos", 201, **SUB)
    m.revisar()
    m.latido()
    c = m.corrida_aprobada()
    m.panel("POST", f"/corridas/{c}/pausar")
    m.panel("POST", "/stop")
    m.revisar()
    assert m.salidas == []


def test_termina_falla_y_pedido(m):
    m.panel("POST", "/avisos", 201, **SUB)
    m.revisar()
    cid, t = m.tarea_en_marcha()
    m.mcp("agente", t["token_agente"], "pedir_aprobacion", que_y_por_que="SECRETO")
    m.revisar()
    assert m.titulos() == ["Un agente necesita tu respuesta"] and "SECRETO" not in json.dumps(m.salidas)
    m.salidas.clear()
    m.vig("/latido", uso=uso(), corrida_id=cid, tarea_id=None, estado="bloqueado", motivo="SECRETO", topes={})
    with m.base.escribir() as con:
        con.execute("UPDATE corridas SET activada=1 WHERE id=?", (cid,))
    m.vig("/latido", uso=uso(), corrida_id=cid, tarea_id=None, estado="bloqueado", motivo="SECRETO", topes={})
    m.revisar()
    assert m.titulos() == [f"La corrida {cid} se detuvo"] and "SECRETO" not in json.dumps(m.salidas)


def test_vigilante_caido_avisa_una_vez(m):
    m.panel("POST", "/avisos", 201, **SUB)
    m.revisar()
    m.tarea_en_marcha()
    m.revisar()
    assert m.salidas == []
    with m.base.escribir() as con:
        v = ajuste(con, "vigilante")
        v["recibido"] -= 700
        avisos.guardar_ajuste(con, "vigilante", v)
        con.execute("UPDATE corridas SET activada=activada-700")
    m.revisar(), m.revisar()
    assert m.titulos() == ["El vigilante no responde"]


def test_sobrante_avisa_una_vez_por_semana(m, monkeypatch):
    m.panel("POST", "/avisos", 201, **SUB)
    fin = [time.time() + 3600]
    monkeypatch.setattr(avisos.n, "sobrante", lambda *_: {"reinicia": fin[0]})
    m.revisar()
    fin[0] += 2
    m.revisar()
    assert m.titulos() == ["Te sobra uso esta semana"]
    fin[0] += 7 * 86400
    m.revisar()
    assert len(m.salidas) == 2


def test_muchos_se_juntan(m):
    m.panel("POST", "/avisos", 201, **SUB)
    m.revisar()
    m.latido()
    for k in range(avisos.MAX_POR_VUELTA + 1):
        m.admin("proponer_corrida", objetivo=f"N{k}", perfil="codigo")
    m.revisar()
    assert m.titulos() == ["Hay novedades en Tlacuache"]


def test_dispositivo_muerto_y_fallas(m):
    i = m.panel("POST", "/avisos", 201, **SUB)["id"]
    m.codigo = 500
    m.panel("POST", f"/avisos/{i}/probar", 502)
    assert len(m.salidas) == 2 and m.panel("GET", "/avisos")["dispositivos"][0]["fallos"] == 1
    m.codigo = 410
    m.panel("POST", f"/avisos/{i}/probar", 502)
    assert m.panel("GET", "/avisos")["dispositivos"] == []
    m.codigo = 201
    i = m.panel("POST", "/avisos", 201, **SUB)["id"]
    m.panel("POST", f"/avisos/{i}/probar")
    assert m.panel("GET", "/avisos")["dispositivos"][0]["ultimo_ok"]


@pytest.mark.parametrize("host", ["fcm.googleapis.com", "jmt17.google.com", "updates.push.services.mozilla.com", "web.push.apple.com",
                                  "wns2-by3p.notify.windows.com"])
def test_acepta_los_servicios_conocidos(m, host):
    m.panel("POST", "/avisos", 201, **{**SUB, "endpoint": f"https://{host}/x"})
