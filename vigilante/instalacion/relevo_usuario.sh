#!/bin/bash
# Ejecuta algo dentro de la caja del relevo instalado sin sudo. Lo copia instalar_relevo_usuario.sh.
# Dentro no existen tu carpeta personal, tus discos, Docker ni sudo, y los ajustes y el programa son de solo lectura.
# Cada tarea va además en su propia caja, que la arma el vigilante.
set -euo pipefail
B="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
C=(bwrap --unshare-user --unshare-ipc --unshare-uts --die-with-parent
  --ro-bind /usr /usr --ro-bind /etc /etc --bind /proc /proc --dev /dev --tmpfs /tmp --tmpfs /run --tmpfs /var)
for d in bin sbin lib lib64 lib32; do
  if [ -L "/$d" ]; then C+=(--symlink "$(readlink "/$d")" "/$d"); elif [ -d "/$d" ]; then C+=(--ro-bind "/$d" "/$d"); fi
done
# El DNS, si /etc/resolv.conf apunta a /run. Se monta la carpeta: el archivo cambia al moverse de red.
R="$(readlink -f /etc/resolv.conf || true)"
case "$R" in /run/*/*) C+=(--ro-bind "$(dirname "$R")" "$(dirname "$R")") ;; esac
C+=(--ro-bind "$B/programa" /opt/agentes --ro-bind "$B/ajustes" /opt/ajustes --bind "$B/casa" /var/lib/agentes --chdir /var/lib/agentes
  --setenv HOME /var/lib/agentes --setenv CLAUDE_CONFIG_DIR /var/lib/agentes/claude --setenv PATH /usr/bin:/bin
  --setenv LANG C.UTF-8 --setenv TERM "${TERM:-dumb}" --setenv PYTHONUNBUFFERED 1)
case "${1:-}" in
  claude) shift; exec env -i PATH=/usr/bin:/bin "${C[@]}" /opt/agentes/bin/claude "$@" ;;
  correr | uso | revisar) exec env -i PATH=/usr/bin:/bin "${C[@]}" /usr/bin/python3 -I /opt/agentes/vigilante/lanzar.py "$1" --config /opt/ajustes/config.local.json ;;
  dentro) shift; exec env -i PATH=/usr/bin:/bin "${C[@]}" "$@" ;;
  *) echo "Uso: $0 correr | uso | revisar | claude … | dentro ORDEN" >&2; exit 2 ;;
esac
