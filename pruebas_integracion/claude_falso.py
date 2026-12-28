#!/usr/bin/env python3
"""Imita a claude dentro del aislamiento. No usa red salvo el MCP de la tarea y no gasta nada.

El uso sale de guion.json (junto a este archivo, se relee siempre). Lo que hace cada tarea viene en su
encargo, en una línea «@@ [[paso, dato...], ...]». En la ronda de un espacio viene de equipo.json: {agente: {ronda: pasos}}.
La sesión se guarda en CLAUDE_CONFIG_DIR, como la real.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

AQUI = os.path.dirname(os.path.realpath(__file__))
CASA = os.environ.get("CLAUDE_CONFIG_DIR") or os.environ["HOME"]
A = sys.argv[1:]


def di(**k):
    print(json.dumps(k), flush=True)


def guion():
    with open(os.path.join(AQUI, "guion.json")) as f:
        g = json.load(f)
    r5, r7 = g.get("reinicia_cinco"), g.get("reinicia_semana")
    ahora = time.time()
    if r5 and ahora >= r5:      # la ventana de 5 horas ya se reinició
        g["cinco"], r5 = 3, None
    if r7 and ahora >= r7:
        g["semana"], r7 = 2, None
    return g["cinco"], g["semana"], r5 or (ahora // 60 + 120) * 60, r7 or (ahora // 60 + 2880) * 60


def fecha(t):
    d = datetime.fromtimestamp(-(-t // 60) * 60, timezone.utc)
    m = ":{:02d}".format(d.minute) if d.minute else ""
    mes = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[d.month - 1]
    return "{} {}, {}{}{} (UTC)".format(mes, d.day, d.hour % 12 or 12, m, "am" if d.hour < 12 else "pm")


if A[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "planTier": "demo"}))
    sys.exit()
if "/usage" in A:
    cinco, semana, r5, r7 = guion()
    with open(os.path.join(CASA, ".claude.json"), "w") as f:
        json.dump({"cachedUsageUtilization": {"fetchedAtMs": int(time.time() * 1000)}}, f)
    di(type="result", is_error=False, num_turns=0, total_cost_usd=0, result=(
        "You are currently using your subscription to power your Claude Code usage\n\n"
        "Current session: {}% used · 3h 0m of 5h · resets {}\n"
        "Current week (all models): {}% used · day 5 of 7 · resets {}\n").format(cinco, fecha(r5), semana, fecha(r7)))
    sys.exit()

# ---- una tarea ----
entrada = sys.stdin.read()
sesiones = os.path.join(CASA, "sesiones")
os.makedirs(sesiones, exist_ok=True)
retoma = A[A.index("--resume") + 1] if "--resume" in A else None
SES = retoma or str(uuid.uuid4())
RUTA = os.path.join(sesiones, SES + ".json")
if retoma:
    if not os.path.exists(RUTA):
        print("No conversation found with session ID: " + retoma, file=sys.stderr)
        sys.exit(1)
    with open(RUTA) as f:
        E = json.load(f)
else:
    E = {"hechos": 0, "lanzamientos": 0, "diario": {}}
E["lanzamientos"] += 1
E.update(cwd=os.getcwd(), entrada=entrada, argv=A, tarea=os.path.basename(os.getcwd()))


def guardar():
    with open(RUTA + ".tmp", "w") as f:
        json.dump(E, f)
    os.replace(RUTA + ".tmp", RUTA)


def interrumpe(*_):
    guardar()
    sys.exit(130)


signal.signal(signal.SIGINT, interrumpe)
guardar()
conf = json.load(open(A[A.index("--mcp-config") + 1]))["mcpServers"]["agentes"]
TOKEN = os.environ["AGENTES_TOKEN_TAREA"]
CAB = {k: v.replace("${AGENTES_TOKEN_TAREA}", TOKEN) for k, v in conf["headers"].items()}


def rpc(metodo, params=None, url=None):
    """(código HTTP, resultado). Pasa por puente.py: el sandbox no tiene otra red."""
    cuerpo = {"jsonrpc": "2.0", "method": metodo, "params": params or {}}
    if not metodo.startswith("notifications/"):
        cuerpo["id"] = 1
    q = urllib.request.Request(url or conf["url"], data=json.dumps(cuerpo).encode(), headers=dict(CAB, **{
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-06-18"}))
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(q, timeout=10) as r:
            t = r.read().decode()
            return r.status, json.loads(t) if t.strip() else None
    except urllib.error.HTTPError as e:
        return e.code, None


estado_mcp = "failed"
try:
    if rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                          "clientInfo": {"name": "claude-falso", "version": "1"}})[0] == 200:
        rpc("notifications/initialized")
        E["diario"]["herramientas_mcp"] = sorted(t["name"] for t in rpc("tools/list")[1]["result"]["tools"])
        estado_mcp = "connected"
except OSError as e:
    E["diario"]["error_mcp"] = str(e)

di(type="system", subtype="init", apiKeySource="none", session_id=SES, claude_code_version="falso",
   permissionMode=A[A.index("--permission-mode") + 1], tools=A[A.index("--tools") + 1].split(","),
   mcp_servers=[{"name": "agentes", "status": estado_mcp}])


def limites():
    cinco, semana, r5, r7 = guion()
    di(type="rate_limit_event", rate_limit_info={"status": "allowed", "isUsingOverage": False, "unifiedWindows": {
        "five_hour": {"utilization": cinco / 100, "resetsAt": r5}, "seven_day": {"utilization": semana / 100, "resetsAt": r7}}})


def abre(h, p):
    try:
        socket.create_connection((h, p), 2).close()
        return "ABIERTO"
    except OSError:
        return "cerrado"


def intenta(f):
    try:
        f()
        return "ESCRIBIÓ"
    except OSError as e:
        return e.__class__.__name__


D, tokens = E["diario"], 0
limites()
di(type="assistant", message={"id": "m1", "usage": {"input_tokens": 10, "output_tokens": 5}})
marca = next((l[3:] for l in entrada.splitlines() if l.startswith("@@ ")), "[]")
pasos = json.loads(marca)
if os.path.exists(os.path.join(AQUI, "equipo.json")):     # quién es y en qué ronda va, como lo sabe un agente real: leyéndolo
    yo = next(l for l in entrada.splitlines() if l.endswith(" ← eres tú"))[2:].split(":")[0]
    ronda = next(l for l in entrada.splitlines() if l.startswith("OBJETIVO DEL ESPACIO")).split("RONDA ")[1]
    with open(os.path.join(AQUI, "equipo.json")) as f:
        pasos = json.load(f)[yo].get(ronda, [])
while E["hechos"] < len(pasos):
    paso, dato = pasos[E["hechos"]][0], pasos[E["hechos"]][1:]
    D.setdefault("pasos", []).append(paso)
    guardar()
    if paso == "mcp":           # herramienta, argumentos
        r = rpc("tools/call", {"name": dato[0], "arguments": dato[1]})
        D.setdefault("mcp", []).append([dato[0], r[0], r[1] and r[1].get("result")])
    elif paso == "escribe":
        os.makedirs(os.path.dirname(dato[0]) or ".", exist_ok=True)
        with open(dato[0], "w") as f:
            f.write(dato[1])
    elif paso == "commit":
        subprocess.run(["git", "add", "-A"], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["git", "commit", "-qm", dato[0]], check=True, stdout=subprocess.DEVNULL)
    elif paso == "previas":     # lo que se ve en previas/ y si se puede tocar
        D["previas"] = {os.path.relpath(os.path.join(c, n), "previas"): open(os.path.join(c, n), "rb").read().decode("utf-8", "replace")
                        for c, _, ns in os.walk("previas") for n in ns}
        D["escribir_previas"] = {k: intenta(lambda: open("previas/" + k, "a").close()) for k in D["previas"]}
        D["crear_en_previas"] = [intenta(lambda: open("previas/{}/x".format(k), "w").close()) for k in os.listdir("previas")] \
            if os.path.isdir("previas") else None
    elif paso == "mira":        # {rutas: [...], puertos: [...]}
        D["ve"] = [r for r in dato[0]["rutas"] if os.path.lexists(r)]
        D["puertos"] = {str(p): abre("127.0.0.1", p) for p in dato[0]["puertos"]}
        D["internet"] = abre("1.1.1.1", 443)
        D["interfaces"] = [l.split(":")[0].strip() for l in open("/proc/net/dev") if ":" in l]
        D["admin"] = rpc("tools/list", url=conf["url"].replace("/mcp/agente", "/mcp/admin"))[0]
    elif paso == "guarda_token":    # para comprobar desde fuera que muere con la tarea
        D["token"] = TOKEN
    elif paso == "gasta":
        tokens += dato[0]
    elif paso == "espera":      # trabaja hasta que exista el archivo junto a este programa
        while not os.path.exists(os.path.join(AQUI, dato[0])):
            limites()
            time.sleep(0.5)
    elif paso == "falla":
        guardar()
        di(type="result", is_error=True, subtype="error_during_execution", result=dato[0], num_turns=1, session_id=SES)
        sys.exit(1)
    E["hechos"] += 1
    guardar()
guardar()
di(type="result", is_error=False, subtype="success", num_turns=2, session_id=SES,
   usage={"input_tokens": 20 + tokens, "output_tokens": 10}, result="Hecho.\nRESULTADO: listo\nPREGUNTAS: ninguna")
