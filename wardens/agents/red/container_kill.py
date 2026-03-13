"""ContainerKillAgent — stops or pauses target containers via Docker SDK."""

import uuid
from typing import ClassVar

from wardens.agents.red.common import StrategyAwareRedAgent, prioritized_targets
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.docker_client import DockerClient

PROTECTED_CONTAINERS: frozenset[str] = frozenset({"prometheus", "toxiproxy", "cadvisor", "grafana"})

TARGET_SERVICES_BY_LEVEL: dict[int, list[str]] = {
    1: ["recommendationservice"],
    2: ["recommendationservice", "adservice"],
    3: ["recommendationservice", "adservice", "currencyservice"],
}


class ContainerKillAgent(StrategyAwareRedAgent):
    """Red-team agent that pauses target containers.

    Subscribes to ROUND_START and STRATEGY_MUTATE. Unpauses
    all targeted containers on ROUND_END or stop(). Never targets infrastructure
    containers (prometheus, toxiproxy, cadvisor, grafana).
    """

    AGENT_ID: ClassVar[str] = "container_kill"
    ATTACK_VECTOR: ClassVar[str] = "container_kill"

    def __init__(self, bus: EventBus, docker: DockerClient) -> None:
        """Initialise the ContainerKillAgent.

        Args:
            bus: Shared event bus.
            docker: Docker client for container lifecycle control.

        """
        super().__init__(self.AGENT_ID, bus)
        self._docker = docker
        self._paused_services: set[str] = set()

    async def start(self) -> None:
        """Start the agent and register event subscriptions."""
        self.subscribe_round_lifecycle()
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the agent, unpausing all targeted containers."""
        await self._restore_containers()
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
                await self._restore_containers()
            elif message.type == MessageType.STRATEGY_MUTATE:
                await self._on_strategy_mutate(message)
        except Exception:
            self._log.exception("handle_error", message_type=message.type)

    async def _on_round_start(self, message: AgentMessage) -> None:
        """Pause target containers for this round.

        Args:
            message: ROUND_START message carrying escalation level.

        """
        selection = self.selected_round(message)
        if selection is None:
            return

        targets = self._resolve_targets(selection.escalation_level, selection.target_service)
        correlation_id = str(uuid.uuid4())

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ATTACK_INITIATED,
                payload={"attack_type": "container_kill", "targets": targets},
                correlation_id=correlation_id,
            )
        )

        for service in targets:
            try:
                self._docker.pause_container(service)
                self._paused_services.add(service)
                self._log.info("container_paused_for_round", service=service)
            except Exception:
                self._log.exception("container_kill_failed", service=service)

        await self.publish(
            AgentMessage(
                sender=self.agent_id,
                type=MessageType.ATTACK_COMPLETED,
                payload={"attack_type": "container_kill", "targets": targets},
                correlation_id=correlation_id,
            )
        )

    async def _on_strategy_mutate(self, message: AgentMessage) -> None:
        """Log strategy mutation guidance from the orchestrator.

        Args:
            message: STRATEGY_MUTATE message with new parameters.

        """
        self.apply_strategy_mutation(message)

    async def _restore_containers(self) -> None:
        """Unpause all containers targeted during the last round."""
        for service in list(self._paused_services):
            try:
                self._docker.unpause_container(service)
                self._log.info("container_restored", service=service)
            except Exception:
                self._log.exception("restore_failed", service=service)
        self._paused_services.clear()

    def _resolve_targets(self, escalation_level: int, target_service: str) -> list[str]:
        """Resolve which services to pause for the selected round."""
        level_targets = TARGET_SERVICES_BY_LEVEL.get(
            escalation_level,
            TARGET_SERVICES_BY_LEVEL[1],
        )
        return prioritized_targets(
            target_service,
            level_targets,
            exclude=PROTECTED_CONTAINERS,
            limit=len(level_targets),
        )
