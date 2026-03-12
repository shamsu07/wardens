"""CascadeAgent — combines network chaos and container kill to force cascading failure."""

import uuid
from typing import ClassVar

import structlog

from wardens.agents.base import BaseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.docker_client import DockerClient
from wardens.clients.toxiproxy_client import ToxiproxyClient

logger = structlog.get_logger(__name__)

UPSTREAM_PROXY: str = "frontend_productcatalog"
DOWNSTREAM_SERVICE: str = "currencyservice"
UPSTREAM_PROXY_BY_SERVICE: dict[str, str] = {
    "productcatalogservice": "frontend_productcatalog",
    "cartservice": "frontend_cart",
    "paymentservice": "checkout_payment",
    "emailservice": "checkout_email",
}

MIN_ESCALATION_LEVEL: int = 2

DEFAULT_LATENCY_MS: int = 500
DEFAULT_BANDWIDTH_RATE: int = 50


class CascadeAgent(BaseAgent):
    """Red-team agent that combines network chaos and container kill in sequence.

    Degrades an upstream service via Toxiproxy first, then kills a downstream
    dependency to force a cascading failure. This agent is a no-op at escalation
    level 1 — cascade attacks require escalation level 2 or higher.
    """

    AGENT_ID: ClassVar[str] = "cascade"
    ATTACK_VECTOR: ClassVar[str] = "cascade"

    def __init__(
        self,
        bus: EventBus,
        toxiproxy: ToxiproxyClient,
        docker: DockerClient,
    ) -> None:
        """Initialise the CascadeAgent.

        Args:
            bus: Shared event bus.
            toxiproxy: Toxiproxy client for network fault injection.
            docker: Docker client for container lifecycle control.

        """
        super().__init__(self.AGENT_ID, bus)
        self._toxiproxy = toxiproxy
        self._docker = docker
        self._active_proxy: str | None = None
        self._paused_service: str | None = None
        self._preferred_target_service: str | None = None

    async def start(self) -> None:
        """Start the agent and register event subscriptions."""
        self._bus.subscribe(MessageType.ROUND_START, self.handle)
        self._bus.subscribe(MessageType.ROUND_END, self.handle)
        self._bus.subscribe(MessageType.STRATEGY_MUTATE, self.handle)
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the agent, removing all injected faults."""
        await self._cleanup()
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
                await self._cleanup()
            elif message.type == MessageType.STRATEGY_MUTATE:
                await self._on_strategy_mutate(message)
        except Exception:
            self._log.exception("handle_error", message_type=message.type)

    async def _on_round_start(self, message: AgentMessage) -> None:
        """Execute cascade attack if escalation level permits.

        At escalation level 1 this method is a no-op. At level 2+ it injects
        network faults on the upstream proxy and then pauses a downstream service.

        Args:
            message: ROUND_START message carrying escalation level.

        """
        attack_vector = str(message.payload.get("attack_vector", ""))
        if attack_vector != self.ATTACK_VECTOR:
            self._log.debug("round_skipped_unselected", selected_vector=attack_vector)
            return

        escalation_level = int(message.payload.get("escalation_level", 1))
        if escalation_level < MIN_ESCALATION_LEVEL:
            self._log.info("cascade_skipped_low_escalation", escalation_level=escalation_level)
            return

        target_service = str(
            message.payload.get(
                "target_service",
                self._preferred_target_service or DOWNSTREAM_SERVICE,
            )
        )
        upstream_proxy = UPSTREAM_PROXY_BY_SERVICE.get(target_service, UPSTREAM_PROXY)
        downstream_service = target_service or DOWNSTREAM_SERVICE

        correlation_id = str(uuid.uuid4())

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ATTACK_INITIATED,
                payload={
                    "attack_type": "cascade",
                    "upstream_proxy": upstream_proxy,
                    "downstream_service": downstream_service,
                    "escalation_level": escalation_level,
                },
                correlation_id=correlation_id,
            )
        )

        try:
            self._toxiproxy.add_toxic(
                upstream_proxy,
                "latency",
                latency=DEFAULT_LATENCY_MS,
                jitter=50,
            )
            self._toxiproxy.add_toxic(
                upstream_proxy,
                "bandwidth",
                rate=DEFAULT_BANDWIDTH_RATE,
            )
            self._active_proxy = upstream_proxy
            self._log.info("cascade_network_fault_injected", proxy=upstream_proxy)
        except Exception:
            self._log.exception("cascade_network_fault_failed")

        try:
            self._docker.pause_container(downstream_service)
            self._paused_service = downstream_service
            self._log.info("cascade_service_paused", service=downstream_service)
        except Exception:
            self._log.exception("cascade_container_pause_failed")

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ATTACK_COMPLETED,
                payload={
                    "attack_type": "cascade",
                    "upstream_proxy": upstream_proxy,
                    "downstream_service": downstream_service,
                },
                correlation_id=correlation_id,
            )
        )

    async def _on_strategy_mutate(self, message: AgentMessage) -> None:
        """Cache the preferred cascade target chosen by the orchestrator."""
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

    async def _cleanup(self) -> None:
        """Remove all network toxics and unpause any paused services."""
        if self._active_proxy:
            try:
                self._toxiproxy.remove_all_toxics(self._active_proxy)
            except Exception:
                self._log.exception("cleanup_network_failed", proxy=self._active_proxy)
            self._active_proxy = None

        if self._paused_service:
            try:
                self._docker.unpause_container(self._paused_service)
            except Exception:
                self._log.exception("cleanup_container_failed", service=self._paused_service)
            self._paused_service = None

        self._log.info("cascade_cleaned_up")
