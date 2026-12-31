# Integrador
Lleva a GitHub las ramas que terminan los agentes. Es opcional y viene apagado: sin él, cada rama se queda en tu equipo y tú decides.

Es un programa aparte porque es el único que conoce tu clave de GitHub. Los agentes, el vigilante y el panel nunca la ven.

## Qué hace con cada rama
1. La aplica sobre la rama principal más reciente, en un solo commit con **tu** nombre.
2. Revisa los archivos. No acepta `.github/`, `.env`, llaves, claves escritas en el código ni lo que pongas en `no_tocar`.
3. Corre tus pruebas en una copia aislada: sin red, sin variables del equipo y sin ver tus archivos.
4. Abre el PR con lo que explicó el agente y el resultado de las pruebas.
5. Si el espacio está en «unirlo si pasan las pruebas», lo une y borra la rama.

Lo que choca o no pasa las pruebas **no se sube**. El equipo recibe el motivo y lo arregla en la siguiente ronda. La ronda siguiente espera a que se junten las ramas, para no trabajar sobre código viejo; si una se atora más de una hora, el espacio se pausa y te avisa.

## Instalación
Necesitas el vigilante y el panel funcionando.

1. **Prepara el servicio.** Sin `--aplicar` solo muestra lo que haría.
   ```sh
   sudo integrador/instalar.sh --aplicar
   ```
2. **Crea la clave de GitHub.** En GitHub, *Settings → Developer settings → Fine-grained tokens*. Elige **solo** los repos que van a usar los agentes, con permiso de escritura en *Contents* y *Pull requests*. Guárdala así; al pegarla no se ve:
   ```sh
   read -rs CLAVE && printf %s "$CLAVE" | sudo install -o root -g agentes-integrador -m 0640 /dev/stdin /etc/agentes-integrador/github.token; unset CLAVE
   ```
3. **Enciende la puerta del panel.** El paso 1 ya guardó un token nuevo en `servidor/.env`; falta que el panel lo lea.
   ```sh
   (cd servidor && docker compose up -d)
   ```
4. **Pon tu nombre** en `autor`, dentro de `/etc/agentes-integrador/config.local.json`. Quita el repo de ejemplo.
5. **Agrega un repo.** Sin `--aplicar` solo muestra los cambios.
   ```sh
   sudo python3 vigilante/instalacion/agregar_repo.py mi-proyecto --github tu-usuario/mi-proyecto \
     --pruebas "python3 -m unittest discover -s pruebas" --aplicar
   ```
   Desde ahora los agentes parten de lo que haya en GitHub. Luego actívalo en Ajustes del panel.
6. **Revisa y enciende.**
   ```sh
   sudo -u agentes-integrador python3 -I /opt/agentes/integrador/integrador.py revisar --config /etc/agentes-integrador/config.local.json
   sudo systemctl enable --now agentes-integrador && sudo systemctl restart agentes-vigilante
   ```
7. En el espacio, **Ajustes → Qué pasa con cada cambio terminado**. Empieza con «Abrir un PR y yo lo uno». Cuando confíes en tus pruebas, cambia a «unirlo».

## Configuración
| Opción | Para qué |
|---|---|
| `github_archivo_token` | Archivo con la clave. |
| `github_comando_token` | En lugar del archivo, un comando que la imprime: `["gh", "auth", "token"]`. Necesita que el servicio corra con tu usuario. |
| `autor` | Nombre y correo con que se firman los commits. |
| `montar` | Rutas que las pruebas pueden leer, por ejemplo `/opt/agentes/taller`. |
| `pruebas_en` | Correr las pruebas en otro equipo. Vacío: corren aquí. Ver abajo. |
| `omitir` | Palabras: los renglones que las lleven no salen en el título ni en el texto del PR. |
| `repos.X.pruebas` | El comando, como lista. **Vacío une todo lo que no choque.** |
| `repos.X.no_tocar` | Archivos, patrones o carpetas (`"despliegue/"`) que un agente no puede cambiar. |
| `repos.X.al_unir` | Un comando tuyo después de unir, por ejemplo para actualizar una vista previa. Corre con el usuario del servicio. |

## Pruebas en otro equipo
Si este equipo tiene cosas más importantes que hacer, las pruebas pueden correr en otro. La clave de GitHub, el historial y la unión se quedan aquí: solo viaja la carpeta ya armada, sin `.git`, y regresa el resultado.
```json
"pruebas_en": {
  "ssh": ["ssh", "-i", "/ruta/de/la/llave", "usuario@equipo"],
  "carpeta": "~/.cache/tlacuache-pruebas",
  "limites": ["MemoryMax=4G", "CPUQuota=300%"],
  "llevar": ["/opt/agentes/taller/lib"]
}
```
- `ssh` es el comando completo y el equipo va al final. Entra sin contraseña y conoce la huella del equipo: conéctate una vez a mano.
- `carpeta` es solo para esto. Lo que quede ahí de una prueba anterior se borra.
- `limites` es opcional: propiedades de systemd para todo lo que abran las pruebas. Sin ellas solo se les baja la prioridad.
- `llevar` es opcional: archivos o carpetas chicas de aquí que las pruebas deben ver iguales allá, encima de lo que haya en esa ruta. Sirve si los dos talleres no son la misma versión.
- `montar` es opcional y sustituye al general. Acepta pares `[dónde está allá, dónde se ve]`: `[["~/taller", "/opt/agentes/taller"]]`.

Las pruebas deben dar lo mismo en los dos lados. Usa la **misma versión del navegador y de los paquetes**: con otra, una pantalla puede medir distinto y una rama buena se rechaza. Antes de encenderlo, corre ahí la rama principal de cada repo.

Allá necesitas Linux con `python3`, `bubblewrap` y lo que pongas en `montar`, en las mismas rutas. El integrador no se instala: viaja con cada prueba, así el aislamiento es el mismo. Corre una prueba a la vez. Al terminar, al pasarse del tiempo o si se corta la conexión, se paran los procesos y se borra la copia.

**Si ese equipo está apagado, las ramas esperan.** Se repite cada 5 minutos, sin gastar los cinco intentos y sin correr nada aquí. Si prefieres no esperar, vacía `pruebas_en` y reinicia el servicio. En cambio, si la conexión se corta con las pruebas ya empezadas, sí cuenta como intento.

El servicio necesita leer la llave de ssh. Usa una que no sirva para nada más. `revisar` hace una prueba completa, de ida y vuelta.

## Antes de usarlo
- Tus pruebas son la única puerta en el modo «unirlo». Si prueban poco, pasa casi cualquier cosa.
- En un repo público, todo lo que escriban los agentes en el PR es público.
- Unir se hace con *rebase* para que el único autor seas tú. Si el repo lo tiene desactivado, actívalo en *Settings → General*.
- Si la rama principal está protegida con revisiones obligatorias, usa «Abrir un PR y yo lo uno».
- No conectes la rama principal a un despliegue automático de producción.

## Si algo falla
`journalctl -u agentes-integrador -n 30`. Lo que falla por red o por GitHub se intenta cinco veces. Para pararlo: `sudo systemctl stop agentes-integrador`; las ramas esperan.

## Pruebas
```sh
python3 -m unittest discover -s integrador/pruebas
```
Usan repos temporales y un GitHub de mentira.
