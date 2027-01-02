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

Opcional: `creditos:{usd_tarea, usd_dia, usd_total}` permite pagar con la API cuando el plan llega a su tope. El latido lleva entonces `creditos:{listo, motivo, hoy, total}` y la respuesta, `creditos:true` si la persona los encendió en el panel. La llave vive solo en el equipo. La persona puede pegarla en el panel (`POST /api/panel/creditos/llave`, con contraseña): espera en memoria, hasta 120 s, y sale como `llave_api` en la respuesta del latido del carril 0 hasta que el equipo informa `creditos.llave`, sus últimos 4 caracteres. Nunca se escribe en la base.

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
20. `modo` es `manual`, `aviso` o `automatico`. En `aviso` el servidor propone y la persona aprueba, igual que en `manual`: no aprueba ni inicia nada, y activarlo no pide contraseña. El vigilante lo trata como `manual`. `automatico` está en los puntos 53 a 56.
21. `GET /api/panel/resumen` y `estado` del MCP traen `sobrante`: `null | {puntos, reinicia, corridas: [{id, objetivo, accion: aprobar|repetir, calificacion}]}`. `puntos` son los que quedan antes del tope semanal (100 menos la reserva más estricta) y `reinicia`, la hora del reinicio semanal. No se estima cuánto gastará una corrida.
22. `sobrante` es nulo salvo que el modo sea `aviso` o `automatico`, falten 48 horas o menos para el reinicio semanal, queden al menos 15 puntos, se pueda iniciar según las mismas reglas del punto 19 y de la lectura del uso, no haya corrida activa, en fila ni cerrándose, y no haya STOP. Si falta un dato, es nulo.
23. `corridas` lleva hasta 3: primero las `propuesta`, de la más antigua a la más nueva; después, para repetir, las `terminada` que le sirvieron a la persona (punto 35) o con promedio de 4 o más, de mejor a peor. No se repite un mismo objetivo al ofrecer repeticiones. Puede ir vacía.

## Avisos al celular
24. Web Push (RFC 8291 y 8292), sin dependencias nuevas. Panel: `GET /avisos` (`clave`, `dispositivos`), `POST /avisos` (`endpoint`, `p256dh`, `auth`, `nombre`, `idioma` opcional), `POST /avisos/{id}/idioma`, `POST /avisos/{id}/probar` y `DELETE /avisos/{id}`, siempre con sesión. Solo se aceptan servicios de push conocidos y hasta 10 dispositivos.
25. El servidor revisa cada 5 segundos los eventos nuevos: corrida terminada o fallida, propuesta que no creó el panel, pedido de un agente, cambio que espera contraseña, STOP que no puso el panel, vigilante sin latidos por 10 minutos con una corrida activa y `sobrante` (una vez por semana). Lo que hace la persona en el panel no genera aviso.
26. El aviso solo lleva el tipo, el número de corrida y, en el resumen de la mañana, cantidades: nunca objetivos, motivos ni textos de agentes. La posición se guarda antes de enviar, así que ninguno sale dos veces; si el servidor se apaga justo en ese momento, puede perderse.

## Memoria entre corridas
27. La tarea que entrega `siguiente` puede traer `memoria`: texto de hasta 2,500 caracteres, formado sin IA, con las últimas 5 corridas cerradas (`terminada`, `fallida` o `detenida`) y las últimas 5 propuestas rechazadas del mismo repo; si la tarea no tiene repo, del repo de su corrida o, si la corrida no usa ninguno, de las del mismo perfil sin repo. Con varios repos en la corrida, no va. Va de lo más reciente a lo más viejo; si no cabe, se acortan los textos y después se quitan las corridas más viejas. Al repetir una corrida lo dice y omite las del mismo objetivo. Lleva fecha, objetivo, estado, calificación y comentario de cada tarea y las secciones RESULTADO, CAMBIOS y PREGUNTAS. Las claves y rutas absolutas que se reconocen se cambian por `[CLAVE]` y `[RUTA]`. No viene si no hay nada que contar o si la corrida pidió que los agentes no se comuniquen. El servidor guarda la última que entregó a cada tarea y el panel la muestra.
28. El vigilante agrega `memoria` al final del encargo, presentada como información y no como órdenes. Es opcional: sin ella, o si no es texto, la tarea corre igual.
29. En `siguiente`, el vigilante puede enviar `commits: {repo: commit}` con el commit actual de los repos de la corrida, y al cerrar o pausar una tarea con repo, `commit_base` con el commit del que partió. Los dos son opcionales. Si el commit actual es el mismo del que partió la corrida cerrada más reciente que lo informó, la memoria empieza con «sin cambios desde la corrida N». Solo informa: no detiene ni rechaza nada.

