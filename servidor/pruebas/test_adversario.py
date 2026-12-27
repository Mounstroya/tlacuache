"""Revisión adversaria: cada prueba reproduce un ataque o una falla que ya ocurrió."""
import re
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.config import ConfiguracionInvalida, desde_entorno
from app.negocio import ruta_relativa
from app.seguridad import crear_hash

from .conftest import ADM, CLAVE, HASH, TOPES, VIG, uso


def rutas(m, prefijo):
    """(método, ruta) de cada operación registrada, con 1 en los parámetros."""
    def recorrer(lista):
        for r in lista:
            if getattr(r, "original_router", None):
                yield from recorrer(r.original_router.routes)
            elif getattr(r, "path", "").startswith(prefijo):
                for metodo in r.methods - {"HEAD"}:
                    yield metodo, re.sub(r"\{\w+\}", "1", r.path)
    return sorted(set(recorrer(m.app.app.routes)))


# ---------------------------------------------------------------- permisos y sesión

def test_ningun_token_abre_rutas_ajenas(m):
    _, t = m.tarea_en_marcha()
    panel, vigilante = rutas(m, "/api/panel"), rutas(m, "/api/vigilante")
    assert len(panel) >= 18 and len(vigilante) == 4
    m.c.cookies.clear()
    for metodo, ruta in panel:
        if ruta.endswith(("/sesion", "/entrar")):
            continue
        for token in (t["token_agente"], VIG, ADM):
            r = m.c.request(metodo, ruta, headers={"Authorization": f"Bearer {token}", "X-CSRF": m.csrf}, json={"clave": CLAVE})
            assert r.status_code == 401, (metodo, ruta)
    for metodo, ruta in vigilante:
        for token in (t["token_agente"], ADM, "", "é"):
            assert m.c.request(metodo, ruta, headers={"Authorization": f"Bearer {token}".encode()}, json={}).status_code == 401


def test_toda_escritura_del_panel_exige_csrf(m):
    for metodo, ruta in rutas(m, "/api/panel"):
        if metodo != "GET" and not ruta.endswith("/entrar"):
            assert m.c.request(metodo, ruta, json={"clave": CLAVE}).status_code == 403, (metodo, ruta)


def test_intentos_simultaneos_no_se_saltan_el_limite(abrir):
    m = abrir()
    with ThreadPoolExecutor(8) as grupo:
        codigos = list(grupo.map(lambda i: m.c.post("/api/panel/entrar", json={"clave": f"mala{i}"}).status_code, range(16)))
    assert codigos.count(403) == 5 and codigos.count(429) == 11


def test_cambiar_la_contrasena_cierra_las_sesiones(abrir):
    m = abrir().entrar()
    galletas = m.c.cookies
    igual = abrir()
    igual.c.cookies = galletas
    assert igual.c.get("/api/panel/resumen").status_code == 200
    otra = abrir(clave_hash=crear_hash("otra-clave-larga", n=2 ** 10))
    otra.c.cookies = galletas
    assert otra.c.get("/api/panel/resumen").status_code == 401


@pytest.mark.parametrize("ip,vale", [("0.0.0.0", False), ("::", False), ("[::]", False), ("8.8.8.8", False), ("x", False),
                                     ("127.0.0.1", True), ("100.100.1.2", True), ("10.8.0.1", True), ("", True)])
def test_no_arranca_publicado_en_todas_las_interfaces(monkeypatch, ip, vale):
    for k, v in {"TOKEN_VIGILANTE": VIG, "TOKEN_ADMIN": ADM, "PANEL_CLAVE_HASH": HASH, "IP_PUBLICA": ip}.items():
        monkeypatch.setenv(k, v)
    if vale:
        assert desde_entorno()
    else:
        with pytest.raises(ConfiguracionInvalida):
            desde_entorno()


def test_encender_un_agente_apagado_espera_al_panel(m):
    m.panel("POST", "/configuracion", tipo="agente", cambio={"id": "programador", "activo": False})
    _, p = m.admin("previsualizar", tipo="agente", cambio={"id": "programador", "activo": True})
    assert p["requiere_panel"] is True
    assert m.admin("aplicar", codigo=p["codigo"])[1]["estado"] == "espera_panel"
    m.panel("POST", "/configuracion", 403, tipo="agente", cambio={"id": "programador", "activo": True})


# ---------------------------------------------------------------- entradas hostiles

@pytest.mark.parametrize("ruta", ["../x", "a/../../x", "/etc/passwd", "..", "", "a\\..\\x", "a\0b", "a\nb", "./../x"])
def test_rutas_hostiles(ruta):
    assert not ruta_relativa(ruta)


