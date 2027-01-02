<p align="center">
  <img src="docs/en/portada.png" alt="Tlacuache: agents that use what is left of your Claude plan" width="100%">
</p>

<p align="center"><b>English</b> · <a href="README.es.md">Español</a></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-1f4e5f" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/version-0.1-1f4e5f" alt="Version 0.1">
  <img src="https://img.shields.io/badge/Python-3.8%2B-1f4e5f" alt="Python 3.8 or later">
  <img src="https://img.shields.io/badge/Linux-systemd-1f4e5f" alt="Linux with systemd">
  <a href="https://www.buymeacoffee.com/mounstroya"><img src="https://img.shields.io/badge/Buy%20Me%20A%20Coffee-FFDD00?logo=buy-me-a-coffee&logoColor=black" alt="Buy Me A Coffee"></a>
</p>

<p align="center">
  <a href="#how-it-works">How it works</a> ·
  <a href="#safeguards-and-their-limits">Safeguards</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#first-run">First run</a>
</p>

Tlacuache puts to work the part of your Claude Code subscription you were not going to use. You set the goal and the reserve, approve the run, and review the drafts.

*Tlacuache* (tla-KWAH-cheh) is the Mexican opossum: it comes out at night and makes good use of leftovers.

> The panel and the bundled agents are in Spanish today. This page and the installation steps are in English.

<p align="center">
  <img src="docs/panel.png" alt="The Tlacuache panel, in Spanish, with a round in progress and the plan usage" width="85%">
</p>

## Who it is for
People who work on their own, pay for a Claude plan and do not always use all of it. The bundled agents put selling first, and improving your systems second.

![The six bundled agents](docs/en/agentes.png)

| Agent | Delivers |
|---|---|
| Vendedor (Sales) | Drafts of posts, messages and proposals |
| Marketing | A weekly calendar with the text of each post; it does not publish |
| Videos | Script, written voice-over and a list of material; it does not render |
| Programador (Developer) | One small change and its tests, on a branch |
| Revisor (Reviewer) | Bugs with location and severity; it does not edit |
| Producto (Product) | A one-page plan with a recommendation |

They are grouped into five profiles: Ventas, Marketing, Videos, Código and Mixto. There is also a Consultoría team for spaces. You can change all of them: [agentes/README.md](agentes/README.md) (in Spanish).

## How it works
![You propose, you approve, they work, you review](docs/en/como-funciona.png)

