"""SQLite en modo WAL. Una conexión por operación; las escrituras toman el candado desde el inicio."""
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ajustes(clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agentes(
  id TEXT PRIMARY KEY, nombre TEXT NOT NULL, descripcion TEXT NOT NULL DEFAULT '',
  instrucciones TEXT NOT NULL, modelo TEXT NOT NULL, herramientas TEXT NOT NULL,
  max_turnos INTEGER NOT NULL, max_minutos INTEGER NOT NULL, activo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS perfiles(
  id TEXT PRIMARY KEY, nombre TEXT NOT NULL, descripcion TEXT NOT NULL DEFAULT '',
  agentes TEXT NOT NULL, activo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS repos(
  nombre TEXT PRIMARY KEY, activo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS corridas(
  id INTEGER PRIMARY KEY AUTOINCREMENT, objetivo TEXT NOT NULL, perfil TEXT NOT NULL,
  estado TEXT NOT NULL CHECK(estado IN
    ('borrador','propuesta','aprobada','corriendo','pausada','detenida','terminada','fallida')),
  config TEXT NOT NULL, origen TEXT NOT NULL, repetida_de INTEGER, motivo TEXT NOT NULL DEFAULT '',
  creada INTEGER NOT NULL, aprobada INTEGER, activada INTEGER,
  iniciada INTEGER, terminada INTEGER, sirvio TEXT, comentario TEXT, espacio_id INTEGER);
CREATE TABLE IF NOT EXISTS tareas(
  id INTEGER PRIMARY KEY AUTOINCREMENT, corrida_id INTEGER NOT NULL REFERENCES corridas(id),
  orden INTEGER NOT NULL, agente TEXT NOT NULL, titulo TEXT NOT NULL, encargo TEXT NOT NULL DEFAULT '',
  rol TEXT NOT NULL, modelo TEXT NOT NULL, herramientas TEXT NOT NULL, repo TEXT,
  max_turnos INTEGER NOT NULL, max_minutos INTEGER NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente' CHECK(estado IN
    ('pendiente','corriendo','pausada','terminada','fallida','cancelada')),
  sesion_id TEXT, token_hash TEXT UNIQUE, token_caduca INTEGER, entregas INTEGER NOT NULL DEFAULT 0,
  uso_antes TEXT, uso_despues TEXT, consumo_semanal REAL NOT NULL DEFAULT 0,
  previo TEXT NOT NULL DEFAULT '{}', despues_de TEXT,
  tokens INTEGER NOT NULL DEFAULT 0, turnos INTEGER NOT NULL DEFAULT 0, minutos REAL NOT NULL DEFAULT 0,
  entrega TEXT, resultado TEXT, rama TEXT, archivos TEXT NOT NULL DEFAULT '[]', error TEXT,
  calificacion INTEGER CHECK(calificacion BETWEEN 1 AND 5), comentario TEXT NOT NULL DEFAULT '',
  creada INTEGER NOT NULL, iniciada INTEGER, terminada INTEGER, memoria TEXT, commit_base TEXT, hallazgos TEXT,
  coordina TEXT);
CREATE INDEX IF NOT EXISTS tareas_corrida ON tareas(corrida_id, orden);
CREATE TABLE IF NOT EXISTS notas(
  id INTEGER PRIMARY KEY AUTOINCREMENT, corrida_id INTEGER NOT NULL, tarea_id INTEGER NOT NULL,
  agente TEXT NOT NULL, texto TEXT NOT NULL, creada INTEGER NOT NULL, para TEXT);
CREATE TABLE IF NOT EXISTS pedidos(
  id INTEGER PRIMARY KEY AUTOINCREMENT, corrida_id INTEGER NOT NULL, tarea_id INTEGER NOT NULL,
  agente TEXT NOT NULL, texto TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente' CHECK(estado IN ('pendiente','aprobado','rechazado')),
  respuesta TEXT NOT NULL DEFAULT '', creado INTEGER NOT NULL, resuelto INTEGER);
CREATE TABLE IF NOT EXISTS cambios(
  id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL, cambio TEXT NOT NULL, resumen TEXT NOT NULL,
  razones TEXT NOT NULL, codigo_hash TEXT UNIQUE, caduca INTEGER,
  estado TEXT NOT NULL CHECK(estado IN ('previsualizado','espera_panel','aplicado','rechazado','caducado')),
  creado INTEGER NOT NULL, resuelto INTEGER);
CREATE TABLE IF NOT EXISTS eventos(
  id INTEGER PRIMARY KEY AUTOINCREMENT, corrida_id INTEGER, tarea_id INTEGER, actor TEXT NOT NULL,
  tipo TEXT NOT NULL, texto TEXT NOT NULL DEFAULT '', creado INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS eventos_corrida ON eventos(corrida_id, id);
CREATE TABLE IF NOT EXISTS eventos_vistos(
  evento_id TEXT PRIMARY KEY, tarea_id INTEGER NOT NULL, respuesta TEXT NOT NULL, creado INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sesiones(
  token_hash TEXT PRIMARY KEY, csrf TEXT NOT NULL, creada INTEGER NOT NULL, vista INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dispositivos(
  id INTEGER PRIMARY KEY AUTOINCREMENT, endpoint TEXT NOT NULL UNIQUE, p256dh TEXT NOT NULL, auth TEXT NOT NULL,
  nombre TEXT NOT NULL, creado INTEGER NOT NULL, ultimo_ok INTEGER, fallos INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS hallazgos(
  id INTEGER PRIMARY KEY AUTOINCREMENT, corrida_id INTEGER NOT NULL, tarea_id INTEGER NOT NULL, agente TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK(tipo IN ('problema','idea','publicacion','cambio','resultado')),
  titulo TEXT NOT NULL, detalle TEXT NOT NULL DEFAULT '', gravedad TEXT NOT NULL DEFAULT '', lugar TEXT NOT NULL DEFAULT '',
  medio TEXT NOT NULL DEFAULT '', texto TEXT NOT NULL DEFAULT '', repo TEXT,
  estado TEXT NOT NULL DEFAULT 'nuevo' CHECK(estado IN
    ('nuevo','usado','descartado','arreglando','por_programar','programado')),
  nota TEXT NOT NULL DEFAULT '', corrida_arreglo INTEGER, creado INTEGER NOT NULL, resuelto INTEGER);
CREATE INDEX IF NOT EXISTS hallazgos_estado ON hallazgos(estado, id);
CREATE INDEX IF NOT EXISTS hallazgos_corrida ON hallazgos(corrida_id);
CREATE TABLE IF NOT EXISTS lecturas(
  momento INTEGER PRIMARY KEY, semanal REAL NOT NULL, cinco REAL NOT NULL, reinicia REAL, reinicia_cinco REAL,
  corriendo INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS repeticiones(
  corrida_id INTEGER PRIMARY KEY REFERENCES corridas(id), dias TEXT NOT NULL, hora TEXT NOT NULL, ultima TEXT,
  motivo TEXT NOT NULL DEFAULT '', creada INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS espacios(
  id INTEGER PRIMARY KEY AUTOINCREMENT, config TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'apagado' CHECK(estado IN ('apagado','encendido','pausa')),
  motivo TEXT NOT NULL DEFAULT '', pausa_hasta INTEGER, aprobado TEXT, encendido INTEGER, tablero TEXT NOT NULL DEFAULT '',
  tablero_en INTEGER, rondas INTEGER NOT NULL DEFAULT 0, vacias INTEGER NOT NULL DEFAULT 0, fallas INTEGER NOT NULL DEFAULT 0,
  creado INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS mensajes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, espacio_id INTEGER NOT NULL REFERENCES espacios(id), corrida_id INTEGER, tarea_id INTEGER,
  tipo TEXT NOT NULL CHECK(tipo IN ('persona','nota','encargo','entrega','sistema')),
  autor TEXT NOT NULL, para TEXT, texto TEXT NOT NULL, creado INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS mensajes_espacio ON mensajes(espacio_id, id);
CREATE TABLE IF NOT EXISTS integraciones(
  tarea_id INTEGER PRIMARY KEY REFERENCES tareas(id), espacio_id INTEGER NOT NULL, repo TEXT NOT NULL, rama TEXT NOT NULL,
  modo TEXT NOT NULL CHECK(modo IN ('pr','unir')),
  estado TEXT NOT NULL CHECK(estado IN ('pendiente','abierto','unido','cerrado','choque','pruebas','rechazado','sin_cambios')),
  url TEXT, detalle TEXT NOT NULL DEFAULT '', creada INTEGER NOT NULL, actualizada INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS integraciones_espacio ON integraciones(espacio_id, estado);
CREATE TABLE IF NOT EXISTS equipos(
  id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, creado INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS entregas_guardadas(
  tarea_id INTEGER PRIMARY KEY, equipo INTEGER NOT NULL, sha256 TEXT NOT NULL, tam INTEGER NOT NULL, creada INTEGER NOT NULL,
  traida INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS repos_guardados(
  nombre TEXT PRIMARY KEY, commit_ TEXT NOT NULL, sha256 TEXT NOT NULL, tam INTEGER NOT NULL, creado INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS intentos(id INTEGER PRIMARY KEY AUTOINCREMENT, ip TEXT NOT NULL, creado INTEGER NOT NULL);
"""

COLUMNAS = {"tareas": ("despues_de", "memoria", "commit_base", "hallazgos", "coordina", "equipo INTEGER NOT NULL DEFAULT 0"),
            "corridas": ("sirvio", "comentario", "espacio_id INTEGER", "carril INTEGER NOT NULL DEFAULT 0"), "notas": ("para",),
            "hallazgos": ("neutra INTEGER NOT NULL DEFAULT 0",), "dispositivos": ("idioma TEXT NOT NULL DEFAULT 'es'",)}  # sin tipo es TEXT
LIMITES_INICIALES = {"reserva_semanal": 30, "tope_cinco_horas": 80, "max_turnos": 60,
                     "max_minutos": 45, "tope_notas": 20}


def ahora() -> int:
    return int(time.time())


class Base:
    def __init__(self, carpeta: str):
        Path(carpeta).mkdir(parents=True, exist_ok=True)
        self.ruta = os.path.join(carpeta, "agentes.db")
        con = self._abrir()
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(ESQUEMA)
            for tabla, columnas in COLUMNAS.items():  # una base anterior se actualiza sola
                hay = {f["name"] for f in con.execute(f"PRAGMA table_info({tabla})")}
                for columna in columnas:
                    if columna.split()[0] not in hay:
                        con.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna if ' ' in columna else columna + ' TEXT'}")
        finally:
            con.close()
        with self.escribir() as con:
            self._sembrar(con)
            if ajuste(con, "modo") == "automatico" and not ajuste(con, "automatico"):
                guardar_ajuste(con, "modo", "manual")  # se guardó cuando no hacía nada: la persona no aprobó lo que hace hoy

    def _abrir(self):
        con = sqlite3.connect(self.ruta, timeout=10, isolation_level=None, check_same_thread=False)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA synchronous=NORMAL")
        return con

    @contextmanager
    def leer(self):
        con = self._abrir()
        try:
            con.execute("BEGIN")
            yield con
        finally:
            con.close()

    @contextmanager
    def escribir(self):
        con = self._abrir()
        try:
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def _sembrar(self, con):
        """Solo la primera vez: después manda lo que haya en la base."""
        if ajuste(con, "sembrada"):
            return
        semilla = json.loads((Path(__file__).parent / "semilla.json").read_text("utf-8"))
        for a in semilla["agentes"]:
            con.execute("INSERT INTO agentes VALUES(?,?,?,?,?,?,?,?,1)", (
                a["id"], a["nombre"], a["descripcion"], a["instrucciones"], a["modelo"],
                json.dumps(a["herramientas"], ensure_ascii=False), a["max_turnos"], a["max_minutos"]))
        for p in semilla["perfiles"]:
            con.execute("INSERT INTO perfiles VALUES(?,?,?,?,1)", (
                p["id"], p["nombre"], p["descripcion"], json.dumps(p["agentes"], ensure_ascii=False)))
        guardar_ajuste(con, "limites", LIMITES_INICIALES)
        guardar_ajuste(con, "modo", "manual")
        guardar_ajuste(con, "horario", None)
        guardar_ajuste(con, "sembrada", True)


def ajuste(con, clave, defecto=None):
    f = con.execute("SELECT valor FROM ajustes WHERE clave=?", (clave,)).fetchone()
    return json.loads(f["valor"]) if f else defecto


def guardar_ajuste(con, clave, valor):
    con.execute("INSERT INTO ajustes VALUES(?,?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
                (clave, json.dumps(valor, ensure_ascii=False)))


def registrar(con, actor, tipo, texto="", corrida_id=None, tarea_id=None):
    con.execute("INSERT INTO eventos(corrida_id,tarea_id,actor,tipo,texto,creado) VALUES(?,?,?,?,?,?)",
                (corrida_id, tarea_id, actor, tipo, str(texto)[:4000], ahora()))
