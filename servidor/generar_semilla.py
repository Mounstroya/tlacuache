"""Genera app/semilla.json desde ../agentes, la única fuente de agentes y perfiles.

  python3 generar_semilla.py              la escribe
  python3 generar_semilla.py --comprobar  falla si quedó distinta
"""
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ORIGEN, DESTINO = AQUI.parent / "agentes", AQUI / "app" / "semilla.json"
AGENTE = ("id", "nombre", "descripcion", "modelo", "herramientas", "max_turnos", "max_minutos", "instrucciones")
PERFIL = ("id", "nombre", "descripcion", "agentes")


def _leer(ruta):
    return json.loads(ruta.read_text("utf-8"))


def generar():
    agentes = [_leer(r) for r in sorted((ORIGEN / "ejemplos").glob("*.json"))]
    # tareas_iniciales.json no es un perfil, pero fija en qué orden se sugieren.
    orden = list(_leer(ORIGEN / "perfiles" / "tareas_iniciales.json"))
    perfiles = [_leer(r) for r in sorted((ORIGEN / "perfiles").glob("*.json")) if r.stem != "tareas_iniciales"]
    perfiles.sort(key=lambda p: orden.index(p["id"]) if p["id"] in orden else len(orden))
    return json.dumps({"agentes": [{k: a[k] for k in AGENTE} for a in agentes],
                       "perfiles": [{k: p[k] for k in PERFIL} for p in perfiles]}, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    if "--comprobar" in sys.argv:
        sys.exit(0 if DESTINO.read_text("utf-8") == generar() else "app/semilla.json es distinta de ../agentes")
    DESTINO.write_text(generar(), "utf-8")
