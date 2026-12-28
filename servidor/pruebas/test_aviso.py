"""Modo Aviso: cuándo avisa, qué ofrece y que nunca inicia nada.

Va contra la base, sin el servidor web, así que también corre sin dependencias desde `servidor/`:
python3 -m unittest pruebas.test_aviso
"""
import tempfile
import time
import unittest

from app import cambios, negocio as n
from app.config import Config
from app.db import Base
from app.seguridad import crear_hash

HASH = crear_hash("clave-de-prueba-123", n=2 ** 10)  # costo bajo solo en pruebas
TOPES = {"reserva_semanal": 30, "tope_cinco_horas": 80, "max_turnos": 60, "max_minutos": 45, "max_paralelo": 1,
         "automatico_permitido": False, "lectura_max_segundos": 300}
HORA = 3600


def uso(semanal=10, cinco=5, faltan=24 * HORA, **mas):
    t = time.time()
    return {"leido_en": t, "plan": "demo", "fuente": "prueba", "confiable": True, "uso_extra": False,
            "cinco_horas": {"usado": cinco, "reinicia": t + HORA}, "semanal": {"usado": semanal, "reinicia": t + faltan}, **mas}


class Aviso(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.cfg = Config(ruta_datos=carpeta.name, token_vigilante="v" * 40, token_admin="a" * 40, clave_hash=HASH)
        self.base = Base(carpeta.name)
        self.modo("aviso")
        self.latido()

    def hacer(self, f, *args, **mas):
        with self.base.escribir() as con:
            return f(con, *args, **mas)

    def sql(self, orden, *valores):
        self.hacer(lambda con: con.execute(orden, valores))

    def modo(self, modo):
        self.hacer(cambios.aplicar_desde_panel, "modo", {"modo": modo}, False)  # False: sin contraseña

    def latido(self, corrida=None, tarea=None, **mas):
        return self.hacer(n.recibir_latido, self.cfg, {"uso": uso(), "topes": TOPES, "estado": "libre",
                                                       "corrida_id": corrida, "tarea_id": tarea, **mas})

    def sobrante(self):
        with self.base.leer() as con:
            return n.resumen(con, self.cfg)["sobrante"]

    def propuesta(self, objetivo="Probar", **mas):
        return self.hacer(n.crear_corrida, self.cfg, {"objetivo": objetivo, "perfil": "ventas", **mas}, "panel")

    def terminada(self, objetivo, *notas):
        cid = self.propuesta(objetivo)
        self.sql("UPDATE corridas SET estado='terminada' WHERE id=?", cid)
        self.sql("UPDATE tareas SET estado='terminada' WHERE corrida_id=?", cid)
        with self.base.leer() as con:
            tareas = [t["id"] for t in con.execute("SELECT id FROM tareas WHERE corrida_id=? ORDER BY id", (cid,))]
        self.assertLessEqual(len(notas), len(tareas))
        for tid, nota in zip(tareas, notas):  # como quedaron en una base de antes, por tarea
            self.sql("UPDATE tareas SET calificacion=? WHERE id=?", nota, tid)
        return cid

    def ofrecidas(self):
        return [(c["id"], c["accion"]) for c in self.sobrante()["corridas"]]

    # ---- cuándo avisa ----

    def test_avisa_con_los_puntos_y_la_hora_del_reinicio(self):
        lectura = uso(20)
        self.latido(uso=lectura)
        self.assertEqual(self.sobrante(), {"puntos": 50, "reinicia": lectura["semanal"]["reinicia"], "corridas": []})

    def test_en_aviso_y_automatico(self):
        self.modo("manual")
        self.assertIsNone(self.sobrante())
        self.latido(topes={**TOPES, "automatico_permitido": True})
        self.hacer(cambios.aplicar_desde_panel, "modo", {"modo": "automatico"}, True)
        self.assertIsNotNone(self.sobrante())
        self.modo("aviso")
        self.assertIsNotNone(self.sobrante())

    def test_48_horas_o_menos_para_el_reinicio(self):
        for faltan, avisa in ((48 * HORA - 5, True), (48 * HORA + 60, False), (60, True), (-60, False)):
            with self.subTest(faltan):
                self.latido(uso=uso(faltan=faltan))
                self.assertEqual(self.sobrante() is not None, avisa)

    def test_15_puntos_antes_del_tope_mas_estricto(self):
        for semanal, avisa in ((55, True), (56, False), (70, False), (100, False)):
            with self.subTest(semanal):
                self.latido(uso=uso(semanal))
                self.assertEqual(self.sobrante() is not None, avisa)
        self.latido(uso=uso(40), topes={**TOPES, "reserva_semanal": 50})
        self.assertIsNone(self.sobrante())
        self.latido(uso=uso(30))
        self.hacer(cambios.aplicar_desde_panel, "limites", {"reserva_semanal": 60}, False)
        self.assertIsNone(self.sobrante())

    def test_la_ventana_de_cinco_horas_permite_iniciar(self):
        for cinco, avisa in ((69, True), (70, False), (90, False)):
            with self.subTest(cinco):
                self.latido(uso=uso(cinco=cinco))
                self.assertEqual(self.sobrante() is not None, avisa)

    def test_lectura_vigente_y_confiable(self):
        for nombre, lectura in (("falló", None), ("no confiable", uso(confiable=False)), ("vieja", uso(leido_en=time.time() - 400)),
                                ("futura", uso(leido_en=time.time() + 400)), ("uso extra", uso(uso_extra=True))):
            with self.subTest(nombre):
                self.latido(uso=lectura)
                self.assertIsNone(self.sobrante())
                self.latido()
                self.assertIsNotNone(self.sobrante())

    def test_vigilante_desconectado(self):
        self.sql("UPDATE ajustes SET valor=json_set(valor,'$.recibido',?) WHERE clave='vigilante'", int(time.time()) - 60)
        self.assertIsNone(self.sobrante())

    def test_si_falta_un_dato_no_avisa(self):
        nulo = {"usado": None, "reinicia": None}
        t = time.time()
        for nombre, mas in (("semanal", {"semanal": None}), ("cinco horas", {"cinco_horas": None}), ("nulos", {"semanal": nulo}),
                            ("reinicio", {"semanal": {"usado": 10, "reinicia": None}}),
                            ("usado", {"semanal": {"usado": None, "reinicia": t + HORA}}), ("cinco nulos", {"cinco_horas": nulo}),
                            ("leido_en", {"leido_en": None}), ("confiable", {"confiable": None}), ("uso_extra", {"uso_extra": None})):
            with self.subTest(nombre):
                self.latido(uso=uso(**mas))
                self.assertIsNone(self.sobrante())

    def test_sin_latido_o_sin_topes_no_avisa(self):
        self.sql("DELETE FROM ajustes WHERE clave='vigilante'")
        self.assertIsNone(self.sobrante())
        self.latido(topes=None)
        self.assertIsNone(self.sobrante())

    def test_no_avisa_con_stop(self):
        self.hacer(n.detener_todo, "panel")
        self.assertIsNone(self.sobrante())
        self.hacer(n.quitar_paro)
        self.assertIsNotNone(self.sobrante())

    def test_no_avisa_con_corrida_activa_en_fila_o_cerrandose(self):
        a = self.propuesta()
        self.assertIsNotNone(self.sobrante())
        self.hacer(n.aprobar_corrida, a)
        self.assertIsNone(self.sobrante())
        self.sql("UPDATE corridas SET activada=NULL WHERE id=?", a)  # solo en la fila
        self.assertIsNone(self.sobrante())
        self.latido()
        t = self.hacer(n.siguiente_tarea, self.cfg, a)
        self.assertIsNone(self.sobrante())
        self.hacer(n.pausar_corrida, a, "panel")  # la tarea todavía se está cerrando
        self.assertIsNone(self.sobrante())
        self.hacer(n.recibir_evento, t["id"], {"tipo": "pausa"})
        self.assertIsNotNone(self.sobrante())

    # ---- qué ofrece ----

    def test_primero_lo_que_espera_aprobacion_de_la_mas_antigua(self):
        buena = self.terminada("Buena", 5)
        a, b = self.propuesta("A"), self.propuesta("B")
        self.propuesta("Borrador", borrador=True)
        self.assertEqual(self.ofrecidas(), [(a, "aprobar"), (b, "aprobar"), (buena, "repetir")])
        c = self.propuesta("C")
        self.propuesta("D")
        self.assertEqual(self.ofrecidas(), [(a, "aprobar"), (b, "aprobar"), (c, "aprobar")])

    def test_para_repetir_solo_terminadas_con_4_o_mas_y_la_mejor_primero(self):
        cuatro, cinco = self.terminada("Cuatro", 4), self.terminada("Cinco", 5)
        self.terminada("Tres", 3)
        self.terminada("Sin nota")
        fallida = self.terminada("Fallida", 5)
        self.sql("UPDATE corridas SET estado='fallida' WHERE id=?", fallida)
        self.assertEqual(self.ofrecidas(), [(cinco, "repetir"), (cuatro, "repetir")])
        self.assertEqual([c["calificacion"] for c in self.sobrante()["corridas"]], [5, 4])

    def test_como_mucho_tres(self):
        for i in range(5):
            self.terminada(f"Buena {i}", 5)
        self.assertEqual(len(self.ofrecidas()), 3)

    def test_no_ofrece_dos_veces_lo_mismo(self):
        self.terminada("Igual", 4)
        mejor = self.terminada("Igual", 5)
        self.assertEqual(self.ofrecidas(), [(mejor, "repetir")])
        repetida = self.hacer(n.repetir_corrida, self.cfg, mejor, "panel")
        self.assertEqual(self.ofrecidas(), [(repetida, "aprobar")])

    # ---- lo que nunca hace ----

    def test_nada_inicia_sin_aprobar(self):
        a = self.propuesta()
        self.terminada("Buena", 5)
        with self.base.leer() as con:
            antes = [tuple(c) for c in con.execute("SELECT * FROM corridas ORDER BY id")]
        for _ in range(3):
            self.assertEqual(len(self.sobrante()["corridas"]), 2)
            self.assertIsNone(self.latido()["corrida"])
            self.assertIsNone(self.hacer(n.siguiente_tarea, self.cfg, a))
        with self.base.leer() as con:
            self.assertEqual([tuple(c) for c in con.execute("SELECT * FROM corridas ORDER BY id")], antes)
        self.hacer(n.aprobar_corrida, a)
        self.assertEqual(self.latido()["corrida"]["config"]["modo"], "aviso")
        self.assertIsNotNone(self.hacer(n.siguiente_tarea, self.cfg, a))

    # ---- configuración ----

    def test_activarlo_no_espera_al_panel_y_un_modo_inventado_se_rechaza(self):
        self.modo("manual")
        p = self.hacer(cambios.previsualizar, self.cfg, "modo", {"modo": "aviso"})
        self.assertFalse(p["requiere_panel"])
        self.assertEqual(self.hacer(cambios.aplicar, p["codigo"])["estado"], "aplicado")
        self.assertIsNotNone(self.sobrante())
        for modo in ("Aviso", "auto", "", None, 1):
            with self.subTest(modo), self.assertRaises(n.ErrorNegocio):
                self.modo(modo)


if __name__ == "__main__":
    unittest.main()
