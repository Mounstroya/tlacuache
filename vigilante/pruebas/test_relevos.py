"""Lo que viaja entre computadoras: paquetes hechos con mala intención, repos sin historial y claves que no deben salir.
Y lo que se avisa cuando a un relevo le falta algo que piden los repos."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import configuracion
import faltantes
import relevos
import repos
import vigilante as vig
from cliente import ErrorServidor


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

    def test_el_principal_dice_que_comandos_piden_sus_repos_solo_si_comparte(self):
        cfg = dict(configuracion.PREDETERMINADOS, comandos=["npm test *", "git status " + "x" * 200])
        self.assertNotIn("comandos", configuracion.aceptadas(dict(cfg, repos={"p": {"ruta": "/x"}})))
        self.assertNotIn("comandos", configuracion.aceptadas(dict(cfg, relevo=True)))
        self.assertEqual(configuracion.aceptadas(dict(cfg, repos={"p": {"ruta": "/x", "relevos": True}}))["comandos"], ["npm test *"])


class Panel:
    """Contesta lo mismo que GET /api/vigilante/config."""
    espera = 5

    def __init__(self, pedidos):
        self.pedidos, self.veces = pedidos, 0

    def pedir(self, metodo, ruta, cuerpo=None):
        self.veces += 1
        if isinstance(self.pedidos, Exception):
            raise self.pedidos
        return {"repos": [], "comandos_pedidos": self.pedidos}


class Faltantes(unittest.TestCase):
    aislamiento = "ninguno"

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name).resolve()
        self.taller = self.tmp / "taller"
        self.programa("taller/env/bin/python", "echo ABRE")
        self.programa("taller/ver")
        (self.tmp / "topes.json").write_text((Path(vig.__file__).parent / "topes.ejemplo.json").read_text())
        (self.tmp / "topes.json").chmod(0o400)
        (self.tmp / "token").write_text("v" * 32)
        self.cfg = dict(configuracion.PREDETERMINADOS, relevo=True, claude="sh", aislamiento=self.aislamiento, servidor_url="http://127.0.0.1:1",
                        carpeta_datos=str(self.tmp / "datos"), archivo_topes=str(self.tmp / "topes.json"), archivo_token=str(self.tmp / "token"),
                        herramientas=["Read", "Bash"], comandos=["git status *", "cat *", str(self.taller / "ver") + " *"],
                        rutas_solo_lectura=[str(self.taller)])
        self.pide = list(self.cfg["comandos"])
        # El equipo donde corre la prueba no debe cambiar el resultado.
        cual = shutil.which
        for p in (mock.patch.object(shutil, "which", lambda x, *a, **k: "/usr/bin/socat" if x == "socat" else cual(x, *a, **k)),
                  mock.patch.object(vig.subprocess, "run", return_value=mock.Mock(stdout=b"agentes\n"))):
            p.start()
            self.addCleanup(p.stop)

    def programa(self, ruta, hace="exit 0"):
        r = self.tmp / ruta
        r.parent.mkdir(parents=True, exist_ok=True)
        r.write_text("#!/bin/sh\n" + hace + "\n")
        r.chmod(0o755)
        return r

    def faltan(self, pedidos=None, **cambios):
        return faltantes.nombres(faltantes.calcular(dict(self.cfg, **cambios), self.pide if pedidos is None else pedidos))

    def revisar(self, pedidos):
        sale = io.StringIO()
        with mock.patch.object(vig, "Cliente", lambda *a: Panel(pedidos)), contextlib.redirect_stdout(sale):
            rc = vig.revisar(self.cfg)
        return rc, sale.getvalue()

    def test_nada_falta(self):
        self.assertEqual(self.faltan(), [])
        self.assertEqual(self.faltan([]), [])
        _, sale = self.revisar(self.pide)
        self.assertIn("OK    tiene los comandos y programas que piden los repos", sale)
        self.assertNotIn("AVISO", sale)
        self.assertNotIn("RESUMEN", sale)

    def test_falta_en_la_lista(self):
        self.assertEqual(self.faltan(["git log *", "cat"]), ["permiso para «git log *»", "permiso para «cat»"])
        self.assertEqual(self.faltan(["cat a *", "git status:*"]), [])     # ya entran en los de aquí
        self.assertEqual(self.faltan(["cat *"], comandos=["cat a *"]), ["permiso para «cat *»"])

    def test_esta_en_la_lista_pero_no_hay_programa(self):
        (self.tmp / "sin_permiso").write_text("")
        for p in ("no-existe-aqui", str(self.tmp / "no"), str(self.tmp / "sin_permiso"), str(self.tmp)):
            with self.subTest(p):
                self.assertEqual(self.faltan([p + " *"], comandos=[p + " *"]), ["el programa " + p])
        # Dentro del repo no se puede saber, y «cd» no es un archivo.
        self.assertEqual(self.faltan(["./gradlew test", "vendor/bin/x", "cd *"], comandos=["./gradlew test", "vendor/bin/x", "cd *"]), [])

    def test_sin_bash(self):
        self.assertEqual(self.faltan(herramientas=["Read"]), ["permiso para usar la terminal (Bash)"])
        self.assertEqual(self.faltan([], herramientas=["Read"]), [])

    def test_navegador(self):
        self.programa("taller/env/bin/python", "exit 1")
        self.assertEqual(self.faltan(), ["el navegador del taller"])
        self.programa("taller/env/bin/python", "sleep 30")
        with mock.patch.object(faltantes, "LIMITE_NAVEGADOR", 0.3):
            self.assertEqual(self.faltan(), ["el navegador del taller"])
        self.programa("taller/env/bin/python", "echo ABRE")
        self.assertEqual(self.faltan(rutas_solo_lectura=[]), ["permiso para leer la carpeta del taller"])
        (self.taller / "ver").unlink()
        self.assertEqual(self.faltan(), ["una parte del taller"])
        shutil.rmtree(str(self.taller))
        self.assertEqual(self.faltan(rutas_solo_lectura=[]), ["el taller, con su navegador"])
        with mock.patch.object(faltantes, "buscar", return_value=None):     # bwrap no abre si falta una carpeta que debe montar
            self.assertEqual(self.faltan(), ["la carpeta " + str(self.taller)])

    def test_no_abre_un_taller_que_no_es_de_aqui(self):
        """La ruta la manda el servidor: solo se abre si ya está en los comandos de esta computadora."""
        self.programa("ajeno/taller/env/bin/python", "touch '{}'; echo ABRE".format(self.tmp / "marca"))
        ajeno = str(self.programa("ajeno/taller/ver")) + " *"
        self.assertEqual(self.faltan([ajeno], rutas_solo_lectura=[str(self.tmp)]), ["permiso para «{}»".format(ajeno)])
        self.assertFalse((self.tmp / "marca").exists())
        self.faltan([ajeno], comandos=[ajeno], rutas_solo_lectura=[str(self.tmp)])
        self.assertTrue((self.tmp / "marca").exists())

    def test_si_no_se_sabe_no_avisa(self):
        for nada in (None, "git status *", {"a": 1}):
            rc, sale = self.revisar(nada)
            self.assertNotIn("AVISO", sale)
            self.assertNotIn("los comandos y programas que piden", sale)       # tampoco dice que está bien
            self.assertIn("NOTA  todavía no se sabe", sale)
        self.assertIn("NOTA  no se pudo preguntar", self.revisar(ErrorServidor("sin\x1b[2J respuesta"))[1])

    def test_un_comando_con_trampa_no_se_ejecuta_ni_ensucia(self):
        marca = self.tmp / "marca"
        malo = str(self.programa("malo", "touch '{}'".format(marca)))
        self.cfg["rutas_solo_lectura"].append(malo)
        antes = json.dumps(self.cfg)
        trampas = ["; touch {}".format(marca), "$(touch {})".format(marca), "`touch {}`".format(marca), "cat\nOK    todo bien", "\x1b[2Jcat *",
                   "cat \u202e*", "sudo *", "x" * 5000, 7, None, ["cat"]]
        rc, sale = self.revisar(trampas + [malo + " *", "touch {}".format(marca)])
        self.assertFalse(marca.exists())
        self.assertEqual(json.dumps(self.cfg), antes)
        self.assertIn("no se revisaron 11 de los comandos", sale)
        self.assertEqual(sale.count("AVISO"), 2)        # los dos que sí tienen forma de comando: aquí no están permitidos
        self.assertTrue(all(c.isprintable() for c in sale.replace("\n", "")))
        self.assertNotIn("todo bien", sale)
        self.assertNotIn("sudo *", sale)
        self.assertEqual(rc, 0)

    def test_una_lista_enorme_tiene_limite(self):
        muchos = ["cat{} {}".format(i, "a" * 190) for i in range(300)]
        f = self.faltan(muchos)
        self.assertEqual(len(f), 50)
        self.assertLessEqual(max(map(len, f)), 120)
        self.assertIn("no se revisaron 100 de los comandos", self.revisar(muchos)[1])

    def test_aviso_no_cambia_el_codigo_de_salida(self):
        rc, sale = self.revisar(self.pide + ["no-existe-aqui *"])
        self.assertEqual((rc, "FALTA" in sale), (0, False), sale)
        self.assertEqual(self.revisar(self.pide)[0], 0)
        for x in ("AVISO le falta el programa no-existe-aqui\n", "No podrá hacer: las que usan «no-existe-aqui *»", "Arreglo: "):
            self.assertIn(x, sale)
        self.assertTrue(sale.splitlines()[-1].startswith("RESUMEN Puede trabajar, pero le falta: el programa no-existe-aqui, permiso para"))
        (self.tmp / "token").write_text("")     # lo que sí es grave sigue deteniendo
        self.assertEqual(self.revisar(self.pide)[0], 1)

    def test_si_el_aislamiento_no_abre_no_culpa_a_los_programas(self):
        with mock.patch.object(faltantes.proceso, "ejecutar_corto", return_value=(1, "")):
            self.assertEqual(self.faltan(), ["el aislamiento de las tareas (bwrap)"])

    def test_en_marcha(self):
        self.programa("taller/env/bin/python", "echo x >> '{}'; echo ABRE".format(self.tmp / "aperturas"))
        Path(self.cfg["carpeta_datos"]).mkdir()
        dichos, panel = [], Panel(None)
        r = faltantes.Revision(self.cfg, panel, dichos.append, threading.Event(), cada=1800, reintento=60)
        self.assertEqual((r.paso(), r.faltan), (60, None))
        panel.pedidos = self.pide + ["git log *"]
        stop = Path(self.cfg["carpeta_datos"], "STOP")
        stop.touch()
        self.assertEqual((r.paso(), r.faltan, (self.tmp / "aperturas").exists()), (60, None, False))
        stop.unlink()
        for _ in range(3):
            self.assertEqual((r.paso(), r.faltan), (1800, ["permiso para «git log *»"]))
        self.assertEqual((self.tmp / "aperturas").read_text(), "x\n")       # el navegador, una sola vez
        self.assertEqual(len(dichos), 1)
        panel.pedidos = ErrorServidor("caído")
        self.assertEqual((r.paso(), r.faltan), (60, ["permiso para «git log *»"]))
        panel.pedidos = self.pide
        self.assertEqual((r.paso(), r.faltan, len(dichos)), (1800, [], 2))

    @unittest.skipUnless(list(Path(faltantes.TALLER).glob("navegador/chromium*/*/*")), "sin el navegador del taller")
    def test_el_navegador_de_verdad(self):
        self.assertTrue(faltantes.navegador_abre(dict(self.cfg, rutas_solo_lectura=[faltantes.TALLER]), faltantes.TALLER))

    def test_va_en_el_latido_solo_cuando_se_sabe(self):
        panel = Panel(self.pide)
        v = vig.Vigilante(self.cfg, panel)
        self.assertNotIn("faltan", v.armar_latido()["acepta"])
        v.revision.faltan = ["el programa npm"]
        self.assertEqual(v.armar_latido()["acepta"]["faltan"], ["el programa npm"])
        self.assertEqual(panel.veces, 0)        # el latido no pregunta ni revisa nada


@unittest.skipUnless(shutil.which("bwrap"), "sin bwrap")
class FaltantesAislados(Faltantes):
    """Lo mismo dentro de bwrap, donde solo existe lo que verá una tarea."""
    aislamiento = "bwrap"

    def test_un_programa_que_la_tarea_no_ve(self):
        p = str(self.programa("casa/bin/npm")) + " *"
        self.assertTrue(os.access(p[:-2], os.X_OK))
        self.assertEqual(self.faltan([p], comandos=[p]), ["el programa " + p[:-2]])
        self.assertEqual(self.faltan([p], comandos=[p], rutas_solo_lectura=[str(self.tmp / "casa")]), [])

    def test_no_abre_un_taller_que_no_es_de_aqui(self):
        """Aquí no puede dejar una marca afuera: se mira qué se manda a abrir."""
        self.programa("ajeno/taller/env/bin/python", "echo ABRE")
        ajeno = str(self.programa("ajeno/taller/ver")) + " *"
        with mock.patch.object(faltantes, "navegador_abre", return_value=True) as abre:
            self.faltan([ajeno], rutas_solo_lectura=[str(self.tmp)])
            abre.assert_not_called()

    def test_en_marcha(self):
        self.skipTest("deja marcas fuera del aislamiento; ya se prueba sin él")


if __name__ == "__main__":
    unittest.main()
