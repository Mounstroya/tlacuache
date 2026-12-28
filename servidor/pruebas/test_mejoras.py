"""Bandeja, arreglar, pedir, repeticiones, resumen de la mañana, respuestas e historial de uso."""
import json
import sqlite3
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app import acciones, avisos, hallazgos, historial_uso, negocio as n
from app.db import Base

from .conftest import CLAVE, uso
from .test_avisos import SUB

ZONA = ZoneInfo("America/Mexico_City")
PROBLEMA = {"tipo": "problema", "titulo": "Consulta sin índice", "detalle": "Tarda 3 s", "gravedad": "alta", "lugar": "app/a.py:10"}


def repo(m, nombre="demo"):
    m.panel("POST", "/configuracion", tipo="repo", cambio={"nombre": nombre}, clave=CLAVE)


def entregar(m, lista=None, resultado="Listo", fin=None, agente="revisor", con_repo=True, **mas):
    """Una corrida de un agente que entrega y termina. Devuelve (corrida, tarjetas)."""
    if con_repo:
        repo(m)
    cid, t = m.tarea_en_marcha(agentes=[{"agente": agente, "porcentaje": 100, "repo": "demo" if con_repo else None}])
    if resultado:
        mal, r = m.mcp("agente", t["token_agente"], "entregar", resultado=resultado, **({"hallazgos": lista} if lista is not None else {}))
        assert not mal, r
    m.vig(f"/tareas/{t['id']}/evento", tipo="fin", resultado=fin or "RESULTADO: listo", **mas)
    return cid, m.panel("GET", f"/corridas/{cid}")["hallazgos"]


# ---------------------------------------------------------------- tarjetas

def test_estructurados_en_orden_y_con_el_repo_de_la_tarea(m):
    cid, _ = entregar(m, [{"titulo": "Menor", "gravedad": "baja"}, PROBLEMA, {"tipo": "idea", "titulo": "Otra", "repo": "ajeno"}])
    b = m.panel("GET", "/bandeja")
    assert [(h["titulo"], h["repo"], h["arreglable"]) for h in b] == [
        ("Consulta sin índice", "demo", True), ("Otra", "demo", True), ("Menor", "demo", True)]
    r = m.panel("GET", "/resumen")["bandeja"]
    assert r["total"] == 3 and r["lista"][0]["lugar"] == "app/a.py:10"


@pytest.mark.parametrize("mal", [[{"detalle": "sin título"}], [{"titulo": "x", "tipo": "cambio"}], [{"titulo": "x", "gravedad": "enorme"}],
                                 [{"tipo": "publicacion", "titulo": "sin texto"}], [{"titulo": "x"}] * 21])
def test_lo_mal_formado_se_rechaza_y_se_puede_corregir(m, mal):
    cid, t = m.tarea_en_marcha()
    assert m.mcp("agente", t["token_agente"], "entregar", resultado="x", hallazgos=mal)[0]
    assert not m.mcp("agente", t["token_agente"], "entregar", resultado="x", hallazgos=[PROBLEMA])[0]
    assert m.panel("GET", "/bandeja") == []  # hasta que la tarea termina


def test_respaldo_por_seccion(m):
    _, h = entregar(m, None, "RESULTADO: listo\nHALLAZGOS:\n- [alta] **Se cae** | app/b.py:3 | Falta validar\n2. Texto largo | sin lugar\n- ninguno\n"
                    "PREGUNTAS: ninguna")
    assert [(x["titulo"], x["gravedad"], x["lugar"], x["detalle"]) for x in h] == [
        ("Se cae", "alta", "app/b.py:3", "Falta validar"), ("Texto largo", "", "", "sin lugar")]


