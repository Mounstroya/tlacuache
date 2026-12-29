"""Cambios de configuración: se previsualizan, se aplican con un código de un solo uso y, si aflojan
una protección, además esperan la confirmación con contraseña en el panel."""
import json
import re
import secrets

from . import espacios
from .db import ahora, ajuste, guardar_ajuste, registrar
from .negocio import ErrorNegocio, _entero, _texto, automatico_permitido, j, poner_modo, validar_horario
from .seguridad import huella

HERRAMIENTAS_TRANQUILAS = {"Read", "Glob", "Grep", "Write", "Edit"}
HERRAMIENTAS = HERRAMIENTAS_TRANQUILAS | {"WebSearch", "WebFetch", "Bash"}  # las que acepta el vigilante
RANGOS = {"reserva_semanal": (0, 95), "tope_cinco_horas": (1, 100), "max_turnos": (1, 500),
          "max_minutos": (1, 480), "tope_notas": (0, 200)}
NOMBRES = {"reserva_semanal": "Reserva semanal", "tope_cinco_horas": "Tope de 5 horas",
           "max_turnos": "Máximo de turnos", "max_minutos": "Máximo de minutos", "tope_notas": "Notas por corrida"}
TIPOS = ("agente", "perfil", "horario", "repo", "modo", "limites", "espacio")
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")


def _solo(cambio, permitidos):
    sobra = set(cambio) - set(permitidos)
    if sobra:
        raise ErrorNegocio(f"Campos desconocidos: {', '.join(sorted(sobra))}. Se aceptan: {', '.join(permitidos)}.", 422)


def _id(valor):
    if not isinstance(valor, str) or not ID.fullmatch(valor):
        raise ErrorNegocio("El id lleva minúsculas, números, guion o guion bajo.", 422)
    return valor


def _activo(valor):
    if not isinstance(valor, bool):
        raise ErrorNegocio("«activo» debe ser verdadero o falso.", 422)
    return valor


