"""OrchestratorAgent — game loop, state management, and strategy mutation."""

import asyncio
import json
import time
from typing import ClassVar

import anthropic
import structlog

from wardens.agents.base import BaseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.config import Config
from wardens.orchestrator.game_state import EscalationLevel, GameState, RoundResult
from wardens.orchestrator.prompts import build_strategy_mutation_prompt
from wardens.orchestrator.scorer import Scorer

logger = structlog.get_logger(__name__)

BLUE_WIN_RATE_THRESHOLD: float = 0.70
MIN_ROUNDS_FOR_MUTATION: int = 3


class OrchestratorAgent(BaseAgent):
    """Central orchestrator that drives the adversarial game loop.

    Owns the GameState. Runs a fixed number of rounds. After each round it
    evaluates whether the blue team is adapting too well and, if so, calls
    Claude for a new attack strategy.
    """

    AGENT_ID: ClassVar[str] = "orchestrator"

    def __init__(
        self,
        bus: EventBus,
        config: Config,
        anthropic_client: anthropic.Anthropic,
    ) -> None:
        """Initialise the OrchestratorAgent.

        Args:
            bus: Shared event bus.
            config: Application configuration.
            anthropic_client: Pre-constructed Anthropic API client.

        """
        super().__init__(self.AGENT_ID, bus)
        self._config = config
        self._anthropic = anthropic_client
        self._state = GameState()
        self._scorer = Scorer()
        self._running = False
        self._round_start_time: float = 0.0
        self._breach_started_at: float | None = None
        self._breach_duration_seconds: float | None = None
        self._detection_time: float | None = None
        self._remediation_time: float | None = None
        self._slo_breached_in_round = False
        self._current_attack_vector = config.initial_attack_vector
        self._current_target_service = config.initial_target_service

    async def start(self) -> None:
        """Start subscribing to all message types."""
        for msg_type in MessageType:
            self._bus.subscribe(msg_type, self.handle)
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the orchestrator."""
        self._running = False
        self._log.info("agent_stopped")

    async def handle(self, message: AgentMessage) -> None:
        """Update game state based on incoming messages.

        Args:
            message: Any message published on the event bus.

        """
        try:
            if message.type == MessageType.ATTACK_INITIATED:
                self._state.active_attacks.append(message.correlation_id or message.id)
            elif message.type == MessageType.ATTACK_COMPLETED:
                cid = message.correlation_id or message.id
                if cid in self._state.active_attacks:
                    self._state.active_attacks.remove(cid)
            elif message.type == MessageType.SLO_BREACHED:
                self._slo_breached_in_round = True
                if self._detection_time is None:
                    self._detection_time = time.monotonic() - self._round_start_time
                if self._breach_started_at is None:
                    self._breach_started_at = time.monotonic()
            elif message.type == MessageType.SLO_RECOVERED:
                self._record_recovery()
        except Exception:
            self._log.exception("handle_error", message_type=message.type)

    async def run(self) -> None:
        """Execute the full game loop for the configured number of rounds."""
        self._running = True
        self._log.info("game_loop_started", total_rounds=self._config.total_rounds)

        for round_num in range(1, self._config.total_rounds + 1):
            if not self._running:
                break
            await self._run_round(round_num)
            await asyncio.sleep(2.0)

        self._log.info(
            "game_loop_finished",
            total_red=self._state.total_red_score,
            total_blue=self._state.total_blue_score,
        )

    async def _run_round(self, round_num: int) -> None:
        """Execute a single round: start, wait, end, score, maybe mutate strategy.

        Args:
            round_num: The 1-based round number.

        """
        self._state.current_round = round_num
        self._round_start_time = time.monotonic()
        self._breach_started_at = None
        self._breach_duration_seconds = None
        self._detection_time = None
        self._remediation_time = None
        self._slo_breached_in_round = False

        self._log.info(
            "round_starting",
            round=round_num,
            escalation_level=int(self._state.escalation_level),
            attack_vector=self._current_attack_vector,
        )

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ROUND_START,
                payload={
                    "round_number": round_num,
                    "escalation_level": int(self._state.escalation_level),
                    "attack_vector": self._current_attack_vector,
                    "target_service": self._current_target_service,
                },
            )
        )

        await asyncio.sleep(self._config.round_duration_seconds)

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ROUND_END,
                payload={"round_number": round_num},
            )
        )

        if self._slo_breached_in_round:
            await asyncio.sleep(self._config.post_round_observation_seconds)
        self._close_open_breach()

        result = RoundResult(
            round_number=round_num,
            attack_vector=self._current_attack_vector,
            detection_time_seconds=self._detection_time,
            remediation_time_seconds=self._remediation_time,
            breach_duration_seconds=self._breach_duration_seconds,
            slo_breached=self._slo_breached_in_round,
            red_score=0.0,
            blue_score=0.0,
        )
        result = self._scorer.score_round(result)
        self._state.round_history.append(result)
        self._state.total_red_score += result.red_score
        self._state.total_blue_score += result.blue_score

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.SCORE_UPDATE,
                payload={
                    "round": round_num,
                    "red_score": result.red_score,
                    "blue_score": result.blue_score,
                    "total_red": self._state.total_red_score,
                    "total_blue": self._state.total_blue_score,
                },
            )
        )

        await self._maybe_mutate_strategy()

    async def _maybe_mutate_strategy(self) -> None:
        """Call Claude for a new strategy if blue win rate exceeds the threshold."""
        history = self._state.round_history
        if len(history) < MIN_ROUNDS_FOR_MUTATION:
            return

        recent = history[-MIN_ROUNDS_FOR_MUTATION:]
        blue_wins = sum(1 for r in recent if r.blue_score > r.red_score)
        win_rate = blue_wins / MIN_ROUNDS_FOR_MUTATION

        if win_rate <= BLUE_WIN_RATE_THRESHOLD:
            return

        self._log.info("strategy_mutation_triggered", blue_win_rate=win_rate)

        try:
            await self._call_claude_strategy_mutation()
        except Exception:
            self._log.exception("strategy_mutation_failed")

    async def _call_claude_strategy_mutation(self) -> None:
        """Query Claude for a new attack strategy and apply the recommendation."""
        recent = self._state.round_history[-MIN_ROUNDS_FOR_MUTATION:]
        prompt = build_strategy_mutation_prompt(
            round_history=[r.model_dump() for r in recent],
            escalation_level=int(self._state.escalation_level),
        )
        response = self._anthropic.messages.create(
            model="claude-opus-4-5",
            max_tokens=256,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text  # type: ignore[union-attr]
        data = json.loads(raw)

        self._current_attack_vector = str(
            data.get("recommended_vector", self._current_attack_vector)
        )
        self._current_target_service = str(data.get("target_service", self._current_target_service))

        raw_adjustment = int(data.get("escalation_adjustment", 0))
        new_level = int(self._state.escalation_level) + raw_adjustment
        clamped_level = max(int(EscalationLevel.ONE), min(int(EscalationLevel.THREE), new_level))
        self._state.escalation_level = EscalationLevel(clamped_level)

        self._log.info(
            "strategy_mutated",
            new_vector=self._current_attack_vector,
            new_target=self._current_target_service,
            new_escalation=int(self._state.escalation_level),
            reasoning=data.get("reasoning"),
        )

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.STRATEGY_MUTATE,
                payload={
                    "recommended_vector": self._current_attack_vector,
                    "target_service": self._current_target_service,
                    "escalation_level": int(self._state.escalation_level),
                    "reasoning": data.get("reasoning", ""),
                },
            )
        )

    def _record_recovery(self) -> None:
        """Record the end of the current SLO breach, if one is active."""
        if self._breach_started_at is None:
            return

        recovered_at = time.monotonic()
        breach_duration = recovered_at - self._breach_started_at
        total_breach_duration = (self._breach_duration_seconds or 0.0) + breach_duration
        self._breach_duration_seconds = total_breach_duration
        self._breach_started_at = None

        if self._detection_time is None or self._remediation_time is not None:
            return

        elapsed_since_round_start = recovered_at - self._round_start_time
        self._remediation_time = max(0.0, elapsed_since_round_start - self._detection_time)

    def _close_open_breach(self) -> None:
        """Account for any breach that is still active when the round is scored."""
        if self._breach_started_at is None:
            return

        breach_duration = time.monotonic() - self._breach_started_at
        self._breach_duration_seconds = (self._breach_duration_seconds or 0.0) + breach_duration
        self._breach_started_at = None

    @property
    def state(self) -> GameState:
        """Return the current game state (read-only reference).

        Returns:
            The live GameState object.

        """
        return self._state