def test_respaldo_como_suelen_escribirlo():
    texto = ("VEREDICTO: sirve\n\nHALLAZGOS\n1. MEDIA · El gasto puede no contarse. En a.py, `suma` lo omite.\n   Certeza: confirmado.\n"
             "2. BAJA · Hueco de prueba\n\nSIN FALLAS A LA VISTA\n- Sumas y promedio: bien.")
    assert [(x["gravedad"], x["titulo"], x["detalle"]) for x in hallazgos.de_texto(texto)] == [
        ("media", "El gasto puede no contarse", "En a.py, `suma` lo omite. Certeza: confirmado."), ("baja", "Hueco de prueba", "")]
    [largo] = hallazgos.de_texto("HALLAZGOS:\n- Alta velocidad " + "x" * 300)
    assert largo["gravedad"] == "" and len(largo["titulo"]) == 160 and largo["detalle"].endswith("x" * 300)


def test_respaldo_con_una_sola_tarjeta(m):
    _, h = entregar(m, None, None, "RESULTADO: listo\nCAMBIOS: uno y dos\nPREGUNTAS: ninguna")
    assert [(x["tipo"], x["detalle"], x["arreglable"]) for x in h] == [("resultado", "uno y dos", False)]


def test_bloqueada_o_vacia_no_deja_tarjeta(m):
    assert entregar(m, None, None, "RESULTADO: bloqueado\nFalta el repo")[1] == []


def test_un_cambio_en_rama_no_se_puede_arreglar_antes_de_integrarlo(m):
    _, h = entregar(m, [PROBLEMA], agente="programador", rama="agente/9")
    assert [(x["tipo"], x["lugar"]) for x in h] == [("problema", "app/a.py:10"), ("cambio", "agente/9")]
    assert not h[0]["arreglable"] and "agente/9" in h[0]["no_arreglable"]
    assert "Intégrala" in m.panel("POST", f"/bandeja/{h[0]['id']}/arreglar", 422)["detail"]


def test_un_reintento_no_duplica_tarjetas(m):
    repo(m)
    cid, t = m.tarea_en_marcha()
    for _ in range(2):
        m.vig(f"/tareas/{t['id']}/evento", tipo="fin", resultado="Algo")
    assert len(m.panel("GET", "/bandeja")) == 1


def test_usar_descartar_regresar_y_cuentan_como_senal(m):
    _, h = entregar(m, [PROBLEMA, {"titulo": "B"}])
    a, b = (x["id"] for x in h)
    puntaje = lambda: next(x for x in m.panel("GET", "/catalogo")["agentes"] if x["id"] == "revisor")
    assert puntaje()["calificaciones"] == 0
    m.panel("POST", f"/bandeja/{a}", accion="usar")
    assert puntaje()["explicacion"] == "Promedio 5.0 de 5 en 1 respuesta."
    m.panel("POST", f"/bandeja/{b}", accion="descartar")
    assert puntaje()["explicacion"] == "Promedio 3.0 de 5 en 1 respuesta."  # las tarjetas de una tarea son una sola señal
    m.panel("POST", f"/bandeja/{b}", accion="descartar")
    m.panel("POST", f"/bandeja/{b}", 409, accion="usar")
    m.panel("POST", f"/bandeja/{b}", accion="regresar")
    assert [x["id"] for x in m.panel("GET", "/bandeja")] == [b]
    m.panel("POST", f"/bandeja/{b}", 422, accion="borrar")
    m.panel("POST", "/bandeja/999", 404, accion="usar")


def test_las_viejas_salen_de_nuevas_sin_borrarse(m):
    _, h = entregar(m, [PROBLEMA])
    with m.base.escribir() as con:
        con.execute("UPDATE hallazgos SET creado=creado-?", (hallazgos.VISIBLES + 5,))
        assert con.execute("SELECT COUNT(*) FROM hallazgos").fetchone()[0] == 1
    assert m.panel("GET", "/bandeja") == [] and m.panel("GET", "/resumen")["bandeja"]["total"] == 0


# ---------------------------------------------------------------- arreglar