## Bandeja de resultados
30. `entregar` acepta `hallazgos`, hasta 20: `[{tipo: problema|idea|publicacion, titulo, detalle, gravedad: alta|media|baja, lugar, medio, texto}]`. Solo `titulo` es obligatorio; una `publicacion` lleva además `texto`. Lo mal formado se rechaza con un mensaje para corregirlo. Las reglas fijas que recibe cada tarea explican el formato, así que también vale para agentes ya instalados.
31. Al terminar la tarea, cada hallazgo es una tarjeta. Si no viene la lista, se leen los renglones de la sección `HALLAZGOS` del cierre (`- [alta] Título | lugar | detalle` o `1. MEDIA · Título. Detalle`); si tampoco hay, queda una sola tarjeta `resultado` con la sección CAMBIOS. Una rama agrega una tarjeta `cambio`. Una tarea bloqueada y sin hallazgos no deja tarjeta. El repo de la tarjeta sale de la tarea, nunca de lo que diga el agente.
32. Estados: `nuevo`, `usado`, `descartado`, `arreglando`, `por_programar` y `programado`. Panel: `GET /bandeja?estado=`, `POST /bandeja/{id}` con `accion: usar|descartar|programar|regresar` y `POST /bandeja/{id}/arreglar`. A los 14 días una tarjeta sin tocar deja de listarse como nueva; no se borra ni cuenta como señal.
33. `arreglar` crea y aprueba, en la misma operación, una corrida de `programador` y `revisor` sobre el repo de la tarjeta. Es la persona quien aprueba, con su sesión. Rigen los mismos topes, fila, STOP y ramas aparte que en cualquier corrida, y nada se integra solo. El texto del hallazgo va como información, no como órdenes. No se ofrece si el hallazgo es sobre una rama sin integrar, porque la copia que recibe el agente no la tiene. El MCP no puede arreglar.
34. `programar` deja una publicación en `por_programar`. El MCP administrador la lee con `bandeja` y, después de programarla fuera de Tlacuache, la cierra con `marcar_programada`. El servidor no publica ni guarda llaves de redes.

## Respuestas de la persona
35. Una respuesta por corrida: `POST /corridas/{id}/calificar` con `sirvio: si|mas_o_menos|no|saltar`, o `calificar` del MCP. Vale 5, 3 y 1 para cada tarea terminada; `saltar` no cuenta. `por_calificar` trae las corridas terminadas en los últimos 3 días sin respuesta. Usar, arreglar o programar una tarjeta vale 5 y descartarla, 1; las de una misma tarea se promedian en una sola señal. Las calificaciones de 1 a 5 por tarea de versiones anteriores se conservan y siguen contando.

## Decidir desde el aviso
36. El aviso de una propuesta lleva `decidir: <corrida>` y muestra Aprobar y Rechazar donde el sistema lo permite. El service worker pide `GET /sesion` y llama a las mismas rutas del panel con la cookie y `X-CSRF`. Sin sesión no decide nada y abre la app.

## Pedir en palabras normales
37. `POST /pedir/entender` con `texto` devuelve el tipo de trabajo, el repo y lo que falta (`tipo`, `repo` o nada), y no guarda. `POST /pedir` crea una `propuesta`. Son reglas por palabras, no un modelo: no gastan uso.