def evaluar(con, tipo, cambio, panel=False):
    """Devuelve (final, resumen, razones). `razones` no vacío significa que debe confirmarse en el panel."""
    if tipo not in TIPOS:
        raise ErrorNegocio(f"Tipo desconocido. Se aceptan: {', '.join(TIPOS)}.", 422)
    if not isinstance(cambio, dict):
        raise ErrorNegocio("El cambio debe ser un objeto.", 422)
    antes, final, razones = {}, {}, []

    if tipo == "limites":
        _solo(cambio, RANGOS)
        antes = ajuste(con, "limites")
        final = dict(antes)
        for k, v in cambio.items():
            final[k] = _entero(v, *RANGOS[k], NOMBRES[k])
            if (final[k] < antes[k]) if k == "reserva_semanal" else (final[k] > antes[k]):
                razones.append(f"{NOMBRES[k]} queda menos estricto.")

    elif tipo == "modo":
        _solo(cambio, ("modo",))
        if cambio.get("modo") not in ("manual", "aviso", "automatico"):
            raise ErrorNegocio("El modo es manual, aviso o automatico.", 422)
        antes, final = {"modo": ajuste(con, "modo")}, {"modo": cambio["modo"]}
        if final["modo"] == "automatico" and antes["modo"] != "automatico":
            if not automatico_permitido(con):
                raise ErrorNegocio("El archivo de topes del vigilante no permite el modo Automático.", 403)
            razones.append("Enciende el modo Automático: lo que se proponga desde ahora se aprueba y empieza solo, dentro de tus topes.")

    elif tipo == "horario":
        _solo(cambio, ("desde", "hasta"))
        antes, final = {"horario": ajuste(con, "horario")}, {"horario": validar_horario(cambio)}

    elif tipo == "repo":
        _solo(cambio, ("nombre", "activo"))
        nombre = cambio.get("nombre")
        if not isinstance(nombre, str) or not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,79}", nombre):
            raise ErrorNegocio("El nombre del repo lleva letras, números, punto, guion o guion bajo.", 422)
        f = con.execute("SELECT * FROM repos WHERE nombre=?", (nombre,)).fetchone()
        antes = {"nombre": nombre, "activo": bool(f["activo"])} if f else {}
        final = {"nombre": nombre, "activo": _activo(cambio.get("activo", antes.get("activo", True)))}
        if final["activo"] and not antes.get("activo"):
            razones.append("Da a los agentes acceso a una copia de otro repo.")

    elif tipo == "agente":
        campos = ("id", "nombre", "descripcion", "instrucciones", "modelo", "herramientas", "max_turnos",
                  "max_minutos", "activo")
        _solo(cambio, campos)
        if cambio.get("id") in espacios.RESERVADOS:
            raise ErrorNegocio(f"«{cambio['id']}» es un nombre reservado del panel. Usa otro id.", 422)
        f = con.execute("SELECT * FROM agentes WHERE id=?", (_id(cambio.get("id")),)).fetchone()
        if f:
            antes = {**{k: f[k] for k in campos}, "herramientas": j(f["herramientas"]), "activo": bool(f["activo"])}
        base = antes or {"descripcion": "", "herramientas": ["Read"], "modelo": "sonnet", "max_turnos": 30,
                         "max_minutos": 25, "activo": True}
        final = {k: cambio.get(k, base.get(k)) for k in campos}
        final["nombre"] = _texto(final["nombre"], "el nombre", 60)
        final["descripcion"] = _texto(final["descripcion"], "la descripción", 300, False)
        final["instrucciones"] = _texto(final["instrucciones"], "las instrucciones", 8000)
        final["max_turnos"] = _entero(final["max_turnos"], *RANGOS["max_turnos"], "El máximo de turnos")
        final["max_minutos"] = _entero(final["max_minutos"], *RANGOS["max_minutos"], "El máximo de minutos")
        final["activo"] = _activo(final["activo"])
        if not isinstance(final["modelo"], str) or not re.fullmatch(r"[A-Za-z0-9][\w.\[\]-]{0,79}", final["modelo"]):
            raise ErrorNegocio("El modelo no es válido.", 422)
        h = final["herramientas"]
        if not isinstance(h, list) or not h or not all(isinstance(x, str) and x in HERRAMIENTAS for x in h) \
                or len(set(h)) != len(h):
            raise ErrorNegocio(f"Las herramientas se eligen de esta lista: {', '.join(sorted(HERRAMIENTAS))}.", 422)
        nuevas = set(h) - set(antes.get("herramientas", [])) - HERRAMIENTAS_TRANQUILAS
        if nuevas:
            razones.append(f"Agrega herramientas con más alcance: {', '.join(sorted(nuevas))}.")
        if f and final["activo"] and not antes["activo"]:
            razones.append("Vuelve a encender un agente que estaba apagado.")
        for k in ("max_turnos", "max_minutos"):
            if final[k] > base[k]:
                razones.append(f"{NOMBRES[k]} del agente sube.")

    elif tipo == "perfil":
        _solo(cambio, ("id", "nombre", "descripcion", "agentes", "activo"))
        f = con.execute("SELECT * FROM perfiles WHERE id=?", (_id(cambio.get("id")),)).fetchone()
        if f:
            antes = {"id": f["id"], "nombre": f["nombre"], "descripcion": f["descripcion"],
                     "agentes": j(f["agentes"]), "activo": bool(f["activo"])}
        final = {k: cambio.get(k, antes.get(k)) for k in ("id", "nombre", "descripcion", "agentes")}
        final["activo"] = _activo(cambio.get("activo", antes.get("activo", True)))
        final["nombre"] = _texto(final["nombre"], "el nombre", 60)
        final["descripcion"] = _texto(final["descripcion"], "la descripción", 300, False)
        if not isinstance(final["agentes"], list) or not final["agentes"]:
            raise ErrorNegocio("El perfil necesita agentes.", 422)
        limpio = []
        for p in final["agentes"]:
            if not isinstance(p, dict) or not con.execute("SELECT 1 FROM agentes WHERE id=?", (p.get("agente"),)).fetchone():
                raise ErrorNegocio("El perfil menciona un agente que no existe.", 422)
            limpio.append({"agente": p["agente"], "porcentaje": _entero(p.get("porcentaje"), 1, 100, "El porcentaje")})
        if len({p["agente"] for p in limpio}) != len(limpio) or sum(p["porcentaje"] for p in limpio) != 100:
            raise ErrorNegocio("Los porcentajes del perfil deben sumar 100% y no repetir agentes.", 422)
        final["agentes"] = limpio

    elif tipo == "espacio":
        _solo(cambio, ("id", *espacios.CAMPOS))
        if cambio.get("id") is not None:
            antes = {"id": cambio["id"], **j(espacios.fila(con, _entero(cambio["id"], 1, 2 ** 53, "El id del espacio"))["config"])}
        final = {"id": antes.get("id"), **espacios.validar(con, cambio, antes)}
        suben = espacios.limites_que_suben(con, final, antes)
        if suben and not panel:     # ni siquiera queda por confirmar: eso lo decide la persona desde el panel
            raise ErrorNegocio(f"Los límites de un espacio solo los sube la persona en el panel: {', '.join(suben)}.", 403)

    resumen = [{"campo": k, "antes": antes.get(k), "despues": v} for k, v in final.items() if antes.get(k) != v]
    if not resumen:
        raise ErrorNegocio("Ese cambio no modifica nada.", 422)
    return final, resumen, razones


