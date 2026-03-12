"""Thin wrapper around prometheus-api-client for metrics queries."""

from datetime import datetime

import structlog
from prometheus_api_client import PrometheusConnect

logger = structlog.get_logger(__name__)


class PrometheusClient:
    """Thin wrapper over prometheus-api-client.

    Provides typed, documented methods for the metric queries that WARDENS
    blue-team agents need. All interpretation logic lives in the agents.
    """

    def __init__(self, url: str) -> None:
        """Initialise the Prometheus client.

        Args:
            url: Prometheus base URL, e.g. http://localhost:9090.
        """
        self._client = PrometheusConnect(url=url, disable_ssl=True)

    def query(self, promql: str) -> list[dict[str, object]]:
        """Execute an instant PromQL query.

        Args:
            promql: A valid PromQL expression.

        Returns:
            List of result dicts as returned by the Prometheus HTTP API.
        """
        result: list[dict[str, object]] = self._client.custom_query(query=promql)
        return result

    def query_range(
        self,
        promql: str,
        start: datetime,
        end: datetime,
        step: str,
    ) -> list[dict[str, object]]:
        """Execute a range PromQL query.

        Args:
            promql: A valid PromQL expression.
            start: Range start time.
            end: Range end time.
            step: Resolution step, e.g. "15s".

        Returns:
            List of result dicts as returned by the Prometheus HTTP API.
        """
        result: list[dict[str, object]] = self._client.custom_query_range(
            query=promql,
            start_time=start,
            end_time=end,
            step=step,
        )
        return result

    def get_http_error_rate(self, service: str) -> float:
        """Return the current HTTP 5xx error rate percentage for a service.

        Args:
            service: The service name label to filter on.

        Returns:
            Error rate as a percentage (0.0–100.0). Returns 0.0 if no data.
        """
        promql = (
            f'100 * sum(rate(http_requests_total{{service="{service}",'
            f'status=~"5.."}}'
            f"[1m])) / sum(rate(http_requests_total{{service=\"{service}\"}}[1m]))"
        )
        results = self.query(promql)
        if not results:
            return 0.0
        value = results[0].get("value", [None, "0"])
        return float(str(value[1]))  # type: ignore[index]

    def get_p99_latency_ms(self, service: str) -> float:
        """Return the current p99 request latency in milliseconds for a service.

        Args:
            service: The service name label to filter on.

        Returns:
            p99 latency in milliseconds. Returns 0.0 if no data.
        """
        promql = (
            f'histogram_quantile(0.99, sum(rate('
            f'http_request_duration_seconds_bucket{{service="{service}"}}[1m])) '
            f"by (le)) * 1000"
        )
        results = self.query(promql)
        if not results:
            return 0.0
        value = results[0].get("value", [None, "0"])
        return float(str(value[1]))  # type: ignore[index]

    def get_container_restart_delta(self, service: str) -> int:
        """Return the number of container restarts in the last minute for a service.

        Args:
            service: The container name label to filter on.

        Returns:
            Restart count delta. Returns 0 if no data.
        """
        promql = (
            f'increase(container_restart_count{{name="{service}"}}[1m])'
        )
        results = self.query(promql)
        if not results:
            return 0
        value = results[0].get("value", [None, "0"])
        return int(float(str(value[1])))  # type: ignore[index]
