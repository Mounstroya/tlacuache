# Pruebas de integración

El servidor real (con `servidor/compose.yaml`), el vigilante real con `bwrap` y un claude falso. No usan Claude, no gastan tokens y todos los datos son ficticios.

Hace falta Linux con `bwrap`, `git`, Python 3.8 y Docker con Compose. Con Playwright, el escenario 4 además revisa la página.

```sh
python3 escenarios.py compilar   # una vez, y cada vez que cambie servidor/
python3 escenarios.py 4          # un escenario; cada uno tarda cerca de un minuto; el 11, dos
python3 escenarios.py todos      # uno tras otro, unos 9 minutos
```

| | Qué comprueba |
|---|---|
| 1 | Programador con repo, Vendedor y Revisor: orden, `previas/`, calificación y resumen |
| 2 | STOP desde el panel a media tarea y reanudar con la misma sesión |
| 3 | Contenedor caído a media tarea y recuperación, en el caso más delicado (tercera entrega) |
| 4 | Reserva semanal antes de arrancar y tope de 5 horas a media tarea: espera con motivo y continúa |
| 5 | Dos fallas bloquean; se libera al aprobar otra vez o con STOP y aprobar |
| 6 | Dependencia fallida, reparto agotado y entrega de otra corrida rechazada |
| 7 | Las seis herramientas del MCP desde dentro del aislamiento, y que no haya otra salida |
| 8 | En Manual nada arranca sin aprobación |
| 9 | Modelo o herramienta que el equipo no acepta: se rechaza al crear o espera, sin contar fallas |
| 10 | Espacio: tres rondas completas sin aprobarlas, con reparto, crítico, archivos de la ronda anterior y mensaje de la persona |
| 11 | Espacio: tope de 5 horas a media ronda y entre rondas; espera y continúa al reiniciarse |
| 12 | Espacio: STOP a media ronda; quitarlo no lo enciende |
| 13 | Espacio: dos rondas vacías, descanso hasta mañana y continuación |
| 14 | Modo Automático: se enciende con contraseña, corre lo propuesto y el equipo puede retirarle el permiso |
| 15 | Dos equipos: un relevo hace la tarea de un repo que nunca vio, la rama llega al principal y un repo sin compartir no sale |
| 16 | Dos equipos: el relevo se apaga a media tarea, el principal la sigue con sus archivos y, al volver, no estorba |

- `entorno.py` levanta y baja todo; `claude_falso.py` hace los pasos escritos en el encargo; `lanzador.py` arranca el vigilante con esperas más cortas (latido de 1.5 s en vez de 10).
- Los escenarios 3, 5, 6, 8 y del 10 al 13 modifican la base del contenedor de prueba para adelantar el reloj o fingir un servidor alterado.
- Todo se llama `tlacuache-prueba*`, escucha en `127.0.0.1` y usa la subred `10.213.62.0/24`. Si está ocupada, se detiene; se cambia con `TLACUACHE_PRUEBA_SUBRED`.
- `relevo_instalado.py` prueba los instaladores de relevo en Linux y Windows. Necesita root y un equipo desechable, así que corre en GitHub: [relevos.yml](../.github/workflows/relevos.yml).
- Al terminar se borran contenedor, red, volumen y carpeta temporal. Con `TLACUACHE_PRUEBA_CONSERVAR=1` queda la carpeta.
- Si se mata con SIGKILL, puede quedar el contenedor: `docker rm -f tlacuache-prueba-servidor-1`, `docker network rm tlacuache-prueba_red` y `docker volume rm tlacuache-prueba_datos`.
