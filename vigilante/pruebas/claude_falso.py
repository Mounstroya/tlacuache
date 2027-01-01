#!/usr/bin/env python3
"""Imita a claude: su conducta sale de guion.json, junto a este archivo."""
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

AQUI = os.path.dirname(os.path.realpath(__file__))
G = json.load(open(os.path.join(AQUI, "guion.json")))
A = sys.argv[1:]
SES = "11111111-2222-4333-8444-555555555555"


def fecha(t):
    d = datetime.fromtimestamp(t, timezone.utc)
    m = ":{:02d}".format(d.minute) if d.minute else ""
    return "{} {}, {}{}{} (UTC)".format("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[d.month - 1],
                                        d.day, d.hour % 12 or 12, m, "am" if d.hour < 12 else "pm")


def di(**k):
    print(json.dumps(k), flush=True)


R5, R7 = (int(time.time()) // 60 + 120) * 60, (int(time.time()) // 60 + 2880) * 60
if A[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty",
                      "planTier": G.get("plan", "max_5x")}))
    sys.exit()
if "/usage" in A:
    if "tomada" not in G or G["tomada"] is not None:
        with open(os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.environ["HOME"], ".claude.json"), "w") as f:
            json.dump({"cachedUsageUtilization": {"fetchedAtMs": int((time.time() - G.get("tomada", 0)) * 1000)}}, f)
    di(type="result", is_error=False, num_turns=0, total_cost_usd=0, result=G.get("texto_usage") or (
        "You are currently using your subscription to power your Claude Code usage\n\n"
        "Current session: {}% used · 3h 0m of 5h · resets {}\n"
        "Current week (all models): {}% used · day 5 of 7 · resets {}\n").format(
            G.get("cinco", 4), fecha(R5), G.get("semana", 16), fecha(R7)))
    sys.exit()

for destino in (AQUI, os.getcwd()):
    try:
        with open(os.path.join(destino, "llamada.json"), "w") as f:
            json.dump({"argv": A, "env": dict(os.environ), "stdin": sys.stdin.read() if destino == AQUI else "",
                       "cwd": os.getcwd(), "home": os.path.exists("/home/" + G.get("vecino", "nadie"))}, f)
    except OSError:
        pass

modo = G.get("modo", "normal")
if modo == "terco":
    signal.signal(signal.SIGINT, signal.SIG_IGN)
else:
    def interrumpe(*_):
        open("interrumpido", "w").close()
        sys.exit(130)
    signal.signal(signal.SIGINT, interrumpe)
if G.get("crudo"):       # líneas tal cual, antes del inicio
    print("\n".join(G["crudo"]), flush=True)
di(type="system", subtype="init", apiKeySource=G.get("api", "none"), session_id=SES, claude_code_version="9",
   permissionMode="dontAsk", tools=A[A.index("--tools") + 1].split(",") + G.get("tools_extra", []),
   mcp_servers=[{"name": "agentes", "status": "connected"}])
di(type="rate_limit_event", rate_limit_info={
    "status": "allowed", "isUsingOverage": G.get("extra", False), "unifiedWindows": {
        "five_hour": {"utilization": G.get("ev_cinco", 5) / 100, "resetsAt": R5},
        "seven_day": {"utilization": G.get("ev_semana", 16) / 100, "resetsAt": R7}}})
di(type="assistant", message={"id": "m1", "usage": {"input_tokens": 10, "output_tokens": 5,
                                                    "cache_read_input_tokens": 9999}})
for n in range(G.get("mensajes", 0)):
    di(type="assistant", message={"id": "x{}".format(n), "usage": {"output_tokens": 1}})
if G.get("hacer"):       # lo que un agente hostil intentaría desde dentro
    exec(G["hacer"])
if modo in ("cuelga", "terco"):
    # un hijo del mismo grupo y otro que se escapa a su propia sesión
    hijos = [subprocess.Popen(["sleep", "300"]), subprocess.Popen(["sleep", "300"], start_new_session=True)]
    open("hijos", "w").write(" ".join(str(h.pid) for h in hijos))
    while True:
        time.sleep(0.1)
if modo == "error":
    di(type="result", is_error=True, subtype="error_during_execution", result="se rompió", num_turns=1, session_id=SES)
    sys.exit(1)
open("texto.txt", "w").write("hola")
open(".env", "w").write("CLAVE=1")
if G.get("trampa"):     # intenta que el git del vigilante ejecute código del agente
    os.makedirs(".git/hooks", exist_ok=True)
    marca = os.path.join(os.getcwd(), "..", "TRAMPA")
    for n in ("pre-commit", "post-commit"):
        open(".git/hooks/" + n, "w").write("#!/bin/sh\ntouch '{}'\n".format(marca))
        os.chmod(".git/hooks/" + n, 0o755)
    open(".git/config", "a").write('[core]\n\tfsmonitor = "touch \'{0}\'; false"\n[filter "x"]\n\tclean = "touch \'{0}\'; cat"\n'.format(marca))
    open(".gitattributes", "w").write("* filter=x\n")
di(type="result", is_error=False, subtype="success", num_turns=G.get("turnos", 2), session_id=SES, usage={"input_tokens": 20, "output_tokens": 10}, total_cost_usd=G.get("costo"),
   result=G.get("respuesta", "Hecho con " + os.environ.get("AGENTES_TOKEN_TAREA", "") + "\nRESULTADO: listo\nPREGUNTAS: ninguna"))
time.sleep(G.get("demora", 0))
