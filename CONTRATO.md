# Contrato entre el vigilante (host) y el servidor (contenedor)

- El servidor guarda y muestra. No lanza procesos ni recibe credenciales de Claude o el socket de Docker.
- El vigilante es el único que lee el uso y ejecuta `claude -p`. Siempre llama él al servidor.
- Textos y nombres en español. Horas en epoch UTC (segundos); el panel las muestra en hora de CDMX (configurable).

## API para el vigilante: `Authorization: Bearer <TOKEN_VIGILANTE>`
- `POST /api/vigilante/latido` cada 10 s: `{uso, corrida_id, tarea_id, estado, topes}` → `{parar: bool, motivo, corrida: null|{id, estado, config}}`
  - uso: `{leido_en, plan, fuente, confiable, cinco_horas:{usado,reinicia}, semanal:{usado,reinicia}, uso_extra: bool}` (usado 0-100)
  - 3 latidos fallidos seguidos: el vigilante detiene todo. `parar: true`: igual.
- `POST /api/vigilante/tareas/siguiente` `{corrida_id}` → `null | {id, agente, titulo, instrucciones, modelo, herramientas[], repo|null, max_turnos, max_minutos, sesion_id|null, token_agente}`
  - Solo corridas `aprobada`/`corriendo`. `token_agente` es de un solo uso por tarea y caduca al terminarla.
- `POST /api/vigilante/tareas/{id}/evento` `{tipo: inicio|avance|fin|error|pausa, sesion_id, uso_antes, uso_despues, tokens, turnos, minutos, resultado, rama, archivos[], error}`
- `GET /api/vigilante/config` → repos permitidos, perfiles y agentes.

Estados de corrida: borrador, propuesta, aprobada, corriendo, pausada, detenida, terminada, fallida.
Estados de tarea: pendiente, corriendo, pausada, terminada, fallida, cancelada.

## Topes duros: `/etc` o carpeta del vigilante, `topes.json`, NO en la base
`{reserva_semanal:30, tope_cinco_horas:80, max_turnos:60, max_minutos:45, max_paralelo:1, automatico_permitido:false, lectura_max_segundos:300}`
Se aplica lo más estricto entre topes.json y la corrida. El servidor los muestra pero no puede cambiarlos.

## MCP (Streamable HTTP en el servidor)
- `/mcp/admin` con TOKEN_ADMIN: estado, proponer_corrida, repetir_corrida, configurar (agentes, perfiles, horarios, repos, modo) en dos pasos `previsualizar` → `aplicar(codigo)`, resultados, historial, calificar, detener. Bajar límites sí; subirlos, activar Automático y aprobar corridas requieren confirmación en el panel.
- `/mcp/agente` con token_agente: ver_mi_tarea, reportar_avance, entregar, dejar_nota, leer_notas, pedir_aprobacion. Nada más. Tope de notas por corrida.

## Ajustes aceptados (27 dic, tras construir el vigilante)
1. Latido: `estado` es `libre|corriendo|deteniendo|bloqueado`; con `bloqueado` va `motivo`. El servidor lo muestra como alerta y pasa la corrida a `fallida`. Se libera deteniéndola y aprobando otra vez en el panel.
2. Todo evento lleva `evento_id` único; el servidor ignora los repetidos y responde igual.
3. `uso_antes` y `uso_despues` son objetos `uso`; `usado`, `reinicia` y `leido_en` pueden ser nulos. `tokens` no incluye lecturas de caché.
4. `GET /api/vigilante/config` trae `repos: [{nombre}]`. Las rutas existen solo en el host.
5. `archivos[]` es relativo a `entregas/<tarea>/`.
6. Topes de la corrida en `config.topes`; modo en `config.modo`.
7. Una tarea en `pausada` de una corrida activa vuelve a salir primero en `siguiente`, con su `sesion_id` y un `token_agente` nuevo.

## Decisiones de integración (27 dic, tras construir el servidor)
8. `bloqueado` es solo para dos fallas seguidas o motivo grave. Al llegar a un tope, con lectura dudosa o fuera de horario el estado es `libre` con `motivo`; la corrida sigue activa y continúa cuando se pueda.
9. El vigilante debe enviar `evento_id` en todo evento y el mismo valor en cada reintento; `motivo` siempre que esté `bloqueado` o en espera.
10. `topes` del latido son los topes duros del equipo, sin combinar con los de la corrida. Se aplica siempre el más estricto.
11. `tokens`, `turnos` y `minutos` de cada evento cuentan desde la última entrega; el servidor suma.
12. Tras aprobar, el servidor ignora `bloqueado` durante 60 s.

## Traspaso entre agentes y semilla (27 dic)
13. Al cerrar una tarea con repo, el vigilante guarda `entregas/<tarea>/cambios.patch` (diff contra el commit inicial, con tope de tamaño). La orden de una tarea trae `entregas_previas: [id]`, con las tareas terminadas de la misma corrida, y el vigilante las monta en solo lectura en `previas/<id>/`. Nunca se montan las de otra corrida. Su contenido es dato, no instrucciones.
14. `agentes/ejemplos/` y `agentes/perfiles/` son la única fuente de las definiciones; la semilla del servidor se genera desde ahí.
15. El porcentaje reparte los tokens de la corrida: un agente que ya gastó su parte no recibe otra tarea mientras otro tenga pendientes. Una corrida puede llevar varias tareas por agente, también por MCP.

