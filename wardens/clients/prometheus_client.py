"""Thin wrapper around prometheus-api-client for metrics queries."""

import math
import re
from datetime import datetime

import structlog
from prometheus_api_client import PrometheusConnect

from wardens.clients.docker_client import DockerClient

logger = structlog.get_logger(__name__)

CADVISOR_JOB: str = "cadvisor"
FRONTEND_PROBE_JOB: str = "frontend_probe"
FRONTEND_TARGET_SERVICE: str = "frontend"
PROMETHEUS_SCALAR_VALUE_SIZE: int = 2


class MetricsUnavailableError(RuntimeError):
    """Raised when Prometheus has no usable data for a required query."""


class PrometheusClient:
    """Thin wrapper over prometheus-api-client.

    Provides typed, documented methods for the metric queries that WARDENS
    blue-team agents need. All interpretation logic lives in the agents.
    """

    def __init__(self, url: str, docker: DockerClient | None = None) -> None:
        """Initialise the Prometheus client.

        Args:
            url: Prometheus base URL, e.g. http://localhost:9090.
            docker: Optional Docker client used to resolve service names to IDs.

        """
        self._client = PrometheusConnect(url=url, disable_ssl=True)
        self._docker = docker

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

    def _query_scalar(self, promql: str) -> float:
        """Execute a scalar query and raise if Prometheus has no usable data.

        Args:
            promql: The scalar PromQL expression to run.

        Returns:
            The parsed float value from the first result row.

        Raises:
            MetricsUnavailableError: If the query returns no series or a NaN value.

        """
        results = self.query(promql)
        if not results:
            raise MetricsUnavailableError(f"Prometheus returned no data for query: {promql}")

        value = results[0].get("value")
        if not isinstance(value, list) or len(value) < PROMETHEUS_SCALAR_VALUE_SIZE:
            raise MetricsUnavailableError(f"Prometheus returned malformed data for query: {promql}")

        scalar = float(str(value[1]))
        if math.isnan(scalar):
            raise MetricsUnavailableError(f"Prometheus returned NaN for query: {promql}")

        return scalar

    def get_frontend_http_error_rate(self) -> float:
        """Return the current frontend HTTP error rate percentage.

        Returns:
            Error rate as a percentage (0.0-100.0).

        Raises:
            MetricsUnavailableError: If the frontend probe data is unavailable.

        """
        promql = (
            "100 * (1 - avg_over_time("
            f'probe_success{{job="{FRONTEND_PROBE_JOB}",'
            f'target_service="{FRONTEND_TARGET_SERVICE}"}}[1m]))'
        )
        return self._query_scalar(promql)

    def get_frontend_p99_latency_ms(self) -> float:
        """Return the current frontend probe p99 latency in milliseconds.

        Returns:
            Probe latency p99 in milliseconds.

        Raises:
            MetricsUnavailableError: If the frontend probe data is unavailable.

        """
        promql = (
            "quantile_over_time(0.99, "
            f'probe_duration_seconds{{job="{FRONTEND_PROBE_JOB}",'
            f'target_service="{FRONTEND_TARGET_SERVICE}"}}[1m]) * 1000'
        )
        return self._query_scalar(promql)

    def get_container_restart_delta(self, service: str) -> int:
        """Return the number of container restarts in the last minute for a service.

        Args:
            service: The compose service name to resolve and inspect.

        Returns:
            Restart count delta.

        Raises:
            MetricsUnavailableError: If cAdvisor data is unavailable for the service.

        """
        if self._docker is None:
            raise MetricsUnavailableError("Docker-backed container lookup is not configured")

        container = self._docker.get_container(service)
        container_id = re.escape(str(container.id))
        promql = (
            "changes(container_start_time_seconds{"
            f'job="{CADVISOR_JOB}",id=~".*{container_id}.*"'
            "}[1m])"
        )
        return int(self._query_scalar(promql))
