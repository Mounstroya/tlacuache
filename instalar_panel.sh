#!/usr/bin/env bash
# Pide la contraseña del panel, crea servidor/.env, entrega el token al vigilante y enciende el panel.
# Antes: compilar la imagen e instalar el vigilante con --aplicar.
# Uso: ./instalar_panel.sh [IP] [SUBRED] [PUERTO]
#   IP: 127.0.0.1 si no la pones, o la de tu VPN; nunca 0.0.0.0.   SUBRED: si no la pones, busca una libre.
set -euo pipefail
IP="${1:-127.0.0.1}"; SUBRED="${2:-}"; PUERTO="${3:-8710}"; IMAGEN="${IMAGEN:-tlacuache-servidor:local}"
AJUSTES=/etc/agentes; UNIDAD=/etc/systemd/system/agentes-vigilante.service.d
cd "$(dirname "${BASH_SOURCE[0]}")/servidor"

# Todo lo que puede fallar se revisa antes de escribir nada.
[ ! -e .env ] || { echo "Ya existe servidor/.env; no lo cambio."; exit 1; }
docker image inspect "$IMAGEN" >/dev/null 2>&1 || {
  echo "No encuentro la imagen $IMAGEN, o tu usuario no puede usar Docker. Compílala: docker build --target final -t $IMAGEN servidor"; exit 1; }
sudo test -f "$AJUSTES/config.local.json" || { echo "Primero instala el vigilante: vigilante/instalacion/instalar.sh con --aplicar"; exit 1; }
# La subred pedida, o la primera libre: ni en las rutas del equipo ni en las redes de Docker.
SUBRED="$({ ip -4 route | cut -d' ' -f1; docker network ls -q | xargs -r docker network inspect -f '{{range .IPAM.Config}}{{.Subnet}} {{end}}'; } |
  python3 -c '
import ipaddress as i, sys
def red(t):
    try: return i.IPv4Network(t, strict=False)
    except ValueError: return None
usadas = [r for r in map(red, sys.stdin.read().split()) if r]
pedidas = [red(sys.argv[1])] if sys.argv[1] else i.IPv4Network("172.30.0.0/16").subnets(new_prefix=24)
for r in pedidas:
    if r is None or not r.is_private: sys.exit("Esa subred no es válida: usa una /24 privada.")
    if not any(r.overlaps(u) for u in usadas): print(r); break
else: sys.exit("La subred ya está en uso. Indica otra: ./instalar_panel.sh IP SUBRED")
' "$SUBRED")"

read -rsp "Contraseña del panel (mínimo 12 caracteres): " A; echo
read -rsp "Repítela: " B; echo
[ "$A" = "$B" ] || { echo "No coinciden. Intenta otra vez."; exit 1; }
umask 077
SECRETOS="$(printf '%s\n' "$A" | docker run --rm -i --network none "$IMAGEN" python -m app.preparar)"
unset A B
# Comillas simples: Compose no interpreta los signos $ del hash.
{ sed -E "s/^([A-Z_]+)=(.*)$/\1='\2'/" <<<"$SECRETOS"
  printf '%s\n' "IP_PUBLICA=$IP" "PUERTO=$PUERTO" "SUBRED=$SUBRED" "IMAGEN=$IMAGEN"
  [ -z "${COMPOSE_PROJECT_NAME:-}" ] || echo "COMPOSE_PROJECT_NAME=$COMPOSE_PROJECT_NAME"; } > .env
if ! docker compose up -d; then
  rm .env
  echo "No encendió; el motivo está arriba. Corrígelo y repite."; exit 1
fi

TOKEN="$(sed -n "s/^TOKEN_VIGILANTE='\(.*\)'$/\1/p" .env)"
printf '%s' "$TOKEN" | sudo tee "$AJUSTES/vigilante.token" >/dev/null
sudo sed -i -E "s#\"servidor_url\": \"[^\"]*\"#\"servidor_url\": \"http://$IP:$PUERTO\"#" "$AJUSTES/config.local.json"
# La unidad bloquea las redes privadas; el contenedor del panel está en una.
sudo install -d -m 0755 "$UNIDAD"
printf '[Service]\nIPAddressAllow=%s\n' "$SUBRED" | sudo tee "$UNIDAD/servidor.conf" >/dev/null
sudo chmod 0644 "$UNIDAD/servidor.conf"
sudo systemctl daemon-reload

for _ in $(seq 30); do
  [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q servidor)")" = healthy ] && { echo "Listo: http://$IP:$PUERTO"; exit 0; }
  sleep 2
done
echo "El panel no respondió a tiempo. Revisa: cd servidor && docker compose logs"; exit 1
