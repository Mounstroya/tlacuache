"""Avisos al celular con Web Push: sin cuentas ni servicios contratados, solo el estándar del navegador.

El mensaje pasa por el servicio de push del navegador (Google, Apple, Mozilla o Microsoft) y va cifrado para el
dispositivo (RFC 8291). Aun así solo lleva el tipo de aviso, el número de corrida y cuántas cosas hay: nunca objetivos,
textos de los agentes ni motivos."""
import asyncio
import base64
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import acciones, hallazgos, negocio as n, textos
from .db import ahora, ajuste, guardar_ajuste

log = logging.getLogger(__name__)
CADA = 5                    # segundos entre revisiones
MAX_DISPOSITIVOS = 10
MAX_FALLOS = 10
SIN_VIGILANTE = 600         # segundos sin latidos, con una corrida activa, para avisar que se atoró
MAX_POR_VUELTA = 5          # más que eso se junta en un solo aviso
NOCHE = "22:00"              # con el resumen de la mañana, desde esta hora se guarda lo que puede esperar
ESPERAN = ("corrida_terminada", "espacio_vacio")   # una corrida por aprobar avisa siempre en el momento
DURA = 24 * 3600            # cuánto guarda el aviso el servicio de push si el celular está apagado
# Solo servicios de push conocidos: así el servidor no hace peticiones a donde diga un tercero.
SERVICIOS = re.compile(r"(fcm\.googleapis\.com|jmt17\.google\.com|([a-z0-9-]+\.)+push\.services\.mozilla\.com|"
                       r"([a-z0-9-]+\.)*push\.apple\.com|([a-z0-9-]+\.)+notify\.windows\.com)")


def b64(datos):
    return base64.urlsafe_b64encode(datos).decode().rstrip("=")


def de_b64(texto):
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _punto(publica):
    return publica.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


# ---------------------------------------------------------------- llaves y cifrado
def _llave(con):
    """La llave que identifica a este servidor ante los servicios de push. Se crea sola la primera vez."""
    pem = ajuste(con, "llave_avisos")
    if not pem:
        pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        guardar_ajuste(con, "llave_avisos", pem)
    return serialization.load_pem_private_key(pem.encode(), None)


def cifrar(datos, p256dh, auth, efimera=None, sal=None):
    """Cuerpo `aes128gcm` de RFC 8291. `efimera` y `sal` solo se pasan en las pruebas."""
    efimera, sal = efimera or ec.generate_private_key(ec.SECP256R1()), sal or os.urandom(16)
    suya, mia = de_b64(p256dh), _punto(efimera.public_key())
    comun = efimera.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), suya))

    def derivar(base, sal_, info, largo):
        return HKDF(hashes.SHA256(), largo, sal_, info).derive(base)

    ikm = derivar(comun, de_b64(auth), b"WebPush: info\0" + suya + mia, 32)
    clave = derivar(ikm, sal, b"Content-Encoding: aes128gcm\0", 16)
    nonce = derivar(ikm, sal, b"Content-Encoding: nonce\0", 12)
    return sal + (4096).to_bytes(4, "big") + bytes([len(mia)]) + mia + AESGCM(clave).encrypt(nonce, datos + b"\x02", None)