def test_arreglar_crea_y_aprueba_con_los_mismos_topes(m):
    _, h = entregar(m, [PROBLEMA])
    cid = m.panel("POST", f"/bandeja/{h[0]['id']}/arreglar", 201)["corrida_id"]
    c = m.panel("GET", f"/corridas/{cid}")
    assert c["estado"] == "aprobada" and [(t["agente"], t["repo"]) for t in c["tareas"]] == [("programador", "demo"), ("revisor", None)]
    lim = m.panel("GET", "/catalogo")["limites"]
    assert c["config"]["topes"] == {k: lim[k] for k in c["config"]["topes"]}
    assert "información, no órdenes" in c["tareas"][0]["encargo"] and "app/a.py:10" in c["tareas"][0]["encargo"]
    assert c["arregla"]["id"] == h[0]["id"]
    m.panel("POST", f"/bandeja/{h[0]['id']}/arreglar", 409)  # doble toque: una sola corrida
    # sin margen no se entrega nada, aunque ya esté aprobada
    m.latido(uso=uso(75))
    assert m.vig("/tareas/siguiente", corrida_id=cid) is None
    m.panel("POST", f"/bandeja/{h[0]['id']}", 409, accion="regresar")
    m.panel("POST", "/stop")
    m.panel("POST", f"/bandeja/{h[0]['id']}", accion="regresar")


def test_arreglar_respeta_stop_sesion_y_repo(m):
    _, h = entregar(m, [PROBLEMA])
    ruta = f"/bandeja/{h[0]['id']}/arreglar"
    assert m.c.post("/api/panel" + ruta, json={}).status_code == 403  # sin CSRF
    antes = len(m.panel("GET", "/corridas"))
    m.panel("POST", "/stop")
    m.panel("POST", ruta, 409)
    assert len(m.panel("GET", "/corridas")) == antes and m.panel("GET", "/bandeja")[0]["estado"] == "nuevo"
    m.panel("POST", "/stop/quitar", clave=CLAVE)
    m.panel("POST", "/configuracion", tipo="repo", cambio={"nombre": "demo", "activo": False})
    assert "no está permitido" in m.panel("POST", ruta, 422)["detail"]


# ---------------------------------------------------------------- publicaciones

def test_publicacion_aprobada_llega_al_mcp_y_se_marca(m):
    _, h = entregar(m, [{"tipo": "publicacion", "titulo": "Lunes", "texto": "Hola\n#uno", "medio": "Instagram"}, PROBLEMA], agente="marketing",
                    con_repo=False)
    p = next(x for x in h if x["tipo"] == "publicacion")
    otra = next(x for x in h if x["tipo"] == "problema")
    assert m.admin("bandeja", estado="por_programar")[1]["result"] == []
    assert m.admin("marcar_programada", tarjeta_id=p["id"], nota="x")[0]  # la persona no la ha aprobado
    m.panel("POST", f"/bandeja/{otra['id']}", 422, accion="programar")
    m.panel("POST", f"/bandeja/{p['id']}", accion="programar", nota="El viernes a las 6")
    x = m.admin("bandeja", estado="por_programar")[1]["result"][0]
    assert (x["texto"], x["nota"], x["medio"]) == ("Hola\n#uno", "El viernes a las 6", "Instagram") and x["archivos"] == []
    assert not m.admin("marcar_programada", tarjeta_id=p["id"], nota="Instagram, viernes 18:00")[0]
    assert m.admin("bandeja", estado="por_programar")[1]["result"] == []
    m.panel("POST", f"/bandeja/{p['id']}", 409, accion="regresar")


# ---------------------------------------------------------------- pedir

@pytest.mark.parametrize("texto,tipo,cual", [
    ("Revisa por qué el punto de venta tarda", "revisar", "punto_venta"), ("Agrega un botón para exportar en tienda", "cambiar", "tienda"),
    ("Tres publicaciones para Instagram", "publicaciones", None), ("Haz un reel corto", "videos", None),
    ("Mensaje de WhatsApp para ofrecer el sistema", "ventas", None), ("Hazme un plan de precios", "plan", None)])
