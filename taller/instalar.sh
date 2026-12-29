#!/usr/bin/env bash
# Prepara el taller: un Python con lo que usan tus repos y un navegador, para que los agentes corran pruebas y vean pantallas.
# Baja paquetes de internet (cerca de 800 MB). Los agentes solo lo leen: no pueden cambiarlo ni instalar nada.
#
#   sudo taller/instalar.sh flask requests             muestra lo que haría
#   sudo taller/instalar.sh --aplicar flask requests   lo hace
set -euo pipefail
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
D=/opt/agentes/taller
PYTHON="${PYTHON:-python3}"      # si el del equipo es viejo: sudo PYTHON=/ruta/python3.12 taller/instalar.sh …
APLICAR=0
[ "${1:-}" != --aplicar ] || { APLICAR=1; shift; }
for p in "$@"; do case "$p" in -*) echo "Solo nombres de paquetes: $p" >&2; exit 2 ;; esac; done

hacer() {
  if [ "$APLICAR" = 1 ]; then "$@"; else printf 'haría:'; printf ' %q' "$@"; echo; fi
}
[ "$APLICAR" = 0 ] || [ "$(id -u)" = 0 ] || { echo "Con --aplicar se ejecuta con sudo." >&2; exit 1; }
"$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "El taller necesita Python 3.9 o más nuevo. Dilo con PYTHON=/ruta/python3.12" >&2; exit 1; }

umask 022
hacer install -d -m 0755 "$D" "$D/lib"
[ -x "$D/env/bin/python" ] || hacer "$PYTHON" -m venv --copies "$D/env"
hacer "$D/env/bin/python" -m pip install --quiet --upgrade playwright "$@"
hacer env PLAYWRIGHT_BROWSERS_PATH="$D/navegador" "$D/env/bin/python" -m playwright install --with-deps chromium
hacer install -m 0755 "$AQUI/probar" "$AQUI/probar-todo" "$AQUI/ver" "$D/"
hacer install -m 0644 "$AQUI/lib/taller.py" "$AQUI/lib/ver.py" "$D/lib/"
[ "$APLICAR" = 1 ] || { echo; echo "No se cambió nada. Para hacerlo, repite con --aplicar antes de los paquetes."; exit 0; }
cat <<FIN

Listo. En /etc/agentes/config.local.json agrega:
  "rutas_solo_lectura": ["$D"]
  "comandos": [..., "$D/probar", "$D/probar *", "$D/ver", "$D/ver *"]
y reinicia el vigilante. Si usas el integrador, pon "$D" en su "montar" y ["$D/probar-todo"] en las pruebas del repo.
FIN
