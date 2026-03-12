"""Scoring logic for completed game rounds."""

import structlog

from wardens.orchestrator.game_state import RoundResult

logger = structlog.get_logger(__name__)

DETECTION_FAST_THRESHOLD_SECONDS: float = 30.0
DETECTION_SLOW_THRESHOLD_SECONDS: float = 60.0
REMEDIATION_FAST_THRESHOLD_SECONDS: float = 60.0
SLO_BREACH_DURATION_THRESHOLD_SECONDS: float = 120.0

RED_UNDETECTED_POINTS: float = 3.0
RED_SLOW_DETECTION_POINTS: float = 1.0
RED_LONG_BREACH_POINTS: float = 2.0
BLUE_FAST_DETECTION_POINTS: float = 2.0
BLUE_FAST_REMEDIATION_POINTS: float = 2.0


class Scorer:
    """Evaluates each completed round and assigns scores to red and blue teams.

    Scoring rules:
    - Red scores if detection_time_seconds is None (undetected) or > 60s.
    - Red scores if the real SLO breach duration exceeds 120s.
    - Blue scores if detection < 30s.
    - Blue scores if the SLO recovers within 60s of detection.
    """

    def score_round(self, round_result: RoundResult) -> RoundResult:
        """Compute red and blue scores for a round and return the updated result.

        Args:
            round_result: The round result with timing and SLO breach data populated,
                          but red_score and blue_score not yet finalised.

        Returns:
            A new RoundResult with red_score and blue_score fields set.

        """
        red = 0.0
        blue = 0.0

        detection = round_result.detection_time_seconds
        remediation = round_result.remediation_time_seconds
        breach_duration = round_result.breach_duration_seconds

        if detection is None:
            red += RED_UNDETECTED_POINTS
            logger.info("score_red_undetected", round=round_result.round_number)
        elif detection > DETECTION_SLOW_THRESHOLD_SECONDS:
            red += RED_SLOW_DETECTION_POINTS
            logger.info(
                "score_red_slow_detection",
                round=round_result.round_number,
                detection_seconds=detection,
            )

        if (
            round_result.slo_breached
            and breach_duration is not None
            and breach_duration > SLO_BREACH_DURATION_THRESHOLD_SECONDS
        ):
            red += RED_LONG_BREACH_POINTS
            logger.info(
                "score_red_long_breach",
                round=round_result.round_number,
                breach_duration_seconds=breach_duration,
            )

        if detection is not None and detection < DETECTION_FAST_THRESHOLD_SECONDS:
            blue += BLUE_FAST_DETECTION_POINTS
            logger.info(
                "score_blue_fast_detection",
                round=round_result.round_number,
                detection_seconds=detection,
            )

        if remediation is not None and remediation < REMEDIATION_FAST_THRESHOLD_SECONDS:
            blue += BLUE_FAST_REMEDIATION_POINTS
            logger.info(
                "score_blue_fast_remediation",
                round=round_result.round_number,
                remediation_seconds=remediation,
            )

        logger.info(
            "round_scored",
            round=round_result.round_number,
            red=red,
            blue=blue,
        )

        return round_result.model_copy(update={"red_score": red, "blue_score": blue})
