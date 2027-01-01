#!/usr/bin/env bash
# Relevo sin sudo: corre con tu usuario, mientras tu sesión está abierta. Se puede repetir.
#
#   ./instalar_relevo_usuario.sh              pregunta el código que da el panel (Ajustes > Computadoras)
#     --carpeta RUTA        dónde guardarlo todo. Sin esto, ~/.local/share/tlacuache-relevo
#     --claude RUTA         copia ese programa claude. Sin esto, el que ya tienes
#     --automatico si|no    si puede trabajar sola en los espacios encendidos; sin esto, pregunta
#     --sin-sesion          no abre el inicio de sesión de Claude ni activa el servicio
#     --quitar              detiene el servicio y borra la carpeta, con sus entregas y su sesión de Claude
set -euo pipefail
UNIDAD="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/tlacuache-relevo.service"
BASE=""; CLAUDE=""; AUTOMATICO=""; SESION=1; QUITAR=0
while [ $# -gt 0 ]; do
  case "$1" in
    --carpeta) BASE="$(readlink -m "${2:?falta la ruta}")"; shift 2 ;;
    --claude) CLAUDE="$(readlink -f "${2:?falta la ruta}")"; shift 2 ;;
    --automatico) AUTOMATICO="${2:?si o no}"; shift 2 ;;
    --sin-sesion) SESION=0; shift ;;
    --quitar) QUITAR=1; shift ;;
    *) echo "Opción desconocida: $1" >&2; exit 2 ;;
  esac
done
cd "$(dirname "${BASH_SOURCE[0]}")"
alto() { echo; echo "ALTO: $*" >&2; exit 1; }
[ "$(id -u)" != 0 ] || alto "sin sudo. Con sudo se usa instalar_relevo.sh."
# Si ya estaba instalado, la carpeta es la misma de antes.
ANTES="$(sed -n 's/^# carpeta: //p' "$UNIDAD" 2>/dev/null || true)"
[ -z "$ANTES" ] || [ -z "$BASE" ] || [ "$ANTES" = "$BASE" ] || alto "ya está instalado en $ANTES. Quítalo primero con --quitar."
BASE="${ANTES:-${BASE:-$HOME/.local/share/tlacuache-relevo}}"
AJUSTES="$BASE/ajustes"

if [ "$QUITAR" = 1 ]; then
  [ -n "$ANTES" ] && [ -f "$BASE/.tlacuache-relevo" ] || alto "no está instalado."
  systemctl --user disable --now tlacuache-relevo 2>/dev/null || true
  rm -f "$UNIDAD"; systemctl --user daemon-reload
  chmod -R u+rwX "$BASE"; rm -rf "$BASE"
  echo "Listo. Quítala también del panel, en Ajustes > Computadoras."; exit 0
fi

FALTAN=()
for p in python3:python3 git:git bwrap:bubblewrap socat:socat curl:curl; do command -v "${p%%:*}" >/dev/null || FALTAN+=("${p##*:}"); done
[ ${#FALTAN[@]} = 0 ] || alto "faltan programas: sudo apt install ${FALTAN[*]}"
systemctl --user show-environment >/dev/null 2>&1 || alto "tu sesión no tiene systemd de usuario."
case "$BASE" in *[[:space:]%\"\\]*) alto "la carpeta no puede llevar espacios, comillas ni %." ;; esac
[ ! -e "$BASE" ] || [ -f "$BASE/.tlacuache-relevo" ] || [ -z "$(ls -A "$BASE")" ] || alto "$BASE ya tiene otras cosas. Elige otra con --carpeta."
if [ -z "$CLAUDE" ] && [ ! -x "$BASE/programa/bin/claude" ]; then
  CLAUDE="$(command -v claude || true)"; [ -n "$CLAUDE" ] || CLAUDE="$HOME/.local/bin/claude"
  [ -x "$CLAUDE" ] || alto "no encuentro claude. Instálalo o indica --claude RUTA."
  CLAUDE="$(readlink -f "$CLAUDE")"
fi

# 1. Código del panel
[ ! -s "$AJUSTES/vigilante.token" ] || echo "Esta computadora ya tiene su código. Deja vacío para conservarlo."
printf 'Código del panel (Ajustes > Computadoras): '
IFS= read -r CODIGO || true
echo
if [ -z "$AUTOMATICO" ] && [ ! -e "$AJUSTES/topes.json" ]; then
  echo "Los espacios encendidos trabajan sin pedir permiso en cada ronda, dentro de tus topes."
  printf '¿Esta computadora puede ayudarles? [s/N]: '
  IFS= read -r R || R=no
  case "$R" in s|S|si|SI|Si|sí|Sí) AUTOMATICO=si ;; *) AUTOMATICO=no ;; esac
fi

# 2. Archivos. El claude es una copia: no usa ni toca tu sesión de Claude Code.
umask 077
mkdir -p "$BASE/programa/vigilante" "$BASE/programa/bin" "$AJUSTES" "$BASE/casa/datos" "$BASE/casa/claude" "$(dirname "$UNIDAD")"
touch "$BASE/.tlacuache-relevo"
for f in vigilante.py lanzar.py configuracion.py uso.py proceso.py cliente.py repos.py red.py puente.py limpieza.py relevos.py faltantes.py creditos.py LICENSE.leftover; do
  install -m 0644 "../$f" "$BASE/programa/vigilante/$f"
done
install -m 0755 relevo_usuario.sh "$BASE/programa/relevo.sh"
[ -z "$CLAUDE" ] || install -m 0755 "$CLAUDE" "$BASE/programa/bin/claude"
[ -e "$AJUSTES/config.local.json" ] || sed 's#/etc/agentes/#/opt/ajustes/#' ../config.ejemplo.json > "$AJUSTES/config.local.json"
[ -e "$AJUSTES/topes.json" ] || cp ../topes.ejemplo.json "$AJUSTES/topes.json"
[ -e "$AJUSTES/vigilante.token" ] || : > "$AJUSTES/vigilante.token"
CODIGO="$CODIGO" AUTOMATICO="$AUTOMATICO" python3 -I configurar_relevo.py "$AJUSTES" || alto "no se guardó la configuración."

# 3. ¿Se llega al panel, y reconoce a esta computadora?
URL="$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["servidor_url"])' "$AJUSTES/config.local.json")"
R="$(printf 'header = "Authorization: Bearer %s"\n' "$(cat "$AJUSTES/vigilante.token")" |
  curl -sS --noproxy '*' -m 15 -o /dev/null -w '%{http_code}' -K - "$URL/api/vigilante/config")" || R=0
