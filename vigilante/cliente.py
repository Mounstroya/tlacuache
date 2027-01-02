"""Comunicación con el servidor: latido, tareas y eventos con reintento.

Derivado de leftover (MIT, (c) su autor original; aviso completo en LICENSE.leftover).
"""
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

LIMITE_RESPUESTA = 5 * 1024 * 1024
FALLAS_MAX = 3


class ErrorServidor(Exception):
    def __init__(self, mensaje, codigo=None):
        super().__init__(mensaje)
        self.codigo = codigo


class _SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None     # el token no viaja a otra dirección


class Cliente:
    def __init__(self, url, token, espera=5):
        self.url, self._token, self.espera = url, token, espera
        self._abre = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SinRedireccion())

    def pedir(self, metodo, ruta, cuerpo=None):
        dato = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
        pet = urllib.request.Request(self.url + ruta, data=dato, method=metodo, headers={
            "Authorization": "Bearer " + self._token, "Content-Type": "application/json"})
        try:
            fin, texto = time.monotonic() + 2 * self.espera, b""
            with self._abre.open(pet, timeout=self.espera) as r:
                while len(texto) <= LIMITE_RESPUESTA:
                    trozo = r.read1(65536)
                    if not trozo:
                        break
                    texto += trozo
                    if time.monotonic() > fin:      # el límite de urllib es por lectura, no total
                        raise ErrorServidor("respuesta demasiado lenta")
            if len(texto) > LIMITE_RESPUESTA:
                raise ErrorServidor("respuesta demasiado grande")
            return json.loads(texto.decode("utf-8")) if texto.strip() else None
        except urllib.error.HTTPError as e:
            e.close()
            raise ErrorServidor("el servidor respondió {}".format(e.code), e.code)
        except (OSError, ValueError, RecursionError, http.client.HTTPException) as e:
            raise ErrorServidor("sin respuesta útil del servidor: {}".format(e))


    # Los archivos viajan aparte: tardan más que un latido y no caben en memoria.

    def subir(self, ruta, archivo, cabeceras, espera=60):
        with open(str(archivo), "rb") as f:
            pet = urllib.request.Request(self.url + ruta, data=f, method="PUT", headers=dict(cabeceras, **{
                "Authorization": "Bearer " + self._token, "Content-Type": "application/gzip",
                "Content-Length": str(os.fstat(f.fileno()).st_size)}))
            self._archivo(pet, espera, lambda r: r.read(65536))

    def bajar(self, ruta, destino, limite, cabeceras=None, espera=60):
        """Las cabeceras de la respuesta, o None si el servidor dice que todavía no lo tiene."""
        def guardar(r):
            if r.status == 202:
                return None
            total = 0
            with open(str(destino), "wb") as f:
                for trozo in iter(lambda: r.read(1 << 20), b""):
                    total += len(trozo)
                    if total > limite:
                        raise ErrorServidor("el archivo es demasiado grande")
                    f.write(trozo)
            return {k.lower(): v for k, v in r.headers.items()}
        pet = urllib.request.Request(self.url + ruta, headers=dict(cabeceras or {}, Authorization="Bearer " + self._token))
        return self._archivo(pet, espera, guardar)

    def _archivo(self, pet, espera, f):
        try:
            with self._abre.open(pet, timeout=espera) as r:
                return f(r)
        except urllib.error.HTTPError as e:
            e.close()
            raise ErrorServidor("el servidor respondió {}".format(e.code), e.code)
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise ErrorServidor("se cortó el envío de archivos: {}".format(e))


