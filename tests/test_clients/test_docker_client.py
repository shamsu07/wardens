"""Unit tests for the DockerClient wrapper."""

import pytest
from pytest_mock import MockerFixture

from wardens.clients.docker_client import DockerClient


@pytest.fixture
def mock_sdk(mocker: MockerFixture) -> object:
    sdk = mocker.MagicMock()
    container = mocker.MagicMock()
    container.attrs = {
        "HostConfig": {
            "CpuQuota": 100000,
            "Memory": 536870912,
        }
    }
    sdk.containers.get.return_value = container
    return sdk


@pytest.fixture
def client(mock_sdk: object, mocker: MockerFixture) -> DockerClient:
    mocker.patch("wardens.clients.docker_client.docker.DockerClient", return_value=mock_sdk)
    return DockerClient(socket_url="unix:///var/run/docker.sock")


def test_get_container_calls_sdk(client: DockerClient, mock_sdk: object) -> None:
    client.get_container("myservice")
    mock_sdk.containers.get.assert_called_once_with("myservice")


def test_stop_container_calls_sdk(client: DockerClient, mock_sdk: object) -> None:
    client.stop_container("myservice")
    mock_sdk.containers.get.assert_called_with("myservice")
    mock_sdk.containers.get.return_value.stop.assert_called_once()


def test_start_container_calls_sdk(client: DockerClient, mock_sdk: object) -> None:
    client.start_container("myservice")
    mock_sdk.containers.get.return_value.start.assert_called_once()


def test_pause_container_calls_sdk(client: DockerClient, mock_sdk: object) -> None:
    client.pause_container("myservice")
    mock_sdk.containers.get.return_value.pause.assert_called_once()


def test_unpause_container_calls_sdk(client: DockerClient, mock_sdk: object) -> None:
    client.unpause_container("myservice")
    mock_sdk.containers.get.return_value.unpause.assert_called_once()


def test_restart_container_calls_sdk(client: DockerClient, mock_sdk: object) -> None:
    client.restart_container("myservice")
    mock_sdk.containers.get.return_value.restart.assert_called_once()


def test_update_container_resources_calls_sdk(client: DockerClient, mock_sdk: object) -> None:
    client.update_container_resources("myservice", cpu_quota=50000, mem_limit=134217728)
    mock_sdk.containers.get.return_value.update.assert_called_once_with(
        cpu_quota=50000,
        mem_limit=134217728,
    )


def test_get_container_resource_limits_returns_correct_types(
    client: DockerClient,
) -> None:
    limits = client.get_container_resource_limits("myservice")
    assert isinstance(limits["cpu_quota"], int)
    assert isinstance(limits["mem_limit"], int)
    assert limits["cpu_quota"] == 100000
    assert limits["mem_limit"] == 536870912
