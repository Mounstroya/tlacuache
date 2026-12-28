"""Memoria entre corridas: un resumen sin IA de lo ya hecho y lo rechazado. Solo lee la base."""
import re

MAXIMO = 2500
CORRIDAS = 5
# Largo de cada texto en la corrida más reciente y en las demás. Si ni así cabe, se quitan las corridas más viejas.
RECORTES = ((240, 240), (240, 120), (240, 60), (120, 60))
SIRVIO = {"si": "le sirvió", "mas_o_menos": "le sirvió más o menos", "no": "no le sirvió"}
SECCIONES = ("RESULTADO", "CAMBIOS", "PREGUNTAS")
ENCABEZADO = re.compile(r"^[ \t#*>_]*([A-ZÁÉÍÓÚ]{4,})[ \t*_]*(?:\([^)\n]*\)[ \t*_]*)?(?::[ \t*_]*|$)", re.M)

CLAVES = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END[^-]*-----|$)"
    r"|\b(?:sk-|gh[pousr]_|github_pat_|xox[a-z]-|glpat-|AIza)[\w-]{8,}|\bAKIA[A-Z0-9]{12,}|\beyJ[\w-]{8,}[\w.-]*"
    r"|(?i:\bbearer\s+\S{8,})"
    r"|(?i:\w{0,30}(?:token|secret|password|passwd|contraseña|clave|api_?key)\w*[\"'`*]*\s*[=:]\s*[\"'`*]*(?!\d+(?!\S))\S{6,})"
    r"|(?<=://)[^\s/@]*:[^\s/@]+(?=@)"
    r"|(?<![\w-])[0-9a-fA-F]{32,}(?![\w-])"
    r"|(?<![\w-])(?=[\w-]*[a-z])(?=[\w-]*[A-Z])(?=[\w-]*\d)[\w-]{32,}")
# Las rutas de la API y las relativas al repo sí sirven; las absolutas dirían cómo es el equipo.
RUTAS = re.compile(
    r"file://\S+|(?<![\w.])~/[^\s\"'`<>()«»,;]*|\b[A-Za-z]:\\\S+"
    r"|(?<![\w./])/(?!(?:api|mcp)/)[\w.@+~-]+/[^\s\"'`<>()«»,;]*"
    r"|(?<![\w./])/(?:home|root|var|etc|opt|srv|mnt|media|tmp|usr|run|Users)\b")


def limpiar(texto, ancho):
    """Una sola línea, sin claves ni rutas del equipo. Se tapa antes de recortar, para no dejar una clave a medias."""
    x = " ".join((texto or "")[:4000].split())
    x = RUTAS.sub("[RUTA]", CLAVES.sub("[CLAVE]", x))
    return x if len(x) <= ancho else x[:ancho - 1].rstrip() + "…"


def secciones(*textos):
    """Las secciones del cierre. Si un texto no trae alguna, se busca en el siguiente."""
    r = {}
    for texto in textos:
        partes, suyas = ENCABEZADO.split(texto or ""), {}
        for nombre, cuerpo in zip(partes[1::2], partes[2::2]):
            if nombre in SECCIONES and cuerpo.strip():
                suyas[nombre] = cuerpo  # si se repite vale la última: el cierre va al final
        r = {**suyas, **r}
    return {k: r[k] for k in SECCIONES if k in r}


def _tareas(con, corrida, repo):
    """Las de ese repo. Las que no llevan repo (el Revisor) entran solo si la corrida no tocó ningún otro."""
    tareas = con.execute("SELECT * FROM tareas WHERE corrida_id=? ORDER BY orden", (corrida["id"],)).fetchall()
    if repo and {t["repo"] for t in tareas if t["repo"]} != {repo}:
        return [t for t in tareas if t["repo"] == repo]
    return tareas


