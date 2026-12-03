from contextlib import closing, contextmanager
import json
import sqlite3
import time
from uuid import UUID, uuid4

SCHEMA_VERSION = 1
LEASE_SECONDS = 18
MAX_SAMPLES = 1440
MAX_ACTIVE = 8
RESULTS = ("COMPLETED", "CANCELLED", "FAILED", "INTERRUPTED", "INSUFFICIENT")


def task_id(value):
    try:
        return str(UUID(value))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Invalid task ID") from None


def encode(obj):
    return json.dumps(obj, allow_nan=False, separators=(",", ":"))


class TaskMemory:
    def __init__(self, path, policy):
        self.path, self.policy = path, policy

    @contextmanager
    def db(self, write=False):
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        target = str(self.path) if write else self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(target, timeout=.25, uri=not write)) as db, db:
            db.row_factory = sqlite3.Row
            if write:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS task_meta (key TEXT PRIMARY KEY, value INTEGER NOT NULL)")
                db.execute("INSERT OR IGNORE INTO task_meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
                self.validate(db)
                db.execute("""CREATE TABLE IF NOT EXISTS task_profiles (
                    id TEXT PRIMARY KEY, created REAL, profile TEXT, prediction TEXT, outcome TEXT)""")
                db.execute("""CREATE TABLE IF NOT EXISTS task_sessions (
                    task_id TEXT PRIMARY KEY, owner TEXT, started REAL, ended REAL, state TEXT,
                    pid INTEGER, born REAL, drive TEXT)""")
                db.execute("""CREATE TABLE IF NOT EXISTS task_observations (
                    task_id TEXT, at REAL, sample TEXT, PRIMARY KEY(task_id,at)) WITHOUT ROWID""")
                db.execute("CREATE INDEX IF NOT EXISTS task_profiles_created ON task_profiles(created)")
                db.execute("CREATE TABLE IF NOT EXISTS task_monitor (slot INTEGER PRIMARY KEY, owner TEXT, at REAL)")
            yield db

    @staticmethod
    def validate(db):
        if db.execute("SELECT value FROM task_meta WHERE key='schema_version'").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Unsupported task database schema")

    def read(self, query, args=()):
        if not self.path.exists():
            return []
        with self.db() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='task_meta'").fetchone():
                return []
            self.validate(db)
            return [dict(row) for row in db.execute(query, args)]

    def save(self, profile, prediction):
        with self.db(True) as db:
            db.execute("INSERT INTO task_profiles VALUES (?,?,?,?,NULL)",
                       (profile["task_id"], time.time(), encode(profile), encode(prediction)))
            self.purge(db)

    def heartbeat(self, owner):
        now = time.time()
        with self.db(True) as db:
            db.execute("""INSERT INTO task_monitor VALUES (1,?,?)
                ON CONFLICT(slot) DO UPDATE SET owner=excluded.owner,at=excluded.at
                WHERE task_monitor.owner=excluded.owner OR task_monitor.at < ?""",
                       (owner, now, now-LEASE_SECONDS))
            lease = db.execute("SELECT owner FROM task_monitor").fetchone()
            if lease["owner"] != owner:
                return None
            db.execute("UPDATE task_sessions SET state='INTERRUPTED',ended=? WHERE state='ACTIVE' AND owner<>?",
                       (now, owner))
            self.purge(db)
            return [dict(row) for row in db.execute("SELECT * FROM task_sessions WHERE owner=? AND state='ACTIVE'",
                                                     (owner,))]

    def purge(self, db):
        cutoff = time.time() - self.policy["task_retention_days"]*86400
        old = """SELECT p.id FROM task_profiles p LEFT JOIN task_sessions s ON s.task_id=p.id
                 WHERE coalesce(s.ended,s.started,p.created) < ?
                   AND (s.state IS NULL OR s.state <> 'ACTIVE')"""
        db.execute(f"DELETE FROM task_observations WHERE task_id IN ({old})", (cutoff,))
        db.execute(f"DELETE FROM task_profiles WHERE id IN ({old})", (cutoff,))
        db.execute("DELETE FROM task_sessions WHERE NOT EXISTS (SELECT 1 FROM task_profiles WHERE id=task_id)")

    def monitor_running(self):
        return bool(self.read("SELECT owner FROM task_monitor WHERE at >= ?", (time.time()-LEASE_SECONDS,)))

    def start(self, identity, pid=None, born=None, drive=None):
        identity = task_id(identity)
        now = time.time()
        # Check a live monitor before touching an existing database schema.
        if not self.read("SELECT owner FROM task_monitor WHERE at >= ?", (now-LEASE_SECONDS,)):
            return "OBSERVER_NOT_RUNNING"
        with self.db(True) as db:
            lease = db.execute("SELECT owner FROM task_monitor WHERE at >= ?", (now-LEASE_SECONDS,)).fetchone()
            if not lease:
                return "OBSERVER_NOT_RUNNING"
            item = db.execute("SELECT outcome FROM task_profiles WHERE id=?", (identity,)).fetchone()
            if not item:
                return "TASK_NOT_FOUND"
            if item["outcome"]:
                return "OUTCOME_ALREADY_RECORDED"
            existing = db.execute("SELECT state FROM task_sessions WHERE task_id=?", (identity,)).fetchone()
            if existing:
                return existing["state"]
            active = list(db.execute("SELECT pid FROM task_sessions WHERE owner=? AND state='ACTIVE'", (lease["owner"],)))
            if len(active) >= MAX_ACTIVE or (pid is not None and any(s["pid"] is not None for s in active)):
                return "OBSERVER_BUSY"
            db.execute("INSERT INTO task_sessions VALUES (?,?,?,NULL,'ACTIVE',?,?,?)",
                       (identity, lease["owner"], now, pid, born, drive))
            return "ACTIVE"

    def append(self, owner, samples):
        if not samples:
            return
        with self.db(True) as db:
            for identity, at, sample in samples:
                added = db.execute("""INSERT OR IGNORE INTO task_observations
                    SELECT ?,?,? WHERE EXISTS (SELECT 1 FROM task_sessions WHERE task_id=?
                    AND owner=? AND state='ACTIVE' AND started<=?)""",
                                   (identity, at, encode(sample), identity, owner, at)).rowcount
                if added and db.execute("SELECT count(*) FROM task_observations WHERE task_id=?",
                                        (identity,)).fetchone()[0] >= MAX_SAMPLES:
                    db.execute("UPDATE task_sessions SET state='LIMIT_REACHED',ended=? WHERE task_id=?", (at, identity))

    def close_monitor(self, owner):
        with self.db(True) as db:
            db.execute("UPDATE task_sessions SET state='INTERRUPTED',ended=? WHERE owner=? AND state='ACTIVE'",
                       (time.time(), owner))
            db.execute("DELETE FROM task_monitor WHERE owner=?", (owner,))

    def stop(self, identity):
        identity = task_id(identity)
        with self.db(True) as db:
            now = time.time()
            db.execute("""UPDATE task_sessions SET state=CASE WHEN owner IN
                (SELECT owner FROM task_monitor WHERE at>=?) THEN 'STOPPED' ELSE 'INTERRUPTED' END,ended=?
                WHERE task_id=? AND state='ACTIVE'""", (now-LEASE_SECONDS, now, identity))
            row = db.execute("SELECT state FROM task_sessions WHERE task_id=?", (identity,)).fetchone()
            return row["state"] if row else "NO_OBSERVATION"

    def outcome(self, identity, result):
        identity = task_id(identity)
        if result not in RESULTS:
            raise ValueError("Invalid task result")
        with self.db(True) as db:
            active = db.execute("SELECT state FROM task_sessions WHERE task_id=?", (identity,)).fetchone()
            if active and active["state"] == "ACTIVE":
                return "STOP_OBSERVATION_FIRST"
            changed = db.execute("UPDATE task_profiles SET outcome=? WHERE id=? AND outcome IS NULL",
                                 (result, identity)).rowcount
            return "RECORDED" if changed else "NOT_FOUND_OR_FINAL"

    def sessions(self, identity=None):
        where = "WHERE p.id=?" if identity else ""
        rows = self.read(f"""SELECT p.id,p.created,p.profile,p.prediction,p.outcome,s.state,s.started,s.ended,
                             s.pid,s.born,s.drive, m.at AS heartbeat FROM task_profiles p
                             LEFT JOIN task_sessions s ON s.task_id=p.id
                             LEFT JOIN task_monitor m ON m.owner=s.owner
                             {where} ORDER BY p.created DESC LIMIT 100""", (task_id(identity),) if identity else ())
        now = time.time()
        for row in rows:
            for key in ("profile", "prediction"):
                row[key] = json.loads(row[key])
            if row["state"] == "ACTIVE" and (row["heartbeat"] or 0) < now-LEASE_SECONDS:
                row["state"] = "INTERRUPTED"
            row.pop("heartbeat")
        return rows

    def samples(self, identity):
        return [json.loads(row["sample"]) | {"at": row["at"]} for row in self.read(
            "SELECT at,sample FROM task_observations WHERE task_id=? ORDER BY at LIMIT ?",
            (task_id(identity), MAX_SAMPLES))]

    def active_count(self):
        rows = self.read("""SELECT count(*) n FROM task_sessions s JOIN task_monitor m ON m.owner=s.owner
                         WHERE s.state='ACTIVE' AND m.at>=?""", (time.time()-LEASE_SECONDS,))
        return rows[0]["n"] if rows else 0
