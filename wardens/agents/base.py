"""Abstract base class for all WARDENS agents."""

from abc import ABC, abstractmethod

import structlog

from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage

logger = structlog.get_logger(__name__)


class BaseAgent(ABC):
    """Abstract base class that all WARDENS agents must implement.

    Agents communicate exclusively through the EventBus — no agent holds a
    direct reference to another agent.
    """

    def __init__(self, agent_id: str, bus: EventBus) -> None:
        """Initialise the agent.

        Args:
            agent_id: Unique string identifier for this agent instance.
            bus: The shared event bus used for all inter-agent communication.

        """
        self.agent_id = agent_id
        self._bus = bus
        self._log = structlog.get_logger(__name__).bind(agent_id=agent_id)

    @abstractmethod
    async def start(self) -> None:
        """Start the agent's main loop."""

    @abstractmethod
    async def stop(self) -> None:
        """Gracefully stop the agent."""

    async def publish(self, message: AgentMessage) -> None:
        """Publish a message to the event bus.

        Args:
            message: The message to dispatch to all relevant subscribers.

        """
        await self._bus.publish(message)

    @abstractmethod
    async def handle(self, message: AgentMessage) -> None:
        """Handle an incoming message this agent subscribed to.

        Args:
            message: The dispatched message from the event bus.

        """
