"""Unit tests for the ResourceAgent."""

import pytest
from pytest_mock import MockerFixture

from wardens.agents.red.resource import ResourceAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


@pytest.fixture
def mock_docker(mocker: MockerFixture) -> object:
    docker = mocker.MagicMock()
    docker.get_container_resource_limits.return_value = {
        "cpu_quota": 100000,
        "mem_limit": 512 * 1024 * 1024,
    }
    return docker


@pytest.mark.asyncio
async def test_attack_initiated_on_round_start(bus: EventBus, mock_docker: object) -> None:
    agent = ResourceAgent(bus=bus, docker=mock_docker)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.ATTACK_INITIATED, capture)

    round_start = AgentMessage(
        sender="orchestrator",
        type=MessageType.ROUND_START,
        payload={
            "round_number": 1,
            "escalation_level": 1,
            "attack_vector": "resource_starvation",
        },
    )
    await bus.publish(round_start)

    assert any(m.payload["attack_type"] == "resource_starvation" for m in published)


@pytest.mark.asyncio
async def test_cleanup_called_on_round_end(bus: EventBus, mock_docker: object) -> None:
    agent = ResourceAgent(bus=bus, docker=mock_docker)
    await agent.start()

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_START,
            payload={
                "round_number": 1,
                "escalation_level": 1,
                "attack_vector": "resource_starvation",
            },
        )
    )
    assert len(agent._original_limits) > 0

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_END,
            payload={"round_number": 1},
        )
    )
    assert agent._original_limits == {}


@pytest.mark.asyncio
async def test_original_limits_saved_before_starvation(bus: EventBus, mock_docker: object) -> None:
    agent = ResourceAgent(bus=bus, docker=mock_docker)
    await agent.start()

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_START,
            payload={
                "round_number": 1,
                "escalation_level": 1,
                "attack_vector": "resource_starvation",
            },
        )
    )

    assert "productcatalogservice" in agent._original_limits
    assert agent._original_limits["productcatalogservice"]["cpu_quota"] == 100000


@pytest.mark.asyncio
async def test_strategy_mutation_retargets_resource_attack(
    bus: EventBus, mock_docker: object
) -> None:
    agent = ResourceAgent(bus=bus, docker=mock_docker)
    await agent.start()

    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.STRATEGY_MUTATE,
            payload={
                "recommended_vector": "resource_starvation",
                "target_service": "cartservice",
            },
        )
    )
    await bus.publish(
        AgentMessage(
            sender="orchestrator",
            type=MessageType.ROUND_START,
            payload={
                "round_number": 1,
                "escalation_level": 1,
                "attack_vector": "resource_starvation",
            },
        )
    )

    mock_docker.get_container_resource_limits.assert_called_with("cartservice")
