"""Unit and integration tests for PyPulse Observability."""

import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

from pypulse.detector import AnomalyDetector
from pypulse.models import AlertRule, TelemetryEvent
from pypulse.server import make_handler
from pypulse.storage import SQLiteTelemetryStore


class TestPyPulseObservability(unittest.TestCase):
    def setUp(self) -> None:
        self.store = SQLiteTelemetryStore(":memory:")
        self.detector = AnomalyDetector(self.store, window=20)

    def tearDown(self) -> None:
        self.store.close()

    def test_latency_spike_triggers_alert(self) -> None:
        self.detector.register_rule(AlertRule(service="auth-api", latency_z_threshold=3.0, min_samples=5))
        for i in range(8):
            alerts = self.detector.process_event(
                TelemetryEvent(service="auth-api", endpoint="/login", status_code=200, latency_ms=25.0 + (i % 2))
            )
            self.assertEqual(alerts, [])

        spike_alerts = self.detector.process_event(
            TelemetryEvent(service="auth-api", endpoint="/login", status_code=200, latency_ms=190.0)
        )
        self.assertEqual(len(spike_alerts), 1)
        self.assertEqual(spike_alerts[0].kind, "LATENCY_SPIKE")

    def test_high_error_rate_triggers_alert(self) -> None:
        self.detector.register_rule(AlertRule(service="billing-api", max_error_rate=0.10, min_samples=5))
        for _ in range(4):
            self.detector.process_event(
                TelemetryEvent(service="billing-api", endpoint="/charge", status_code=200, latency_ms=30.0)
            )
        alerts = self.detector.process_event(
            TelemetryEvent(service="billing-api", endpoint="/charge", status_code=500, latency_ms=32.0)
        )
        self.assertTrue(any(a.kind == "HIGH_ERROR_RATE" for a in alerts))
        stats = self.store.get_service_stats("billing-api")
        self.assertEqual(stats.total_requests, 5)
        self.assertEqual(stats.error_count, 1)
        self.assertAlmostEqual(stats.error_rate, 0.2)

    def test_http_server_ingest_and_stats(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.store, self.detector))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            req = Request(
                f"http://127.0.0.1:{port}/ingest",
                data=json.dumps(
                    {
                        "service": "orders-api",
                        "endpoint": "/orders",
                        "status_code": 201,
                        "latency_ms": 42.5,
                        "trace_id": "tr-1",
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req) as resp:
                self.assertEqual(resp.status, 201)
                body = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(body["accepted"])

            with urlopen(f"http://127.0.0.1:{port}/services/orders-api/stats") as resp:
                self.assertEqual(resp.status, 200)
                stats = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(stats["total_requests"], 1)
                self.assertEqual(stats["avg_latency_ms"], 42.5)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
