"""Command-line interface for PyPulse Observability."""

import argparse
import json
import random

from .detector import AnomalyDetector
from .models import TelemetryEvent
from .server import create_server
from .storage import SQLiteTelemetryStore


def run_demo(db_path: str) -> None:
    store = SQLiteTelemetryStore(db_path)
    detector = AnomalyDetector(store)
    try:
        for i in range(15):
            latency = random.uniform(22.0, 38.0)
            status = 200
            if i == 12:
                latency = 240.0  # Inject latency spike
            if i >= 13:
                status = 503  # Inject 5xx errors
            alerts = detector.process_event(
                TelemetryEvent(
                    service="checkout-api",
                    endpoint="/v1/pay",
                    status_code=status,
                    latency_ms=latency,
                    trace_id=f"trace-{i:03d}",
                )
            )
            for alert in alerts:
                print(f"[ALERT:{alert.severity}] {alert.message}")

        stats = store.get_service_stats("checkout-api")
        print("Service Stats:", json.dumps(stats.to_dict(), indent=2))
    finally:
        store.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="pypulse", description="PyPulse Observability CLI")
    parser.add_argument("--db", default="pypulse.db", help="Path to SQLite database")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("demo", help="Run a simulated telemetry & anomaly detection demo")

    serve_p = sub.add_parser("serve", help="Start HTTP ingestion & query server")
    serve_p.add_argument("--host", default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=8080)

    args = parser.parse_args()
    if args.command == "demo":
        run_demo(args.db)
    elif args.command == "serve":
        server, store = create_server(args.host, args.port, args.db)
        print(f"PyPulse listening on http://{args.host}:{args.port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
            store.close()


if __name__ == "__main__":
    main()
