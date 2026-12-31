"""Ramas que salen hacia GitHub. El panel solo lleva la cuenta: quien prueba, abre el PR y lo une es el integrador, un
programa aparte con su propio token. Ni los agentes ni este servidor tienen la clave de GitHub."""
from . import memoria, negocio as n
from .db import ahora, ajuste, guardar_ajuste, registrar

MODOS = ("no", "pr", "unir")
NOMBRES = {"pendiente": "por juntar", "abierto": "PR abierto", "unido": "unida", "cerrado": "PR cerrado sin unir", "choque": "chocó con otra rama",
           "pruebas": "fallan las pruebas", "rechazado": "no se aceptó", "sin_cambios": "sin cambios"}
ESPERA = 3600            # si el integrador lleva tanto tiempo sin avanzar y hay ramas por juntar, el espacio se pausa y avisa
CALLADO = 1800           # probar una rama puede tardar varios minutos
LARGO = 4000


def anotar(con, t, espacio_id, conf):
    """Una tarea terminada con rama, en un espacio que integra."""
    modo = conf.get("integrar", "no")
    if modo != "no" and t["repo"] and t["rama"] and n.j(t["archivos"]):
        con.execute("INSERT OR IGNORE INTO integraciones(tarea_id,espacio_id,repo,rama,modo,estado,creada,actualizada) VALUES(?,?,?,?,?,'pendiente',?,?)",
                    (t["id"], espacio_id, t["repo"], t["rama"], modo, ahora(), ahora()))


def por_hacer(con):
    """Lo que el integrador debe atender: ramas nuevas y PR abiertos que alguien pudo unir o cerrar en GitHub."""
    guardar_ajuste(con, "integrador_visto", ahora())
    limpio = lambda x: memoria.CLAVES.sub("[CLAVE]", x or "")
    return [{"tarea": f["tarea_id"], "repo": f["repo"], "rama": f["rama"], "modo": f["modo"], "estado": f["estado"], "url": f["url"],
             "agente": f["agente"], "titulo": limpio(f["encargo"] or f["titulo"])[:300], "entrega": limpio(f["entrega"] or f["resultado"])[:8000]}
            for f in con.execute("SELECT i.*, t.agente, t.titulo, t.encargo, t.entrega, t.resultado FROM integraciones i JOIN tareas t ON t.id=i.tarea_id "
                                 "WHERE i.estado IN ('pendiente','abierto') ORDER BY i.tarea_id LIMIT 50")]


def resolver(con, tarea_id, estado, url=None, detalle=""):
    f = con.execute("SELECT * FROM integraciones WHERE tarea_id=?", (tarea_id,)).fetchone()
    if not f:
        raise n.ErrorNegocio("Esa rama no espera integración.", 404)
    if f["estado"] == "unido":
        return
    detalle = memoria.CLAVES.sub("[CLAVE]", detalle or "")[-LARGO:]
    con.execute("UPDATE integraciones SET estado=?, url=COALESCE(?,url), detalle=?, actualizada=? WHERE tarea_id=?",
                (estado, url, detalle, ahora(), tarea_id))
    if estado in ("unido", "sin_cambios"):      # ya no hay nada que decidir sobre esa rama
        con.execute("UPDATE hallazgos SET estado='usado', neutra=1, nota=?, resuelto=? WHERE tarea_id=? AND tipo='cambio' AND estado='nuevo'",
                    (f"Ya está en la rama principal. {url or ''}".strip(), ahora(), tarea_id))
    if f["estado"] != estado:
        registrar(con, "integrador", f"rama_{estado}", url or "", tarea_id=tarea_id)


def espera(con, eid):
    """(motivo para no empezar otra ronda, si ya es demasiado). Empezar antes haría que trabajaran sobre lo viejo."""
    f = con.execute("SELECT COUNT(*) cuantas, MIN(creada) desde FROM integraciones WHERE espacio_id=? AND estado='pendiente'", (eid,)).fetchone()
    if not f["cuantas"]:
        return None, False
    # Mientras prueba una rama no pregunta: también cuenta cuándo terminó la última. Una fila larga que avanza no es un atoro.
    ultima = con.execute("SELECT MAX(actualizada) FROM integraciones WHERE estado<>'pendiente'").fetchone()[0]
    visto = max(ajuste(con, "integrador_visto") or 0, ultima or 0)
    callado = ahora() - visto > CALLADO
    ramas = "una rama" if f["cuantas"] == 1 else f"{f['cuantas']} ramas"
    return (f"Espera a que se junten {ramas} con lo demás." + (" El integrador no da señal: revisa que esté encendido." if callado else ""),
            ahora() - max(f["desde"], visto) > ESPERA)


def de_espacio(con, eid, limite=40):
    return [{**{k: f[k] for k in ("tarea_id", "repo", "rama", "estado", "url", "detalle", "actualizada", "agente", "corrida_id")},
             "titulo": f["encargo"] or f["titulo"], "nombre": NOMBRES[f["estado"]]}
            for f in con.execute("SELECT i.*, t.agente, t.titulo, t.encargo, t.corrida_id FROM integraciones i JOIN tareas t ON t.id=i.tarea_id "
                                 "WHERE i.espacio_id=? ORDER BY i.tarea_id DESC LIMIT ?", (eid, limite))]


def para_agentes(con, eid, citar, linea):
    """Qué pasó con las últimas ramas. Solo quien no navega lo recibe: la salida de las pruebas viene del repo."""
    filas = de_espacio(con, eid, 12)
    if not filas:
        return ""
    r = ["QUÉ PASÓ CON LAS ÚLTIMAS RAMAS\nLas unidas ya están en tu copia. Lo que chocó o falló NO está: se arregla primero, volviendo a aplicar "
         "ese trabajo (previas/<tarea>/) sobre lo que ya hay."]
    for f in filas:
        r.append(f"- tarea {f['tarea_id']} · {f['agente']} · {f['nombre']}: {linea(f['titulo'], 110)}")
        if f["estado"] in ("choque", "pruebas", "rechazado", "cerrado") and f["detalle"]:
            r.append(citar(f["detalle"][-1500:], 1500))
    return "\n".join(r)
