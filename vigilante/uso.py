"""Lectura del uso del plan, sin gastar tokens. Ante cualquier duda, la lectura no es confiable.

Derivado de leftover (MIT, (c) su autor original; aviso completo en LICENSE.leftover).
"""
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import proceso

MESES = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
FECHA = r"resets ([A-Z][a-z]{2}) (\d{1,2}),(?: (20\d{2}),)? (\d{1,2})(?::(\d{2}))?(am|pm) \(UTC\)"   # el año sale solo si es otro
RE_SESION = re.compile(r"Current session: (\d{1,3})% used · (?:(?:(\d)h(?: (\d{1,2})m)?|(\d{1,2})m) of 5h · )?" + FECHA)   # recién abierta la ventana no dice cuánto lleva
RE_SEMANA = re.compile(r"Current week \(all models\): (\d{1,3})% used · (?:day ([1-7]) of 7 · )?" + FECHA)   # recién abierta la semana no dice el día
LINEA_PLAN = "You are currently using your subscription to power your Claude Code usage"
DISCREPANCIA_MAX = 3.0
VENTANA_COMPARACION = 120   # segundos entre dos lecturas para que tenga sentido compararlas
TOLERANCIA_REINICIO = 300
SALTO_RELOJ = 30


class LecturaInvalida(Exception):
    """El formato no es el conocido: no se adivina."""


class LecturaFallida(Exception):
    """No se pudo consultar (tiempo agotado, proceso caído)."""


