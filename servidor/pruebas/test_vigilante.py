"""Contrato del vigilante y transiciones de estado."""
import time

import pytest

from .conftest import CLAVE, TOPES, uso


def estado(m, cid):
    return m.panel("GET", f"/corridas/{cid}")


def test_token_obligatorio_y_separado(m):
    for cab in ({}, {"Authorization": "Bearer " + "a" * 40}, {"Authorization": "Basic x"}):
        assert m.c.post("/api/vigilante/latido", headers=cab, json={}).status_code == 401
        assert m.c.get("/api/vigilante/config", headers=cab).status_code == 401


def test_latido_responde_lo_acordado(m):
    assert m.latido() == {"parar": False, "motivo": "", "corrida": None}
    cid = m.corrida_aprobada()
    r = m.latido()
    assert set(r) == {"parar", "motivo", "corrida"} and set(r["corrida"]) == {"id", "estado", "config"}
    assert (r["corrida"]["id"], r["corrida"]["estado"]) == (cid, "aprobada")


def test_desconectado_a_los_40_segundos(m):
    assert m.panel("GET", "/resumen")["vigilante"]["conectado"] is False
    m.latido()
    assert m.panel("GET", "/resumen")["vigilante"]["conectado"] is True
    for atras, esperado in ((38, True), (42, False)):
        with m.base.escribir() as con:
            con.execute("UPDATE ajustes SET valor=json_set(valor,'$.recibido',?) WHERE clave='vigilante'", (int(time.time()) - atras,))
        assert m.panel("GET", "/resumen")["vigilante"]["conectado"] is esperado


def test_tarea_trae_los_campos_del_contrato(m):
    cid, t = m.tarea_en_marcha()
    assert set(t) == {"id", "agente", "titulo", "instrucciones", "modelo", "herramientas", "repo", "max_turnos",
                      "max_minutos", "sesion_id", "token_agente", "entregas_previas"}
    assert t["agente"] == "programador" and "REGLAS FIJAS" in t["instrucciones"]
    assert estado(m, cid)["estado"] == "corriendo"
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None  # una a la vez


def test_config_del_contrato(m):
    r = m.c.get("/api/vigilante/config", headers={"Authorization": "Bearer " + "v" * 40}).json()
    assert {"repos", "perfiles", "agentes"} <= set(r)
    assert {a["id"] for a in r["agentes"]} == {"marketing", "vendedor", "videos", "programador", "revisor", "producto",
                                                "directora", "prospectos", "mensajes", "creativo", "buscador", "numeros", "cliente_dificil",
                                                "jefa_desarrollo", "nucleo", "interfaz", "probador", "mejoras", "explorador", "inventor"}
    assert {p["id"] for p in r["perfiles"]} == {"marketing", "ventas", "videos", "codigo", "mixto", "consultoria"}


def test_recorrido_completo(m):
    cid, t = m.tarea_en_marcha()
    ev = f"/tareas/{t['id']}/evento"
    assert m.vig(ev, tipo="inicio", sesion_id="s1", uso_antes=10)["estado"] == "corriendo"
    m.vig(ev, tipo="avance", tokens=100, turnos=2, minutos=1.5)
    m.vig(ev, tipo="fin", uso_despues=12, tokens=500, turnos=5, minutos=4, resultado="Listo", rama="r1", archivos=["a.py"])
    assert m.vig(ev, tipo="fin", resultado="otra vez")["repetido"] is True
    t2 = m.vig("/tareas/siguiente", corrida_id=cid)
    assert t2["agente"] == "revisor" and "Listo" in t2["instrucciones"]
    m.vig(f"/tareas/{t2['id']}/evento", tipo="error", error="falló")
    c = estado(m, cid)
    assert c["estado"] == "terminada" and [x["estado"] for x in c["tareas"]] == ["terminada", "fallida"]
    assert c["tareas"][0]["resultado"] == "Listo" and c["consumo_semanal"] == 2 and c["tokens"] == 500
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None


