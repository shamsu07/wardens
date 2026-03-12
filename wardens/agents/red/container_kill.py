"""ContainerKillAgent — stops or pauses target containers via Docker SDK."""

import uuid
from typing import ClassVar

import structlog

from wardens.agents.base import BaseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.docker_client import DockerClient

logger = structlog.get_logger(__name__)

PROTECTED_CONTAINERS: frozenset[str] = frozenset(
    {"prometheus", "toxiproxy", "cadvisor", "grafana"}
)

TARGET_SERVICES_BY_LEVEL: dict[int, list[str]] = {
    1: ["recommendationservice"],
    2: ["recommendationservice", "adservice"],
    3: ["recommendationservice", "adservice", "currencyservice"],
}


class ContainerKillAction:
    """Tracks the action taken against a container for later reversal."""

    STOP = "stop"
    PAUSE = "pause"


class ContainerKillAgent(BaseAgent):
    """Red-team agent that stops or pauses target containers.

    Subscribes to ROUND_START and STRATEGY_MUTATE. Restarts or unpauses
    all targeted containers on ROUND_END or stop(). Never targets infrastructure
    containers (prometheus, toxiproxy, cadvisor, grafana).
    """

    AGENT_ID: ClassVar[str] = "container_kill"

    def __init__(self, bus: EventBus, docker: DockerClient) -> None:
        """Initialise the ContainerKillAgent.

        Args:
            bus: Shared event bus.
            docker: Docker client for container lifecycle control.
        """
        super().__init__(self.AGENT_ID, bus)
        self._docker = docker
        self._killed: dict[str, str] = {}

    async def start(self) -> None:
        """Start the agent and register event subscriptions."""
        self._bus.subscribe(MessageType.ROUND_START, self.handle)
        self._bus.subscribe(MessageType.ROUND_END, self.handle)
        self._bus.subscribe(MessageType.STRATEGY_MUTATE, self.handle)
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the agent, restarting all killed containers."""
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
        """Stop or pause target containers for this round.

        Args:
            message: ROUND_START message carrying escalation level.
        """
        escalation_level = int(message.payload.get("escalation_level", 1))
        candidates = TARGET_SERVICES_BY_LEVEL.get(escalation_level, TARGET_SERVICES_BY_LEVEL[1])
        targets = [c for c in candidates if c not in PROTECTED_CONTAINERS]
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
                self._killed[service] = ContainerKillAction.PAUSE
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
        self._log.info(
            "strategy_mutation_received",
            recommended_vector=message.payload.get("recommended_vector"),
        )

    async def _restore_containers(self) -> None:
        """Restart or unpause all containers killed during the last round."""
        for service, action in list(self._killed.items()):
            try:
                if action == ContainerKillAction.PAUSE:
                    self._docker.unpause_container(service)
                else:
                    self._docker.start_container(service)
                self._log.info("container_restored", service=service)
            except Exception:
                self._log.exception("restore_failed", service=service)
        self._killed.clear()
