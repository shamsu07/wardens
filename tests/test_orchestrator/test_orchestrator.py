"""Unit tests for the OrchestratorAgent."""

import json
import time

import pytest
from pytest_mock import MockerFixture

from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.config import Config
from wardens.orchestrator.game_state import EscalationLevel, RoundResult
from wardens.orchestrator.orchestrator import OrchestratorAgent


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


@pytest.fixture
def config() -> Config:
    return Config(anthropic_api_key="test-key", total_rounds=3)


def _make_result(round_number: int, red: float, blue: float) -> RoundResult:
    return RoundResult(
        round_number=round_number,
        attack_vector="network_chaos",
        detection_time_seconds=10.0,
        remediation_time_seconds=20.0,
        breach_duration_seconds=30.0,
        slo_breached=True,
        red_score=red,
        blue_score=blue,
    )


def _make_mutation_response() -> str:
    return json.dumps(
        {
            "recommended_vector": "resource_starvation",
            "target_service": "cartservice",
            "escalation_adjustment": 1,
            "reasoning": "blue adapts quickly to network chaos",
        }
    )


@pytest.mark.asyncio
async def test_strategy_mutation_called_after_3_blue_wins(
    bus: EventBus, config: Config, mocker: MockerFixture
) -> None:
    anthropic_mock = mocker.MagicMock()
    content_mock = mocker.MagicMock()
    content_mock.text = _make_mutation_response()
    anthropic_mock.messages.create.return_value.content = [content_mock]

    orchestrator = OrchestratorAgent(bus=bus, config=config, anthropic_client=anthropic_mock)
    await orchestrator.start()

    orchestrator._state.round_history = [
        _make_result(1, red=0.0, blue=4.0),
        _make_result(2, red=0.0, blue=4.0),
        _make_result(3, red=0.0, blue=4.0),
    ]

    await orchestrator._maybe_mutate_strategy()

    anthropic_mock.messages.create.assert_called_once()


@pytest.mark.asyncio
async def test_strategy_mutation_not_called_when_blue_win_rate_low(
    bus: EventBus, config: Config, mocker: MockerFixture
) -> None:
    anthropic_mock = mocker.MagicMock()

    orchestrator = OrchestratorAgent(bus=bus, config=config, anthropic_client=anthropic_mock)
    await orchestrator.start()

    orchestrator._state.round_history = [
        _make_result(1, red=3.0, blue=0.0),
        _make_result(2, red=3.0, blue=0.0),
        _make_result(3, red=3.0, blue=0.0),
    ]

    await orchestrator._maybe_mutate_strategy()

    anthropic_mock.messages.create.assert_not_called()


@pytest.mark.asyncio
async def test_escalation_level_clamped_after_mutation(
    bus: EventBus, config: Config, mocker: MockerFixture
) -> None:
    anthropic_mock = mocker.MagicMock()
    content_mock = mocker.MagicMock()
    content_mock.text = json.dumps(
        {
            "recommended_vector": "cascade",
            "target_service": "frontend",
            "escalation_adjustment": 99,
            "reasoning": "escalate hard",
        }
    )
    anthropic_mock.messages.create.return_value.content = [content_mock]

    orchestrator = OrchestratorAgent(bus=bus, config=config, anthropic_client=anthropic_mock)
    await orchestrator.start()

    orchestrator._state.round_history = [
        _make_result(1, red=0.0, blue=4.0),
        _make_result(2, red=0.0, blue=4.0),
        _make_result(3, red=0.0, blue=4.0),
    ]

    await orchestrator._maybe_mutate_strategy()

    assert orchestrator.state.escalation_level == EscalationLevel.THREE


@pytest.mark.asyncio
async def test_recovery_timing_is_recorded_on_slo_recovered(
    bus: EventBus, config: Config, mocker: MockerFixture
) -> None:
    anthropic_mock = mocker.MagicMock()
    orchestrator = OrchestratorAgent(bus=bus, config=config, anthropic_client=anthropic_mock)
    await orchestrator.start()
    orchestrator._round_start_time = time.monotonic() - 5.0

    await orchestrator.handle(
        AgentMessage(
            sender="sentinel",
            type=MessageType.SLO_BREACHED,
            payload={},
            correlation_id="attack-correlation",
        )
    )
    await orchestrator.handle(
        AgentMessage(
            sender="sentinel",
            type=MessageType.SLO_RECOVERED,
            payload={},
            correlation_id="attack-correlation",
        )
    )

    assert orchestrator._remediation_time is not None
    assert orchestrator._breach_duration_seconds is not None
