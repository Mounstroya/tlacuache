"""Textos en dos idiomas. Los catálogos están en servidor/textos y los comparte el panel.

En la base se guarda siempre la frase en español. Al leerla para el panel se compara con las plantillas `servidor.*` y va al
lado, en `<campo>_t`, como {clave, datos}: así también se traducen los registros viejos y lo que manda el vigilante. Una frase
que no se conoce lleva null y se muestra tal cual. Lo que escribió una persona o un agente no se busca aquí."""
import json
import re
from functools import lru_cache
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent / "textos"
IDIOMAS = ("es", "en")
TEXTOS = {i: json.loads((CARPETA / f"{i}.json").read_text("utf-8")) for i in IDIOMAS}
DATO = re.compile(r"\{(\w+)\}")
MAX_FRASE = 4500

# Pedazos que solo valen dentro de otra frase o en un campo concreto: sueltos no se reconocen.
GRUPOS = ("campo", "estado", "que", "nombre", "titulo", "evento", "integrador")
# Datos que pueden ser a su vez una frase del sistema, y en qué grupo se busca.
ANIDADOS = {"motivo": "", "campo": "campo", "estado": "estado", "que": "que", "permitidos": "que", "titulo": "titulo"}
_NUMERO = r"-?\d+(?:[.,]\d+)?"
PATRONES = {**dict.fromkeys(("n", "ronda", "corrida", "minimo", "maximo", "tope", "usado", "minutos", "segundos", "codigo", "suma",
                             "promedio", "libre"), _NUMERO),
            "estado": r"[a-z_]+", "campo": r"[^.:«»]{1,60}", "hora": r"\d\d:\d\d", "desde": r"\d\d:\d\d", "hasta": r"\d\d:\d\d",
            "motivo": r".*?", "tarea": r"[\w-]+", "entrega": r"[\w-]+"}


# ---------------------------------------------------------------- escribir

def t(idioma, clave, datos=None):
    """La frase en ese idioma; si le falta, en español. Un dato puede ser otro {clave, datos}."""
    datos = datos or {}

    def poner(m):
        v = datos.get(m[1], m[0])
        return t(idioma, v["clave"], v.get("datos")) if isinstance(v, dict) else str(v)
    return DATO.sub(poner, TEXTOS.get(idioma, {}).get(clave) or TEXTOS["es"].get(clave, clave))


def plural(n):
    return "uno" if n == 1 else "otros"


# ---------------------------------------------------------------- reconocer

def _grupo(clave):
    parte = clave.split(".")[1]
    return parte if parte in GRUPOS else ""


def _patron(plantilla):
    partes, fin = [], 0
    for m in DATO.finditer(plantilla):
        partes += [re.escape(plantilla[fin:m.start()]), f"(?P<{m[1]}>{PATRONES.get(m[1], '.+?')})"]
        fin = m.end()
    return re.compile("".join(partes) + re.escape(plantilla[fin:]), re.S)


def _indice():
    """{grupo: (frases exactas, [(clave, patrón)])}. Primero las plantillas con más texto fijo: son las más precisas."""
    r = {g: ({}, []) for g in ("", *GRUPOS)}
    for clave, frase in TEXTOS["es"].items():
        if clave.startswith("servidor."):
            exactas, patrones = r[_grupo(clave)]
            if DATO.search(frase):
                patrones.append((clave, frase))
            else:
                exactas[frase] = clave
    return {g: (exactas, [(c, _patron(f)) for c, f in sorted(patrones, key=lambda x: -len(DATO.sub("", x[1])))])
            for g, (exactas, patrones) in r.items()}


_INDICE = _indice()


@lru_cache(4096)
def _buscar(texto, grupo):
    exactas, patrones = _INDICE[grupo]
    if texto in exactas:
        return {"clave": exactas[texto], "datos": {}}
    for clave, patron in patrones:
        m = patron.fullmatch(texto)
        if m:
            return {"clave": clave, "datos": {k: _anidado(k, v) or v for k, v in m.groupdict().items()}}
    return None