def test_acepta_el_objeto_uso_en_los_eventos(m):
    cid, t = m.tarea_en_marcha()
    m.vig(f"/tareas/{t['id']}/evento", tipo="inicio", uso_antes=uso(10))
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", uso_despues=uso(13))
    assert estado(m, cid)["consumo_semanal"] == 3


def test_todas_fallan_la_corrida_falla(m):
    cid, t = m.tarea_en_marcha()
    m.vig(f"/tareas/{t['id']}/evento", tipo="error", error="x")
    c = estado(m, cid)
    assert c["estado"] == "fallida" and [t["estado"] for t in c["tareas"]] == ["fallida", "cancelada"]


def test_pausada_vuelve_primero_con_sesion_y_token_nuevo(m):
    """Punto 7: la corrida sigue activa y la tarea pausada sale antes que las pendientes."""
    cid, t = m.tarea_en_marcha()
    m.vig(f"/tareas/{t['id']}/evento", tipo="pausa", sesion_id="s1", error="tope de 5 horas")
    c = estado(m, cid)
    assert (c["estado"], c["motivo"], c["tareas"][0]["estado"]) == ("corriendo", "tope de 5 horas", "pausada")
    m.latido(uso=uso(10, 85))
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None  # el tope sigue: espera
    m.latido()
    t2 = m.vig("/tareas/siguiente", corrida_id=cid)
    assert t2["id"] == t["id"] and t2["sesion_id"] == "s1" and t2["token_agente"] != t["token_agente"]
    assert m.mcp_crudo("/mcp/agente", t["token_agente"], "tools/list").status_code == 401
    m.vig(f"/tareas/{t['id']}/evento", tipo="pausa", sesion_id="s1")
    m.panel("POST", f"/corridas/{cid}/pausar")
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None  # corrida pausada por la persona


def test_stop_para_y_solo_el_panel_lo_quita(m):
    cid, t = m.tarea_en_marcha()
    m.panel("POST", "/stop")
    r = m.latido(cid, t["id"])
    assert r["parar"] is True and r["corrida"]["estado"] == "detenida"
    m.vig(f"/tareas/{t['id']}/evento", tipo="pausa", sesion_id="s1")
    assert estado(m, cid)["estado"] == "detenida"
    assert m.latido()["parar"] is True  # se mantiene
    m.panel("POST", f"/corridas/{cid}/reanudar", 409, clave=CLAVE)
    m.panel("POST", "/stop/quitar", 403)
    m.panel("POST", "/stop/quitar", 403, clave="incorrecta")
    m.panel("POST", "/stop/quitar", clave=CLAVE)
    assert m.latido()["parar"] is False
    m.panel("POST", f"/corridas/{cid}/reanudar", clave=CLAVE)
    assert m.vig("/tareas/siguiente", corrida_id=cid)["sesion_id"] == "s1"


def test_pausa_del_panel_llega_en_el_latido(m):
    cid, t = m.tarea_en_marcha()
    assert m.latido(cid, t["id"])["parar"] is False
    m.panel("POST", f"/corridas/{cid}/pausar")
    assert m.latido(cid, t["id"])["parar"] is True


@pytest.mark.parametrize("cambio", [
    {"uso": None}, {"uso": uso(confiable=False)}, {"uso": uso(70)}, {"uso": uso(10, 80)}, {"uso": uso(uso_extra=True)},
    {"uso": uso(leido_en=time.time() - 4000)}, {"uso": uso(50), "topes": {**TOPES, "reserva_semanal": 50}}])
def test_no_entrega_sin_uso_seguro(m, cambio):
    m.latido()
    cid = m.corrida_aprobada()
    m.latido(**cambio)
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None
    assert estado(m, cid)["motivo"]
    m.latido()
    assert m.vig("/tareas/siguiente", corrida_id=cid)


