"""Configuración local y topes duros. Todo lo propio de una instalación vive en config.local.json.

Derivado de leftover (MIT, (c) su autor original; aviso completo en LICENSE.leftover).
"""
import ipaddress
import json
import math
import os
import re
import shutil
import time
from pathlib import Path
from urllib.parse import urlsplit

HERRAMIENTAS = ("Read", "Glob", "Grep", "Edit", "Write", "WebSearch", "WebFetch", "Bash")
COMANDOS_PROHIBIDOS = {"sudo", "su", "docker", "podman", "systemctl", "ssh", "scp", "bash", "sh",
                       "dash", "zsh", "env", "xargs", "curl", "wget", "nc", "socat", "bwrap", "claude"}
RED_CGNAT = ipaddress.ip_network("100.64.0.0/10")

PREDETERMINADOS = {
    "servidor_url": None, "archivo_token": None, "archivo_topes": None, "carpeta_datos": None, "carpeta_salida": None,
    "archivo_llave_api": None,
    "claude": "claude", "carpeta_claude": None, "aislamiento": "bwrap", "modo_pruebas": False,
    "modelos": ["haiku", "sonnet", "opus"], "modelo": "sonnet",
    "herramientas": ["Read", "Glob", "Grep", "Edit", "Write"],
    "comandos": [], "dominios_comandos": [],
    "dominios_claude": ["api.anthropic.com", "platform.claude.com", "console.anthropic.com"],
    "limpieza": {"dias": 14, "trabajo_mb": 5120, "registros_mb": 512}, "disco_libre_min_mb": 2048,
    "rutas_solo_lectura": [], "repos": {}, "relevo": False,
    "identidad_git": {"nombre": "Agente", "correo": "agente@localhost"},
}


class ErrorConfiguracion(Exception):
    pass


