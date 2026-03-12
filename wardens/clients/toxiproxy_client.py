"""Thin wrapper around toxiproxy-python for network chaos injection."""

from typing import Any

import structlog
from toxiproxy import Toxiproxy
from toxiproxy.proxy import Proxy

logger = structlog.get_logger(__name__)


class ToxiproxyClient:
    """Thin wrapper over the toxiproxy-python library.

    Provides typed, documented methods for proxy and toxic management.
    All chaos logic lives in the agents — this class stays dumb.
    """

    def __init__(self, host: str, port: int) -> None:
        """Initialise the Toxiproxy client.

        Args:
            host: Toxiproxy API host.
            port: Toxiproxy API port.
        """
        self._client = Toxiproxy()
        self._client.update_api_consumer(f"http://{host}:{port}")

    def create_proxy(self, name: str, listen: str, upstream: str) -> Proxy:
        """Create a new Toxiproxy proxy.

        Args:
            name: Unique proxy name.
            listen: Address for the proxy to listen on, e.g. 0.0.0.0:8475.
            upstream: Upstream address to forward traffic to.

        Returns:
            The created proxy object.
        """
        proxy: Proxy = self._client.create(name=name, listen=listen, upstream=upstream)
        logger.info("proxy_created", name=name, listen=listen, upstream=upstream)
        return proxy

    def get_proxy(self, name: str) -> Proxy:
        """Retrieve an existing proxy by name.

        Args:
            name: The proxy name.

        Returns:
            The proxy object.
        """
        proxy: Proxy = self._client.get_proxy(name)
        return proxy

    def add_toxic(
        self,
        proxy_name: str,
        toxic_type: str,
        **kwargs: Any,  # noqa: ANN401
    ) -> None:
        """Add a toxic to an existing proxy.

        Args:
            proxy_name: The name of the proxy to add the toxic to.
            toxic_type: The toxic type, e.g. latency, bandwidth, slow_close.
            **kwargs: Toxic-type-specific attributes (e.g. latency=200, jitter=50).
        """
        proxy = self.get_proxy(proxy_name)
        proxy.add_toxic(type=toxic_type, attributes=kwargs)
        logger.info(
            "toxic_added",
            proxy=proxy_name,
            toxic_type=toxic_type,
            attributes=kwargs,
        )

    def remove_all_toxics(self, proxy_name: str) -> None:
        """Remove every toxic from a proxy, restoring clean pass-through behaviour.

        Args:
            proxy_name: The name of the proxy to clean.
        """
        proxy = self.get_proxy(proxy_name)
        for toxic in proxy.toxics():
            toxic.destroy()
        logger.info("all_toxics_removed", proxy=proxy_name)

    def reset_proxy(self, proxy_name: str) -> None:
        """Reset a proxy to a clean state by removing all toxics.

        Args:
            proxy_name: The name of the proxy to reset.
        """
        self.remove_all_toxics(proxy_name)
        logger.info("proxy_reset", proxy=proxy_name)