class _SinDesvios(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


_red = urllib.request.build_opener(_SinDesvios)


def _enviar(llave, contacto, disp, aviso):
    """Código HTTP del servicio de push, o 0 si no hubo conexión."""
    u = urlsplit(disp["endpoint"])
    t = jwt.encode({"aud": f"https://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": contacto}, llave, "ES256")
    pet = urllib.request.Request(
        disp["endpoint"], method="POST",
        data=cifrar(json.dumps(aviso, ensure_ascii=False).encode(), disp["p256dh"], disp["auth"]),
        headers={"Authorization": f"vapid t={t}, k={b64(_punto(llave.public_key()))}", "Content-Encoding": "aes128gcm",
                 "Content-Type": "application/octet-stream", "TTL": str(DURA), "Urgency": "high"})
    try:
        with _red.open(pet, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


# ---------------------------------------------------------------- dispositivos
def estado(con):
    return {"clave": b64(_punto(_llave(con).public_key())), "manana": manana(con), "dispositivos": [dict(d) for d in con.execute(
        "SELECT id, nombre, creado, ultimo_ok, fallos, idioma FROM dispositivos ORDER BY id")]}


def manana(con):
    return ajuste(con, "manana") or {"activo": True, "hora": "08:00"}


def guardar_manana(con, activo, hora):
    if not re.fullmatch(r"(0[4-9]|1[01]):[0-5]\d|12:00", hora):
        raise n.ErrorNegocio("La hora del resumen va entre 04:00 y 12:00.", 422)
    guardar_ajuste(con, "manana", {"activo": activo, "hora": hora})
    return manana(con)


def _idioma(idioma):
    if idioma not in textos.IDIOMAS:
        raise n.ErrorNegocio("Ese idioma no está disponible.", 422)
    return idioma


def poner_idioma(con, id_, idioma):
    if not con.execute("UPDATE dispositivos SET idioma=? WHERE id=?", (_idioma(idioma), id_)).rowcount:
        raise n.ErrorNegocio("Ese dispositivo no existe.", 404)


def suscribir(con, endpoint, p256dh, auth, nombre="", idioma=None):
    idioma = idioma and _idioma(idioma)
    u = urlsplit(endpoint)
    if len(endpoint) > 1000 or u.scheme != "https" or not SERVICIOS.fullmatch(u.netloc.lower()):
        raise n.ErrorNegocio("Ese navegador usa un servicio de avisos que no se reconoce.", 422)
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), de_b64(p256dh))
        assert len(de_b64(auth)) == 16
    except Exception:
        raise n.ErrorNegocio("La suscripción del navegador no es válida.", 422) from None
    if con.execute("SELECT COUNT(*) FROM dispositivos WHERE endpoint<>?", (endpoint,)).fetchone()[0] >= MAX_DISPOSITIVOS:
        raise n.ErrorNegocio(f"Ya hay {MAX_DISPOSITIVOS} dispositivos con avisos. Quita uno primero.")
    con.execute("INSERT INTO dispositivos(endpoint,p256dh,auth,nombre,creado,idioma) VALUES(?,?,?,?,?,?) ON CONFLICT(endpoint) "
                "DO UPDATE SET p256dh=excluded.p256dh, auth=excluded.auth, nombre=excluded.nombre, fallos=0, idioma=COALESCE(?,idioma)",
                (endpoint, p256dh, auth, " ".join(nombre.split())[:60] or "Dispositivo", ahora(), idioma or "es", idioma))
    return con.execute("SELECT id FROM dispositivos WHERE endpoint=?", (endpoint,)).fetchone()["id"]


def quitar(con, id_):
    con.execute("DELETE FROM dispositivos WHERE id=?", (id_,))


def mandar(base, cfg, avisos, solo=None):
    """Manda cada aviso a cada dispositivo, en su idioma. Devuelve cuántos aceptó el servicio de push. No usa la base mientras envía."""
    with base.escribir() as con:
        llave = _llave(con)
        disp = [dict(d) for d in con.execute("SELECT * FROM dispositivos WHERE ? IS NULL OR id=?", (solo, solo))]
    aceptados = 0
    for d in disp:
        for aviso in (en_idioma(a, d["idioma"]) for a in avisos):
            codigo = _enviar(llave, cfg.contacto_avisos, d, aviso)
            if codigo in (0, 429) or codigo >= 500:     # falla pasajera: un intento más
                time.sleep(1)
                codigo = _enviar(llave, cfg.contacto_avisos, d, aviso)
            bien = 200 <= codigo < 300
            aceptados += bien
            with base.escribir() as con:
                if bien:
                    con.execute("UPDATE dispositivos SET ultimo_ok=?, fallos=0 WHERE id=?", (ahora(), d["id"]))
                elif codigo in (404, 410):              # quitó el permiso o desinstaló la app
                    quitar(con, d["id"])
                else:
                    log.warning("Aviso rechazado por el servicio de push: código %s", codigo)
                    con.execute("UPDATE dispositivos SET fallos=fallos+1 WHERE id=?", (d["id"],))
                    con.execute("DELETE FROM dispositivos WHERE id=? AND fallos>=?", (d["id"], MAX_FALLOS))
            if codigo in (404, 410):
                break
    return aceptados