def leer_json(ruta):
    try:
        dato = json.loads(Path(ruta).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise ErrorConfiguracion("No se pudo leer {}: {}".format(ruta, e))
    if not isinstance(dato, dict):
        raise ErrorConfiguracion("{} debe contener un objeto JSON".format(ruta))
    return dato


def _url_segura(url):
    try:
        p = urlsplit(url or "")
        anfitrion = p.hostname
    except ValueError:
        return False
    if not anfitrion or p.username or p.password or p.query or p.fragment:
        return False
    if p.scheme == "https":
        return True
    if p.scheme != "http":
        return False
    if anfitrion == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(anfitrion)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or (ip.version == 4 and ip in RED_CGNAT)


def _lista_textos(cfg, clave):
    v = cfg[clave]
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        raise ErrorConfiguracion("«{}» debe ser una lista de textos".format(clave))
    return v


def comando_valido(c):
    """Si ese texto puede estar en «comandos»."""
    partes = c.split()
    return not (not re.fullmatch(r"[A-Za-z0-9_./-][A-Za-z0-9_ ./:=*-]*", c) or not partes
                or os.path.basename(partes[0]) in COMANDOS_PROHIBIDOS or "*" in partes[0]
                or os.path.basename(partes[0]) == "git" and (
                    len(partes) < 2 or "*" in partes[1] or partes[1].startswith("-")
                    or partes[1] in ("push", "config", "remote")))


def cargar_config(ruta):
    ruta = Path(ruta).resolve()
    dato = leer_json(ruta)
    sobran = set(dato) - set(PREDETERMINADOS)
    if sobran:
        raise ErrorConfiguracion("Claves desconocidas: " + ", ".join(sorted(sobran)))
    cfg = dict(PREDETERMINADOS, **dato)
    if not isinstance(cfg["servidor_url"], str) or not _url_segura(cfg["servidor_url"]):
        raise ErrorConfiguracion("servidor_url debe ser https, o http solo hacia una IP local o privada")
    cfg["servidor_url"] = cfg["servidor_url"].rstrip("/")
    for clave in ("archivo_token", "archivo_topes", "carpeta_datos"):
        if not isinstance(cfg[clave], str) or not cfg[clave]:
            raise ErrorConfiguracion("Falta «{}»".format(clave))
        cfg[clave] = str((ruta.parent / os.path.expanduser(cfg[clave])).resolve())
    if cfg["archivo_llave_api"] is not None:
        if not isinstance(cfg["archivo_llave_api"], str) or not cfg["archivo_llave_api"]:
            raise ErrorConfiguracion("«archivo_llave_api» lleva la ruta de un archivo")
        cfg["archivo_llave_api"] = str((ruta.parent / os.path.expanduser(cfg["archivo_llave_api"])).resolve())
    if cfg["carpeta_salida"] is not None and not os.path.isabs(str(cfg["carpeta_salida"])):
        raise ErrorConfiguracion("«carpeta_salida» lleva una ruta absoluta")
    if cfg["carpeta_claude"]:
        cfg["carpeta_claude"] = str(Path(cfg["carpeta_claude"]).expanduser().resolve())
    if cfg["aislamiento"] not in ("bwrap", "ninguno"):
        raise ErrorConfiguracion("aislamiento debe ser «bwrap» o «ninguno»")
    if cfg["aislamiento"] == "ninguno" and cfg["modo_pruebas"] is not True:
        raise ErrorConfiguracion("Sin aislamiento solo se permite con modo_pruebas en true")
    if cfg["aislamiento"] == "bwrap" and not cfg["carpeta_claude"]:
        raise ErrorConfiguracion("Con bwrap hay que indicar carpeta_claude (CLAUDE_CONFIG_DIR propio)")
    fuera = set(_lista_textos(cfg, "herramientas")) - set(HERRAMIENTAS)
    if fuera:
        raise ErrorConfiguracion("Herramientas fuera de la lista cerrada: " + ", ".join(sorted(fuera)))
    for c in _lista_textos(cfg, "comandos"):
        if not comando_valido(c):
            raise ErrorConfiguracion("Comando no permitido en «comandos»: {}".format(c))
    for m in _lista_textos(cfg, "modelos"):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._\[\]-]*", m):
            raise ErrorConfiguracion("Modelo no válido: {}".format(m))
    if cfg["modelo"] not in cfg["modelos"]:
        raise ErrorConfiguracion("«modelo» debe estar en «modelos»")
    for clave in ("dominios_comandos", "dominios_claude"):
        for d in _lista_textos(cfg, clave):
            if not re.fullmatch(r"(\*\.)?([A-Za-z0-9-]+\.)+[A-Za-z][A-Za-z0-9-]*", d):
                raise ErrorConfiguracion("Dominio no válido en «{}»: {}".format(clave, d))
    limpieza = PREDETERMINADOS["limpieza"]
    if not isinstance(cfg["limpieza"], dict) or set(cfg["limpieza"]) - set(limpieza):
        raise ErrorConfiguracion("«limpieza» solo lleva: " + ", ".join(sorted(limpieza)))
    cfg["limpieza"] = dict(limpieza, **cfg["limpieza"])
    for k, v in list(cfg["limpieza"].items()) + [("disco_libre_min_mb", cfg["disco_libre_min_mb"])]:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < 1e9:
            raise ErrorConfiguracion("«{}» debe ser un número mayor que 0".format(k))
    for r in _lista_textos(cfg, "rutas_solo_lectura"):
        if not os.path.isabs(r):
            raise ErrorConfiguracion("rutas_solo_lectura lleva rutas absolutas")
    if not isinstance(cfg["repos"], dict):
        raise ErrorConfiguracion("«repos» debe ser un objeto {nombre: {ruta, rama}}")
    for nombre, r in cfg["repos"].items():
        if not isinstance(r, dict) or not os.path.isabs(str(r.get("ruta", ""))):
            raise ErrorConfiguracion("El repo {} necesita una ruta absoluta".format(nombre))
        if not isinstance(r.get("permitir", []), list):
            raise ErrorConfiguracion("«permitir» del repo {} debe ser una lista".format(nombre))
        if not isinstance(r.get("relevos", False), bool):
            raise ErrorConfiguracion("«relevos» del repo {} debe ser true o false".format(nombre))
        if r.get("rama") is not None and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", str(r["rama"])):
            raise ErrorConfiguracion("Rama no válida en el repo {}".format(nombre))
    if not isinstance(cfg["relevo"], bool):
        raise ErrorConfiguracion("«relevo» debe ser true o false")
    if cfg["relevo"] and (cfg["repos"] or cfg["carpeta_salida"]):
        raise ErrorConfiguracion("Un relevo no lleva repos ni carpeta_salida: se los pasa el equipo principal")
    return cfg


