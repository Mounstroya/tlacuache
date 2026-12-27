#!/usr/bin/env bash
# Pide la contraseña del panel, crea servidor/.env, entrega el token al vigilante y enciende el panel.
# Uso: ./instalar_panel.sh IP_PRIVADA SUBRED [PUERTO]     (no usar 0.0.0.0)
set -euo pipefail
IP="${1:?Falta la IP privada}"; SUBRED="${2:?Falta la subred libre, por ejemplo una /24}"; PUERTO="${3:-8710}"
cd "$(dirname "${BASH_SOURCE[0]}")/servidor"
[ ! -e .env ] || { echo "Ya existe servidor/.env; no lo cambio."; exit 1; }
read -rsp "Contraseña del panel (mínimo 12 caracteres): " A; echo
read -rsp "Repítela: " B; echo
[ "$A" = "$B" ] || { echo "No coinciden. Intenta otra vez."; exit 1; }
umask 077
SECRETOS="$(printf '%s\n' "$A" | docker run --rm -i --network none tlacuache-servidor:local python -m app.preparar)"
unset A B
# Comillas simples: Compose no interpreta los signos $ del hash.
{ sed -E "s/^([A-Z_]+)=(.*)$/\1='\2'/" <<<"$SECRETOS"; echo "IP_PUBLICA=$IP"; echo "PUERTO=$PUERTO"; echo "SUBRED=$SUBRED"; } > .env
TOKEN="$(sed -n "s/^TOKEN_VIGILANTE='\(.*\)'$/\1/p" .env)"
printf '%s' "$TOKEN" | sudo tee /etc/agentes/vigilante.token >/dev/null
sudo sed -i -E "s#\"servidor_url\": \"[^\"]*\"#\"servidor_url\": \"http://$IP:$PUERTO\"#" /etc/agentes/config.local.json
docker compose up -d
for _ in $(seq 20); do [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q servidor)")" = healthy ] && { echo "Listo: http://$IP:$PUERTO"; exit 0; }; sleep 2; done
echo "El panel no respondió a tiempo. Revisa: docker compose logs"; exit 1
