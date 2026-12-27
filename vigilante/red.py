"""Única salida de red de una tarea: un proxy del vigilante con lista cerrada de destinos.

El sandbox no tiene red propia. Por un socket llega aquí, y aquí solo se permiten los dominios de
Claude, los de «dominios_comandos» y, si la tarea usa WebFetch, direcciones públicas por HTTPS.
Nunca se llega a la red local, la VPN, los puertos del equipo ni los metadatos de la nube.
"""
import ipaddress
import re
import shutil
import socket
import socketserver
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from puente import unir

PUERTO_SALIDA, PUERTO_SERVIDOR = 18081, 18080
CONEXIONES_MAX = 64
NAT64 = ipaddress.ip_network("64:ff9b::/96")


def es_publica(texto):
    ip = ipaddress.ip_address(texto.split("%")[0])
    if ip.version == 6:
        dentro = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if ip in NAT64:
            dentro = ipaddress.ip_address(int(ip) & 0xffffffff)
        if dentro is not None:
            return es_publica(str(dentro))
    return ip.is_global and not ip.is_multicast


def resolver(anfitrion, puerto):
    """Direcciones del destino. Si una sola no es pública, no se conecta a ninguna."""
    r = [x[4][0] for x in socket.getaddrinfo(anfitrion, puerto, type=socket.SOCK_STREAM)]
    if not r or not all(es_publica(x) for x in r):
        raise PermissionError("apunta a una dirección que no es pública")
    return r


def coincide(anfitrion, dominios):
    return any(anfitrion == d or d.startswith("*.") and anfitrion.endswith(d[1:]) for d in dominios)


class Salida:
    """Abre los dos sockets de una tarea. Se usa con `with`."""

    def __init__(self, cfg, herramientas, registrar):
        self.dominios = {d.lower() for d in cfg["dominios_claude"]}
        if "Bash" in herramientas:
            self.dominios |= {d.lower() for d in cfg["dominios_comandos"]}
        self.web = "WebFetch" in herramientas
        u = urlsplit(cfg["servidor_url"])
        self.servidor = (u.hostname, u.port or (443 if u.scheme == "https" else 80))
        self.registrar, self.negados = registrar, set()
        self.cupo, self.candado, self.abiertos = threading.Semaphore(CONEXIONES_MAX), threading.Lock(), set()
        self.escuchas = []

    def __enter__(self):
        self.carpeta = tempfile.mkdtemp(prefix="vig-")
        for nombre, atiende in (("salida", self._salida), ("servidor", self._servidor)):
            self._abrir(nombre, atiende)
        return self

    def _abrir(self, nombre, atiende):
        yo = self

        class Manejador(socketserver.BaseRequestHandler):
            def handle(self):
                if not yo.cupo.acquire(blocking=False):
                    return
                try:
                    atiende(self.request)
                except OSError:
                    pass
                finally:
                    yo.cupo.release()

        class Escucha(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True
            block_on_close = False

            def handle_error(self, *a):
                pass

        e = Escucha(str(Path(self.carpeta, nombre)), Manejador)
        self.escuchas.append(e)
        threading.Thread(target=e.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()

    def __exit__(self, *_):
        for e in self.escuchas:
            e.shutdown()
            e.server_close()
        with self.candado:
            for s in self.abiertos:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def _unir(self, a, b):
        with self.candado:
            self.abiertos.update((a, b))
        try:
            unir(a, b)
        finally:
            with self.candado:
                self.abiertos.difference_update((a, b))

    def _servidor(self, c):
        s = socket.create_connection(self.servidor, 10)
        s.settimeout(None)
        self._unir(c, s)

    def destino(self, anfitrion, puerto):
        """Direcciones permitidas para ese destino o PermissionError."""
        if (anfitrion, puerto) == self.servidor:
            return [anfitrion]
        if puerto != 443:
            raise PermissionError("solo se permite el puerto 443")
        if not coincide(anfitrion, self.dominios) and not self.web:
            raise PermissionError("no está en la lista de dominios")
        return resolver(anfitrion, puerto)

    def _salida(self, c):
        c.settimeout(20)
        cabeza = b""
        while b"\r\n\r\n" not in cabeza:
            d = c.recv(4096)
            if not d or len(cabeza) > 16384:
                return
            cabeza += d
        cabeza, resto = cabeza.split(b"\r\n\r\n", 1)
        linea = cabeza.split(b"\r\n")[0].decode("latin-1")
        m = re.fullmatch(r"CONNECT \[?([A-Za-z0-9.:_-]{1,253}?)\]?:(\d{1,5}) HTTP/1\.[01]", linea)
        try:
            if not m:
                raise PermissionError("solo se permite HTTPS")
            anfitrion, puerto = m.group(1).lower().rstrip("."), int(m.group(2))
            direcciones = self.destino(anfitrion, puerto)
        except (OSError, ValueError) as e:
            clave = "{}:{}".format(*m.groups()) if m else "petición sin CONNECT"
            if clave not in self.negados and len(self.negados) < 50:
                self.negados.add(clave)
                self.registrar("Red: se negó {} ({})".format(clave, e))
            c.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        s = None
        for ip in direcciones:      # a la dirección ya revisada: el DNS no puede cambiar en medio
            try:
                s = socket.create_connection((ip, puerto), 10)
                break
            except OSError:
                continue
        if not s:
            c.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        c.settimeout(None)
        s.settimeout(None)
        c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        if resto:
            s.sendall(resto)
        self._unir(c, s)