def test_texto_hostil_se_guarda_como_texto(m):
    cid, t = m.tarea_en_marcha()
    malo = "<img src=x onerror=alert(1)>'); DROP TABLE corridas;--"
    m.mcp("agente", t["token_agente"], "dejar_nota", texto=malo)
    m.mcp("agente", t["token_agente"], "entregar", resultado=malo, rama=malo)
    r = m.c.get(f"/api/panel/corridas/{cid}")
    assert r.headers["content-type"] == "application/json" and r.headers["x-content-type-options"] == "nosniff"
    assert r.json()["notas"][0]["texto"] == malo and r.json()["tareas"][0]["resultado"] == malo


def test_valores_fuera_de_rango_no_rompen_el_servidor(m):
    enorme = 10 ** 30
    m.panel("GET", f"/corridas/{enorme}", 422)
    m.panel("GET", f"/corridas?antes_de={enorme}", 422)
    for agentes in (["texto"], [{"agente": ["x"], "porcentaje": 100}], [{"agente": "revisor", "porcentaje": 100, "repo": {"a": 1}}],
                    [{"agente": "revisor", "porcentaje": 1e999}]):
        r = m.c.post("/api/panel/corridas", headers={"X-CSRF": m.csrf, "Content-Type": "application/json"},
                     content=__import__("json").dumps({"objetivo": "x", "perfil": "codigo", "agentes": agentes}))
        assert r.status_code == 422, agentes
    assert m.panel("GET", "/corridas") == []


def test_entregar_sin_parar_no_llena_la_bitacora(m):
    cid, t = m.tarea_en_marcha()
    for i in range(30):
        m.mcp("agente", t["token_agente"], "entregar", resultado=f"v{i}")
    c = m.panel("GET", f"/corridas/{cid}")
    assert c["tareas"][0]["resultado"] == "v29"
    assert sum(e["tipo"] == "entrega" for e in c["eventos"]) == 1


def test_el_resumen_no_carga_los_resultados(m):
    """El celular lo pide cada 5 segundos."""
    cid, t = m.tarea_en_marcha()
    m.mcp("agente", t["token_agente"], "entregar", resultado="x" * 150_000)
    m.mcp("agente", t["token_agente"], "dejar_nota", texto="n" * 2000)
    r = m.c.get("/api/panel/resumen")
    assert len(r.content) < 10_000 and r.json()["corrida"]["tareas"][0]["titulo"] == "Programador"
    assert len(str(m.admin("estado")[1])) < 10_000


# ---------------------------------------------------------------- lógica

def test_stop_y_entrega_simultaneos(m):
    """Gane quien gane, no queda nada corriendo sin orden de parar."""
    for _ in range(8):
        m.latido()
        cid = m.corrida_aprobada()
        with ThreadPoolExecutor(2) as g:
            a = g.submit(m.vig, "/tareas/siguiente", corrida_id=cid)
            g.submit(m.panel, "POST", "/stop").result()
            t = a.result()
        assert m.vig("/tareas/siguiente", corrida_id=cid) is None
        assert m.panel("GET", f"/corridas/{cid}")["estado"] == "detenida"
        assert m.latido(cid, t and t["id"])["parar"] is True
        m.panel("POST", "/stop/quitar", clave=CLAVE)
        if t:  # quitar el STOP no revive la tarea que se estaba cerrando
            assert m.latido(cid, t["id"])["parar"] is True
            m.vig(f"/tareas/{t['id']}/evento", tipo="pausa")
        assert m.vig("/tareas/siguiente", corrida_id=cid) is None


def test_bajar_el_limite_general_llega_a_la_corrida_en_marcha(m):
    cid, t = m.tarea_en_marcha()
    m.panel("POST", "/configuracion", tipo="limites", cambio={"reserva_semanal": 60, "max_minutos": 5})
    topes = m.latido(cid, t["id"])["corrida"]["config"]["topes"]
    assert (topes["reserva_semanal"], topes["max_minutos"], topes["tope_cinco_horas"]) == (60, 5, 80)
    assert m.panel("GET", f"/corridas/{cid}")["config"]["topes"]["reserva_semanal"] == 30  # lo aprobado no se reescribe


def test_resultado_que_llega_despues_de_darla_por_perdida(m):
    """El servidor estuvo caído al terminar: primero llega un latido sin tarea y luego el resultado."""
    cid, t = m.tarea_en_marcha(agentes=[{"agente": "revisor", "porcentaje": 100}])
    with m.base.escribir() as con:
        con.execute("UPDATE tareas SET iniciada=iniciada-200, entregas=3 WHERE id=?", (t["id"],))
    m.latido(cid, None)
    assert m.panel("GET", f"/corridas/{cid}")["estado"] == "fallida"
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", resultado="Trabajo hecho", tokens=10)
    c = m.panel("GET", f"/corridas/{cid}")
    assert (c["estado"], c["tareas"][0]["estado"], c["tareas"][0]["resultado"], c["tokens"]) == (
        "terminada", "terminada", "Trabajo hecho", 10)
    assert c["tareas"][0]["error"] is None


