"""Unit tests for the ToxiproxyClient wrapper."""

import pytest
from pytest_mock import MockerFixture

from wardens.clients.toxiproxy_client import ToxiproxyClient


@pytest.fixture
def mock_sdk(mocker: MockerFixture) -> object:
    sdk = mocker.MagicMock()
    proxy = mocker.MagicMock()
    proxy.toxics.return_value = []
    sdk.get_proxy.return_value = proxy
    sdk.create.return_value = proxy
    return sdk


@pytest.fixture
def client(mock_sdk: object, mocker: MockerFixture) -> ToxiproxyClient:
    mocker.patch("wardens.clients.toxiproxy_client.Toxiproxy", return_value=mock_sdk)
    return ToxiproxyClient(host="localhost", port=8474)


def test_create_proxy_calls_sdk(client: ToxiproxyClient, mock_sdk: object) -> None:
    client.create_proxy("my_proxy", "0.0.0.0:8475", "upstream:3550")
    mock_sdk.create.assert_called_once_with(
        name="my_proxy",
        listen="0.0.0.0:8475",
        upstream="upstream:3550",
    )


def test_get_proxy_calls_sdk(client: ToxiproxyClient, mock_sdk: object) -> None:
    client.get_proxy("my_proxy")
    mock_sdk.get_proxy.assert_called_once_with("my_proxy")


def test_add_toxic_calls_proxy(client: ToxiproxyClient, mock_sdk: object) -> None:
    client.add_toxic("my_proxy", "latency", latency=200, jitter=50)
    proxy = mock_sdk.get_proxy.return_value
    proxy.add_toxic.assert_called_once_with(
        type="latency",
        attributes={"latency": 200, "jitter": 50},
    )


def test_remove_all_toxics_destroys_each(
    client: ToxiproxyClient, mock_sdk: object, mocker: MockerFixture
) -> None:
    proxy = mock_sdk.get_proxy.return_value
    proxy.toxics.return_value = {
        "latency_downstream": mocker.MagicMock(),
        "bandwidth_downstream": mocker.MagicMock(),
    }

    client.remove_all_toxics("my_proxy")

    proxy.destroy_toxic.assert_any_call("latency_downstream")
    proxy.destroy_toxic.assert_any_call("bandwidth_downstream")


def test_reset_proxy_removes_all_toxics(
    client: ToxiproxyClient, mock_sdk: object
) -> None:
    client.reset_proxy("my_proxy")
    proxy = mock_sdk.get_proxy.return_value
    proxy.toxics.assert_called()
