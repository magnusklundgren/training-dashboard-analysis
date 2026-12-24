"""SQLite storage. Every row keeps the JSON that Intervals.icu sent."""
import contextlib
import datetime as dt
import json
import os
import sqlite3

KINDS = ("activities", "wellness", "events", "power", "pace", "settings")
SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (kind TEXT, id TEXT, day TEXT, body TEXT NOT NULL, PRIMARY KEY (kind, id));
CREATE INDEX IF NOT EXISTS docs_day ON docs (kind, day);
CREATE TABLE IF NOT EXISTS streams (id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS syncs (id INTEGER PRIMARY KEY, at TEXT NOT NULL, full INTEGER NOT NULL, ok INTEGER NOT NULL, note TEXT NOT NULL);
"""


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, path):
        self.path = path
        with self._open() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
        os.chmod(path, 0o600)

    @contextlib.contextmanager
    def _open(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:  # one transaction: all of it or none of it
                yield db
        finally:
            db.close()

    def replace(self, rows, since, full, note):
        """Swap in fetched data from `since` on. rows: {kind: [(id, day, dict)]}"""
        with self._open() as db:
            for kind, items in rows.items():
                if full or kind == "settings":
                    db.execute("DELETE FROM docs WHERE kind = ?", (kind,))
                else:
                    db.execute("DELETE FROM docs WHERE kind = ? AND day >= ?", (kind, since))
                db.executemany("INSERT OR REPLACE INTO docs VALUES (?, ?, ?, ?)",
                               [(kind, str(i), day, json.dumps(body)) for i, day, body in items])
            # An edited activity may have new streams, so recent ones are fetched again when opened.
            db.execute("DELETE FROM streams WHERE id IN (SELECT id FROM docs WHERE kind = 'activities' AND day >= ?)", (since,))
            db.execute("INSERT INTO syncs (at, full, ok, note) VALUES (?, ?, 1, ?)", (now(), full, note))

    def failed(self, note):
        with self._open() as db:
            db.execute("INSERT INTO syncs (at, full, ok, note) VALUES (?, 0, 0, ?)", (now(), note))

    def read(self):
        out = {k: [] for k in KINDS}
        with self._open() as db:
            for kind, body in db.execute("SELECT kind, body FROM docs ORDER BY kind, day, id"):
                out[kind].append(json.loads(body))
        return out

    def last(self, ok=None, full=None):
        where = " AND ".join(f"{k} = {int(v)}" for k, v in (("ok", ok), ("full", full)) if v is not None) or "1"
        with self._open() as db:
            row = db.execute(f"SELECT at, full, ok, note FROM syncs WHERE {where} ORDER BY id DESC LIMIT 1").fetchone()
        return dict(zip(("at", "full", "ok", "note"), row)) if row else None

    def history(self, limit=15):
        with self._open() as db:
            rows = db.execute("SELECT at, full, ok, note FROM syncs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(("at", "full", "ok", "note"), r)) for r in rows]

    def streams(self, id):
        with self._open() as db:
            row = db.execute("SELECT body FROM streams WHERE id = ?", (id,)).fetchone()
        return json.loads(row[0]) if row else None

    def save_streams(self, id, streams):
        with self._open() as db:
            db.execute("INSERT OR REPLACE INTO streams VALUES (?, ?)", (id, json.dumps(streams)))

    def backup(self, target):
        """SQLite's own copy, which is safe while the app is running."""
        with contextlib.closing(sqlite3.connect(self.path)) as src, contextlib.closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
        os.chmod(target, 0o600)
