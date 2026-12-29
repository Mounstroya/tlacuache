"""Lo usan los instaladores de relevo. Guarda el código del panel (variable CODIGO) en los ajustes y conserva lo demás.

    configurar_relevo.py CARPETA_DE_AJUSTES [ARCHIVO_DE_SYSTEMD]
"""
import base64, ipaddress, json, os, re, socket, sys
from urllib.parse import urlsplit
d, codigo = sys.argv[1], re.sub(r"[^A-Za-z0-9+/_=-]", "", os.environ["CODIGO"])     # al pegarlo llegan espacios, saltos o marcas
def leer(n):
    with open(os.path.join(d, n), encoding="utf-8") as f:
        return f.read()
def guardar(n, t):
    with open(os.path.join(d, n), "w", encoding="utf-8") as f:     # existe desde instalar.sh, con su dueño y permisos
        f.write(t)
cfg = json.loads(leer("config.local.json"))
if codigo:
    try:
        c = json.loads(base64.urlsafe_b64decode(codigo + "=" * (-len(codigo) % 4)))
        url, token = c["url"], c["token"]
        u = urlsplit(url)
        assert u.scheme in ("http", "https") and u.hostname and re.fullmatch(r"[A-Za-z0-9_-]{32,200}", token)
    except Exception:
        sys.exit("El código no es válido: cópialo completo desde el panel.")
    cfg.update(servidor_url=url.rstrip("/"))
    guardar("vigilante.token", token)
elif not leer("vigilante.token").strip():
    sys.exit("Falta el código.")
cfg.update(relevo=True, repos={})
guardar("config.local.json", json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")
if os.environ["AUTOMATICO"]:
    guardar("topes.json", json.dumps(dict(json.loads(leer("topes.json")), automatico_permitido=os.environ["AUTOMATICO"] == "si"), indent=4) + "\n")
u = urlsplit(cfg["servidor_url"])
try:
    ips = sorted({x[4][0] for x in socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), type=socket.SOCK_STREAM)})
except OSError as e:
    sys.exit("No encuentro la dirección del panel ({}): {}. ¿La VPN está encendida en esta computadora?".format(u.hostname, e))
if len(sys.argv) > 2:       # con systemd del sistema, las redes privadas están cerradas
    os.makedirs(os.path.dirname(sys.argv[2]), exist_ok=True)
    with open(sys.argv[2], "w") as f:
        f.write("[Service]\n" + "".join("IPAddressAllow={}\n".format(i) for i in ips if ipaddress.ip_address(i).is_private))