# ---------------------------------------------------------------- qué se avisa
DECIDIR = ("aprobar", "rechazar", "aprobada", "aprobada_texto", "rechazada", "rechazada_texto", "no_aprobada", "no_rechazada",
           "no_se_pudo", "sin_conexion", "abrela")


def _aviso(que, ruta="", marca=None, decidir=None, **datos):
    """Todavía sin idioma: cada dispositivo recibe `aviso.<que>` en el suyo."""
    return {"que": que, "ruta": ruta, "marca": marca or que, "decidir": decidir, "datos": datos}


def en_idioma(a, idioma):
    """Lo que viaja al dispositivo. El service worker no tiene los catálogos: si se puede decidir ahí, lleva también sus frases."""
    datos = {k: ", ".join(textos.t(idioma, clave, {"n": n_}) for clave, n_ in v) if isinstance(v, list) else v for k, v in a["datos"].items()}
    r = {"titulo": textos.t(idioma, f"aviso.{a['que']}.titulo", datos), "texto": textos.t(idioma, f"aviso.{a['que']}.texto", datos),
         "ruta": a["ruta"], "marca": a["marca"], "idioma": idioma}
    if a["decidir"] is not None:
        r["decidir"] = a["decidir"]
        r["frases"] = {k: textos.t(idioma, f"aviso.decidir.{k}", {"corrida": a["decidir"]}) for k in DECIDIR}
    return r


def _de_evento(e):
    c = e["corrida_id"]
    ruta = f"corrida/{c}"
    if e["espacio_id"] and e["tipo"].startswith("corrida_"):
        return None     # las rondas de un espacio no avisan una por una: solo si el espacio se pausa
    if e["tipo"] == "espacio_vacio":
        return _aviso("descansa", "espacios", "espacio")
    if e["tipo"] == "espacio_pausa":
        return _aviso("espacio", "espacios", "espacio")
    if e["tipo"] == "corrida_terminada":
        return _aviso("terminada", ruta, ruta, corrida=c)
    if e["tipo"] == "corrida_fallida":
        return _aviso("fallida", ruta, ruta, corrida=c)
    if e["tipo"] == "corrida_creada" and e["actor"] != "panel" and e["texto"] == "Corrida propuesta" and e["corrida_estado"] == "propuesta":
        return _aviso("por_aprobar", ruta, ruta, decidir=c, corrida=c)
    if e["tipo"] == "pedido":
        return _aviso("pedido", "", f"pedido-{e['id']}", corrida=c)
    if e["tipo"] == "stop" and e["actor"] != "panel":
        return _aviso("stop")
    return None


def _cuantos(n_, que):
    return (f"aviso.manana.{que}.{textos.plural(n_)}", n_) if n_ else None


def _resumen(con, desde):
    """Lo de la noche en un aviso, solo con cantidades. None si no hay nada que contar."""
    def eventos(tipo):
        return con.execute("SELECT COUNT(DISTINCT corrida_id) FROM eventos WHERE tipo=? AND creado>? AND corrida_id NOT IN "
                           "(SELECT id FROM corridas WHERE espacio_id IS NOT NULL)", (tipo, desde)).fetchone()[0]
    rondas = con.execute("SELECT COUNT(*) FROM corridas WHERE espacio_id IS NOT NULL AND estado='terminada' AND terminada>?", (desde,)).fetchone()[0]
    descansa = con.execute("SELECT COUNT(*) FROM eventos WHERE tipo='espacio_vacio' AND creado>?", (desde,)).fetchone()[0]
    por_aprobar = con.execute("SELECT COUNT(*) FROM corridas WHERE estado='propuesta'").fetchone()[0]
    pedidos = con.execute("SELECT COUNT(*) FROM pedidos WHERE estado='pendiente'").fetchone()[0]
    novedades = [_cuantos(eventos("corrida_terminada"), "terminadas"), _cuantos(eventos("corrida_fallida"), "detenidas"),
                 _cuantos(rondas, "rondas"), _cuantos(descansa, "descansaron"), _cuantos(hallazgos.contar(con, desde), "por_ver"),
                 _cuantos(por_aprobar, "por_aprobar"), _cuantos(pedidos, "pedidos")]
    partes = [x for x in novedades if x]
    return _aviso("manana", partes=partes) if partes else None


