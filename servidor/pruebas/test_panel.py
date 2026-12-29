"""Sesión, CSRF, límites de intentos, creación de corridas y persistencia."""
import pytest

from app.config import Config, ConfiguracionInvalida
from app.seguridad import crear_hash, verificar_clave

from .conftest import ADM, CLAVE, HASH, VIG


def test_sin_sesion_no_hay_nada(abrir):
    m = abrir()
    for ruta in ("resumen", "reporte", "catalogo", "corridas", "corridas/1"):
        assert m.c.get(f"/api/panel/{ruta}").status_code == 401
    for ruta in ("stop", "corridas", "stop/quitar", "configuracion"):
        assert m.c.post(f"/api/panel/{ruta}", json={}).status_code == 401
    assert m.c.get("/api/panel/sesion").json() == {"dentro": False, "csrf": None}
    assert m.c.get("/docs").status_code == 404 and m.c.get("/openapi.json").status_code == 404


def test_cookie_protegida(abrir):
    m = abrir()
    cab = m.c.post("/api/panel/entrar", json={"clave": CLAVE}).headers["set-cookie"].lower()
    assert "httponly" in cab and "samesite=strict" in cab and "secure" not in cab
    m = abrir(cookie_segura=True)
    assert "secure" in m.c.post("/api/panel/entrar", json={"clave": CLAVE}).headers["set-cookie"].lower()


