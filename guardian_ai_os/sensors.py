from __future__ import annotations

from pathlib import Path
from typing import Any

from .models import PerceptionReport, SensorEvent, Severity, WorldRef, utc_now
from .storage import directory_size, read_json, write_json


CRITICAL_FILES = [
    "system/health.json",
    "system/ui.json",
    "home/user/workspace/task.json",
]


class BSoma:
    """Internal perception layer for B.

    In v0 this scanner runs from A against a simulated filesystem. The contract is
    intentionally shaped like a real in-guest agent: it emits semantic events,
    writes a heartbeat, and returns a compact state report.
    """

    def scan(self, world: WorldRef) -> PerceptionReport:
        events: list[SensorEvent] = []
        summary: dict[str, Any] = {
            "filesystem_present": world.live_path.exists(),
            "critical_files": {},
            "service_state": {},
            "ui_state": {},
            "disk_bytes": directory_size(world.live_path),
        }

        if not world.live_path.exists():
            events.append(
                SensorEvent(
                    source="b_soma.filesystem",
                    severity=Severity.CRITICAL,
                    code="b_live_missing",
                    message="B live filesystem is missing.",
                )
            )
            return PerceptionReport(world.world_id, utc_now(), events, summary)

        for relative in CRITICAL_FILES:
            exists = (world.live_path / relative).exists()
            summary["critical_files"][relative] = exists
            if not exists:
                events.append(
                    SensorEvent(
                        source="b_soma.filesystem",
                        severity=Severity.CRITICAL,
                        code="critical_file_missing",
                        message=f"Critical B file is missing: {relative}",
                        data={"path": relative},
                    )
                )

        health_path = world.live_path / "system" / "health.json"
        health = read_json(health_path, default=None)
        if isinstance(health, dict):
            summary["health_status"] = health.get("status", "unknown")
            services = health.get("services", {})
            summary["service_state"] = services
            if health.get("status") != "ok":
                events.append(
                    SensorEvent(
                        source="b_soma.health",
                        severity=Severity.CRITICAL,
                        code="health_not_ok",
                        message="B reports degraded health.",
                        data={"health": health},
                    )
                )
            for service, status in services.items():
                if status != "running":
                    events.append(
                        SensorEvent(
                            source="b_soma.service",
                            severity=Severity.CRITICAL,
                            code="service_not_running",
                            message=f"Service {service} is {status}.",
                            data={"service": service, "status": status},
                        )
                    )

        ui_path = world.live_path / "system" / "ui.json"
        ui = read_json(ui_path, default=None)
        if isinstance(ui, dict):
            summary["ui_state"] = ui
            if ui.get("blocked") is True:
                events.append(
                    SensorEvent(
                        source="b_soma.ui",
                        severity=Severity.CRITICAL,
                        code="ui_blocked",
                        message="B UI is blocked and primary actions may be unreachable.",
                        data={"ui": ui},
                    )
                )
            layout_score = float(ui.get("layout_score", 1.0))
            if layout_score < 0.55:
                events.append(
                    SensorEvent(
                        source="b_soma.ui",
                        severity=Severity.WARN,
                        code="layout_quality_low",
                        message="B UI layout quality is below the acceptable threshold.",
                        data={"layout_score": layout_score},
                    )
                )

        if not events:
            events.append(
                SensorEvent(
                    source="b_soma",
                    severity=Severity.INFO,
                    code="b_self_report_ok",
                    message="B internal perception reports no active problem.",
                )
            )

        self._write_heartbeat(world, events)
        return PerceptionReport(world.world_id, utc_now(), events, summary)

    def _write_heartbeat(self, world: WorldRef, events: list[SensorEvent]) -> None:
        system_dir = world.live_path / "system"
        if not system_dir.exists():
            return
        severity_rank = {
            Severity.INFO: 0,
            Severity.WARN: 1,
            Severity.CRITICAL: 2,
        }
        worst = max(events, key=lambda event: severity_rank[event.severity]).severity.value
        write_json(
            system_dir / "b_soma_heartbeat.json",
            {
                "world_id": world.world_id,
                "updated_at": utc_now(),
                "worst_event": worst,
                "event_count": len(events),
            },
        )
