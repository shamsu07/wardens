"""WARDENS main entrypoint — wires all components and starts the game loop."""

import asyncio

import anthropic
import structlog

from wardens.agents.blue.anomaly_detector import AnomalyDetectorAgent
from wardens.agents.blue.remediation import RemediationAgent
from wardens.agents.blue.root_cause import RootCauseAgent
from wardens.agents.blue.sentinel import SentinelAgent
from wardens.agents.red.cascade import CascadeAgent
from wardens.agents.red.container_kill import ContainerKillAgent
from wardens.agents.red.network_chaos import NetworkChaosAgent
from wardens.agents.red.resource import ResourceAgent
from wardens.bus.event_bus import EventBus
from wardens.bus.messages import AgentMessage, MessageType
from wardens.clients.docker_client import DockerClient
from wardens.clients.prometheus_client import PrometheusClient
from wardens.clients.toxiproxy_client import ToxiproxyClient
from wardens.config import Config
from wardens.logging import configure_logging
from wardens.orchestrator.orchestrator import OrchestratorAgent
from wardens.ui.dashboard import Dashboard

logger = structlog.get_logger(__name__)

PROXY_DEFINITIONS: list[dict[str, str]] = [
    {
        "name": "frontend_productcatalog",
        "listen": "0.0.0.0:8475",
        "upstream": "productcatalogservice:3550",
    },
    {
        "name": "frontend_cart",
        "listen": "0.0.0.0:8476",
        "upstream": "cartservice:7070",
    },
    {
        "name": "checkout_payment",
        "listen": "0.0.0.0:8477",
        "upstream": "paymentservice:50051",
    },
    {
        "name": "checkout_email",
        "listen": "0.0.0.0:8478",
        "upstream": "emailservice:8080",
    },
]


def _setup_toxiproxy_proxies(toxiproxy: ToxiproxyClient) -> None:
    """Idempotently create Toxiproxy proxies for the four critical service links.

    If a proxy already exists, the creation error is silently ignored.

    Args:
        toxiproxy: The Toxiproxy client to use for proxy creation.

    """
    for defn in PROXY_DEFINITIONS:
        try:
            toxiproxy.create_proxy(
                name=defn["name"],
                listen=defn["listen"],
                upstream=defn["upstream"],
            )
        except Exception:
            logger.debug("proxy_already_exists_or_create_failed", name=defn["name"])


async def _run(config: Config) -> None:
    """Construct all components, run the game loop, and clean up.

    Args:
        config: Loaded application configuration.

    """
    docker = DockerClient(socket_url=config.docker_socket)
    toxiproxy = ToxiproxyClient(host=config.toxiproxy_host, port=config.toxiproxy_port)
    prometheus = PrometheusClient(url=config.prometheus_url, docker=docker)
    anthropic_client = anthropic.Anthropic(api_key=config.anthropic_api_key)

    _setup_toxiproxy_proxies(toxiproxy)

    bus = EventBus()

    orchestrator = OrchestratorAgent(bus=bus, config=config, anthropic_client=anthropic_client)
    dashboard = None if config.headless else Dashboard(state=orchestrator.state)

    if dashboard is not None:

        async def record_dashboard_event(message: AgentMessage) -> None:
            dashboard.record_event(message)

        for msg_type in MessageType:
            bus.subscribe(msg_type, record_dashboard_event)

    agents = [
        NetworkChaosAgent(bus=bus, toxiproxy=toxiproxy),
        ResourceAgent(bus=bus, docker=docker),
        ContainerKillAgent(bus=bus, docker=docker),
        CascadeAgent(bus=bus, toxiproxy=toxiproxy, docker=docker),
        SentinelAgent(bus=bus, prometheus=prometheus, config=config),
        AnomalyDetectorAgent(bus=bus, prometheus=prometheus),
        RootCauseAgent(bus=bus, config=config, anthropic_client=anthropic_client),
        RemediationAgent(bus=bus, docker=docker, toxiproxy=toxiproxy),
        orchestrator,
    ]

    for agent in agents:
        await agent.start()

    if dashboard is not None:
        dashboard.start()

    try:
        await orchestrator.run()
    finally:
        for agent in agents:
            await agent.stop()
        if dashboard is not None:
            dashboard.stop()
        logger.info(
            "game_summary",
            total_red=orchestrator.state.total_red_score,
            total_blue=orchestrator.state.total_blue_score,
            rounds_played=len(orchestrator.state.round_history),
        )


def main() -> None:
    """Load config, configure logging, and run the game loop."""
    config = Config()
    configure_logging(config.log_level)
    logger.info("wardens_starting", total_rounds=config.total_rounds)
    asyncio.run(_run(config))


if __name__ == "__main__":
    main()
