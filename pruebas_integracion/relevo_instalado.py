"""Prueba los instaladores de relevo con un panel real y un claude falso. Lo usa .github/workflows/relevos.yml.

  python relevo_instalado.py panel IP CARPETA      enciende el panel en esa IP y deja en CARPETA/codigo.txt el código del relevo
  python relevo_instalado.py conectado CARPETA     espera a que el relevo aparezca conectado
  python relevo_instalado.py corrida CARPETA       aprueba una corrida y exige que la termine el relevo
"""
import base64
import http.cookiejar
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CLAVE = "clave-ficticia-de-prueba"
ABRE = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def pide(url, metodo, ruta, cuerpo=None, **cab):
    q = urllib.request.Request(url + ruta, method=metodo, headers=dict({"Content-Type": "application/json"}, **cab),
                               data=None if cuerpo is None else json.dumps(cuerpo).encode())
    try:
        with ABRE.open(q, timeout=10) as r:
            return json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        raise RuntimeError("{} {}: {}".format(e.code, ruta, e.read().decode()[:800]))


def entrar(url):
    csrf = pide(url, "POST", "/api/panel/entrar", {"clave": CLAVE})["csrf"]
    return lambda metodo, ruta, **c: pide(url, metodo, "/api/panel" + ruta, None if metodo == "GET" else c, **{"X-CSRF": csrf})


def esperar(f, limite, que):
    fin = time.time() + limite
    while time.time() < fin:
        try:
            r = f()
        except (OSError, RuntimeError) as e:
            r, que = None, "{} ({})".format(que.split(" (")[0], e)
        if r:
            return r
        time.sleep(2)
    sys.exit("No ocurrió en {} s: {}".format(limite, que))


def panel(ip, carpeta):
    carpeta.mkdir(parents=True, exist_ok=True)
    sal = subprocess.run([sys.executable, "-m", "app.preparar"], input=CLAVE + "\n", stdout=subprocess.PIPE, universal_newlines=True,
                         cwd=str(RAIZ / "servidor"), check=True).stdout
    secretos = dict(l.split("=", 1) for l in sal.splitlines() if "=" in l)
    (carpeta / "datos").mkdir()
    env = dict(os.environ, RUTA_DATOS=str(carpeta / "datos"), HOSTS_PERMITIDOS=ip, PYTHONUTF8="1", **secretos)
    k = {"creationflags": 0x00000008 | 0x00000200 | 0x01000000} if os.name == "nt" else {"start_new_session": True}   # sigue al acabar este paso
    with open(str(carpeta / "panel.log"), "w") as f:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "servir"], cwd=str(RAIZ / "servidor"), env=env,
                         stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, **k)
    url = "http://{}:8710".format(ip)
    esperar(lambda: pide(url, "GET", "/salud")["ok"], 60, "que el panel responda")
    r = entrar(url)("POST", "/equipos", nombre="Prueba", clave=CLAVE)
    (carpeta / "url.txt").write_text(url)
    (carpeta / "codigo.txt").write_text(base64.urlsafe_b64encode(json.dumps({"url": url, "token": r["token"]}).encode()).decode().rstrip("="))
    print("Panel en", url)


def relevo(p):
    return next(x for x in p("GET", "/equipos") if x["id"])


def conectado(p):
    r = esperar(lambda: (lambda x: x["conectado"] and x["semanal"] is not None and x)(relevo(p)), 120, "que el relevo se conecte")
    print("Conectado:", json.dumps(r, ensure_ascii=False))


def corrida(p):
    marca = secrets.token_hex(4)
    encargo = "@@ " + json.dumps([["escribe", "hecho.txt", marca], ["mcp", "entregar", {"resultado": "Listo " + marca}]])
    cid = p("POST", "/corridas", objetivo="Prueba", perfil="codigo", agentes=[{"agente": "vendedor", "porcentaje": 100, "encargo": encargo}])["id"]
    p("POST", "/corridas/{}/aprobar".format(cid), clave=CLAVE)

    def lista():
        c = p("GET", "/corridas/{}".format(cid))
        return c["estado"] in ("terminada", "fallida", "bloqueada") and c
    c = esperar(lista, 120, "que termine la corrida: {} {}".format(relevo(p), p("GET", "/corridas/{}".format(cid))["motivo"]))
    t = c["tareas"][0]
    if (c["estado"], t["resultado"], t["archivos"]) != ("terminada", "Listo " + marca, ["hecho.txt"]):
        sys.exit(json.dumps(c, ensure_ascii=False, indent=1)[-6000:])
    print("La corrida terminó en el relevo y dejó", t["archivos"])


if __name__ == "__main__":
    que = sys.argv[1]
    if que == "servir":
        sys.path.insert(0, os.getcwd())
        import uvicorn
        from app.config import desde_entorno
        from app.main import crear_app
        uvicorn.run(crear_app(desde_entorno()), host="0.0.0.0", port=8710, access_log=False)
    elif que == "panel":
        panel(sys.argv[2], Path(sys.argv[3]).resolve())
    else:
        {"conectado": conectado, "corrida": corrida}[que](entrar((Path(sys.argv[2]) / "url.txt").read_text()))
