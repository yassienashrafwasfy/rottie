"""Persist teacher responses and charge every attempted request to a run budget."""

import hashlib
import json
import sqlite3
from contextlib import closing


def complete_cached(path, budget, request, send):
    if budget <= 0:
        raise ValueError("A positive teacher request budget is required")
    encoded = json.dumps(request, sort_keys=True, ensure_ascii=False).encode("utf-8")
    key = hashlib.sha256(encoded).hexdigest()
    with closing(sqlite3.connect(path, timeout=60)) as db:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS responses (
                request_hash TEXT PRIMARY KEY, content TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS attempts (
                id INTEGER PRIMARY KEY, request_hash TEXT NOT NULL
            )""")
        with db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT content FROM responses WHERE request_hash = ?", (key,)
            ).fetchone()
            if existing:
                return existing[0]
            count = db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
            if count >= budget:
                raise RuntimeError("Teacher request budget exhausted")
            db.execute("INSERT INTO attempts (request_hash) VALUES (?)", (key,))
        response = send()
        if not isinstance(response, str):
            raise ValueError("Teacher response must contain text")
        with db:
            db.execute("INSERT OR IGNORE INTO responses VALUES (?, ?)", (key, response))
            return db.execute(
                "SELECT content FROM responses WHERE request_hash = ?", (key,)
            ).fetchone()[0]