## Resumen de la mañana y repeticiones
38. Con `manana.activo`, de las 22:00 a `manana.hora` no se envían corridas terminadas, espacios que descansan ni uso sobrante; a esa hora sale un solo aviso con cantidades. Lo que espera a la persona o es urgente (corrida por aprobar, corrida detenida, pedido, cambio por confirmar, STOP, vigilante sin señal) sale en el momento. Sin novedades no hay aviso.
39. `POST /corridas/{id}/repeticion` con `dias` (0 es lunes) y `hora`; sin días se quita. Ese día, desde esa hora, el servidor deja una `propuesta` con `origen: repeticion` y no la aprueba, salvo en modo Automático (punto 53). En `manual` no hace nada. Exige que se pueda iniciar según el punto 19, que no haya STOP y que, al ritmo de la semana, queden al menos 15 puntos antes del tope. Si no, vuelve a revisar durante el día y después lo salta. No se encima con otra igual sin terminar. Su memoria sí incluye las veces anteriores.

## Historial de uso
40. El servidor guarda las lecturas confiables del latido: porcentajes, horas de reinicio y si corría una tarea. Una fila cuando algo cambia o cada 30 minutos, con 90 días de retención. `GET /graficas` trae la semana, la ventana de 5 horas, los puntos por día y el rendimiento por agente.
41. El pronóstico es el promedio de la semana extendido hasta el reinicio y no se da antes de medio día. Lo gastado con una tarea en curso se cuenta a los agentes, aunque incluya lo que la persona usó a la vez; un hueco de más de 6 horas sin lecturas se marca como desconocido.

## Reporte semanal
42. `GET /api/panel/reporte`, con sesión, trae `zona_horaria`, `actual` (los últimos 7 días de calendario, contando hoy) y `anterior` (los 7 previos), sin IA y de medianoche a medianoche en la zona horaria configurada. Una tarea o corrida cuenta el día en que cerró, no en el que empezó, y ahí va todo su gasto. Cada periodo lleva `desde`, `hasta` (sin incluirlo), `vacio`, `corridas: {terminadas, fallidas, rechazadas, detenidas}`, `tareas` y `agentes[]` con `{terminadas, bloqueadas, detenidas, fallidas, calificadas, calificacion|null, minutos, tokens, puntos_aprox}`, y hasta 5 de cada lista: `mejores` (terminadas con calificación de 4 o más) y `fallas` con `motivo` (`tarea_id` nulo si lo que falló fue la corrida entera), con `fallas_total`. La calificación es la respuesta a la corrida (punto 35) y, si no hay, la que tenía la tarea. Una tarea que cerró bloqueada no cuenta como terminada. Lo gastado por una tarea que se quedó en pausa al detener su corrida se suma el día en que se detuvo. Lo que sigue corriendo o en pausa va en `a_medias`, por su último inicio, y no se suma. `puntos_aprox` suma `consumo_semanal`: es aproximado, porque el uso se lee en puntos enteros (una tarea corta puede marcar 0) e incluye lo que la persona usó al mismo tiempo.

