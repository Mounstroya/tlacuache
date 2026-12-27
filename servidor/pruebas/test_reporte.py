"""Punto 30: el reporte semanal. Solo biblioteca estándar: también corre con
`python3 -m unittest pruebas.test_reporte` donde no estén FastAPI ni pytest. La ruta va en test_panel.py."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone, tzinfo

from app import db, reporte

CDMX = timezone(timedelta(hours=-6))  # sin horario de verano desde 2022
DIA = 86400


def hora(*partes, zona=CDMX):
    return int(datetime(*partes, tzinfo=zona).timestamp())


HOY = hora(2026, 12, 27, 15, 30)


class ConVerano(tzinfo):
    """Como Nueva York en marzo de 2026: el día 8 dura 23 horas."""

    def utcoffset(self, d):
        return timedelta(hours=-4 if d.replace(tzinfo=None) >= datetime(2026, 3, 8, 3) else -5)

    def dst(self, d):
        return self.utcoffset(d) + timedelta(hours=5)

    def fromutc(self, d):
        verano = d.replace(tzinfo=None) >= datetime(2026, 3, 8, 7)
        return d + timedelta(hours=-4 if verano else -5)


class Reporte(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.con = db.Base(carpeta.name)._abrir()
        self.addCleanup(self.con.close)

    def corrida(self, *tareas, estado="terminada", cierre=HOY, aprobada=1, motivo="", objetivo="Algo"):
        cid = self.con.execute(
            "INSERT INTO corridas(objetivo,perfil,estado,config,origen,motivo,creada,aprobada,terminada) "
            "VALUES(?,'codigo',?,'{}','panel',?,1,?,?)", (objetivo, estado, motivo, aprobada, cierre)).lastrowid
        for i, t in enumerate(tareas):
            t = {"corrida_id": cid, "orden": i, "agente": "programador", "titulo": f"T{cid}.{i}", "rol": "r", "modelo": "opus",
                 "herramientas": "[]", "max_turnos": 1, "max_minutos": 1, "estado": "terminada", "creada": 1,
                 "iniciada": HOY - 60, "terminada": HOY, **t}
            self.con.execute(f"INSERT INTO tareas({','.join(t)}) VALUES({','.join('?' * len(t))})", tuple(t.values()))
        return cid

    def ver(self, zona=CDMX, momento=HOY):
        return reporte.reporte(self.con, zona, momento)

    def test_semana_vacia(self):
        r = self.ver()
        for p in (r["actual"], r["anterior"]):
            self.assertTrue(p["vacio"])
            self.assertEqual(p["corridas"], {"terminadas": 0, "fallidas": 0, "rechazadas": 0, "detenidas": 0})
            self.assertEqual(p["tareas"], {"terminadas": 0, "bloqueadas": 0, "detenidas": 0, "fallidas": 0, "calificadas": 0, "calificacion": None,
                                           "minutos": 0, "tokens": 0, "puntos_aprox": 0})
            self.assertEqual((p["agentes"], p["mejores"], p["fallas"]), ([], [], []))

    def test_una_propuesta_sin_decidir_no_llena_la_semana(self):
        self.corrida({"estado": "pendiente", "iniciada": None, "terminada": None}, estado="propuesta", cierre=None, aprobada=None)
        self.assertTrue(self.ver()["actual"]["vacio"])

    def test_limites_en_la_zona_configurada(self):
        inicio, anterior, fin = hora(2026, 12, 21), hora(2026, 12, 14), hora(2026, 12, 28)
        for cierre in (anterior - 1, anterior, inicio - 1, inicio, fin - 1):
            self.corrida({"terminada": cierre, "titulo": str(cierre), "calificacion": 5}, cierre=cierre)
        r = self.ver()
        self.assertEqual([(p["desde"], p["hasta"]) for p in (r["actual"], r["anterior"])], [(inicio, fin), (anterior, inicio)])
        titulos = lambda p: [int(t["titulo"]) for t in p["mejores"]]
        self.assertEqual((titulos(r["actual"]), titulos(r["anterior"])), ([fin - 1, inicio], [inicio - 1, anterior]))
        self.assertEqual((r["actual"]["corridas"]["terminadas"], r["anterior"]["corridas"]["terminadas"]), (2, 2))

    def test_la_misma_hora_cae_en_otro_dia_segun_la_zona(self):
        noche = hora(2026, 12, 20, 20)  # en UTC ya es día 21
        self.corrida({"terminada": noche}, cierre=noche)
        self.assertEqual(self.ver()["actual"]["tareas"]["terminadas"], 0)
        self.assertEqual(self.ver(timezone.utc)["actual"]["tareas"]["terminadas"], 1)

    def test_un_cambio_de_horario_no_recorre_la_medianoche(self):
        z = ConVerano()
        antes, medio, fin = reporte.limites(z, hora(2026, 3, 10, 12, zona=timezone.utc))
        self.assertEqual((antes, medio, fin), (hora(2026, 2, 25, 5, zona=timezone.utc), hora(2026, 3, 4, 5, zona=timezone.utc),
                                               hora(2026, 3, 11, 4, zona=timezone.utc)))
        self.assertEqual(fin - medio, 7 * DIA - 3600)

    def test_cuenta_el_cierre_y_no_el_inicio(self):
        self.corrida({"iniciada": HOY - 9 * DIA, "minutos": 12, "consumo_semanal": 3})
        r = self.ver()
        self.assertEqual((r["actual"]["tareas"]["minutos"], r["actual"]["tareas"]["puntos_aprox"]), (12, 3))
        self.assertTrue(r["anterior"]["vacio"])

    def test_tareas_por_agente_y_sin_calificar(self):
        self.corrida({"calificacion": 5, "minutos": 10.25, "tokens": 100, "consumo_semanal": 2},
                     {"calificacion": 4, "minutos": 5, "tokens": 50, "consumo_semanal": 1},
                     {"titulo": "Sin nota", "tokens": 7},
                     {"agente": "borrado", "titulo": "Otra", "terminada": HOY - 5})
        p = self.ver()["actual"]
        uno, dos = p["agentes"]
        self.assertEqual({**uno, "nombre": None}, {
            "agente": "programador", "nombre": None, "terminadas": 3, "bloqueadas": 0, "detenidas": 0, "fallidas": 0, "calificadas": 2, "calificacion": 4.5,
            "minutos": 15.2, "tokens": 157, "puntos_aprox": 3})
        self.assertEqual((dos["nombre"], dos["calificadas"], dos["calificacion"]), ("borrado", 0, None))
        self.assertEqual((p["tareas"]["terminadas"], p["tareas"]["calificacion"]), (4, 4.5))  # sin nota no cuenta como cero

    def test_mejores_primero_y_solo_las_buenas(self):
        self.corrida(*[{"titulo": f"n{n}", "calificacion": n, "terminada": HOY - i} for i, n in enumerate((3, 4, 5, 1))])
        self.assertEqual([(t["titulo"], t["calificacion"]) for t in self.ver()["actual"]["mejores"]], [("n5", 5), ("n4", 4)])

    def test_las_listas_tienen_tope_y_dicen_el_total(self):
        self.corrida(*[{"calificacion": 5}] * 7, *[{"estado": "fallida", "error": "x" * 900}] * 6)
        p = self.ver()["actual"]
        self.assertEqual((len(p["mejores"]), len(p["fallas"]), p["fallas_total"]), (5, 5, 6))
        self.assertEqual(len(p["fallas"][0]["motivo"]), reporte.MAX_MOTIVO)

    def test_cada_final_de_corrida_va_en_su_lugar(self):
        self.corrida()
        self.corrida({"estado": "fallida", "error": "Pasó su tope de turnos"}, estado="fallida")
        self.corrida({"estado": "cancelada", "terminada": None}, estado="detenida", aprobada=None, motivo="Rechazada: no")
        self.corrida(estado="detenida", motivo="STOP")
        p = self.ver()["actual"]
        self.assertEqual(p["corridas"], {"terminadas": 1, "fallidas": 1, "rechazadas": 1, "detenidas": 1})
        self.assertEqual([f["motivo"] for f in p["fallas"]], ["Pasó su tope de turnos"])
        self.assertEqual((p["tareas"]["terminadas"], p["tareas"]["fallidas"]), (0, 1))  # la cancelada nunca corrió

    def test_corrida_bloqueada_muestra_su_motivo(self):
        cid = self.corrida({"estado": "pendiente", "iniciada": None, "terminada": None}, estado="fallida",
                           motivo="El vigilante se bloqueó: dos fallas", objetivo="Lo pedido")
        self.assertEqual(self.ver()["actual"]["fallas"], [{"tarea_id": None, "corrida_id": cid, "titulo": "Lo pedido",
                                                           "motivo": "El vigilante se bloqueó: dos fallas"}])

    def test_corridas_a_medias(self):
        self.corrida({"tokens": 10, "consumo_semanal": 1}, {"estado": "corriendo", "terminada": None, "tokens": 90,
                                                            "minutos": 4, "consumo_semanal": 2},
                     {"estado": "pausada", "terminada": None, "tokens": 5}, {"estado": "pendiente", "iniciada": None, "terminada": None},
                     estado="corriendo", cierre=None)
        p = self.ver()["actual"]
        self.assertEqual(sum(p["corridas"].values()), 0)
        self.assertEqual((p["tareas"]["terminadas"], p["tareas"]["tokens"], p["tareas"]["puntos_aprox"]), (1, 10, 1))
        self.assertEqual(p["a_medias"], {"tareas": 2, "minutos": 4, "tokens": 95, "puntos_aprox": 2})
        self.assertFalse(p["vacio"])

    def test_lo_gastado_al_detener_si_se_suma(self):
        self.corrida({"estado": "pausada", "terminada": None, "iniciada": HOY - 9 * DIA, "tokens": 40, "consumo_semanal": 2},
                     estado="detenida", motivo="STOP")
        r = self.ver()
        p = r["actual"]
        self.assertEqual((p["tareas"]["detenidas"], p["tareas"]["tokens"], p["tareas"]["puntos_aprox"]), (1, 40, 2))
        self.assertEqual((p["a_medias"]["tareas"], r["anterior"]["vacio"]), (0, True))

    def test_lo_bloqueado_no_cuenta_como_hecho(self):
        self.corrida({"resultado": "RESULTADO: bloqueado\nFalta un permiso", "tokens": 9, "calificacion": 5})
        p = self.ver()["actual"]
        self.assertEqual((p["tareas"]["terminadas"], p["tareas"]["bloqueadas"], p["tareas"]["tokens"]), (0, 1, 9))
        self.assertEqual(p["mejores"], [])

    def test_la_respuesta_de_la_corrida_vale_para_sus_tareas(self):
        for sirvio in ("si", "no", "saltar"):
            cid = self.corrida({"titulo": sirvio})
            self.con.execute("UPDATE corridas SET sirvio=? WHERE id=?", (sirvio, cid))
        p = self.ver()["actual"]
        self.assertEqual((p["tareas"]["calificadas"], p["tareas"]["calificacion"]), (2, 3))
        self.assertEqual([t["titulo"] for t in p["mejores"]], ["si"])

    def test_la_que_se_dio_por_perdida_usa_la_hora_de_la_bitacora(self):
        cid = self.corrida({"estado": "fallida", "error": "Perdida", "iniciada": HOY - 8 * DIA, "terminada": None})
        tid = self.con.execute("SELECT id FROM tareas").fetchone()[0]
        self.assertEqual(self.ver()["anterior"]["fallas_total"], 1)  # sin bitácora queda el inicio
        self.con.execute("INSERT INTO eventos(corrida_id,tarea_id,actor,tipo,creado) VALUES(?,?,'sistema','tarea_fallida',?)",
                         (cid, tid, HOY - DIA))
        r = self.ver()
        self.assertEqual((r["actual"]["fallas_total"], r["anterior"]["fallas_total"]), (1, 0))


if __name__ == "__main__":
    unittest.main()