def aceptadas(cfg):
    """Modelos, herramientas y repos (solo el nombre) que una tarea puede pedir hoy aquí; van en el latido."""
    sin_bash = cfg["aislamiento"] == "bwrap" and not shutil.which("socat")
    compartidos = [n for n, r in cfg["repos"].items() if r.get("relevos")]
    return {"modelos": list(cfg["modelos"]),
            "herramientas": [h for h in cfg["herramientas"] if not (h == "Bash" and sin_bash)],
            "repos": [] if cfg["relevo"] else list(cfg["repos"]),
            "espacios": True,       # sabe montar archivos de rondas anteriores
            **({"recibe_repos": True} if cfg["relevo"] else {}),
            # lo que necesitan esos repos: cada relevo lo compara con lo que tiene
            **({"compartidos": compartidos, "comandos": [c for c in cfg["comandos"] if len(c) <= 200][:200]} if compartidos else {})}


def leer_token(ruta):
    try:
        token = Path(ruta).read_text(encoding="utf-8").strip()
    except OSError as e:
        raise ErrorConfiguracion("No se pudo leer el archivo del token: {}".format(e.strerror))
    if not re.match(r"^[\x21-\x7e]{16,}$", token):
        raise ErrorConfiguracion("El token del vigilante está vacío, es corto o tiene espacios")
    return token


# ---- topes ---------------------------------------------------------------------------------

# clave: (mínimo, máximo, función que elige el más estricto)
REGLAS_TOPES = {
    "reserva_semanal": (0, 100, max),
    "tope_cinco_horas": (0, 100, min),
    "max_turnos": (1, 1000, min),
    "max_minutos": (1, 1440, min),
    "max_paralelo": (0, 16, min),
    "lectura_max_segundos": (30, 300, min),
}


def _numero(clave, v):
    bajo, alto, _ = REGLAS_TOPES[clave]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not bajo <= v <= alto:
        raise ErrorConfiguracion("Tope «{}» no válido: {!r}".format(clave, v))
    return v


def cargar_topes(ruta):
    """Los topes duros deben estar completos: si falta uno, no se arranca."""
    dato = leer_json(ruta)
    esperadas = set(REGLAS_TOPES) | {"automatico_permitido"}
    if set(dato) - {"a_fondo", "creditos"} != esperadas:
        raise ErrorConfiguracion("El archivo de topes debe tener exactamente: " + ", ".join(sorted(esperadas)))
    for k in REGLAS_TOPES:
        _numero(k, dato[k])
    if not isinstance(dato["automatico_permitido"], bool):
        raise ErrorConfiguracion("automatico_permitido debe ser true o false")
    f = dato.get("a_fondo")
    if f is not None and (not isinstance(f, dict) or set(f) != {"reserva_semanal", "tope_cinco_horas"}
                          or not 1 <= _numero("reserva_semanal", f["reserva_semanal"]) or not _numero("tope_cinco_horas", f["tope_cinco_horas"]) <= 99):
        raise ErrorConfiguracion("«a_fondo» lleva reserva_semanal (1 o más) y tope_cinco_horas (99 o menos)")
    c = dato.get("creditos")
    if c is not None:
        if not isinstance(c, dict) or set(c) != {"usd_tarea", "usd_dia", "usd_total"} or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in c.values()) \
                or not 0.05 <= c["usd_tarea"] <= c["usd_dia"] <= c["usd_total"] <= 100000:
            raise ErrorConfiguracion("«creditos» lleva usd_tarea, usd_dia y usd_total, de menor a mayor")
    return dato


def topes_de_ahora(duros, hasta):
    """Los duros, o los de «a_fondo» mientras la persona lo tenga puesto en el panel."""
    r = {k: v for k, v in duros.items() if k != "a_fondo"}
    if duros.get("a_fondo") and isinstance(hasta, (int, float)) and hasta > time.time():
        r.update(duros["a_fondo"])
    return r


def combinar_topes(duros, config_corrida):
    """Gana siempre el valor más estricto. Un valor ilegible en la corrida es un error, no se ignora."""
    config_corrida = config_corrida or {}
    if not isinstance(config_corrida, dict):
        raise ErrorConfiguracion("La configuración de la corrida no es un objeto")
    capas = [config_corrida]
    for clave in ("topes", "limites"):
        if config_corrida.get(clave) is not None:
            if not isinstance(config_corrida[clave], dict):
                raise ErrorConfiguracion("«{}» de la corrida no es un objeto".format(clave))
            capas.append(config_corrida[clave])
    r = dict(duros)
    for capa in capas:
        for k, (_, _, elegir) in REGLAS_TOPES.items():
            if capa.get(k) is not None:
                r[k] = elegir(r[k], _numero(k, capa[k]))
        if capa.get("automatico_permitido") is False:
            r["automatico_permitido"] = False
    return r
