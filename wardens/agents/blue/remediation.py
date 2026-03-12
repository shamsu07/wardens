"""RemediationAgent — executes concrete remediation actions based on root cause."""

from typing import ClassVar

import structlog

from wardens.agents.base import BaseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.docker_client import DockerClient
from wardens.clients.toxiproxy_client import ToxiproxyClient

logger = structlog.get_logger(__name__)

KNOWN_ACTIONS: frozenset[str] = frozenset(
    {"restart_container", "remove_toxics", "restore_resources"}
)

PROXY_NAMES: list[str] = [
    "frontend_productcatalog",
    "frontend_cart",
    "checkout_payment",
    "checkout_email",
]


class RemediationAgent(BaseAgent):
    """Blue-team agent that applies concrete remediation actions.

    Subscribes to ROOT_CAUSE_IDENTIFIED and REMEDIATION_PROPOSED. Maps
    Claude's recommended remediation string to a DockerClient or
    ToxiproxyClient call. Publishes REMEDIATION_APPLIED on success or
    REMEDIATION_FAILED on error or unknown action.
    """

    AGENT_ID: ClassVar[str] = "remediation"

    def __init__(
        self,
        bus: EventBus,
        docker: DockerClient,
        toxiproxy: ToxiproxyClient,
    ) -> None:
        """Initialise the RemediationAgent.

        Args:
            bus: Shared event bus.
            docker: Docker client for container lifecycle operations.
            toxiproxy: Toxiproxy client for clearing network faults.

        """
        super().__init__(self.AGENT_ID, bus)
        self._docker = docker
        self._toxiproxy = toxiproxy

    async def start(self) -> None:
        """Start the agent and register event subscriptions."""
        self._bus.subscribe(MessageType.ROOT_CAUSE_IDENTIFIED, self.handle)
        self._bus.subscribe(MessageType.REMEDIATION_PROPOSED, self.handle)
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the agent."""
        self._log.info("agent_stopped")

    async def handle(self, message: AgentMessage) -> None:
        """Handle a root cause or remediation proposal and apply the action.

        Args:
            message: ROOT_CAUSE_IDENTIFIED or REMEDIATION_PROPOSED message.

        """
        try:
            action = str(message.payload.get("recommended_remediation", "unknown"))
            target = str(message.payload.get("remediation_target", ""))
            await self._apply(action, target, message.correlation_id)
        except Exception:
            self._log.exception("remediation_dispatch_failed")

    async def _apply(
        self,
        action: str,
        target: str,
        correlation_id: str | None,
    ) -> None:
        """Dispatch the remediation action to the appropriate client.

        Args:
            action: One of restart_container, remove_toxics, restore_resources, unknown.
            target: The service name or proxy name to remediate.
            correlation_id: Propagated correlation ID.

        """
        if action not in KNOWN_ACTIONS:
            self._log.warning("unknown_remediation_action", action=action, target=target)
            await self.publish(
                AgentMessage(
                    sender=self.agent_id,
                    type=MessageType.REMEDIATION_FAILED,
                    payload={"reason": f"unknown action: {action}", "target": target},
                    correlation_id=correlation_id,
                )
            )
            return

        try:
            if action == "restart_container":
                self._docker.restart_container(target)
            elif action == "remove_toxics":
                proxies = [target] if target in PROXY_NAMES else PROXY_NAMES
                for proxy in proxies:
                    self._toxiproxy.remove_all_toxics(proxy)
            elif action == "restore_resources":
                self._docker.remove_container_resource_limits(target)

            self._log.info("remediation_applied", action=action, target=target)
            await self.publish(
                AgentMessage(
                    sender=self.agent_id,
                    type=MessageType.REMEDIATION_APPLIED,
                    payload={"action": action, "target": target},
                    correlation_id=correlation_id,
                )
            )
        except Exception:
            self._log.exception("remediation_execution_failed", action=action, target=target)
            await self.publish(
                AgentMessage(
                    sender=self.agent_id,
                    type=MessageType.REMEDIATION_FAILED,
                    payload={"action": action, "target": target},
                    correlation_id=correlation_id,
                )
            )