def test_gana_el_limite_mas_estricto(m):
    m.latido(topes={**TOPES, "max_turnos": 7, "max_minutos": 90})
    cid = m.corrida_aprobada(max_minutos=9)
    t = m.vig("/tareas/siguiente", corrida_id=cid)
    assert (t["max_turnos"], t["max_minutos"]) == (7, 9)


def test_fuera_de_horario(m):
    m.latido()
    ahora = time.time()
    from datetime import datetime
    from zoneinfo import ZoneInfo
    f = lambda s: datetime.fromtimestamp(ahora + s, ZoneInfo("America/Mexico_City")).strftime("%H:%M")
    cid = m.corrida_aprobada(horario={"desde": f(7200), "hasta": f(10800)})
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None
    assert "horario" in estado(m, cid)["motivo"]


def test_tarea_perdida_se_retoma_y_al_tercer_intento_falla(m):
    cid, t = m.tarea_en_marcha()
    for intento in range(3):
        with m.base.escribir() as con:
            con.execute("UPDATE tareas SET iniciada=iniciada-200 WHERE id=?", (t["id"],))
        assert m.latido(cid, t["id"])["parar"] is False
        assert estado(m, cid)["tareas"][0]["estado"] == "corriendo"
        m.latido(cid, None)
        assert estado(m, cid)["tareas"][0]["estado"] == ("pausada" if intento < 2 else "fallida")
        siguiente = m.vig("/tareas/siguiente", corrida_id=cid)
        assert siguiente["id"] == t["id"] if intento < 2 else siguiente is None  # el revisor se quedó sin qué revisar


def test_punto_15_el_porcentaje_reparte_tokens(m):
    """Programador 70%, Revisor 30%: quien ya gastó su parte espera mientras el otro tenga pendientes; nada se cancela."""
    m.latido()
    cid = m.corrida_aprobada(tareas=[{"agente": a, "titulo": f"{a} {i}"} for i in (1, 2, 3) for a in ("programador",)]
                             + [{"agente": "revisor", "titulo": f"revisor {i}", "despues_de": []} for i in (1, 2)])
    orden = []
    for tokens in (100, 20, 40, 5, 1):
        t = m.vig("/tareas/siguiente", corrida_id=cid)
        orden.append(t["titulo"])
        m.vig(f"/tareas/{t['id']}/evento", tipo="fin", tokens=tokens)
    # 100/0 → revisor; 100/20 (17% de 30%) → sigue el revisor; 100/60 (62% de 70%) → programador; al final solo queda él.
    assert orden == ["programador 1", "revisor 1", "revisor 2", "programador 2", "programador 3"]
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None and estado(m, cid)["estado"] == "terminada"


def test_punto_15_la_pausada_sale_aunque_ya_gasto_su_parte(m):
    cid, t = m.tarea_en_marcha()
    m.vig(f"/tareas/{t['id']}/evento", tipo="pausa", sesion_id="s1", tokens=900)
    assert m.vig("/tareas/siguiente", corrida_id=cid)["id"] == t["id"]


def test_eventos_invalidos(m):
    m.latido()
    cid = m.corrida_aprobada()
    pendiente = estado(m, cid)["tareas"][0]["id"]
    m.vig(f"/tareas/{pendiente}/evento", 409, tipo="fin")
    m.vig("/tareas/9999/evento", 404, tipo="fin")
    m.vig(f"/tareas/{pendiente}/evento", 422, tipo="aprobar")
    m.vig("/tareas/siguiente", 404, corrida_id=9999)


