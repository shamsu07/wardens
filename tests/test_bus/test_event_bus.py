"""Unit tests for the async EventBus."""

import pytest

from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType


@pytest.mark.asyncio
async def test_subscribe_and_publish_delivers_message(mock_bus: EventBus) -> None:
    received: list[AgentMessage] = []

    async def handler(msg: AgentMessage) -> None:
        received.append(msg)

    message = AgentMessage(
        sender="test",
        type=MessageType.ROUND_START,
        payload={"round_number": 1},
    )
    mock_bus.subscribe(MessageType.ROUND_START, handler)
    await mock_bus.publish(message)

    assert len(received) == 1
    assert received[0].id == message.id


@pytest.mark.asyncio
async def test_multiple_subscribers_all_called(mock_bus: EventBus) -> None:
    calls: list[str] = []

    async def handler_a(_msg: AgentMessage) -> None:
        calls.append("a")

    async def handler_b(_msg: AgentMessage) -> None:
        calls.append("b")

    message = AgentMessage(
        sender="test",
        type=MessageType.ROUND_START,
        payload={},
    )
    mock_bus.subscribe(MessageType.ROUND_START, handler_a)
    mock_bus.subscribe(MessageType.ROUND_START, handler_b)
    await mock_bus.publish(message)

    assert "a" in calls
    assert "b" in calls
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_unhandled_message_type_is_silently_ignored(mock_bus: EventBus) -> None:
    received: list[AgentMessage] = []

    async def handler(msg: AgentMessage) -> None:
        received.append(msg)

    mock_bus.subscribe(MessageType.ROUND_START, handler)

    other_message = AgentMessage(
        sender="test",
        type=MessageType.ROUND_END,
        payload={},
    )
    await mock_bus.publish(other_message)

    assert received == []


@pytest.mark.asyncio
async def test_publish_with_no_subscribers_does_not_error(mock_bus: EventBus) -> None:
    message = AgentMessage(
        sender="test",
        type=MessageType.SLO_BREACHED,
        payload={},
    )
    await mock_bus.publish(message)


@pytest.mark.asyncio
async def test_correlation_id_propagates(mock_bus: EventBus) -> None:
    received: list[AgentMessage] = []

    async def handler(msg: AgentMessage) -> None:
        received.append(msg)

    message = AgentMessage(
        sender="test",
        type=MessageType.ATTACK_INITIATED,
        payload={},
        correlation_id="my-correlation-id",
    )
    mock_bus.subscribe(MessageType.ATTACK_INITIATED, handler)
    await mock_bus.publish(message)

    assert received[0].correlation_id == "my-correlation-id"
