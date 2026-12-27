"""Limpieza de trabajo/ y registros/ por antigüedad y tamaño. No toca nada más.

Solo borra lo que el vigilante creó y ya cerró. Ante la duda (tarea en pausa, sin ficha, nombre
desconocido, enlace u otro disco) no borra.
"""
import os
import re
import shutil
import stat
import time
from pathlib import Path

NOMBRES = {"trabajo": re.compile(r"([A-Za-z0-9][A-Za-z0-9_-]{0,63})(?:\.anterior-(\d{19}))?"),
           "registros": re.compile(r"([A-Za-z0-9][A-Za-z0-9_-]{0,63})\.(?:jsonl|err)")}
CERRADAS = ("terminada", "fallida")


def tamano(ruta):
    """Espacio real en disco, sin seguir enlaces."""
    s = os.lstat(str(ruta))
    total = s.st_blocks * 512
    if stat.S_ISDIR(s.st_mode):
        for raiz, carpetas, archivos in os.walk(str(ruta), followlinks=False):
            for n in carpetas + archivos:
                try:
                    total += os.lstat(os.path.join(raiz, n)).st_blocks * 512
                except OSError:
                    pass
    return total


def _borrar(ruta):
    if not stat.S_ISDIR(os.lstat(str(ruta)).st_mode):
        return os.unlink(str(ruta))
    # el agente pudo quitar permisos a sus carpetas
    os.chmod(str(ruta), 0o700)
    for raiz, carpetas, _ in os.walk(str(ruta), followlinks=False):
        for n in carpetas:
            r = os.path.join(raiz, n)
            if not os.path.islink(r):
                os.chmod(r, 0o700)
    shutil.rmtree(str(ruta))     # en Linux no sigue enlaces, ni siquiera cambiados a media operación


def _candidatos(base, patron, fichas, en_curso):
    """[(cerrada_en, ruta)] de lo que sí se puede borrar."""
    s = os.lstat(str(base))
    if not stat.S_ISDIR(s.st_mode):
        raise OSError("{} no es una carpeta propia".format(base))
    r = []
    for n in os.listdir(str(base)):
        ruta, m = Path(base, n), patron.fullmatch(n)
        if not m:
            continue
        e = os.lstat(str(ruta))
        if e.st_dev != s.st_dev or e.st_uid != os.getuid() or not (
                stat.S_ISDIR(e.st_mode) if base.name == "trabajo" else stat.S_ISREG(e.st_mode)):
            continue
        if base.name == "trabajo" and m.group(2):       # copia que una tarea nueva reemplazó
            r.append((int(m.group(2)) / 1e9, ruta))
            continue
        f = fichas.get(m.group(1)) or {}
        # la fecha sale de la ficha: la de los archivos la puede cambiar el agente
        if m.group(1) != en_curso and f.get("estado") in CERRADAS and isinstance(f.get("cerrada_en"), (int, float)):
            r.append((f["cerrada_en"], ruta))
    return sorted(r, key=lambda x: (x[0], str(x[1])))


def limpiar(datos, fichas, en_curso, limites, ahora=None):
    """Devuelve las rutas borradas. `limites`: {dias, trabajo_mb, registros_mb}."""
    ahora = time.time() if ahora is None else ahora
    borradas = []
    for carpeta, patron in NOMBRES.items():
        base = Path(datos, carpeta)
        try:
            quedan = []
            for cuando, ruta in _candidatos(base, patron, fichas, en_curso):
                if ahora - cuando > limites["dias"] * 86400:
                    _borrar(ruta)
                    borradas.append(str(ruta))
                else:
                    quedan.append(ruta)
            sobra = tamano(base) - limites[carpeta + "_mb"] * 1024 * 1024
            for ruta in quedan:
                if sobra <= 0:
                    break
                n = tamano(ruta)
                _borrar(ruta)
                borradas.append(str(ruta))
                sobra -= n
        except OSError:
            continue        # lo que no se pudo borrar se intenta en la siguiente vuelta
    return borradas
