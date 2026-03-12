"""Unit tests for the AnomalyDetectorAgent."""

import pytest
from pytest_mock import MockerFixture

from wardens.agents.blue.anomaly_detector import AnomalyDetectorAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


@pytest.fixture
def mock_prometheus(mocker: MockerFixture) -> object:
    prom = mocker.MagicMock()
    prom.get_frontend_http_error_rate.return_value = 5.0
    prom.get_frontend_p99_latency_ms.return_value = 800.0
    prom.get_container_restart_delta.return_value = 0
    return prom


@pytest.mark.asyncio
async def test_anomaly_detected_published_on_slo_breach(
    bus: EventBus, mock_prometheus: object
) -> None:
    agent = AnomalyDetectorAgent(bus=bus, prometheus=mock_prometheus)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.ANOMALY_DETECTED, capture)

    await bus.publish(
        AgentMessage(
            sender="sentinel",
            type=MessageType.SLO_BREACHED,
            payload={"reason": "threshold_exceeded"},
            correlation_id="test-cid",
        )
    )

    assert len(published) == 1
    assert published[0].type == MessageType.ANOMALY_DETECTED


@pytest.mark.asyncio
async def test_anomaly_report_contains_degraded_services(
    bus: EventBus, mock_prometheus: object
) -> None:
    agent = AnomalyDetectorAgent(bus=bus, prometheus=mock_prometheus)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.ANOMALY_DETECTED, capture)

    await bus.publish(
        AgentMessage(
            sender="sentinel",
            type=MessageType.SLO_BREACHED,
            payload={},
        )
    )

    payload = published[0].payload
    assert "degraded_services" in payload
    assert "analysis_window_start" in payload
    assert "analysis_window_end" in payload


@pytest.mark.asyncio
async def test_correlation_id_propagated(bus: EventBus, mock_prometheus: object) -> None:
    agent = AnomalyDetectorAgent(bus=bus, prometheus=mock_prometheus)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.ANOMALY_DETECTED, capture)

    await bus.publish(
        AgentMessage(
            sender="sentinel",
            type=MessageType.SLO_BREACHED,
            payload={},
            correlation_id="chain-id",
        )
    )

    assert published[0].correlation_id == "chain-id"
