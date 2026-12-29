# Tlacuache: servidor

Panel, base de datos y MCP para que varios agentes trabajen con el uso que sobra de un plan de Claude.
Este contenedor **solo guarda y muestra**: no lanza procesos, no lee tu cuenta de Claude y no usa el socket de Docker.
Quien ejecuta las tareas es el *vigilante*, un servicio aparte en el equipo.

Versión 1: modo Manual, Aviso o Automático, espacios y un agente a la vez.

## Instalación a mano

El camino corto está en el [README principal](../README.es.md#instalación): `instalar_panel.sh` hace los pasos 2 a 6. Aquí van uno por uno,
desde esta carpeta. Necesitas Docker con Compose. La imagen se compila en ARM64 o x86.

1. Compila la imagen:

   ```sh
   docker build --target final -t tlacuache-servidor:local .
   ```

2. Crea la configuración:

   ```sh
   cp .env.ejemplo .env && chmod 600 .env
   docker run --rm -it tlacuache-servidor:local python -m app.preparar
   ```

   El segundo comando pide la contraseña del panel (mínimo 12 caracteres) e imprime tres líneas. Pégalas en `.env`, en lugar de
   las tres vacías.

3. Pon en `SUBRED` una red privada que no aparezca en `ip route`.
4. Decide desde dónde se abre. Vacío, solo desde el mismo equipo. Para entrar desde el celular usa la IP de tu red
   privada (por ejemplo la de tu VPN) en `IP_PUBLICA`. No uses `0.0.0.0`.
5. Enciende y revisa:

   ```sh
   docker compose up -d
   docker compose ps      # en medio minuto debe decir healthy
   ```

6. Conecta al vigilante, ya instalado: escribe `TOKEN_VIGILANTE` en `/etc/agentes/vigilante.token` y, en `servidor_url` de
   `/etc/agentes/config.local.json`, la IP y el puerto elegidos. Su servicio bloquea las redes privadas: permite tu `SUBRED`
   como dice [su README](../vigilante/README.md#si-algo-falla).

Para una segunda instalación en el mismo equipo cambia `IMAGEN`, `COMPOSE_PROJECT_NAME`, `PUERTO` y `SUBRED` en `.env`.

Si abres el panel con un nombre y no con la IP, agrégalo a `HOSTS_PERMITIDOS`. Si usas HTTPS, pon `COOKIE_SEGURA=1`.

## Uso

1. **¿Qué necesitas?** Escribe o dicta en Inicio. Te dice qué entendió, lo corriges y guarda la propuesta. Son reglas por
   palabras, no una IA, así que no gasta uso. Con «elige todo a mano» defines agentes, porcentajes, reserva y horario.
2. **Revisa y aprueba** desde el panel o desde el aviso. Nada arranca antes.
3. **Bandeja:** cada cosa que entregan los agentes es una tarjeta.
   - **Sí, háganlo**: su equipo lo recibe como instrucción en la siguiente ronda.
   - **Me sirve** o **No me sirve**: solo les enseña qué te gusta. **Ya no aplica** la quita sin calificar.
   - **Arréglalo**: crea y aprueba una corrida de Programador y Revisor en una rama aparte, con tus mismos topes. No se
     integra sola. Si el hallazgo es sobre una rama sin integrar, primero hay que integrarla.
   - **Aprobar para programar**: deja la publicación en una lista que se lee por MCP. Desde aquí no se publica nada.
4. **¿Te sirvió?** Sí, Más o menos o No, una vez por corrida. Puedes saltarla; si no contestas, se quita a los 3 días y no
   cuenta. Lo que más te sirve aparece primero. Todos empiezan en 3 de 5 y el promedio se mueve poco a poco.
5. **STOP** detiene todo sin preguntar. Quitarlo pide la contraseña y no reanuda lo detenido. En modo Automático, lo que estaba
   por aprobar sí empieza.

Para que un agente trabaje con código, agrega el repo en Ajustes con el mismo nombre que tiene en el vigilante. La ruta
solo existe allá.

El porcentaje reparte los tokens de la corrida. Un agente que ya gastó su parte no recibe otra tarea mientras otro tenga
pendientes; si solo quedan las suyas, continúa. La tarea que esté corriendo no se corta por eso y ninguna se cancela.

Una tarea puede esperar a otras de su corrida. Si no se indica, las del Revisor esperan a las de todos los demás. Si
una de las esperadas falla, la tarea sale con lo que haya; si ninguna terminó bien, se cancela sin gastar. El reparto
solo compara tareas que ya pueden salir, y no se aceptan tareas que se esperen entre sí.

### Uso y gráficas

**Uso** muestra cómo terminaría tu semana al ritmo que llevas, la ventana de 5 horas, quién gastó cada día y qué agente te
sirve más. El historial empieza con la primera lectura después de instalar y guarda 90 días. Claude da un solo porcentaje por
cuenta: lo que uses mientras trabaja un agente cae en la parte de los agentes.

### Repetir cada semana

Dentro de una corrida, «Repetir cada semana» elige días y hora. Ese día, si al ritmo de la semana te sobra uso, deja lista la
propuesta y te avisa. Solo en modo Automático empieza sola, y en modo Manual no propone nada. Si ese día no sobra, se salta.

Con «Que se comuniquen», cada tarea recibe los resultados y archivos de las que ya terminaron en su misma corrida.

### Modo Aviso

Se activa en Ajustes o por MCP, sin contraseña. Cuando te sobra uso, Inicio lo dice y propone hasta 3 corridas: primero
las que esperan tu aprobación y luego, para repetir, las que te sirvieron. **Nunca aprueba ni
inicia nada.**

Avisa solo si faltan 48 horas o menos para el reinicio semanal, quedan al menos 15 puntos antes de tu tope, la ventana de
5 horas permite empezar, no hay corrida activa ni en la fila, no hay STOP y la lectura del uso es reciente y confiable.
«Ahora no» oculta el aviso en ese navegador hasta el siguiente reinicio semanal.

### Modo Automático

Lo que se propone se aprueba solo y entra a la fila: lo que proponga Claude, lo que se repite cada semana y lo que pidas en el
panel. Se enciende en Ajustes con tu contraseña y pregunta si incluye lo que ya esperaba. El encabezado muestra que está
encendido y cada aprobación queda en la bitácora como «automática». Apagarlo es un toque: lo que no ha empezado vuelve a
esperar tu aprobación.

Necesita `automatico_permitido: true` en el archivo de topes del vigilante. Si una corrida se bloquea, no aprueba otra hasta que
la revises. Nunca confirma cambios que aflojan una protección, ni responde permisos de los agentes, ni enciende espacios.

### Espacios

En **Espacios** creas un equipo (quién coordina, quiénes trabajan y quién critica), con objetivo, contexto y límites por día.
Se crea apagado. **Encender** pide tu contraseña y es tu aprobación para todas sus rondas; Apagar corta la que esté en marcha.

- La página muestra qué hace o por qué espera, lo gastado hoy, el tablero, la conversación y lo entregado.
- Lo que le escribas es instrucción para la ronda siguiente.
- Cambiar algo más que el nombre, o las instrucciones de uno de sus agentes, lo apaga hasta que lo enciendas otra vez.
- Dos rondas sin nada nuevo: descansa hasta mañana. Dos fallas seguidas: espera a que lo revises.
- STOP apaga todos los espacios. Quitarlo no los enciende.
- Una corrida aprobada va antes que la ronda siguiente.
- **Qué pasa con cada cambio terminado:** solo si tiene repo. Con el [integrador](../integrador/README.md), cada rama abre un PR
  o se une al pasar las pruebas. En **Ramas** ves en qué quedó cada una.
- **Modelos:** marca cuáles puede elegir quien coordina. En cada encargo sugerirá el que convenga (por ejemplo, `fable` para
  probar a fondo o `haiku` para ordenar una lista) y dirá por qué en la conversación. Sin marcar, cada agente usa el suyo, que se
  cambia en Ajustes. Solo aparecen los que acepta el vigilante: agrégalos en `modelos` de su `config.local.json`. Fable tiene
  además su propio límite semanal.
- **Empezar ya** se salta el descanso entre rondas.

### Esperas, pausas y bloqueos

- **Fila:** puedes aprobar varias corridas. De fábrica trabaja una a la vez (`max_paralelo`) y las demás empiezan solas, en el orden en que las
  aprobaste. Si pausas una, sigue la próxima. STOP detiene también la fila.
- **Ventana de 5 horas:** desde 10 puntos antes del tope ya no se empieza otra tarea, para no cortarla a medias. Al
  reiniciarse la ventana, continúa sola.
- **Espera:** aunque la corrida esté aprobada, no se entregan tareas si hay STOP, el vigilante no da señal desde hace
  más de 40 s, la lectura del uso falló, es vieja o no es confiable, está encendido el uso extra, se llegó a la reserva
  o al tope de 5 horas, o es otra hora. El motivo se ve en la corrida.
- **Lo que el equipo no acepta:** una corrida que pida un modelo, una herramienta o un repo fuera de la configuración del
  vigilante se rechaza al crearla. Si el equipo cambia después de aprobarla, espera con el motivo.
- **Tarea en pausa:** si la corrida sigue activa, sale primero en cuanto se pueda y continúa su sesión.
- **Vigilante bloqueado:** la corrida pasa a «Falló» y conserva lo pendiente. Revisa el motivo y usa «Aprobar otra vez».

- **STOP y límites a media corrida:** si bajas un límite general, el vigilante lo recibe en el siguiente latido.

### MCP administrador

```sh
claude mcp add --scope user --transport http tlacuache http://IP:PUERTO/mcp/admin --header "Authorization: Bearer TOKEN_ADMIN"
```

Puede ver el estado y la bandeja, sacar de Nuevas las tarjetas que ya no aplican, proponer y repetir corridas, guardar tu respuesta, marcar publicaciones como programadas,
detener y configurar. Configurar lleva dos pasos:
`previsualizar` muestra el cambio y da un código que sirve una vez y caduca en 5 minutos; `aplicar` lo usa.

**No puede** aprobar corridas, usar «Arréglalo» ni quitar el STOP. Si un cambio afloja una protección (subir límites, bajar la reserva,
dar herramientas con más alcance, encender un agente apagado, permitir un repo o activar Automático), espera hasta que lo confirmes en el panel.
Puede preparar, editar y apagar un espacio, pero no encenderlo ni subirle límites.

El MCP del agente (`/mcp/agente`) no se configura a mano: el vigilante recibe un token distinto en cada entrega.

## Seguridad

- **Tokens separados** para vigilante, administrador y cada tarea. Ninguno abre lo de otro ni el panel.
- **El agente** solo ve su tarea y las notas de su corrida o de su espacio. Su token se guarda como hash y muere al cerrar la tarea.
- **Contraseña** con scrypt. Cinco intentos fallidos por IP, o 20 en total, bloquean 15 minutos.
- **Sesión** en cookie HttpOnly y SameSite=Strict, protección CSRF, y verificación de origen y de Host.
  Vence a los 7 días o tras 24 horas sin uso.
- **Contenedor** sin privilegios, de solo lectura salvo `/datos`, sin capacidades, con 400 MB y 0.75 CPU.
- **Los topes duros** viven en el archivo del vigilante. Aquí se ven, no se cambian.
- Con HTTP, la contraseña viaja sin cifrar dentro de tu red. Úsalo solo sobre una VPN o en el mismo equipo.
- Quien tenga acceso a Docker en el equipo puede leer los tokens del contenedor.

- El servidor no arranca si `IP_PUBLICA` es `0.0.0.0` o una IP de internet.
- Las cookies no distinguen puertos: otro servicio web en la misma IP puede recibir la de este panel. Publica ahí solo
  servicios en los que confíes.

Para cambiar la contraseña o los tokens, repite el paso 2 y ejecuta `docker compose up -d`. Cambiar la contraseña
cierra todas las sesiones abiertas.

## App y avisos en el celular

El panel se puede instalar como app desde el navegador y mandar avisos: cuando una corrida termina o se detiene, cuando
algo espera tu aprobación, a la hora que sea, cuando el vigilante deja de responder y, en modo Aviso o Automático, cuando te sobra uso. Se activan en
Ajustes, en cada dispositivo.

- **Necesitan HTTPS.** Es una regla de los navegadores, con la única excepción de `localhost`. El certificado puede ser
  de tu red privada: no hace falta publicar el panel en internet. Agrega el nombre a `HOSTS_PERMITIDOS` y pon
  `COOKIE_SEGURA=1`.
- En iPhone, primero agrega el panel a la pantalla de inicio y actívalos desde ahí.
- No requieren cuenta en ningún servicio. El aviso va cifrado y pasa por el servicio de push del navegador (Google,
  Apple, Mozilla o Microsoft), así que el servidor necesita salida a internet. Solo lleva qué pasó, el número de corrida y cantidades.
- `CONTACTO_AVISOS` es opcional: una dirección `https://` o `mailto:` que ve el servicio de push si hay un problema.
- **Aprobar o rechazar desde el aviso** funciona en Android y en computadora con la sesión abierta. Si venció, abre la app. En
  iPhone los avisos no llevan botones: tócalo para abrir la corrida.
- **Resumen de la mañana:** desde las 22:00 guarda lo que puede esperar y te lo cuenta en un solo aviso, a las 8:00 si no la
  cambias. Lo urgente sí llega de noche. Se apaga en Ajustes.
- Cerrar la sesión no apaga los avisos. Para eso usa «Quitar» en Ajustes.

## Datos y respaldo

Todo está en el volumen `datos`. Para respaldar sin apagar:

```sh
docker compose exec servidor python -c "import sqlite3; sqlite3.connect('/datos/agentes.db').execute(\"VACUUM INTO '/datos/respaldo.db'\")"
docker compose cp servidor:/datos/respaldo.db ./datos-respaldo.db
docker compose exec servidor rm /datos/respaldo.db
```

`docker compose down` conserva los datos. `docker compose down -v` los borra.

Los agentes y perfiles iniciales solo se cargan la primera vez. Se definen en `../agentes`; después de cambiarlos,
ejecuta `python3 generar_semilla.py` para actualizar `app/semilla.json`.

## Pruebas

```sh
docker build --target pruebas -t tlacuache-servidor:pruebas .
docker run --rm --network none --cpus 1 --memory 1g --read-only --tmpfs /tmp \
  -v "$PWD/../agentes:/agentes:ro" tlacuache-servidor:pruebas
```

Sin montar `agentes`, se omite la prueba que compara la semilla.
