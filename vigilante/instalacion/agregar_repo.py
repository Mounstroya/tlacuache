#!/usr/bin/env python3
"""Da acceso a un repo. Sin --aplicar solo muestra lo que haría.

    sudo python3 agregar_repo.py mi-proyecto --ruta /ruta/al/repo
    sudo python3 agregar_repo.py mi-proyecto --github dueño/repo --pruebas "python3 -m unittest discover -s pruebas"

Con --ruta los agentes parten de una copia local. Con --github parten de la rama principal en GitHub y el integrador lleva
sus ramas de regreso: hay que instalarlo antes. Después se activa el repo en el panel, en Ajustes.
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

VIGILANTE = Path("/etc/agentes/config.local.json")
INTEGRADOR = Path("/etc/agentes-integrador/config.local.json")
CASA_INTEGRADOR = "/var/lib/agentes-integrador"
EXTRAS = Path("/etc/systemd/system/agentes-vigilante.service.d")
ORIGENES = "/srv/agentes/origenes"


def guardar(ruta, dato, aplicar):
    """Conserva dueño y permisos, y deja la versión anterior a un lado."""
    if not aplicar:
        return print("cambiaría:", ruta)
    s = os.stat(str(ruta))
    shutil.copy2(str(ruta), str(ruta) + ".anterior")
    nuevo = Path(str(ruta) + ".nuevo")
    nuevo.write_text(json.dumps(dato, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chown(str(nuevo), s.st_uid, s.st_gid)
    os.chmod(str(nuevo), s.st_mode & 0o777)
    os.replace(str(nuevo), str(ruta))
    print("cambiado:", ruta, "(la anterior quedó en {}.anterior)".format(ruta.name))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("nombre")
    de = p.add_mutually_exclusive_group(required=True)
    de.add_argument("--ruta")
    de.add_argument("--github")
    p.add_argument("--rama", default="main")
    p.add_argument("--pruebas", default="")
    p.add_argument("--relevos", action="store_true", help="también para tus otras computadoras")
    p.add_argument("--aplicar", action="store_true")
    a = p.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,79}", a.nombre) or not re.fullmatch(r"[A-Za-z0-9_][\w./-]*", a.rama):
        sys.exit("El nombre y la rama llevan letras, números, puntos y guiones.")
    if a.aplicar and os.geteuid():
        sys.exit("Con --aplicar se ejecuta con sudo.")
    if a.github:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", a.github):
            sys.exit("--github lleva dueño/repo.")
        if not INTEGRADOR.exists():
            sys.exit("Falta instalar el integrador: integrador/instalar.sh")
        c = json.loads(INTEGRADOR.read_text(encoding="utf-8"))
        c.setdefault("repos", {})[a.nombre] = {**c["repos"].get(a.nombre, {}), "github": a.github, "rama": a.rama, "pruebas": shlex.split(a.pruebas)}
        guardar(INTEGRADOR, c, a.aplicar)
        origen = "{}/espejos/{}.git".format(CASA_INTEGRADOR, a.nombre)
        orden = ["runuser", "-u", "agentes-integrador", "--", "/usr/bin/python3", "-I", "/opt/agentes/integrador/integrador.py", "espejos", "--config", str(INTEGRADOR)]
        print("$", " ".join(orden))
        if a.aplicar:
            subprocess.run(orden, check=True)
    else:
        ruta = os.path.realpath(a.ruta)
        origen = ruta if os.path.isfile(os.path.join(ruta, "HEAD")) else os.path.join(ruta, ".git")
        if not os.path.isfile(os.path.join(origen, "HEAD")):
            sys.exit("Ahí no hay un repo de git: " + a.ruta)
    if re.search(r"[\s:\\%]", origen):
        sys.exit("La ruta no puede llevar espacios, dos puntos, % ni diagonales invertidas.")
    destino = "{}/{}.git".format(ORIGENES, a.nombre)
    c = json.loads(VIGILANTE.read_text(encoding="utf-8"))
    c.setdefault("repos", {})[a.nombre] = {**c["repos"].get(a.nombre, {}), "ruta": destino, "rama": a.rama, **({"relevos": True} if a.relevos else {})}
    if a.github:
        c["carpeta_salida"] = "/var/lib/agentes-salida"
    guardar(VIGILANTE, c, a.aplicar)
    extra = EXTRAS / "repo-{}.conf".format(a.nombre)
    texto = "[Service]\nBindReadOnlyPaths={}:{}\n".format(origen, destino)
    if a.aplicar:
        os.makedirs(destino, exist_ok=True)
        EXTRAS.mkdir(parents=True, exist_ok=True)
        extra.write_text(texto, encoding="utf-8")
        subprocess.run(["systemctl", "daemon-reload"], check=True)
        print("Listo. Cuando no haya una tarea corriendo: sudo systemctl restart agentes-vigilante"
              + (" agentes-integrador" if a.github else "") + "\nDespués activa «{}» en el panel, en Ajustes.".format(a.nombre))
    else:
        print("escribiría:", extra, "\n" + texto + "\nNo se cambió nada. Para hacerlo, repite con --aplicar.")


if __name__ == "__main__":
    main()