1. You propose a run: goal, agents, percentages, reserve, schedule and how they communicate.
2. You approve it in the panel. If you want, a [space](#spaces-a-team-that-keeps-going) or [Automatic mode](#automatic-mode) can continue without asking every time.
3. The watcher reads your usage. If there is room, it takes a task and runs it.
4. When it reaches a limit, it stops the task and saves the session.
5. You review each result on a card and decide with one tap. Nothing is published on its own, and code stays on branches unless you connect [GitHub](#github-branches-that-merge-themselves).

## Spaces: a team that keeps going
A space brings together several agents with different opinions around one goal. In each round, the coordinator decides and hands out work, the others work and write to each other, and a critic answers like a difficult buyer. In the next round they read what you used and what you discarded.

- **You turn it on once**, in the panel and with your password. It does not ask for permission each round. If the goal, a limit or an agent changes, it turns off until you review it.
- **It follows your limits.** If the 5-hour window fills up, it waits and continues. It also has a maximum of rounds and tasks per day.
- **It rests** until the next day if two rounds leave nothing new, and tells you once.
- **You can write to it** at any time, and it takes that into account in the next round.
- **It does not publish or contact anyone.** Everything lands in your inbox.
- **Empezar ya** (Start now) skips the rest between rounds, without going over your limits.

It requires `"automatico_permitido": true` in `/etc/agentes/topes.json`. The Consultoría team also browses the web: add `"WebSearch"` and `"WebFetch"` to `herramientas` in `/etc/agentes/config.local.json` and run `sudo systemctl restart agentes-vigilante`. There are three templates to fill in at [agentes/espacios](agentes/espacios): find clients, develop a system and look for ideas.

### Your answers
| Button | What happens |
|---|---|
| **Sí, háganlo** (Yes, do it) | The team receives it as an instruction in its next round. |
| **Arréglalo** (Fix it) | A Programador fixes it on a separate branch and a Revisor checks it. |
| **Me sirve** / **No me sirve** (Useful / Not useful) | It only teaches them what you like. |
| **Ya no aplica** (No longer applies) | Removes it without rating anyone. |

If an agent corrects something it had already delivered, the old card goes away by itself.

## GitHub: branches that merge themselves
A development team can open one PR per change and, if you want, merge it when the tests pass. This is done by the **integrator**, a separate and optional program: the agents never see your GitHub key. You choose it per space, and it is off by default. How to install it: [integrador/README.md](integrador/README.md) (in Spanish).

To let agents run tests and see their screens in a browser, install the [workshop](taller/README.md) (in Spanish).

## Several at once
Out of the box, one task runs at a time. With `"max_paralelo": 3` in `/etc/agentes/topes.json`, up to three spaces or runs work at the same time; inside each one, tasks still go in order. The change is picked up without a restart. They all share your plan and your limits: they spend faster, not more. Allow about 1 GB of memory per task and adjust `MemoryMax` with `systemctl edit agentes-vigilante`.

## Using several computers
The computers you have at home can work for the same panel. Each one takes whole runs or rounds, like another pair of hands, and if it shuts down, another one picks up where it left off. Each of them is called a **relay** (*relevo*).

1. **Put the computers on the same VPN** as the panel, for example Tailscale. The panel must open in the new computer's browser.
2. **Open the panel at that address** and go to Ajustes > Computadoras > *Agregar una computadora*. It gives you a code that is shown only once.
3. **Download Tlacuache on the new computer** and run the installer. It asks for the code and for you to sign in to Claude.
   ```sh
   vigilante/instalacion/instalar_relevo_usuario.sh
   ```
   It is meant for your laptop or everyday computer: no `sudo`, and it works while your session is open. For a dedicated machine that is always on, use `sudo vigilante/instalacion/instalar_relevo.sh`, which also uses a separate user and starts with the machine. For Windows, see [On Windows](#on-windows-in-testing).
4. In a few seconds it shows up as «Conectada» (Connected).

Good to know:
- **Each computer uses the Claude account you sign in with there**, and that session never leaves it. If you use the same account on all of them, they share the same limit: they go faster, they do not cost less. Use only your own accounts.
- **Each one respects its own reserve.** Its limits are in its own `topes.json`: in `~/.local/share/tlacuache-relevo/ajustes/`, or in `/etc/agentes/` if you used `sudo`.
- **Spaces** only get help from a computer where you answered that it may work on its own.
- **Repos** stay on the main machine until you share each one: `"relevos": true` in its settings, or `--relevos` when [adding it](vigilante/README.md#dar-acceso-a-un-repo). Only the latest commit travels, never one that contains keys, and branches come back to the main machine.
- **If it sleeps or shuts down**, nothing is lost: within a minute another one continues its work.
- **To remove one**, use the Quitar button in the panel. It stops receiving work right away. To also delete it from that computer: `vigilante/instalacion/instalar_relevo_usuario.sh --quitar`.

## On Windows (in testing)
**It has not been tested on home computers yet.** It is made for Windows 10 (version 2004 or later) and 11. The agents work in a small Linux inside Windows, with the same isolation: they cannot see your drives or programs, and if you already use Ubuntu on Windows, that one is not touched. The panel lives on another computer; this one is a relay.

1. On GitHub, *Code > Download ZIP*, and extract the whole file.
2. Double-click `windows\Instalar.cmd`. If Windows warns that the publisher is unknown, choose *More info > Run anyway*.
3. If it asks you to restart, restart and open it again.
4. Paste the panel code and, when it shows an address to sign in to Claude, open it in your browser.

It starts when you sign in to Windows. It does not work while the computer sleeps, and another one continues its work; to keep it awake, set *Sleep: Never* when plugged in under *Settings > System > Power*. To remove everything: `windows\Desinstalar.cmd`.

| If this happens | Do this |
|---|---|
| «La virtualización no está encendida» (virtualization is off) | Turn it on in the BIOS. It is usually called *Intel VT-x* or *SVM* |
| It cannot reach the panel, but the browser can | In `%UserProfile%\.wslconfig` set `networkingMode=mirrored` under `[wsl2]`, run `wsl --shutdown` and run the installer again |
| You want to see what it is doing | `wsl -d Tlacuache -- journalctl -u agentes-vigilante -n 30` |

## All in: when you are done using Claude
The button **Ya no voy a usar Claude** (I won't be using Claude anymore), on the home screen, lets the spaces that are on spend what you have left: without your reserve, without rests and without a daily maximum of rounds. You say for how long, and it turns itself off when the week resets. It asks for your password. If the 5-hour window fills up, they wait and continue.

How far it goes is set by `/etc/agentes/topes.json`. Without this part, the button does not appear:
```json
"a_fondo": {"reserva_semanal": 3, "tope_cinco_horas": 97}
```
The limits per task, the STOP and the ban on paid extra usage stay the same, and a team that finds nothing useful to do rests.

## API credits: keep going when the plan reaches its limit
Optional and **off by default, because it spends money**. If you have credits in the [Anthropic console](https://platform.claude.com), agents can use them when your plan reaches the weekly reserve or the 5-hour limit. The plan always goes first. Each computer where you want to use them needs three things:

1. Your dollar limits, in `/etc/agentes/topes.json`:
   ```json
   "creditos": {"usd_tarea": 1, "usd_dia": 5, "usd_total": 50}
   ```
   They are the limits per task, per day and in total.
2. An API key. Paste it in the panel, under **Ajustes → Créditos de la API**; it asks for your password. It is stored only on that computer.
3. The **Usar mis créditos** button, on the home screen, in Uso or in Ajustes. It asks for your password.

If you would rather not paste it in the panel, save it in a file only the watcher can read and put its path in `archivo_llave_api`, in `/etc/agentes/config.local.json`. A key pasted in the panel goes first.

- Each task sets aside its full limit before it starts, and its real cost is recorded when it ends. If the cost is unknown, the full limit counts. If a full task does not fit in the day or the total, it does not start.
- Claude Code checks the limit between responses, so a task can go slightly over. Set a spending limit in the console too.
- Limits are per computer: with two, twice as much can be spent.
- The panel only hands the key to its computer: it holds it in memory for a few seconds, never stores it, and then shows only its last 4 characters. It does not go to the logs or the agent's commands. Use the panel over your VPN or HTTPS. A doubtful plan reading, STOP and the other limits still stop everything.

## Automatic mode
With it, proposed runs start on their own, within the same limits. You turn it on in Ajustes (Settings) with your password; it also requires `automatico_permitido`, and it turns off with one tap. Loosening a limit, permissions an agent asks for and turning on a space still need your answer.

## Safeguards and their limits
![Reserve, STOP, isolation and approval](docs/en/protecciones.png)

| Safeguard | Limit |
|---|---|
| Weekly reserve of 30% and a cap of 80% of the 5-hour window, to begin with | Usage is read every so often: it can go slightly over before stopping |
| If the reading fails, is old or changes format, it does not start | It depends on `/usage` and Claude Code events, which may change in an update |
| It stops if it detects extra credit, or an API key you did not set up | It detects this when Claude Code reports it. Also turn off extra usage in your account |
| Hard limits in a file on the machine, outside the panel | Anyone with root on the machine can change them |
| A user without sudo or Docker, and each task inside `bwrap` | The network is not cut off: Claude needs it for the API and the MCP. The agent can read whatever is in its copy of the repo |
| A copy of the repo without a remote; delivery on a branch | The copy includes the history: if there are keys in it, the agent could see them |
| Agents that browse the web receive no repos or anything that came from them, and cannot reach your network | WebFetch can leak data in a page address: do not put keys or client data in the context |
| A closed list of tools; approving, or turning on a space or Automatic mode, is only possible in the panel | «Do not make things up» and «do not send» are also instructions: always review the result |
| STOP from the panel, the skill or a file | The task can take about 60 seconds to close |

The percentages per agent are **approximate**. Claude gives a single percentage per account, which also counts your own use. They decide whether an agent gets another task; they do not cut the one in progress.

## Your account and the terms
- Each person uses **their own account, on their own computer**, and signs in to the official Claude Code. Tlacuache does not ask for, store or share credentials. Do not use it to provide a service to other people with your subscription.
- What the agents do spends the limits of your plan.
- Anthropic states that plan limits assume ordinary, individual use. We are not aware of any confirmation that this automated use is allowed. **Review the current terms before using it**: [Claude Code legal page](https://code.claude.com/docs/en/legal-and-compliance), [consumer terms](https://www.anthropic.com/legal/consumer-terms) and [usage policy](https://www.anthropic.com/legal/aup). If in doubt, ask Anthropic.
- This is an independent project, not affiliated with Anthropic.

## Requirements
- Linux with systemd and a user with `sudo`. Windows is [in testing](#on-windows-in-testing) and only for adding computers, not for the panel.
- Docker with Compose, usable by your user.
- Claude Code installed and a subscription that includes it.
- Python 3.8 or later and these programs. On Debian and Ubuntu:
  ```sh
  sudo apt install git python3 bubblewrap socat
  ```
  `socat` is only used by agents with a terminal, such as Programador.

## Installation
Panel and watcher on the same machine. Run everything from the project folder. The scripts print their messages in Spanish; what matters is explained here.

1. **Download and build the panel.**
   ```sh
   git clone https://github.com/Mounstroya/tlacuache.git && cd tlacuache
   docker build --target final -t tlacuache-servidor:local servidor
   ```
2. **Install the watcher.** Without `--aplicar` (apply) it only shows what it would do. It creates the `agentes` user; nothing starts yet.
   ```sh
   sudo vigilante/instalacion/instalar.sh --claude "$(command -v claude)" --aplicar
   ```
3. **Start the panel.** It asks for a new password, creates the tokens, picks a free network for Docker and connects the watcher. It only opens from this machine; to also reach it from your phone, add your VPN IP: `./instalar_panel.sh IP`. Do not expose it to the internet.
   ```sh
   ./instalar_panel.sh
   ```
4. **Sign in to Claude** as the `agentes` user.
   ```sh
   sudo -u agentes env HOME=/var/lib/agentes CLAUDE_CONFIG_DIR=/var/lib/agentes/claude /opt/agentes/bin/claude auth login
   ```
5. **Check and activate.** `uso` must say `"confiable": true` (reliable). Do not continue if `revisar` marks anything as FALTA (missing); the only exception is `socat`, if you are not going to use a terminal.
   ```sh
   cd /
   sudo -u agentes python3 -I /opt/agentes/vigilante/lanzar.py uso --config /etc/agentes/config.local.json
   sudo -u agentes python3 -I /opt/agentes/vigilante/lanzar.py revisar --config /etc/agentes/config.local.json
   sudo systemctl enable --now agentes-vigilante
   cd -
   ```
   Open the address from step 3. In a few seconds it should say «Vigilante conectado» (Watcher connected).
6. **Connect Claude Code** to use `/tlacuache`. `TOKEN_ADMIN` is in `servidor/.env`: it can propose and stop runs, so treat it like a password.
   ```sh
   claude mcp add --scope user --transport http tlacuache http://127.0.0.1:8710/mcp/admin --header "Authorization: Bearer TOKEN_ADMIN"
   mkdir -p ~/.claude/skills && cp -r comando/tlacuache ~/.claude/skills/
   ```

The agents, profiles and the Consultoría team come preloaded. To give access to a repo, adjust the settings or fix a problem, see [vigilante/README.md](vigilante/README.md). To install the panel by hand, use it as an app on your phone or back it up, see [servidor/README.md](servidor/README.md). Both are in Spanish.

## First run
1. Open Claude Code again and type `/tlacuache estado`. The watcher should appear connected and the usage reading, up to date.
2. Type `/tlacuache encender` and choose only **Vendedor** at 100%, without a repo.
3. Use the assignment in [01_tres_publicaciones.json](agentes/tareas_ejemplo/01_tres_publicaciones.json), which is about a fictional product.
4. Review the proposal and approve it in the panel. Stay around for your first runs; Automatic mode is off by default.
5. Compare the delivery with the `comprobar` (to check) list in that file and answer whether it was useful.
6. Try `/tlacuache apagar` and confirm that it stops. To turn it on again, remove the STOP in the panel.

To get your drafts in English, say so in the goal of the run.

## Stop and uninstall
- **Stop the agents:** STOP in the panel or `/tlacuache apagar`.
- **Turn everything off without deleting:** `sudo systemctl disable --now agentes-vigilante` and, in `servidor/`, `docker compose down`.
- **Uninstall.** It also deletes runs, deliveries and the Claude session of the `agentes` user; first save anything you want from `/var/lib/agentes/datos/entregas`.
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

## Tests
```sh
python3 agentes/pruebas/test_definiciones.py
(cd vigilante && python3 -m unittest pruebas.test_vigilante)
python3 -m unittest discover -s integrador/pruebas
```
The server tests run in a container: see its README. The ones that join everything are in [pruebas_integracion](pruebas_integracion/README.md). None of them spends tokens.

## Support
If this project saved you some time, you can buy me a coffee:

[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-mounstroya-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://www.buymeacoffee.com/mounstroya)

## Credits and license
The watcher derives from [leftover](https://github.com/iampreetdave-max/leftover), by Preet Dave, under the MIT license. The original notice is in [vigilante/LICENSE.leftover](vigilante/LICENSE.leftover) and must be kept in copies.

Tlacuache is distributed under the MIT license; see [LICENSE](LICENSE).
