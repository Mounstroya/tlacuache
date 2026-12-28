# Agentes, perfiles y tareas de ejemplo

- `ejemplos/`: un agente por archivo, con los mismos campos que acepta `previsualizar` de tipo `agente`.
- `perfiles/`: un perfil por archivo, con los campos de `previsualizar` de tipo `perfil`. El orden es el orden de trabajo.
- `perfiles/tareas_iniciales.json`: objetivo y encargos sugeridos por perfil. Cambia lo que va entre corchetes. `requiere_repo` dice qué agentes necesitan uno.
- `espacios/`: un espacio de ejemplo, con los campos de `previsualizar` de tipo `espacio`. Llena los corchetes antes de cargarlo.
- `tareas_ejemplo/`: tareas chicas con productos ficticios. `encargo` es para el agente; `comprobar` es para ti, no se lo pases al Revisor porque trae las respuestas.

## Cargarlos
El servidor ya trae estos agentes y perfiles desde la primera vez. Si cambias un archivo después, no se carga solo. Con el MCP administrador conectado, pide a Claude Code:

> Lee agentes/ejemplos/vendedor.json, previsualízalo como agente y muéstrame los cambios antes de aplicarlos.

Carga primero los agentes y después los perfiles. Pasa el contenido del archivo sin agregar campos. La skill `/tlacuache` no lee archivos: esto se pide aparte.

## El equipo de Consultoría
Siete agentes con opiniones encontradas, pensados para un espacio:

| Agente | Qué defiende |
|---|---|
| Directora | Decide una sola apuesta por ronda y corta lo que no vende |
| Prospectos | Pocas empresas, con una razón para comprar y el contacto que ellas publican |
| Mensajes | Textos cortos que no servirían para otra empresa |
| Creativo | Guiones, imágenes y carruseles con una idea que se recuerde |
| Buscador | Lo que escribe en el buscador quien ya quiere comprar, y la página que falta |
| Números | Qué conviene pagar, qué no y cómo probarlo barato |
| Cliente difícil | Contesta como comprador escéptico; no edita |

Los siete y su perfil ya vienen cargados; solo falta el espacio, con los corchetes llenos. Prospectos, Buscador y Números usan WebSearch y WebFetch: agrégalos a `herramientas` en `config.local.json` del vigilante y reinícialo, o el espacio no enciende. Lo de tu negocio va en `contexto`, no en los agentes.

## Adaptarlos
- Lo de cada corrida (producto, público, tono, cantidad) va en el objetivo o el encargo, no en el agente.
- `modelo` y `herramientas` deben estar también en `config.local.json` del vigilante.
- **Videos** no tiene terminal, así que entrega guion y voz, no el video. Para renderizar hay que darle Bash, permitir los comandos y montar las herramientas; no está comprobado.
- **Revisor** no tiene terminal para que no pueda modificar nada. Tampoco corre pruebas.
- **Programador** usa Bash y necesita `socat`. Sin él, sus tareas se rechazan.

## Pruebas
```
python3 agentes/pruebas/test_definiciones.py
```
Para buscar también tus propios nombres o dominios, ponlos uno por línea en un archivo fuera del proyecto y pásalo en `TLACUACHE_LISTA_PRIVADA`.
