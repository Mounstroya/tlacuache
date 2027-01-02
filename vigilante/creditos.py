"""Créditos de la API de Claude: una segunda fuente, de pago, para cuando el plan llega a su tope.

Apagado de inicio. Hacen falta tres cosas: los topes en dólares en topes.json, la llave en un archivo de este equipo y el
interruptor del panel. La llave puede ponerse a mano en ese archivo o llegar una vez desde el panel; de aquí no sale: al panel
solo se le dicen sus últimos 4 caracteres, y no va a los argumentos ni a los registros.
"""
import fcntl
import json
import os
import re
import stat
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from cliente import guardar_json
from configuracion import ErrorConfiguracion

LLAVE = re.compile(r"sk-ant-(?!admin)[A-Za-z0-9_-]{20,300}\Z")
TAREAS_MAX, DIAS_MAX = 500, 60
MINIMO = 0.01


def leer_llave(ruta):
    if not ruta:
        raise ErrorConfiguracion("Falta la llave de la API: pégala en Ajustes, en «Créditos de la API»")
    try:
        if os.stat(ruta).st_mode & (stat.S_IRWXO | stat.S_IWGRP):
            raise ErrorConfiguracion("El archivo de la llave de la API lo pueden leer o cambiar otros usuarios")
        llave = Path(ruta).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        raise ErrorConfiguracion("No se pudo leer el archivo de la llave de la API")
    if not LLAVE.match(llave):
        raise ErrorConfiguracion("La llave de la API no tiene el formato esperado")
    return llave


class Creditos:
    """La cuenta de lo gastado. Antes de cada tarea se aparta su tope completo; al terminar se cambia por lo que costó.
    Si no se sabe cuánto costó, se queda el tope: nunca se cuenta de menos."""

    def __init__(self, cfg):
        self.archivo_llave = cfg.get("archivo_llave_api")
        self.del_panel = Path(cfg["carpeta_datos"], "llave_api")
        self.ruta = Path(cfg["carpeta_datos"], "creditos.json")

    def llave(self):
        """La que se puso desde el panel o, si no hay, la del archivo de la configuración."""
        return leer_llave(str(self.del_panel) if self.del_panel.exists() else self.archivo_llave)

    def guardar_llave(self, llave):
        """La que mandó la persona desde el panel. True si se guardó."""
        if not isinstance(llave, str) or not LLAVE.match(llave):
            return False
        nueva = self.del_panel.with_name("llave_api.nueva")
        nueva.unlink(missing_ok=True)
        with open(os.open(str(nueva), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(llave + "\n")
        os.replace(str(nueva), str(self.del_panel))
        return True

    def _leer(self):
        try:
            d = json.loads(self.ruta.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"total": 0, "dias": {}, "tareas": {}, "apartado": {}}
        except (OSError, ValueError):
            d = None
        try:
            numeros = [d["total"], *d["dias"].values(), *d["tareas"].values(), *(a["usd"] for a in d["apartado"].values())]
            if all(isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x < 1e9 for x in numeros):
                return d
        except (TypeError, KeyError, AttributeError):
            pass
        raise ErrorConfiguracion("No se pudo leer la cuenta de créditos gastados")      # sin la cuenta no se gasta

    @contextmanager
    def _abierta(self):
        """Los carriles son procesos distintos y comparten la cuenta."""
        with open(str(self.ruta) + ".lock", "w") as candado:
            fcntl.flock(candado, fcntl.LOCK_EX)
            d = self._leer()
            yield d
            d["dias"] = dict(sorted(d["dias"].items())[-DIAS_MAX:])
            d["tareas"] = dict(list(d["tareas"].items())[-TAREAS_MAX:])
            guardar_json(self.ruta, d)

    @staticmethod
    def _sumas(d):
        hoy, apartado = date.today().isoformat(), d["apartado"].values()
        return (d["dias"].get(hoy, 0) + sum(a["usd"] for a in apartado if a["dia"] == hoy),
                d["total"] + sum(a["usd"] for a in apartado))

    @classmethod
    def _falta(cls, d, topes, usd):
        """Por qué no cabe un gasto de `usd`, o None."""
        hoy, total = cls._sumas(d)
        if total + usd > topes["usd_total"] + 1e-9:
            return "Se llegó al tope total de créditos de la API"
        if hoy + usd > topes["usd_dia"] + 1e-9:
            return "Se llegó al tope de créditos de la API de hoy"
        return None

    def resumen(self, topes):
        """Lo que se informa al panel, o None si este equipo no los tiene permitidos."""
        if not topes:
            return None
        r = {"listo": False, "motivo": None, "hoy": None, "total": None, "llave": None}
        try:
            d = self._leer()
            r["hoy"], r["total"] = (round(x, 2) for x in self._sumas(d))
            r["llave"] = self.llave()[-4:]
            # Se exige que quepa una tarea completa: con menos se cortaría a la mitad.
            r["motivo"] = self._falta(d, topes, topes["usd_tarea"])
        except ErrorConfiguracion as e:
            r["motivo"] = str(e)
        r["listo"] = r["motivo"] is None
        return r

    def apartar(self, tid, topes):
        """Dólares que puede gastar ahora esta tarea; 0 si ya usó los suyos. None si no caben en el día o en el total."""
        with self._abierta() as d:
            usd = round(topes["usd_tarea"] - d["tareas"].get(tid, 0), 4)
            if usd < MINIMO:
                return 0
            if self._falta(d, topes, usd):
                return None
            d["apartado"][tid] = {"usd": usd, "dia": date.today().isoformat()}
            return usd

    def liquidar(self, tid, costo):
        """Cambia lo apartado por el costo real. Devuelve lo que se anotó."""
        if not self.ruta.exists():
            return 0
        with self._abierta() as d:
            a = d["apartado"].pop(tid, None)
            if not a:
                return 0
            usd = a["usd"] if costo is None else costo
            d["total"] = round(d["total"] + usd, 6)
            d["dias"][a["dia"]] = round(d["dias"].get(a["dia"], 0) + usd, 6)
            d["tareas"][tid] = round(d["tareas"].pop(tid, 0) + usd, 6)
            return usd