def _guardar(con, tipo, f, actor):
    d = lambda x: json.dumps(x, ensure_ascii=False)
    if tipo == "limites":
        guardar_ajuste(con, "limites", f)
    elif tipo == "modo":
        poner_modo(con, f["modo"], f.get("aprobar_pendientes", False))
    elif tipo == "horario":
        guardar_ajuste(con, tipo, f[tipo])
    elif tipo == "repo":
        con.execute("INSERT INTO repos VALUES(?,?) ON CONFLICT(nombre) DO UPDATE SET activo=excluded.activo",
                    (f["nombre"], f["activo"]))
    elif tipo == "agente":
        con.execute("INSERT INTO agentes VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET nombre=excluded.nombre,"
                    "descripcion=excluded.descripcion, instrucciones=excluded.instrucciones, modelo=excluded.modelo,"
                    "herramientas=excluded.herramientas, max_turnos=excluded.max_turnos, "
                    "max_minutos=excluded.max_minutos, activo=excluded.activo",
                    (f["id"], f["nombre"], f["descripcion"], f["instrucciones"], f["modelo"], d(f["herramientas"]),
                     f["max_turnos"], f["max_minutos"], f["activo"]))
    elif tipo == "perfil":
        con.execute("INSERT INTO perfiles VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET nombre=excluded.nombre,"
                    "descripcion=excluded.descripcion, agentes=excluded.agentes, activo=excluded.activo",
                    (f["id"], f["nombre"], f["descripcion"], d(f["agentes"]), f["activo"]))
    elif tipo == "espacio":
        return espacios.guardar(con, {k: f[k] for k in espacios.CAMPOS if k in f}, f["id"], actor)
    registrar(con, actor, "configuracion", f"{tipo} {f.get('id') or f.get('nombre') or ''}".strip())


def previsualizar(con, cfg, tipo, cambio):
    _, resumen, razones = evaluar(con, tipo, cambio)
    codigo = secrets.token_urlsafe(9)
    caduca = ahora() + cfg.codigo_minutos * 60
    con.execute("UPDATE cambios SET estado='caducado', codigo_hash=NULL WHERE estado='previsualizado' AND caduca<=?", (ahora(),))
    con.execute("INSERT INTO cambios(tipo,cambio,resumen,razones,codigo_hash,caduca,estado,creado) "
                "VALUES(?,?,?,?,?,?,'previsualizado',?)",
                (tipo, json.dumps(cambio), json.dumps(resumen, ensure_ascii=False),
                 json.dumps(razones, ensure_ascii=False), huella(codigo), caduca, ahora()))
    return {"codigo": codigo, "caduca_en_segundos": cfg.codigo_minutos * 60, "cambios": resumen,
            "requiere_panel": bool(razones), "razones": razones, **_apaga(con, tipo, cambio)}


def _apaga(con, tipo, cambio):
    """Aviso si el cambio apaga un espacio que hoy trabaja solo."""
    if tipo == "agente":
        nombres = espacios.usan(con, cambio["id"])
    elif tipo == "espacio" and cambio.get("id") and set(cambio) - {"id", "nombre"}:
        e = espacios.fila(con, cambio["id"])
        nombres = [j(e["config"])["nombre"]] if e["estado"] != "apagado" else []
    else:
        nombres = []
    return {"aviso": f"Al aplicarlo se apaga: {', '.join(nombres)}. La persona lo enciende otra vez en el panel."} if nombres else {}


def _revalidar(con, x):
    final, resumen, razones = evaluar(con, x["tipo"], j(x["cambio"]))
    if resumen != j(x["resumen"]):
        raise ErrorNegocio("La configuración cambió desde la vista previa. Vuelve a previsualizar.")
    return final, razones


def aplicar(con, codigo):
    x = con.execute("SELECT * FROM cambios WHERE codigo_hash=? AND estado='previsualizado' AND caduca>?",
                    (huella(str(codigo)), ahora())).fetchone()
    if not x:
        raise ErrorNegocio("El código no existe, ya se usó o caducó. Vuelve a previsualizar.", 403)
    final, razones = _revalidar(con, x)
    estado = "espera_panel" if razones else "aplicado"
    eid = None if razones else _guardar(con, x["tipo"], final, "admin")
    con.execute("UPDATE cambios SET estado=?, codigo_hash=NULL, resuelto=? WHERE id=?",
                (estado, None if razones else ahora(), x["id"]))
    return {"estado": estado, "mensaje": "Falta confirmarlo en el panel con la contraseña." if razones else "Aplicado.",
            **({"espacio_id": eid, "siguiente_paso": "La persona lo revisa y lo enciende en el panel, en Espacios."} if eid else {})}


def resolver_en_panel(con, id_, aprobar):
    x = con.execute("SELECT * FROM cambios WHERE id=? AND estado='espera_panel'", (id_,)).fetchone()
    if not x:
        raise ErrorNegocio("Ese cambio ya no está pendiente.", 404)
    if aprobar:
        final, _ = _revalidar(con, x)
        _guardar(con, x["tipo"], final, "panel")
    con.execute("UPDATE cambios SET estado=?, resuelto=? WHERE id=?",
                ("aplicado" if aprobar else "rechazado", ahora(), id_))


def aplicar_desde_panel(con, tipo, cambio, confirmado):
    pendientes = tipo == "modo" and cambio.get("modo") == "automatico" and cambio.pop("aprobar_pendientes", False) is True
    final, resumen, razones = evaluar(con, tipo, cambio, panel=True)
    if razones and not confirmado:
        raise ErrorNegocio(" ".join(razones) + " Confirma con tu contraseña.", 403, "requiere_clave")
    _guardar(con, tipo, {**final, "aprobar_pendientes": True} if pendientes else final, "panel")
    return resumen