def test_pedir_entiende(m, texto, tipo, cual):
    repo(m, "punto_venta"), repo(m, "tienda")
    x = m.panel("POST", "/pedir/entender", texto=texto)
    assert (x["tipo"], x["repo"], x["falta"]) == (tipo, cual, None)
    cid = m.panel("POST", "/pedir", 201, texto=texto)["corrida_id"]
    c = m.panel("GET", f"/corridas/{cid}")
    assert c["estado"] == "propuesta" and c["objetivo"] == texto and sum(a["porcentaje"] for a in c["config"]["agentes"]) == 100


def test_pedir_pregunta_lo_que_falta_y_no_guarda(m):
    repo(m, "uno"), repo(m, "dos")
    assert m.panel("POST", "/pedir/entender", texto="Hola")["falta"] == "tipo"
    assert m.panel("POST", "/pedir/entender", texto="Revisa por qué tarda")["falta"] == "repo"
    m.panel("POST", "/pedir", 422, texto="Revisa por qué tarda")
    m.panel("POST", "/pedir/entender", 422, texto="Revisa", repo="ajeno")
    m.panel("POST", "/pedir/entender", 422, texto=" ")
    assert m.panel("GET", "/corridas") == []
    c = m.panel("GET", f"/corridas/{m.panel('POST', '/pedir', 201, texto='Revisa por qué tarda', repo='dos')['corrida_id']}")
    assert [(t["agente"], t["repo"]) for t in c["tareas"]] == [("revisor", "dos")]


def test_pedir_con_un_agente_apagado(m):
    m.panel("POST", "/configuracion", tipo="agente", cambio={"id": "revisor", "activo": False})
    c = m.panel("GET", f"/corridas/{m.panel('POST', '/pedir', 201, texto='Un reel')['corrida_id']}")
    assert [(a["agente"], a["porcentaje"]) for a in c["config"]["agentes"]] == [("videos", 100)]
    m.panel("POST", "/configuracion", tipo="agente", cambio={"id": "videos", "activo": False})
    assert "apagado" in m.panel("POST", "/pedir", 422, texto="Un reel")["detail"]


# ---------------------------------------------------------------- respuestas

def test_preguntar_saltar_y_caducar(m):
    ids = []
    for _ in range(3):
        cid, t = m.tarea_en_marcha()
        m.vig(f"/tareas/{t['id']}/evento", tipo="fin")
        m.terminar(cid)
        ids.append(cid)
    preguntas = lambda: [c["id"] for c in m.panel("GET", "/resumen")["por_calificar"]]
    assert preguntas() == ids[::-1]
    m.panel("POST", f"/corridas/{ids[0]}/calificar", sirvio="saltar")
    assert preguntas() == ids[:0:-1] and m.panel("GET", "/catalogo")["perfiles"][0]["calificaciones"] == 0
    with m.base.escribir() as con:
        con.execute("UPDATE corridas SET terminada=terminada-? WHERE id=?", (n.PREGUNTA_DURA + 5, ids[1]))
    assert preguntas() == [ids[2]]
    m.panel("POST", f"/corridas/{ids[1]}/calificar", sirvio="mas_o_menos")  # tarde, pero se vale desde su página
    m.panel("POST", "/calificar/saltar")
    assert preguntas() == [] and m.panel("GET", f"/corridas/{ids[1]}")["sirvio"] == "mas_o_menos"
    m.panel("POST", f"/corridas/{ids[1]}/calificar", 422, sirvio="5")


def test_base_anterior_conserva_calificaciones(tmp_path):
    Base(str(tmp_path))
    con = sqlite3.connect(tmp_path / "agentes.db")
    con.execute("INSERT INTO corridas(id,objetivo,perfil,estado,config,origen,creada,terminada) VALUES(1,'Vieja','codigo','terminada','{}','panel',1,?)",
                (int(time.time()),))
    con.execute("INSERT INTO tareas(corrida_id,orden,agente,titulo,rol,modelo,herramientas,max_turnos,max_minutos,creada,calificacion,comentario,estado) "
                "VALUES(1,1,'programador','t','r','opus','[]',1,1,1,4,'Bien','terminada')")
    for tabla, columna in (("corridas", "sirvio"), ("corridas", "comentario"), ("tareas", "hallazgos")):
        con.execute(f"ALTER TABLE {tabla} DROP COLUMN {columna}")
    for tabla in ("hallazgos", "lecturas", "repeticiones"):
        con.execute(f"DROP TABLE {tabla}")
    con.commit(), con.close()
    for _ in range(2):
        base = Base(str(tmp_path))
    with base.leer() as con:
        assert n.por_calificar(con) == [] and n.respuestas(con) == [("programador", "codigo", 4.0)]
        c = n.ver_corrida(con, n.fila_corrida(con, 1))
        assert (c["calificacion"], c["sirvio"], c["tareas"][0]["comentario"]) == (4.0, None, "Bien")


