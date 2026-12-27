"""Punto 16: orden de las tareas."""
import random

import pytest

from .conftest import CLAVE

P, R = "programador", "revisor"


def tarea(agente, titulo, *despues, **mas):
    return {"agente": agente, "titulo": titulo, **({"despues_de": list(despues)} if despues else {}), **mas}


def ver(m, cid):
    return {t["titulo"]: t for t in m.panel("GET", f"/corridas/{cid}")["tareas"]}


def sigue(m, cid):
    return m.vig("/tareas/siguiente", corrida_id=cid)


def cerrar(m, t, tipo="fin", **mas):
    m.vig(f"/tareas/{t['id']}/evento", tipo=tipo, **mas)


def abrir_corrida(m, *tareas):
    m.latido()
    return m.corrida_aprobada(tareas=list(tareas))


def test_el_revisor_va_al_final_aunque_este_primero_y_el_reparto_lo_favorezca(m):
    cid = abrir_corrida(m, tarea(R, "R"), tarea(P, "A"), tarea(P, "B"))
    assert [x["titulo"] for x in ver(m, cid)["R"]["espera_a"]] == ["A", "B"]
    a = sigue(m, cid)
    assert a["titulo"] == "A"
    cerrar(m, a, tokens=1000)  # el programador ya gastó su parte y el revisor nada
    assert [x["titulo"] for x in m.panel("GET", "/resumen")["corrida"]["tareas"][0]["espera_a"]] == ["B"]
    b = sigue(m, cid)
    assert b["titulo"] == "B"
    cerrar(m, b)
    r = sigue(m, cid)
    assert r["titulo"] == "R" and r["entregas_previas"] == [a["id"], b["id"]]


def test_dependencia_fallida_sale_con_lo_que_haya(m):
    cid = abrir_corrida(m, tarea(P, "A"), tarea(P, "B"), tarea(R, "R"))
    cerrar(m, sigue(m, cid), "error", error="x")
    b = sigue(m, cid)
    cerrar(m, b)
    r = sigue(m, cid)
    assert r["entregas_previas"] == [b["id"]] and "NO TERMINARON BIEN\\n- A" in r["instrucciones"].replace("\n", "\\n")


def test_sin_ninguna_entrega_se_cancela_en_cadena_sin_gastar(m):
    cid = abrir_corrida(m, tarea(P, "A"), tarea(P, "B", 1), tarea(P, "C", 2), tarea(P, "Libre"), tarea(R, "R", 3))
    cerrar(m, sigue(m, cid), "error", error="x")
    v = ver(m, cid)
    assert [v[k]["estado"] for k in ("B", "C", "R", "Libre")] == ["cancelada"] * 3 + ["pendiente"]
    assert v["B"]["error"] and v["B"]["tokens"] == 0
    cerrar(m, sigue(m, cid))
    assert m.panel("GET", f"/corridas/{cid}")["estado"] == "terminada"


def test_se_rechazan_ciclos_y_tareas_ajenas(m):
    for tareas in ([tarea(P, "A", 2), tarea(P, "B", 1)], [tarea(P, "A", 1)], [tarea(P, "A", 3), tarea(P, "B", 1), tarea(P, "C", 2)],
                   [tarea(P, "A", 2), tarea(R, "R")],  # el revisor ya espera a A por defecto
                   [tarea(P, "A", 9)], [tarea(P, "A", 0)], [tarea(P, "A", True)], [tarea(P, "A", "1")],
                   [{"agente": P, "titulo": "A", "despues_de": 1}]):
        m.panel("POST", "/corridas", 422, objetivo="x", perfil="codigo", tareas=tareas)
        assert m.admin("proponer_corrida", objetivo="x", perfil="codigo", tareas=tareas)[0]
    assert m.panel("GET", "/corridas") == []
    c = m.panel("POST", "/corridas", 201, objetivo="x", perfil="codigo")
    otra = m.panel("POST", "/corridas", 201, objetivo="x", perfil="codigo")
    ruta, datos = f"/corridas/{c['id']}/tareas", {"agente": P, "titulo": "N", "encargo": "x"}
    m.panel("POST", ruta, 422, **datos, despues_de=[otra["tareas"][0]["id"]])
    m.panel("POST", ruta, 422, **datos, despues_de=[c["tareas"][1]["id"]])  # ciclo con el revisor
    assert len(m.panel("GET", f"/corridas/{c['id']}")["tareas"]) == 2


def test_arreglar_despues_de_revisar_se_puede_si_se_indica(m):
    cid = abrir_corrida(m, tarea(P, "A"), tarea(R, "R", 1), tarea(P, "Arreglo", 2))
    orden = []
    while t := sigue(m, cid):
        orden.append(t["titulo"])
        cerrar(m, t, tokens=500)
    assert orden == ["A", "R", "Arreglo"]


