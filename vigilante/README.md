# Vigilante

Lee el uso del plan de Claude, pide tareas al servidor (una a la vez, o hasta `max_paralelo`), las ejecuta aisladas con `claude -p` y las corta al llegar a un tope. Python 3.8 o posterior, solo biblioteca estándar.

Derivado de [leftover](https://github.com/iampreetdave-max/leftover) (MIT). El original está en `leftover_original.py` y su licencia en `LICENSE.leftover`.

## Instalación
Los pasos están en el [README principal](../README.es.md#instalación). `instalar.sh` sin `--aplicar` muestra lo que haría; se puede repetir y no pisa tu configuración. Para actualizar el programa o `claude`, repítelo con `--aplicar` y reinicia el servicio.

| Qué | Dónde |
|---|---|
| Configuración y topes duros | `/etc/agentes/config.local.json` y `/etc/agentes/topes.json` |
| Datos, entregas y registro | `/var/lib/agentes/datos` |
| Programa y copia de `claude` | `/opt/agentes` |

Un cambio en `config.local.json` necesita `sudo systemctl restart agentes-vigilante`; uno en `topes.json`, no.

### Dar acceso a un repo
```sh
sudo python3 vigilante/instalacion/agregar_repo.py mi-proyecto --ruta /ruta/al/repo             # muestra
sudo python3 vigilante/instalacion/agregar_repo.py mi-proyecto --ruta /ruta/al/repo --aplicar   # lo hace
```
Monta solo su carpeta `.git`, de solo lectura, y guarda la configuración anterior a un lado. Después reinicia el servicio y activa el repo en Ajustes del panel con el mismo nombre. Con `--github dueño/repo` los agentes parten de GitHub y sus ramas regresan por el [integrador](../integrador/README.md).

Con `--relevos` ese repo también llega a tus [otras computadoras](../README.es.md#usar-varias-computadoras).

`revisar` corre fuera del servicio: marcará ese repo como FALTA aunque esté bien montado.

### Si algo falla
Mira `journalctl -u agentes-vigilante -n 30`.
- **«Connection refused»:** `servidor_url` no coincide con la IP y el puerto del panel.
- **«timed out»:** el servicio bloquea las redes privadas. Con `sudo systemctl edit agentes-vigilante` agrega, bajo `[Service]`, `IPAddressAllow=` con la `SUBRED` del panel, o con su IP si está en otro equipo. `instalar_panel.sh` ya lo hace.
- **«start-limit-hit»:** se reinició muchas veces en 10 minutos. `sudo systemctl reset-failed agentes-vigilante` y vuelve a iniciarlo.
- **Ubuntu 24.04 o posterior, bwrap FALTA:** AppArmor no deja que `bwrap` cree su aislamiento. Este permiso, [el que documenta Claude Code](https://code.claude.com/docs/en/sandbox-troubleshooting), lo abre solo para ese programa:
  ```sh
  sudo tee /etc/apparmor.d/bwrap > /dev/null <<'EOF'
  abi <abi/4.0>,
  include <tunables/global>

  profile bwrap /usr/bin/bwrap flags=(unconfined) {
    userns,
    include if exists <local/bwrap>
  }
  EOF
  sudo systemctl reload apparmor
  ```

## Uso sin instalar
Para desarrollo, desde esta carpeta:
```
cp config.ejemplo.json config.local.json     # y ajustar rutas
cp topes.ejemplo.json topes.json
python3 vigilante.py uso                     # no gasta tokens
python3 vigilante.py revisar                 # no gasta tokens
python3 vigilante.py correr
python3 -m unittest pruebas.test_vigilante   # usan un claude falso
python3 -m unittest pruebas.test_ataques     # intentos de romper las protecciones
```
Para detener todo: crear `STOP` en la carpeta de datos. Mientras exista, no arranca nada.

## Reglas
- **Lectura:** `/usage` y los eventos de cada tarea. Sin red, `/usage` repite el último dato guardado sin avisar; la hora verdadera se toma de `cachedUsageUtilization.fetchedAtMs` en `.claude.json`. Formato desconocido, lectura vieja o más de 3 puntos de diferencia: no arranca, y si hay una tarea, la pausa.
- **Topes:** gana lo más estricto entre `topes.json`, la corrida y la tarea. Sin excepción por reinicio cercano.
- **Pausa** (se puede retomar): tope de uso, lectura dudosa, `STOP`, `parar`, 3 latidos fallidos, 45 s sin un latido completo, otra corrida activa, poco disco o cierre del servicio. A las 6 pausas por uso o lectura, la tarea falla.
- **Falla:** error de Claude o interno, tiempo o turnos agotados, tarea no permitida, salida que no se puede registrar, o dos caídas del vigilante con la misma tarea. Dos seguidas bloquean la corrida.
- **Grave** (bloquea de inmediato): crédito extra, una clave de API que no toca, la sesión del plan cuando la tarea iba con créditos, o herramientas, permisos o MCP distintos de lo pedido.
- **Créditos de la API** (`creditos.py`, apagados de inicio): solo si el plan llegó a su tope, el equipo los permite en `topes.json`, hay llave y el panel los tiene encendidos. La cuenta está en `creditos.json`, en la carpeta de datos; si no se puede leer, no se gasta. Una tarea no cambia de fuente a la mitad: se pausa y sigue con otra sesión sobre los mismos archivos.
- **Estado en el panel:** `bloqueado` solo por dos fallas o algo grave. Un tope, una lectura dudosa o `STOP` dejan `libre` con motivo, y la corrida sigue.
- Una corrida bloqueada se libera deteniéndola y volviéndola a aprobar en el panel.
- **Paro:** SIGINT a claude, 60 s de espera y SIGKILL al grupo y a los hijos que se hayan salido de él.

- **Lo que acepta:** cada latido informa los modelos, las herramientas y los nombres de los repos permitidos aquí, para que el servidor rechace lo demás al crear la corrida. `Bash` no se ofrece si falta `socat`.

## Aislamiento
1. Usuario `agentes`, sin sudo ni Docker, y unidad systemd que oculta `/home`.
2. Cada tarea va en `bwrap`: solo ve el sistema de solo lectura, su carpeta de trabajo y la carpeta de Claude. No ve otros home, `/run`, los repos originales, los topes ni el token del vigilante.
3. Permisos `dontAsk` con lista cerrada. `--restricted` limita las herramientas de archivos a la carpeta de trabajo.
4. Si la tarea usa Bash, además el sandbox de Claude Code, que exige `socat`. Sin él, la tarea se rechaza.

### Red
La tarea no tiene red: solo un `lo` vacío. `puente.py` une dos puertos internos con dos sockets, y `red.py`, fuera del sandbox, decide:
- **Servidor:** solo la dirección de `servidor_url`. El agente alcanza también el panel y el resto de la API, pero sin sus claves.
- **Internet:** HTTPS hacia `dominios_claude`; con Bash, también `dominios_comandos`; con WebFetch, cualquier dirección pública.
- **Nunca:** puertos del equipo, red local, VPN ni metadatos de la nube (169.254.169.254), aunque un dominio apunte ahí.

Lo negado queda en `vigilante.log`. Es normal ver negada la telemetría de Claude Code. WebFetch permite sacar datos en la dirección de una página: conviene dejarlo apagado en tareas con código. Para usarlo, agrega `WebSearch` y `WebFetch` a `herramientas` en `config.local.json`.

Limitaciones: la API de Claude recibe todo lo que el agente lee, y el proceso de claude tiene en su carpeta la sesión de la cuenta. `/usage` y git corren fuera del sandbox de red. La unidad agrega `IPAddressDeny` como segunda capa.

### Repos
La copia trae solo el último commit, sin historial, otras ramas ni stash, y los enlaces simbólicos quedan como texto. Si el repo guarda archivos con nombre de clave (`.env`, `*.pem`, `*.key`…), la tarea se rechaza. Para aceptar uno que no lo sea: `"permitir": ["ruta/exacta.pem"]` en ese repo.

### Entregas anteriores
Las de tareas terminadas de la misma corrida, y las de rondas anteriores del mismo espacio, aparecen en `previas/<tarea>/`, solo para leer. La corrida se comprueba con el registro local; si una es de otra corrida o de otro espacio, la tarea se rechaza. Una tarea con WebSearch o WebFetch no recibe las que salieron de un repo.

## Relevos
Un relevo es este mismo vigilante con `"relevo": true`, su propio token y sin repos. Los equipos no se hablan entre sí; todo pasa por el panel, con la suma comprobada y tamaño limitado:
- **Repo:** el principal sube el último commit, sin historial ni configuración, y solo si no guarda claves. El relevo lo pide para la tarea que tiene en curso y git vuelve a comprobar el commit.
- **Entrega:** el relevo la sube al terminar. Otro equipo solo puede bajar las que su tarea en curso puede leer. El principal recoge las ramas y, si hay integrador, se las deja.
- **Se acepta** solo archivos normales dentro de su carpeta: ni enlaces, ni rutas hacia afuera, ni nombres de clave.

El panel guarda las entregas 14 días, hasta 3 GB en total. Si un equipo lleva un minuto sin señal, su corrida pasa a otro; lo que mande después de una tarea que ya no es suya se descarta.

Los dos instaladores se pueden repetir: actualizan el programa y conservan tu configuración.

### Si a un relevo le falta algo
Un relevo tiene su propia lista de `comandos`, sus programas y, si lo instalas, su [taller](../taller/README.md). El equipo principal informa los `comandos` de su configuración cuando comparte algún repo, y cada relevo los compara con lo que hay en él. Lo dice en tres lugares: `revisar` y el final del instalador, con renglones `AVISO`; el registro del vigilante; y *Ajustes > Computadoras*, como «Le falta: …».

Revisa que cada comando esté permitido, que su programa se pueda ejecutar dentro del aislamiento de una tarea, que `Bash` esté permitido y, si se pide el taller, que se pueda leer y que su navegador abra. En marcha lo repite cada media hora, menos el navegador, que se abre una vez al arrancar: si lo arreglas, reinicia el servicio.

- `AVISO` no es `FALTA`: el relevo queda instalado y sigue recibiendo tareas. No cambia el código de salida, los permisos ni el reparto. `NOTA` dice que algo todavía no se pudo revisar.
- Nada se instala ni se agrega solo. La lista que llega del panel es un dato: ningún comando se ejecuta, solo se busca su programa.
- Se arregla en `config.local.json` del relevo (en `ajustes/`, o en `/etc/agentes/` si usaste `sudo`) y repitiendo el instalador.
- Un programa debe estar instalado para todo el equipo. Lo que está en tu carpeta personal, como Node con `nvm`, no se ve desde una tarea.
- Si avisa de un comando que ningún repo usa, por ejemplo `npm test *`, que viene en la configuración de ejemplo, quítalo de `comandos` en el equipo principal.
- No revisa los paquetes de Python o de Node que use cada repo, ni un programa que venga dentro del propio repo.

**Sin sudo** (`instalar_relevo_usuario.sh`) el vigilante corre con tu usuario, pero dentro de una caja de `bwrap`: ahí no existen tu carpeta personal, tus discos, Docker ni `sudo`, y sus topes y su programa son de solo lectura. Cada tarea va además en su propia caja, igual que siempre. A cambio pierde la segunda capa de red (`IPAddressDeny`), que solo da el systemd del sistema; la primera, `red.py`, sigue cerrando tu red local. El `claude` que usa es una copia y su sesión es aparte.

```sh
R=~/.local/share/tlacuache-relevo/programa/relevo.sh    # o la carpeta que elegiste con --carpeta
$R uso; $R revisar                                      # comprobaciones, sin gastar tokens
systemctl --user stop tlacuache-relevo                  # detener; start para seguir
journalctl --user -u tlacuache-relevo -n 30             # qué está haciendo
```

## Datos
En `carpeta_datos`: `trabajo/`, `entregas/` (`entrega.bundle` y `cambios.patch`, o archivos), `registros/` (flujo completo), `historial.jsonl` (uso antes y después de cada tarea), `buzon.json` (eventos sin entregar) y `estado.json`. Con `max_paralelo` mayor que 1, cada carril de más guarda su buzón y su estado en `carriles/N/`; las otras carpetas son de todos.

Con `carpeta_salida`, el bundle de cada rama se copia también ahí para el integrador, y se borra a los 30 días.

**Limpieza:** cada hora, entre tareas, se borra de `trabajo/` y `registros/` lo cerrado hace más de `limpieza.dias` (14) y, si pasan de `trabajo_mb` o `registros_mb`, lo más viejo. No sigue enlaces ni toca tareas en pausa, `entregas/` ni nombres desconocidos. Una tarea en pausa de una corrida cancelada se queda: hay que borrarla a mano. Con menos de `disco_libre_min_mb` (2048) no arranca nada y lo que corre se pausa.

Para revisar una entrega de código, desde el repo original:
```
git fetch /ruta/entregas/12/entrega.bundle agente/12:revisar-12
```
