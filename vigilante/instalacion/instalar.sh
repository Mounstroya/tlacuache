#!/usr/bin/env bash
# Prepara el usuario y las carpetas del vigilante. Se puede ejecutar varias veces.
# NO instala paquetes, NO activa el servicio, NO inicia sesión en Claude y NO arranca nada.
#
#   sudo ./instalar.sh --claude /ruta/al/programa/claude            muestra lo que haría
#   sudo ./instalar.sh --claude /ruta/al/programa/claude --aplicar  lo hace
set -euo pipefail

USUARIO=agentes
CASA=/var/lib/agentes
PROGRAMA=/opt/agentes
AJUSTES=/etc/agentes
ORIGENES=/srv/agentes/origenes
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLAUDE=""
APLICAR=0

while [ $# -gt 0 ]; do
  case "$1" in
    --claude) CLAUDE="${2:?falta la ruta}"; shift 2 ;;
    --aplicar) APLICAR=1; shift ;;
    *) echo "Opción desconocida: $1" >&2; exit 2 ;;
  esac
done

hacer() {
  if [ "$APLICAR" = 1 ]; then "$@"; else printf 'haría:'; printf ' %q' "$@"; echo; fi
}

[ "$APLICAR" = 0 ] || [ "$(id -u)" = 0 ] || { echo "Para --aplicar hace falta root" >&2; exit 1; }
for p in python3 git bwrap; do
  command -v "$p" >/dev/null || { echo "Falta el programa $p. En Debian y Ubuntu: sudo apt install python3 git bubblewrap socat" >&2; exit 1; }
done
command -v socat >/dev/null || echo "Aviso: falta socat; las tareas con Bash se rechazarán hasta instalarlo."

# 1. Usuario de sistema, sin contraseña y sin terminal de entrada.
if ! id "$USUARIO" >/dev/null 2>&1; then
  hacer useradd --system --user-group --home-dir "$CASA" --no-create-home --shell /usr/sbin/nologin "$USUARIO"
fi

# 2. Si el usuario ya existía con permisos de más, se detiene: no se corrige en silencio.
if id "$USUARIO" >/dev/null 2>&1; then
  for g in $(id -Gn "$USUARIO"); do
    case "$g" in
      sudo|admin|wheel|docker|lxd|root) echo "ALTO: $USUARIO está en el grupo $g. Quítalo y repite." >&2; exit 1 ;;
    esac
  done
  if [ "$(id -u)" = 0 ] && sudo -n -l -U "$USUARIO" 2>/dev/null | grep -q 'may run'; then
    echo "ALTO: $USUARIO tiene reglas de sudo. Quítalas y repite." >&2; exit 1
  fi
fi

# 3. Carpetas. El programa y los ajustes son de root: el agente no puede cambiarlos.
hacer install -d -o root -g root -m 0755 "$PROGRAMA" "$PROGRAMA/vigilante" "$PROGRAMA/bin" "$(dirname "$ORIGENES")" "$ORIGENES"
hacer install -d -o root -g "$USUARIO" -m 0750 "$AJUSTES"
hacer install -d -o "$USUARIO" -g "$USUARIO" -m 0700 "$CASA" "$CASA/datos" "$CASA/claude"

# 4. Programa.
for f in vigilante.py lanzar.py configuracion.py uso.py proceso.py cliente.py repos.py red.py puente.py limpieza.py relevos.py faltantes.py creditos.py LICENSE.leftover; do
  hacer install -o root -g root -m 0644 "$AQUI/$f" "$PROGRAMA/vigilante/$f"
done

# 5. Copia fija de claude: el agente no la puede cambiar y no se actualiza sola.
if [ -n "$CLAUDE" ]; then
  [ "$CLAUDE" -ef "$PROGRAMA/bin/claude" ] || hacer install -o root -g root -m 0755 "$(readlink -f "$CLAUDE")" "$PROGRAMA/bin/claude"
elif [ ! -x "$PROGRAMA/bin/claude" ]; then
  echo "Aviso: falta $PROGRAMA/bin/claude; repite con --claude RUTA."
fi

# 6. Ajustes: solo si no existen, para no pisar los tuyos.
[ -e "$AJUSTES/config.local.json" ] || hacer install -o root -g "$USUARIO" -m 0640 "$AQUI/config.ejemplo.json" "$AJUSTES/config.local.json"
[ -e "$AJUSTES/topes.json" ] || hacer install -o root -g "$USUARIO" -m 0640 "$AQUI/topes.ejemplo.json" "$AJUSTES/topes.json"
[ -e "$AJUSTES/vigilante.token" ] || hacer install -o root -g "$USUARIO" -m 0640 /dev/null "$AJUSTES/vigilante.token"

# 7. Unidad de systemd: se copia, no se activa.
hacer install -o root -g root -m 0644 "$AQUI/instalacion/agentes-vigilante.service" /etc/systemd/system/agentes-vigilante.service
hacer systemctl daemon-reload

[ "$APLICAR" = 1 ] || { echo; echo "No se cambió nada. Para hacerlo, repite con --aplicar."; exit 0; }
cat <<FIN

Listo. Falta (ver README.md):
  1. Panel y token: ./instalar_panel.sh
  2. Iniciar sesión en Claude como $USUARIO
  3. Ejecutar «uso» y «revisar», y solo entonces activar el servicio
FIN
