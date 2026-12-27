"""Historial compacto de lecturas del uso y las cuentas de las gráficas. Solo lee y guarda porcentajes y horas."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .db import ahora

DIA, SEMANA, VENTANA = 86400, 7 * 86400, 5 * 3600
CADA = 1800              # sin cambios, basta una lectura cada media hora
RETENCION = 90 * DIA
PRONTO = DIA // 2        # antes de medio día de semana, el ritmo no dice nada
HUECO = 6 * 3600         # sin lecturas por más tiempo no se sabe quién gastó
MAX_PUNTOS = 240


def _numero(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _ventana(uso, clave):
    v = (uso or {}).get(clave) or {}
    return _numero(v.get("usado")), _numero(v.get("reinicia"))


def guardar(con, uso, corriendo):
    """Una fila solo si cambió algo o ya pasó media hora."""
    semanal, reinicia = _ventana(uso, "semanal")
    cinco, reinicia_cinco = _ventana(uso, "cinco_horas")
    leido = _numero((uso or {}).get("leido_en"))
    if not (uso or {}).get("confiable") or None in (semanal, cinco, leido) or not -300 < ahora() - leido < 3600:
        return
    ultima = con.execute("SELECT * FROM lecturas ORDER BY momento DESC LIMIT 1").fetchone()
    momento = int(leido)
    if ultima:
        igual = (ultima["semanal"], ultima["cinco"], ultima["corriendo"]) == (semanal, cinco, int(corriendo)) \
            and abs((ultima["reinicia"] or 0) - (reinicia or 0)) < 3600
        if igual and momento - ultima["momento"] < CADA:
            return
        if momento <= ultima["momento"]:  # la misma lectura, pero empezó o terminó una tarea
            if int(corriendo) == ultima["corriendo"]:
                return
            momento = max(ahora(), ultima["momento"] + 1)
    con.execute("INSERT INTO lecturas VALUES(?,?,?,?,?,?)", (momento, semanal, cinco, reinicia, reinicia_cinco, int(corriendo)))
    con.execute("DELETE FROM lecturas WHERE momento<?", (ahora() - RETENCION,))


def pronostico(uso):
    """Cómo terminaría la semana al ritmo promedio que lleva. None sin datos; {pronto: true} si apenas empieza."""
    usado, reinicia = _ventana(uso, "semanal")
    if usado is None or reinicia is None or not 0 < reinicia - ahora() <= SEMANA:
        return None
    pasado = ahora() - (reinicia - SEMANA)
    if pasado < PRONTO:
        return {"pronto": True}
    final = usado / pasado * SEMANA
    return {"pronto": False, "al_final": round(final, 1), "sobra": round(max(0, 100 - final), 1),
            "por_dia": round(usado / pasado * DIA, 1), "parejo": round(pasado / SEMANA * 100, 1),
            "se_acaba": int(reinicia - SEMANA + 100 / usado * pasado) if final > 100 else None}


def _serie(con, desde, campo):
    filas = con.execute(f"SELECT momento, {campo} v FROM lecturas WHERE momento>=? ORDER BY momento", (int(desde),)).fetchall()
    paso = max(1, -(-len(filas) // MAX_PUNTOS))
    return [[f["momento"], f["v"]] for i, f in enumerate(filas) if i % paso == 0 or i == len(filas) - 1]


def _con_actual(serie, uso, usado):
    leido = _numero((uso or {}).get("leido_en"))
    if usado is not None and leido and (not serie or serie[-1][0] < leido):
        serie = [*serie, [int(leido), usado]]
    return serie


def por_dia(con, zona, dias=14):
    """Puntos de la semana gastados cada día, separados por si corría una tarea al empezar cada tramo."""
    z = ZoneInfo(zona)
    hoy = datetime.fromtimestamp(ahora(), z).date()
    lista = [hoy - timedelta(days=k) for k in range(dias - 1, -1, -1)]
    r = {d.isoformat(): {"dia": d.isoformat(), "tu": 0.0, "agentes": 0.0, "sin_dato": 0.0, "lecturas": 0} for d in lista}
    antes = None
    for f in con.execute("SELECT * FROM lecturas WHERE momento>=? ORDER BY momento", (ahora() - (dias + 1) * DIA,)):
        dia = r.get(datetime.fromtimestamp(f["momento"], z).date().isoformat())
        if dia:
            dia["lecturas"] += 1
        if antes and dia:
            nueva = abs((f["reinicia"] or 0) - (antes["reinicia"] or 0)) > 3600 and f["semanal"] < antes["semanal"]
            gasto = f["semanal"] if nueva else max(0, f["semanal"] - antes["semanal"])
            quien = "sin_dato" if f["momento"] - antes["momento"] > HUECO else "agentes" if antes["corriendo"] else "tu"
            dia[quien] += gasto
        antes = f
    return [{**d, **{k: round(d[k], 1) for k in ("tu", "agentes", "sin_dato")}} for d in r.values()]


def graficas(con, cfg, uso, topes, agentes):
    """`topes`: {semanal, cinco_horas}, los puntos donde paran los agentes."""
    semanal, reinicia = _ventana(uso, "semanal")
    cinco, reinicia_cinco = _ventana(uso, "cinco_horas")
    primera = con.execute("SELECT MIN(momento) m FROM lecturas").fetchone()["m"]
    hay_semana = reinicia is not None and reinicia > ahora()
    hay_cinco = reinicia_cinco is not None and reinicia_cinco > ahora()
    return {
        "ahora": ahora(), "desde": primera, "zona_horaria": cfg.zona_horaria,
        "semana": {"inicia": reinicia - SEMANA, "reinicia": reinicia, "tope": topes["semanal"], "usado": semanal,
                   "puntos": _con_actual(_serie(con, reinicia - SEMANA, "semanal"), uso, semanal),
                   "pronostico": pronostico(uso)} if hay_semana else None,
        "cinco_horas": {"inicia": reinicia_cinco - VENTANA, "reinicia": reinicia_cinco, "tope": topes["cinco_horas"], "usado": cinco,
                        "puntos": _con_actual(_serie(con, reinicia_cinco - VENTANA, "cinco"), uso, cinco)} if hay_cinco else None,
        "dias": por_dia(con, cfg.zona_horaria), "agentes": agentes}
