"""Unit tests for the PrometheusClient wrapper."""

from datetime import UTC, datetime

import pytest
from pytest_mock import MockerFixture

from wardens.clients.prometheus_client import MetricsUnavailableError, PrometheusClient


@pytest.fixture
def mock_sdk(mocker: MockerFixture) -> object:
    return mocker.MagicMock()


@pytest.fixture
def mock_docker(mocker: MockerFixture) -> object:
    docker = mocker.MagicMock()
    docker.get_container.return_value.id = "abc123"
    return docker


@pytest.fixture
def client(mock_sdk: object, mock_docker: object, mocker: MockerFixture) -> PrometheusClient:
    mocker.patch(
        "wardens.clients.prometheus_client.PrometheusConnect",
        return_value=mock_sdk,
    )
    return PrometheusClient(url="http://localhost:9090", docker=mock_docker)


def test_query_calls_custom_query(client: PrometheusClient, mock_sdk: object) -> None:
    mock_sdk.custom_query.return_value = []
    result = client.query("up")
    mock_sdk.custom_query.assert_called_once_with(query="up")
    assert result == []


def test_query_range_calls_custom_query_range(client: PrometheusClient, mock_sdk: object) -> None:
    mock_sdk.custom_query_range.return_value = []
    start = datetime(2025, 1, 1, tzinfo=UTC)
    end = datetime(2025, 1, 1, 0, 1, tzinfo=UTC)
    result = client.query_range("up", start, end, "15s")
    mock_sdk.custom_query_range.assert_called_once()
    assert result == []


def test_get_frontend_http_error_rate_returns_float(
    client: PrometheusClient, mock_sdk: object
) -> None:
    mock_sdk.custom_query.return_value = [{"value": [0, "2.5"]}]
    rate = client.get_frontend_http_error_rate()
    assert isinstance(rate, float)
    assert rate == 2.5


def test_get_frontend_http_error_rate_raises_on_no_data(
    client: PrometheusClient, mock_sdk: object
) -> None:
    mock_sdk.custom_query.return_value = []
    with pytest.raises(MetricsUnavailableError):
        client.get_frontend_http_error_rate()


def test_get_frontend_p99_latency_ms_returns_float(
    client: PrometheusClient, mock_sdk: object
) -> None:
    mock_sdk.custom_query.return_value = [{"value": [0, "350.0"]}]
    latency = client.get_frontend_p99_latency_ms()
    assert isinstance(latency, float)
    assert latency == 350.0


def test_get_container_restart_delta_returns_int(
    client: PrometheusClient, mock_sdk: object, mock_docker: object
) -> None:
    mock_sdk.custom_query.return_value = [{"value": [0, "3.0"]}]
    restarts = client.get_container_restart_delta("myservice")
    assert isinstance(restarts, int)
    assert restarts == 3
    mock_docker.get_container.assert_called_once_with("myservice")


def test_get_container_restart_delta_raises_on_no_data(
    client: PrometheusClient, mock_sdk: object
) -> None:
    mock_sdk.custom_query.return_value = []
    with pytest.raises(MetricsUnavailableError):
        client.get_container_restart_delta("myservice")
