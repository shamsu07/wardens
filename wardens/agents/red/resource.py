"""ResourceAgent — starves containers of CPU and memory via Docker SDK."""

import uuid
from typing import ClassVar

from wardens.agents.red.common import StrategyAwareRedAgent, prioritized_targets
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.docker_client import DockerClient

TARGET_SERVICES_BY_LEVEL: dict[int, list[str]] = {
    1: ["productcatalogservice"],
    2: ["productcatalogservice", "cartservice"],
    3: ["productcatalogservice", "cartservice", "checkoutservice"],
}

CPU_QUOTA_BY_LEVEL: dict[int, int] = {
    1: 50_000,
    2: 25_000,
    3: 10_000,
}
MEM_LIMIT_BY_LEVEL: dict[int, int] = {
    1: 256 * 1024 * 1024,
    2: 128 * 1024 * 1024,
    3: 64 * 1024 * 1024,
}


class ResourceAgent(StrategyAwareRedAgent):
    """Red-team agent that constrains container CPU and memory limits.

    Subscribes to ROUND_START and STRATEGY_MUTATE. Saves original resource limits
    before applying starvation. Restores limits on ROUND_END or stop().
    """

    AGENT_ID: ClassVar[str] = "resource"
    ATTACK_VECTOR: ClassVar[str] = "resource_starvation"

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
        self.subscribe_round_lifecycle()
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
        selection = self.selected_round(message)
        if selection is None:
            return

        escalation_level = selection.escalation_level
        target_service = selection.target_service
        targets = self._resolve_targets(escalation_level, target_service)
        cpu_quota = CPU_QUOTA_BY_LEVEL.get(escalation_level, CPU_QUOTA_BY_LEVEL[1])
        mem_limit = MEM_LIMIT_BY_LEVEL.get(escalation_level, MEM_LIMIT_BY_LEVEL[1])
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
                if service not in self._original_limits:
                    self._original_limits[service] = self._docker.get_container_resource_limits(
                        service
                    )
                original = self._original_limits[service]
                self._docker.update_container_resources(
                    service,
                    cpu_quota=cpu_quota,
                    mem_limit=mem_limit,
                )
                self._log.info(
                    "resource_starved",
                    service=service,
                    original=original,
                    cpu_quota=cpu_quota,
                    mem_limit=mem_limit,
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
        self.apply_strategy_mutation(message)

    async def _restore_resources(self) -> None:
        """Restore all containers to their original resource limits."""
        for service, limits in list(self._original_limits.items()):
            try:
                self._docker.restore_container_resources(
                    service,
                    cpu_quota=limits["cpu_quota"],
                    mem_limit=limits["mem_limit"],
                )
                restored_limits = self._docker.get_container_resource_limits(service)
                self._assert_restored_limits(service, limits, restored_limits)
                self._log.info("resources_restored", service=service, limits=restored_limits)
                self._original_limits.pop(service, None)
            except Exception:
                self._log.exception("restore_failed", service=service)

    def _resolve_targets(self, escalation_level: int, target_service: str) -> list[str]:
        """Resolve which services to starve for the selected round."""
        level_targets = TARGET_SERVICES_BY_LEVEL.get(
            escalation_level,
            TARGET_SERVICES_BY_LEVEL[1],
        )
        return prioritized_targets(
            target_service,
            level_targets,
            limit=len(level_targets),
        )

    def _assert_restored_limits(
        self,
        service: str,
        expected_limits: dict[str, int],
        actual_limits: dict[str, int],
    ) -> None:
        """Raise when post-restore limits do not match the original values."""
        if actual_limits != expected_limits:
            raise RuntimeError(
                f"Resource restore mismatch for {service}: {actual_limits} != {expected_limits}"
            )
