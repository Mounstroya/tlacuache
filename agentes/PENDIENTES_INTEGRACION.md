# Pendientes de integración

Solo lo abierto al 27 de diciembre de 2026, después de probar juntos el servidor en su contenedor, el vigilante con `bwrap` y un claude falso (`pruebas_integracion/`).

## Antes de la primera corrida real
1. **Falta probar con Claude real.** La lista está en `vigilante/README.md`, «Por comprobar con el usuario real».
2. **Programador necesita `socat`.** Sin él, el equipo no acepta `Bash` y el servidor rechaza al crear cualquier corrida con ese agente, incluidos los perfiles de código y mixto. Hay que instalar `socat` o quitarle Bash en Ajustes. Bash dentro de los dos aislamientos no se ha probado.

## Decidir
3. **Un repo que falta en el equipo sí cuenta como falla.** Si está en Ajustes pero no en `config.local.json`, la tarea se rechaza y dos seguidas bloquean la corrida. Se resolvería como los modelos, agregando los nombres a `acepta`.
4. **El bloqueo tarda hasta un minuto en verse.** Tras aprobar, el servidor ignora `bloqueado` durante 60 s (ajuste 12). Si las dos fallas ocurren antes, la corrida aparece activa y sin motivo hasta que pasa ese tiempo.
5. **Bash es igual para todos.** Los comandos permitidos son globales; no se pueden dar menos a un agente que a otro.
6. **Dependencias de las pruebas.** La copia del repo no trae lo que git ignora, como `node_modules`, y la terminal no tiene red. Las pruebas que lo necesiten no correrán sin montarlo.

## Documentación
7. El contrato nombra `configurar`; el servidor ofrece `previsualizar` y `aplicar`, y agrega `catalogo`.
8. `CONTRATO.md` apunta a un plan en una carpeta personal. Quitar esa línea antes de publicar.
