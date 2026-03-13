"""Tests for shared runtime topology helpers."""

from pytest_mock import MockerFixture

from wardens.main import _setup_toxiproxy_proxies
from wardens.topology import (
    load_toxiproxy_proxies,
    toxiproxy_proxy_by_upstream_service,
    toxiproxy_proxy_names,
)


def test_toxiproxy_topology_loaded_from_shared_config() -> None:
    proxies = load_toxiproxy_proxies()

    assert len(proxies) == 4
    assert toxiproxy_proxy_names() == (
        "frontend_productcatalog",
        "frontend_cart",
        "checkout_payment",
        "checkout_email",
    )
    assert (
        toxiproxy_proxy_by_upstream_service()["productcatalogservice"]
        == "frontend_productcatalog"
    )
    assert proxies[0].listen == "0.0.0.0:8475"


def test_setup_toxiproxy_proxies_creates_missing_proxies(mocker: MockerFixture) -> None:
    toxiproxy = mocker.MagicMock()
    toxiproxy.get_proxy.side_effect = RuntimeError("missing")

    _setup_toxiproxy_proxies(toxiproxy)

    assert toxiproxy.create_proxy.call_count == len(load_toxiproxy_proxies())


def test_setup_toxiproxy_proxies_skips_existing_proxies(mocker: MockerFixture) -> None:
    toxiproxy = mocker.MagicMock()
    toxiproxy.get_proxy.return_value = object()

    _setup_toxiproxy_proxies(toxiproxy)

    toxiproxy.create_proxy.assert_not_called()
