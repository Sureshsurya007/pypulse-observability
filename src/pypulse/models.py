"""Domain models for PyPulse Observability."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class TelemetryEvent:
    """Represents a single service request or health telemetry event."""

    service: str
    endpoint: str
    status_code: int
    latency_ms: float
    timestamp: str = field(default_factory=utc_now_iso)
    trace_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_error(self) -> bool:
        return self.status_code >= 500

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AlertRule:
    """Thresholds for triggering latency or error-rate alerts."""

    service: str
    max_error_rate: float = 0.05
    latency_z_threshold: float = 3.0
    min_samples: int = 5


@dataclass(frozen=True)
class Alert:
    """Generated alert when a service breaches a rule."""

    service: str
    kind: str
    severity: str
    message: str
    value: float
    threshold: float
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ServiceStats:
    """Aggregated telemetry statistics for a service."""

    service: str
    total_requests: int
    error_count: int
    error_rate: float
    avg_latency_ms: float
    p95_latency_ms: float
    max_latency_ms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
