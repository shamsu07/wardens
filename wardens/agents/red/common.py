"""Shared helpers for red-team agents."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

from wardens.agents.base import BaseAgent
from wardens.bus.messages import AgentMessage, MessageType

if TYPE_CHECKING:
    from collections.abc import Iterable

    from wardens.bus.event_bus import EventBus


@dataclass(frozen=True, slots=True)
class RoundSelection:
    """Normalised round selection payload from the orchestrator."""

    escalation_level: int
    target_service: str


class StrategyAwareRedAgent(BaseAgent):
    """Base class for red agents that respect round selection and mutation state."""

    ATTACK_VECTOR: ClassVar[str]

    def __init__(self, agent_id: str, bus: EventBus) -> None:
        """Initialise shared red-agent strategy state."""
        super().__init__(agent_id, bus)
        self._preferred_target_service: str | None = None

    def subscribe_round_lifecycle(self) -> None:
        """Subscribe the agent to the standard round lifecycle messages."""
        for message_type in (
            MessageType.ROUND_START,
            MessageType.ROUND_END,
            MessageType.STRATEGY_MUTATE,
        ):
            self._bus.subscribe(message_type, self.handle)

    def selected_round(
        self,
        message: AgentMessage,
        *,
        default_target_service: str = "",
    ) -> RoundSelection | None:
        """Return round selection when this agent is the chosen attack vector."""
        attack_vector = str(message.payload.get("attack_vector", ""))
        if attack_vector != self.ATTACK_VECTOR:
            self._log.debug("round_skipped_unselected", selected_vector=attack_vector)
            return None

        return RoundSelection(
            escalation_level=int(str(message.payload.get("escalation_level", 1))),
            target_service=str(
                message.payload.get(
                    "target_service",
                    self._preferred_target_service or default_target_service,
                )
            ),
        )

    def apply_strategy_mutation(self, message: AgentMessage) -> bool:
        """Update the preferred target when the orchestrator selects this vector."""
        recommended_vector = str(message.payload.get("recommended_vector", ""))
        if recommended_vector != self.ATTACK_VECTOR:
            return False

        target_service = str(message.payload.get("target_service", ""))
        self._preferred_target_service = target_service
        self._log.info(
            "strategy_mutation_received",
            recommended_vector=recommended_vector,
            target_service=target_service,
        )
        return True


def prioritized_targets(
    target_service: str,
    default_targets: Iterable[str],
    *,
    exclude: frozenset[str] = frozenset(),
    limit: int | None = None,
) -> list[str]:
    """Return default targets with the preferred target moved to the front."""
    targets: list[str] = []

    if target_service and target_service not in exclude:
        targets.append(target_service)

    for service in default_targets:
        if service not in targets and service not in exclude:
            targets.append(service)

    if limit is None:
        return targets
    return targets[:limit]
