#!/bin/sh
# Deja que el vigilante llegue al DNS de esta red, y a nada más de ella. Lo ejecuta systemd como root al arrancar el servicio.
ips="$(sed -n 's/^[[:space:]]*nameserver[[:space:]]\{1,\}\([0-9A-Fa-f.:]*\).*/\1/p' /etc/resolv.conf)"
[ -z "$ips" ] || systemctl set-property --runtime agentes-vigilante.service "IPAddressAllow=$(echo $ips)" || true
