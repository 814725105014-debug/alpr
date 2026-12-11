"""SQLite entry log. Thread-safe via a lock around one shared connection."""

from __future__ import annotations

import csv
import io
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plate TEXT NOT NULL,
    confidence REAL NOT NULL,
    reads INTEGER NOT NULL DEFAULT 1,
    valid INTEGER NOT NULL DEFAULT 0,
    camera TEXT NOT NULL DEFAULT '',
    image TEXT,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entries_ts ON entries(ts);
CREATE INDEX IF NOT EXISTS idx_entries_plate ON entries(plate);
"""


class EntryStore:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)

    def add(
        self,
        plate: str,
        confidence: float,
        *,
        reads: int = 1,
        valid: bool = False,
        camera: str = "",
        image: str | None = None,
        ts: float | None = None,
    ) -> dict:
        ts = time.time() if ts is None else ts
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO entries (plate, confidence, reads, valid, camera, image, ts)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (plate, confidence, reads, int(valid), camera, image, ts),
            )
            self._db.commit()
            row = self._db.execute(
                "SELECT * FROM entries WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return dict(row)

    def list(self, limit: int = 100, query: str = "") -> list[dict]:
        sql = "SELECT * FROM entries"
        args: list = []
        if query:
            sql += " WHERE plate LIKE ?"
            args.append(f"%{query.upper().replace(' ', '')}%")
        sql += " ORDER BY ts DESC, id DESC LIMIT ?"
        args.append(max(1, min(limit, 1000)))
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def stats(self, since: float) -> dict:
        """Aggregates for entries at or after `since` (epoch seconds), plus an hourly series."""
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) AS total, COUNT(DISTINCT plate) AS unique_plates,"
                " COALESCE(AVG(confidence), 0) AS avg_conf,"
                " COALESCE(SUM(CASE WHEN valid = 0 THEN 1 ELSE 0 END), 0) AS unverified"
                " FROM entries WHERE ts >= ?",
                (since,),
            ).fetchone()
            rows = self._db.execute("SELECT ts FROM entries WHERE ts >= ?", (since,)).fetchall()
        hourly = [0] * 24
        for r in rows:
            hourly[time.localtime(r["ts"]).tm_hour] += 1
        return {
            "total": row["total"],
            "unique": row["unique_plates"],
            "avg_confidence": row["avg_conf"],
            "unverified": row["unverified"],
            "hourly": hourly,
        }

    def to_csv(self) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "time", "plate", "confidence", "reads", "valid", "camera"])
        for e in reversed(self.list(limit=1000)):
            writer.writerow(
                [
                    e["id"],
                    time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e["ts"])),
                    e["plate"],
                    f"{e['confidence']:.3f}",
                    e["reads"],
                    "yes" if e["valid"] else "no",
                    e["camera"],
                ]
            )
        return buf.getvalue()

    def clear(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM entries")
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()
