"""Contraseña (scrypt), sesiones del panel, límite de intentos y comparación de tokens."""
import base64
import hashlib
import hmac
import secrets
import threading

from .db import ahora, ajuste, guardar_ajuste

N, R, P = 2 ** 15, 8, 1
_cupo = threading.Semaphore(2)  # cada verificación usa unos 32 MB
VENTANA = 15 * 60
MAX_POR_IP = 5
MAX_GLOBAL = 20
INACTIVIDAD = 24 * 3600


def huella(valor: str) -> str:
    return hashlib.sha256(valor.encode()).hexdigest()


def iguales(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _derivar(clave: str, sal: bytes, n: int, r: int, p: int) -> bytes:
    with _cupo:
        return hashlib.scrypt(clave.encode(), salt=sal, n=n, r=r, p=p, dklen=32, maxmem=128 * n * r * 2)


def crear_hash(clave: str, n: int = N) -> str:
    # Sin el signo $, que Docker Compose interpretaría como variable dentro de .env.
    sal = secrets.token_bytes(16)
    b = lambda x: base64.urlsafe_b64encode(x).decode()
    return f"scrypt:{n}:{R}:{P}:{b(sal)}:{b(_derivar(clave, sal, n, R, P))}"


def verificar_clave(clave: str, guardado: str) -> bool:
    try:
        _, n, r, p, sal, esperado = guardado.split(":")
        obtenido = _derivar(clave, base64.urlsafe_b64decode(sal), int(n), int(r), int(p))
        return hmac.compare_digest(obtenido, base64.urlsafe_b64decode(esperado))
    except (ValueError, TypeError):
        return False


def bearer(cabecera: str | None) -> str:
    esquema, _, token = (cabecera or "").partition(" ")
    return token.strip() if esquema.lower() == "bearer" else ""


class DemasiadosIntentos(Exception):
    pass


def comprobar_clave(base, cfg, clave: str, ip: str) -> bool:
    """Anota el intento antes de verificar, para que intentos simultáneos no se salten el límite."""
    t = ahora()
    with base.escribir() as con:
        con.execute("DELETE FROM intentos WHERE creado<?", (t - VENTANA,))
        propios = con.execute("SELECT COUNT(*) FROM intentos WHERE ip=?", (ip,)).fetchone()[0]
        todos = con.execute("SELECT COUNT(*) FROM intentos").fetchone()[0]
        if propios >= MAX_POR_IP or todos >= MAX_GLOBAL:
            raise DemasiadosIntentos()
        intento = con.execute("INSERT INTO intentos(ip,creado) VALUES(?,?)", (ip, t)).lastrowid
    if not verificar_clave(clave, cfg.clave_hash):
        return False
    with base.escribir() as con:
        con.execute("DELETE FROM intentos WHERE id=?", (intento,))
    return True


def abrir_sesion(base, cfg) -> tuple[str, str]:
    token, csrf, t = secrets.token_urlsafe(32), secrets.token_urlsafe(32), ahora()
    with base.escribir() as con:
        con.execute("DELETE FROM sesiones WHERE creada<? OR vista<?",
                    (t - cfg.sesion_dias * 86400, t - INACTIVIDAD))
        con.execute("INSERT INTO sesiones VALUES(?,?,?,?)", (huella(token), csrf, t, t))
    return token, csrf


def cerrar_sesiones_si_cambio_la_clave(base, cfg):
    actual = huella(cfg.clave_hash)
    with base.escribir() as con:
        if ajuste(con, "clave_huella") != actual:
            con.execute("DELETE FROM sesiones")
            guardar_ajuste(con, "clave_huella", actual)


def leer_sesion(base, cfg, token: str | None):
    if not token:
        return None
    t = ahora()
    with base.leer() as con:
        s = con.execute("SELECT * FROM sesiones WHERE token_hash=? AND creada>? AND vista>?",
                        (huella(token), t - cfg.sesion_dias * 86400, t - INACTIVIDAD)).fetchone()
    if s and t - s["vista"] > 300:
        with base.escribir() as con:
            con.execute("UPDATE sesiones SET vista=? WHERE token_hash=?", (t, s["token_hash"]))
    return dict(s) if s else None


def cerrar_sesion(base, token: str):
    with base.escribir() as con:
        con.execute("DELETE FROM sesiones WHERE token_hash=?", (huella(token),))
