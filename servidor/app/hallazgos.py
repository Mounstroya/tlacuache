"""Bandeja: lo que entregan los agentes, en tarjetas que la persona usa, arregla o descarta. No crea corridas."""
import json
import re

from .db import ahora
from .memoria import ENCABEZADO, secciones

TIPOS = ("problema", "idea", "publicacion")  # los que puede entregar un agente; «cambio» y «resultado» los pone el servidor
GRAVEDADES = ("alta", "media", "baja")
MAXIMO = 20
LARGOS = {"titulo": 160, "detalle": 4000, "lugar": 300, "medio": 60, "texto": 5000}
VISIBLES = 14 * 86400    # una tarjeta sin tocar deja de estar entre las nuevas; se conserva y no cuenta como señal
BUENOS = ("usado", "arreglando", "por_programar", "programado")
RENGLON = re.compile(r"^[ \t]*(?:[-*•]|\d+[.)])[ \t]+", re.M)
NIVEL = re.compile(r"(?:\[(alta|media|baja)\]|(alta|media|baja)(?=\s*[·:—–-]))\s*[·:—–-]?\s*", re.I)
TITULO_SUELTO = re.compile(r"^[ \t#*]*[A-ZÁÉÍÓÚÑ]{2,}(?: [A-ZÁÉÍÓÚÑ]+)+[ \t*:]*$", re.M)
BLOQUEADA = re.compile(r"^\W*RESULTADO\W+bloquead[oa]\b", re.M | re.I)


def validar(lista):
    """Limpia lo que entrega un agente. ValueError con un mensaje que el agente puede corregir."""
    if not isinstance(lista, list) or len(lista) > MAXIMO:
        raise ValueError(f"«hallazgos» es una lista de hasta {MAXIMO}.")
    r = []
    for h in lista:
        if not isinstance(h, dict) or not isinstance(h.get("titulo"), str) or not h["titulo"].strip():
            raise ValueError("Cada hallazgo lleva al menos un título.")
        x = {k: str(h.get(k) or "").strip()[:largo] for k, largo in LARGOS.items()}
        x["titulo"] = " ".join(x["titulo"].split())
        x["tipo"], x["gravedad"] = h.get("tipo") or "problema", h.get("gravedad") or ""
        if x["tipo"] not in TIPOS:
            raise ValueError(f"El tipo de un hallazgo es uno de estos: {', '.join(TIPOS)}.")
        if x["gravedad"] not in ("", *GRAVEDADES):
            raise ValueError(f"La gravedad es una de estas: {', '.join(GRAVEDADES)}.")
        ids = h.get("reemplaza") or []
        if not isinstance(ids, list) or len(ids) > 20 or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
            raise ValueError("«reemplaza» es una lista con los números de las tarjetas que ya no valen.")
        if ids:
            x["reemplaza"] = ids
        if x["tipo"] == "publicacion" and not x["texto"]:
            raise ValueError("Una publicación lleva su texto completo en «texto».")
        r.append(x)
    return r


def de_texto(*textos):
    """Respaldo: la sección HALLAZGOS del cierre, uno por viñeta o número. Entiende «- [alta] Título | lugar | detalle» y
    «1. MEDIA · Título. Detalle»."""
    for texto in textos:
        partes = ENCABEZADO.split(texto or "")
        cuerpo = next((c for n, c in zip(partes[1::2], partes[2::2]) if n == "HALLAZGOS"), "")
        cuerpo = TITULO_SUELTO.split(cuerpo, 1)[0]  # hasta el siguiente encabezado de varias palabras
        lista = []
        for renglon in RENGLON.split(cuerpo)[1:MAXIMO + 1]:
            renglon = " ".join(renglon.replace("**", "").split())
            m = NIVEL.match(renglon)
            resto = renglon[m.end() if m else 0:]
            if "|" in resto:
                campos = [c.strip() for c in resto.split("|", 2)]
                titulo, lugar, detalle = campos[0], campos[1] if len(campos) == 3 else "", campos[-1]
            else:
                titulo, _, detalle = resto.partition(". ")
                lugar = ""
            if titulo and titulo.lower().rstrip(".") not in ("ninguno", "ninguna", "nada"):
                if len(titulo) > LARGOS["titulo"]:
                    titulo, detalle = titulo[:LARGOS["titulo"] - 1].rstrip() + "…", resto
                lista.append({"tipo": "problema", "gravedad": (m[1] or m[2]).lower() if m else "", "titulo": titulo, "lugar": lugar,
                              "detalle": detalle})
        if lista:
            return validar(lista)
    return []


