"""Thin wrapper around the Docker SDK for container lifecycle operations."""

import subprocess

import docker
import docker.models.containers
import structlog
from docker.errors import NotFound

logger = structlog.get_logger(__name__)


class DockerClient:
    """Thin wrapper over the Docker SDK.

    Provides typed, documented methods for the container operations that
    WARDENS agents need. All logic lives in the agents — this class stays dumb.
    """

    def __init__(self, socket_url: str) -> None:
        """Initialise the Docker client.

        Args:
            socket_url: Docker socket URL, e.g. unix:///var/run/docker.sock.

        """
        self._client = docker.DockerClient(base_url=socket_url)

    def get_container(self, name: str) -> docker.models.containers.Container:
        """Retrieve a container by name.

        Args:
            name: The container name or ID.

        Returns:
            The Docker container object.

        """
        try:
            return self._client.containers.get(name)  # type: ignore[return-value]
        except NotFound:
            # Compose-managed containers are often named "<project>-<service>-1".
            matches = self._client.containers.list(
                all=True,
                filters={"label": f"com.docker.compose.service={name}"},
            )
            if matches:
                return matches[0]  # type: ignore[return-value]
            raise

    def stop_container(self, name: str) -> None:
        """Stop a running container.

        Args:
            name: The container name or ID.

        """
        container = self.get_container(name)
        container.stop()
        logger.info("container_stopped", container=name)

    def start_container(self, name: str) -> None:
        """Start a stopped container.

        Args:
            name: The container name or ID.

        """
        container = self.get_container(name)
        container.start()
        logger.info("container_started", container=name)

    def pause_container(self, name: str) -> None:
        """Pause a running container.

        Args:
            name: The container name or ID.

        """
        container = self.get_container(name)
        container.pause()
        logger.info("container_paused", container=name)

    def unpause_container(self, name: str) -> None:
        """Unpause a paused container.

        Args:
            name: The container name or ID.

        """
        container = self.get_container(name)
        container.unpause()
        logger.info("container_unpaused", container=name)

    def update_container_resources(
        self,
        name: str,
        cpu_quota: int | None = None,
        mem_limit: int | None = None,
    ) -> None:
        """Update CPU and memory limits for a running container.

        Args:
            name: The container name or ID.
            cpu_quota: CPU quota in microseconds per cpu_period (100000 = 1 core).
            mem_limit: Memory limit in bytes.

        """
        container = self.get_container(name)
        update_kwargs: dict[str, int] = {}
        if cpu_quota is not None:
            update_kwargs["cpu_quota"] = cpu_quota
        if mem_limit is not None:
            update_kwargs["mem_limit"] = mem_limit
            update_kwargs["memswap_limit"] = mem_limit

        container.update(**update_kwargs)
        logger.info(
            "container_resources_updated",
            container=name,
            cpu_quota=cpu_quota,
            mem_limit=mem_limit,
        )

    def get_container_resource_limits(self, name: str) -> dict[str, int]:
        """Fetch the current CPU and memory resource limits for a container.

        Args:
            name: The container name or ID.

        Returns:
            A dict with keys ``cpu_quota`` and ``mem_limit``.

        """
        container = self.get_container(name)
        host_config: dict[str, object] = container.attrs["HostConfig"]
        return {
            "cpu_quota": int(host_config.get("CpuQuota", 0)),
            "mem_limit": int(host_config.get("Memory", 0)),
        }

    def restore_container_resources(
        self,
        name: str,
        cpu_quota: int,
        mem_limit: int,
    ) -> None:
        """Restore a container's CPU and memory limits.

        Args:
            name: The container name or ID.
            cpu_quota: CPU quota in microseconds per cpu_period.
            mem_limit: Memory limit in bytes.

        """
        if mem_limit == 0:
            self.remove_container_resource_limits(name)
            if cpu_quota != 0:
                self.update_container_resources(name, cpu_quota=cpu_quota)
            return

        self.update_container_resources(
            name,
            cpu_quota=cpu_quota,
            mem_limit=mem_limit,
        )

    def remove_container_resource_limits(self, name: str) -> None:
        """Remove CPU and memory limits from a compose-managed container.

        Args:
            name: The compose service name or container name.

        """
        container = self.get_container(name)
        labels = container.labels or {}
        service = labels.get("com.docker.compose.service")
        project_name = labels.get("com.docker.compose.project")
        working_dir = labels.get("com.docker.compose.project.working_dir")
        config_files = labels.get("com.docker.compose.project.config_files")

        if service and project_name and working_dir and config_files:
            command = ["docker", "compose", "--project-name", project_name]
            for config_file in config_files.split(","):
                command.extend(["-f", config_file])
            command.extend(["up", "-d", "--force-recreate", "--no-deps", service])
            subprocess.run(  # noqa: S603
                command,
                check=True,
                cwd=working_dir,
                capture_output=True,
                text=True,
            )
            logger.info("container_resource_limits_removed", container=name)
            return

        container.update(cpu_quota=0, mem_limit=0, memswap_limit=-1)
        logger.info("container_resource_limits_removed_best_effort", container=name)

    def restart_container(self, name: str) -> None:
        """Restart a container.

        Args:
            name: The container name or ID.

        """
        container = self.get_container(name)
        container.restart()
        logger.info("container_restarted", container=name)