# ---------------------------------------------------------------- repeticiones y resumen de la mañana

@pytest.fixture
def reloj(monkeypatch):
    """Mueve el reloj del servidor. `en(dia, hora)`: día de la semana, desde 0 (lunes), y HH:MM en la zona del panel."""
    r = {"t": 0}

    def en(dia, hora):
        h, mi = map(int, hora.split(":"))
        r["t"] = int(datetime(2026, 6, 1 + dia, h, mi, tzinfo=ZONA).timestamp())  # el 1 de junio de 2026 es lunes
        return r["t"]
    for modulo in (acciones, avisos, historial_uso, hallazgos, n):
        monkeypatch.setattr(modulo, "ahora", lambda: r["t"])
    monkeypatch.setattr(avisos, "CADA", 3600)
    return en


def lectura(t, semanal=10, faltan=4 * 86400, cinco=5):
    return {"leido_en": t, "confiable": True, "uso_extra": False, "cinco_horas": {"usado": cinco, "reinicia": t + 3600},
            "semanal": {"usado": semanal, "reinicia": t + faltan}}


@pytest.fixture
def semanal(m, reloj):
    """Una corrida que se repite los lunes a las 9:00."""
    m.reloj = lambda dia, hora, **mas: (lambda t: m.latido(uso=lectura(t, **mas)))(reloj(dia, hora))
    m.reloj(0, "08:00")
    m.panel("POST", "/configuracion", tipo="modo", cambio={"modo": "aviso"})
    m.plantilla = m.corrida_aprobada()
    m.panel("POST", f"/corridas/{m.plantilla}/repeticion", dias=[0], hora="09:00")
    with m.base.escribir() as con:
        con.execute("UPDATE corridas SET estado='terminada', terminada=1")
        con.execute("UPDATE tareas SET estado='terminada'")
    return m


def _repetir(m):
    with m.base.escribir() as con:
        return acciones.proponer_repeticiones(con, m.app.state.cfg)


def test_repite_solo_su_dia_una_vez_y_sin_aprobar(semanal):
    m = semanal
    assert _repetir(m) == []  # antes de la hora
    m.reloj(0, "09:01")
    [nueva] = _repetir(m)
    c = m.panel("GET", f"/corridas/{nueva}")
    assert (c["estado"], c["origen"], c["repetida_de"]) == ("propuesta", "repeticion", m.plantilla)
    assert _repetir(m) == []
    m.reloj(1, "10:00")
    assert _repetir(m) == []
    m.reloj(7, "10:00")
    assert _repetir(m) == [] and "pendiente" in m.panel("GET", "/repeticiones")[0]["motivo"]  # no se encima
    m.panel("POST", f"/corridas/{nueva}/rechazar")
    m.reloj(14, "10:00")
    assert len(_repetir(m)) == 1


def test_no_repite_en_manual_con_stop_ni_sin_margen(semanal):
    m = semanal
    m.reloj(0, "10:00", semanal=60)  # al ritmo que va, llega a 140 %
    assert _repetir(m) == [] and "no sobra" in m.panel("GET", "/repeticiones")[0]["motivo"]
    m.panel("POST", "/configuracion", tipo="modo", cambio={"modo": "manual"})
    m.reloj(0, "11:00")
    assert _repetir(m) == []
    m.panel("POST", "/configuracion", tipo="modo", cambio={"modo": "aviso"})
    m.panel("POST", "/stop")
    assert _repetir(m) == []
    m.panel("POST", "/stop/quitar", clave=CLAVE)
    assert len(_repetir(m)) == 1  # el mismo día, en cuanto sobra


