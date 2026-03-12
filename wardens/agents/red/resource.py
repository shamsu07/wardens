"""ResourceAgent — starves containers of CPU and memory via Docker SDK."""

import uuid
from typing import ClassVar

import structlog

from wardens.agents.base import BaseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.docker_client import DockerClient

logger = structlog.get_logger(__name__)

TARGET_SERVICES_BY_LEVEL: dict[int, list[str]] = {
    1: ["productcatalogservice"],
    2: ["productcatalogservice", "cartservice"],
    3: ["productcatalogservice", "cartservice", "checkoutservice"],
}

STARVED_CPU_QUOTA: int = 10_000
STARVED_MEM_LIMIT: int = 64 * 1024 * 1024


class ResourceAgent(BaseAgent):
    """Red-team agent that constrains container CPU and memory limits.

    Subscribes to ROUND_START and STRATEGY_MUTATE. Saves original resource limits
    before applying starvation. Restores limits on ROUND_END or stop().
    """

    AGENT_ID: ClassVar[str] = "resource"

    def __init__(self, bus: EventBus, docker: DockerClient) -> None:
        """Initialise the ResourceAgent.

        Args:
            bus: Shared event bus.
            docker: Docker client for container resource updates.
        """
        super().__init__(self.AGENT_ID, bus)
        self._docker = docker
        self._original_limits: dict[str, dict[str, int]] = {}

    async def start(self) -> None:
        """Start the agent and register event subscriptions."""
        self._bus.subscribe(MessageType.ROUND_START, self.handle)
        self._bus.subscribe(MessageType.ROUND_END, self.handle)
        self._bus.subscribe(MessageType.STRATEGY_MUTATE, self.handle)
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the agent, restoring original resource limits."""
        await self._restore_resources()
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
                await self._restore_resources()
            elif message.type == MessageType.STRATEGY_MUTATE:
                await self._on_strategy_mutate(message)
        except Exception:
            self._log.exception("handle_error", message_type=message.type)

    async def _on_round_start(self, message: AgentMessage) -> None:
        """Apply resource starvation to target containers for this round.

        Args:
            message: ROUND_START message carrying escalation level.
        """
        escalation_level = int(message.payload.get("escalation_level", 1))
        targets = TARGET_SERVICES_BY_LEVEL.get(escalation_level, TARGET_SERVICES_BY_LEVEL[1])
        correlation_id = str(uuid.uuid4())

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ATTACK_INITIATED,
                payload={"attack_type": "resource_starvation", "targets": targets},
                correlation_id=correlation_id,
            )
        )

        for service in targets:
            try:
                original = self._docker.get_container_resource_limits(service)
                self._original_limits[service] = original
                self._docker.update_container_resources(
                    service,
                    cpu_quota=STARVED_CPU_QUOTA,
                    mem_limit=STARVED_MEM_LIMIT,
                )
                self._log.info(
                    "resource_starved",
                    service=service,
                    original=original,
                    cpu_quota=STARVED_CPU_QUOTA,
                    mem_limit=STARVED_MEM_LIMIT,
                )
            except Exception:
                self._log.exception("resource_starvation_failed", service=service)

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ATTACK_COMPLETED,
                payload={"attack_type": "resource_starvation", "targets": targets},
                correlation_id=correlation_id,
            )
        )

    async def _on_strategy_mutate(self, message: AgentMessage) -> None:
        """Log strategy mutation guidance from the orchestrator.

        Args:
            message: STRATEGY_MUTATE message with new parameters.
        """
        self._log.info(
            "strategy_mutation_received",
            recommended_vector=message.payload.get("recommended_vector"),
        )

    async def _restore_resources(self) -> None:
        """Restore all containers to their original resource limits."""
        for service, limits in list(self._original_limits.items()):
            try:
                self._docker.update_container_resources(
                    service,
                    cpu_quota=limits["cpu_quota"],
                    mem_limit=limits["mem_limit"],
                )
                self._log.info("resources_restored", service=service)
            except Exception:
                self._log.exception("restore_failed", service=service)
        self._original_limits.clear()
