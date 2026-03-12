"""Shared pytest fixtures for the WARDENS test suite."""

import pytest

from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType


@pytest.fixture
def mock_bus() -> EventBus:
    """Return a fresh EventBus instance for each test."""
    return EventBus()


@pytest.fixture
def sample_message() -> AgentMessage:
    """Return a sample ROUND_START AgentMessage for testing."""
    return AgentMessage(
        sender="test_agent",
        type=MessageType.ROUND_START,
        payload={
            "round_number": 1,
            "escalation_level": 1,
            "attack_vector": "network_chaos",
        },
        correlation_id="test-correlation-id",
    )