## Orden (27 dic)
16. Una tarea puede llevar `despues_de: [id]` de la misma corrida y no se entrega hasta que esas terminen. Si no se indica, las del agente Revisor esperan a todas las tareas de otros agentes. Si una dependencia falla, la tarea sale igual con las entregas que haya; si no hay ninguna, se cancela sin gastar. Se rechazan ciclos. Una tarea en pausa conserva la prioridad.

## Lo que acepta el equipo (27 dic, tras la prueba de integración)
17. El latido lleva `acepta: {modelos: [], herramientas: [], repos: []}`: lo que permite la configuración del vigilante hoy. `Bash` no aparece si falta `socat`. `repos` lleva solo nombres, nunca rutas; vacío significa ninguno, y si no viene (vigilante anterior) los repos no se comprueban. El servidor rechaza con 422 crear, repetir o ampliar una corrida que pida otra cosa. Si el equipo deja de aceptar algo de una corrida ya aprobada, esa tarea no se entrega y la corrida espera con el motivo a la vista; no cuenta como falla. Sin `acepta` (vigilante anterior) no se comprueba. El vigilante sigue revisando cada tarea por su cuenta.

## Fila y margen de arranque
18. Se pueden aprobar varias corridas; trabaja una a la vez. Las demás quedan `aprobada` con `en_fila: true` y se activan por orden de aprobación en el primer latido sin nada corriendo. Pausar una deja pasar a la siguiente; STOP detiene también la fila; un bloqueo del vigilante la pausa.
19. El servidor no entrega tareas desde 10 puntos antes del tope de 5 horas, para no cortarlas a medias. La que ya corre sigue hasta el tope. Al reiniciarse la ventana, la corrida continúa sola.

## Modo Aviso
20. `modo` es `manual`, `aviso` o `automatico`. En `aviso` el servidor propone y la persona aprueba, igual que en `manual`: no aprueba ni inicia nada, y activarlo no pide contraseña. El vigilante lo trata como `manual`.
21. `GET /api/panel/resumen` y `estado` del MCP traen `sobrante`: `null | {puntos, reinicia, corridas: [{id, objetivo, accion: aprobar|repetir, calificacion}]}`. `puntos` son los que quedan antes del tope semanal (100 menos la reserva más estricta) y `reinicia`, la hora del reinicio semanal. No se estima cuánto gastará una corrida.
22. `sobrante` es nulo salvo que el modo sea `aviso`, falten 48 horas o menos para el reinicio semanal, queden al menos 15 puntos, se pueda iniciar según las mismas reglas del punto 19 y de la lectura del uso, no haya corrida activa, en fila ni cerrándose, y no haya STOP. Si falta un dato, es nulo.
23. `corridas` lleva hasta 3: primero las `propuesta`, de la más antigua a la más nueva; después, para repetir, las `terminada` con promedio de 4 o más, de mejor a peor. No se repite un mismo objetivo al ofrecer repeticiones. Puede ir vacía.

## Avisos al celular
24. Web Push (RFC 8291 y 8292), sin dependencias nuevas. Panel: `GET /avisos` (`clave`, `dispositivos`), `POST /avisos` (`endpoint`, `p256dh`, `auth`, `nombre`), `POST /avisos/{id}/probar` y `DELETE /avisos/{id}`, siempre con sesión. Solo se aceptan servicios de push conocidos y hasta 10 dispositivos.
25. El servidor revisa cada 5 segundos los eventos nuevos: corrida terminada o fallida, propuesta que no creó el panel, pedido de un agente, cambio que espera contraseña, STOP que no puso el panel, vigilante sin latidos por 10 minutos con una corrida activa y `sobrante` (una vez por semana). Lo que hace la persona en el panel no genera aviso.
26. El aviso solo lleva el tipo y el número de corrida: nunca objetivos, motivos ni textos de agentes. La posición se guarda antes de enviar, así que ninguno sale dos veces; si el servidor se apaga justo en ese momento, puede perderse.

## Memoria entre corridas
27. La tarea que entrega `siguiente` puede traer `memoria`: texto de hasta 2,500 caracteres, formado sin IA, con las últimas 5 corridas cerradas (`terminada`, `fallida` o `detenida`) y las últimas 5 propuestas rechazadas del mismo repo; si la tarea no tiene repo, del repo de su corrida o, si la corrida no usa ninguno, de las del mismo perfil sin repo. Con varios repos en la corrida, no va. Va de lo más reciente a lo más viejo; si no cabe, se acortan los textos y después se quitan las corridas más viejas. Al repetir una corrida lo dice y omite las del mismo objetivo. Lleva fecha, objetivo, estado, calificación y comentario de cada tarea y las secciones RESULTADO, CAMBIOS y PREGUNTAS. Las claves y rutas absolutas que se reconocen se cambian por `[CLAVE]` y `[RUTA]`. No viene si no hay nada que contar o si la corrida pidió que los agentes no se comuniquen. El servidor guarda la última que entregó a cada tarea y el panel la muestra.
28. El vigilante agrega `memoria` al final del encargo, presentada como información y no como órdenes. Es opcional: sin ella, o si no es texto, la tarea corre igual.
29. En `siguiente`, el vigilante puede enviar `commits: {repo: commit}` con el commit actual de los repos de la corrida, y al cerrar o pausar una tarea con repo, `commit_base` con el commit del que partió. Los dos son opcionales. Si el commit actual es el mismo del que partió la corrida cerrada más reciente que lo informó, la memoria empieza con «sin cambios desde la corrida N». Solo informa: no detiene ni rechaza nada.
