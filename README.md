# PyPulse Observability

A zero-dependency Python observability engine for ingesting service telemetry, detecting latency spikes via rolling Z-scores, monitoring sliding-window error rates, and persisting alerts in SQLite.

## Architecture

```
Telemetry Event ─▶ AnomalyDetector (Z-Score + Error Rate) ─▶ SQLiteTelemetryStore
                         │                                          ▲
                         ▼                                          │
                  HTTP API (/ingest, /stats, /alerts) ──────────────┘
```

## Quick Start

```bash
# Run simulated telemetry & anomaly detection demo
PYTHONPATH=src python -m pypulse.cli demo

# Start the HTTP ingestion & query server
PYTHONPATH=src python -m pypulse.cli serve --port 8080

# Run unit & HTTP integration tests
PYTHONPATH=src python -m unittest discover -s tests -v
```

## API Endpoints

- `GET /health` — Server health check
- `POST /ingest` — Ingest JSON telemetry event (`service`, `endpoint`, `status_code`, `latency_ms`)
- `GET /services/<name>/stats` — Rolling request count, error rate, average, p95, and max latency
- `GET /alerts` — Recent triggered alerts
