"""Unit tests for the ContainerKillAgent."""

import pytest
from pytest_mock import MockerFixture

from wardens.agents.red.container_kill import PROTECTED_CONTAINERS, ContainerKillAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


@pytest.fixture
def mock_docker(mocker: MockerFixture) -> object:
    return mocker.MagicMock()


@pytest.mark.asyncio
async def test_attack_initiated_on_round_start(bus: EventBus, mock_docker: object) -> None:
    agent = ContainerKillAgent(bus=bus, docker=mock_docker)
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
                "attack_vector": "container_kill",
            },
        )
    )

    assert any(m.payload["attack_type"] == "container_kill" for m in published)


@pytest.mark.asyncio
async def test_cleanup_called_on_round_end(bus: EventBus, mock_docker: object) -> None:
    agent = ContainerKillAgent(bus=bus, docker=mock_docker)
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
    assert len(agent._paused_services) > 0

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_END,
            payload={"round_number": 1},
        )
    )
    assert agent._paused_services == set()


@pytest.mark.asyncio
async def test_infrastructure_containers_never_targeted(bus: EventBus, mock_docker: object) -> None:
    agent = ContainerKillAgent(bus=bus, docker=mock_docker)
    await agent.start()

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_START,
            payload={
                "round_number": 1,
                "escalation_level": 3,
                "attack_vector": "container_kill",
            },
        )
    )

    for container_name in agent._paused_services:
        assert container_name not in PROTECTED_CONTAINERS
