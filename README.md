# WARDENS

WARDENS is a local chaos-engineering sandbox. Red-team agents inject faults into
the Google Online Boutique demo app, blue-team agents detect and remediate them,
and the orchestrator scores each round as an adversarial game.

## What Runs

- `wardens.main` starts the orchestrator, red agents, blue agents, and the Rich dashboard.
- `docker-compose.yml` starts the observability and fault-injection infrastructure.
- `target/docker-compose.yml` starts the Online Boutique target app and a load generator.
- Prometheus scrapes real frontend health through Blackbox Exporter, so the game uses actual user-facing SLO data.

## Prerequisites

- Python 3.13+
- [`uv`](https://docs.astral.sh/uv/)
- Docker Engine with Compose v2
- An Anthropic API key

## Quick Start

```bash
cd /path/to/wardens
uv sync --extra dev
cp .env.example .env
```

Edit `.env` and set at least:

```env
ANTHROPIC_API_KEY=your_real_key_here
```

Create the shared Docker network once:

```bash
docker network create wardens-net
```

Start the infrastructure stack:

```bash
docker compose up -d --force-recreate
```

Start the target application stack:

```bash
docker compose -f target/docker-compose.yml up -d --force-recreate
```

Run WARDENS with the live terminal dashboard:

```bash
uv run python -m wardens.main
```

For a non-interactive run:

```bash
HEADLESS=true uv run python -m wardens.main
```

## Services

- Frontend: `http://localhost/`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000`
- Grafana login: `admin` / `admin`
- Toxiproxy API: `http://localhost:8474`

## Dashboard

The default run uses a Rich dashboard in your terminal. It shows:

- current round and escalation level
- cumulative red and blue scores
- active attacks by correlation ID
- recent bus events
- current SLO status

Structured JSON logs are still written while the dashboard is running.

## Useful Prometheus Queries

These are the most useful starter queries when you want to understand a run:

```promql
probe_success{job="frontend_probe",target_service="frontend"}
```

```promql
probe_http_status_code{job="frontend_probe",target_service="frontend"}
```

```promql
100 * (1 - avg_over_time(probe_success{job="frontend_probe",target_service="frontend"}[1m]))
```

```promql
quantile_over_time(0.99, probe_duration_seconds{job="frontend_probe",target_service="frontend"}[1m]) * 1000
```

Interpretation:

- `probe_success = 1` means the frontend is healthy from Prometheus' perspective.
- `probe_success = 0` means the frontend probe is failing.
- `probe_http_status_code = 200` means the frontend is responding successfully.

## Configuration

The full runtime configuration lives in `.env`. Common knobs:

- `TOTAL_ROUNDS`
- `ROUND_DURATION_SECONDS`
- `POST_ROUND_OBSERVATION_SECONDS`
- `POLL_INTERVAL_SECONDS`
- `SLO_LATENCY_P99_MS`
- `SLO_ERROR_RATE_PERCENT`
- `HEADLESS`
- `INITIAL_ATTACK_VECTOR`
- `INITIAL_TARGET_SERVICE`
- `LOG_LEVEL`

See [`.env.example`](./.env.example) for the full template.

## Development

Run the fast local checks:

```bash
uv run ruff check .
uv run pytest -q
```

Run the real Docker/Toxiproxy/Prometheus smoke test:

```bash
WARDENS_RUN_RUNTIME_SMOKE=1 ./.venv/bin/pytest -q tests/test_runtime_smoke.py -rs
```

## Troubleshooting

If the frontend probe stays unhealthy:

1. Confirm both stacks are on the same shared network:

```bash
docker inspect wardens-toxiproxy-1 --format '{{json .NetworkSettings.Networks}}'
docker inspect target-frontend-1 --format '{{json .NetworkSettings.Networks}}'
```

2. Confirm Toxiproxy booted the expected listeners:

```bash
docker exec wardens-toxiproxy-1 /toxiproxy-cli list
```

3. Check the live frontend probe:

```bash
curl -sS 'http://localhost:9090/api/v1/query?query=probe_success{job="frontend_probe",target_service="frontend"}'
```

4. If needed, recreate both stacks:

```bash
docker compose down
docker compose -f target/docker-compose.yml down
docker compose up -d --force-recreate
docker compose -f target/docker-compose.yml up -d --force-recreate
```
