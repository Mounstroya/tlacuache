#!/usr/bin/env bash
# Convierte esta computadora en un relevo: trabaja para el panel que ya tienes en otra. Se puede repetir.
#
#   sudo ./instalar_relevo.sh                 pregunta el código que da el panel (Ajustes > Computadoras)
#     --codigo-de ARCHIVO   lo lee de ahí y borra el archivo
#     --claude RUTA         usa ese programa claude en vez de descargar el oficial
#     --automatico si|no    si puede trabajar sola en los espacios encendidos; sin esto, pregunta
#     --sin-sesion          no abre el inicio de sesión de Claude ni activa el servicio
set -euo pipefail
CASA=/var/lib/agentes; AJUSTES=/etc/agentes; UNIDAD=/etc/systemd/system/agentes-vigilante.service.d
CLAUDE=""; AUTOMATICO=""; SESION=1; ARCHIVO=""
while [ $# -gt 0 ]; do
  case "$1" in
    --codigo-de) ARCHIVO="${2:?falta el archivo}"; shift 2 ;;
    --claude) CLAUDE="${2:?falta la ruta}"; shift 2 ;;
    --automatico) AUTOMATICO="${2:?si o no}"; shift 2 ;;
    --sin-sesion) SESION=0; shift ;;
    *) echo "Opción desconocida: $1" >&2; exit 2 ;;
  esac
done
[ -z "$CLAUDE" ] || CLAUDE="$(readlink -f "$CLAUDE")"
[ -z "$ARCHIVO" ] || ARCHIVO="$(readlink -f "$ARCHIVO")"
cd "$(dirname "${BASH_SOURCE[0]}")"
alto() { echo; echo "ALTO: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || alto "ejecútalo con sudo."
[ -d /run/systemd/system ] || alto "este Linux no usa systemd."
if [ -e "$AJUSTES/config.local.json" ] && ! grep -q '"relevo": true' "$AJUSTES/config.local.json" && [ -s "$AJUSTES/vigilante.token" ]; then
  alto "aquí ya está el equipo principal. Un relevo va en otra computadora."
fi

# 1. El código, con la dirección del panel y la clave de esta computadora. Se lee así para que no quede en el historial.
if [ -n "$ARCHIVO" ]; then
  CODIGO="$(cat "$ARCHIVO")"; rm -f "$ARCHIVO"
else
  if [ -s "$AJUSTES/vigilante.token" ]; then
    echo "Esta computadora ya tiene su código. Deja vacío para conservarlo."
  fi
  printf 'Código del panel (Ajustes > Computadoras): '
  IFS= read -r CODIGO || true
  echo
fi
if [ -z "$AUTOMATICO" ] && [ ! -e "$AJUSTES/topes.json" ]; then
  echo "Los espacios encendidos trabajan sin pedir permiso en cada ronda, dentro de tus topes."
  printf '¿Esta computadora puede ayudarles? [s/N]: '
  IFS= read -r R || R=no
  case "$R" in s|S|si|SI|Si|sí|Sí) AUTOMATICO=si ;; *) AUTOMATICO=no ;; esac
fi

# 2. Programas.
FALTAN=()
for p in python3:python3 git:git bwrap:bubblewrap socat:socat curl:curl; do command -v "${p%%:*}" >/dev/null || FALTAN+=("${p##*:}"); done
if [ ${#FALTAN[@]} -gt 0 ]; then
  command -v apt-get >/dev/null || alto "instala primero: ${FALTAN[*]}"
  echo "Instalo: ${FALTAN[*]}"
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends "${FALTAN[@]}" ca-certificates >/dev/null
fi

# 3. Usuario, carpetas y programa: lo mismo que en el equipo principal.
./instalar.sh --aplicar >/dev/null
if [ -n "$CLAUDE" ]; then
  ./instalar.sh --claude "$CLAUDE" --aplicar >/dev/null
elif [ ! -x /opt/agentes/bin/claude ]; then
  echo "Descargo Claude Code con su instalador oficial…"
  T="$(mktemp -d "$CASA/instalar.XXXXXX")"; chown agentes: "$T"
  trap 'rm -rf "$T"' EXIT
  curl -fsSL https://claude.ai/install.sh -o "$T/install.sh"
  (cd "$T" && runuser -u agentes -- env HOME="$T" bash "$T/install.sh" >/dev/null) || alto "no se pudo descargar Claude Code. Instálalo y repite con --claude RUTA."
  ./instalar.sh --claude "$T/.local/bin/claude" --aplicar >/dev/null
fi

# 4. Configuración. Lo que ya hayas cambiado se queda.
CODIGO="$CODIGO" AUTOMATICO="$AUTOMATICO" python3 -I - "$AJUSTES" <<'PY' || alto "no se guardó la configuración."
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
os.makedirs("/etc/systemd/system/agentes-vigilante.service.d", exist_ok=True)
with open("/etc/systemd/system/agentes-vigilante.service.d/servidor.conf", "w") as f:
    f.write("[Service]\n" + "".join("IPAddressAllow={}\n".format(i) for i in ips if ipaddress.ip_address(i).is_private))
PY
# El servicio no entra a la red local. El DNS suele estar ahí, y cambia al moverse de red: se permite al arrancar.
install -o root -g root -m 0755 permitir_dns.sh /opt/agentes/bin/permitir_dns.sh
printf '[Service]\nExecStartPre=+/opt/agentes/bin/permitir_dns.sh\n' > "$UNIDAD/dns.conf"
systemctl daemon-reload

# 5. ¿Se llega al panel, y reconoce a esta computadora?
URL="$(python3 -I -c 'import json;print(json.load(open("/etc/agentes/config.local.json"))["servidor_url"])')"
R="$(printf 'header = "Authorization: Bearer %s"\n' "$(cat "$AJUSTES/vigilante.token")" |
  curl -sS --noproxy '*' -m 15 -o /dev/null -w '%{http_code}' -K - "$URL/api/vigilante/config")" || R=0
case "$R" in
  200) echo "Panel: conectado ($URL)." ;;
  401) alto "el panel no reconoce este código. Crea otro en Ajustes > Computadoras." ;;
  *) alto "no se llega al panel en $URL (respuesta $R). ¿La VPN está encendida en esta computadora?" ;;
esac

COMO=(runuser -u agentes -- env HOME=$CASA CLAUDE_CONFIG_DIR=$CASA/claude)
[ "$SESION" = 1 ] || { echo "Falta iniciar sesión en Claude: repite este instalador sin --sin-sesion."; exit 0; }

# 6. Tu cuenta de Claude, en esta computadora. Tlacuache no la ve ni la manda al panel.
cd /
if ! "${COMO[@]}" /opt/agentes/bin/claude auth status >/dev/null 2>&1; then
  echo; echo "Ahora inicia sesión con tu cuenta de Claude."
  "${COMO[@]}" /opt/agentes/bin/claude auth login || alto "no se inició sesión. Repite el instalador."
fi
"${COMO[@]}" python3 -I /opt/agentes/vigilante/lanzar.py revisar --config $AJUSTES/config.local.json || alto "corrige lo que dice FALTA y repite el instalador."
systemctl enable -q agentes-vigilante
systemctl restart agentes-vigilante
echo; echo "Listo. En unos segundos aparece como «Conectada» en Ajustes > Computadoras."
