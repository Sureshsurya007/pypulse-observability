"""HTTP ingestion and observability query server."""

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from .detector import AnomalyDetector
from .models import TelemetryEvent
from .storage import SQLiteTelemetryStore


def make_handler(store: SQLiteTelemetryStore, detector: AnomalyDetector) -> type[BaseHTTPRequestHandler]:
    """Create an HTTP handler bound to the provided store and detector."""

    class PyPulseHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # Keep server output clean during tests and CLI runs

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                self._send_json(HTTPStatus.OK, {"status": "ok", "service": "pypulse-observability"})
                return

            if parsed.path == "/alerts":
                alerts = [a.to_dict() for a in store.list_alerts(limit=50)]
                self._send_json(HTTPStatus.OK, {"alerts": alerts, "count": len(alerts)})
                return

            if parsed.path.startswith("/services/") and parsed.path.endswith("/stats"):
                parts = parsed.path.strip("/").split("/")
                if len(parts) == 3:
                    service_name = parts[1]
                    stats = store.get_service_stats(service_name)
                    self._send_json(HTTPStatus.OK, stats.to_dict())
                    return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if urlparse(self.path).path != "/ingest":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return

            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
                event = TelemetryEvent(
                    service=str(data["service"]),
                    endpoint=str(data["endpoint"]),
                    status_code=int(data["status_code"]),
                    latency_ms=float(data["latency_ms"]),
                    trace_id=str(data.get("trace_id", "")),
                    metadata=dict(data.get("metadata", {})),
                )
            except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid payload: {exc}"})
                return

            alerts = detector.process_event(event)
            self._send_json(
                HTTPStatus.CREATED,
                {
                    "accepted": True,
                    "alerts_triggered": [a.to_dict() for a in alerts],
                },
            )

    return PyPulseHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    db_path: str = "pypulse.db",
) -> tuple[ThreadingHTTPServer, SQLiteTelemetryStore]:
    """Instantiate the HTTP server and backing SQLite store."""
    store = SQLiteTelemetryStore(db_path)
    detector = AnomalyDetector(store)
    server = ThreadingHTTPServer((host, port), make_handler(store, detector))
    return server, store