def test_la_fila_va_una_por_una_y_en_orden(m):
    a, t = m.tarea_en_marcha()
    b, c = m.corrida_aprobada(), m.corrida_aprobada()
    assert [x["id"] for x in m.panel("GET", "/resumen")["fila"]] == [b, c] and estado(m, b)["en_fila"]
    assert m.latido(a, t["id"])["corrida"]["id"] == a
    assert m.vig("/tareas/siguiente", corrida_id=b) is None
    m.panel("POST", f"/corridas/{a}/pausar")
    assert m.latido(a, t["id"])["parar"] is True and estado(m, b)["en_fila"]  # todavía se cierra la tarea de la otra
    m.vig(f"/tareas/{t['id']}/evento", tipo="pausa")
    assert m.latido(a)["corrida"]["id"] == b and not estado(m, b)["en_fila"] and estado(m, c)["en_fila"]
    m.panel("POST", f"/corridas/{a}/reanudar")
    with m.base.escribir() as con:  # se reanudó después de aprobar la otra
        con.execute("UPDATE corridas SET aprobada=aprobada+1 WHERE id=?", (a,))
    assert [x["id"] for x in m.panel("GET", "/resumen")["fila"]] == [c, a]
    assert m.vig("/tareas/siguiente", corrida_id=b)
    m.panel("POST", "/stop")
    assert {estado(m, x)["estado"] for x in (a, b, c)} == {"detenida"}


def test_un_bloqueo_pausa_la_fila(m):
    a, t = m.tarea_en_marcha()
    b = m.corrida_aprobada()
    m.vig(f"/tareas/{t['id']}/evento", tipo="pausa")
    with m.base.escribir() as con:
        con.execute("UPDATE corridas SET activada=activada-120 WHERE id=?", (a,))
    m.latido(a, None, estado="bloqueado", motivo="Dos fallas seguidas")
    m.latido(a)
    assert estado(m, a)["estado"] == "fallida" and estado(m, b)["estado"] == "pausada"
    m.panel("POST", f"/corridas/{b}/reanudar")
    assert m.latido()["corrida"]["id"] == b


def test_no_empieza_cerca_del_tope_de_cinco_horas(m):
    cid, t = m.tarea_en_marcha()
    assert m.latido(cid, t["id"], uso=uso(cinco=75))["parar"] is False  # la que ya corre sigue
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", resultado="Listo")
    m.latido(cid, uso=uso(cinco=70))
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None
    assert "Continúa sola cuando se reinicie, a las" in estado(m, cid)["motivo"]
    m.latido(cid, uso=uso(cinco=1))
    assert m.vig("/tareas/siguiente", corrida_id=cid)["agente"] == "revisor"


def test_sin_saltos_de_estado(m):
    m.latido()
    a = m.corrida_aprobada()
    b = m.panel("POST", "/corridas", 201, objetivo="Dos", perfil="ventas")["id"]
    m.panel("POST", f"/corridas/{a}/aprobar", 409, clave=CLAVE)
    m.panel("POST", f"/corridas/{a}/rechazar", 409)
    assert m.panel("POST", f"/corridas/{b}/rechazar")["rechazada"] is True
    m.panel("POST", f"/corridas/{b}/reanudar", 409, clave=CLAVE)  # nunca se aprobó
    assert m.vig("/tareas/siguiente", corrida_id=b) is None


def envejecer(m, cid):
    with m.base.escribir() as con:
        con.execute("UPDATE corridas SET activada=activada-100 WHERE id=?", (cid,))


def test_bloqueado_falla_la_corrida_y_se_aprueba_otra_vez(m):
    """Punto 1."""
    cid, t = m.tarea_en_marcha()
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin")
    envejecer(m, cid)
    m.latido(cid + 1, None, estado="bloqueado", motivo="otra corrida")
    assert estado(m, cid)["estado"] == "corriendo"
    r = m.latido(cid, None, estado="bloqueado", motivo="Dos fallas seguidas")
    assert (r["corrida"]["id"], r["corrida"]["estado"]) == (cid, "fallida")
    v = m.panel("GET", "/resumen")["vigilante"]
    assert (v["estado"], v["motivo"], v["corrida_id"]) == ("bloqueado", "Dos fallas seguidas", cid)
    assert estado(m, cid)["motivo"] == "El vigilante se bloqueó: Dos fallas seguidas"
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None
    m.panel("POST", f"/corridas/{cid}/reanudar")
    # El vigilante aún no se entera de la aprobación: ese latido no la tumba de nuevo.
    assert m.latido(cid, None, estado="bloqueado")["corrida"]["estado"] == "aprobada"
    m.latido(cid, None, estado="libre")
    assert m.vig("/tareas/siguiente", corrida_id=cid)["agente"] == "revisor"
    m.vig("/latido", 422, estado="inventado")


