# Tlacuache

Agentes que trabajan con la parte de tu suscripción de Claude Code que no ibas a usar. Tú pones el objetivo y la reserva, apruebas la corrida y revisas los borradores.

> **Estado: en construcción.** Las piezas existen, pero falta comprobar el recorrido completo con una cuenta y tareas reales. No lo dejes trabajando sin supervisión. Lee [Lo que falta comprobar](#lo-que-falta-comprobar).

## Para quién es
Para quien trabaja por su cuenta, paga un plan de Claude y no siempre lo aprovecha. Los agentes incluidos dan prioridad a vender; después, a mejorar tus sistemas.

| Agente | Entrega |
|---|---|
| Vendedor | Borradores de publicaciones, mensajes y propuestas |
| Videos | Guion, voz escrita y lista de material; no renderiza |
| Programador | Un cambio pequeño y sus pruebas, en una rama |
| Revisor | Errores con su ubicación y gravedad; no edita |
| Producto | Plan de una página con recomendación |

Se agrupan en cuatro perfiles: Ventas, Videos, Código y Mixto. Puedes cambiarlos: [agentes/README.md](agentes/README.md).

## Cómo funciona
```
  Tú ──── panel web (contraseña) ───┐
  │                                 ▼
  └── Claude Code ── /tlacuache ─► SERVIDOR (contenedor)
                    MCP admin      guarda, muestra y recibe aprobaciones
                                    ▲            ▲
                  latido, tareas,   │            │ MCP del agente:
                  resultados        │            │ ver tarea, notas, entregar
                                    │            │
                              VIGILANTE ──► claude -p (una tarea a la vez,
                              (servicio)     en una carpeta aislada)
                                    │
                                    ▼
                              entregas/ ──► tú revisas y decides
```
1. Propones una corrida: objetivo, agentes, porcentajes, reserva, horario y comunicación.
2. La apruebas en el panel.
3. El vigilante lee tu uso. Si hay margen, pide una tarea y la ejecuta.
4. Al llegar a un tope, detiene la tarea y guarda la sesión.
5. Revisas las entregas y las calificas. Nada se publica ni se integra solo.

## Protecciones y sus límites
| Protección | Límite |
|---|---|
| Reserva semanal de 30% y tope de 80% en 5 horas, de inicio | La lectura llega cada cierto tiempo: puede pasarse un poco antes de cortar |
| Si la lectura falla, es vieja o cambia de formato, no arranca | Depende de `/usage` y de eventos de Claude Code que pueden cambiar en una actualización |
| Se detiene si detecta crédito extra o una clave de API | Lo detecta cuando Claude Code lo informa. Apaga también el uso extra en tu cuenta |
| Topes duros en un archivo del equipo, fuera del panel | Quien tenga root en el equipo puede cambiarlos |
| Usuario sin sudo ni Docker, y cada tarea dentro de `bwrap` | La red no está cortada: Claude la necesita para la API y el MCP. El agente puede leer lo que haya en su copia del repo |
| Copia del repo sin remoto; entrega en una rama | La copia incluye el historial: si ahí hay claves, el agente podría verlas |
| Lista cerrada de herramientas; aprobar pide contraseña | «No inventar» y «no enviar» también son instrucciones: siempre revisa el resultado |
| STOP desde el panel, la skill o un archivo | La tarea puede tardar unos 60 segundos en cerrar |

Los porcentajes por agente son **aproximados**. Claude da un solo porcentaje por cuenta, donde también cuenta tu propio uso. Deciden si un agente recibe otra tarea; no cortan la que está en curso.

## Tu cuenta y los términos
- Cada persona usa **su propia cuenta, en su propio equipo**, e inicia sesión en Claude Code oficial. Tlacuache no pide, guarda ni comparte credenciales. No lo uses para dar servicio a otras personas con tu suscripción.
- Lo que hacen los agentes gasta los límites de tu plan.
- Anthropic indica que los límites de los planes suponen un uso individual y ordinario. No conocemos una confirmación de que este uso automático esté permitido. **Revisa los términos vigentes antes de usarlo**: [página legal de Claude Code](https://code.claude.com/docs/en/legal-and-compliance), [términos para consumidores](https://www.anthropic.com/legal/consumer-terms) y [política de uso](https://www.anthropic.com/legal/aup). Si tienes duda, pregunta a Anthropic.
- Es un proyecto independiente, sin relación con Anthropic.

## Requisitos
- Linux con systemd, root para instalar, Python 3.8 o posterior, `git` y `bwrap`.
- `socat` para los agentes que usan terminal, como Programador.
- Docker con Compose para el servidor.
- Claude Code y una suscripción que lo incluya.

## Instalación
1. **Servidor.** Sigue [servidor/README.md](servidor/README.md): compila, crea la contraseña y los tokens, y enciéndelo. No lo expongas a internet; usa el mismo equipo o tu VPN.
2. **Vigilante.** Sigue [vigilante/README.md](vigilante/README.md). El instalador muestra lo que haría y solo aplica con `--aplicar`:
   ```sh
   sudo vigilante/instalacion/instalar.sh --claude "$(command -v claude)"
   ```
   Guarda el token del vigilante, revisa `config.local.json` e inicia sesión en Claude con el usuario `agentes`.
3. **Comprueba antes de activar el servicio.** Ejecuta `uso` y `revisar` como indica el README del vigilante. No sigas si `revisar` marca algo como FALTA. Si no vas a usar terminal, la única excepción es `socat`.
4. **Conecta la skill.** Agrega el MCP administrador con el nombre `tlacuache` (el comando está en el README del servidor) y copia la skill:
   ```sh
   mkdir -p ~/.claude/skills
   cp -r comando/tlacuache ~/.claude/skills/
   ```
   El token de administrador permite proponer y detener corridas: guárdalo como una contraseña y no lo subas a un repo.
5. **Opcional:** carga los agentes detallados con [agentes/README.md](agentes/README.md). El servidor ya trae una versión breve.

## Primer uso
1. En Claude Code escribe `/tlacuache estado`. El vigilante debe aparecer conectado y la lectura del uso, vigente.
2. Escribe `/tlacuache encender` y elige solo **Vendedor** al 100%, sin repo.
3. Usa de encargo el de [01_tres_publicaciones.json](agentes/tareas_ejemplo/01_tres_publicaciones.json), que trata de un producto ficticio.
4. Revisa la propuesta y apruébala en el panel. Quédate presente.
5. Compara la entrega con la lista `comprobar` de ese archivo y califícala.
6. Prueba `/tlacuache apagar` y confirma que se detiene. Para volver a encender, quita el STOP en el panel.

## Lo que falta comprobar
- Una tarea real de principio a fin entre servidor, vigilante y Claude.
- Aislamiento con el usuario definitivo: que fallen la lectura de un `.env`, Docker y `git push`.
- Agentes con terminal dentro de los dos aislamientos, con `socat`.
- Detener una tarea real en menos de 60 segundos y retomarla.
- La lista completa del vigilante está en [su README](vigilante/README.md#por-comprobar-con-el-usuario-real).

Pendientes conocidos al unir las piezas (27 de diciembre de 2026):
- Al llegar a la reserva o al tope de 5 horas, el servidor puede marcar la corrida como fallida en vez de dejarla en espera. Hay que aprobarla otra vez. La corrección está en curso.
- El Revisor no ve la rama del Programador ni los archivos de otros agentes; solo el principio de su entrega.

Detalles en [agentes/PENDIENTES_INTEGRACION.md](agentes/PENDIENTES_INTEGRACION.md). El modo Automático viene apagado y así debe seguir por ahora.

## Pruebas
```sh
python3 agentes/pruebas/test_definiciones.py
cd vigilante && python3 -m unittest pruebas.test_vigilante
```
Las del servidor corren en un contenedor: ver su README. Ninguna gasta tokens.

## Crédito y licencia
El vigilante deriva de [leftover](https://github.com/iampreetdave-max/leftover), de Preet Dave, con licencia MIT. El aviso original está en [vigilante/LICENSE.leftover](vigilante/LICENSE.leftover) y debe conservarse en las copias.

Tlacuache se distribuye con licencia MIT; ver [LICENSE](LICENSE).