case "$R" in
  200) echo "Panel: conectado ($URL)." ;;
  401) alto "el panel no reconoce este código. Crea otro en Ajustes > Computadoras." ;;
  *) alto "no se llega al panel en $URL (respuesta $R). ¿La VPN está encendida en esta computadora?" ;;
esac

# 4. Servicio de tu usuario
cat > "$UNIDAD" <<FIN
# carpeta: $BASE
[Unit]
Description=Relevo de Tlacuache
StartLimitIntervalSec=600
StartLimitBurst=10

[Service]
ExecStart=$BASE/programa/relevo.sh correr
# El proceso principal es bwrap: la señal de cierre va al vigilante, que está dentro, y se espera a que guarde lo que llevaba.
ExecStop=/bin/sh -c 'pkill -TERM -P \$MAINPID; while kill -0 \$MAINPID 2>/dev/null; do sleep 0.5; done'
UMask=0077
Restart=on-failure
RestartSec=30
KillMode=mixed
TimeoutStopSec=120
Nice=10
IOSchedulingClass=idle
CPUQuota=100%
MemoryMax=3G
TasksMax=1000

[Install]
WantedBy=default.target
FIN
systemctl --user daemon-reload

[ "$SESION" = 1 ] || { echo "Falta iniciar sesión en Claude: repite este instalador sin --sin-sesion."; exit 0; }
if ! "$BASE/programa/relevo.sh" claude auth status >/dev/null 2>&1; then
  echo; echo "Ahora inicia sesión con tu cuenta de Claude. Es una sesión aparte: no cambia la que ya usas."
  "$BASE/programa/relevo.sh" claude auth login || alto "no se inició sesión. Repite el instalador."
fi
echo "Reviso esta computadora. Puede tardar un par de minutos…"
SALE="$("$BASE/programa/relevo.sh" revisar)" && BIEN=1 || BIEN=0
printf '%s\n' "$SALE"
[ "$BIEN" = 1 ] || alto "corrige lo que dice FALTA y repite el instalador."
systemctl --user enable -q tlacuache-relevo
systemctl --user restart tlacuache-relevo
echo
echo "Listo. En unos segundos aparece como «Conectada» en Ajustes > Computadoras."
echo "Trabaja mientras tu sesión esté abierta. Para que siga al cerrarla: sudo loginctl enable-linger $USER"
echo "Detener: systemctl --user stop tlacuache-relevo      Ver qué hace: journalctl --user -u tlacuache-relevo -n 30"
# Lo que falta no detiene la instalación, pero se repite al final para que no se pierda entre los demás renglones.
RESUMEN="$(printf '%s\n' "$SALE" | sed -n 's/^RESUMEN //p')"
if [ -n "$RESUMEN" ]; then
  echo; echo "OJO: $RESUMEN."
  echo "Arriba, en cada AVISO, dice cómo arreglarlo. La configuración está en $AJUSTES/config.local.json. Después repite este instalador."
fi
