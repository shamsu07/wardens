"""Unit tests for the DockerClient wrapper."""

import pytest
from docker.errors import NotFound
from pytest_mock import MockerFixture

from wardens.clients.docker_client import DockerClient


@pytest.fixture
def mock_sdk(mocker: MockerFixture) -> object:
    sdk = mocker.MagicMock()
    container = mocker.MagicMock()
    container.id = "abc123"
    container.attrs = {
        "HostConfig": {
            "CpuQuota": 100000,
            "Memory": 536870912,
        }
    }
    container.labels = {
        "com.docker.compose.service": "myservice",
        "com.docker.compose.project": "target",
        "com.docker.compose.project.working_dir": "/workspace/project",
        "com.docker.compose.project.config_files": "/workspace/project/docker-compose.yml",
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


def test_get_container_falls_back_to_compose_service_label(
    client: DockerClient,
    mock_sdk: object,
) -> None:
    container = mock_sdk.containers.get.return_value
    mock_sdk.containers.get.side_effect = NotFound("not found")
    mock_sdk.containers.list.return_value = [container]

    resolved = client.get_container("myservice")

    assert resolved is container
    mock_sdk.containers.get.assert_called_once_with("myservice")
    mock_sdk.containers.list.assert_called_once_with(
        all=True,
        filters={"label": "com.docker.compose.service=myservice"},
    )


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
        memswap_limit=134217728,
    )


def test_update_container_resources_accepts_partial_updates(
    client: DockerClient, mock_sdk: object
) -> None:
    client.update_container_resources("myservice", cpu_quota=50000)
    mock_sdk.containers.get.return_value.update.assert_called_once_with(cpu_quota=50000)


def test_get_container_resource_limits_returns_correct_types(
    client: DockerClient,
) -> None:
    limits = client.get_container_resource_limits("myservice")
    assert isinstance(limits["cpu_quota"], int)
    assert isinstance(limits["mem_limit"], int)
    assert limits["cpu_quota"] == 100000
    assert limits["mem_limit"] == 536870912


def test_restore_container_resources_recreates_for_unlimited_memory(
    client: DockerClient, mocker: MockerFixture
) -> None:
    remove_mock = mocker.patch.object(client, "remove_container_resource_limits")

    client.restore_container_resources("myservice", cpu_quota=0, mem_limit=0)

    remove_mock.assert_called_once_with("myservice")


def test_remove_container_resource_limits_recreates_compose_service(
    client: DockerClient, mocker: MockerFixture
) -> None:
    run_mock = mocker.patch("wardens.clients.docker_client.subprocess.run")

    client.remove_container_resource_limits("myservice")

    run_mock.assert_called_once_with(
        [
            "docker",
            "compose",
            "--project-name",
            "target",
            "-f",
            "/workspace/project/docker-compose.yml",
            "up",
            "-d",
            "--force-recreate",
            "--no-deps",
            "myservice",
        ],
        check=True,
        cwd="/workspace/project",
        capture_output=True,
        text=True,
    )
