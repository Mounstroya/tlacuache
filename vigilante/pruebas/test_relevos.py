"""Lo que viaja entre computadoras: paquetes hechos con mala intención, repos sin historial y claves que no deben salir."""
import io
import os
import subprocess
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path

import configuracion
import relevos
import repos


class Paquetes(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name)

    def paquete(self, *cosas):
        with tarfile.open(str(self.tmp / "p.tgz"), "w:gz") as t:
            for nombre, dato, k in cosas:
                i = tarfile.TarInfo(nombre)
                i.size = len(dato)
                for a, b in k.items():
                    setattr(i, a, b)
                t.addfile(i, io.BytesIO(dato))
        return self.tmp / "p.tgz"

    def test_ida_y_vuelta(self):
        (self.tmp / "a" / "sub").mkdir(parents=True)
        (self.tmp / "a" / "sub" / "ñ.txt").write_text("hola")
        (self.tmp / "a" / "uno").write_text("1")
        os.symlink("/etc/passwd", str(self.tmp / "a" / "enlace"))
        relevos.empacar(self.tmp / "a", self.tmp / "x.tgz")
        relevos.desempacar(self.tmp / "x.tgz", self.tmp / "b", 1000)
        self.assertEqual(sorted(str(f.relative_to(str(self.tmp / "b"))) for f in (self.tmp / "b").rglob("*") if f.is_file()), ["sub/ñ.txt", "uno"])

    def test_paquetes_con_mala_intencion(self):
        malos = [("../fuera", b"x", {}), ("/etc/x", b"x", {}), ("a/../../x", b"x", {}), ("a//b", b"x", {}), ("a\\b", b"x", {}), ("a\nb", b"x", {}),
                 ("enlace", b"", {"type": tarfile.SYMTYPE, "linkname": "/etc"}), ("duro", b"", {"type": tarfile.LNKTYPE, "linkname": "ok"}),
                 ("dev", b"", {"type": tarfile.CHRTYPE}), (".env", b"x", {}), ("a/id_rsa", b"x", {}), (".git/config", b"x", {}), ("grande", b"x" * 2000, {})]
        for m in malos:
            with self.subTest(m[0]):
                with self.assertRaises(repos.ErrorRepo):
                    relevos.desempacar(self.paquete(("ok", b"x", {}), m), self.tmp / "d", 1000)
                self.assertFalse((self.tmp / "d").exists())
        self.assertFalse((self.tmp / "fuera").exists())
        with self.assertRaises(repos.ErrorRepo):        # dos veces el mismo
            relevos.desempacar(self.paquete(("ok", b"x", {}), ("ok", b"y", {})), self.tmp / "d", 1000)
        (self.tmp / "p.tgz").write_bytes(b"no es un paquete")
        with self.assertRaises(repos.ErrorRepo):
            relevos.desempacar(self.tmp / "p.tgz", self.tmp / "d", 1000)


