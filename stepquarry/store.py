"""Single coordinator, atomic state + journal updates."""
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


def encode(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(data) > 4_194_304:
        raise ValueError("snapshot exceeds 4 MiB")
    return data


class Store:
    def __init__(self, url):
        self.lock = None
        self.pg = url.startswith(("postgresql://", "postgres://"))
        if self.pg:
            import psycopg
            self.db = psycopg.connect(url, autocommit=True)
            if not self.db.execute("SELECT pg_try_advisory_lock(75380511)").fetchone()[0]:
                self.db.close()
                raise RuntimeError("database already has a coordinator")
        else:
            path = url.removeprefix("sqlite:///")
            if path != ":memory:":
                path = str(Path(path).resolve())
                self.lock = open(path + ".lock", "a+b")
                try:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(self.lock.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    self.lock.close()
                    raise RuntimeError("database already has a coordinator") from exc
            self.db = sqlite3.connect(path, isolation_level=None)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("PRAGMA foreign_keys=ON")
        try:
            with self.transaction():
                self.sql("CREATE TABLE IF NOT EXISTS sq_version (version INTEGER PRIMARY KEY)")
                version = self.sql("SELECT version FROM sq_version").fetchone()
                if not version:
                    self.sql("INSERT INTO sq_version VALUES (1)")
                elif version[0] != 1:
                    raise RuntimeError("unsupported schema")
                self.sql("""CREATE TABLE IF NOT EXISTS sq_runs (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, data TEXT NOT NULL)""")
                self.sql("""CREATE TABLE IF NOT EXISTS sq_events (
                    run TEXT REFERENCES sq_runs(id), seq INTEGER, data TEXT NOT NULL,
                    PRIMARY KEY(run,seq))""")
                self.sql("CREATE INDEX IF NOT EXISTS sq_status ON sq_runs(status)")
        except BaseException:
            self.close()
            raise

    def sql(self, statement, args=()):
        return self.db.execute(statement.replace("?", "%s") if self.pg else statement, args)

    @contextmanager
    def transaction(self):
        self.sql("BEGIN" if self.pg else "BEGIN IMMEDIATE")
        try:
            yield
            self.sql("COMMIT")
        except BaseException:
            self.sql("ROLLBACK")
            raise

    def get(self, key):
        row = self.sql("SELECT data FROM sq_runs WHERE id=?", (key,)).fetchone()
        if row is None:
            raise KeyError(key)
        return json.loads(row[0])

    def ids(self, *states):
        params = ",".join("?" for _ in states)
        return [r[0] for r in self.sql(
            f"SELECT id FROM sq_runs WHERE status IN ({params}) ORDER BY id", states)]

    def save(self, run, event, **details):
        run["seq"] += 1
        entry = dict(seq=run["seq"], time=time.time(), event=event,
                     status=run["status"], **details)
        with self.transaction():
            self.sql("""INSERT INTO sq_runs VALUES (?,?,?) ON CONFLICT(id)
                     DO UPDATE SET status=excluded.status,data=excluded.data""",
                     (run["id"], run["status"], encode(run)))
            self.sql("INSERT INTO sq_events VALUES (?,?,?)",
                     (run["id"], run["seq"], encode(entry)))

    def events(self, key, after=0, limit=200):
        return [json.loads(r[0]) for r in self.sql(
            "SELECT data FROM sq_events WHERE run=? AND seq>? ORDER BY seq LIMIT ?",
            (key, after, min(1000, max(1, limit))))]

    def close(self):
        self.db.close()
        if self.lock:
            self.lock.close()
