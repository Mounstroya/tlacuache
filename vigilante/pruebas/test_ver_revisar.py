"""Temporal, no va al repo: «revisar» completo, con configuración en disco y un panel HTTP de mentira."""
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import vigilante as vig


class Ver(unittest.TestCase):
    def correr(self, pedidos, comandos):
        class M(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                b = json.dumps({"repos": [], "comandos_pedidos": pedidos}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), M)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(t), True)
        (t / "topes.json").write_text(Path(vig.__file__).with_name("topes.ejemplo.json").read_text())
        (t / "topes.json").chmod(0o400)
        (t / "token").write_text("v" * 32)
        (t / "c.json").write_text(json.dumps({
            "servidor_url": "http://127.0.0.1:{}".format(s.server_port), "archivo_token": "token", "archivo_topes": "topes.json",
            "carpeta_datos": "datos", "claude": "sh", "aislamiento": "ninguno", "modo_pruebas": True, "relevo": True,
            "herramientas": ["Read", "Bash"], "comandos": comandos, "rutas_solo_lectura": ["/opt/agentes/taller"]}))
        print("\n$ relevo.sh revisar", flush=True)
        with mock.patch.object(subprocess, "run", return_value=mock.Mock(stdout=b"agentes")):
            rc = vig.principal(["revisar", "--config", str(t / "c.json")])
        print("(código de salida {})".format(rc), flush=True)
        self.assertEqual(rc, 0)

    def test_a(self):
        T = "/opt/agentes/taller/"
        self.correr(["git status *", "npm test *", T + "ver *", "python3 -m unittest *"], ["git status *", "npm test *", T + "ver *"])

    def test_b(self):
        T = "/opt/agentes/taller/"
        self.correr(["git status *", "python3 -m unittest *"], ["git status *", "python3 -m unittest *", T + "ver *"])
