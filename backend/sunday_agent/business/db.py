"""The business's long-term memory: one SQLite file in %APPDATA%\\SUNDAY\\business.db.

Holds everything the AI employee knows and has done, so work continues across days and restarts:
parties (customers / suppliers) and facts learned about them, documents (invoices, credit notes),
bank transactions, workflows and their steps, approvals, calls, and the audit log.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable

import os

def user_data_dir():
    return Path(os.getenv("SUNDAY_DATA_DIR", str(Path.home()/".sunday-next")))

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS parties (
  id INTEGER PRIMARY KEY, kind TEXT, name TEXT UNIQUE, contact TEXT, phone TEXT, email TEXT, gstin TEXT,
  language TEXT DEFAULT 'hi', notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS facts (
  id INTEGER PRIMARY KEY, party TEXT, text TEXT, source TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY, kind TEXT, number TEXT UNIQUE, party TEXT, gstin TEXT, date TEXT, due_date TEXT,
  taxable REAL, cgst REAL, sgst REAL, igst REAL, total REAL, paid REAL DEFAULT 0, credited REAL DEFAULT 0,
  status TEXT DEFAULT 'open', source TEXT, file TEXT, meta TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS bank_txns (
  id INTEGER PRIMARY KEY, date TEXT, narration TEXT, ref TEXT, debit REAL, credit REAL, balance REAL,
  matched_doc TEXT, source TEXT, UNIQUE(date, narration, ref, debit, credit));
CREATE TABLE IF NOT EXISTS workflows (
  id INTEGER PRIMARY KEY, kind TEXT, period TEXT, status TEXT, created TEXT, state TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS steps (
  workflow_id INTEGER, step TEXT, title TEXT, seq INTEGER, status TEXT, run_after TEXT, result TEXT DEFAULT '{}',
  updated TEXT, PRIMARY KEY (workflow_id, step));
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, workflow_id INTEGER, kind TEXT, title TEXT, detail TEXT, amount REAL, status TEXT,
  created TEXT, decided TEXT, decided_by TEXT, via TEXT);
CREATE TABLE IF NOT EXISTS calls (
  id INTEGER PRIMARY KEY, workflow_id INTEGER, party TEXT, phone TEXT, language TEXT, status TEXT,
  outcome TEXT DEFAULT '{}', transcript TEXT DEFAULT '[]', started TEXT, ended TEXT);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY, ts TEXT, business_ts TEXT, actor TEXT, action TEXT, detail TEXT, screenshot TEXT,
  prev_hash TEXT, hash TEXT);
"""


class DB:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else user_data_dir() / "business.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)

    # ------------------------------------------------------------------ basics
    def x(self, sql: str, args: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.conn.execute(sql, tuple(args))

    def all(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(args)).fetchall()]

    def one(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        with self._lock:
            r = self.conn.execute(sql, tuple(args)).fetchone()
            return dict(r) if r else None

    def get(self, key: str, default: Any = None) -> Any:
        r = self.one("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(r["value"]) if r else default

    def put(self, key: str, value: Any) -> None:
        self.x("INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    # ------------------------------------------------------------------ parties & memory
    def upsert_party(self, kind: str, name: str, **fields: Any) -> None:
        existing = self.one("SELECT * FROM parties WHERE name=?", (name,))
        if existing:
            sets = {k: v for k, v in fields.items() if v not in (None, "")}
            if sets:
                self.x(f"UPDATE parties SET {', '.join(k + '=?' for k in sets)} WHERE name=?", (*sets.values(), name))
            return
        cols = ["kind", "name", *fields.keys()]
        self.x(f"INSERT INTO parties({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})", (kind, name, *fields.values()))

    def party(self, name: str) -> dict | None:
        p = self.one("SELECT * FROM parties WHERE name=?", (name,))
        if p:
            return p
        # loose match ("Gupta" → "Gupta Traders")
        low = name.lower()
        for row in self.all("SELECT * FROM parties"):
            if low in row["name"].lower() or row["name"].lower() in low:
                return row
        return None

    def remember(self, text: str, party: str = "", source: str = "agent", when: str = "") -> None:
        if self.one("SELECT id FROM facts WHERE party=? AND text=?", (party, text)):
            return
        self.x("INSERT INTO facts(party, text, source, created) VALUES(?, ?, ?, ?)", (party, text, source, when))

    def facts(self, party: str | None = None, words: str = "") -> list[dict]:
        rows = self.all("SELECT * FROM facts ORDER BY id DESC") if party is None else self.all("SELECT * FROM facts WHERE party=? ORDER BY id DESC", (party,))
        if words:
            keys = [w for w in words.lower().split() if len(w) > 2]
            rows = [r for r in rows if all(k in (r["text"] + " " + (r["party"] or "")).lower() for k in keys)]
        return rows

    # ------------------------------------------------------------------ documents
    def upsert_document(self, d: dict) -> bool:
        """Insert a parsed invoice; returns False if it was already known (same number)."""
        if self.one("SELECT id FROM documents WHERE number=?", (d["number"],)):
            return False
        cols = ["kind", "number", "party", "gstin", "date", "due_date", "taxable", "cgst", "sgst", "igst", "total", "source", "file", "meta"]
        vals = [d.get(c) if c != "meta" else json.dumps(d.get("meta", {})) for c in cols]
        self.x(f"INSERT INTO documents({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})", vals)
        return True

    def documents(self, kind: str | None = None) -> list[dict]:
        rows = self.all("SELECT * FROM documents ORDER BY date, number") if kind is None else self.all("SELECT * FROM documents WHERE kind=? ORDER BY date, number", (kind,))
        for r in rows:
            r["meta"] = json.loads(r["meta"] or "{}")
            r["outstanding"] = round(r["total"] - r["paid"] - r["credited"], 2)
        return rows

    def document(self, number: str) -> dict | None:
        for d in self.documents():
            if d["number"] == number:
                return d
        return None

    def reset_business_data(self) -> None:
        for t in ("parties", "facts", "documents", "bank_txns", "workflows", "steps", "approvals", "calls", "audit", "kv"):
            self.x(f"DELETE FROM {t}")


_db: DB | None = None


def get_db() -> DB:
    global _db
    if _db is None:
        _db = DB()
    return _db


def set_db(db: DB) -> None:
    """Tests use a temporary database."""
    global _db
    _db = db