def test_csrf_y_origen(m):
    assert m.c.post("/api/panel/stop", json={}).status_code == 403
    assert m.c.post("/api/panel/stop", json={}, headers={"X-CSRF": "otro"}).status_code == 403
    ajeno = {"X-CSRF": m.csrf, "Origin": "http://malo.example"}
    assert m.c.post("/api/panel/stop", json={}, headers=ajeno).status_code == 403
    assert m.c.post("/api/panel/entrar", json={"clave": CLAVE}, headers={"Origin": "http://malo.example"}).status_code == 403
    assert m.c.post("/api/panel/stop", json={}, headers={"X-CSRF": m.csrf, "Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert m.panel("GET", "/resumen")["paro"]["activo"] is False
    assert m.c.post("/api/panel/stop", json={}, headers={"X-CSRF": m.csrf, "Origin": "http://testserver"}).status_code == 200


def test_limite_de_intentos(abrir):
    m = abrir()
    codigos = [m.c.post("/api/panel/entrar", json={"clave": "mala"}).status_code for _ in range(6)]
    assert codigos == [403] * 5 + [429]
    assert m.c.post("/api/panel/entrar", json={"clave": CLAVE}).status_code == 429
    with m.base.escribir() as con:
        con.execute("UPDATE intentos SET creado=creado-1000")
    m.entrar()


def test_salir_y_vencimiento(m):
    galleta = m.c.cookies.get("sesion_agentes")
    m.panel("POST", "/salir")
    assert m.c.get("/api/panel/resumen", headers={"Cookie": f"sesion_agentes={galleta}"}).status_code == 401
    m.entrar()
    with m.base.escribir() as con:
        con.execute("UPDATE sesiones SET vista=vista-90000")
    assert m.c.get("/api/panel/resumen").status_code == 401


def test_contrasena_y_hash():
    h = crear_hash("una clave larga", n=2 ** 10)
    assert "$" not in h and "una clave" not in h and h != crear_hash("una clave larga", n=2 ** 10)
    assert verificar_clave("una clave larga", h) and not verificar_clave("otra", h) and not verificar_clave("x", "basura")


@pytest.mark.parametrize("mal", [{"token_admin": ""}, {"token_vigilante": "corto"}, {"token_admin": VIG}, {"clave_hash": ""}])
def test_no_arranca_mal_configurado(mal):
    with pytest.raises(ConfiguracionInvalida):
        Config(**{"ruta_datos": "/tmp", "token_vigilante": VIG, "token_admin": ADM, "clave_hash": HASH, **mal})


def test_host_cabeceras_y_tamano(m):
    assert m.c.get("/salud", headers={"Host": "malo.example"}).status_code == 400
    r = m.c.get("/salud")
    assert r.json() == {"ok": True} and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert m.c.post("/api/panel/entrar", content=b"x" * (2 * 1024 * 1024 + 1)).status_code == 413


def test_error_de_validacion_no_repite_la_clave(abrir):
    r = abrir().c.post("/api/panel/entrar", json={"clave": {"secreto": "xyz123"}})
    assert r.status_code == 422 and "xyz123" not in r.text


@pytest.mark.parametrize("mal", [
    {"objetivo": " "}, {"perfil": "nada"}, {"reserva_semanal": 10}, {"tope_cinco_horas": 99}, {"max_turnos": 61},
    {"horario": {"desde": "25:00", "hasta": "07:00"}}, {"agentes": [{"agente": "vendedor", "porcentaje": 90}]},
    {"agentes": [{"agente": "vendedor", "porcentaje": 50}] * 2}, {"agentes": [{"agente": "nadie", "porcentaje": 100}]},
    {"agentes": [{"agente": "vendedor", "porcentaje": 100, "repo": "ajeno"}]}])
def test_corridas_invalidas(m, mal):
    m.panel("POST", "/corridas", 422, **{"objetivo": "Algo", "perfil": "ventas", **mal})
    assert m.panel("GET", "/corridas") == []


def test_aprobar_usa_la_sesion(m):
    cid = m.panel("POST", "/corridas", 201, objetivo="Algo", perfil="ventas")["id"]
    ruta = f"/api/panel/corridas/{cid}/aprobar"
    galletas = dict(m.c.cookies)
    m.c.cookies.clear()
    assert m.c.post(ruta, headers={"X-CSRF": m.csrf}, json={}).status_code == 401
    m.c.cookies.update(galletas)
    assert m.c.post(ruta, headers={"X-CSRF": "otro"}, json={}).status_code == 403
    assert m.panel("GET", f"/corridas/{cid}")["estado"] == "propuesta"
    assert m.panel("POST", f"/corridas/{cid}/aprobar")["estado"] == "aprobada"


def test_repetir_conserva_configuracion_y_tareas(m):
    c = m.panel("POST", "/corridas", 201, objetivo="Algo", perfil="codigo", comunicacion=False,
                horario={"desde": "22:00", "hasta": "07:00"},
                agentes=[{"agente": "programador", "porcentaje": 60, "encargo": "A"}, {"agente": "revisor", "porcentaje": 40}])
    m.panel("POST", f"/corridas/{c['id']}/tareas", 201, agente="revisor", titulo="Extra", encargo="B")
    m.panel("POST", "/configuracion", tipo="limites", cambio={"reserva_semanal": 40})
    r = m.panel("POST", f"/corridas/{c['id']}/repetir", 201)
    assert r["config"] == {**c["config"], "topes": {**c["config"]["topes"], "reserva_semanal": 40}}
    assert [t["encargo"] for t in r["tareas"]] == ["A", "", "B"] and r["estado"] == "propuesta"


def test_subir_limites_desde_el_panel_pide_clave(m):
    r = m.panel("POST", "/configuracion", 403, tipo="limites", cambio={"max_turnos": 100})
    assert r["clave"] == "requiere_clave"
    m.panel("POST", "/configuracion", tipo="limites", cambio={"max_turnos": 100}, clave=CLAVE)
    m.panel("POST", "/configuracion", tipo="limites", cambio={"max_turnos": 50})  # bajar no la pide
    assert m.panel("GET", "/catalogo")["limites"]["max_turnos"] == 50


def test_calificaciones_ordenan_sugerencias(m):
    assert m.panel("GET", "/catalogo")["perfiles"][0]["id"] == "ventas"
    cid, t = m.tarea_en_marcha()
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin")
    m.panel("POST", f"/corridas/{cid}/calificar", 409, sirvio="si")  # falta una tarea
    m.terminar(cid)
    m.panel("POST", f"/corridas/{cid}/calificar", sirvio="si", comentario="Muy bien")
    p = m.panel("GET", "/catalogo")["perfiles"][0]
    assert p["id"] == "codigo" and p["explicacion"] == "Promedio 5.0 de 5 en 2 respuestas."
    m.panel("POST", f"/corridas/{cid}/calificar", sirvio="no")
    assert m.panel("GET", "/catalogo")["perfiles"][-1]["id"] == "codigo"


def test_reporte_semanal(m):
    r = m.panel("GET", "/reporte")
    assert r["zona_horaria"] == "America/Mexico_City" and r["actual"]["vacio"] and r["anterior"]["vacio"]
    cid, t = m.tarea_en_marcha()
    assert m.panel("GET", "/reporte")["actual"]["a_medias"]["tareas"] == 1
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", tokens=500, minutos=3)
    a = m.panel("GET", "/reporte")["actual"]
    assert (a["tareas"]["terminadas"], a["tareas"]["tokens"], a["mejores"]) == (1, 500, [])
    m.terminar(cid)
    m.panel("POST", f"/corridas/{cid}/calificar", sirvio="si")
    a = m.panel("GET", "/reporte")["actual"]
    assert t["id"] in [x["tarea_id"] for x in a["mejores"]] and a["tareas"]["calificacion"] == 5


def test_pedido_se_responde_una_vez(m):
    _, t = m.tarea_en_marcha()
    m.mcp("agente", t["token_agente"], "pedir_aprobacion", que_y_por_que="Usar otra carpeta")
    p = m.panel("GET", "/resumen")["pedidos"][0]
    m.panel("POST", f"/pedidos/{p['id']}", aprobado=False, respuesta="No")
    m.panel("POST", f"/pedidos/{p['id']}", 409, aprobado=True)
    assert m.mcp("agente", t["token_agente"], "ver_mi_tarea")[1]["pedidos"][0]["estado"] == "rechazado"


def test_persiste_tras_reiniciar(abrir):
    m = abrir().entrar()
    cid, t = m.tarea_en_marcha()
    m.mcp("agente", t["token_agente"], "dejar_nota", texto="sigue aquí")
    _, p = m.admin("previsualizar", tipo="agente", cambio={"id": "revisor", "nombre": "Revisora"})
    m.panel("POST", "/stop", motivo="reinicio")
    galletas, csrf = m.c.cookies, m.csrf
    m = abrir()
    m.c.cookies, m.csrf = galletas, csrf
    r = m.panel("GET", "/resumen")
    assert r["paro"]["activo"] and r["paro"]["motivo"] == "reinicio"
    c = m.panel("GET", f"/corridas/{cid}")
    assert c["estado"] == "detenida" and c["notas"][0]["texto"] == "sigue aquí"
    assert m.latido(cid, t["id"])["parar"] is True
    assert m.mcp("agente", t["token_agente"], "ver_mi_tarea")[1]["id"] == t["id"]
    assert m.admin("aplicar", codigo=p["codigo"])[1]["estado"] == "aplicado"
    m = abrir()
    m.c.cookies, m.csrf = galletas, csrf
    assert [a["nombre"] for a in m.panel("GET", "/catalogo")["agentes"]].count("Revisora") == 1  # no se resiembra
    assert len(m.panel("GET", "/catalogo")["agentes"]) == 20