def _anidado(nombre, valor):
    if nombre not in ANIDADOS:
        return None
    return _buscar(valor, ANIDADOS[nombre]) or (_varias(valor) if nombre == "motivo" else None)


def _varias(texto):
    """Frases seguidas, por ejemplo las razones de un cambio. Si una no se conoce, ninguna."""
    partes = re.split(r"(?<=\.) ", texto)
    van = [_buscar(p, "") for p in partes] if 1 < len(partes) <= 20 else [None]
    if not all(van):
        return None
    r = van.pop()
    while van:
        r = {"clave": "comun.juntar", "datos": {"a": van.pop(), "b": r}}
    return r


def reconocer(texto, *grupos):
    """{clave, datos} de una frase del sistema, o None si no se conoce. Sin grupos, se busca entre las frases completas."""
    if not isinstance(texto, str) or not texto or len(texto) > MAX_FRASE:
        return None
    return next((r for g in grupos or ("",) if (r := _buscar(texto, g))), None)


# ---------------------------------------------------------------- respuestas del panel

SIEMPRE = ("motivo", "error", "situacion", "no_arreglable", "explicacion", "como_se_ordena", "nota")
INTACTOS = ("config", "resumen", "acepta")     # guardado tal cual, o con su propio formato
DE_AGENTE = ("avance", "pedido", "entrega")    # eventos cuyo texto escribió un agente


def _titulo(x):
    """El título de una tarjeta que escribió un agente, o el encargo de una rama, no se traducen."""
    if "url" in x or "arreglable" in x and x.get("tipo") not in ("cambio", "resultado"):
        return None
    return reconocer(x["titulo"], "titulo")


def _texto(x):
    if "actor" in x:
        return None if x.get("tipo") in DE_AGENTE else reconocer(x["texto"], "", "evento", "titulo")
    return reconocer(x["texto"]) if x.get("tipo") == "sistema" else None


def _tiene_nombre(x):
    """Tipos de trabajo, ramas, computadoras y dispositivos. El nombre de un agente o de un espacio lo pone la persona."""
    return set(x) == {"id", "nombre"} or any(k in x for k in ("url", "trabaja_en", "ultimo_ok"))


def anotar(x):
    """Copia de una respuesta con `<campo>_t` junto a cada campo que lleva una frase del sistema."""
    if isinstance(x, (list, tuple)):
        return [anotar(v) for v in x]
    if not isinstance(x, dict):
        return x
    r = {k: v if k in INTACTOS or k == "espera_a" else anotar(v) for k, v in x.items()}
    for k in SIEMPRE:
        if k in x:
            r[k + "_t"] = reconocer(x[k])
    if "titulo" in x:
        r["titulo_t"] = _titulo(x)
    if "objetivo" in x and "coordinador" not in x:
        r["objetivo_t"] = reconocer(x["objetivo"], "titulo")
    if "texto" in x and ("actor" in x or "autor" in x):
        r["texto_t"] = _texto(x)
    if "nombre" in x and _tiene_nombre(x):
        r["nombre_t"] = reconocer(x["nombre"], "nombre")
    if "url" in x and "detalle" in x:       # lo que contestó el integrador; la salida de las pruebas queda igual
        r["detalle_t"] = reconocer(x["detalle"], "integrador")
    if isinstance(x.get("equipo"), str):
        r["equipo_t"] = reconocer(x["equipo"], "nombre")
    if isinstance(x.get("razones"), list):
        r["razones_t"] = [reconocer(v) for v in x["razones"]]
    if "trabaja_en" in x:
        r["trabaja_en_t"] = [reconocer(v, "titulo") for v in x["trabaja_en"]]
    if "espera_a" in x:
        r["espera_a_t"] = [reconocer(v["titulo"], "titulo") for v in x["espera_a"]]
    return r


def error(detalle, clave=None):
    """Cuerpo de un error del panel. `detail` y `clave` son los de siempre; `mensaje` es lo que se puede traducir."""
    return {"detail": detalle, "clave": clave, "mensaje": reconocer(detalle)}