def bloqueada(t):
    return t["estado"] == "terminada" and any(BLOQUEADA.search(x or "") for x in (t["resultado"], t["entrega"]))


def guardar(con, t):
    """Al terminar una tarea. Primero lo estructurado; si no viene, su sección; si tampoco, una tarjeta con el resumen."""
    texto = t["entrega"] or t["resultado"] or ""
    corto = secciones(t["entrega"], t["resultado"]).get("CAMBIOS", "").strip() or texto.strip()
    c = con.execute("SELECT c.objetivo, c.config, a.nombre FROM corridas c LEFT JOIN agentes a ON a.id=? WHERE c.id=?",
                    (t["agente"], t["corrida_id"])).fetchone()
    # En un espacio, quien coordina y quien critica le hablan al equipo: solo dejan tarjeta si la piden.
    espacio = json.loads(c["config"]).get("espacio") or {}
    interna = bool(espacio) and t["agente"] in (espacio["coordinador"], espacio["critico"])
    lista = json.loads(t["hallazgos"]) if t["hallazgos"] else [] if interna else de_texto(t["entrega"], t["resultado"])
    titulo = " ".join((c["objetivo"] if t["titulo"] == c["nombre"] else t["titulo"]).split())  # sin título propio lleva el del agente
    if t["rama"]:
        lista = [{"tipo": "cambio", "titulo": f"Cambio listo: {titulo}", "lugar": t["rama"], "detalle": corto}, *lista]
    elif not lista and not interna and texto.strip() and not bloqueada(t):
        lista = [{"tipo": "resultado", "titulo": titulo, "detalle": corto}]
    repos = {t["repo"]} if t["repo"] else {f["repo"] for f in con.execute(
        "SELECT DISTINCT repo FROM tareas WHERE corrida_id=? AND repo IS NOT NULL", (t["corrida_id"],))}
    repo = repos.pop() if len(repos) == 1 else None  # con varios no se adivina de cuál es
    for h in lista:
        con.execute("INSERT INTO hallazgos(corrida_id,tarea_id,agente,tipo,titulo,detalle,gravedad,lugar,medio,texto,repo,creado) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (t["corrida_id"], t["id"], t["agente"], h["tipo"], h["titulo"][:LARGOS["titulo"]],
                     h.get("detalle", "")[:LARGOS["detalle"]], h.get("gravedad", ""), h.get("lugar", ""), h.get("medio", ""),
                     h.get("texto", ""), repo, ahora()))
        for viejo in h.get("reemplaza", []) if espacio else []:    # solo las que su mismo equipo dejó y nadie ha decidido
            con.execute("UPDATE hallazgos SET estado='descartado', neutra=1, nota=?, resuelto=? WHERE id=? AND estado='nuevo' AND corrida_id IN "
                        "(SELECT id FROM corridas WHERE espacio_id=?) AND corrida_id<?",
                        (f"La reemplaza: {h['titulo']}"[:500], ahora(), viejo, espacio["id"], t["corrida_id"]))


