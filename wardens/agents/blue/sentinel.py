"""SentinelAgent — polls Prometheus for SLO breaches and publishes events."""

import asyncio
from typing import ClassVar

import structlog

from wardens.agents.base import BaseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.prometheus_client import PrometheusClient
from wardens.config import Config

logger = structlog.get_logger(__name__)

MONITORED_SERVICES: list[str] = [
    "frontend",
    "productcatalogservice",
    "cartservice",
    "currencyservice",
    "paymentservice",
    "shippingservice",
    "emailservice",
    "checkoutservice",
    "recommendationservice",
    "adservice",
]


class SentinelAgent(BaseAgent):
    """Blue-team agent that monitors SLOs and publishes breach / recovery events.

    Runs its own polling loop (no subscriptions). Checks HTTP error rate, p99
    latency, and container restart counts. Transitions cleanly between BREACHED
    and RECOVERED states to avoid event spam.
    """

    AGENT_ID: ClassVar[str] = "sentinel"

    def __init__(
        self,
        bus: EventBus,
        prometheus: PrometheusClient,
        config: Config,
    ) -> None:
        """Initialise the SentinelAgent.

        Args:
            bus: Shared event bus.
            prometheus: Prometheus client for metric queries.
            config: Application configuration (SLO thresholds, poll interval).
        """
        super().__init__(self.AGENT_ID, bus)
        self._prometheus = prometheus
        self._config = config
        self._slo_breached = False
        self._running = False
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Start the SLO polling loop."""
        self._running = True
        self._task = asyncio.create_task(self._poll_loop())
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the polling loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._log.info("agent_stopped")

    async def handle(self, message: AgentMessage) -> None:
        """No-op — SentinelAgent does not subscribe to any message types.

        Args:
            message: Unused message.
        """

    async def _poll_loop(self) -> None:
        """Continuously poll Prometheus and publish SLO state transitions."""
        while self._running:
            try:
                breached = self._check_slos()
                await self._transition(breached)
            except Exception:
                self._log.exception("poll_error")
            await asyncio.sleep(self._config.poll_interval_seconds)

    def _check_slos(self) -> bool:
        """Query Prometheus and return True if any SLO is currently breached.

        Returns:
            True if any SLO threshold is exceeded, False otherwise.
        """
        error_rate = self._prometheus.get_http_error_rate("frontend")
        if error_rate > self._config.slo_error_rate_percent:
            self._log.info(
                "slo_check_error_rate_exceeded",
                error_rate=error_rate,
                threshold=self._config.slo_error_rate_percent,
            )
            return True

        latency = self._prometheus.get_p99_latency_ms("frontend")
        if latency > self._config.slo_latency_p99_ms:
            self._log.info(
                "slo_check_latency_exceeded",
                latency_ms=latency,
                threshold_ms=self._config.slo_latency_p99_ms,
            )
            return True

        for service in MONITORED_SERVICES:
            restarts = self._prometheus.get_container_restart_delta(service)
            if restarts > 0:
                self._log.info(
                    "slo_check_restart_detected",
                    service=service,
                    restart_count=restarts,
                )
                return True

        return False

    async def _transition(self, breached: bool) -> None:
        """Publish a state-change event if the SLO status has changed.

        Args:
            breached: Whether the SLO is currently breached.
        """
        if breached and not self._slo_breached:
            self._slo_breached = True
            await self.publish(
                AgentMessage(
                    sender=self.agent_id,
                    type=MessageType.SLO_BREACHED,
                    payload={"reason": "threshold_exceeded"},
                )
            )
            self._log.info("slo_breached_published")
        elif not breached and self._slo_breached:
            self._slo_breached = False
            await self.publish(
                AgentMessage(
                    sender=self.agent_id,
                    type=MessageType.SLO_RECOVERED,
                    payload={},
                )
            )
            self._log.info("slo_recovered_published")
