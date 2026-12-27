# Vigilante

Lee el uso del plan de Claude, pide una tarea a la vez al servidor, la ejecuta aislada con `claude -p` y la corta al llegar a un tope. Python 3.8 o posterior, solo biblioteca estándar.

Derivado de [leftover](https://github.com/iampreetdave-max/leftover) (MIT). El original está en `leftover_original.py` y su licencia en `LICENSE.leftover`.

## Uso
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
- **Grave** (bloquea de inmediato): crédito extra, clave de API, o herramientas, permisos o MCP distintos de lo pedido.
- **Estado en el panel:** `bloqueado` solo por dos fallas o algo grave. Un tope, una lectura dudosa o `STOP` dejan `libre` con motivo, y la corrida sigue.
- Una corrida bloqueada se libera deteniéndola y volviéndola a aprobar en el panel.
- **Paro:** SIGINT a claude, 60 s de espera y SIGKILL al grupo y a los hijos que se hayan salido de él.

- **Lo que acepta:** cada latido informa los modelos y herramientas permitidos aquí, para que el servidor rechace lo demás al crear la corrida. `Bash` no se ofrece si falta `socat`.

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

Lo negado queda en `vigilante.log`. Es normal ver negada la telemetría de Claude Code. WebFetch permite sacar datos en la dirección de una página: conviene dejarlo apagado en tareas con código.

Limitaciones: la API de Claude recibe todo lo que el agente lee, y el proceso de claude tiene en su carpeta la sesión de la cuenta. `/usage` y git corren fuera del sandbox de red. La unidad agrega `IPAddressDeny` como segunda capa.

### Repos
La copia trae solo el último commit, sin historial, otras ramas ni stash, y los enlaces simbólicos quedan como texto. Si el repo guarda archivos con nombre de clave (`.env`, `*.pem`, `*.key`…), la tarea se rechaza. Para aceptar uno que no lo sea: `"permitir": ["ruta/exacta.pem"]` en ese repo.

### Entregas anteriores
Las de tareas terminadas de la misma corrida aparecen en `previas/<tarea>/`, solo para leer. La corrida se comprueba con el registro local; si una es de otra corrida, la tarea se rechaza.

## Datos
En `carpeta_datos`: `trabajo/`, `entregas/` (`entrega.bundle` y `cambios.patch`, o archivos), `registros/` (flujo completo), `historial.jsonl` (uso antes y después de cada tarea), `buzon.json` (eventos sin entregar) y `estado.json`.

**Limpieza:** cada hora, entre tareas, se borra de `trabajo/` y `registros/` lo cerrado hace más de `limpieza.dias` (14) y, si pasan de `trabajo_mb` o `registros_mb`, lo más viejo. No sigue enlaces ni toca tareas en pausa, `entregas/` ni nombres desconocidos. Una tarea en pausa de una corrida cancelada se queda: hay que borrarla a mano. Con menos de `disco_libre_min_mb` (2048) no arranca nada y lo que corre se pausa.

Para revisar una entrega de código, desde el repo original:
```
git fetch /ruta/entregas/12/entrega.bundle agente/12:revisar-12
```

## Instalación (sin activar)
`sudo instalacion/instalar.sh --claude RUTA` muestra lo que haría; con `--aplicar` lo hace. Se puede repetir.

Inicio de sesión del usuario nuevo, después de instalar:
```
sudo -u agentes env HOME=/var/lib/agentes CLAUDE_CONFIG_DIR=/var/lib/agentes/claude /opt/agentes/bin/claude auth login
```

## Por comprobar con el usuario real
- [ ] `revisar` como `agentes`: todo en OK. Hacerlo también dentro del servicio, porque la unidad agrega límites que podrían impedir que arranque `bwrap`.
- [ ] Que git acepte clonar un repo de otro dueño montado de solo lectura.
- [ ] Una tarea real completa por el proxy. Ya se probó sin tokens: `/usage` y la conexión MCP con claude 2.1.358.
- [ ] Que `IPAddressDeny` se aplique en este equipo (`systemctl show -p IPAddressDeny agentes-vigilante`).
- [ ] Una tarea real que intente leer un `.env`, usar Docker y hacer push: las tres deben fallar.
- [ ] Bash con `socat` instalado: sandbox de Claude Code dentro de `bwrap` y límite de dominios.
- [ ] SIGINT a una tarea real: que cierre en menos de 60 s y que `--resume` la retome.
- [ ] Que cada tarea real siga mandando `rate_limit_event` con `isUsingOverage`.
- [ ] Qué dice `/usage` cuando no hay una ventana de 5 horas abierta. Se acepta `Current session: 0% used`; cualquier otro texto impide arrancar.
- [ ] Al actualizar Claude Code: repetir `uso`, `revisar` y una tarea corta.
