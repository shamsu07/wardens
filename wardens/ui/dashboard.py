"""Rich live terminal dashboard for the WARDENS game loop."""

import threading
import time
from collections import deque
from datetime import UTC, datetime

from rich.console import Group
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from wardens.bus.messages import AgentMessage, MessageType
from wardens.orchestrator.game_state import GameState

MAX_RECENT_EVENTS: int = 5
REFRESH_PER_SECOND: int = 1


class Dashboard:
    """Live terminal dashboard rendered via rich.live.Live.

    Displays round/escalation, scores, active attacks, recent events, and SLO
    status. Updates at 1 Hz. Accepts event notifications from agents and reads
    GameState directly for score and attack data.
    """

    def __init__(self, state: GameState) -> None:
        """Initialise the dashboard.

        Args:
            state: The live GameState owned by the OrchestratorAgent.

        """
        self._state = state
        self._recent_events: deque[AgentMessage] = deque(maxlen=MAX_RECENT_EVENTS)
        self._attack_started_at: dict[str, float] = {}
        self._slo_breached = False
        self._running = False
        self._refresh_thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._live = Live(
            self._render(),
            refresh_per_second=REFRESH_PER_SECOND,
            auto_refresh=False,
            screen=False,
        )

    def start(self) -> None:
        """Start the live display."""
        self._running = True
        self._live.start()
        self._refresh_thread = threading.Thread(
            target=self._refresh_loop,
            name="wardens-dashboard",
            daemon=True,
        )
        self._refresh_thread.start()

    def stop(self) -> None:
        """Stop the live display."""
        self._running = False
        if self._refresh_thread is not None:
            self._refresh_thread.join(timeout=2.0)
            self._refresh_thread = None
        with self._lock:
            self._live.stop()

    def record_event(self, message: AgentMessage) -> None:
        """Push a new event into the recent-events queue and refresh the display.

        Args:
            message: The event to record.

        """
        with self._lock:
            self._recent_events.append(message)
            if message.type == MessageType.ATTACK_INITIATED and message.correlation_id:
                self._attack_started_at[message.correlation_id] = message.timestamp
            elif message.type == MessageType.ATTACK_COMPLETED and message.correlation_id:
                self._attack_started_at.pop(message.correlation_id, None)

            if message.type == MessageType.SLO_BREACHED:
                self._slo_breached = True
            elif message.type == MessageType.SLO_RECOVERED:
                self._slo_breached = False
            self._live.update(self._render())

    def refresh(self) -> None:
        """Force a display refresh without a new event."""
        with self._lock:
            self._live.update(self._render())

    def _render(self) -> Layout:
        """Build and return the full dashboard layout.

        Returns:
            A rich Layout object ready for rendering.

        """
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body"),
            Layout(name="footer", size=3),
        )
        layout["body"].split_row(
            Layout(name="left"),
            Layout(name="right"),
        )
        layout["header"].update(self._render_header())
        layout["left"].update(self._render_scores_and_attacks())
        layout["right"].update(self._render_recent_events())
        layout["footer"].update(self._render_slo_status())
        return layout

    def _render_header(self) -> Panel:
        """Render the header panel with round and escalation information.

        Returns:
            A rich Panel.

        """
        text = Text()
        text.append("WARDENS ", style="bold red")
        text.append(
            f"Round {self._state.current_round}  |  "
            f"Escalation Level {int(self._state.escalation_level)}  |  "
            f"{datetime.now(tz=UTC).strftime('%H:%M:%S UTC')}",
            style="white",
        )
        return Panel(text, title="[bold]Autonomous Chaos Engineering[/bold]")

    def _render_scores_and_attacks(self) -> Panel:
        """Render the scores panel and active attacks table.

        Returns:
            A rich Panel.

        """
        table = Table(show_header=True, header_style="bold")
        table.add_column("Team", style="bold")
        table.add_column("Score", justify="right")
        table.add_row(
            "[red]Red Team[/red]",
            f"{self._state.total_red_score:.1f}",
        )
        table.add_row(
            "[blue]Blue Team[/blue]",
            f"{self._state.total_blue_score:.1f}",
        )

        attacks_table = Table(show_header=True, header_style="bold dim", title="Active Attacks")
        attacks_table.add_column("Correlation ID")
        attacks_table.add_column("Age (s)", justify="right")

        now = time.time()
        for attack_id in self._state.active_attacks:
            started_at = self._attack_started_at.get(attack_id, now)
            age_seconds = max(0.0, now - started_at)
            attacks_table.add_row(attack_id[:16] + "...", f"{age_seconds:.0f}")

        return Panel(
            Group(table, attacks_table),
            title="[bold]Scores & Attacks[/bold]",
        )

    def _render_recent_events(self) -> Panel:
        """Render the last 5 events from the event bus.

        Returns:
            A rich Panel.

        """
        table = Table(show_header=True, header_style="bold dim")
        table.add_column("Time", style="dim")
        table.add_column("Sender")
        table.add_column("Type")

        for event in reversed(list(self._recent_events)):
            ts = datetime.fromtimestamp(event.timestamp, tz=UTC).strftime("%H:%M:%S")
            table.add_row(ts, event.sender, event.type.value)

        return Panel(table, title="[bold]Recent Events[/bold]")

    def _render_slo_status(self) -> Panel:
        """Render the SLO status footer.

        Returns:
            A rich Panel with a green (healthy) or red (breached) indicator.

        """
        if self._slo_breached:
            text = Text("SLO: BREACHED", style="bold red")
        else:
            text = Text("SLO: HEALTHY", style="bold green")
        return Panel(text, title="[bold]SLO Status[/bold]")

    def _refresh_loop(self) -> None:
        """Keep the dashboard fresh even when the bus is quiet."""
        while self._running:
            self.refresh()
            time.sleep(1 / REFRESH_PER_SECOND)
