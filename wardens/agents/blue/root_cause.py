"""RootCauseAgent — asks Claude to identify the root cause of detected anomalies."""

import json
from typing import ClassVar

import anthropic
import structlog
from pydantic import BaseModel, ValidationError

from wardens.agents.base import BaseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.config import Config

logger = structlog.get_logger(__name__)


class RootCauseAnalysis(BaseModel):
    """Validated schema for Claude's root cause analysis response."""

    suspected_vector: str
    affected_service_chain: list[str]
    confidence: float
    recommended_remediation: str
    remediation_target: str


class RootCauseAgent(BaseAgent):
    """Blue-team agent that uses Claude to identify the root cause of anomalies.

    Subscribes to ANOMALY_DETECTED. Sends the anomaly report plus recent attack
    history to Claude and publishes a validated ROOT_CAUSE_IDENTIFIED message.
    If Claude returns invalid JSON or the schema does not match, the agent logs the
    error and publishes with confidence=0.0 rather than crashing.
    """

    AGENT_ID: ClassVar[str] = "root_cause"

    def __init__(
        self,
        bus: EventBus,
        config: Config,
        anthropic_client: anthropic.Anthropic,
    ) -> None:
        """Initialise the RootCauseAgent.

        Args:
            bus: Shared event bus.
            config: Application configuration (holds the API key, indirectly).
            anthropic_client: Pre-constructed Anthropic API client.
        """
        super().__init__(self.AGENT_ID, bus)
        self._config = config
        self._anthropic = anthropic_client
        self._recent_attacks: list[dict[str, object]] = []

    async def start(self) -> None:
        """Start the agent and register event subscriptions."""
        self._bus.subscribe(MessageType.ANOMALY_DETECTED, self.handle)
        self._bus.subscribe(MessageType.ATTACK_COMPLETED, self._record_attack)
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the agent."""
        self._log.info("agent_stopped")

    async def handle(self, message: AgentMessage) -> None:
        """Handle an ANOMALY_DETECTED event and query Claude for root cause.

        Args:
            message: ANOMALY_DETECTED message from the AnomalyDetectorAgent.
        """
        try:
            analysis = await self._query_claude(message.payload)
            await self.publish(
                AgentMessage(
                    sender=self.agent_id,
                    type=MessageType.ROOT_CAUSE_IDENTIFIED,
                    payload=analysis.model_dump(),
                    correlation_id=message.correlation_id,
                )
            )
        except Exception:
            self._log.exception("root_cause_analysis_failed")
            await self._publish_fallback(message.correlation_id)

    async def _record_attack(self, message: AgentMessage) -> None:
        """Keep a short rolling history of recent attacks for context.

        Args:
            message: ATTACK_COMPLETED message.
        """
        self._recent_attacks.append(
            {
                "attack_type": message.payload.get("attack_type"),
                "targets": message.payload.get("targets"),
                "timestamp": message.timestamp,
            }
        )
        self._recent_attacks = self._recent_attacks[-3:]

    async def _query_claude(self, anomaly_payload: dict[str, object]) -> RootCauseAnalysis:
        """Send the anomaly report to Claude and parse its response.

        Args:
            anomaly_payload: The structured anomaly report from AnomalyDetectorAgent.

        Returns:
            A validated RootCauseAnalysis instance.

        Raises:
            json.JSONDecodeError: If Claude returns non-JSON text.
            ValidationError: If Claude's JSON does not match the expected schema.
        """
        from wardens.orchestrator.prompts import build_root_cause_prompt

        prompt = build_root_cause_prompt(anomaly_payload, self._recent_attacks)
        response = self._anthropic.messages.create(
            model="claude-opus-4-5",
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text  # type: ignore[union-attr]
        data = json.loads(raw)
        return RootCauseAnalysis.model_validate(data)

    async def _publish_fallback(self, correlation_id: str | None) -> None:
        """Publish a zero-confidence ROOT_CAUSE_IDENTIFIED on Claude failure.

        Args:
            correlation_id: The correlation ID to carry forward.
        """
        fallback = RootCauseAnalysis(
            suspected_vector="unknown",
            affected_service_chain=[],
            confidence=0.0,
            recommended_remediation="unknown",
            remediation_target="unknown",
        )
        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ROOT_CAUSE_IDENTIFIED,
                payload=fallback.model_dump(),
                correlation_id=correlation_id,
            )
        )
