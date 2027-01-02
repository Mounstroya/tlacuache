"""Llaves de la API de paso hacia su equipo.

La persona la pega en el panel y el equipo la recoge en su siguiente latido. Mientras, vive solo en la memoria de este proceso:
no se escribe en la base, en los registros ni en los respaldos, y el panel no la puede volver a mostrar.
"""
import re
import time

LLAVE = re.compile(r"sk-ant-(?!admin)[A-Za-z0-9_-]{20,300}\Z")
VIGENCIA = 120      # segundos: si el equipo no la recoge, se olvida


def dejar(estado, equipo, llave):
    estado.llaves[equipo] = (llave, time.monotonic() + VIGENCIA)


def por_entregar(estado, equipo, puesta):
    """La que espera ese equipo, o None. Se olvida cuando el equipo confirma que ya la tiene (`puesta`: sus últimos 4) o al vencer."""
    for e, (_, vence) in list(estado.llaves.items()):
        if time.monotonic() > vence:
            estado.llaves.pop(e, None)
    llave = (estado.llaves.get(equipo) or (None,))[0]
    if llave and puesta == llave[-4:]:
        estado.llaves.pop(equipo, None)
        return None
    return llave