## Espacios (28 dic)
43. Un espacio es un equipo que trabaja por rondas sin aprobar cada una. Su configuración: `{nombre, objetivo, contexto, repo, coordinador, equipo: [], critico, limites}`. `limites` lleva `reserva_semanal`, `tope_cinco_horas`, `max_turnos` y `max_minutos`, que nunca aflojan los generales, y `rondas_dia`, `tareas_dia`, `max_encargos` y `pausa_minutos`. Estados: `apagado`, `encendido` y `pausa` con motivo; `pausa_hasta` solo si continúa sola.
44. **Encender lo hace solo la persona en el panel**: `POST /espacios/{id}/encender` con sesión, `clave` y la `version` que tenía enfrente. Exige `automatico_permitido` en el último latido. Vale para las rondas de ese espacio y para nada más; el modo general no cambia. `version` es la huella de la configuración (sin el nombre) y de cada agente. Si algo de eso cambia, por la vía que sea, el espacio se apaga, corta la ronda y ya no crea tareas.
45. El MCP administrador crea y edita con `previsualizar` y `aplicar` de tipo `espacio`, lee con `ver_espacios` y apaga con `apagar_espacio`. No puede encender ni subir límites: responde error, sin dejarlo por confirmar. `previsualizar` trae `aviso` si el cambio apaga un espacio.
46. Una ronda es una corrida con `origen: espacio`, `espacio_id` y `config.modo: espacio`. Un vigilante anterior también exige `automatico_permitido` para ese modo. Primero corre quien coordina. Al `entregar` manda `encargos: [{agente, encargo}]`, obligatorio aunque vaya vacío, y puede mandar `tablero` completo, hasta 6,000 caracteres. El servidor comprueba que sean agentes del equipo y que quepan en `max_encargos` y en las tareas del día, crea las tareas en ese orden y al final la del crítico. Sin encargos, la ronda termina ahí. Nadie más puede mandar esos campos.
47. `dejar_nota` acepta `para`: el id de un agente y, en un espacio, también `persona`. Sin él la leen todos.
48. Cada tarea recibe objetivo, contexto, tablero, las últimas 15 notas para ella, lo entregado en la ronda anterior con la crítica, y qué tarjetas usó, descartó o no ha decidido la persona. Todo lo que escribió un agente va citado renglón por renglón con `> ` y sin claves: no puede fingir un apartado del sistema o de la persona. Lo que la persona escribe en el panel (`POST /espacios/{id}/mensajes`) sí es instrucción para la ronda siguiente, dentro de las reglas fijas; si la ronda no llega a repartirse, pasa a la próxima.
49. En una ronda, `siguiente` agrega `espacio: id` y `previas_espacio: [id]`, con las tareas de las 3 rondas anteriores que dejaron archivos. El latido trae `acepta.espacios: true` si el vigilante sabe montarlas. Uno anterior ignora esos campos y la ronda corre sin ellas. El vigilante comprueba el espacio con su registro local y rechaza lo de otro.
50. Una tarea con WebSearch o WebFetch no recibe el repo ni las entregas que salieron de uno, ni en `previas/`: lo revisan los dos lados. WebFetch además niega `localhost` y la dirección del servidor. No existe ninguna herramienta que publique o envíe.
51. La ronda siguiente se crea en un latido sin tarea si: el espacio está encendido y sin ronda pendiente, no hay otra corrida activa ni en la fila, pasó la pausa, quedan rondas y al menos 3 tareas del día, y se cumplen las reglas del punto 19 y de la lectura. Si falta algo, espera sin avisar. Varios espacios se turnan. Una corrida aprobada va antes que la ronda siguiente.
52. Se pausa y avisa una vez: con dos fallas seguidas, aunque sean de rondas distintas, o un bloqueo del vigilante, hasta que la persona lo encienda; con dos rondas seguidas sin nada nuevo, hasta la medianoche. Nuevo es un hallazgo que no repita título o un archivo de quien trabaja. Un mensaje de la persona termina ese descanso. STOP apaga todos los espacios y quitarlo no los enciende. Las rondas no avisan una por una ni piden calificación.

## Modo Automático (28 dic)
53. En `automatico`, el servidor aprueba las corridas en `propuesta`, vengan del MCP, de una repetición, de un sobrante o del panel, y las forma en la fila. Quedan con `config.modo: automatico`, que el vigilante solo acepta con `automatico_permitido`, y en la bitácora como `corrida_aprobada` del `sistema`, «automática». Rigen los mismos topes, horario, STOP, uso extra y ramas aparte. Los borradores no se aprueban.
54. Encenderlo exige `automatico_permitido`, sesión y contraseña en el panel. `aprobar_pendientes: true`, que solo acepta el panel, incluye las que ya esperaban; sin él, esas siguen esperando. Si se pide por MCP queda en `espera_panel` y nunca las incluye. Apagarlo no pide contraseña y regresa a `propuesta` lo que se aprobó solo y no ha empezado.
55. No aprueba nada con STOP puesto, si los topes dejan de permitirlo o mientras el vigilante siga bloqueado, por ejemplo por dos fallas seguidas: ahí espera a que la persona apruebe o reanude algo. Tampoco reanuda lo detenido, confirma cambios que aflojan protecciones, responde pedidos de permiso ni enciende espacios.
56. Lo que se aprueba solo no genera el aviso «por aprobar». En versiones anteriores `automatico` solo quedaba guardado: al actualizar, ese valor pasa a `manual`.

