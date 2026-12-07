"""Thread-safe SQLite storage backend for telemetry events and alerts."""

import json
import math
import sqlite3
import threading
from pathlib import Path

from .models import Alert, ServiceStats, TelemetryEvent


class SQLiteTelemetryStore:
    """Persists telemetry events and alerts in SQLite."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    service TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    status_code INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    timestamp TEXT NOT NULL,
                    trace_id TEXT NOT NULL,
                    metadata_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_events_service ON events(service, id DESC);

                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    service TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    message TEXT NOT NULL,
                    value REAL NOT NULL,
                    threshold REAL NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_alerts_service ON alerts(service, id DESC);
                """
            )

    def record_event(self, event: TelemetryEvent) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO events (service, endpoint, status_code, latency_ms, timestamp, trace_id, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.service,
                    event.endpoint,
                    event.status_code,
                    event.latency_ms,
                    event.timestamp,
                    event.trace_id,
                    json.dumps(event.metadata),
                ),
            )
            return int(cur.lastrowid)

    def record_alert(self, alert: Alert) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO alerts (service, kind, severity, message, value, threshold, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    alert.service,
                    alert.kind,
                    alert.severity,
                    alert.message,
                    alert.value,
                    alert.threshold,
                    alert.created_at,
                ),
            )
            return int(cur.lastrowid)

    def get_recent_events(self, service: str, limit: int = 100) -> list[TelemetryEvent]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT service, endpoint, status_code, latency_ms, timestamp, trace_id, metadata_json
                FROM events
                WHERE service = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (service, limit),
            ).fetchall()
        return [
            TelemetryEvent(
                service=row["service"],
                endpoint=row["endpoint"],
                status_code=row["status_code"],
                latency_ms=row["latency_ms"],
                timestamp=row["timestamp"],
                trace_id=row["trace_id"],
                metadata=json.loads(row["metadata_json"]),
            )
            for row in reversed(rows)
        ]

    def get_service_stats(self, service: str, window: int = 200) -> ServiceStats:
        events = self.get_recent_events(service, limit=window)
        if not events:
            return ServiceStats(
                service=service,
                total_requests=0,
                error_count=0,
                error_rate=0.0,
                avg_latency_ms=0.0,
                p95_latency_ms=0.0,
                max_latency_ms=0.0,
            )

        latencies = sorted(e.latency_ms for e in events)
        errors = sum(1 for e in events if e.is_error)
        p95_idx = min(len(latencies) - 1, max(0, math.ceil(0.95 * len(latencies)) - 1))

        return ServiceStats(
            service=service,
            total_requests=len(events),
            error_count=errors,
            error_rate=round(errors / len(events), 4),
            avg_latency_ms=round(sum(latencies) / len(latencies), 2),
            p95_latency_ms=round(latencies[p95_idx], 2),
            max_latency_ms=round(latencies[-1], 2),
        )

    def list_alerts(self, service: str | None = None, limit: int = 50) -> list[Alert]:
        with self._lock:
            if service:
                rows = self._conn.execute(
                    """
                    SELECT service, kind, severity, message, value, threshold, created_at
                    FROM alerts
                    WHERE service = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (service, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT service, kind, severity, message, value, threshold, created_at
                    FROM alerts
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [
            Alert(
                service=row["service"],
                kind=row["kind"],
                severity=row["severity"],
                message=row["message"],
                value=row["value"],
                threshold=row["threshold"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
