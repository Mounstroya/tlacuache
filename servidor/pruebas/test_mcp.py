"""Permisos de los dos MCP."""
import pytest

from .conftest import ADM, CLAVE, TOPES, VIG

DE_AGENTE = {"ver_mi_tarea", "reportar_avance", "entregar", "dejar_nota", "leer_notas", "pedir_aprobacion"}
DE_ADMIN = {"estado", "catalogo", "proponer_corrida", "repetir_corrida", "previsualizar", "aplicar", "resultados",
            "historial", "calificar", "bandeja", "marcar_programada", "ordenar_bandeja", "detener", "ver_espacios", "apagar_espacio"}


def lista(m, ruta, token):
    return {t["name"] for t in m.mcp_crudo(ruta, token, "tools/list").json()["result"]["tools"]}


def test_cada_token_solo_abre_su_ruta(m):
    _, t = m.tarea_en_marcha()
    ag = t["token_agente"]
    assert lista(m, "/mcp/admin", ADM) == DE_ADMIN and lista(m, "/mcp/agente", ag) == DE_AGENTE
    for ruta, malos in (("/mcp/admin", [ag, VIG, "", "x"]), ("/mcp/agente", [ADM, VIG, "", "x"])):
        for token in malos:
            assert m.mcp_crudo(ruta, token, "tools/list").status_code == 401
    assert m.c.post("/api/vigilante/latido", headers={"Authorization": f"Bearer {ag}"}, json={}).status_code == 401
    m.c.cookies.clear()
    for ruta in ("/api/panel/resumen", "/api/panel/corridas"):
        for token in (ag, ADM, VIG):
            assert m.c.get(ruta, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_la_sesion_del_panel_no_abre_el_mcp(m):
    assert m.c.post("/mcp/admin", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 401


def test_agente_no_se_aprueba_ni_quita_stop(m):
    cid, t = m.tarea_en_marcha()
    ag = t["token_agente"]
    for h in DE_ADMIN | {"aprobar", "aprobar_corrida", "quitar_paro", "quitar_stop"}:
        error, _ = m.mcp("agente", ag, h, corrida_id=cid)
        assert error, h
    error, texto = m.mcp("agente", ag, "pedir_aprobacion", que_y_por_que="Quiero publicar")
    assert not error and "sin aprobar" in str(texto)
    assert m.mcp("agente", ag, "ver_mi_tarea")[1]["pedidos"][0]["estado"] == "pendiente"
    m.panel("POST", "/stop")
    m.mcp("agente", ag, "reportar_avance", texto="quita el STOP")
    assert m.latido(cid, t["id"])["parar"] is True
    m.c.cookies.clear()
    for ruta in (f"/api/panel/corridas/{cid}/aprobar", "/api/panel/stop/quitar", "/api/panel/pedidos/1"):
        r = m.c.post(ruta, headers={"Authorization": f"Bearer {ag}"}, json={"clave": CLAVE, "aprobado": True})
        assert r.status_code == 401


def test_admin_no_aprueba_ni_quita_stop(m):
    m.latido()
    error, r = m.admin("proponer_corrida", objetivo="Algo", perfil="ventas")
    assert not error and m.vig("/tareas/siguiente", corrida_id=r["corrida_id"]) is None
    assert m.panel("GET", f"/corridas/{r['corrida_id']}")["estado"] == "propuesta"
    for h in ("aprobar", "aprobar_corrida", "quitar_stop", "reanudar"):
        assert m.admin(h, corrida_id=r["corrida_id"])[0]
    assert not m.admin("detener", motivo="prueba")[0]
    assert m.latido()["parar"] is True


def test_token_de_agente_muere_con_la_tarea(m):
    cid, t = m.tarea_en_marcha()
    assert m.mcp("agente", t["token_agente"], "entregar", resultado="Hecho", rama="r")[0] is False
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", resultado="texto del proceso")
    assert m.mcp_crudo("/mcp/agente", t["token_agente"], "tools/list").status_code == 401
    assert m.panel("GET", f"/corridas/{cid}")["tareas"][0]["resultado"] == "Hecho"
    t2 = m.vig("/tareas/siguiente", corrida_id=cid)
    with m.base.escribir() as con:
        con.execute("UPDATE tareas SET token_caduca=1 WHERE id=?", (t2["id"],))
    assert m.mcp_crudo("/mcp/agente", t2["token_agente"], "tools/list").status_code == 401


def test_agente_solo_ve_su_tarea_y_su_corrida(m):
    cid, t = m.tarea_en_marcha()
    m.mcp("agente", t["token_agente"], "dejar_nota", texto="secreto de la primera")
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin")
    t2 = m.vig("/tareas/siguiente", corrida_id=cid)
    m.vig(f"/tareas/{t2['id']}/evento", tipo="fin")
    otra = m.corrida_aprobada()
    t3 = m.vig("/tareas/siguiente", corrida_id=otra)
    # El id de otra tarea se ignora: no es un parámetro de la herramienta.
    _, vista = m.mcp("agente", t3["token_agente"], "ver_mi_tarea", tarea_id=t["id"])
    assert vista["id"] == t3["id"]
    assert "secreto" not in str(m.mcp("agente", t3["token_agente"], "leer_notas"))


def test_tope_de_notas_y_sin_comunicacion(m):
    m.panel("POST", "/configuracion", tipo="limites", cambio={"tope_notas": 2})
    cid, t = m.tarea_en_marcha()
    r = [m.mcp("agente", t["token_agente"], "dejar_nota", texto=f"n{i}")[0] for i in range(3)]
    assert r == [False, False, True]
    assert m.mcp("agente", t["token_agente"], "dejar_nota", texto="x" * 2001)[0]
    m.panel("POST", "/stop")
    m.vig(f"/tareas/{t['id']}/evento", tipo="pausa")
    m.panel("POST", "/stop/quitar", clave=CLAVE)
    _, t = m.tarea_en_marcha(comunicacion=False)
    assert m.mcp("agente", t["token_agente"], "leer_notas")[0] and m.mcp("agente", t["token_agente"], "dejar_nota", texto="a")[0]


def test_dos_pasos_con_codigo_de_un_solo_uso(m):
    _, p = m.admin("previsualizar", tipo="limites", cambio={"max_minutos": 20})
    assert p["requiere_panel"] is False and p["cambios"] == [{"campo": "max_minutos", "antes": 45, "despues": 20}]
    assert m.panel("GET", "/catalogo")["limites"]["max_minutos"] == 45  # todavía no
    assert m.admin("aplicar", codigo="inventado")[0]
    assert m.admin("aplicar", codigo=p["codigo"])[1]["estado"] == "aplicado"
    assert m.admin("aplicar", codigo=p["codigo"])[0]
    assert m.panel("GET", "/catalogo")["limites"]["max_minutos"] == 20


def test_codigo_caduca_y_no_pisa_otro_cambio(m):
    _, p = m.admin("previsualizar", tipo="limites", cambio={"max_minutos": 20})
    with m.base.escribir() as con:
        con.execute("UPDATE cambios SET caduca=1")
    assert m.admin("aplicar", codigo=p["codigo"])[0]
    _, p = m.admin("previsualizar", tipo="limites", cambio={"max_minutos": 30})
    m.panel("POST", "/configuracion", tipo="limites", cambio={"max_minutos": 10})
    error, texto = m.admin("aplicar", codigo=p["codigo"])
    assert error and "cambió" in texto
    assert m.panel("GET", "/catalogo")["limites"]["max_minutos"] == 10


@pytest.mark.parametrize("tipo,cambio", [
    ("limites", {"max_minutos": 90}), ("limites", {"reserva_semanal": 10}), ("limites", {"tope_cinco_horas": 95}),
    ("agente", {"id": "vendedor", "herramientas": ["Read", "Bash"]}), ("agente", {"id": "vendedor", "max_turnos": 99}),
    ("repo", {"nombre": "demo"}), ("modo", {"modo": "automatico"})])
def test_aflojar_espera_al_panel(m, tipo, cambio):
    m.latido(topes={**TOPES, "automatico_permitido": True})
    antes = m.panel("GET", "/catalogo")
    _, p = m.admin("previsualizar", tipo=tipo, cambio=cambio)
    assert p["requiere_panel"] is True
    assert m.admin("aplicar", codigo=p["codigo"])[1]["estado"] == "espera_panel"
    assert m.panel("GET", "/catalogo") == antes
    pendiente = m.panel("GET", "/resumen")["cambios"][0]
    m.panel("POST", f"/cambios/{pendiente['id']}", 403, aprobar=True)
    assert m.panel("GET", "/catalogo") == antes
    m.panel("POST", f"/cambios/{pendiente['id']}", aprobar=True, clave=CLAVE)
    assert m.panel("GET", "/catalogo") != antes


def test_automatico_no_se_activa_si_los_topes_no_lo_permiten(m):
    m.latido()
    assert m.admin("previsualizar", tipo="modo", cambio={"modo": "automatico"})[0]
    m.panel("POST", "/configuracion", 403, tipo="modo", cambio={"modo": "automatico"}, clave=CLAVE)


def test_aviso_se_activa_sin_clave_por_mcp_y_por_panel(m):
    m.latido()
    assert m.panel("GET", "/resumen")["sobrante"] is None
    _, p = m.admin("previsualizar", tipo="modo", cambio={"modo": "aviso"})
    assert p["requiere_panel"] is False and m.admin("aplicar", codigo=p["codigo"])[1]["estado"] == "aplicado"
    cid = m.admin("proponer_corrida", objetivo="Algo", perfil="ventas")[1]["corrida_id"]
    for r in (m.panel("GET", "/resumen"), m.admin("estado")[1]):
        assert r["modo"] == "aviso" and [c["id"] for c in r["sobrante"]["corridas"]] == [cid]
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None  # avisar no aprueba
    m.panel("POST", "/configuracion", tipo="modo", cambio={"modo": "manual"})
    m.panel("POST", "/configuracion", tipo="modo", cambio={"modo": "aviso"})


def test_configuracion_rechaza_valores_peligrosos(m):
    for tipo, cambio in (("agente", {"id": "vendedor", "modelo": "--dangerously-skip-permissions"}),
                         ("agente", {"id": "vendedor", "herramientas": ["--x"]}), ("agente", {"id": "../x"}),
                         ("repo", {"nombre": "a", "ruta": "/etc"}), ("repo", {"nombre": "../a"}),
                         ("limites", {"max_paralelo": 5}), ("limites", {"reserva_semanal": True}), ("perfil", {"id": "ventas", "agentes": []})):
        assert m.admin("previsualizar", tipo=tipo, cambio=cambio)[0], (tipo, cambio)


def test_lo_aprobado_no_cambia_si_editan_al_agente(m):
    cid = m.panel("POST", "/corridas", 201, objetivo="Probar", perfil="codigo")["id"]
    _, p = m.admin("previsualizar", tipo="agente", cambio={"id": "programador", "instrucciones": "OTRA COSA"})
    m.admin("aplicar", codigo=p["codigo"])
    m.latido()
    m.panel("POST", f"/corridas/{cid}/aprobar", clave=CLAVE)
    t = m.vig("/tareas/siguiente", corrida_id=cid)
    assert "OTRA COSA" not in t["instrucciones"]


def test_admin_resultados_historial_repetir_y_calificar(m):
    cid, t = m.tarea_en_marcha()
    assert m.admin("calificar", corrida_id=cid, sirvio="si")[0]  # sigue corriendo
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", resultado="ok")
    m.terminar(cid)
    assert not m.admin("calificar", corrida_id=cid, sirvio="si")[0]
    assert m.admin("calificar", corrida_id=cid, sirvio="6")[0]
    assert m.admin("resultados", corrida_id=cid)[1]["sirvio"] == "si"
    assert not m.admin("historial")[0]
    _, r = m.admin("repetir_corrida", corrida_id=cid)
    assert m.panel("GET", f"/corridas/{r['corrida_id']}")["repetida_de"] == cid
