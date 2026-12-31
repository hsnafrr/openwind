# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Local SQLite: memories, tasks and an audit log. Nothing leaves the computer from here."""
import json
import re
import sqlite3
import threading
import time

from . import config
from .risk import SECRET_TEXT

KINDS = ("fact", "preference", "event")  # semantic, procedural, episodic
UNFINISHED = ("PLANNING", "WAITING_APPROVAL", "EXECUTING", "VERIFYING")


class Store:
    def __init__(self, path=None):
        config.HOME.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path or config.HOME / "openwind.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, kind TEXT, content TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, text TEXT, status TEXT, result TEXT,
                                             session TEXT, created REAL, updated REAL);
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, task INTEGER, at REAL, kind TEXT, detail TEXT);
        """)
        # Work that was running when OpenWind died is offered again, never restarted by itself.
        self.run(f"UPDATE tasks SET status='INTERRUPTED' WHERE status IN ({','.join('?' * len(UNFINISHED))})", *UNFINISHED)

    def run(self, sql, *args):
        with self.lock, self.db:
            return self.db.execute(sql, args)

    def rows(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    # ---- memory ----------------------------------------------------------------
    def remember(self, kind, content):
        content = " ".join(content.split())[:500]
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        if not content:
            raise ValueError("Nothing to remember")
        if SECRET_TEXT.search(content):
            raise ValueError("OpenWind does not store passwords, keys or card numbers")
        for m in self.memories():
            if words(m["content"]) == words(content):
                self.run("UPDATE memories SET content=?, kind=?, created=? WHERE id=?", content, kind, time.time(), m["id"])
                return m["id"]
        return self.run("INSERT INTO memories(kind, content, created) VALUES(?,?,?)", kind, content, time.time()).lastrowid

    def memories(self):
        return self.rows("SELECT * FROM memories ORDER BY created DESC")

    def forget(self, mid):
        return self.run("DELETE FROM memories WHERE id=?", int(mid)).rowcount > 0

    def relevant(self, text, limit=8):
        """Preferences always apply; facts and events only when they share words with the request."""
        want, scored = words(text), []
        for m in self.memories():
            score = len(want & words(m["content"])) + (1 if m["kind"] == "preference" else 0)
            if score:
                scored.append((score, m["created"], m))
        scored.sort(key=lambda s: s[:2], reverse=True)
        return [m for *_, m in scored[:limit]]

    # ---- tasks and audit -------------------------------------------------------
    def new_task(self, text):
        now = time.time()
        return self.run("INSERT INTO tasks(text, status, result, session, created, updated) VALUES(?,?,?,?,?,?)",
                        text[:4000], "PLANNING", "", "", now, now).lastrowid

    def update_task(self, tid, **fields):
        fields["updated"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.run(f"UPDATE tasks SET {cols} WHERE id=?", *fields.values(), tid)

    def task(self, tid):
        found = self.rows("SELECT * FROM tasks WHERE id=?", int(tid))
        return found[0] if found else None

    def tasks(self, limit=30):
        return self.rows("SELECT * FROM tasks ORDER BY id DESC LIMIT ?", limit)

    def log(self, task, kind, detail):
        text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
        self.run("INSERT INTO audit(task, at, kind, detail) VALUES(?,?,?,?)", task, time.time(), kind, SECRET_TEXT.sub("[hidden]", text)[:2000])

    def audit(self, task):
        return self.rows("SELECT * FROM audit WHERE task=? ORDER BY id", int(task))


STOP = set("the a an to of and or in on for is are my me i you it this that with yang dan di ke dari untuk aku saya ini itu tolong please".split())


def words(text):
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 1 and w not in STOP}
