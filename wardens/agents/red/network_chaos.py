"""NetworkChaosAgent — injects network faults via Toxiproxy."""

import uuid
from typing import ClassVar

import structlog

from wardens.agents.base import BaseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.toxiproxy_client import ToxiproxyClient

logger = structlog.get_logger(__name__)

PROXY_TARGETS_BY_LEVEL: dict[int, list[str]] = {
    1: ["frontend_productcatalog"],
    2: ["frontend_productcatalog", "frontend_cart"],
    3: ["frontend_productcatalog", "frontend_cart", "checkout_payment", "checkout_email"],
}

LATENCY_MS_BY_LEVEL: dict[int, int] = {
    1: 300,
    2: 600,
    3: 900,
}
DEFAULT_LATENCY_MS: int = LATENCY_MS_BY_LEVEL[1]
DEFAULT_JITTER_MS: int = 50
BANDWIDTH_RATE_BY_LEVEL: dict[int, int] = {
    1: 100,
    2: 50,
    3: 25,
}
DEFAULT_BANDWIDTH_RATE: int = BANDWIDTH_RATE_BY_LEVEL[1]
PROXY_BY_SERVICE: dict[str, str] = {
    "productcatalogservice": "frontend_productcatalog",
    "cartservice": "frontend_cart",
    "paymentservice": "checkout_payment",
    "emailservice": "checkout_email",
}


class NetworkChaosAgent(BaseAgent):
    """Red-team agent that injects network faults via Toxiproxy.

    Subscribes to ROUND_START and STRATEGY_MUTATE. For each round it injects
    latency, packet loss, and bandwidth toxics onto the Toxiproxy proxies that
    correspond to the active escalation level. Cleans up all toxics on ROUND_END
    or when stop() is called.
    """

    AGENT_ID: ClassVar[str] = "network_chaos"
    ATTACK_VECTOR: ClassVar[str] = "network_chaos"

    def __init__(self, bus: EventBus, toxiproxy: ToxiproxyClient) -> None:
        """Initialise the NetworkChaosAgent.

        Args:
            bus: Shared event bus.
            toxiproxy: Toxiproxy client for injecting network faults.

        """
        super().__init__(self.AGENT_ID, bus)
        self._toxiproxy = toxiproxy
        self._active_proxies: list[str] = []
        self._preferred_target_service: str | None = None
        self._running = False

    async def start(self) -> None:
        """Start the agent and register event subscriptions."""
        self._running = True
        self._bus.subscribe(MessageType.ROUND_START, self.handle)
        self._bus.subscribe(MessageType.ROUND_END, self.handle)
        self._bus.subscribe(MessageType.STRATEGY_MUTATE, self.handle)
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the agent, removing all active toxics."""
        self._running = False
        await self._cleanup_toxics()
        self._log.info("agent_stopped")

    async def handle(self, message: AgentMessage) -> None:
        """Handle an incoming event bus message.

        Args:
            message: The dispatched message.

        """
        try:
            if message.type == MessageType.ROUND_START:
                await self._on_round_start(message)
            elif message.type == MessageType.ROUND_END:
                await self._cleanup_toxics()
            elif message.type == MessageType.STRATEGY_MUTATE:
                await self._on_strategy_mutate(message)
        except Exception:
            self._log.exception("handle_error", message_type=message.type)

    async def _on_round_start(self, message: AgentMessage) -> None:
        """Inject network chaos for the current round.

        Args:
            message: ROUND_START message carrying escalation level and config.

        """
        attack_vector = str(message.payload.get("attack_vector", ""))
        if attack_vector != self.ATTACK_VECTOR:
            self._log.debug("round_skipped_unselected", selected_vector=attack_vector)
            return

        escalation_level = int(message.payload.get("escalation_level", 1))
        target_service = str(
            message.payload.get(
                "target_service",
                self._preferred_target_service or "",
            )
        )
        latency_ms = int(
            message.payload.get(
                "latency_ms",
                LATENCY_MS_BY_LEVEL.get(escalation_level, DEFAULT_LATENCY_MS),
            )
        )
        bandwidth_rate = BANDWIDTH_RATE_BY_LEVEL.get(escalation_level, DEFAULT_BANDWIDTH_RATE)
        correlation_id = str(uuid.uuid4())

        targets = self._resolve_targets(escalation_level, target_service)

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ATTACK_INITIATED,
                payload={
                    "attack_type": "network_chaos",
                    "targets": targets,
                    "escalation_level": escalation_level,
                },
                correlation_id=correlation_id,
            )
        )

        for proxy_name in targets:
            try:
                self._toxiproxy.add_toxic(
                    proxy_name,
                    "latency",
                    latency=latency_ms,
                    jitter=DEFAULT_JITTER_MS,
                )
                self._toxiproxy.add_toxic(
                    proxy_name,
                    "bandwidth",
                    rate=bandwidth_rate,
                )
                self._active_proxies.append(proxy_name)
                self._log.info(
                    "network_chaos_injected",
                    proxy=proxy_name,
                    latency_ms=latency_ms,
                    bandwidth_rate=bandwidth_rate,
                    target_service=target_service or None,
                )
            except Exception:
                self._log.exception("toxic_injection_failed", proxy=proxy_name)

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ATTACK_COMPLETED,
                payload={
                    "attack_type": "network_chaos",
                    "targets": self._active_proxies,
                },
                correlation_id=correlation_id,
            )
        )

    async def _on_strategy_mutate(self, message: AgentMessage) -> None:
        """Apply updated attack parameters from the orchestrator's strategy mutation.

        Args:
            message: STRATEGY_MUTATE message with new parameters.

        """
        recommended_vector = str(message.payload.get("recommended_vector", ""))
        if recommended_vector != self.ATTACK_VECTOR:
            return

        target_service = str(message.payload.get("target_service", ""))
        self._preferred_target_service = target_service
        self._log.info(
            "strategy_mutation_received",
            recommended_vector=recommended_vector,
            target_service=target_service,
        )

    async def _cleanup_toxics(self) -> None:
        """Remove all toxics injected by this agent."""
        for proxy_name in self._active_proxies:
            try:
                self._toxiproxy.remove_all_toxics(proxy_name)
            except Exception:
                self._log.exception("cleanup_failed", proxy=proxy_name)
        self._active_proxies.clear()
        self._log.info("network_chaos_cleaned_up")

    def _resolve_targets(self, escalation_level: int, target_service: str) -> list[str]:
        """Resolve which proxies to degrade for the selected round."""
        targets: list[str] = []
        targeted_proxy = PROXY_BY_SERVICE.get(target_service)
        if targeted_proxy:
            targets.append(targeted_proxy)

        for proxy_name in PROXY_TARGETS_BY_LEVEL.get(escalation_level, PROXY_TARGETS_BY_LEVEL[1]):
            if proxy_name not in targets:
                targets.append(proxy_name)

        max_targets = len(PROXY_TARGETS_BY_LEVEL.get(escalation_level, PROXY_TARGETS_BY_LEVEL[1]))
        return targets[:max_targets]
