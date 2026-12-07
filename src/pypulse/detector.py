"""Statistical anomaly and error-rate alerting engine."""

import statistics

from .models import Alert, AlertRule, TelemetryEvent
from .storage import SQLiteTelemetryStore


class AnomalyDetector:
    """Evaluates incoming telemetry events against rolling baselines and rules."""

    def __init__(self, store: SQLiteTelemetryStore, window: int = 50) -> None:
        self.store = store
        self.window = window
        self._rules: dict[str, AlertRule] = {}

    def register_rule(self, rule: AlertRule) -> None:
        self._rules[rule.service] = rule

    def process_event(self, event: TelemetryEvent) -> list[Alert]:
        """Persist event, evaluate anomaly rules, and return any triggered alerts."""
        rule = self._rules.get(event.service, AlertRule(service=event.service))
        history = self.store.get_recent_events(event.service, limit=self.window)
        self.store.record_event(event)

        alerts: list[Alert] = []

        # 1. Rolling z-score latency spike detection against prior baseline
        if len(history) >= rule.min_samples:
            latencies = [e.latency_ms for e in history]
            mean = statistics.fmean(latencies)
            stdev = statistics.pstdev(latencies)
            # Guard against zero-variance baselines using a 1ms floor
            effective_stdev = max(stdev, 1.0)
            z_score = (event.latency_ms - mean) / effective_stdev
            if z_score >= rule.latency_z_threshold:
                alert = Alert(
                    service=event.service,
                    kind="LATENCY_SPIKE",
                    severity="WARNING" if z_score < rule.latency_z_threshold * 1.5 else "CRITICAL",
                    message=(
                        f"Latency spike on {event.service}{event.endpoint}: "
                        f"{event.latency_ms:.1f}ms (z={z_score:.2f}, mean={mean:.1f}ms)"
                    ),
                    value=round(z_score, 3),
                    threshold=rule.latency_z_threshold,
                )
                self.store.record_alert(alert)
                alerts.append(alert)

        # 2. Sliding-window error-rate check (including the new event)
        stats = self.store.get_service_stats(event.service, window=self.window)
        if stats.total_requests >= rule.min_samples and stats.error_rate > rule.max_error_rate:
            alert = Alert(
                service=event.service,
                kind="HIGH_ERROR_RATE",
                severity="CRITICAL",
                message=(
                    f"Error rate {stats.error_rate * 100:.1f}% exceeds "
                    f"{rule.max_error_rate * 100:.1f}% on {event.service}"
                ),
                value=stats.error_rate,
                threshold=rule.max_error_rate,
            )
            self.store.record_alert(alert)
            alerts.append(alert)

        return alerts