def test_repetir_respeta_las_tareas_quitadas_y_agregadas(m):
    c = m.panel("POST", "/corridas", 201, objetivo="Algo", perfil="codigo")
    m.panel("DELETE", f"/corridas/{c['id']}/tareas/{c['tareas'][1]['id']}")
    m.panel("POST", f"/corridas/{c['id']}/tareas", 201, agente="programador", titulo="Extra", encargo="B")
    r = m.panel("POST", f"/corridas/{c['id']}/repetir", 201)
    assert [(t["agente"], t["titulo"]) for t in r["tareas"]] == [("programador", "Programador"), ("programador", "Extra")]


def test_lectura_con_hora_futura_no_sirve(m):
    m.latido(uso=uso(leido_en=time.time() + 4000))
    cid = m.corrida_aprobada()
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None


def test_manual_nunca_inicia_sin_aprobar(m):
    m.latido()
    cid = m.panel("POST", "/corridas", 201, objetivo="x", perfil="codigo")["id"]
    borrador = m.panel("POST", "/corridas", 201, objetivo="x", perfil="codigo", borrador=True)["id"]
    m.panel("POST", f"/corridas/{cid}/reanudar", 409, clave=CLAVE)
    m.panel("POST", f"/corridas/{cid}/pausar", 409)
    for x in (cid, borrador):
        assert m.vig("/tareas/siguiente", corrida_id=x) is None
    m.panel("POST", f"/corridas/{cid}/rechazar")
    m.panel("POST", f"/corridas/{cid}/aprobar", 409, clave=CLAVE)
    m.panel("POST", f"/corridas/{cid}/reanudar", 409, clave=CLAVE)


# ---------------------------------------------------------------- puntos 8 a 12 del contrato

def test_punto_8_en_espera_no_tumba_la_corrida(m):
    m.latido()
    cid = m.corrida_aprobada()
    m.latido(cid, None, estado="libre", motivo="Se llegó al tope de 5 horas")
    c = m.panel("GET", f"/corridas/{cid}")
    assert (c["estado"], c["motivo"]) == ("aprobada", "Se llegó al tope de 5 horas")
    assert m.vig("/tareas/siguiente", corrida_id=cid)
    assert m.panel("GET", f"/corridas/{cid}")["motivo"] == ""


def test_punto_9_evento_id_obligatorio(m):
    _, t = m.tarea_en_marcha()
    m.vig(f"/tareas/{t['id']}/evento", 422, tipo="fin", evento_id=None)


def test_punto_10_gana_el_mas_estricto_de_los_tres(m):
    m.latido(topes={**TOPES, "reserva_semanal": 55})
    cid = m.corrida_aprobada(reserva_semanal=40)
    m.latido(uso=uso(46), topes={**TOPES, "reserva_semanal": 55})
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None  # equipo
    m.latido(uso=uso(61))
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None  # corrida
    m.panel("POST", "/configuracion", tipo="limites", cambio={"reserva_semanal": 70})
    m.latido(uso=uso(31))
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None  # general


def test_punto_12_bloqueo_viejo_no_alarma_tras_aprobar(m):
    m.latido()
    cid = m.corrida_aprobada()
    r = m.latido(cid, None, estado="bloqueado", motivo="Dos fallas seguidas")
    assert r["corrida"]["estado"] == "aprobada"
    assert m.panel("GET", "/resumen")["vigilante"]["estado"] != "bloqueado"
    with m.base.escribir() as con:
        con.execute("UPDATE corridas SET activada=activada-61")
    m.latido(cid, None, estado="bloqueado", motivo="Dos fallas seguidas")
    assert m.panel("GET", "/resumen")["vigilante"]["estado"] == "bloqueado"
    assert m.panel("GET", f"/corridas/{cid}")["estado"] == "fallida"


# ---------------------------------------------------------------- puntos 13 a 15

def test_punto_13_entregas_previas_solo_de_la_misma_corrida(m):
    otra, t = m.tarea_en_marcha()
    assert t["entregas_previas"] == []
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin")
    t2 = m.vig("/tareas/siguiente", corrida_id=otra)
    assert t2["entregas_previas"] == [t["id"]] and f"previas/{t['id']}/" in t2["instrucciones"]
    m.vig(f"/tareas/{t2['id']}/evento", tipo="error", error="x")
    cid = m.corrida_aprobada(tareas=[{"agente": "programador", "titulo": "A"}, {"agente": "programador", "titulo": "B"},
                                     {"agente": "revisor", "titulo": "C"}])
    a = m.vig("/tareas/siguiente", corrida_id=cid)
    assert a["entregas_previas"] == []
    m.vig(f"/tareas/{a['id']}/evento", tipo="error", error="falló")  # una fallida no se comparte
    b = m.vig("/tareas/siguiente", corrida_id=cid)
    assert b["titulo"] == "B" and b["entregas_previas"] == []
    m.vig(f"/tareas/{b['id']}/evento", tipo="fin")
    assert m.vig("/tareas/siguiente", corrida_id=cid)["entregas_previas"] == [b["id"]]