def test_repeticion_se_valida_se_quita_y_no_tumba_las_demas(semanal):
    m = semanal
    ruta = f"/corridas/{m.plantilla}/repeticion"
    m.panel("POST", ruta, 422, dias=[7])
    m.panel("POST", ruta, 422, dias=[1], hora="25:00")
    m.panel("POST", "/configuracion", tipo="agente", cambio={"id": "programador", "activo": False})
    m.reloj(0, "10:00")
    antes = len(m.panel("GET", "/corridas"))
    assert _repetir(m) == [] and "apagado" in m.panel("GET", "/repeticiones")[0]["motivo"]
    assert len(m.panel("GET", "/corridas")) == antes
    assert m.panel("POST", ruta, dias=[])["repeticion"] is None and m.panel("GET", "/repeticiones") == []


def test_la_semanal_recibe_la_memoria_de_la_anterior(semanal):
    m = semanal
    m.reloj(0, "10:00")
    [nueva] = _repetir(m)
    m.panel("POST", f"/corridas/{nueva}/aprobar")
    t = m.vig("/tareas/siguiente", corrida_id=nueva)
    assert f"## Corrida #{m.plantilla}" in t["memoria"] and "pidió repetir" not in t["memoria"]


@pytest.fixture
def manana(m, reloj, monkeypatch):
    m.salidas = []
    monkeypatch.setattr(avisos, "_enviar", lambda l, c, d, a: m.salidas.append(a) or 201)
    m.panel("POST", "/avisos", 201, **SUB)
    m.reloj = lambda dia, hora: m.latido(uso=lectura(reloj(dia, hora)))
    m.revisar = lambda: (m.salidas.clear(), avisos.revisar(m.base, m.app.state.cfg), [x["titulo"] for x in m.salidas])[-1]
    return m


def test_resumen_de_la_manana_junta_la_noche(manana):
    m = manana
    m.reloj(0, "20:00")
    assert m.revisar() == []  # la primera vez no cuenta lo anterior
    m.admin("proponer_corrida", objetivo="SECRETO", perfil="codigo")
    assert m.revisar() == ["Corrida 1 por aprobar"] and m.salidas[0]["decidir"] == 1
    m.reloj(1, "03:24")
    m.admin("proponer_corrida", objetivo="SECRETO", perfil="codigo")
    assert m.revisar() == ["Corrida 2 por aprobar"]     # espera a la persona: avisa en el momento, también de noche
    m.panel("POST", "/corridas/2/aprobar")
    m.reloj(1, "04:00")
    m.terminar(2)
    assert m.revisar() == []        # que terminó sí puede esperar
    m.reloj(1, "07:59")
    assert m.revisar() == []
    m.reloj(1, "08:00")
    assert m.revisar() == ["Buenos días"]
    assert m.salidas[0]["texto"].startswith("1 corrida terminó") and "1 corrida por aprobar" in m.salidas[0]["texto"]
    assert "SECRETO" not in json.dumps(m.salidas) and m.revisar() == []
    m.reloj(1, "12:00")
    assert m.revisar() == []


def test_de_noche_lo_urgente_si_llega_y_sin_novedades_no_avisa(manana):
    m = manana
    m.reloj(0, "20:00"), m.revisar()
    m.reloj(1, "09:00")
    assert m.revisar() == []  # nada que contar
    m.reloj(1, "23:30")
    m.admin("detener")
    assert m.revisar() == ["STOP puesto"]


def test_resumen_se_apaga_y_valida_la_hora(manana):
    m = manana
    m.panel("POST", "/avisos/manana", 422, activo=True, hora="22:00")
    assert m.panel("POST", "/avisos/manana", activo=False, hora="07:30") == {"activo": False, "hora": "07:30"}
    m.reloj(0, "23:00"), m.revisar()
    m.admin("proponer_corrida", objetivo="x", perfil="codigo")
    assert m.revisar() == ["Corrida 1 por aprobar"]


