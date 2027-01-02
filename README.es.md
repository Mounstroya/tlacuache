<p align="center">
  <img src="docs/portada.png" alt="Tlacuache: agentes que aprovechan lo que sobra de tu plan de Claude" width="100%">
</p>

<p align="center"><a href="README.md">English</a> · <b>Español</b></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licencia-MIT-1f4e5f" alt="Licencia MIT"></a>
  <img src="https://img.shields.io/badge/versi%C3%B3n-0.1-1f4e5f" alt="Versión 0.1">
  <img src="https://img.shields.io/badge/Python-3.8%2B-1f4e5f" alt="Python 3.8 o posterior">
  <img src="https://img.shields.io/badge/Linux-systemd-1f4e5f" alt="Linux con systemd">
  <a href="https://www.buymeacoffee.com/mounstroya"><img src="https://img.shields.io/badge/Buy%20Me%20A%20Coffee-FFDD00?logo=buy-me-a-coffee&logoColor=black" alt="Buy Me A Coffee"></a>
</p>

<p align="center">
  <a href="#cómo-funciona">Cómo funciona</a> ·
  <a href="#protecciones-y-sus-límites">Protecciones</a> ·
  <a href="#instalación">Instalación</a> ·
  <a href="#primer-uso">Primer uso</a>
</p>

Tlacuache pone a trabajar la parte de tu suscripción de Claude Code que no ibas a usar. Tú pones el objetivo y la reserva, apruebas la corrida y revisas los borradores.

<p align="center">
  <img src="docs/panel.png" alt="Panel de Tlacuache con una ronda en marcha y el uso del plan" width="85%">
</p>

## Para quién es
Para quien trabaja por su cuenta, paga un plan de Claude y no siempre lo aprovecha. Los agentes incluidos dan prioridad a vender; después, a mejorar tus sistemas.

![Los seis agentes incluidos](docs/agentes.png)

| Agente | Entrega |
|---|---|
| Vendedor | Borradores de publicaciones, mensajes y propuestas |
| Marketing | Calendario de la semana con el texto de cada publicación; no publica |
| Videos | Guion, voz escrita y lista de material; no renderiza |
| Programador | Un cambio pequeño y sus pruebas, en una rama |
| Revisor | Errores con su ubicación y gravedad; no edita |
| Producto | Plan de una página con recomendación |

Se agrupan en cinco perfiles: Ventas, Marketing, Videos, Código y Mixto. Hay además un equipo de Consultoría para los espacios. Puedes cambiarlos: [agentes/README.md](agentes/README.md).

## Cómo funciona
![Propones, apruebas, trabajan y revisas](docs/como-funciona.png)

