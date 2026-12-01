import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from .models import DoctorReply, Review, Session

URGENCY_ORDER = {"EMERGENCY": 0, "URGENT": 1, "ROUTINE": 2}


class SessionStore:
    def __init__(self, path: Path, ttl_minutes: int):
        self.path = path
        self.ttl = timedelta(minutes=ttl_minutes)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS sessions "
                "(id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)"
            )

    def expire(self) -> None:
        cutoff = (datetime.now(timezone.utc) - self.ttl).isoformat()
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE created_at <= ?", (cutoff,))

    def create(self, session: Session) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (
                session.id, session.created_at.isoformat(), session.model_dump_json()
            ))

    def save(self, session: Session) -> bool:
        with self.connect() as db:
            return bool(db.execute("UPDATE sessions SET payload = ? WHERE id = ?", (
                session.model_dump_json(), session.id
            )).rowcount)

    def get(self, session_id: str) -> Session | None:
        with self.connect() as db:
            row = db.execute("SELECT payload FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return Session.model_validate_json(row[0]) if row else None

    def list(self) -> list[Session]:
        with self.connect() as db:
            rows = db.execute("SELECT payload FROM sessions").fetchall()
        sessions = [Session.model_validate_json(row[0]) for row in rows]
        return sorted(sessions, key=lambda session: (URGENCY_ORDER[session.final_urgency], session.created_at))

    def review(self, session_id: str, review: Review) -> Session | None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not row:
                return None
            session = Session.model_validate_json(row[0])
            if session.state != "DONE" or not session.soap:
                raise ValueError("Only completed notes can be reviewed.")
            session.reviewed = review.confirmed
            if review.edits:
                session.doctor_edits = {**(session.doctor_edits or {}), **review.edits}
            db.execute("UPDATE sessions SET payload = ? WHERE id = ?", (session.model_dump_json(), session_id))
            return session

    def delete(self, session_id: str) -> bool:
        with self.connect() as db:
            return bool(db.execute("DELETE FROM sessions WHERE id = ?", (session_id,)).rowcount)

    def send_reply(self, session_id: str, reply: DoctorReply) -> bool:
        with self.connect() as db:
            return bool(db.execute(
                "UPDATE sessions SET payload = json_set(payload, '$.doctor_reply', json(?)) "
                "WHERE id = ? AND json_extract(payload, '$.state') = 'DONE'",
                (reply.model_dump_json(), session_id),
            ).rowcount)
