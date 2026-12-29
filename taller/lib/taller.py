"""Para las pruebas de un repo: levanta su app y abre un navegador.

    from taller import navegador
    with navegador(ancho=390) as (pagina, url):
        pagina.goto(url + "/")
        assert not pagina.errores

Cómo se levanta lo dice «taller.json», en la raíz del repo: {"arrancar": ["{python}", "-m", "app", "--port", "{puerto}"], "entorno": {"DEMO": "1"}}.
{carpeta} es una carpeta temporal para los datos. Sin «taller.json» se sirven los archivos del repo tal como están.
"""
import contextlib
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def _puerto():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def servidor(espera=20):
    puerto = _puerto()
    conf = {"arrancar": ["{python}", "-m", "http.server", "{puerto}", "--bind", "127.0.0.1"]}
    if os.path.exists("taller.json"):
        with open("taller.json", encoding="utf-8") as f:
            conf = json.load(f)
    with tempfile.TemporaryDirectory() as datos, tempfile.TemporaryFile() as salida:
        pon = lambda x: x.replace("{python}", sys.executable).replace("{puerto}", str(puerto)).replace("{carpeta}", datos)
        p = subprocess.Popen([pon(x) for x in conf["arrancar"]], env=dict(os.environ, **{k: pon(str(v)) for k, v in conf.get("entorno", {}).items()}),
                             stdin=subprocess.DEVNULL, stdout=salida, stderr=subprocess.STDOUT, start_new_session=True)
        url = "http://127.0.0.1:{}".format(puerto)
        try:
            fin = time.monotonic() + espera
            while True:
                try:
                    urllib.request.urlopen(url, timeout=2).close()
                    break
                except urllib.error.HTTPError:
                    break       # contesta, aunque sea con un error: ya está arriba
                except OSError:
                    if p.poll() is not None or time.monotonic() > fin:
                        salida.seek(0)
                        raise RuntimeError("La app no arrancó:\n" + salida.read().decode("utf-8", "replace")[-3000:])
                    time.sleep(0.1)
            yield url
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()


@contextlib.contextmanager
def navegador(ancho=390, alto=844):
    from playwright.sync_api import sync_playwright
    with servidor() as url, sync_playwright() as pw:
        b = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])     # ya corre dentro del aislamiento
        try:
            pagina = b.new_context(viewport={"width": ancho, "height": alto}).new_page()
            pagina.set_default_timeout(8000)
            pagina.errores = []
            pagina.on("pageerror", lambda e: pagina.errores.append(str(e)))
            yield pagina, url
        finally:
            b.close()
