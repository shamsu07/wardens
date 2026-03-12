"""Unit tests for the SentinelAgent."""

import asyncio
import time

import pytest
from pytest_mock import MockerFixture

from wardens.agents.blue.sentinel import SentinelAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.prometheus_client import MetricsUnavailableError
from wardens.config import Config


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


@pytest.fixture
def config() -> Config:
    return Config(
        anthropic_api_key="test-key",
        slo_error_rate_percent=1.0,
        slo_latency_p99_ms=500.0,
        poll_interval_seconds=0.05,
    )


@pytest.fixture
def mock_prometheus_healthy(mocker: MockerFixture) -> object:
    prom = mocker.MagicMock()
    prom.get_frontend_http_error_rate.return_value = 0.0
    prom.get_frontend_p99_latency_ms.return_value = 100.0
    prom.get_container_restart_delta.return_value = 0
    return prom


@pytest.fixture
def mock_prometheus_breached(mocker: MockerFixture) -> object:
    prom = mocker.MagicMock()
    prom.get_frontend_http_error_rate.return_value = 5.0
    prom.get_frontend_p99_latency_ms.return_value = 100.0
    prom.get_container_restart_delta.return_value = 0
    return prom


@pytest.mark.asyncio
async def test_slo_breached_published_when_threshold_exceeded(
    bus: EventBus, mock_prometheus_breached: object, config: Config
) -> None:
    agent = SentinelAgent(bus=bus, prometheus=mock_prometheus_breached, config=config)

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.SLO_BREACHED, capture)

    await agent.start()
    await asyncio.sleep(0.15)
    await agent.stop()

    assert any(m.type == MessageType.SLO_BREACHED for m in published)


@pytest.mark.asyncio
async def test_no_spam_on_repeated_breach(
    bus: EventBus, mock_prometheus_breached: object, config: Config
) -> None:
    agent = SentinelAgent(bus=bus, prometheus=mock_prometheus_breached, config=config)

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.SLO_BREACHED, capture)

    await agent.start()
    await asyncio.sleep(0.3)
    await agent.stop()

    breached_events = [m for m in published if m.type == MessageType.SLO_BREACHED]
    assert len(breached_events) == 1


@pytest.mark.asyncio
async def test_slo_recovered_published_after_breach(
    bus: EventBus, config: Config, mocker: MockerFixture
) -> None:
    prom = mocker.MagicMock()
    call_count = {"n": 0}

    def error_rate_side_effect() -> float:
        call_count["n"] += 1
        return 5.0 if call_count["n"] == 1 else 0.0

    prom.get_frontend_http_error_rate.side_effect = error_rate_side_effect
    prom.get_frontend_p99_latency_ms.return_value = 100.0
    prom.get_container_restart_delta.return_value = 0

    agent = SentinelAgent(bus=bus, prometheus=prom, config=config)

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.SLO_BREACHED, capture)
    bus.subscribe(MessageType.SLO_RECOVERED, capture)

    await agent.start()
    await asyncio.sleep(0.3)
    await agent.stop()

    types = [m.type for m in published]
    assert MessageType.SLO_BREACHED in types
    assert MessageType.SLO_RECOVERED in types


@pytest.mark.asyncio
async def test_breach_carries_latest_attack_correlation_id(
    bus: EventBus, mock_prometheus_breached: object, config: Config
) -> None:
    agent = SentinelAgent(bus=bus, prometheus=mock_prometheus_breached, config=config)

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.SLO_BREACHED, capture)

    await agent.handle(
        AgentMessage(
            sender="network_chaos",
            type=MessageType.ATTACK_INITIATED,
            payload={},
            correlation_id="attack-correlation",
            timestamp=time.time(),
        )
    )
    await agent._transition(breached=True, reason="error_rate_exceeded")

    assert published[0].correlation_id == "attack-correlation"


def test_telemetry_unavailable_is_treated_as_breach(
    bus: EventBus, config: Config, mocker: MockerFixture
) -> None:
    prom = mocker.MagicMock()
    prom.get_frontend_http_error_rate.side_effect = MetricsUnavailableError("no data")
    agent = SentinelAgent(bus=bus, prometheus=prom, config=config)

    breached, reason = agent._check_slos()

    assert breached is True
    assert reason == "telemetry_unavailable"
