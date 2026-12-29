# Taller
Un Python con los paquetes que usan tus repos y un navegador, para que los agentes corran las pruebas y **vean** las pantallas que hacen. Es opcional. Vive en `/opt/agentes/taller`, los agentes solo lo leen y no necesitan internet para usarlo.

```sh
sudo taller/instalar.sh flask requests              # muestra lo que haría
sudo taller/instalar.sh --aplicar flask requests    # lo hace; ocupa cerca de 800 MB
```
Al final te dice qué líneas agregar a la configuración. Para añadir paquetes, repítelo con todos.

**En un relevo** hace falta su propio taller: no viaja desde el equipo principal. Si lo instalaste sin `sudo`, su `/opt/agentes` es en realidad su carpeta `programa/`; copia ahí el taller y agrega las mismas líneas a `ajustes/config.local.json`:
```sh
cp -r /opt/agentes/taller ~/.local/share/tlacuache-relevo/programa/
```

| Orden | Qué hace |
|---|---|
| `/opt/agentes/taller/probar` | Corre todo `pruebas/` o `tests/` con unittest. Con un nombre, solo eso. |
| `/opt/agentes/taller/probar-todo` | Para el integrador: cada archivo de `pruebas/` por separado, dos a la vez y cada uno con su propio tiempo. Al final dice cuáles fallan. Si son muchas, sube `limite_pruebas_segundos`. |
| `/opt/agentes/taller/ver /ruta 390 foto.png` | Levanta la app, captura la pantalla y avisa si se desborda o tiene errores de JavaScript. |
| `ver /entrar --llenar "[name=usuario]" ana --llenar "[name=clave]" demo --tocar button --luego /panel` | Lo mismo después de entrar con una cuenta. |

## Cómo se levanta tu app
Pon `taller.json` en la raíz del repo. Sin él, se sirven los archivos tal como están, que alcanza para una página estática.
```json
{"arrancar": ["{python}", "-m", "miapp", "--port", "{puerto}"], "entorno": {"DEMO": "1", "DATOS": "{carpeta}"}}
```
`{puerto}` es uno libre y `{carpeta}`, una carpeta temporal que se borra. Usa datos de demostración: aquí no debe haber claves.

En una prueba:
```python
from taller import navegador
with navegador(ancho=390) as (pagina, url):
    pagina.goto(url + "/")
    assert not pagina.errores
```
