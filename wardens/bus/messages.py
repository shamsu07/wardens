"""Agent message types for the WARDENS event bus."""

import time
import uuid
from enum import StrEnum

from pydantic import BaseModel, Field


class MessageType(StrEnum):
    """All valid message types in the WARDENS event bus."""

    ATTACK_INITIATED = "attack_initiated"
    ATTACK_COMPLETED = "attack_completed"
    ANOMALY_DETECTED = "anomaly_detected"
    ROOT_CAUSE_IDENTIFIED = "root_cause_identified"
    REMEDIATION_PROPOSED = "remediation_proposed"
    REMEDIATION_APPLIED = "remediation_applied"
    REMEDIATION_FAILED = "remediation_failed"
    SLO_BREACHED = "slo_breached"
    SLO_RECOVERED = "slo_recovered"
    STRATEGY_MUTATE = "strategy_mutate"
    ROUND_START = "round_start"
    ROUND_END = "round_end"
    SCORE_UPDATE = "score_update"


class AgentMessage(BaseModel):
    """Typed message envelope for all inter-agent communication.

    Every message flows exclusively through the EventBus. No agent holds a
    direct reference to another agent.
    """

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    sender: str
    type: MessageType
    payload: dict[str, object]
    timestamp: float = Field(default_factory=time.time)
    correlation_id: str | None = None
