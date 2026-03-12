"""AnomalyDetectorAgent — builds structured anomaly reports from Prometheus data."""

from datetime import datetime, timedelta, timezone
from typing import ClassVar

import structlog

from wardens.agents.base import BaseAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.prometheus_client import PrometheusClient

logger = structlog.get_logger(__name__)

ANALYSIS_WINDOW_SECONDS: int = 60
RANGE_STEP: str = "5s"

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


class AnomalyDetectorAgent(BaseAgent):
    """Blue-team agent that builds structured anomaly reports on SLO breach.

    Subscribes to SLO_BREACHED. Queries Prometheus for the last 60 seconds of
    data across all monitored services and publishes a structured anomaly report.
    """

    AGENT_ID: ClassVar[str] = "anomaly_detector"

    def __init__(self, bus: EventBus, prometheus: PrometheusClient) -> None:
        """Initialise the AnomalyDetectorAgent.

        Args:
            bus: Shared event bus.
            prometheus: Prometheus client for metric queries.
        """
        super().__init__(self.AGENT_ID, bus)
        self._prometheus = prometheus

    async def start(self) -> None:
        """Start the agent and register event subscriptions."""
        self._bus.subscribe(MessageType.SLO_BREACHED, self.handle)
        self._log.info("agent_started")

    async def stop(self) -> None:
        """Gracefully stop the agent."""
        self._log.info("agent_stopped")

    async def handle(self, message: AgentMessage) -> None:
        """Handle an SLO_BREACHED event by building and publishing an anomaly report.

        Args:
            message: SLO_BREACHED message from the SentinelAgent.
        """
        try:
            report = self._build_anomaly_report()
            await self.publish(
                AgentMessage(
                    sender=self.agent_id,
                    type=MessageType.ANOMALY_DETECTED,
                    payload=report,
                    correlation_id=message.correlation_id,
                )
            )
            self._log.info("anomaly_report_published", degraded_services=report["degraded_services"])
        except Exception:
            self._log.exception("anomaly_detection_failed")

    def _build_anomaly_report(self) -> dict[str, object]:
        """Query Prometheus and construct a structured anomaly report.

        Returns:
            A dict describing degraded services, metric snapshots, and the
            analysis window start timestamp.
        """
        now = datetime.now(tz=timezone.utc)
        window_start = now - timedelta(seconds=ANALYSIS_WINDOW_SECONDS)
        degraded_services: list[dict[str, object]] = []

        for service in MONITORED_SERVICES:
            error_rate = self._prometheus.get_http_error_rate(service)
            latency_ms = self._prometheus.get_p99_latency_ms(service)
            restarts = self._prometheus.get_container_restart_delta(service)

            if error_rate > 0.0 or latency_ms > 0.0 or restarts > 0:
                degraded_services.append(
                    {
                        "service": service,
                        "error_rate_percent": error_rate,
                        "p99_latency_ms": latency_ms,
                        "restart_count": restarts,
                    }
                )

        return {
            "degraded_services": degraded_services,
            "analysis_window_start": window_start.isoformat(),
            "analysis_window_end": now.isoformat(),
            "total_services_checked": len(MONITORED_SERVICES),
        }
