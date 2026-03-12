"""SentinelAgent — polls Prometheus for SLO breaches and publishes events."""

import asyncio
import contextlib
from typing import ClassVar

import structlog

from wardens.agents.base import BaseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.prometheus_client import MetricsUnavailableError, PrometheusClient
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
        self._last_attack_correlation_id: str | None = None
        self._running = False
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Start the SLO polling loop."""
        self._running = True
        self._bus.subscribe(MessageType.ROUND_START, self.handle)
        self._bus.subscribe(MessageType.ATTACK_INITIATED, self.handle)
        self._bus.subscribe(MessageType.ATTACK_COMPLETED, self.handle)
        self._task = asyncio.create_task(self._poll_loop())
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the polling loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._log.info("agent_stopped")

    async def handle(self, message: AgentMessage) -> None:
        """Track the latest attack correlation ID for downstream event chaining.

        Args:
            message: ROUND_START or ATTACK_* message.

        """
        if message.type == MessageType.ROUND_START:
            self._last_attack_correlation_id = None
            return

        if message.correlation_id:
            self._last_attack_correlation_id = message.correlation_id

    async def _poll_loop(self) -> None:
        """Continuously poll Prometheus and publish SLO state transitions."""
        while self._running:
            try:
                breached, reason = self._check_slos()
                await self._transition(breached, reason)
            except Exception:
                self._log.exception("poll_error")
            await asyncio.sleep(self._config.poll_interval_seconds)

    def _check_slos(self) -> tuple[bool, str]:
        """Query Prometheus and return True if any SLO is currently breached.

        Returns:
            Tuple of breach state and a short reason.

        """
        frontend_state = self._check_frontend_slos()
        if frontend_state is not None:
            return frontend_state

        container_state = self._check_container_slos()
        if container_state is not None:
            return container_state

        return False, "healthy"

    def _check_frontend_slos(self) -> tuple[bool, str] | None:
        """Check frontend latency and error SLOs."""
        try:
            error_rate = self._prometheus.get_frontend_http_error_rate()
        except MetricsUnavailableError as exc:
            self._log.warning("frontend_error_rate_unavailable", error=str(exc))
            return True, "telemetry_unavailable"

        if error_rate > self._config.slo_error_rate_percent:
            self._log.info(
                "slo_check_error_rate_exceeded",
                error_rate=error_rate,
                threshold=self._config.slo_error_rate_percent,
            )
            return True, "error_rate_exceeded"

        try:
            latency = self._prometheus.get_frontend_p99_latency_ms()
        except MetricsUnavailableError as exc:
            self._log.warning("frontend_latency_unavailable", error=str(exc))
            return True, "telemetry_unavailable"

        if latency > self._config.slo_latency_p99_ms:
            self._log.info(
                "slo_check_latency_exceeded",
                latency_ms=latency,
                threshold_ms=self._config.slo_latency_p99_ms,
            )
            return True, "latency_exceeded"

        return None

    def _check_container_slos(self) -> tuple[bool, str] | None:
        """Check lifecycle-related container telemetry for all monitored services."""
        for service in MONITORED_SERVICES:
            try:
                restarts = self._prometheus.get_container_restart_delta(service)
            except MetricsUnavailableError as exc:
                self._log.warning(
                    "container_restart_metric_unavailable",
                    service=service,
                    error=str(exc),
                )
                return True, "telemetry_unavailable"

            if restarts > 0:
                self._log.info(
                    "slo_check_restart_detected",
                    service=service,
                    restart_count=restarts,
                )
                return True, "restart_detected"

        return None

    async def _transition(self, breached: bool, reason: str) -> None:
        """Publish a state-change event if the SLO status has changed.

        Args:
            breached: Whether the SLO is currently breached.
            reason: Why the current state is considered breached or healthy.

        """
        if breached and not self._slo_breached:
            self._slo_breached = True
            await self.publish(
                AgentMessage(
                    sender=self.agent_id,
                    type=MessageType.SLO_BREACHED,
                    payload={"reason": reason},
                    correlation_id=self._last_attack_correlation_id,
                )
            )
            self._log.info("slo_breached_published")
        elif not breached and self._slo_breached:
            self._slo_breached = False
            await self.publish(
                AgentMessage(
                    sender=self.agent_id,
                    type=MessageType.SLO_RECOVERED,
                    payload={"reason": reason},
                    correlation_id=self._last_attack_correlation_id,
                )
            )
            self._log.info("slo_recovered_published")
