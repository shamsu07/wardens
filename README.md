# WARDENS

Autonomous chaos engineering platform: red-team agents attack, blue-team agents defend.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                          WARDENS Process                            │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │                        EventBus                              │   │
│  │  (async pub/sub — no agent holds a ref to another agent)     │   │
│  └────────────────────────────┬─────────────────────────────────┘   │
│                               │ AgentMessage                        │
│        ┌──────────────────────┼───────────────────────┐             │
│        │                      │                       │             │
│   ┌────▼──────┐         ┌─────▼────┐          ┌──────▼──────┐      │
│   │ Red Team  │         │ Blue Team│          │Orchestrator │      │
│   │ Agents    │         │ Agents   │          │  Agent      │      │
│   │           │         │          │          │             │      │
│   │ • Network │         │ •Sentinel│          │ • GameState │      │
│   │   Chaos   │         │ •Anomaly │          │ • Scorer    │      │
│   │ • Resource│         │  Detect. │          │ • Strategy  │      │
│   │   Starve  │         │ •Root    │          │   Mutation  │      │
│   │ • Container│        │  Cause   │          │   (Claude)  │      │
│   │   Kill    │         │ •Remedi- │          │             │      │
│   │ • Cascade │         │  ation   │          │             │      │
│   └─────┬─────┘         └────┬─────┘          └──────┬──────┘      │
│         │                    │                        │             │
│   ┌─────▼────────────────────▼────────────────────────▼──────┐      │
│   │                     Client Layer                         │      │
│   │   DockerClient │ ToxiproxyClient │ PrometheusClient      │      │
│   └──────────┬───────────────┬──────────────┬────────────────┘      │
└──────────────┼───────────────┼──────────────┼─────────────────────── ┘
               │               │              │
       ┌───────▼───┐   ┌───────▼───┐  ┌──────▼──────┐
       │  Docker   │   │Toxiproxy  │  │ Prometheus  │
       │  Daemon   │   │(API :8474)│  │ (:9090)     │
       └───────────┘   └───────────┘  └─────────────┘
               │
       ┌───────▼────────────────────────────────────┐
       │       Online Boutique (target stack)        │
       │  frontend · productcatalog · cart · ...     │
       │  (11 microservices on wardens-net)          │
       └─────────────────────────────────────────────┘
```

### Key design decisions

- All inter-agent communication is via `AgentMessage` objects on the `EventBus`. No agent holds a direct reference to another.
- Red team agents clean up their injected faults on `ROUND_END` or `stop()`.
- Blue team agents detect, analyse (via Claude), and remediate autonomously.
- The `OrchestratorAgent` calls Claude to evolve the red team strategy when the blue team win rate exceeds 70% over the last 3 rounds.

---

## Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
- Docker + Docker Compose v2
- An Anthropic API key

---

## Setup

### 1. Clone and install dependencies

```bash
git clone https://github.com/yourname/wardens.git
cd wardens
uv sync --extra dev
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env and set ANTHROPIC_API_KEY at minimum
```

### 3. Start the WARDENS infrastructure stack

```bash
docker compose up -d
```

This starts: Toxiproxy (`:8474`), Prometheus (`:9090`), cAdvisor, and Grafana (`:3000`).

### 4. Start the Online Boutique target stack

```bash
# First, create the shared network if it doesn't exist:
docker network create wardens-net

docker compose -f target/docker-compose.yml up -d
```

Wait ~60 seconds for all 11 microservices to become healthy.

### 5. Run WARDENS

```bash
uv run python -m wardens.main
```

---

## Observing the Dashboard

The terminal renders a live [Rich](https://github.com/Textualize/rich) dashboard that refreshes every second:

```
┌──────────────────── Autonomous Chaos Engineering ────────────────────┐
│ WARDENS  Round 3  |  Escalation Level 2  |  14:32:17 UTC             │
└──────────────────────────────────────────────────────────────────────┘
┌── Scores & Attacks ─────────────┐  ┌── Recent Events ───────────────┐
│ Team        Score               │  │ Time     Sender       Type      │
│ Red Team    6.0                 │  │ 14:32:15 sentinel     slo_breach│
│ Blue Team   8.0                 │  │ 14:32:14 anomaly_det  anomaly.. │
│                                 │  │ 14:32:13 root_cause   root_cau. │
│ Active Attacks                  │  │ 14:32:11 remediation  remediat. │
│ a3f1b2c4...  age: 12s           │  │ 14:32:09 orchestrator round_sta│
└─────────────────────────────────┘  └────────────────────────────────┘
┌──────────────────── SLO Status ──────────────────────────────────────┐
│ SLO: HEALTHY                                                         │
└──────────────────────────────────────────────────────────────────────┘
```

Structured logs are written to stderr alongside the dashboard.

---

## Sample Round Output

```
{"event": "round_starting", "round": 1, "escalation_level": 1, "attack_vector": "network_chaos"}
{"event": "network_chaos_injected", "proxy": "frontend_productcatalog", "latency_ms": 300}
{"event": "attack_completed", "attack_type": "network_chaos", "targets": ["frontend_productcatalog"]}
{"event": "slo_breached_published", "agent_id": "sentinel"}
{"event": "anomaly_report_published", "degraded_services": [{"service": "frontend", "p99_latency_ms": 842.3}]}
{"event": "root_cause_published", "suspected_vector": "network_chaos", "confidence": 0.91}
{"event": "remediation_applied", "action": "remove_toxics", "target": "frontend_productcatalog"}
{"event": "round_scored", "round": 1, "red": 0.0, "blue": 4.0}
{"event": "game_loop_finished", "total_red": 12.0, "total_blue": 28.0}
```

---

## Running Tests

```bash
uv run pytest --cov=wardens --cov-report=term-missing
```

---

## Linting and Type Checking

```bash
uv run ruff check wardens/
uv run ruff format wardens/
uv run mypy --strict wardens/
```
