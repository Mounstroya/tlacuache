"""Captura una pantalla de la app del repo y dice si se desborda o tiene errores."""
import argparse

from taller import navegador

a = argparse.ArgumentParser(description=__doc__)
a.add_argument("ruta", nargs="?", default="/")
a.add_argument("ancho", nargs="?", type=int, default=390)
a.add_argument("archivo", nargs="?", default="/tmp/ver.png")
a.add_argument("--llenar", action="append", nargs=2, default=[], metavar=("SELECTOR", "TEXTO"), help="antes de la captura; se repite por campo")
a.add_argument("--tocar", action="append", default=[], metavar="SELECTOR", help="después de llenar")
a.add_argument("--luego", metavar="RUTA", help="a dónde ir después, por ejemplo tras entrar con una cuenta")
o = a.parse_args()
with navegador(ancho=o.ancho) as (p, url):
    r = p.goto(url + o.ruta)
    for selector, texto in o.llenar:
        p.fill(selector, texto)
    for selector in o.tocar:
        p.click(selector)
        p.wait_for_load_state()
    if o.luego:
        r = p.goto(url + o.luego)
    p.wait_for_timeout(500)
    ancho, visible, alto = p.evaluate("[document.documentElement.scrollWidth, innerWidth, document.documentElement.scrollHeight]")
    p.screenshot(path=o.archivo, full_page=alto < 6000)
    print("estado {} · ancho del contenido {} de {}{} · errores: {}".format(
        r.status, ancho, visible, " (SE DESBORDA)" if ancho > visible else "", p.errores or "ninguno"))
    print("captura en", o.archivo)