def guardar_json(ruta, dato):
    tmp = Path(str(ruta) + ".tmp")
    # un carácter suelto no codificable queda como \\udXXX, que en JSON es válido
    with open(str(tmp), "w", encoding="utf-8", errors="backslashreplace") as f:
        json.dump(dato, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(str(tmp), str(ruta))


class Buzon:
    """Eventos en orden y en disco: si el servidor cae, se entregan cuando vuelva."""

    def __init__(self, cliente, carpeta, registrar):
        self.cliente, self.registrar = cliente, registrar
        self.ruta, self.rechazados = Path(carpeta, "buzon.json"), Path(carpeta, "rechazados.jsonl")
        self.candado, self.envio = threading.Lock(), threading.Lock()
        self.cola = json.loads(self.ruta.read_text(encoding="utf-8")) if self.ruta.exists() else []

    def poner(self, tarea_id, evento):
        with self.candado:
            # el identificador se guarda con el evento: cada reintento lleva el mismo
            self.cola.append({"tarea": tarea_id, "evento": dict(evento, evento_id=str(uuid.uuid4()))})
            guardar_json(self.ruta, self.cola)

    def vacio(self):
        with self.candado:
            return not self.cola

    def enviar(self, limite=5):
        """Envía lo pendiente. True si quedó vacío."""
        fin = time.monotonic() + limite
        with self.envio:
            while time.monotonic() < fin:
                with self.candado:
                    if not self.cola:
                        return True
                    s = self.cola[0]
                try:
                    self.cliente.pedir("POST", "/api/vigilante/tareas/{}/evento".format(s["tarea"]), s["evento"])
                except ErrorServidor as e:
                    if e.codigo not in (400, 404, 409, 413, 422):
                        return False
                    self.registrar("El servidor rechazó el evento «{}» de la tarea {} ({})".format(
                        s["evento"]["tipo"], s["tarea"], e.codigo))
                    with open(str(self.rechazados), "a", encoding="utf-8", errors="backslashreplace") as f:
                        f.write(json.dumps(s, ensure_ascii=False) + "\n")
                with self.candado:
                    self.cola.pop(0)
                    guardar_json(self.ruta, self.cola)
        return self.vacio()


class Latido(threading.Thread):
    """Late cada 10 s en su propio hilo, aunque la tarea esté ocupada."""

    def __init__(self, cliente, armar, buzon, registrar, cada=10, al_recibir_llave=None):
        super().__init__(daemon=True)
        self.cliente, self.armar, self.buzon, self.registrar, self.cada = cliente, armar, buzon, registrar, cada
        self.al_recibir_llave = al_recibir_llave
        self.candado, self.fin = threading.Lock(), threading.Event()
        self.fallas, self.respuesta, self.ultimo_bien = 0, None, None
        # Un servidor que contesta a cuentagotas no suma fallas: también caduca la última respuesta.
        self.vigencia = (FALLAS_MAX + 1) * cada + cliente.espera

    def latir(self):
        try:
            r = self.cliente.pedir("POST", "/api/vigilante/latido", self.armar())
            if not isinstance(r, dict) or not isinstance(r.get("parar"), bool) or not (
                    r.get("corrida") is None or isinstance(r["corrida"], dict)
                    and r["corrida"].get("id") is not None and isinstance(r["corrida"].get("estado"), str)):
                raise ErrorServidor("latido con formato desconocido")
        except Exception as e:   # cualquier error cuenta como falla; el hilo no debe morir
            with self.candado:
                self.fallas += 1
                n = self.fallas
            if n <= FALLAS_MAX:
                self.registrar("Latido fallido {} de {}: {}".format(n, FALLAS_MAX, e))
            return False
        llave = r.pop("llave_api", None)        # no se queda en la respuesta guardada
        with self.candado:
            self.fallas, self.respuesta, self.ultimo_bien = 0, r, time.monotonic()
        if llave is not None and self.al_recibir_llave:
            try:
                self.al_recibir_llave(llave)
            except Exception as e:      # el hilo no debe morir; del error solo se dice el tipo
                self.registrar("No se pudo guardar la llave de la API: {}".format(type(e).__name__))
        return True

    def vaciar(self):
        try:
            self.buzon.enviar(limite=self.cada / 2)
        except Exception as e:
            self.registrar("No se pudo vaciar el buzón: {}".format(e))

    def run(self):
        while not self.fin.is_set():
            t = time.monotonic()
            # tras una caída (del servidor o del vigilante), primero lo pendiente: un latido sin tarea la daría por perdida
            if self.fallas or self.respuesta is None:
                self.vaciar()
            if self.latir():
                self.vaciar()
            self.fin.wait(max(0.01, self.cada - (time.monotonic() - t)))

    def corrida(self):
        with self.candado:
            return (self.respuesta or {}).get("corrida")

    def a_fondo(self):
        with self.candado:
            return (self.respuesta or {}).get("a_fondo")

    def creditos(self):
        """Si la persona tiene encendidos en el panel los créditos de la API."""
        with self.candado:
            return (self.respuesta or {}).get("creditos") is True

    def impedimento(self):
        with self.candado:
            if self.fallas >= FALLAS_MAX:
                return "El servidor no responde ({} latidos fallidos)".format(self.fallas)
            if self.respuesta is None:
                return "Todavía no hay un latido correcto"
            if time.monotonic() - self.ultimo_bien > self.vigencia:
                return "El servidor no responde (último latido hace {:.0f} s)".format(
                    time.monotonic() - self.ultimo_bien)
            if self.respuesta["parar"]:
                return "El servidor pidió parar: {}".format(self.respuesta.get("motivo") or "sin motivo")
        return None