def test_evento_id_repetido_responde_igual_y_no_cambia_nada(m):
    """Punto 2."""
    cid, t = m.tarea_en_marcha()
    ev = f"/tareas/{t['id']}/evento"
    m.vig(ev, evento_id="e1", tipo="inicio")
    pausa = m.vig(ev, evento_id="e2", tipo="pausa", sesion_id="s1", tokens=5)
    m.vig("/tareas/siguiente", corrida_id=cid)
    antes = estado(m, cid)
    assert m.vig(ev, evento_id="e2", tipo="pausa", sesion_id="s1", tokens=5) == pausa  # sin id la volvería a pausar
    assert estado(m, cid) == antes and antes["tareas"][0]["estado"] == "corriendo"
    fin = m.vig(ev, evento_id="e3", tipo="fin", resultado="uno")
    assert m.vig(ev, evento_id="e3", tipo="fin", resultado="dos") == fin
    t2 = m.vig("/tareas/siguiente", corrida_id=cid)
    m.vig(f"/tareas/{t2['id']}/evento", 409, evento_id="e3", tipo="fin")
    assert estado(m, cid)["tareas"][0]["resultado"] == "uno"


def test_uso_con_nulos(m):
    """Punto 3."""
    nulo = {"usado": None, "reinicia": None}
    vacia = {"leido_en": None, "plan": None, "fuente": "ninguna", "uso_extra": False, "confiable": False,
             "cinco_horas": nulo, "semanal": nulo}
    assert m.latido(uso=vacia, topes=None)["parar"] is False
    assert m.panel("GET", "/resumen")["uso"]["leido_en"] is None
    cid = m.corrida_aprobada()
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None
    m.latido()
    t = m.vig("/tareas/siguiente", corrida_id=cid)
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", uso_antes=vacia, uso_despues=vacia)
    assert estado(m, cid)["consumo_semanal"] == 0


def test_repos_solo_con_nombre(m):
    """Punto 4."""
    m.panel("POST", "/configuracion", tipo="repo", cambio={"nombre": "demo"}, clave=CLAVE)
    m.panel("POST", "/configuracion", tipo="repo", cambio={"nombre": "otro"}, clave=CLAVE)
    m.panel("POST", "/configuracion", tipo="repo", cambio={"nombre": "otro", "activo": False})
    r = m.c.get("/api/vigilante/config", headers={"Authorization": "Bearer " + "v" * 40}).json()
    assert r["repos"] == [{"nombre": "demo"}]
    m.latido()
    cid = m.corrida_aprobada(agentes=[{"agente": "programador", "porcentaje": 100, "repo": "demo"}])
    assert m.vig("/tareas/siguiente", corrida_id=cid)["repo"] == "demo"


def test_archivos_relativos(m):
    """Punto 5."""
    cid, t = m.tarea_en_marcha()
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", archivos=["a/b.md", "/etc/passwd", "../x", "entrega.bundle"])
    assert estado(m, cid)["tareas"][0]["archivos"] == ["a/b.md", "entrega.bundle"]
    t = m.vig("/tareas/siguiente", corrida_id=cid)
    assert m.mcp("agente", t["token_agente"], "entregar", resultado="x", archivos=["/etc/passwd"])[0]


def test_topes_y_modo_de_la_corrida(m):
    """Punto 6."""
    cid = m.corrida_aprobada(reserva_semanal=50, max_turnos=9)
    conf = m.latido()["corrida"]["config"]
    assert conf["topes"] == {"reserva_semanal": 50, "tope_cinco_horas": 80, "max_turnos": 9, "max_minutos": 45}
    assert conf["modo"] == "manual"
    m.latido(uso=uso(50))
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None


