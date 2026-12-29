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
CODIGO="$CODIGO" AUTOMATICO="$AUTOMATICO" python3 -I configurar_relevo.py "$AJUSTES" "$UNIDAD/servidor.conf" || alto "no se guardó la configuración."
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
echo "Reviso esta computadora. Puede tardar un par de minutos…"
SALE="$("${COMO[@]}" python3 -I /opt/agentes/vigilante/lanzar.py revisar --config $AJUSTES/config.local.json)" && BIEN=1 || BIEN=0
printf '%s\n' "$SALE"
[ "$BIEN" = 1 ] || alto "corrige lo que dice FALTA y repite el instalador."
systemctl enable -q agentes-vigilante
systemctl restart agentes-vigilante
echo; echo "Listo. En unos segundos aparece como «Conectada» en Ajustes > Computadoras."
# Lo que falta no detiene la instalación, pero se repite al final para que no se pierda entre los demás renglones.
RESUMEN="$(printf '%s\n' "$SALE" | sed -n 's/^RESUMEN //p')"
if [ -n "$RESUMEN" ]; then
  echo; echo "OJO: $RESUMEN."
  echo "Arriba, en cada AVISO, dice cómo arreglarlo. La configuración está en $AJUSTES/config.local.json. Después repite este instalador."
fi
