"""Temporal, no va al repo: por qué no abre el navegador."""
import os
import subprocess
import tempfile
import unittest

import configuracion
import faltantes
import proceso


class Ver(unittest.TestCase):
    def test_(self):
        t, tmp = faltantes.TALLER, tempfile.gettempdir()
        cfg = dict(configuracion.PREDETERMINADOS)
        limpio = proceso.entorno_limpio(cfg, HOME=tmp, TMPDIR=tmp, PLAYWRIGHT_BROWSERS_PATH=t + "/navegador")
        todo = dict(os.environ, HOME=tmp, PLAYWRIGHT_BROWSERS_PATH=t + "/navegador")
        for nombre, env, marca in (("limpio -I", limpio, ["-I"]), ("limpio", limpio, []), ("completo", todo, [])):
            p = subprocess.run([t + "/env/bin/python"] + marca + ["-c", faltantes.ABRIR], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
            print("\n==", nombre, p.returncode, p.stdout.decode()[-1500:], flush=True)