def test_punto_13_sin_comunicacion_no_hay_previas(m):
    cid, t = m.tarea_en_marcha(comunicacion=False)
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", resultado="reservado")
    t2 = m.vig("/tareas/siguiente", corrida_id=cid)
    assert t2["entregas_previas"] == [] and "reservado" not in t2["instrucciones"]


def test_punto_14_la_semilla_sale_de_las_definiciones():
    import generar_semilla as g
    if not g.ORIGEN.is_dir():
        pytest.skip("Falta la carpeta agentes/. Móntala: -v ../agentes:/agentes:ro")
    assert g.DESTINO.read_text("utf-8") == g.generar(), "Ejecuta: python3 generar_semilla.py"


def test_punto_14_la_semilla_pasa_las_mismas_reglas_que_un_cambio(m):
    import json
    from app import cambios
    from generar_semilla import DESTINO
    semilla = json.loads(DESTINO.read_text("utf-8"))
    with m.base.leer() as con:
        for tipo in ("agente", "perfil"):
            for x in semilla[tipo + ("s" if tipo == "agente" else "es")]:
                cambios.evaluar(con, tipo, {**x, "nombre": x["nombre"] + "."})


def test_punto_15_varias_tareas_por_agente_desde_el_mcp(m):
    m.latido()
    error, r = m.admin("proponer_corrida", objetivo="Vender", perfil="ventas", max_minutos=9, tope_cinco_horas=50,
                       agentes=[{"agente": "vendedor", "porcentaje": 70}, {"agente": "revisor", "porcentaje": 30}],
                       tareas=[{"agente": "vendedor", "titulo": "Uno", "encargo": "A"}, {"agente": "vendedor", "titulo": "Dos"},
                               {"agente": "revisor", "titulo": "Revisar"}])
    assert not error
    c = m.panel("GET", f"/corridas/{r['corrida_id']}")
    assert [t["titulo"] for t in c["tareas"]] == ["Uno", "Dos", "Revisar"] and c["estado"] == "propuesta"
    assert c["config"]["topes"]["max_minutos"] == 9 and {t["max_minutos"] for t in c["tareas"]} == {9}
    for tareas in ([{"agente": "programador", "titulo": "x"}], [{"agente": "vendedor"}], ["x"],
                   [{"agente": "vendedor", "titulo": "x"}] * 31):
        assert m.admin("proponer_corrida", objetivo="x", perfil="ventas", tareas=tareas)[0]
    assert m.admin("proponer_corrida", objetivo="x", perfil="ventas", max_minutos=90)[0]  # aflojar no


def test_horario_general_se_hereda_si_no_se_indica(m):
    m.panel("POST", "/configuracion", tipo="horario", cambio={"desde": "22:00", "hasta": "07:00"})
    horario = lambda **k: m.panel("GET", f"/corridas/{m.admin('proponer_corrida', objetivo='x', perfil='ventas', **k)[1]['corrida_id']}")["config"]["horario"]
    assert horario() == {"desde": "22:00", "hasta": "07:00"} and horario(horario={}) is None
    c = m.panel("POST", "/corridas", 201, objetivo="x", perfil="ventas", horario=None)
    assert c["config"]["horario"] is None and m.panel("POST", f"/corridas/{c['id']}/repetir", 201)["config"]["horario"] is None


def test_solo_herramientas_que_el_vigilante_acepta(m):
    for h in (["TodoWrite"], ["Bash(git status)"], [], ["Read", "Read"], [["Read"]]):
        assert m.admin("previsualizar", tipo="agente", cambio={"id": "vendedor", "herramientas": h})[0]


def test_se_ve_el_cierre_y_si_quedo_bloqueada(m):
    cid, t = m.tarea_en_marcha()
    m.mcp("agente", t["token_agente"], "entregar", resultado="Borrador")
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", resultado="RESULTADO: bloqueado\nPREGUNTAS: ¿qué producto?")
    x = m.panel("GET", f"/corridas/{cid}")["tareas"][0]
    assert x["resultado"] == "Borrador" and "¿qué producto?" in x["mensaje_final"] and x["bloqueada"] is True


def test_errores_de_validacion_en_espanol(m):
    texto = m.panel("GET", "/corridas/abc", 422)["detail"]
    assert "cid" in texto and "Input" not in texto and "valid integer" not in texto
