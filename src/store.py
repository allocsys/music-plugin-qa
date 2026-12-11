"""Where uploaded notes are kept: a folder on disk, or Postgres when DATABASE_URL is set.

Free Render web services lose their disk on every restart, so a folder only lasts
for a demo session. Postgres keeps the notes for good.
"""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)


class StoreError(Exception):
    """The store could not be read or written."""


class DiskStore:
    durable = False

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)

    def all(self) -> dict[str, str]:
        if not self.folder.is_dir():
            return {}
        out = {}
        for path in sorted(self.folder.glob("*.md")):
            try:
                out[path.name] = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                log.warning("Could not read uploaded note %s.", path.name)
        return out

    def put(self, name: str, text: str) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / name).write_text(text, encoding="utf-8")
        except OSError as exc:
            raise StoreError(str(exc)) from exc

    def delete(self, name: str) -> bool:
        try:
            (self.folder / name).unlink()
            return True
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise StoreError(str(exc)) from exc


class PostgresStore:
    durable = True

    def __init__(self, url: str, namespace: str = "plugin-guide"):
        self.url = url
        self.namespace = namespace
        self._ready = False

    def _connect(self):
        import psycopg  # imported here so the app runs without it when Postgres is not used

        conn = psycopg.connect(self.url, connect_timeout=10)
        if not self._ready:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS plugin_notes ("
                " namespace text NOT NULL, name text NOT NULL, body text NOT NULL,"
                " updated timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (namespace, name))")
            conn.commit()
            self._ready = True
        return conn

    def all(self) -> dict[str, str]:
        try:
            with self._connect() as conn:
                rows = conn.execute("SELECT name, body FROM plugin_notes WHERE namespace = %s ORDER BY name",
                                    (self.namespace,)).fetchall()
        except Exception as exc:
            raise StoreError(str(exc)) from exc
        return {name: body for name, body in rows}

    def put(self, name: str, text: str) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO plugin_notes (namespace, name, body) VALUES (%s, %s, %s)"
                    " ON CONFLICT (namespace, name) DO UPDATE SET body = EXCLUDED.body, updated = now()",
                    (self.namespace, name, text))
        except Exception as exc:
            raise StoreError(str(exc)) from exc

    def delete(self, name: str) -> bool:
        try:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM plugin_notes WHERE namespace = %s AND name = %s",
                                   (self.namespace, name))
                return cur.rowcount > 0
        except Exception as exc:
            raise StoreError(str(exc)) from exc
