"""Pydantic-settings configuration for WARDENS."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    """Application configuration loaded from environment variables.

    All values can be overridden via a .env file or environment variables.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    anthropic_api_key: str = Field(description="Anthropic API key for Claude integration")
    docker_socket: str = Field(
        default="unix:///var/run/docker.sock",
        description="Docker socket path",
    )
    toxiproxy_host: str = Field(
        default="localhost",
        description="Toxiproxy API host",
    )
    toxiproxy_port: int = Field(
        default=8474,
        description="Toxiproxy API port",
    )
    prometheus_url: str = Field(
        default="http://localhost:9090",
        description="Prometheus base URL",
    )
    total_rounds: int = Field(
        default=10,
        description="Total number of game rounds to run",
    )
    round_duration_seconds: float = Field(
        default=30.0,
        description="How long each attack round runs before cleanup begins",
    )
    post_round_observation_seconds: float = Field(
        default=5.0,
        description="How long to observe recovery after round cleanup before scoring",
    )
    poll_interval_seconds: float = Field(
        default=2.0,
        description="Sentinel polling interval in seconds",
    )
    slo_latency_p99_ms: float = Field(
        default=500.0,
        description="SLO p99 latency threshold in milliseconds",
    )
    slo_error_rate_percent: float = Field(
        default=1.0,
        description="SLO HTTP error rate threshold as a percentage",
    )
    log_level: str = Field(
        default="INFO",
        description="Logging level: DEBUG | INFO | WARNING | ERROR",
    )
    headless: bool = Field(
        default=False,
        description="Disable the Rich dashboard for non-interactive runs",
    )
    initial_attack_vector: str = Field(
        default="network_chaos",
        description="Attack vector to use for the first round",
    )
    initial_target_service: str = Field(
        default="productcatalogservice",
        description="Target service to use for the first round",
    )