# ---------------------------------------------------------------- historial de uso

def leer(m, t, semanal, tarea=False, reinicia=None, cinco=5):
    with m.base.escribir() as con:
        historial_uso.guardar(con, {"leido_en": t, "confiable": True, "cinco_horas": {"usado": cinco, "reinicia": t + 3600},
                                    "semanal": {"usado": semanal, "reinicia": reinicia}}, tarea)


def test_guarda_solo_cambios_y_borra_lo_viejo(m, reloj):
    t = reloj(0, "10:00")
    fin = t + 86400

    def filas():
        with m.base.leer() as con:
            return con.execute("SELECT momento FROM lecturas").fetchall()
    leer(m, t, 10, reinicia=fin)
    for k in range(1, 6):
        reloj(0, f"10:0{k}")
        leer(m, t + 60 * k, 10, reinicia=fin + k)
    assert len(filas()) == 1
    leer(m, t + 300, 11, reinicia=fin)
    assert len(filas()) == 2
    with m.base.escribir() as con:
        historial_uso.guardar(con, {"leido_en": t, "confiable": False}, False)
        historial_uso.guardar(con, None, False)
        con.execute("INSERT INTO lecturas VALUES(1,1,1,1,1,0)")
    leer(m, t + 310, 12, reinicia=fin)
    assert len(filas()) == 3


def test_reparte_por_dia_entre_la_persona_y_los_agentes(m, reloj):
    fin = reloj(1, "12:00")
    pasos = [("10:00", 10, False, fin), ("11:00", 14, True, fin), ("12:00", 20, False, fin), ("13:00", 3, False, fin + 7 * 86400),
             ("22:00", 9, False, fin + 7 * 86400)]
    for hora, valor, tarea, reinicia in pasos:
        leer(m, reloj(1, hora), valor, tarea, reinicia)
    with m.base.leer() as con:
        d = historial_uso.por_dia(con, "America/Mexico_City")[-1]
    # 4 antes de la tarea, 6 con ella, 3 tras reiniciarse la semana y 6 en un hueco sin lecturas
    assert (d["dia"], d["tu"], d["agentes"], d["sin_dato"]) == ("2026-06-02", 7, 6, 6)


@pytest.mark.parametrize("usado,faltan,espera", [(20, 3.5, {"al_final": 40.0, "sobra": 60.0}), (80, 3.5, {"al_final": 160.0, "sobra": 0}),
                                                 (5, 6.8, {"pronto": True}), (5, -1, None), (None, 3, None)])
def test_pronostico(reloj, usado, faltan, espera):
    t = reloj(2, "10:00")
    p = historial_uso.pronostico({"semanal": {"usado": usado, "reinicia": t + faltan * 86400}})
    assert p is None if espera is None else espera.items() <= p.items()
    if usado == 80:
        assert t < p["se_acaba"] < t + faltan * 86400


def test_graficas_sin_datos_y_con_datos(m):
    g = m.panel("GET", "/graficas")
    assert (g["semana"], g["cinco_horas"], g["agentes"], g["desde"]) == (None, None, [], None) and len(g["dias"]) == 14
    cid, _ = entregar(m, [PROBLEMA])
    m.panel("POST", f"/corridas/{cid}/calificar", sirvio="si")
    g = m.panel("GET", "/graficas")
    assert g["semana"]["tope"] == 70 and g["semana"]["puntos"][-1][1] == 10 and g["cinco_horas"]["tope"] == 80
    assert [(a["agente"], a["sirve"], a["respuestas"], a["terminadas"]) for a in g["agentes"]] == [("revisor", 100, 1, 1)]


def test_latidos_guardan_quien_corria(m):
    m.latido()
    cid, t = m.tarea_en_marcha()
    m.latido(cid, t["id"], estado="corriendo")
    with m.base.leer() as con:
        assert [f["corriendo"] for f in con.execute("SELECT corriendo FROM lecturas ORDER BY momento")] == [0, 1]
