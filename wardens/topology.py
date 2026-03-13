"""Shared runtime topology metadata for WARDENS."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOXIPROXY_CONFIG_PATH = REPO_ROOT / "infra" / "toxiproxy" / "config.json"

MONITORED_SERVICES: tuple[str, ...] = (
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
)


@dataclass(frozen=True, slots=True)
class ToxiproxyProxy:
    """Single Toxiproxy listener definition loaded from config.json."""

    name: str
    listen: str
    upstream: str

    @property
    def upstream_service(self) -> str:
        """Return the Docker service name behind the proxy."""
        return self.upstream.split(":", maxsplit=1)[0]


@lru_cache(maxsize=1)
def load_toxiproxy_proxies() -> tuple[ToxiproxyProxy, ...]:
    """Load the shared Toxiproxy topology from infra/toxiproxy/config.json."""
    raw = json.loads(TOXIPROXY_CONFIG_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError("Toxiproxy config must be a JSON array")

    proxies: list[ToxiproxyProxy] = []
    for item in raw:
        if not isinstance(item, dict):
            raise TypeError("Each Toxiproxy entry must be a JSON object")

        name = item.get("name")
        listen = item.get("listen")
        upstream = item.get("upstream")
        if (
            not isinstance(name, str)
            or not isinstance(listen, str)
            or not isinstance(upstream, str)
        ):
            raise TypeError("Each Toxiproxy entry must define string name/listen/upstream")
        if not name or not listen or not upstream:
            raise ValueError("Each Toxiproxy entry must define non-empty name/listen/upstream")

        proxies.append(
            ToxiproxyProxy(
                name=name,
                listen=listen,
                upstream=upstream,
            )
        )

    return tuple(proxies)


@lru_cache(maxsize=1)
def toxiproxy_proxy_names() -> tuple[str, ...]:
    """Return all configured Toxiproxy proxy names."""
    return tuple(proxy.name for proxy in load_toxiproxy_proxies())


@lru_cache(maxsize=1)
def toxiproxy_proxy_by_upstream_service() -> dict[str, str]:
    """Return a mapping from upstream Docker service name to proxy name."""
    return {proxy.upstream_service: proxy.name for proxy in load_toxiproxy_proxies()}
