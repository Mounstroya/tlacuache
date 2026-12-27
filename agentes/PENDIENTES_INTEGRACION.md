# Pendientes de integración

Comparación de `CONTRATO.md`, `vigilante/` y `servidor/` leyendo el código del 27 de diciembre de 2026. «Reproducido» significa que se ejecutó ese código por separado, sin contenedor, red ni Claude.

**Ojo:** el vigilante estaba siendo modificado al cerrar esta revisión (09:08 UTC). Los puntos 1 a 3 ya están decididos en los ajustes 8 y 9 del contrato; se reprodujeron con la versión anterior. Al terminar esos cambios hay que volver a comprobarlos.

## Corregir antes de la primera corrida real
1. **Llegar a un tope marca la corrida como fallida.** Reproducido.
   `Vigilante.paso()` manda `estado: bloqueado` también cuando solo se llegó a la reserva, al tope de 5 horas o hubo una lectura dudosa. `recibir_latido()` convierte cualquier `bloqueado` en corrida `fallida` después de 60 s. Contradice el ajuste 7: la tarea pausada debía volver sola.
   Arreglo, según el ajuste 8: en `paso()`, usar `bloqueado` solo si el freno es `grave`; en los demás, `libre` con motivo. A las 09:08 `vigilante.py` todavía no lo tenía.
2. **El latido no lleva `motivo`.** Reproducido. Lo pide el ajuste 1. El panel dice «El vigilante se bloqueó» sin explicar por qué.
   Arreglo: guardar el motivo en `situacion` y enviarlo; limpiarlo al salir del bloqueo.
3. **Los eventos no llevan `evento_id`.** Reproducido. Lo pide el ajuste 2. `Buzon.poner()` crea un id, pero lo deja fuera del cuerpo enviado, así que el servidor no reconoce repetidos.
   En la versión nueva de `cliente.py` ya aparece dentro del evento. Falta probarlo contra el servidor.
4. **El Revisor no puede ver el trabajo del Programador.** Por lectura del código. Cada tarea clona el repo original y la rama anterior queda solo en `entregas/<tarea>/entrega.bundle`. Tampoco ve archivos de tareas sin repo. Recibe hasta 3,000 caracteres de cada entrega, y solo con comunicación activa.
   Arreglo propuesto: que el vigilante monte de solo lectura las entregas terminadas de la misma corrida. Mientras tanto, los agentes ponen lo esencial al inicio de su entrega.

5. **El latido manda topes ya combinados.** Por lectura del código. El ajuste 10 pide los topes duros del equipo, sin mezclar los de la corrida; `armar_latido()` manda el resultado de `topes()`.
6. **El instalador no copia los módulos nuevos.** `instalar.sh` tiene una lista fija sin `red.py`, `puente.py` ni `limpieza.py`. Si el vigilante los importa, el servicio instalado no arrancaría.

## Decidir
7. **«Bloqueado» se guarda como «terminada».** Las instrucciones aceptan `RESULTADO: bloqueado`, pero el vigilante solo trata aparte `fallido`. La skill lo aclara al mostrar resultados; convendría que el panel también.
8. **El panel puede ocultar el cierre.** Muestra lo enviado con `entregar` y, si existe, no el último mensaje, donde el vigilante pide RESULTADO y PREGUNTAS. Las definiciones nuevas piden incluir el cierre en ambos.
9. **El porcentaje casi no actúa con una tarea por agente.** Solo se revisa antes de entregar otra tarea o retomar una. `proponer_corrida` crea una por agente y el MCP no puede agregar más; el panel sí.
10. **Las listas de herramientas no coinciden.** El servidor acepta nombres como `TodoWrite` o `Bash(git status)`; el vigilante solo acepta ocho nombres exactos y rechaza el resto. Dos rechazos seguidos bloquean la corrida. Lo mismo pasa con un modelo que no esté en `config.local.json`.
11. **Bash es igual para todos.** Los comandos permitidos son globales. Un Revisor con Bash podría hacer `git add` o `git commit` en su copia. Por eso el Revisor de `ejemplos/` no lleva Bash; el de `semilla.json` sí. Además, sin `socat` la versión de la semilla de Revisor y Videos se rechaza.
12. **Hay dos versiones de los agentes.** `servidor/app/semilla.json` trae una breve y `agentes/` una completa. Convendría generar la semilla desde aquí. El perfil Mixto también cambia: la semilla da 40% a código y no incluye Videos; el nuevo da 55% a ventas y videos.
13. **El MCP no recibe todos los topes.** El panel acepta por corrida `tope_cinco_horas`, `max_turnos` y `max_minutos`; `proponer_corrida` solo la reserva. La skill usa los generales para lo demás.
14. **El horario general no se hereda.** Reproducido. `crear_corrida()` lo deja vacío si no llega. El panel y la skill lo mandan de forma explícita; otro cliente MCP podría omitirlo sin notarlo.
15. **El STOP por archivo no se ve en el panel.** El vigilante queda `libre` sin motivo. Se resuelve junto con el punto 2 si también se manda el motivo de espera.
16. **Dependencias de las pruebas.** La copia no trae archivos ignorados por git, como `node_modules`, y la terminal no tiene red. Las pruebas que las necesiten no correrán sin montarlas.

## Documentación
17. El contrato nombra `configurar`; el servidor ofrece `previsualizar` y `aplicar`, y agrega `catalogo`. La skill usa los nombres reales.
18. `CONTRATO.md` apunta a un plan en una carpeta personal. Quitar esa línea antes de publicar.
19. Falta la licencia del proyecto en la raíz. Revisar también las capturas de `servidor/capturas/` antes de publicar; no se revisaron.
