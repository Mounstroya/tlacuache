"""Reporte semanal: qué se hizo, cuánto uso gastó y qué sirvió. Sin IA y solo lee la base.

Una tarea cuenta el día en que CERRÓ, aunque haya empezado antes, y ese día lleva todo su gasto. Lo mismo las corridas.
Lo que sigue corriendo o en pausa va aparte (`a_medias`), por su último inicio, y no entra en los totales; si su corrida
se detuvo, sí entra, el día en que se detuvo."""
from datetime import datetime, time, timedelta

from . import hallazgos, negocio as n

DIAS = 7
NOTA_BUENA = 4      # desde aquí una tarea entra en las mejor calificadas
MAX_LISTA = 5
MAX_MOTIVO = 300
CERRADAS = {"terminadas": "terminada", "bloqueadas": "bloqueada", "detenidas": "detenida", "fallidas": "fallida"}


def leer(con, desde):
    """(corridas, tareas) desde ese momento, cada una con `cuando`: su cierre o, a medias, su último inicio."""
    corridas = con.execute(
        "SELECT id, objetivo, estado, motivo, aprobada, COALESCE(terminada, creada) cuando FROM corridas "
        "WHERE estado IN ('terminada','fallida','detenida') AND cuando>=?", (desde,))
    # Una tarea que se dio por perdida no guarda su hora de cierre: está en la bitácora.
    tareas = con.execute(
        "SELECT t.id, t.corrida_id, t.titulo, t.agente, COALESCE(a.nombre, t.agente) nombre, t.estado, t.error, "
        f"{n.NOTA.format('t.calificacion')} calificacion, t.minutos, t.tokens, t.consumo_semanal, t.entrega, t.resultado, "
        "c.estado de_corrida, CASE WHEN t.estado='pausada' AND c.estado='detenida' THEN COALESCE(c.terminada, t.iniciada) WHEN t.estado IN ('terminada','fallida') THEN COALESCE(t.terminada, (SELECT MAX(e.creado) FROM eventos e "
        "WHERE e.corrida_id=t.corrida_id AND e.tarea_id=t.id AND e.tipo='tarea_fallida'), t.iniciada, t.creada) "
        "ELSE t.iniciada END cuando FROM tareas t JOIN corridas c ON c.id=t.corrida_id LEFT JOIN agentes a ON a.id=t.agente "
        "WHERE t.estado IN ('terminada','fallida','corriendo','pausada') AND cuando>=?", (desde,))
    return [dict(c) for c in corridas], [{**dict(t), "estado": _estado(t)} for t in tareas]


def _estado(t):
    if t["estado"] == "terminada" and hallazgos.bloqueada(t):
        return "bloqueada"
    if t["estado"] == "pausada" and t["de_corrida"] == "detenida":
        return "detenida"
    return t["estado"]


def limites(zona, momento):
    """Las tres medianoches que separan los periodos: hoy cuenta completo. Van por día de calendario y no por
    bloques de 24 horas, para que un cambio de horario no recorra el corte."""
    manana = datetime.fromtimestamp(momento, zona).date() + timedelta(days=1)
    return [int(datetime.combine(manana - timedelta(days=d), time(), zona).timestamp()) for d in (2 * DIAS, DIAS, 0)]


def _gasto(tareas):
    return {"minutos": round(sum(t["minutos"] for t in tareas), 1), "tokens": sum(t["tokens"] for t in tareas),
            "puntos_aprox": round(sum(t["consumo_semanal"] for t in tareas), 1)}


def _sumar(tareas):
    notas = [t["calificacion"] for t in tareas if t["calificacion"] is not None]
    return {**{clave: sum(t["estado"] == estado for t in tareas) for clave, estado in CERRADAS.items()},
            "calificadas": len(notas), "calificacion": round(sum(notas) / len(notas), 1) if notas else None,
            **_gasto(tareas)}


def _periodo(corridas, tareas, desde, hasta):
    corridas = [c for c in corridas if desde <= c["cuando"] < hasta]
    tareas = sorted((t for t in tareas if desde <= t["cuando"] < hasta), key=lambda t: (-t["cuando"], -t["id"]))
    cerradas = [t for t in tareas if t["estado"] in CERRADAS.values()]
    a_medias = [t for t in tareas if t["estado"] in ("corriendo", "pausada")]
    por_agente = {}
    for t in cerradas:
        por_agente.setdefault((t["agente"], t["nombre"]), []).append(t)

    def ficha(t, **mas):
        return {"tarea_id": t["id"], "corrida_id": t["corrida_id"], "titulo": t["titulo"], **mas}

    buenas = sorted((t for t in cerradas if t["estado"] == "terminada" and (t["calificacion"] or 0) >= NOTA_BUENA), key=lambda t: -t["calificacion"])
    fallas = [(t["cuando"], ficha(t, motivo=(t["error"] or "")[:MAX_MOTIVO])) for t in cerradas if t["estado"] == "fallida"]
    # Si el vigilante se bloqueó, falla la corrida y no sus tareas: el motivo solo está en ella.
    fallas += [(c["cuando"], {"tarea_id": None, "corrida_id": c["id"], "titulo": c["objetivo"][:200],
                              "motivo": c["motivo"][:MAX_MOTIVO]}) for c in corridas if c["estado"] == "fallida" and c["motivo"]]
    fallas.sort(key=lambda x: -x[0])
    return {
        "desde": desde, "hasta": hasta, "vacio": not corridas and not tareas,
        "corridas": {
            "terminadas": sum(c["estado"] == "terminada" for c in corridas),
            "fallidas": sum(c["estado"] == "fallida" for c in corridas),
            "rechazadas": sum(c["estado"] == "detenida" and not c["aprobada"] for c in corridas),
            "detenidas": sum(c["estado"] == "detenida" and bool(c["aprobada"]) for c in corridas)},
        "tareas": _sumar(cerradas),
        "agentes": sorted(({"agente": a, "nombre": nombre, **_sumar(suyas)} for (a, nombre), suyas in por_agente.items()),
                          key=lambda x: (-sum(x[k] for k in CERRADAS), x["nombre"])),
        "mejores": [ficha(t, nombre=t["nombre"], calificacion=t["calificacion"]) for t in buenas[:MAX_LISTA]],
        "fallas": [f for _, f in fallas[:MAX_LISTA]], "fallas_total": len(fallas),
        "a_medias": {"tareas": len(a_medias), **_gasto(a_medias)},
    }


def armar(corridas, tareas, zona, momento):
    """Función pura: los últimos 7 días, contando hoy, y los 7 anteriores."""
    antes, medio, fin = limites(zona, momento)
    return {"actual": _periodo(corridas, tareas, medio, fin), "anterior": _periodo(corridas, tareas, antes, medio)}


def reporte(con, zona, momento):
    return armar(*leer(con, limites(zona, momento)[0]), zona, momento)
