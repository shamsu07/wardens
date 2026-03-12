"""Unit tests for the GameState model."""

from wardens.orchestrator.game_state import EscalationLevel, GameState, RoundResult


def _make_result(round_number: int, red: float, blue: float) -> RoundResult:
    return RoundResult(
        round_number=round_number,
        attack_vector="network_chaos",
        detection_time_seconds=15.0,
        remediation_time_seconds=30.0,
        breach_duration_seconds=45.0,
        slo_breached=True,
        red_score=red,
        blue_score=blue,
    )


def test_round_history_appends_correctly() -> None:
    state = GameState()
    r1 = _make_result(1, red=1.0, blue=2.0)
    r2 = _make_result(2, red=3.0, blue=1.0)
    state.round_history.append(r1)
    state.round_history.append(r2)

    assert len(state.round_history) == 2
    assert state.round_history[0].round_number == 1
    assert state.round_history[1].round_number == 2


def test_escalation_level_updates() -> None:
    state = GameState()
    assert state.escalation_level == EscalationLevel.ONE
    state.escalation_level = EscalationLevel.TWO
    assert state.escalation_level == EscalationLevel.TWO
    state.escalation_level = EscalationLevel.THREE
    assert int(state.escalation_level) == 3


def test_active_attacks_list_starts_empty() -> None:
    state = GameState()
    assert state.active_attacks == []


def test_default_scores_are_zero() -> None:
    state = GameState()
    assert state.total_red_score == 0.0
    assert state.total_blue_score == 0.0


def test_scores_accumulate() -> None:
    state = GameState()
    state.total_red_score += 3.0
    state.total_blue_score += 4.0
    assert state.total_red_score == 3.0
    assert state.total_blue_score == 4.0