def test_la_pausada_conserva_la_prioridad_y_los_demas_la_esperan(m):
    cid = abrir_corrida(m, tarea(P, "A"), tarea(P, "B", 1), tarea(R, "Libre", despues_de=[]))
    a = sigue(m, cid)
    cerrar(m, a, "pausa", sesion_id="s1", tokens=900)
    assert ver(m, cid)["B"]["espera_a"] == [{"id": a["id"], "titulo": "A"}]
    otra = sigue(m, cid)
    assert (otra["id"], otra["sesion_id"]) == (a["id"], "s1")
    m.panel("POST", "/stop")
    cerrar(m, otra, "pausa", sesion_id="s1")
    m.panel("POST", "/stop/quitar", clave=CLAVE)
    m.panel("POST", f"/corridas/{cid}/reanudar", clave=CLAVE)
    assert sigue(m, cid)["id"] == a["id"]


def test_reparto_agotado_no_atora(m):
    """Solo puede salir la de quien ya gastó su parte; el otro tiene pendientes, pero esperan."""
    cid = abrir_corrida(m, tarea(P, "A"), tarea(P, "B", 1), tarea(R, "R", 2))
    cerrar(m, sigue(m, cid), tokens=10_000)
    b = sigue(m, cid)
    assert b["titulo"] == "B"
    cerrar(m, b, tokens=10_000)
    assert sigue(m, cid)["titulo"] == "R"


def test_ningun_orden_valido_atora_una_corrida(m):
    """Corridas al azar: siempre acaban, y nadie sale antes que las tareas que espera."""
    azar = random.Random(16)
    for _ in range(25):
        n = azar.randint(2, 8)
        tareas = [tarea(azar.choice((P, R)), str(i), despues_de=azar.sample(range(1, i), azar.randint(0, min(3, i - 1))))
                  for i in range(1, n + 1)]
        for t in tareas:
            if t["agente"] == R and all(int(o["titulo"]) < int(t["titulo"]) or o["agente"] == R for o in tareas):
                del t["despues_de"]  # orden por defecto
        cid = abrir_corrida(m, *tareas)
        for _ in range(60):
            t = sigue(m, cid)
            if not t:
                break
            assert t["id"] not in [x["id"] for v in ver(m, cid).values() for x in v["espera_a"] if v["id"] == t["id"]]
            antes = ver(m, cid)
            for k in antes[t["titulo"]]["despues_de"] or []:
                assert next(v["estado"] for v in antes.values() if v["id"] == k) in ("terminada", "fallida", "cancelada")
            cerrar(m, t, azar.choice(("fin", "fin", "error", "pausa")), tokens=azar.randint(0, 900))
        assert m.panel("GET", f"/corridas/{cid}")["estado"] in ("terminada", "fallida")


def test_repetir_conserva_las_dependencias(m):
    c = m.panel("POST", "/corridas", 201, objetivo="x", perfil="codigo", tareas=[
        tarea(P, "Sobra"), tarea(P, "A"), tarea(R, "R", 2), tarea(P, "Arreglo", 1, 3), tarea(R, "Ya", despues_de=[])])
    m.panel("DELETE", f"/corridas/{c['id']}/tareas/{c['tareas'][0]['id']}")  # los ids y las posiciones ya no coinciden
    r = m.panel("POST", f"/corridas/{c['id']}/repetir", 201)
    v = {t["titulo"]: t for t in r["tareas"]}
    assert v["A"]["despues_de"] is None and v["Ya"]["despues_de"] == []
    assert v["R"]["despues_de"] == [v["A"]["id"]] and v["Arreglo"]["despues_de"] == [v["R"]["id"]]


def test_quitar_la_unica_que_esperaba_vuelve_al_orden_por_defecto(m):
    c = m.panel("POST", "/corridas", 201, objetivo="x", perfil="codigo", tareas=[tarea(P, "A"), tarea(P, "B"), tarea(R, "R", 1)])
    d = m.panel("DELETE", f"/corridas/{c['id']}/tareas/{c['tareas'][0]['id']}")
    r = d["tareas"][1]
    assert r["despues_de"] is None and [x["titulo"] for x in r["espera_a"]] == ["B"]


def test_resultado_tardio_revive_lo_que_se_cancelo_por_esperarlo(m):
    cid = abrir_corrida(m, tarea(P, "A"), tarea(R, "R"))
    a = sigue(m, cid)
    with m.base.escribir() as con:
        con.execute("UPDATE tareas SET iniciada=iniciada-200, entregas=3 WHERE id=?", (a["id"],))
    m.latido(cid, None)
    assert ver(m, cid)["R"]["estado"] == "cancelada"
    cerrar(m, a, resultado="Hecho")
    c = m.panel("GET", f"/corridas/{cid}")
    assert (c["estado"], c["tareas"][1]["estado"]) == ("pausada", "pendiente") and c["motivo"]
    assert sigue(m, cid) is None  # no arranca sola
    m.panel("POST", f"/corridas/{cid}/reanudar", clave=CLAVE)
    assert sigue(m, cid)["entregas_previas"] == [a["id"]]


def test_una_base_anterior_se_actualiza(abrir):
    m = abrir()
    with m.base.escribir() as con:
        con.execute("ALTER TABLE tareas DROP COLUMN despues_de")
    assert abrir().entrar().panel("POST", "/corridas", 201, objetivo="x", perfil="codigo")["tareas"][1]["espera_a"]
