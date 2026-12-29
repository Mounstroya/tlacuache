#!/usr/bin/env bash
# Prepara el integrador: su usuario, sus carpetas y su servicio. Se puede ejecutar varias veces.
# NO pide ni copia tu clave de GitHub, NO activa el servicio y NO une nada.
#
#   sudo ./instalar.sh             muestra lo que haría
#   sudo ./instalar.sh --aplicar   lo hace
set -euo pipefail

USUARIO=agentes-integrador
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APLICAR=0
case "${1:-}" in "") ;; --aplicar) APLICAR=1 ;; *) echo "Opción desconocida: $1" >&2; exit 2 ;; esac

hacer() {
  if [ "$APLICAR" = 1 ]; then "$@"; else printf 'haría:'; printf ' %q' "$@"; echo; fi
}

[ "$APLICAR" = 0 ] || [ "$(id -u)" = 0 ] || { echo "Con --aplicar se ejecuta con sudo." >&2; exit 1; }
id agentes >/dev/null 2>&1 || { echo "Primero instala el vigilante: falta el usuario «agentes»." >&2; exit 1; }

id "$USUARIO" >/dev/null 2>&1 || hacer useradd --system --user-group --home-dir "/var/lib/$USUARIO" --shell /usr/sbin/nologin "$USUARIO"
hacer install -d -o "$USUARIO" -g "$USUARIO" -m 0750 "/var/lib/$USUARIO"
# Los agentes dejan aquí sus ramas; el integrador solo las lee. El resto de las entregas sigue cerrado.
hacer install -d -o agentes -g "$USUARIO" -m 2750 /var/lib/agentes-salida
hacer install -d -o root -g "$USUARIO" -m 0750 "/etc/$USUARIO"
hacer install -d -o root -g root -m 0755 /opt/agentes/integrador
hacer install -o root -g root -m 0755 "$AQUI/integrador.py" /opt/agentes/integrador/integrador.py
[ -e "/etc/$USUARIO/config.local.json" ] || hacer install -o root -g "$USUARIO" -m 0640 "$AQUI/config.ejemplo.json" "/etc/$USUARIO/config.local.json"
hacer install -o root -g root -m 0644 "$AQUI/agentes-integrador.service" /etc/systemd/system/agentes-integrador.service
hacer install -d -m 0755 /etc/systemd/system/agentes-vigilante.service.d
if [ "$APLICAR" = 1 ]; then
  printf '[Service]\nReadWritePaths=/var/lib/agentes-salida\n' > /etc/systemd/system/agentes-vigilante.service.d/salida.conf
else
  echo "haría: dejar que el vigilante escriba en /var/lib/agentes-salida"
fi
hacer systemctl daemon-reload

# El token con que habla con el panel. Se crea una vez y se guarda en los dos lados; no sale en pantalla.
ENV="$AQUI/../servidor/.env"
if [ ! -f "$ENV" ]; then echo "Falta servidor/.env: instala primero el panel." >&2
elif [ "$APLICAR" = 0 ]; then echo "haría: crear TOKEN_INTEGRADOR en servidor/.env y /etc/$USUARIO/panel.token"
else
  T="$(sed -n "s/^TOKEN_INTEGRADOR=//p" "$ENV" | tr -d "'\"")"
  if [ -z "$T" ]; then
    T="$(python3 -c 'import secrets; print(secrets.token_urlsafe(36))')"
    sed -i '/^TOKEN_INTEGRADOR=/d' "$ENV"
    [ -z "$(tail -c1 "$ENV")" ] || echo >> "$ENV"
    echo "TOKEN_INTEGRADOR=$T" >> "$ENV"
  fi
  printf %s "$T" | install -o root -g "$USUARIO" -m 0640 /dev/stdin "/etc/$USUARIO/panel.token"
fi

[ "$APLICAR" = 1 ] || { echo; echo "No se cambió nada. Para hacerlo, repite con --aplicar."; exit 0; }
echo; echo "Listo. Lo que falta está en integrador/README.md."
