"""Modelos que puede sugerir quien coordina: solo los que marcó la persona y acepta el vigilante."""
from .test_espacios import AUTO, crear, encendido, fin, m, ronda, sigue  # noqa: F401

CUATRO = {"modelos": ["haiku", "sonnet", "opus", "fable"], "herramientas": ["Read", "Glob", "Grep", "Edit", "Write", "Bash", "WebSearch", "WebFetch"], "repos": [], "espacios": True}


def con_modelos(m, *modelos):
    m.late(acepta=CUATRO)
    eid = encendido(m, modelos=list(modelos))
    c = m.late(acepta=CUATRO)["corrida"]["id"]
    return eid, c, sigue(m, c)


def test_la_sugerencia_llega_a_esa_tarea_y_se_explica(m):
    eid, c, t = con_modelos(m, "opus", "fable")
    assert "fable: lo más delicado" in t["instrucciones"] and "haiku:" not in t["instrucciones"]
    fin(m, t, entrega={"encargos": [{"agente": "prospectos", "encargo": "Busca", "modelo": "fable", "porque": "Un error aquí sale caro"},
                                    {"agente": "mensajes", "encargo": "Escribe"}]})
    a = sigue(m, c)
    assert (a["agente"], a["modelo"]) == ("prospectos", "fable")
    fin(m, a, entrega={})
    b = sigue(m, c)
    assert (b["agente"], b["modelo"]) == ("mensajes", "sonnet")
    assert "Con fable: Un error aquí sale caro" in str(m.panel("GET", f"/espacios/{eid}/mensajes"))


def test_no_sale_de_la_lista_ni_va_sin_razon(m):
    _, _, t = con_modelos(m, "opus")
    for mas in ({"modelo": "fable", "porque": "x"}, {"modelo": "opus"}, {"modelo": 3, "porque": "x"}):
        assert m.mcp("agente", t["token_agente"], "entregar", resultado="x", encargos=[{"agente": "mensajes", "encargo": "x", **mas}])[0], mas


def test_sin_permiso_no_se_menciona_ni_se_acepta(m):
    _, _, t = con_modelos(m)
    assert "porque (opcionales" not in t["instrucciones"]
    assert m.mcp("agente", t["token_agente"], "entregar", resultado="x", encargos=[{"agente": "mensajes", "encargo": "x", "modelo": "opus", "porque": "x"}])[0]


def test_solo_los_que_acepta_el_vigilante(m):
    m.late(acepta={**CUATRO, "modelos": ["sonnet"]})
    d = {"nombre": "A", "objetivo": "B", "coordinador": "directora", "equipo": ["mensajes"], "limites": {}}
    m.panel("POST", "/espacios", 422, **d, modelos=["fable"])
    m.panel("POST", "/espacios", 422, **d, modelos="fable")
    assert m.panel("GET", "/catalogo")["modelos"] == ["sonnet"]


def test_un_espacio_de_antes_no_cambia_de_version(m):
    assert "modelos" not in m.panel("GET", f"/espacios/{crear(m)['id']}")