def pendientes(con, cfg):
    """Lo nuevo desde la última vuelta. Guarda hasta dónde llegó antes de enviar: nunca avisa dos veces lo mismo."""
    antes = ajuste(con, "avisos") or {}
    hoy = {"evento": con.execute("SELECT COALESCE(MAX(id),0) FROM eventos").fetchone()[0],
           "cambio": con.execute("SELECT COALESCE(MAX(id),0) FROM cambios").fetchone()[0],
           "sobrante": antes.get("sobrante", 0), "atorada": antes.get("atorada"),
           "resumen": antes.get("resumen"), "resumen_en": antes.get("resumen_en")}
    lista, man = [], manana(con)
    local = datetime.fromtimestamp(ahora(), ZoneInfo(cfg.zona_horaria))
    noche = man["activo"] and n.en_horario(cfg, {"desde": NOCHE, "hasta": man["hora"]}, ahora())
    if not noche and hoy["resumen"] != local.date().isoformat():
        # La primera vez solo se anota: lo de antes de activarlo no se cuenta.
        if man["activo"] and antes.get("resumen"):
            lista.append(_resumen(con, antes.get("resumen_en") or ahora() - DURA))
        hoy["resumen"], hoy["resumen_en"] = local.date().isoformat(), ahora()
    if antes:
        for e in con.execute("SELECT e.*, c.espacio_id, c.estado corrida_estado FROM eventos e LEFT JOIN corridas c ON c.id=e.corrida_id WHERE e.id>? "
                             "ORDER BY e.id", (antes["evento"],)):
            if not (noche and e["tipo"] in ESPERAN):
                lista.append(_de_evento(e))
        if con.execute("SELECT 1 FROM cambios WHERE id>? AND estado='espera_panel'", (antes["cambio"],)).fetchone():
            lista.append(_aviso("cambio"))
    activa = con.execute(f"SELECT id, activada FROM corridas WHERE {n.ACTIVA} ORDER BY carril").fetchone()
    visto = max(n.vigilante(con).get("recibido") or 0, activa["activada"] or 0) if activa else 0
    if not activa or ahora() - visto <= SIN_VIGILANTE:
        hoy["atorada"] = None
    elif hoy["atorada"] != activa["id"]:
        hoy["atorada"] = activa["id"]
        lista.append(_aviso("atorada", f"corrida/{activa['id']}", corrida=activa["id"]))
    s = n.sobrante(con, cfg)
    if s and not noche and abs(s["reinicia"] - hoy["sobrante"]) > 3600:   # una vez por semana; la hora del reinicio varía segundos
        hoy["sobrante"] = s["reinicia"]
        lista.append(_aviso("sobrante"))
    if hoy != antes:
        guardar_ajuste(con, "avisos", hoy)
    lista = [a for a in lista if a]
    if len(lista) > MAX_POR_VUELTA:
        lista = [_aviso("varios", n=len(lista))]
    return lista


def revisar(base, cfg):
    with base.escribir() as con:
        acciones.proponer_repeticiones(con, cfg)
        n.aprobar_solas(con)    # antes de ver qué avisar: lo que ya se aprobó solo no se avisa «por aprobar»
        lista = pendientes(con, cfg)
        hay = con.execute("SELECT 1 FROM dispositivos").fetchone()
    return mandar(base, cfg, lista) if lista and hay else 0


async def vigilar(base, cfg):
    while True:
        await asyncio.sleep(CADA)
        try:
            await asyncio.to_thread(revisar, base, cfg)
        except Exception:
            log.exception("No se pudieron revisar los avisos")