def test_suma_lo_gastado_antes_y_despues_de_la_pausa(m):
    cid, t = m.tarea_en_marcha()
    ev = f"/tareas/{t['id']}/evento"
    m.vig(ev, tipo="inicio", uso_antes=uso(10), tokens=0)
    m.mcp("agente", t["token_agente"], "entregar", resultado="x", archivos=["a.md"])
    m.vig(ev, tipo="pausa", uso_despues=uso(12), tokens=100, turnos=3, minutos=2, archivos=[])
    m.vig("/tareas/siguiente", corrida_id=cid)
    m.vig(ev, tipo="inicio", uso_antes=uso(20), tokens=0)
    m.vig(ev, tipo="fin", uso_despues=uso(21), tokens=50, turnos=1, minutos=1, archivos=[])
    x = estado(m, cid)["tareas"][0]
    assert (x["tokens"], x["turnos"], x["minutos"], x["consumo_semanal"]) == (150, 4, 3, 3)
    assert x["archivos"] == ["a.md"]


def test_punto_17_lo_que_el_equipo_no_acepta_no_entra(m):
    acepta = {"modelos": ["sonnet", "opus"], "herramientas": ["Read", "Glob", "Grep", "Write", "Edit"]}
    reparto = [{"agente": "vendedor", "porcentaje": 100}]
    datos = {"objetivo": "x", "perfil": "ventas", "agentes": reparto}
    m.latido(acepta=acepta)
    r = m.panel("POST", "/corridas", 422, objetivo="x", perfil="codigo")
    assert "Bash" in r["detail"] and "Programador" in r["detail"] and "socat" in r["detail"]
    cid = m.panel("POST", "/corridas", 201, **datos)["id"]
    m.latido(acepta={**acepta, "modelos": ["opus"]})
    m.panel("POST", f"/corridas/{cid}/tareas", 422, agente="vendedor", titulo="t", encargo="e")
    m.panel("POST", f"/corridas/{cid}/repetir", 422)
    # Aprobada antes de que el equipo cambiara: espera con el motivo, sin fallas, y sale cuando vuelve a aceptarlo.
    m.panel("POST", f"/corridas/{cid}/aprobar", clave=CLAVE)
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None
    m.latido(cid, acepta={**acepta, "modelos": ["opus"]}, motivo="otro motivo")
    c = m.panel("GET", "/resumen")["corrida"]
    assert c["estado"] == "aprobada" and "«sonnet»" in c["motivo"] and c["tareas"][0]["estado"] == "pendiente"
    m.latido(cid, acepta=acepta)
    assert m.vig("/tareas/siguiente", corrida_id=cid)["modelo"] == "sonnet"
    m.vig("/latido", 422, acepta={"modelos": "sonnet"})


def test_punto_17_un_repo_que_falta_en_el_equipo_no_entra(m):
    todo = {"modelos": ["haiku", "sonnet", "opus"], "herramientas": ["Read", "Glob", "Grep", "Write", "Edit", "Bash"]}
    m.panel("POST", "/configuracion", tipo="repo", cambio={"nombre": "demo"}, clave=CLAVE)
    datos = {"objetivo": "x", "perfil": "codigo", "agentes": [{"agente": "programador", "porcentaje": 100, "repo": "demo"}]}
    m.latido(acepta={**todo, "repos": ["otro"]})
    r = m.panel("POST", "/corridas", 422, **datos)
    assert "repo «demo»" in r["detail"] and "Programador" in r["detail"] and "Acepta: otro" in r["detail"]
    m.panel("POST", "/corridas", 201, objetivo="x", perfil="codigo")  # sin repo no estorba
    m.latido(acepta={**todo, "repos": ["demo"]})
    cid = m.panel("POST", "/corridas", 201, **datos)["id"]
    m.latido(acepta={**todo, "repos": []})
    assert "Acepta: ninguno" in m.panel("POST", f"/corridas/{cid}/repetir", 422)["detail"]
    m.panel("POST", f"/corridas/{cid}/tareas", 422, agente="programador", titulo="t", encargo="e")
    # Aprobada y después falta el repo: espera con el motivo, sin fallas, y sale cuando vuelve.
    m.panel("POST", f"/corridas/{cid}/aprobar", clave=CLAVE)
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None
    c = m.panel("GET", "/resumen")["corrida"]
    assert c["estado"] == "aprobada" and "repo «demo»" in c["motivo"] and c["tareas"][0]["estado"] == "pendiente"
    m.latido(cid, acepta={**todo, "repos": ["demo"]})
    assert m.vig("/tareas/siguiente", corrida_id=cid)["repo"] == "demo"


