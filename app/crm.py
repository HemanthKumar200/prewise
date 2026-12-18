import sqlite3, json, time, uuid, os
from datetime import datetime, timezone
from pathlib import Path
from contextlib import closing, contextmanager
import psycopg
from psycopg.rows import dict_row
from .security import scrub

DATABASE_ERRORS = (sqlite3.Error, psycopg.Error)

def now(): return datetime.now(timezone.utc).isoformat()
def encode(v): return json.dumps(v,ensure_ascii=False,sort_keys=True)
def uid(): return str(uuid.uuid4())
SCHEMA="""
CREATE TABLE IF NOT EXISTS leads(
 id TEXT PRIMARY KEY, source TEXT NOT NULL, last_source TEXT NOT NULL,
 name TEXT, email TEXT, phone TEXT, handle TEXT, status TEXT NOT NULL,
 qualification TEXT NOT NULL DEFAULT '{}', assessment TEXT NOT NULL DEFAULT '{}',
 score TEXT, reason TEXT, confidence REAL, owner TEXT NOT NULL DEFAULT 'automation',
 message_count INTEGER NOT NULL DEFAULT 0, last_message_hash TEXT,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lead_tasks(
 lead_id TEXT PRIMARY KEY REFERENCES leads(id), assignee TEXT NOT NULL,
 due_date TEXT, revision INTEGER NOT NULL, edited_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS identities(key TEXT PRIMARY KEY, lead_id TEXT NOT NULL REFERENCES leads(id));
CREATE TABLE IF NOT EXISTS events(key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, lead_id TEXT NOT NULL REFERENCES leads(id), result TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS activity(id TEXT PRIMARY KEY, lead_id TEXT NOT NULL REFERENCES leads(id), event_key TEXT, kind TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY, lead_id TEXT NOT NULL REFERENCES leads(id), event_key TEXT NOT NULL, kind TEXT NOT NULL, message TEXT NOT NULL, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(event_key,kind));
CREATE TABLE IF NOT EXISTS errors(id TEXT PRIMARY KEY, lead_id TEXT, event_key TEXT, stage TEXT NOT NULL, detail TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS appointments(lead_id TEXT PRIMARY KEY REFERENCES leads(id), platform TEXT NOT NULL, slot_a TEXT NOT NULL, slot_b TEXT NOT NULL, selected_slot TEXT, status TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY, lead_id TEXT NOT NULL REFERENCES leads(id), outcome TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL);
"""
TRANSITIONS={
 "New":{"Qualifying","Opted-out","Handed Over"},
 "Qualifying":{"Scored","Opted-out","Handed Over"},
 "Scored":{"Waiting Reply","Booking Pending","Follow-up Sent","Parked","Handed Over","Opted-out","Booked"},
 "Delivery Pending":{"Qualifying","Waiting Reply","Booking Pending","Follow-up Sent","Booked","Opted-out","Handed Over","Closed"},
 "Waiting Reply":{"Delivery Pending","Parked","Qualifying","Opted-out","Handed Over","Closed"},
 "Booking Pending":{"Delivery Pending","Qualifying","Booked","Opted-out","Handed Over","Closed"},
 "Follow-up Sent":{"Delivery Pending","Qualifying","Opted-out","Handed Over","Closed"},
 "Parked":{"Qualifying","Opted-out","Handed Over","Closed"},
 "Handed Over":{"Closed","Opted-out"},
 "Booked":{"Delivery Pending","Opted-out","Handed Over","Closed"},
 "Closed":{"Opted-out"},
 "Opted-out":set(),
}
class CRM:
    def __init__(self,path):
        self.path=path
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        with closing(self.connect()) as conn:
            conn.executescript(SCHEMA)
        try: os.chmod(path,0o600)
        except OSError: pass
    def connect(self):
        c=sqlite3.connect(self.path,timeout=5)
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA journal_mode=WAL")
        return c
    @contextmanager
    def transaction(self):
        c=self.connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except Exception:
            c.rollback(); raise
        finally: c.close()
    def rows(self,query,params=()):
        c=self.connect()
        try: return [dict(x) for x in c.execute(query,params)]
        finally: c.close()
    def log(self,c,lead,event,kind,detail):
        c.execute("INSERT INTO activity VALUES(?,?,?,?,?,?)",(uid(),lead,event,kind,encode(scrub(detail)),now()))
    def error(self,c,lead,event,stage,detail):
        c.execute("INSERT INTO errors VALUES(?,?,?,?,?,?,?)",(uid(),lead,event,stage,encode(scrub(detail)),"open",now()))
    def lead(self,c,lead):
        return dict(c.execute("SELECT * FROM leads WHERE id=?",(lead,)).fetchone())
    def transition(self,c,lead,status,event):
        old=self.lead(c,lead)["status"]
        if old==status:return
        if status not in TRANSITIONS[old]: raise ValueError(f"Invalid status transition {old} -> {status}")
        c.execute("UPDATE leads SET status=?,updated_at=? WHERE id=?",(status,now(),lead))
        if status in ("Closed", "Opted-out"):
            c.execute("UPDATE lead_tasks SET due_date=NULL, revision=revision+1 WHERE lead_id=?", (lead,))
        self.log(c,lead,event,"transition",{"from":old,"to":status})
    def display(self,row):
        row=dict(row)
        for k in ("qualification","assessment"):
            row[k]=json.loads(row[k])
        return scrub(row)


class PostgresSession:
    """Translate the shared CRM queries' positional placeholders."""
    def __init__(self, connection):
        self.connection = connection

    def execute(self, query, params=()):
        query = query.replace("json_extract(detail,'$.outbox_id')", "(detail::jsonb ->> 'outbox_id')")
        return self.connection.execute(query.replace("?", "%s"), params)


class PostgresCRM(CRM):
    """Single-writer demo semantics, including across application restarts."""
    def __init__(self, url):
        self.url = url
        with self.connect() as conn:
            conn.execute("CREATE SCHEMA IF NOT EXISTS leadpilot")
            conn.execute("SET LOCAL search_path TO leadpilot")
            conn.execute(SCHEMA)

    def connect(self):
        return psycopg.connect(self.url, row_factory=dict_row, connect_timeout=5,
                               prepare_threshold=None)

    @contextmanager
    def transaction(self):
        with self.connect() as conn:
            conn.execute("SET LOCAL search_path TO leadpilot")
            conn.execute("SELECT pg_advisory_xact_lock(7821549)")
            yield PostgresSession(conn)

    def rows(self, query, params=()):
        with self.connect() as conn:
            conn.execute("SET LOCAL search_path TO leadpilot")
            return PostgresSession(conn).execute(query, params).fetchall()
