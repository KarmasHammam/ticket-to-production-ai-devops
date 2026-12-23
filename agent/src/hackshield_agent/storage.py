"""Persist ticket observations and clarification attempts across process restarts."""

import hashlib
import json
import os
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(
    os.environ.get("HS_AGENT_DB")
    or Path(__file__).resolve().parents[4] / "runtime" / "boards.db"
)


def digest(value: object) -> str:
    """Store a stable fingerprint without duplicating ticket text in the database."""
    data = json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()


class Store:
    def __init__(self, path: Path = DEFAULT_DB):
        self.connection = sqlite3.connect(path, timeout=15)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA busy_timeout=15000")
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                ticket_id INTEGER PRIMARY KEY,
                fingerprint TEXT NOT NULL,
                status TEXT,
                request_json TEXT
            );
            CREATE TABLE IF NOT EXISTS comments (
                ticket_id INTEGER NOT NULL,
                fingerprint TEXT NOT NULL,
                state TEXT NOT NULL,
                PRIMARY KEY (ticket_id, fingerprint)
            );
            CREATE TABLE IF NOT EXISTS deployments (
                ticket_id INTEGER PRIMARY KEY,
                attempt INTEGER NOT NULL,
                status TEXT NOT NULL,
                run_id INTEGER,
                parameters TEXT NOT NULL,
                first_at REAL NOT NULL,
                next_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS queue (
                ticket_id INTEGER PRIMARY KEY,
                arrived REAL NOT NULL,
                spent INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS durations (seconds REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS addresses (
                ticket_id INTEGER PRIMARY KEY,
                url TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS costs (
                ticket_id INTEGER PRIMARY KEY,
                monthly REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS open_tasks (ticket_id INTEGER PRIMARY KEY);
            """
        )

    def changed(self, ticket_id: int, fingerprint: str) -> bool:
        row = self.connection.execute(
            "SELECT fingerprint FROM tickets WHERE ticket_id=?", (ticket_id,)
        ).fetchone()
        return row is None or row[0] != fingerprint

    def save(self, ticket_id: int, fingerprint: str, status: str, request: dict):
        # Commit only after analysis succeeds. A crash beforehand permits re-analysis.
        with self.connection:
            self.connection.execute(
                """INSERT INTO tickets VALUES (?, ?, ?, ?)
                ON CONFLICT(ticket_id) DO UPDATE SET fingerprint=excluded.fingerprint,
                status=excluded.status, request_json=excluded.request_json""",
                (ticket_id, fingerprint, status, json.dumps(request)),
            )

    def comment_state(self, ticket_id: int, fingerprint: str) -> str | None:
        row = self.connection.execute(
            "SELECT state FROM comments WHERE ticket_id=? AND fingerprint=?",
            (ticket_id, fingerprint),
        ).fetchone()
        return row[0] if row else None

    def mark_comment(self, ticket_id: int, fingerprint: str, state: str):
        with self.connection:
            self.connection.execute(
                """INSERT INTO comments VALUES (?, ?, ?)
                ON CONFLICT(ticket_id, fingerprint) DO UPDATE SET state=excluded.state""",
                (ticket_id, fingerprint, state),
            )

    def deployment(self, ticket_id: int) -> dict | None:
        rows = self._deployments("WHERE ticket_id=?", (ticket_id,))
        return rows[0] if rows else None

    def active_deployments(self) -> list[dict]:
        return self._deployments(
            "WHERE status IN ('INTENT', 'RUNNING', 'WAITING') ORDER BY arrived, ticket_id"
        )

    def _deployments(self, where: str, values: tuple = ()) -> list[dict]:
        # arrived: place in the line. spent: attempts used only to ask for capacity.
        cursor = self.connection.execute(
            f"""SELECT * FROM (
                SELECT d.*, COALESCE(q.arrived, d.first_at) AS arrived,
                       COALESCE(q.spent, 0) AS spent
                FROM deployments d LEFT JOIN queue q USING (ticket_id)
            ) {where}""",
            values,
        )
        names = [column[0] for column in cursor.description]
        rows = [dict(zip(names, row, strict=True)) for row in cursor]
        for row in rows:
            row["parameters"] = json.loads(row["parameters"])
        return rows

    def save_deployment(self, row: dict):
        with self.connection:
            self.connection.execute(
                """INSERT OR REPLACE INTO deployments
                (ticket_id, attempt, status, run_id, parameters, first_at, next_at)
                VALUES (:ticket_id, :attempt, :status, :run_id, :parameters, :first_at, :next_at)""",
                row | {"parameters": json.dumps(row["parameters"])},
            )

    def save_place(self, ticket_id: int, arrived: float, spent: int):
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO queue VALUES (?, ?, ?)",
                (ticket_id, arrived, spent),
            )

    def save_address(self, ticket_id: int, url: str):
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO addresses VALUES (?, ?)", (ticket_id, url)
            )

    def save_cost(self, ticket_id: int, monthly: float):
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO costs VALUES (?, ?)", (ticket_id, monthly)
            )

    def save_open_tasks(self, numbers: list[int]):
        """The supervision follows an instance as long as its Task is open."""
        with self.connection:
            self.connection.execute("DELETE FROM open_tasks")
            self.connection.executemany(
                "INSERT INTO open_tasks VALUES (?)", [(number,) for number in numbers]
            )

    def delivered(self) -> list[tuple[dict, str]]:
        """Delivered instances with their address, newest first."""
        addresses = dict(
            self.connection.execute("SELECT ticket_id, url FROM addresses")
        )
        rows = self._deployments("WHERE status='DELIVERED' ORDER BY ticket_id DESC")
        return [
            (row["parameters"], addresses[row["ticket_id"]])
            for row in rows
            if row["ticket_id"] in addresses
        ]

    def save_duration(self, seconds: float):
        with self.connection:
            self.connection.execute("INSERT INTO durations VALUES (?)", (seconds,))

    def last_durations(self) -> list[float]:
        rows = self.connection.execute(
            "SELECT seconds FROM durations ORDER BY rowid DESC LIMIT 5"
        )
        return [row[0] for row in rows]

    def close(self):
        self.connection.close()
