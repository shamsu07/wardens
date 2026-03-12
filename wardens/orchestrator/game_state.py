"""Game state models for the WARDENS adversarial game loop."""

from enum import IntEnum

from pydantic import BaseModel, Field


class EscalationLevel(IntEnum):
    """Escalation levels controlling attack complexity."""

    ONE = 1
    TWO = 2
    THREE = 3


class RoundResult(BaseModel):
    """Immutable record of a single completed round's outcome."""

    round_number: int
    attack_vector: str
    detection_time_seconds: float | None
    remediation_time_seconds: float | None
    breach_duration_seconds: float | None
    slo_breached: bool
    red_score: float
    blue_score: float


class GameState(BaseModel):
    """Mutable game state owned exclusively by the OrchestratorAgent."""

    current_round: int = 0
    escalation_level: EscalationLevel = EscalationLevel.ONE
    total_red_score: float = 0.0
    total_blue_score: float = 0.0
    round_history: list[RoundResult] = Field(default_factory=list)
    active_attacks: list[str] = Field(default_factory=list)
