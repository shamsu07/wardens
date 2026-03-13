"""Real runtime smoke test for the Docker/Toxiproxy/Prometheus stack."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote_plus

import pytest

from wardens.clients.docker_client import DockerClient
from wardens.config import Config
from wardens.main import _run

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCKER_SOCKET = "unix:///var/run/docker.sock"
PROMETHEUS_CONTAINER = "wardens-prometheus-1"


def _run_command(
    *command: str, cwd: Path | None = None, check: bool = True
) -> subprocess.CompletedProcess[str]:
    """Run a command and return the completed process."""
    return subprocess.run(  # noqa: S603
        list(command),
        check=check,
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def _ensure_runtime_stack() -> None:
    """Start or refresh the runtime stack required by the smoke test."""
    _run_command("docker", "network", "create", "wardens-net", check=False)
    _run_command(
        "docker",
        "compose",
        "up",
        "-d",
        "--force-recreate",
        "toxiproxy",
        "blackbox",
        "prometheus",
        "cadvisor",
        cwd=REPO_ROOT,
    )
    _run_command(
        "docker",
        "compose",
        "-f",
        "target/docker-compose.yml",
        "up",
        "-d",
        "--force-recreate",
        cwd=REPO_ROOT,
    )


def _prometheus_query(query: str) -> dict[str, object]:
    """Execute a Prometheus API query from inside the Prometheus container."""
    response = _run_command(
        "docker",
        "exec",
        PROMETHEUS_CONTAINER,
        "wget",
        "-qO-",
        f"http://localhost:9090/api/v1/query?query={quote_plus(query)}",
    )
    return json.loads(response.stdout)


def _wait_for_probe_success(timeout_seconds: float = 180.0) -> None:
    """Wait until Prometheus observes a stable healthy frontend probe."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        probe_success = _prometheus_query(
            'probe_success{job="frontend_probe",target_service="frontend"}'
        )
        probe_status = _prometheus_query(
            'probe_http_status_code{job="frontend_probe",target_service="frontend"}'
        )
        error_rate = _prometheus_query(
            "100 * (1 - avg_over_time("
            'probe_success{job="frontend_probe",target_service="frontend"}[1m]))'
        )
        for result in (probe_success, probe_status, error_rate):
            data = result.get("data", {})
            if not isinstance(data, dict) or not data.get("result"):
                break
        else:
            success_value = str(probe_success["data"]["result"][0]["value"][1])
            status_value = str(probe_status["data"]["result"][0]["value"][1])
            error_rate_value = float(str(error_rate["data"]["result"][0]["value"][1]))
            if success_value == "1" and status_value == "200" and error_rate_value <= 1.0:
                return
        time.sleep(2.0)
    raise AssertionError("Prometheus never observed a stable healthy frontend probe")


def _fake_anthropic_client() -> object:
    """Return a fake Anthropic client that emits valid RCA JSON."""
    response_text = json.dumps(
        {
            "suspected_vector": "resource_starvation",
            "affected_service_chain": ["frontend", "productcatalogservice"],
            "confidence": 0.9,
            "recommended_remediation": "restore_resources",
            "remediation_target": "productcatalogservice",
        }
    )
    content = SimpleNamespace(text=response_text)
    messages = SimpleNamespace(create=lambda **_: SimpleNamespace(content=[content]))
    return SimpleNamespace(messages=messages)


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.skipif(shutil.which("docker") is None, reason="docker is required")
async def test_runtime_smoke_headless_restores_resources(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run one real round in headless mode and verify resources are restored."""
    if os.getenv("WARDENS_RUN_RUNTIME_SMOKE") != "1":
        pytest.skip("set WARDENS_RUN_RUNTIME_SMOKE=1 to run the Docker smoke test")

    _ensure_runtime_stack()
    _wait_for_probe_success()

    class _UnexpectedDashboard:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("Dashboard should not be constructed in headless mode")

    monkeypatch.setattr("wardens.main.Dashboard", _UnexpectedDashboard)
    monkeypatch.setattr(
        "wardens.main.anthropic.Anthropic",
        lambda **_kwargs: _fake_anthropic_client(),
    )

    config = Config(
        anthropic_api_key="test-key",
        total_rounds=1,
        round_duration_seconds=4.0,
        post_round_observation_seconds=2.0,
        poll_interval_seconds=1.0,
        slo_latency_p99_ms=50.0,
        headless=True,
        initial_attack_vector="resource_starvation",
        initial_target_service="productcatalogservice",
    )
    await _run(config)
    _wait_for_probe_success(timeout_seconds=180.0)

    docker = DockerClient(socket_url=DOCKER_SOCKET)
    limits = docker.get_container_resource_limits("productcatalogservice")
    assert limits == {"cpu_quota": 0, "mem_limit": 0}

    probe_result = _prometheus_query(
        'probe_success{job="frontend_probe",target_service="frontend"}'
    )
    probe_data = probe_result.get("data", {})
    assert isinstance(probe_data, dict)
    result = probe_data.get("result")
    assert result
    assert str(result[0]["value"][1]) == "1"