1. Propones una corrida: objetivo, agentes, porcentajes, reserva, horario y comunicación.
2. La apruebas en el panel. Si quieres, un [espacio](#espacios-un-equipo-que-sigue-solo) o el [modo Automático](#modo-automático) siguen sin preguntarte cada vez.
3. El vigilante lee tu uso. Si hay margen, pide una tarea y la ejecuta.
4. Al llegar a un tope, detiene la tarea y guarda la sesión.
5. Revisas cada resultado en una tarjeta y decides con un toque. Nada se publica solo, y el código queda en ramas salvo que conectes [GitHub](#github-ramas-que-se-juntan-solas).

## Espacios: un equipo que sigue solo
Un espacio reúne a varios agentes con opiniones distintas para un mismo objetivo. En cada ronda, quien coordina decide y reparte, los demás trabajan y se escriben, y un crítico contesta como comprador difícil. En la siguiente leen qué usaste y qué descartaste.

- **Lo enciendes una vez**, en el panel y con tu contraseña. No pide permiso en cada ronda. Si cambia el objetivo, un límite o un agente, se apaga hasta que lo revises.
- **Sigue tus topes.** Si se llena la ventana de 5 horas, espera y continúa. También tiene un máximo de rondas y tareas por día.
- **Descansa** hasta el día siguiente si dos rondas no dejan nada nuevo, y te avisa una vez.
- **Le escribes** cuando quieras y lo toma en cuenta en la ronda siguiente.
- **No publica ni contacta a nadie.** Todo llega a tu bandeja.
- **Empezar ya** se salta el descanso entre rondas, sin pasar de tus topes.

Requiere `"automatico_permitido": true` en `/etc/agentes/topes.json`. El equipo de Consultoría además navega: agrega `"WebSearch"` y `"WebFetch"` a `herramientas` en `/etc/agentes/config.local.json` y ejecuta `sudo systemctl restart agentes-vigilante`. Hay tres para llenar en [agentes/espacios](agentes/espacios): conseguir clientes, desarrollar un sistema y buscar ideas.

### Tus respuestas
| Botón | Qué pasa |
|---|---|
| **Sí, háganlo** | El equipo lo recibe como instrucción en su siguiente ronda. |
| **Arréglalo** | Un Programador lo corrige en una rama aparte y un Revisor lo revisa. |
| **Me sirve** / **No me sirve** | Solo les enseña qué te gusta. |
| **Ya no aplica** | La quita sin calificar a nadie. |

Si un agente corrige algo que ya te había entregado, la tarjeta vieja se quita sola.

## GitHub: ramas que se juntan solas
Un equipo de desarrollo puede abrir un PR por cada cambio y, si quieres, unirlo cuando pasan las pruebas. Lo hace el **integrador**, un programa aparte y opcional: los agentes nunca ven tu clave de GitHub. Se elige por espacio y viene apagado. Cómo instalarlo: [integrador/README.md](integrador/README.md).

Para que los agentes corran pruebas y vean sus pantallas en un navegador, instala el [taller](taller/README.md).

## Varios a la vez
De fábrica va una tarea a la vez. Con `"max_paralelo": 3` en `/etc/agentes/topes.json` trabajan hasta tres espacios o corridas al mismo tiempo; dentro de cada uno siguen en orden. El cambio se toma sin reiniciar. Todos comparten tu plan y tus topes: gastan más rápido, no más. Calcula cerca de 1 GB de memoria por tarea y ajusta `MemoryMax` en `systemctl edit agentes-vigilante`.

## Usar varias computadoras
Las que tengas en casa pueden trabajar para el mismo panel. Cada una toma corridas o rondas completas, como si fuera otro par de manos, y si se apaga, otra sigue con lo que llevaba. A cada una se le llama **relevo**.

1. **Pon las computadoras en la misma VPN** que el panel, por ejemplo Tailscale. El panel debe abrir en el navegador de la nueva.
2. **Abre el panel con esa dirección** y entra en Ajustes > Computadoras > *Agregar una computadora*. Te da un código que se ve una sola vez.
3. **Descarga Tlacuache en la nueva** y ejecuta el instalador. Te pide el código y que inicies sesión en Claude.
   ```sh
   vigilante/instalacion/instalar_relevo_usuario.sh
   ```
   Sirve para tu laptop o tu computadora de siempre: no pide `sudo` y trabaja mientras tu sesión está abierta. Para un equipo dedicado que siempre está encendido, `sudo vigilante/instalacion/instalar_relevo.sh`, que además usa un usuario aparte y arranca con el equipo. Para Windows, ve [En Windows](#en-windows-en-prueba).
4. En unos segundos aparece como «Conectada».

Lo que conviene saber:
- **Cada computadora usa la cuenta de Claude con la que inicies sesión ahí**, y esa sesión no sale de ella. Si pones la misma en todas, comparten el mismo límite: avanzan más rápido, no gastan menos. Usa solo cuentas tuyas.
- **Cada una respeta su reserva.** Sus topes están en su propio `topes.json`: en `~/.local/share/tlacuache-relevo/ajustes/`, o en `/etc/agentes/` si usaste `sudo`.
- **Los espacios** solo los ayuda una computadora donde contestaste que sí puede trabajar sola.
- **Los repos** se quedan en el equipo principal hasta que tú compartas cada uno: `"relevos": true` en su configuración, o `--relevos` al [agregarlo](vigilante/README.md#dar-acceso-a-un-repo). Viaja solo el último commit, nunca uno que guarde claves, y las ramas regresan al equipo principal.
- **Si duerme o se cierra**, no pasa nada: en un minuto otra sigue lo que llevaba.
- **Para quitar una**, usa el botón Quitar del panel. Deja de recibir trabajo en ese momento. Para borrarla también de esa computadora: `vigilante/instalacion/instalar_relevo_usuario.sh --quitar`.

## En Windows (en prueba)
**Todavía no está probado en computadoras de casa.** Está hecho para Windows 10 (versión 2004 o posterior) y 11. Los agentes trabajan en un Linux pequeño dentro de Windows, con el mismo aislamiento: no ven tus discos ni tus programas, y si ya usas Ubuntu en Windows, ese no se toca. El panel vive en otra computadora; esta es un relevo.

1. En GitHub, *Code > Download ZIP*, y extrae el archivo completo.
2. Abre `windows\Instalar.cmd` con doble clic. Si Windows avisa que es de un editor desconocido, elige *Más información > Ejecutar de todas formas*.
3. Si pide reiniciar, reinicia y ábrelo otra vez.
4. Pega el código del panel y, cuando muestre una dirección para iniciar sesión en Claude, ábrela en tu navegador.

Arranca cuando entras a Windows. Mientras la computadora duerme no trabaja, y otra sigue lo suyo; para que no se duerma, en *Configuración > Sistema > Energía* pon *Suspender: Nunca* con corriente. Para quitarlo todo: `windows\Desinstalar.cmd`.

| Si pasa esto | Haz esto |
|---|---|
| «La virtualización no está encendida» | Actívala en la BIOS. Suele llamarse *Intel VT-x* o *SVM* |
| No llega al panel, pero en el navegador sí abre | En `%UserProfile%\.wslconfig` pon `networkingMode=mirrored` bajo `[wsl2]`, ejecuta `wsl --shutdown` y repite el instalador |
| Quieres ver qué hace | `wsl -d Tlacuache -- journalctl -u agentes-vigilante -n 30` |

## A fondo: cuando ya no vas a usar Claude
El botón **Ya no voy a usar Claude**, en Inicio, pone a los espacios encendidos a gastar lo que te sobra: sin tu reserva, sin descansos y sin máximo de rondas por día. Tú dices por cuánto tiempo y se apaga solo al reiniciarse la semana. Pide tu contraseña. Si se llena la ventana de 5 horas, esperan y siguen.

Hasta dónde llega lo pone `/etc/agentes/topes.json`. Sin esta parte, el botón no aparece:
```json
"a_fondo": {"reserva_semanal": 3, "tope_cinco_horas": 97}
```
Los topes por tarea, el STOP y la prohibición de uso extra de pago siguen igual, y un equipo que no encuentra nada útil descansa.

## Créditos de la API: seguir cuando el plan llega a su tope
Opcional y **apagado de inicio, porque gasta dinero**. Si tienes créditos en la [consola de Anthropic](https://platform.claude.com), los agentes pueden usarlos cuando tu plan llega a la reserva semanal o al tope de 5 horas. Primero siempre va el plan. Hacen falta tres cosas en cada computadora donde quieras usarlos:

1. Tus topes en dólares, en `/etc/agentes/topes.json`:
   ```json
   "creditos": {"usd_tarea": 1, "usd_dia": 5, "usd_total": 50}
   ```
2. Una llave de la API. Pégala en el panel, en **Ajustes → Créditos de la API**; pide tu contraseña. Se guarda solo en esa computadora.
3. El botón **Usar mis créditos**, en Inicio, Uso o Ajustes. Pide tu contraseña.

Si prefieres no pegarla en el panel, guárdala en un archivo que solo lea el vigilante y pon su ruta en `archivo_llave_api`, en `/etc/agentes/config.local.json`. La que pegues en el panel va primero.

- Antes de cada tarea se aparta su tope completo y al terminar se anota lo que costó. Si no se sabe, cuenta el tope. Si no cabe una tarea completa en el día o en el total, no empieza.
- Claude Code revisa el tope entre una respuesta y otra: una tarea puede pasarse un poco. Pon también un límite de gasto en la consola.
- Los topes son de cada computadora: con dos, puede gastarse el doble.
- El panel solo pasa la llave a su computadora: la tiene en memoria unos segundos, no la guarda y después muestra únicamente sus últimos 4 caracteres. No va a los registros ni a los comandos del agente. Usa el panel por tu VPN o con HTTPS. Una lectura dudosa del plan, el STOP y los demás topes detienen igual.

## Modo Automático
Con él, las corridas que se proponen empiezan solas, con tus mismos topes. Se enciende en Ajustes con tu contraseña, también requiere `automatico_permitido` y se apaga con un toque. Aflojar un límite, los permisos que pida un agente y encender un espacio se siguen preguntando.

## Protecciones y sus límites
![Reserva, STOP, aislamiento y aprobación](docs/protecciones.png)

| Protección | Límite |
|---|---|
| Reserva semanal de 30% y tope de 80% en 5 horas, de inicio | La lectura llega cada cierto tiempo: puede pasarse un poco antes de cortar |
| Si la lectura falla, es vieja o cambia de formato, no arranca | Depende de `/usage` y de eventos de Claude Code que pueden cambiar en una actualización |
| Se detiene si detecta crédito extra, o una clave de API que tú no pusiste | Lo detecta cuando Claude Code lo informa. Apaga también el uso extra en tu cuenta |
| Topes duros en un archivo del equipo, fuera del panel | Quien tenga root en el equipo puede cambiarlos |
| Usuario sin sudo ni Docker, y cada tarea dentro de `bwrap` | La red no está cortada: Claude la necesita para la API y el MCP. El agente puede leer lo que haya en su copia del repo |
| Copia del repo sin remoto; entrega en una rama | La copia incluye el historial: si ahí hay claves, el agente podría verlas |
| Quien navega en internet no recibe repos ni lo que salió de ellos, y no llega a tu red | WebFetch puede sacar datos en la dirección de una página: no pongas claves ni datos de clientes en el contexto |
| Lista cerrada de herramientas; aprobar, o encender un espacio o el modo Automático, solo se puede en el panel | «No inventar» y «no enviar» también son instrucciones: siempre revisa el resultado |
| STOP desde el panel, la skill o un archivo | La tarea puede tardar unos 60 segundos en cerrar |

Los porcentajes por agente son **aproximados**. Claude da un solo porcentaje por cuenta, donde también cuenta tu propio uso. Deciden si un agente recibe otra tarea; no cortan la que está en curso.

## Tu cuenta y los términos
- Cada persona usa **su propia cuenta, en su propio equipo**, e inicia sesión en Claude Code oficial. Tlacuache no pide, guarda ni comparte credenciales. No lo uses para dar servicio a otras personas con tu suscripción.
- Lo que hacen los agentes gasta los límites de tu plan.
- Anthropic indica que los límites de los planes suponen un uso individual y ordinario. No conocemos una confirmación de que este uso automático esté permitido. **Revisa los términos vigentes antes de usarlo**: [página legal de Claude Code](https://code.claude.com/docs/en/legal-and-compliance), [términos para consumidores](https://www.anthropic.com/legal/consumer-terms) y [política de uso](https://www.anthropic.com/legal/aup). Si tienes duda, pregunta a Anthropic.
- Es un proyecto independiente, sin relación con Anthropic.

## Requisitos
- Linux con systemd y un usuario con `sudo`. Windows está [en prueba](#en-windows-en-prueba) y solo para sumar computadoras, no para el panel.
- Docker con Compose, y que tu usuario pueda usarlo.
- Claude Code instalado y una suscripción que lo incluya.
- Python 3.8 o posterior y estos programas. En Debian y Ubuntu:
  ```sh
  sudo apt install git python3 bubblewrap socat
  ```
  `socat` solo lo usan los agentes con terminal, como Programador.

## Instalación
Panel y vigilante en el mismo equipo. Ejecuta todo desde la carpeta del proyecto.

1. **Descarga y compila el panel.**
   ```sh
   git clone https://github.com/Mounstroya/tlacuache.git && cd tlacuache
   docker build --target final -t tlacuache-servidor:local servidor
   ```
2. **Instala el vigilante.** Sin `--aplicar` solo muestra lo que haría. Crea el usuario `agentes`; todavía no arranca nada.
   ```sh
   sudo vigilante/instalacion/instalar.sh --claude "$(command -v claude)" --aplicar
   ```
3. **Enciende el panel.** Te pide una contraseña nueva, crea los tokens, elige una red libre para Docker y conecta al vigilante. Solo se abre desde este equipo; para entrar también desde el celular, agrega la IP de tu VPN: `./instalar_panel.sh IP`. No lo expongas a internet.
   ```sh
   ./instalar_panel.sh
   ```
4. **Inicia sesión en Claude** con el usuario `agentes`.
   ```sh
   sudo -u agentes env HOME=/var/lib/agentes CLAUDE_CONFIG_DIR=/var/lib/agentes/claude /opt/agentes/bin/claude auth login
   ```
5. **Comprueba y activa.** `uso` debe decir `"confiable": true`. No sigas si `revisar` marca algo como FALTA; la única excepción es `socat`, si no vas a usar terminal.
   ```sh
   cd /
   sudo -u agentes python3 -I /opt/agentes/vigilante/lanzar.py uso --config /etc/agentes/config.local.json
   sudo -u agentes python3 -I /opt/agentes/vigilante/lanzar.py revisar --config /etc/agentes/config.local.json
   sudo systemctl enable --now agentes-vigilante
   cd -
   ```
   Abre la dirección que te dio el paso 3. En unos segundos debe decir «Vigilante conectado».
6. **Conecta Claude Code** para usar `/tlacuache`. `TOKEN_ADMIN` está en `servidor/.env`: permite proponer y detener corridas, así que cuídalo como una contraseña.
   ```sh
   claude mcp add --scope user --transport http tlacuache http://127.0.0.1:8710/mcp/admin --header "Authorization: Bearer TOKEN_ADMIN"
   mkdir -p ~/.claude/skills && cp -r comando/tlacuache ~/.claude/skills/
   ```

Los agentes, perfiles y el equipo de Consultoría ya vienen cargados. Para dar acceso a un repo, ajustar la configuración o resolver una falla, ve [vigilante/README.md](vigilante/README.md). Para instalar el panel a mano, usarlo como app en el celular o respaldar, [servidor/README.md](servidor/README.md).

## Primer uso
1. Abre Claude Code de nuevo y escribe `/tlacuache estado`. El vigilante debe aparecer conectado y la lectura del uso, vigente.
2. Escribe `/tlacuache encender` y elige solo **Vendedor** al 100%, sin repo.
3. Usa de encargo el de [01_tres_publicaciones.json](agentes/tareas_ejemplo/01_tres_publicaciones.json), que trata de un producto ficticio.
4. Revisa la propuesta y apruébala en el panel. Quédate presente en tus primeras corridas; el modo Automático viene apagado.
5. Compara la entrega con la lista `comprobar` de ese archivo y contesta si te sirvió.
6. Prueba `/tlacuache apagar` y confirma que se detiene. Para volver a encender, quita el STOP en el panel.

## Detener y desinstalar
- **Parar a los agentes:** STOP en el panel o `/tlacuache apagar`.
- **Apagar todo sin borrar:** `sudo systemctl disable --now agentes-vigilante` y, en `servidor/`, `docker compose down`.
- **Desinstalar.** Borra también corridas, entregas y la sesión de Claude del usuario `agentes`; guarda antes lo que quieras de `/var/lib/agentes/datos/entregas`.
  ```sh
  sudo systemctl disable --now agentes-vigilante
  sudo systemctl disable --now agentes-integrador 2>/dev/null; sudo userdel agentes-integrador 2>/dev/null
  sudo rm -rf /etc/systemd/system/agentes-integrador.service /opt/agentes/integrador /etc/agentes-integrador /var/lib/agentes-integrador /var/lib/agentes-salida
  sudo rm -rf /etc/systemd/system/agentes-vigilante.service /etc/systemd/system/agentes-vigilante.service.d
  sudo systemctl daemon-reload
  sudo userdel agentes
  sudo rm -rf /opt/agentes /etc/agentes /var/lib/agentes /srv/agentes
  (cd servidor && docker compose down -v && rm .env)
  docker image rm tlacuache-servidor:local
  claude mcp remove --scope user tlacuache; rm -r ~/.claude/skills/tlacuache
  ```

## Pruebas
```sh
python3 agentes/pruebas/test_definiciones.py
(cd vigilante && python3 -m unittest pruebas.test_vigilante)
python3 -m unittest discover -s integrador/pruebas
```
Las del servidor corren en un contenedor: ver su README. Las que unen todo están en [pruebas_integracion](pruebas_integracion/README.md). Ninguna gasta tokens.

## Apoya el proyecto
Si Tlacuache te ahorró tiempo, puedes invitarme un café:

[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-mounstroya-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://www.buymeacoffee.com/mounstroya)

## Crédito y licencia
El vigilante deriva de [leftover](https://github.com/iampreetdave-max/leftover), de Preet Dave, con licencia MIT. El aviso original está en [vigilante/LICENSE.leftover](vigilante/LICENSE.leftover) y debe conservarse en las copias.

Tlacuache se distribuye con licencia MIT; ver [LICENSE](LICENSE).
