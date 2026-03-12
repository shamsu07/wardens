"""Unit tests for the RemediationAgent."""

import pytest
from pytest_mock import MockerFixture

from wardens.agents.blue.remediation import RemediationAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


@pytest.fixture
def mock_docker(mocker: MockerFixture) -> object:
    return mocker.MagicMock()


@pytest.fixture
def mock_toxiproxy(mocker: MockerFixture) -> object:
    return mocker.MagicMock()


@pytest.mark.asyncio
async def test_remediation_applied_on_restart_container(
    bus: EventBus, mock_docker: object, mock_toxiproxy: object
) -> None:
    agent = RemediationAgent(bus=bus, docker=mock_docker, toxiproxy=mock_toxiproxy)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.REMEDIATION_APPLIED, capture)

    await bus.publish(
        AgentMessage(
            sender="root_cause",
            type=MessageType.ROOT_CAUSE_IDENTIFIED,
            payload={
                "recommended_remediation": "restart_container",
                "remediation_target": "productcatalogservice",
                "suspected_vector": "container_kill",
                "affected_service_chain": [],
                "confidence": 0.9,
            },
        )
    )

    assert len(published) == 1
    assert published[0].payload["action"] == "restart_container"


@pytest.mark.asyncio
async def test_remediation_failed_on_unknown_action(
    bus: EventBus, mock_docker: object, mock_toxiproxy: object
) -> None:
    agent = RemediationAgent(bus=bus, docker=mock_docker, toxiproxy=mock_toxiproxy)
    await agent.start()

    published: list[AgentMessage] = []

    async def capture(msg: AgentMessage) -> None:
        published.append(msg)

    bus.subscribe(MessageType.REMEDIATION_FAILED, capture)

    await bus.publish(
        AgentMessage(
            sender="root_cause",
            type=MessageType.ROOT_CAUSE_IDENTIFIED,
            payload={
                "recommended_remediation": "unknown",
                "remediation_target": "some_service",
                "suspected_vector": "unknown",
                "affected_service_chain": [],
                "confidence": 0.0,
            },
        )
    )

    assert len(published) == 1


@pytest.mark.asyncio
async def test_remove_toxics_clears_all_proxies(
    bus: EventBus, mock_docker: object, mock_toxiproxy: object
) -> None:
    agent = RemediationAgent(bus=bus, docker=mock_docker, toxiproxy=mock_toxiproxy)
    await agent.start()

    await bus.publish(
        AgentMessage(
            sender="root_cause",
            type=MessageType.ROOT_CAUSE_IDENTIFIED,
            payload={
                "recommended_remediation": "remove_toxics",
                "remediation_target": "frontend_productcatalog",
                "suspected_vector": "network_chaos",
                "affected_service_chain": [],
                "confidence": 0.8,
            },
        )
    )

    mock_toxiproxy.remove_all_toxics.assert_called()


@pytest.mark.asyncio
async def test_restore_resources_removes_limits(
    bus: EventBus, mock_docker: object, mock_toxiproxy: object
) -> None:
    agent = RemediationAgent(bus=bus, docker=mock_docker, toxiproxy=mock_toxiproxy)
    await agent.start()

    await bus.publish(
        AgentMessage(
            sender="root_cause",
            type=MessageType.ROOT_CAUSE_IDENTIFIED,
            payload={
                "recommended_remediation": "restore_resources",
                "remediation_target": "productcatalogservice",
                "suspected_vector": "resource_starvation",
                "affected_service_chain": [],
                "confidence": 0.8,
            },
        )
    )

    mock_docker.remove_container_resource_limits.assert_called_once_with("productcatalogservice")
