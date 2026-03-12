"""Unit tests for the Scorer."""

from wardens.orchestrator.game_state import RoundResult
from wardens.orchestrator.scorer import Scorer


def _make_result(**kwargs: object) -> RoundResult:
    defaults: dict[str, object] = {
        "round_number": 1,
        "attack_vector": "network_chaos",
        "detection_time_seconds": None,
        "remediation_time_seconds": None,
        "breach_duration_seconds": None,
        "slo_breached": False,
        "red_score": 0.0,
        "blue_score": 0.0,
    }
    defaults.update(kwargs)
    return RoundResult(**defaults)


def test_red_scores_when_undetected() -> None:
    scorer = Scorer()
    result = _make_result(detection_time_seconds=None)
    scored = scorer.score_round(result)
    assert scored.red_score > 0.0
    assert scored.blue_score == 0.0


def test_red_scores_when_detection_slow() -> None:
    scorer = Scorer()
    result = _make_result(detection_time_seconds=90.0)
    scored = scorer.score_round(result)
    assert scored.red_score > 0.0


def test_blue_scores_when_fast_detection() -> None:
    scorer = Scorer()
    result = _make_result(detection_time_seconds=10.0, slo_breached=True)
    scored = scorer.score_round(result)
    assert scored.blue_score > 0.0


def test_blue_scores_when_fast_remediation() -> None:
    scorer = Scorer()
    result = _make_result(
        detection_time_seconds=10.0,
        remediation_time_seconds=20.0,
        slo_breached=True,
    )
    scored = scorer.score_round(result)
    assert scored.blue_score > 0.0


def test_red_scores_for_long_slo_breach() -> None:
    scorer = Scorer()
    result = _make_result(
        detection_time_seconds=10.0,
        breach_duration_seconds=200.0,
        slo_breached=True,
    )
    scored = scorer.score_round(result)
    assert scored.red_score > 0.0


def test_no_blue_score_when_detection_slow() -> None:
    scorer = Scorer()
    result = _make_result(detection_time_seconds=45.0)
    scored = scorer.score_round(result)
    assert scored.blue_score == 0.0
