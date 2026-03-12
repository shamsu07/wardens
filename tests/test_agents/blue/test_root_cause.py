"""Unit tests for the RootCauseAgent."""

import json

import pytest
from pytest_mock import MockerFixture

from wardens.agents.blue.root_cause import RootCauseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.config import Config


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


@pytest.fixture
def config() -> Config:
    return Config(anthropic_api_key="test-key")


def _make_valid_claude_response() -> str:
    return json.dumps(
        {
            "suspected_vector": "network_chaos",
            "affected_service_chain": ["frontend", "productcatalogservice"],
            "confidence": 0.9,
            "recommended_remediation": "remove_toxics",
            "remediation_target": "frontend_productcatalog",
        }
    )


@pytest.mark.asyncio
async def test_root_cause_identified_published(
    bus: EventBus, config: Config, mocker: MockerFixture
) -> None:
    anthropic_mock = mocker.MagicMock()
    content_mock = mocker.MagicMock()
    content_mock.text = _make_valid_claude_response()
    anthropic_mock.messages.create.return_value.content = [content_mock]

    agent = RootCauseAgent(bus=bus, config=config, anthropic_client=anthropic_mock)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.ROOT_CAUSE_IDENTIFIED, capture)

    await bus.publish(
        AgentMessage(
            sender="anomaly_detector",
            type=MessageType.ANOMALY_DETECTED,
            payload={
                "degraded_services": [],
                "analysis_window_start": "",
                "analysis_window_end": "",
            },
        )
    )

    assert len(published) == 1
    assert published[0].payload["suspected_vector"] == "network_chaos"
    assert published[0].payload["confidence"] == 0.9


@pytest.mark.asyncio
async def test_invalid_json_from_claude_falls_back_gracefully(
    bus: EventBus, config: Config, mocker: MockerFixture
) -> None:
    anthropic_mock = mocker.MagicMock()
    content_mock = mocker.MagicMock()
    content_mock.text = "This is not valid JSON at all!!!"
    anthropic_mock.messages.create.return_value.content = [content_mock]

    agent = RootCauseAgent(bus=bus, config=config, anthropic_client=anthropic_mock)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.ROOT_CAUSE_IDENTIFIED, capture)

    await bus.publish(
        AgentMessage(
            sender="anomaly_detector",
            type=MessageType.ANOMALY_DETECTED,
            payload={"degraded_services": []},
        )
    )

    assert len(published) == 1
    assert published[0].payload["confidence"] == 0.0
    assert published[0].payload["suspected_vector"] == "unknown"


@pytest.mark.asyncio
async def test_schema_mismatch_falls_back_gracefully(
    bus: EventBus, config: Config, mocker: MockerFixture
) -> None:
    anthropic_mock = mocker.MagicMock()
    content_mock = mocker.MagicMock()
    content_mock.text = json.dumps({"unexpected_field": "value"})
    anthropic_mock.messages.create.return_value.content = [content_mock]

    agent = RootCauseAgent(bus=bus, config=config, anthropic_client=anthropic_mock)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.ROOT_CAUSE_IDENTIFIED, capture)

    await bus.publish(
        AgentMessage(
            sender="anomaly_detector",
            type=MessageType.ANOMALY_DETECTED,
            payload={"degraded_services": []},
        )
    )

    assert published[0].payload["confidence"] == 0.0