class Repos(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name)
        self.o = self.tmp / "original"
        self.o.mkdir()
        self.git("init", "-q")
        (self.o / "viejo.txt").write_text("secreto viejo")
        self.git("add", "-A")
        self.git("commit", "-qm", "uno")
        (self.o / "viejo.txt").unlink()
        (self.o / "a.txt").write_text("a")
        self.git("add", "-A")
        self.git("commit", "-qm", "dos")
        (self.tmp / "datos" / "privada").mkdir(parents=True)
        self.cfg = dict(configuracion.PREDETERMINADOS, carpeta_datos=str(self.tmp / "datos"), claude="sh", repos={"p": {"ruta": str(self.o)}})

    def git(self, *a):
        return subprocess.check_output(["git", "-c", "user.name=x", "-c", "user.email=x@x"] + list(a), cwd=str(self.o)).decode().strip()

    def armar(self):
        t = tempfile.mkdtemp(dir=str(self.tmp))
        return relevos.empacar_repo(self.cfg, "p", t, self.tmp / "p.tgz")

    def test_llega_solo_el_ultimo_commit_y_su_rama_se_junta_con_el_original(self):
        c = self.armar()
        self.assertEqual(c, self.git("rev-parse", "HEAD"))
        d = self.tmp / "relevo.git"
        relevos.abrir_repo(self.cfg, "p", self.tmp / "p.tgz", d, c)
        self.assertEqual(subprocess.check_output(["git", "-C", str(d), "log", "--format=%s"]).decode().split(), ["dos"])
        self.assertNotEqual(subprocess.call(["git", "-C", str(d), "cat-file", "-e", self.git("rev-parse", "HEAD~1:viejo.txt")], stderr=subprocess.DEVNULL), 0)
        # y de ahí parte una copia de trabajo como cualquiera
        cfg = dict(self.cfg, repos={"p": {"ruta": str(d)}})
        (self.tmp / "priv").mkdir()
        self.assertEqual(repos.clonar(cfg, "p", self.tmp / "trabajo", "agente/7", self.tmp / "priv"), c)
        w = self.tmp / "trabajo"
        (w / "b.txt").write_text("b")
        for a in (["add", "-A"], ["commit", "-qm", "tres"], ["bundle", "create", "-q", str(self.tmp / "e.bundle"), c + "..agente/7"]):
            subprocess.check_call(["git", "-c", "user.name=x", "-c", "user.email=x@x"] + a, cwd=str(w), stderr=subprocess.DEVNULL)
        self.git("fetch", "-q", str(self.tmp / "e.bundle"), "agente/7:agente/7")
        self.assertEqual(self.git("log", "--format=%s", "agente/7").split(), ["tres", "dos", "uno"])

    def test_si_anuncia_otro_commit_no_se_usa(self):
        self.armar()
        with self.assertRaises(repos.ErrorRepo):
            relevos.abrir_repo(self.cfg, "p", self.tmp / "p.tgz", self.tmp / "r.git", "a" * 40)
        self.assertFalse((self.tmp / "r.git").exists())

    def test_un_repo_con_claves_no_sale_de_aqui(self):
        (self.o / ".env").write_text("CLAVE=1")
        self.git("add", "-A", "-f")
        self.git("commit", "-qm", "ups")
        with self.assertRaises(repos.ErrorRepo):
            self.armar()
        self.assertFalse((self.tmp / "p.tgz").exists())

    def test_un_repo_no_trae_configuracion_ajena(self):
        d = self.tmp / "malo"
        d.mkdir()
        (d / "HEAD").write_text("ref: refs/heads/main\n")
        (d / "config").write_text("[core]\n\tsshCommand = touch /tmp/x\n")
        relevos.empacar(d, self.tmp / "m.tgz")
        with self.assertRaises(repos.ErrorRepo):
            relevos.abrir_repo(self.cfg, "p", self.tmp / "m.tgz", self.tmp / "r.git", "a" * 40)


class Turnos(unittest.TestCase):
    def test_al_interrumpir_vale_la_cuenta_de_mensajes(self):
        import json
        import proceso
        for subtipo, esperado in (("error_during_execution", 2), ("success", 40), ("error_max_turns", 40)):
            f = proceso.Flujo(["Read"], False)
            for i in ("a", "a", "b"):       # el mismo mensaje llega en partes
                f.linea(json.dumps({"type": "assistant", "message": {"id": i, "usage": {}}}))
            f.linea(json.dumps({"type": "result", "subtype": subtipo, "num_turns": 40}))
            self.assertEqual(f.turnos, esperado, subtipo)


class Config(unittest.TestCase):
    def test_un_relevo_no_lleva_repos(self):
        base = {"servidor_url": "http://127.0.0.1:1", "archivo_token": "t", "archivo_topes": "p", "carpeta_datos": "d", "carpeta_claude": "c", "relevo": True}
        with tempfile.TemporaryDirectory() as t:
            import json
            r = Path(t, "c.json")
            r.write_text(json.dumps(base))
            a = configuracion.aceptadas(configuracion.cargar_config(str(r)))
            self.assertEqual((a["repos"], a["recibe_repos"], "compartidos" in a), ([], True, False))
            r.write_text(json.dumps(dict(base, repos={"p": {"ruta": "/x"}})))
            with self.assertRaises(configuracion.ErrorConfiguracion):
                configuracion.cargar_config(str(r))
            r.write_text(json.dumps(dict(base, relevo=False, repos={"p": {"ruta": "/x", "relevos": True}, "q": {"ruta": "/y"}})))
            self.assertEqual(configuracion.aceptadas(configuracion.cargar_config(str(r)))["compartidos"], ["p"])


if __name__ == "__main__":
    unittest.main()
