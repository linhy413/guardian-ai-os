from __future__ import annotations

from .models import ObserverReport, SensorEvent, Severity, WorldRef, utc_now
from .storage import StateStore, directory_size, read_json


class AObserver:
    """External observer owned by A.

    It does not trust B self-report as the only source. It checks the simulated
    filesystem, snapshot availability, and B-Soma heartbeat from outside.
    """

    def __init__(self, store: StateStore):
        self.store = store

    def inspect(self, world: WorldRef) -> ObserverReport:
        events: list[SensorEvent] = []
        live_exists = world.live_path.exists()
        snapshot_count = len(self.store.snapshots_for_world(world.world_id))
        heartbeat = read_json(world.live_path / "system" / "b_soma_heartbeat.json", default=None)
        summary = {
            "live_exists": live_exists,
            "disk_bytes": directory_size(world.live_path),
            "snapshot_count": snapshot_count,
            "b_soma_heartbeat_seen": heartbeat is not None,
        }

        if not live_exists:
            events.append(
                SensorEvent(
                    source="a_observer.vm",
                    severity=Severity.CRITICAL,
                    code="world_missing",
                    message="A cannot see the B live filesystem.",
                )
            )

        if snapshot_count == 0:
            events.append(
                SensorEvent(
                    source="a_observer.snapshot",
                    severity=Severity.WARN,
                    code="no_snapshot",
                    message="No recovery snapshot exists for this B world.",
                )
            )

        if live_exists and heartbeat is None:
            events.append(
                SensorEvent(
                    source="a_observer.heartbeat",
                    severity=Severity.WARN,
                    code="b_soma_heartbeat_missing",
                    message="A has not seen a B-Soma heartbeat yet.",
                )
            )

        healthy = live_exists and not any(event.severity == Severity.CRITICAL for event in events)
        if not events:
            events.append(
                SensorEvent(
                    source="a_observer",
                    severity=Severity.INFO,
                    code="a_external_observation_ok",
                    message="A external observation reports no blocking problem.",
                )
            )
        return ObserverReport(world.world_id, utc_now(), healthy, summary, events)