def _corrida(con, c, repo, fecha, ancho):
    cuando = fecha(c["terminada"] or c["creada"])
    if not c["aprobada"]:
        motivo = c["motivo"].partition(": ")[2]
        return (f"## Propuesta #{c['id']} · {cuando} · RECHAZADA por la persona\nObjetivo: {limpiar(c['objetivo'], ancho)}\n"
                f"Motivo: {limpiar(motivo, ancho) or 'no lo dijo'}")
    lineas = [f"## Corrida #{c['id']} · {cuando} · {c['estado']}", f"Objetivo: {limpiar(c['objetivo'], ancho)}"]
    if c["motivo"]:
        lineas.append(f"Motivo: {limpiar(c['motivo'], ancho)}")
    if c["sirvio"] in SIRVIO:
        lineas.append(f"La persona dijo que {SIRVIO[c['sirvio']]}")
    if c["comentario"]:
        lineas.append(f"Comentario de la persona: {limpiar(c['comentario'], ancho)}")
    for t in _tareas(con, c, repo):
        lineas.append(f"- {limpiar(t['titulo'], ancho)} · {t['estado']}"
                      + (f" · quedó en la rama {limpiar(t['rama'], 60)}" if t["rama"] else "")
                      + (f" · partió de {t['commit_base'][:12]}" if t["commit_base"] else "")
                      + (f" · calificación {t['calificacion']} de 5" if t["calificacion"] else ""))
        if t["error"] and t["estado"] == "fallida":
            lineas.append(f"  Falló por: {limpiar(t['error'], ancho)}")
        if t["comentario"]:
            lineas.append(f"  Comentario de la persona: {limpiar(t['comentario'], ancho)}")
        lineas += [f"  {k}: {limpiar(v, ancho)}" for k, v in secciones(t["entrega"], t["resultado"]).items()]
    return "\n".join(lineas)


def armar(con, tarea, perfil, fecha, commit=None):
    """Texto para la tarea, o "" si no hay nada. `commit` es el actual del repo, si el vigilante lo dijo."""
    esta = con.execute("SELECT * FROM corridas WHERE id=?", (tarea["corrida_id"],)).fetchone()
    repo = tarea["repo"]
    if not repo:  # el Revisor suele ir sin repo: le toca la memoria del repo de su corrida, no la de otros
        suyos = {f["repo"] for f in con.execute("SELECT DISTINCT repo FROM tareas WHERE corrida_id=? AND repo IS NOT NULL",
                                                (esta["id"],))}
        if len(suyos) > 1:
            return ""
        repo = suyos.pop() if suyos else None
    mismo, valor = ("EXISTS(SELECT 1 FROM tareas t WHERE t.corrida_id=c.id AND t.repo=?)", repo) if repo \
        else ("NOT EXISTS(SELECT 1 FROM tareas t WHERE t.corrida_id=c.id AND t.repo IS NOT NULL) AND c.perfil=?", perfil)

    def ultimas(cuales):
        return con.execute(f"SELECT * FROM corridas c WHERE {cuales} AND c.espacio_id IS NULL AND c.id<>? AND {mismo} "
                           "ORDER BY COALESCE(c.terminada, c.creada) DESC, c.id DESC LIMIT ?",
                           (tarea["corrida_id"], valor, CORRIDAS)).fetchall()

    # Las rechazadas van aparte: no ocupan el lugar de una corrida que sí trabajó.
    cerradas = ultimas("c.aprobada IS NOT NULL AND c.estado IN ('terminada','fallida','detenida')")
    # Lo que la persona aprobó ahora ya no está rechazado, y lo que pidió repetir no es trabajo de más.
    rechazadas = [c for c in ultimas("c.aprobada IS NULL AND c.estado='detenida'") if c["objetivo"] != esta["objetivo"]]
    aviso = ""
    if esta["repetida_de"] and esta["origen"] != "repeticion":  # la semanal sí debe saber qué se hizo la vez pasada
        cerradas = [c for c in cerradas if c["objetivo"] != esta["objetivo"]]
        aviso = f"La persona pidió repetir la corrida {esta['repetida_de']}: haz este trabajo aunque ya se haya hecho antes.\n\n"

    def ordenar(lista):
        return sorted(lista, key=lambda c: (c["terminada"] or c["creada"], c["id"]), reverse=True)

    if not cerradas and not rechazadas:
        return aviso.strip()
    if repo and commit:
        # Solo cuenta la más reciente que dejó dicho su commit.
        for c in cerradas:
            bases = {t["commit_base"] for t in _tareas(con, c, repo) if t["repo"] and t["commit_base"]}
            if bases:
                if commit in bases:
                    aviso += f"El repo sigue en el commit {commit[:12]}: sin cambios desde la corrida {c['id']}.\n\n"
                break
    for quedan in range(len(cerradas), -1, -1):  # las rechazadas se conservan: son cortas y evitan insistir
        for primera, demas in RECORTES if quedan == len(cerradas) else RECORTES[-1:]:
            texto = aviso + "\n\n".join(
                _corrida(con, c, repo, fecha, primera if cerradas and c["id"] == cerradas[0]["id"] else demas)
                for c in ordenar(cerradas[:quedan] + rechazadas))
            if len(texto) <= MAXIMO and (quedan or not cerradas):
                return texto
        if quedan <= 1:
            break
    return texto[:MAXIMO - 1].rstrip() + "…"
