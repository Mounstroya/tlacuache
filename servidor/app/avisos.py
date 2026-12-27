"""Avisos al celular con Web Push: sin cuentas ni servicios contratados, solo el estándar del navegador.

El mensaje pasa por el servicio de push del navegador (Google, Apple, Mozilla o Microsoft) y va cifrado para el
dispositivo (RFC 8291). Aun así solo lleva el tipo de aviso y el número de corrida: nunca objetivos, textos de los
agentes ni motivos."""
import asyncio
import base64
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import negocio as n
from .db import ahora, ajuste, guardar_ajuste

log = logging.getLogger(__name__)
CADA = 5                    # segundos entre revisiones
MAX_DISPOSITIVOS = 10
MAX_FALLOS = 10
SIN_VIGILANTE = 600         # segundos sin latidos, con una corrida activa, para avisar que se atoró
MAX_POR_VUELTA = 5          # más que eso se junta en un solo aviso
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
    return {"clave": b64(_punto(_llave(con).public_key())), "dispositivos": [dict(d) for d in con.execute(
        "SELECT id, nombre, creado, ultimo_ok, fallos FROM dispositivos ORDER BY id")]}


def suscribir(con, endpoint, p256dh, auth, nombre=""):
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
    con.execute("INSERT INTO dispositivos(endpoint,p256dh,auth,nombre,creado) VALUES(?,?,?,?,?) ON CONFLICT(endpoint) "
                "DO UPDATE SET p256dh=excluded.p256dh, auth=excluded.auth, nombre=excluded.nombre, fallos=0",
                (endpoint, p256dh, auth, " ".join(nombre.split())[:60] or "Dispositivo", ahora()))
    return con.execute("SELECT id FROM dispositivos WHERE endpoint=?", (endpoint,)).fetchone()["id"]


def quitar(con, id_):
    con.execute("DELETE FROM dispositivos WHERE id=?", (id_,))


def mandar(base, cfg, avisos, solo=None):
    """Manda cada aviso a cada dispositivo. Devuelve cuántos aceptó el servicio de push. No usa la base mientras envía."""
    with base.escribir() as con:
        llave = _llave(con)
        disp = [dict(d) for d in con.execute("SELECT * FROM dispositivos WHERE ? IS NULL OR id=?", (solo, solo))]
    aceptados = 0
    for d in disp:
        for aviso in avisos:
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
def _aviso(titulo, texto, ruta="", marca=None):
    return {"titulo": titulo, "texto": texto, "ruta": ruta, "marca": marca or titulo}


def _de_evento(e):
    c = e["corrida_id"]
    ruta = f"corrida/{c}"
    if e["tipo"] == "corrida_terminada":
        return _aviso(f"Terminó la corrida {c}", "Ya puedes ver y calificar los resultados.", ruta, ruta)
    if e["tipo"] == "corrida_fallida":
        return _aviso(f"La corrida {c} se detuvo", "Abre Tlacuache para ver qué pasó.", ruta, ruta)
    if e["tipo"] == "corrida_creada" and e["actor"] != "panel" and e["texto"] == "Corrida propuesta":
        return _aviso(f"Corrida {c} por aprobar", "No empieza hasta que la apruebes.", ruta, ruta)
    if e["tipo"] == "pedido":
        return _aviso("Un agente necesita tu respuesta", f"Es sobre la corrida {c}.", "", f"pedido-{e['id']}")
    if e["tipo"] == "stop" and e["actor"] != "panel":
        return _aviso("STOP puesto", "No se inicia nada hasta que lo quites.")
    return None


def pendientes(con, cfg):
    """Lo nuevo desde la última vuelta. Guarda hasta dónde llegó antes de enviar: nunca avisa dos veces lo mismo."""
    antes = ajuste(con, "avisos") or {}
    hoy = {"evento": con.execute("SELECT COALESCE(MAX(id),0) FROM eventos").fetchone()[0],
           "cambio": con.execute("SELECT COALESCE(MAX(id),0) FROM cambios").fetchone()[0],
           "sobrante": antes.get("sobrante", 0), "atorada": antes.get("atorada")}
    lista = []
    if antes:
        for e in con.execute("SELECT * FROM eventos WHERE id>? ORDER BY id", (antes["evento"],)):
            lista.append(_de_evento(e))
        if con.execute("SELECT 1 FROM cambios WHERE id>? AND estado='espera_panel'", (antes["cambio"],)).fetchone():
            lista.append(_aviso("Un cambio espera tu contraseña", "Se pidió desde Claude y afloja una protección."))
    activa = con.execute(f"SELECT id, activada FROM corridas WHERE {n.ACTIVA}").fetchone()
    visto = max(n.vigilante(con).get("recibido") or 0, activa["activada"] or 0) if activa else 0
    if not activa or ahora() - visto <= SIN_VIGILANTE:
        hoy["atorada"] = None
    elif hoy["atorada"] != activa["id"]:
        hoy["atorada"] = activa["id"]
        lista.append(_aviso("El vigilante no responde", f"La corrida {activa['id']} no avanza. Revisa el equipo donde corre.",
                            f"corrida/{activa['id']}"))
    s = n.sobrante(con, cfg)
    if s and abs(s["reinicia"] - hoy["sobrante"]) > 3600:   # una vez por semana; la hora del reinicio varía segundos
        hoy["sobrante"] = s["reinicia"]
        lista.append(_aviso("Te sobra uso esta semana", "Abre Tlacuache para elegir en qué aprovecharlo."))
    if hoy != antes:
        guardar_ajuste(con, "avisos", hoy)
    lista = [a for a in lista if a]
    if len(lista) > MAX_POR_VUELTA:
        lista = [_aviso("Hay novedades en Tlacuache", f"{len(lista)} avisos nuevos.")]
    return lista


def revisar(base, cfg):
    with base.escribir() as con:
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
