"""Persistencia local con SQLite: predicciones, evaluación y noticias.

`conn()` devuelve una conexión que se cierra sola al salir del `with`. Así no
quedan ficheros bloqueados ni conexiones abiertas.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, scope TEXT, fuel TEXT,
  horizon INTEGER, lam REAL, mape REAL, mae REAL, dir_acc REAL, coverage REAL,
  skill REAL, n INTEGER, version TEXT
);
CREATE TABLE IF NOT EXISTS predictions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, scope TEXT, fuel TEXT,
  horizon INTEGER, base_date TEXT, target_date TEXT, base_price REAL,
  yhat REAL, lo REAL, hi REAL, direction TEXT, news_adj REAL, news_score REAL,
  version TEXT, actual REAL, err REAL, resolved_at TEXT,
  UNIQUE(scope, fuel, horizon, base_date)
);
CREATE TABLE IF NOT EXISTS news (
  id INTEGER PRIMARY KEY AUTOINCREMENT, fetched_at TEXT, published_at TEXT,
  title TEXT, link TEXT, source TEXT, score REAL, tags TEXT,
  UNIQUE(title)
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


class _Conn(sqlite3.Connection):
    """Conexión que confirma, cierra y nunca deja el fichero bloqueado."""

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.commit()
            else:
                self.rollback()
        finally:
            self.close()
        return False


def conn() -> _Conn:
    c = sqlite3.connect(DB_PATH, timeout=30, factory=_Conn)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def set_meta(c: sqlite3.Connection, k: str, v: str) -> None:
    c.execute("INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))


def get_meta(c: sqlite3.Connection, k: str, default: str | None = None) -> str | None:
    row = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return row["v"] if row else default