ORDEN = "CASE h.gravedad WHEN 'alta' THEN 0 WHEN 'media' THEN 1 WHEN 'baja' THEN 3 ELSE 2 END"
VISTA = """SELECT h.*, r.espacio_id, json_extract(e.config,'$.nombre') espacio, a.estado arreglo_estado, a.aprobada arreglo_aprobada,
  (SELECT x.rama FROM tareas x WHERE x.corrida_id=h.corrida_id AND x.rama IS NOT NULL ORDER BY x.orden LIMIT 1) rama_revisada
  FROM hallazgos h LEFT JOIN corridas a ON a.id=h.corrida_arreglo
  LEFT JOIN corridas r ON r.id=h.corrida_id LEFT JOIN espacios e ON e.id=r.espacio_id """


def ver(f):
    d = {k: f[k] for k in ("id", "corrida_id", "tarea_id", "agente", "tipo", "titulo", "detalle", "gravedad", "lugar", "medio",
                           "texto", "repo", "estado", "nota", "creado", "resuelto", "corrida_arreglo", "arreglo_estado", "espacio_id",
                           "espacio")}
    d["neutra"] = bool(f["neutra"])
    # Lo que propone un equipo lo hace ese equipo, que ya sabe de qué trata.
    d["para_equipo"] = f["estado"] == "nuevo" and bool(f["espacio_id"]) and f["tipo"] in ("problema", "idea")
    d["arreglable"] = f["estado"] == "nuevo" and motivo_no_arreglable(f) is None
    d["no_arreglable"] = motivo_no_arreglable(f) if f["repo"] and f["tipo"] in ("problema", "idea") else None
    return d


def motivo_no_arreglable(f):
    if f["tipo"] not in ("problema", "idea"):
        return "Solo se arreglan problemas e ideas de código."
    if not f["repo"]:
        return "No se sabe de qué repo es."
    if f["rama_revisada"]:  # la copia que recibe un agente sale del repo, que todavía no tiene esa rama
        return f"Es sobre la rama {f['rama_revisada']}, que todavía no está en el repo. Intégrala primero."
    return None


QUE = {"decidir": "h.tipo IN ('problema','idea')", "publicaciones": "h.tipo='publicacion'", "trabajo": "h.tipo IN ('cambio','resultado')"}


def _nuevos():
    return "h.estado='nuevo' AND h.creado>?", ahora() - VISIBLES


def listar(con, estado="nuevo", corrida=None, limite=50, antes_de=None, espacio=None, que=None):
    filtros, valores = [], []
    if corrida is not None:
        filtros, valores = ["h.corrida_id=?"], [corrida]
    elif estado == "nuevo":
        f, desde = _nuevos()
        filtros, valores = [f], [desde]
    else:
        filtros, valores = ["h.estado=?"], [estado]
    if espacio is not None:
        filtros.append("h.corrida_id IN (SELECT id FROM corridas WHERE espacio_id=?)")
        valores.append(espacio)
    if que:
        filtros.append(QUE.get(que, "0"))
    if antes_de:
        filtros.append("h.id<?")
        valores.append(antes_de)
    orden = "h.id DESC" if estado != "nuevo" else f"h.corrida_id DESC, {ORDEN}, h.id"
    return [ver(f) for f in con.execute(f"{VISTA} WHERE {' AND '.join(filtros)} ORDER BY {orden} LIMIT ?",
                                        (*valores, min(max(limite, 1), 200)))]


def uno(con, hid):
    return con.execute(f"{VISTA} WHERE h.id=?", (hid,)).fetchone()


def contar(con, desde=None):
    f, visible = _nuevos()
    return con.execute(f"SELECT COUNT(*) FROM hallazgos h WHERE {f} AND h.creado>=?", (visible, desde or 0)).fetchone()[0]


def notas(con):
    """{tarea: nota} según lo que la persona hizo con sus tarjetas: usarla es 5 y descartarla, 1. Sin tocar, o si ya no aplicaba, no cuenta."""
    return {f["tarea_id"]: f["nota"] for f in con.execute(
        "SELECT tarea_id, AVG(CASE estado WHEN 'descartado' THEN 1.0 ELSE 5.0 END) nota FROM hallazgos "
        "WHERE estado<>'nuevo' AND neutra=0 GROUP BY tarea_id")}
