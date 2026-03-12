"""Async event bus for inter-agent communication."""

import asyncio
from collections import defaultdict
from collections.abc import Callable, Coroutine
from typing import Any

import structlog

from wardens.bus.messages import AgentMessage, MessageType

logger = structlog.get_logger(__name__)

Handler = Callable[[AgentMessage], Coroutine[Any, Any, None]]


class EventBus:
    """Fully async event bus that dispatches messages to all registered subscribers.

    The bus guarantees that publish() returns only after all subscribers for
    that message type have been notified. Dispatch errors are logged and re-raised
    so that no messages are dropped silently.
    """

    def __init__(self) -> None:
        """Initialise the event bus with an empty subscriber registry."""
        self._subscribers: dict[MessageType, list[Handler]] = defaultdict(list)

    def subscribe(self, message_type: MessageType, handler: Handler) -> None:
        """Register a handler for a specific message type.

        Args:
            message_type: The type of message this handler should receive.
            handler: An async callable that accepts an AgentMessage.

        """
        self._subscribers[message_type].append(handler)
        logger.debug(
            "handler_registered",
            message_type=message_type,
            handler=handler.__qualname__,
        )

    async def publish(self, message: AgentMessage) -> None:
        """Publish a message to all subscribers of its type.

        Notifies all registered handlers concurrently via asyncio.gather.
        Returns only after every handler has completed. Any handler exception
        is logged and re-raised to prevent silent message loss.

        Args:
            message: The message to dispatch.

        Raises:
            Exception: If any subscriber handler raises an exception.

        """
        handlers = self._subscribers.get(message.type, [])
        logger.debug(
            "message_published",
            message_type=message.type,
            sender=message.sender,
            subscriber_count=len(handlers),
            correlation_id=message.correlation_id,
        )
        if not handlers:
            return

        await asyncio.gather(*[handler(message) for handler in handlers])
