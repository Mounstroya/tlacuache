"""El integrador contra un GitHub de mentira y repos de verdad. python3 -m unittest discover -s integrador/pruebas"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import integrador as i  # noqa: E402

CLAVE = "clave-de-prueba-que-no-debe-salir"
PRUEBA = ["sh", "-c", "grep -q roto app.txt && exit 1; echo bien"]


def git(en, *a):
    return subprocess.run(["git", "-c", "user.name=Agente", "-c", "user.email=agente@localhost", "-C", str(en), *a], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode().strip()


class Falso(BaseHTTPRequestHandler):
    """Las cinco llamadas de GitHub que usa el integrador, sobre un repo local."""
    def responder(self):
        s, cuerpo = self.server, json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        s.pedidos.append((self.command, self.path, cuerpo))
        m = re.search(r"/pulls/(\d+)(/merge)?$", self.path)
        codigo, r = 200, {}
        if self.headers["Authorization"] != "Bearer " + CLAVE:
            codigo = 401
        elif self.command == "GET" and "?state=open" in self.path:
            r = [p for p in s.pr if p["state"] == "open" and self.path.endswith(":" + p["head"])]
        elif self.command == "POST":
            r = {"number": len(s.pr) + 1, "html_url": "https://github.com/x/y/pull/{}".format(len(s.pr) + 1), "state": "open", "merged": False, **cuerpo}
            s.pr.append(r)
        elif m and m.group(2):
            p = s.pr[int(m.group(1)) - 1]
            if s.falla_unir:
                codigo, r = 405, {"message": "no se puede unir"}
            else:
                assert git(s.repo, "rev-parse", p["head"]) == cuerpo["sha"]
                git(s.repo, "update-ref", "refs/heads/main", cuerpo["sha"])
                p.update(state="closed", merged=True)
        elif m:
            r = s.pr[int(m.group(1)) - 1]
        elif self.command == "DELETE":
            git(s.repo, "update-ref", "-d", self.path.split("/git/")[1])
            codigo = 204
        self.send_response(codigo)
        self.end_headers()
        if codigo != 204:
            self.wfile.write(json.dumps(r).encode())
    do_GET = do_POST = do_PUT = do_DELETE = responder

    def log_message(self, *a):
        pass


class Integrar(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.t), True)
        self.repo = self.t / "github" / "x" / "y.git"
        self.repo.mkdir(parents=True)
        git(self.repo, "init", "-q", "--bare")
        git(self.repo, "symbolic-ref", "HEAD", "refs/heads/main")
        self.casa = self.t / "casa"
        self.casa.mkdir()
        git(self.casa, "init", "-q")
        git(self.casa, "checkout", "-q", "-b", "main")
        (self.casa / "app.txt").write_text("uno\n")
        git(self.casa, "add", "-A")
        git(self.casa, "commit", "-q", "-m", "Inicio")
        git(self.casa, "push", "-q", str(self.repo), "main")
        self.base = git(self.casa, "rev-parse", "HEAD")
        self.gh = HTTPServer(("127.0.0.1", 0), Falso)
        self.gh.repo, self.gh.pr, self.gh.pedidos, self.gh.falla_unir = self.repo, [], [], False
        threading.Thread(target=self.gh.serve_forever, daemon=True).start()
        self.addCleanup(self.gh.server_close)
        self.addCleanup(self.gh.shutdown)
        (self.t / "salida").mkdir()
        (self.t / "clave").write_text(CLAVE)
        self.cfg = i.leer_config(self.escribe({}))
        self.sin_bwrap = not shutil.which("bwrap")
        if self.sin_bwrap:
            self.cfg["repos"]["demo"]["pruebas"] = []

    def escribe(self, repo, **mas):
        ruta = self.t / "config.json"
        ruta.write_text(json.dumps({
            "servidor_url": "http://127.0.0.1:1", "archivo_token": str(self.t / "clave"), "github_archivo_token": str(self.t / "clave"),
            "github_api": "http://127.0.0.1:{}".format(self.gh.server_port), "github_git": str(self.t / "github"),
            "carpeta": str(self.t / "int"), "entregas": str(self.t / "salida"), "autor": {"nombre": "Dueña", "correo": "yo@localhost"},
            "repos": {"demo": {"github": "x/y", "pruebas": PRUEBA, **repo}}, **mas}))
        return ruta

    def rama(self, tid, archivos, modo="unir", **mas):
        """Lo que deja una tarea: una rama sobre la base, en un bundle."""
        git(self.casa, "checkout", "-q", "-B", "agente/{}".format(tid), self.base)
        for n, texto in archivos.items():
            (self.casa / n).parent.mkdir(parents=True, exist_ok=True)
            (self.casa / n).write_text(texto)
        git(self.casa, "add", "-A", "-f")
        git(self.casa, "commit", "-q", "-m", "x\n\nCo-Authored-By: Agente <agente@localhost>")
        git(self.casa, "bundle", "create", str(self.t / "salida" / "{}.bundle".format(tid)), "{}..agente/{}".format(self.base, tid))
        return {"tarea": tid, "repo": "demo", "rama": "agente/{}".format(tid), "modo": modo, "estado": "pendiente", "url": None, "agente": "programador",
                "titulo": "ENTREGA: la pantalla de citas. Y más cosas.", "entrega": "Hice la pantalla.", **mas}

    def integrar(self, x):
        self.avisos = []
        return i.integrar(self.cfg, x, self.avisos.append)

    def principal(self, *formato):
        return git(self.repo, "log", "-1", *formato, "main")

    def test_une_firma_solo_la_persona_y_deja_todo_limpio(self):
        self.cfg["omitir"] = ["secreta"]
        self.assertEqual(self.integrar(self.rama(1, {"nuevo.txt": "hola\n"}, entrega="Hice la pantalla.\nMarca SECRETA")), ("unido", "https://github.com/x/y/pull/1", ""))
        self.assertEqual(self.principal("--format=%an|%ae|%cn|%B").strip(), "Dueña|yo@localhost|Dueña|la pantalla de citas")
        self.assertEqual(git(self.repo, "branch", "--list", "agente/*"), "")
        espejo = self.t / "int" / "espejos" / "demo.git"
        self.assertEqual(git(espejo, "rev-parse", "main"), git(self.repo, "rev-parse", "main"))
        self.assertIn("Hice la pantalla.", self.gh.pr[0]["body"])
        self.assertNotIn("SECRETA", self.gh.pr[0]["body"])
        self.assertNotIn(CLAVE, "".join(p.read_text(errors="ignore") for p in (self.t / "int").rglob("*") if p.is_file()))

    def test_dos_ramas_seguidas_se_suman(self):
        a, b = self.rama(1, {"a.txt": "a\n"}), self.rama(2, {"b.txt": "b\n"})
        self.assertEqual([self.integrar(x)[0] for x in (a, b)], ["unido", "unido"])
        self.assertEqual(git(self.repo, "ls-tree", "--name-only", "main").split(), ["a.txt", "app.txt", "b.txt"])

    def test_choque_no_sube_nada(self):
        a, b = self.rama(1, {"app.txt": "dos\n"}), self.rama(2, {"app.txt": "tres\n"})
        self.integrar(a)
        estado, url, detalle = self.integrar(b)
        self.assertEqual((estado, url), ("choque", None))
        self.assertIn("app.txt", detalle)
        self.assertEqual(len(self.gh.pr), 1)

    def test_pruebas_que_fallan_no_suben_nada(self):
        if self.sin_bwrap:
            self.skipTest("sin bwrap")
        self.assertEqual(self.integrar(self.rama(1, {"app.txt": "roto\n"}))[:2], ("pruebas", None))
        self.assertEqual(self.gh.pedidos, [])
        self.assertEqual(git(self.repo, "branch", "--list", "agente/*"), "")

    def test_las_pruebas_corren_sin_red_ni_claves(self):
        if self.sin_bwrap:
            self.skipTest("sin bwrap")
        os.environ["SECRETO_DE_PRUEBA"] = "x"
        self.addCleanup(os.environ.pop, "SECRETO_DE_PRUEBA")
        orden = ["python3", "-c", "import os,socket;assert 'SECRETO_DE_PRUEBA' not in os.environ;assert not os.path.exists({!r});"
                 "s=socket.socket();s.settimeout(3);assert s.connect_ex(('127.0.0.1',{}))".format(str(self.t), self.gh.server_port)]
        (self.t / "copia").mkdir()
        pasan, salida = i.probar(self.cfg, self.t / "copia", orden)
        self.assertTrue(pasan, salida)

    def otro_equipo(self, guion='exec sh -c "$orden"', **mas):
        """Un ssh de mentira: anota sus argumentos y corre la orden aquí mismo."""
        ssh = self.t / "ssh"
        ssh.write_text('#!/bin/bash\necho "$@" >> {}\norden="${{@: -1}}"\n{}\n'.format(self.t / "llamadas", guion))
        ssh.chmod(0o755)
        self.alla = self.t / "alla"
        self.cfg["pruebas_en"] = {"ssh": [str(ssh), "yo@otro"], "carpeta": str(self.alla), **mas}

    def quedo_limpio(self):
        self.assertEqual([p.name for p in self.alla.iterdir()], ["candado"])

    def test_en_otro_equipo_une_y_rechaza_igual_que_aqui(self):
        if self.sin_bwrap:
            self.skipTest("sin bwrap")
        self.otro_equipo()
        self.assertEqual(self.integrar(self.rama(1, {"a.txt": "a\n"}))[0], "unido")
        self.assertIn("en el otro equipo", self.avisos[0])
        self.assertIn("bien", self.gh.pr[0]["body"])
        self.assertEqual(self.integrar(self.rama(2, {"app.txt": "roto\n"}))[:2], ("pruebas", None))
        self.assertEqual(len(self.gh.pr), 1)
        self.quedo_limpio()
        self.assertNotIn(CLAVE, (self.t / "llamadas").read_text())

    def test_en_otro_equipo_sigue_aislado_y_no_viaja_git(self):
        if self.sin_bwrap:
            self.skipTest("sin bwrap")
        self.otro_equipo('export SECRETO_DE_PRUEBA=x; exec sh -c "$orden"')
        copia = self.t / "copia"
        (copia / ".git").mkdir(parents=True)
        (copia / "enlace").symlink_to("/no/existe")
        (copia / "corre.sh").write_text("#!/bin/sh\n")
        (copia / "corre.sh").chmod(0o755)
        orden = ["python3", "-c", "import os,socket;assert 'SECRETO_DE_PRUEBA' not in os.environ;assert not os.path.exists({!r});"
                 "assert not os.path.exists('.git') and os.path.islink('enlace') and os.access('corre.sh',os.X_OK);"
                 "s=socket.socket();s.settimeout(3);assert s.connect_ex(('127.0.0.1',{}))".format(str(self.t), self.gh.server_port)]
        pasan, salida = i.probar(self.cfg, copia, orden)
        self.assertTrue(pasan, salida)

    def test_lo_que_se_lleva_tapa_lo_de_alla(self):
        if self.sin_bwrap:
            self.skipTest("sin bwrap")
        base = Path(tempfile.mkdtemp(dir=str(Path.home())))      # fuera de /tmp, que adentro es otro
        self.addCleanup(shutil.rmtree, str(base), True)
        (base / "lib").mkdir()
        (base / "lib" / "ayuda.txt").write_text("de aqui")
        # Allá, en la misma ruta, hay otra versión: el ssh de mentira la cambia después de que salió la de aquí.
        self.otro_equipo('echo de alla > {}/lib/ayuda.txt; exec sh -c "$orden"'.format(base), llevar=[str(base / "lib")])
        (base / "alla").mkdir()
        (base / "alla" / "lib").mkdir()
        self.cfg["montar"] = ["/no/existe"]
        self.cfg["pruebas_en"]["montar"] = [[str(base / "alla"), str(base)]]      # allá está en otra ruta
        (self.t / "copia").mkdir()
        pasan, salida = i.probar(self.cfg, self.t / "copia", ["cat", str(base / "lib" / "ayuda.txt")])
        self.assertEqual((pasan, salida), (True, "de aqui"))
        self.quedo_limpio()

    def test_en_otro_equipo_se_acaba_el_tiempo(self):
        if self.sin_bwrap:
            self.skipTest("sin bwrap")
        self.otro_equipo()
        self.cfg["limite_pruebas_segundos"] = 1
        (self.t / "copia").mkdir()
        pasan, salida = i.probar(self.cfg, self.t / "copia", ["sleep", "61.7"])
        self.assertFalse(pasan)
        self.assertIn("tiempo permitido", salida)
        self.quedo_limpio()
        self.assertTrue(subprocess.run(["pgrep", "-f", "^sleep 61.7"], stdout=subprocess.PIPE).returncode)

    def test_si_se_corta_la_conexion_alla_no_queda_nada(self):
        if self.sin_bwrap:
            self.skipTest("sin bwrap")
        # Como ssh de verdad: la orden vive aparte y solo se entera porque se cierra su entrada.
        self.otro_equipo('mkfifo {0}/tubo; setsid sh -c "$orden" < {0}/tubo & (sleep 2; kill -9 $$) & exec cat > {0}/tubo'.format(self.t))
        (self.t / "copia").mkdir()
        with self.assertRaises(i.Falla) as e:
            i.probar(self.cfg, self.t / "copia", ["sleep", "62.7"])
        self.assertNotIsInstance(e.exception, i.SinEquipo)      # ya habían empezado: cuenta como intento
        for _ in range(50):
            if not list(self.alla.glob("corrida-*")):
                break
            time.sleep(0.2)
        self.quedo_limpio()
        self.assertTrue(subprocess.run(["pgrep", "-f", "^sleep 62.7"], stdout=subprocess.PIPE).returncode)

    def test_equipo_apagado_ocupado_o_incompleto_no_es_prueba_fallida(self):
        (self.t / "copia").mkdir()
        self.otro_equipo("echo 'No route to host' >&2; exit 255")
        with self.assertRaisesRegex(i.SinEquipo, "No route"):
            i.probar(self.cfg, self.t / "copia", ["true"])
        self.otro_equipo()
        self.cfg["montar"] = ["/no/existe"]
        with self.assertRaisesRegex(i.SinEquipo, "/no/existe"):
            i.probar(self.cfg, self.t / "copia", ["true"])
        self.cfg["montar"] = []
        with open(str(self.alla / "candado"), "w") as f:
            i.fcntl.flock(f, i.fcntl.LOCK_EX)
            with self.assertRaisesRegex(i.SinEquipo, "otra prueba"):
                i.probar(self.cfg, self.t / "copia", ["true"])

    def test_con_el_equipo_apagado_la_rama_espera_sin_gastar_intentos(self):
        self.otro_equipo("exit 255")
        self.cfg["repos"]["demo"]["pruebas"] = PRUEBA
        s, x = i.Servicio(self.cfg), self.rama(1, {"a.txt": "a\n"})
        dicho = []
        s.registrar, s.panel = dicho.append, lambda metodo, ruta, cuerpo=None: [x] if metodo == "GET" else self.fail("no se avisa nada al panel")
        for _ in range(i.Servicio.INTENTOS + 2):
            s.visto.clear()
            s.vuelta()
        self.assertEqual(s.fallas, {})
        self.assertEqual(len(dicho), i.Servicio.INTENTOS + 2)
        self.assertEqual(self.gh.pedidos, [])

    def test_no_acepta_archivos_ni_claves_peligrosas(self):
        self.cfg["repos"]["demo"]["no_tocar"] = ["despliegue/"]
        for n, archivos in enumerate(({".github/workflows/x.yml": "x"}, {".env": "A=1"}, {"sub/.env.local": "A=1"}, {"llave.pem": "x"}, {".gitattributes": "x"},
                                      {"despliegue/a.sh": "x"}, {"conf.py": "T='ghp_" + "a" * 36 + "'"}), 1):
            with self.subTest(archivos):
                self.assertEqual(self.integrar(self.rama(n, archivos))[0], "rechazado")
                git(self.casa, "checkout", "-q", "-f", "main")
        self.assertEqual(self.gh.pedidos, [])
        self.assertEqual(self.integrar(self.rama(9, {".env.example": "A=\n"}))[0], "unido")

    def test_modo_pr_espera_a_la_persona(self):
        x = self.rama(1, {"a.txt": "a\n"}, modo="pr")
        estado, url, _ = self.integrar(x)
        self.assertEqual((estado, self.principal("--format=%H")), ("abierto", self.base))
        x.update(estado="abierto", url=url)
        self.assertEqual(self.integrar(x)[0], "abierto")
        self.gh.pr[0].update(state="closed", merged=True)
        self.assertEqual(self.integrar(x)[0], "unido")

    def test_si_github_falla_se_reintenta_con_el_mismo_pr(self):
        x = self.rama(1, {"a.txt": "a\n"})
        self.gh.falla_unir = True
        with self.assertRaises(i.Falla):
            self.integrar(x)
        self.gh.falla_unir = False
        self.assertEqual(self.integrar(x)[0], "unido")
        self.assertEqual(len(self.gh.pr), 1)

    def test_lo_que_ya_estaba_y_lo_que_no_ha_llegado(self):
        x = self.rama(1, {"a.txt": "a\n"})
        self.integrar(x)
        self.assertEqual(self.integrar(x)[0], "sin_cambios")
        with self.assertRaises(i.Falla):
            self.integrar({**x, "tarea": 77})
        self.assertEqual(self.integrar({**x, "repo": "otro"})[0], "rechazado")

    def test_al_unir_corre_y_su_falla_no_cuenta(self):
        self.cfg["repos"]["demo"]["al_unir"] = ["sh", "-c", "echo mal; exit 3"]
        self.assertEqual(self.integrar(self.rama(1, {"a.txt": "a\n"}))[0], "unido")
        self.assertIn("salió con 3", self.avisos[0])

    def test_configuracion_mala(self):
        for repo, mas in (({"github": "x"}, {}), ({"otra": 1}, {}), ({}, {"autor": {}}), ({}, {"github_comando_token": ["gh"]}), ({}, {"nada": 1}), ({}, {"pruebas_en": {"ssh": ["ssh", "x"]}}),
                          ({}, {"pruebas_en": {"ssh": "ssh x", "carpeta": "y"}}), ({}, {"pruebas_en": {"ssh": ["ssh", "x"], "carpeta": "y", "z": 1}})):
            with self.subTest((repo, mas)), self.assertRaises(SystemExit):
                i.leer_config(self.escribe(repo, **mas))


if __name__ == "__main__":
    unittest.main()