def _reinicio(mes, dia, dicho, hora, minuto, ampm, ahora, horizonte):
    h, m = int(hora), int(minuto or 0)
    if mes not in MESES or not 1 <= h <= 12 or m > 59:
        raise LecturaInvalida("fecha de reinicio desconocida")
    h = h % 12 + (12 if ampm == "pm" else 0)
    base = datetime.fromtimestamp(ahora, timezone.utc).year
    for anio in (int(dicho),) if dicho else (base, base + 1):
        try:
            t = datetime(anio, MESES[mes], int(dia), h, m, tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
        if ahora - 60 <= t <= ahora + horizonte:
            return int(t)
    raise LecturaInvalida("el reinicio cae fuera de la ventana esperada")


def _ventana(lineas, prefijo, patron, ahora, horizonte):
    halladas = [l for l in lineas if l.startswith(prefijo)]
    if len(halladas) != 1:
        raise LecturaInvalida("se esperaba una línea «{}» y hay {}".format(prefijo, len(halladas)))
    if halladas[0] == prefijo + " 0% used":   # sin ventana abierta no hay reinicio que mostrar
        return {"usado": 0.0, "reinicia": None}
    m = patron.fullmatch(halladas[0])
    if not m or int(m.group(1)) > 100:
        raise LecturaInvalida("formato desconocido en «{}»".format(prefijo))
    return {"usado": float(m.group(1)), "reinicia": _reinicio(*m.groups()[-6:], ahora=ahora, horizonte=horizonte)}


def analizar_usage(salida, ahora):
    """Analiza el JSON de `claude -p "/usage" --output-format json`."""
    try:
        o = json.loads(salida)
    except ValueError:
        raise LecturaInvalida("la salida no es JSON")
    if not isinstance(o, dict) or o.get("type") != "result" or o.get("is_error") is not False \
            or not isinstance(o.get("result"), str):
        raise LecturaInvalida("el JSON no es un resultado correcto")
    if o.get("total_cost_usd") != 0 or o.get("num_turns") != 0:
        raise LecturaInvalida("la lectura no salió gratis; se deja de consultar")
    lineas = [l.strip() for l in o["result"].splitlines()]
    if LINEA_PLAN not in lineas:
        raise LecturaInvalida("Claude Code no confirma que use la suscripción")
    return {"cinco_horas": _ventana(lineas, "Current session:", RE_SESION, ahora, 5 * 3600 + 600),
            "semanal": _ventana(lineas, "Current week (all models):", RE_SEMANA, ahora, 7 * 86400 + 3600)}


def analizar_evento(info):
    """Analiza rate_limit_info de un evento rate_limit_event."""
    if not isinstance(info, dict) or not isinstance(info.get("unifiedWindows"), dict):
        raise LecturaInvalida("evento de límites sin unifiedWindows")
    extra = info.get("isUsingOverage", False)
    if not isinstance(extra, bool):
        raise LecturaInvalida("isUsingOverage no es booleano")
    r = {"uso_extra": extra, "rechazado": info.get("status") == "rejected"}
    for nuestra, suya in (("cinco_horas", "five_hour"), ("semanal", "seven_day")):
        v = info["unifiedWindows"].get(suya)
        if not isinstance(v, dict):
            raise LecturaInvalida("evento de límites sin " + suya)
        u, t = v.get("utilization"), v.get("resetsAt")
        for n in (u, t):
            if isinstance(n, bool) or not isinstance(n, (int, float)):
                raise LecturaInvalida("evento de límites con valores raros")
        if not 0 <= u <= 2 or not 1e9 < t < 1e10:   # en milisegundos u otra unidad: no se adivina
            raise LecturaInvalida("evento de límites fuera de rango")
        r[nuestra] = {"usado": round(u * 100, 2), "reinicia": int(t)}
    return r


class Medidor:
    """Junta las dos fuentes y decide si la lectura es confiable."""

    def __init__(self, cfg, reloj=time.time):
        self.cfg, self.reloj = cfg, reloj
        self.fijo = time.monotonic if reloj is time.time else reloj     # no cambia si ajustan la hora
        self.desfase = 0
        self.candado, self.turno = threading.RLock(), threading.Lock()
        self.consulta = self.evento = None          # (momento, datos)
        self.error_consulta = "todavía no hay lectura"
        self.error_evento = None
        self.plan, self.plan_leido = None, 0
        self.ultimo_intento = 0

    def _claude(self, *args):
        rc, salida = proceso.ejecutar_corto([proceso.ruta_claude(self.cfg)] + list(args),
                                            proceso.entorno_limpio(self.cfg), 60, self.cfg["carpeta_datos"])
        if rc != 0:
            raise LecturaFallida("claude terminó con código {}".format(rc))
        return salida

    def _leer_plan(self):
        try:
            o = json.loads(self._claude("auth", "status"))
        except ValueError:
            raise LecturaInvalida("auth status no devolvió JSON")
        if not isinstance(o, dict) or o.get("loggedIn") is not True or o.get("authMethod") != "claude.ai" \
                or o.get("apiProvider") != "firstParty" or not isinstance(o.get("planTier"), str):
            raise LecturaInvalida("la sesión de Claude no es la de una suscripción")
        return o["planTier"]

    def _tomada_en(self):
        """Hora real del dato que mostró /usage.

        Si no hay red, /usage repite sin avisar lo último que guardó: medido con más de 10 minutos de
        atraso. La hora verdadera solo está en el archivo de estado de Claude Code."""
        ruta = Path(self.cfg.get("carpeta_claude") or os.path.expanduser("~"), ".claude.json")
        try:
            ms = json.loads(ruta.read_text(encoding="utf-8"))["cachedUsageUtilization"]["fetchedAtMs"]
        except OSError as e:
            raise LecturaFallida("no se pudo leer la hora de la lectura: {}".format(e))
        except (ValueError, KeyError, TypeError):
            raise LecturaInvalida("Claude Code no dice de cuándo es la lectura")
        if isinstance(ms, bool) or not isinstance(ms, (int, float)) or not 1e12 < ms < 1e13:
            raise LecturaInvalida("la hora de la lectura tiene un formato desconocido")
        return ms / 1000

    def leer(self):
        """Consulta /usage. Devuelve True si salió bien."""
        with self.turno:
            self.ultimo_intento = self.reloj()
            try:
                if not self.plan or self.reloj() - self.plan_leido > 3600:
                    plan = self._leer_plan()
                    with self.candado:
                        self.plan, self.plan_leido = plan, self.reloj()
                inicio, fijo = self.reloj(), self.fijo()
                datos = analizar_usage(self._claude("-p", "/usage", "--output-format", "json",
                                                    "--no-session-persistence", "--restricted",
                                                    "--setting-sources", "", "--strict-mcp-config"), inicio)
                tomada = self._tomada_en()
            except LecturaInvalida as e:
                with self.candado:   # formato desconocido: lo anterior tampoco se usa
                    self.consulta, self.error_consulta, self.plan = None, str(e), None
                return False
            except (LecturaFallida, OSError, subprocess.SubprocessError) as e:
                with self.candado:   # falla pasajera: la lectura previa vale hasta caducar
                    self.error_consulta = "no se pudo consultar: {}".format(e)
                return False
            with self.candado:
                self.consulta, self.error_consulta = (min(inicio, tomada), datos), None
                self.desfase = inicio - fijo
            return True

    def recibir_evento(self, info):
        with self.candado:
            try:
                self.evento, self.error_evento = (self.reloj(), analizar_evento(info)), None
            except LecturaInvalida as e:
                self.error_evento = (self.reloj(), str(e))

    def edad(self):
        with self.candado:
            return self.reloj() - self.consulta[0] if self.consulta else float("inf")

    def uso(self, lectura_max):
        """Devuelve (uso según el contrato, motivo por el que no es confiable o None)."""
        with self.candado:
            ahora, motivo = self.reloj(), None
            c = self.consulta if self.consulta and 0 <= ahora - self.consulta[0] <= lectura_max else None
            e = self.evento if self.evento and 0 <= ahora - self.evento[0] <= lectura_max else None
            if not c:
                motivo = self.error_consulta or "la lectura tiene más de {} s".format(int(lectura_max))
            if self.error_evento and ahora - self.error_evento[0] <= lectura_max:
                motivo = motivo or self.error_evento[1]
            if c and abs(ahora - self.fijo() - self.desfase) > SALTO_RELOJ:
                motivo = motivo or "cambió la hora del equipo y falta una lectura nueva"
            r = {"leido_en": int(self.consulta[0]) if self.consulta else None, "plan": self.plan,
                 "fuente": "+".join(n for n, f in (("usage", c), ("evento", e)) if f) or "ninguna",
                 "uso_extra": bool(e and e[1]["uso_extra"])}
            for v in ("cinco_horas", "semanal"):
                # una ventana ya reiniciada no dice nada de la nueva
                vivas = [(t, d[v]) for t, d in filter(None, (c, e))
                         if d[v]["reinicia"] is None or d[v]["reinicia"] > ahora]
                if not vivas:
                    r[v] = {"usado": None, "reinicia": None}
                    motivo = motivo or "la ventana ya se reinició y falta una lectura nueva"
                    continue
                if len(vivas) == 2 and abs(vivas[0][0] - vivas[1][0]) <= VENTANA_COMPARACION:
                    a, b = vivas[0][1], vivas[1][1]
                    if abs(a["usado"] - b["usado"]) > DISCREPANCIA_MAX:
                        motivo = motivo or "las dos fuentes difieren más de 3 puntos"
                    if a["reinicia"] and b["reinicia"] and abs(a["reinicia"] - b["reinicia"]) > TOLERANCIA_REINICIO:
                        motivo = motivo or "las dos fuentes no coinciden en el reinicio"
                r[v] = {"usado": max(d["usado"] for _, d in vivas),
                        "reinicia": next((d["reinicia"] for _, d in vivas if d["reinicia"]), None)}
            if not self.plan:
                motivo = motivo or "no se pudo confirmar el plan"
            if e and e[1]["rechazado"]:
                motivo = motivo or "Claude rechazó la petición por límite de uso"
            r["confiable"] = motivo is None
            return r, motivo


def motivo_de_tope(uso, motivo, topes):
    """None si se puede trabajar. No hay excepción por reinicio cercano."""
    if uso["uso_extra"]:
        return "uso_extra", "La cuenta está usando crédito extra"
    if not uso["confiable"]:
        return "lectura", "Lectura no confiable: {}".format(motivo)
    if uso["cinco_horas"]["usado"] >= topes["tope_cinco_horas"]:
        return "tope", "Ventana de 5 horas en {:g}% (tope {:g}%)".format(
            uso["cinco_horas"]["usado"], topes["tope_cinco_horas"])
    if uso["semanal"]["usado"] >= 100 - topes["reserva_semanal"]:
        return "tope", "Semana en {:g}% (reserva {:g}%)".format(
            uso["semanal"]["usado"], topes["reserva_semanal"])
    return None
