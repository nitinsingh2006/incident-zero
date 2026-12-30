import sqlite3
from pathlib import Path

from incident_zero.models import IncidentRecord


class IncidentStore:
    """SQLite persistence layer for IncidentRecord objects."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    record_json TEXT NOT NULL
                )
                """
            )

    def save(self, record: IncidentRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO incidents (id, created_at, record_json) VALUES (?, ?, ?)",
                (record.id, record.created_at.isoformat(), record.model_dump_json()),
            )

    def list_all(self) -> list[IncidentRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT record_json FROM incidents ORDER BY seq ASC").fetchall()
        return [IncidentRecord.model_validate_json(row[0]) for row in rows]

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM incidents")
