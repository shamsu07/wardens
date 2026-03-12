"""Unit tests for the NetworkChaosAgent."""

import pytest
from pytest_mock import MockerFixture

from wardens.agents.red.network_chaos import NetworkChaosAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


@pytest.fixture
def mock_toxiproxy(mocker: MockerFixture) -> object:
    return mocker.MagicMock()


@pytest.mark.asyncio
async def test_attack_initiated_on_round_start(bus: EventBus, mock_toxiproxy: object) -> None:
    agent = NetworkChaosAgent(bus=bus, toxiproxy=mock_toxiproxy)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.ATTACK_INITIATED, capture)
    bus.subscribe(MessageType.ATTACK_COMPLETED, capture)

    round_start = AgentMessage(
        sender="orchestrator",
        type=MessageType.ROUND_START,
        payload={
            "round_number": 1,
            "escalation_level": 1,
            "attack_vector": "network_chaos",
        },
    )
    await bus.publish(round_start)

    initiated = [m for m in published if m.type == MessageType.ATTACK_INITIATED]
    completed = [m for m in published if m.type == MessageType.ATTACK_COMPLETED]
    assert len(initiated) == 1
    assert len(completed) == 1
    assert initiated[0].payload["attack_type"] == "network_chaos"


@pytest.mark.asyncio
async def test_cleanup_called_on_round_end(bus: EventBus, mock_toxiproxy: object) -> None:
    agent = NetworkChaosAgent(bus=bus, toxiproxy=mock_toxiproxy)
    await agent.start()

    round_start = AgentMessage(
        sender="orchestrator",
        type=MessageType.ROUND_START,
        payload={
            "round_number": 1,
            "escalation_level": 1,
            "attack_vector": "network_chaos",
        },
    )
    await bus.publish(round_start)

    round_end = AgentMessage(
        sender="orchestrator",
        type=MessageType.ROUND_END,
        payload={"round_number": 1},
    )
    await bus.publish(round_end)

    assert agent._active_proxies == []


@pytest.mark.asyncio
async def test_stop_cleans_up_toxics(bus: EventBus, mock_toxiproxy: object) -> None:
    agent = NetworkChaosAgent(bus=bus, toxiproxy=mock_toxiproxy)
    await agent.start()

    round_start = AgentMessage(
        sender="orchestrator",
        type=MessageType.ROUND_START,
        payload={
            "round_number": 1,
            "escalation_level": 1,
            "attack_vector": "network_chaos",
        },
    )
    await bus.publish(round_start)

    assert len(agent._active_proxies) > 0
    await agent.stop()
    assert agent._active_proxies == []


@pytest.mark.asyncio
async def test_round_is_skipped_when_vector_not_selected(
    bus: EventBus, mock_toxiproxy: object
) -> None:
    agent = NetworkChaosAgent(bus=bus, toxiproxy=mock_toxiproxy)
    await agent.start()

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_START,
            payload={
                "round_number": 1,
                "escalation_level": 1,
                "attack_vector": "container_kill",
            },
        )
    )

    mock_toxiproxy.add_toxic.assert_not_called()
