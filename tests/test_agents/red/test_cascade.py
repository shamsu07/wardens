"""Unit tests for the CascadeAgent."""

import pytest
from pytest_mock import MockerFixture

from wardens.agents.red.cascade import CascadeAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


@pytest.fixture
def mock_toxiproxy(mocker: MockerFixture) -> object:
    return mocker.MagicMock()


@pytest.fixture
def mock_docker(mocker: MockerFixture) -> object:
    return mocker.MagicMock()


@pytest.mark.asyncio
async def test_cascade_is_noop_at_escalation_level_1(
    bus: EventBus, mock_toxiproxy: object, mock_docker: object
) -> None:
    agent = CascadeAgent(bus=bus, toxiproxy=mock_toxiproxy, docker=mock_docker)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.ATTACK_INITIATED, capture)

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_START,
            payload={
                "round_number": 1,
                "escalation_level": 1,
                "attack_vector": "cascade",
            },
        )
    )

    assert published == []


@pytest.mark.asyncio
async def test_cascade_attack_at_escalation_level_2(
    bus: EventBus, mock_toxiproxy: object, mock_docker: object
) -> None:
    agent = CascadeAgent(bus=bus, toxiproxy=mock_toxiproxy, docker=mock_docker)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.ATTACK_INITIATED, capture)
    bus.subscribe(MessageType.ATTACK_COMPLETED, capture)

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_START,
            payload={
                "round_number": 1,
                "escalation_level": 2,
                "attack_vector": "cascade",
            },
        )
    )

    initiated = [m for m in published if m.type == MessageType.ATTACK_INITIATED]
    assert len(initiated) == 1
    assert initiated[0].payload["attack_type"] == "cascade"


@pytest.mark.asyncio
async def test_cleanup_on_round_end(
    bus: EventBus, mock_toxiproxy: object, mock_docker: object
) -> None:
    agent = CascadeAgent(bus=bus, toxiproxy=mock_toxiproxy, docker=mock_docker)
    await agent.start()

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_START,
            payload={
                "round_number": 1,
                "escalation_level": 2,
                "attack_vector": "cascade",
            },
        )
    )

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_END,
            payload={"round_number": 1},
        )
    )

    assert agent._active_proxy is None
    assert agent._paused_service is None