def test_puntos_24_y_26_la_memoria_llega_se_guarda_y_dice_si_no_hubo_cambios(m):
    m.panel("POST", "/configuracion", tipo="repo", cambio={"nombre": "demo"}, clave=CLAVE)
    datos = {"objetivo": "Mejorar", "perfil": "codigo", "agentes": [{"agente": "programador", "porcentaje": 100, "repo": "demo"}]}
    rechazada = m.panel("POST", "/corridas", 201, **{**datos, "objetivo": "Reescribir"})["id"]
    m.panel("POST", f"/corridas/{rechazada}/rechazar", motivo="No hace falta")
    m.latido()

    def sigue(commit=None, **mas):
        cid = m.panel("POST", "/corridas", 201, **datos, **mas)["id"]
        m.panel("POST", f"/corridas/{cid}/aprobar", clave=CLAVE)
        m.latido()
        return cid, m.vig("/tareas/siguiente", corrida_id=cid, **({"commits": {"demo": commit}} if commit else {}))

    cid, t = sigue()  # un vigilante anterior no manda commits
    assert "Reescribir" in t["memoria"] and "Motivo: No hace falta" in t["memoria"]
    assert estado(m, cid)["tareas"][0]["memoria"] == t["memoria"]
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", resultado="RESULTADO: listo\nCAMBIOS: uno", commit_base="a" * 40)
    m.panel("POST", f"/corridas/{cid}/calificar", sirvio="si", comentario="Bien")
    otra, t = sigue("a" * 40)
    assert t and f"sin cambios desde la corrida {cid}." in t["memoria"]  # avisa, pero no bloquea
    assert "La persona dijo que le sirvió" in t["memoria"] and "Comentario de la persona: Bien" in t["memoria"] and "CAMBIOS: uno" in t["memoria"] and len(t["memoria"]) <= 2500
    assert t["memoria"].index(f"#{cid}") < t["memoria"].index(f"#{rechazada}")
    assert m.vig(f"/tareas/{t['id']}/evento", tipo="fin", resultado="x", commit_base="/ruta rara")["estado"] == "terminada"
    _, t = sigue("b" * 40)
    assert "sin cambios" not in t["memoria"] and "ruta rara" not in t["memoria"]
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin")
    _, t = sigue(comunicacion=False)
    assert "memoria" not in t


def test_punto_17_sin_dato_del_vigilante_no_se_comprueba(m):
    m.latido()
    m.panel("POST", "/corridas", 201, objetivo="x", perfil="codigo")
    # Un vigilante anterior informa modelos y herramientas, pero no los repos.
    m.panel("POST", "/configuracion", tipo="repo", cambio={"nombre": "demo"}, clave=CLAVE)
    m.latido(acepta={"modelos": ["haiku", "sonnet", "opus"],
                     "herramientas": ["Read", "Glob", "Grep", "Write", "Edit", "Bash"]})
    m.panel("POST", "/corridas", 201, objetivo="x", perfil="codigo",
            agentes=[{"agente": "programador", "porcentaje": 100, "repo": "demo"}])