## Relevos (28 dic)
57. Un relevo es otro vigilante con su propio token, creado en el panel con contraseña (`POST /equipos`) y visible una vez; se guarda su huella. El equipo 0 es el principal, con `TOKEN_VIGILANTE`. El servidor sabe quién habla por el token: el carril global es `equipo * 16 + carril`, y el vigilante solo conoce el suyo.
58. El uso, los topes y lo que acepta se revisan contra el equipo que pregunta. Un equipo que no puede seguir una corrida la suelta si otro conectado sí puede, salvo que tenga una tarea a medias. Si nadie puede, la conserva el principal con el motivo a la vista.
59. `tareas.equipo` es quien recibió la tarea por última vez. Un evento o un archivo de otro equipo responde 409 y se descarta. Con 60 segundos sin señal, su corrida pasa a otro. `POST /equipos/{id}/quitar` invalida el token y devuelve a la fila lo que llevaba.
60. El latido de un relevo lleva `acepta.recibe_repos: true`; el del principal, `acepta.compartidos`. Una corrida con repo solo va a un relevo si el repo está en los dos lados y encendido en el panel.
61. Archivos, siempre con `X-SHA256` y `Content-Length`: `PUT/GET /api/vigilante/repos/{nombre}` (500 MB; sube solo el principal, con `X-Commit`) y `PUT/GET /api/vigilante/tareas/{id}/entrega` (210 MB). 202 significa que el otro equipo todavía no lo sube. Un relevo solo baja el repo de una tarea que tiene en curso y las entregas que esa tarea puede leer.
62. Si hay relevos, el latido del carril 0 del principal trae `relevos: {repos: {nombre: commit}, subir: [id], traer: [id]}`. `POST /tareas/{id}/entrega/traida` confirma que recogió una rama.

## Idiomas (29 dic)
63. Los textos están en `servidor/textos/es.json` y `en.json`, con las mismas claves y los mismos datos `{x}`; los usan el servidor y el panel. Prefijos: `servidor.*` (frases que el servidor guarda o contesta), `aviso.*`, `comun.*` y `panel.*`. Con cantidad hay dos claves: `clave.uno` y `clave.otros`. Si falta una frase en inglés, sale en español.
64. La base guarda siempre la frase en español, como antes. Al contestar al panel, `app/textos.py` la compara con las plantillas `servidor.*` y agrega `<campo>_t` junto a `<campo>`: `{clave, datos}`, o `null` si no la conoce y hay que mostrarla tal cual. Un dato puede ser otro `{clave, datos}`. Vale también para registros viejos y motivos del vigilante. Una frase nueva del servidor o del vigilante se agrega a los dos catálogos.
65. Llevan `_t`: `motivo`, `error`, `situacion`, `no_arreglable`, `explicacion`, `como_se_ordena`, `nota`, `titulo`, `objetivo`, el `texto` de los eventos y de los mensajes del sistema, y el `nombre` de tipos de trabajo, ramas, equipos y dispositivos; en las ramas, también `detalle`, y en `tambien`, `equipo`. `razones_t`, `trabaja_en_t` y `espera_a_t` son listas alineadas con la suya. Lo que escribió una persona o un agente lleva `null` y no se traduce. Las respuestas del MCP, del vigilante y del integrador no llevan nada de esto.
66. Un error del panel es `{detail, clave, mensaje}`. `detail` es la frase en español y `clave`, el código de siempre (`requiere_clave`) o `null`; `mensaje` es `{clave, datos}` o `null`, como en el punto 64.
67. Cada dispositivo con avisos tiene `idioma`: `es` o `en`. Se manda en `POST /avisos` o con `POST /avisos/{id}/idioma` `{idioma}`; si no viene, conserva el que tenía o queda en `es`. El aviso viaja ya traducido, con `idioma` y, si se puede decidir ahí, con `frases`: los botones y las respuestas que muestra el service worker. Sin `frases` usa las suyas, en español. Rige el punto 26.
68. `python3 servidor/pruebas_textos/test_textos.py` comprueba, sin instalar nada, que los catálogos coincidan, que no haya textos sueltos en las pantallas ya pasadas y que los comandos sean iguales en `README.md` y `README.es.md`. `test_navegador.py`, en la misma carpeta, necesita Playwright con Chromium y se salta si no está.
