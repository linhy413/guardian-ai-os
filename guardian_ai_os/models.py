from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Severity(str, Enum):
    INFO = "info"
    WARN = "warn"
    CRITICAL = "critical"


class ActionType(str, Enum):
    NO_OP = "no_op"
    CREATE_SNAPSHOT = "create_snapshot"
    RESTORE_SNAPSHOT = "restore_snapshot"
    REPAIR_SIMULATED_WORLD = "repair_simulated_world"
    START_VM = "start_vm"
    CREATE_VM_SNAPSHOT = "create_vm_snapshot"
    RESTORE_VM_SNAPSHOT = "restore_vm_snapshot"


@dataclass(frozen=True)
class WorldRef:
    world_id: str
    live_path: Path


@dataclass
class SnapshotInfo:
    snapshot_id: str
    world_id: str
    path: Path
    created_at: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "world_id": self.world_id,
            "path": str(self.path),
            "created_at": self.created_at,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SnapshotInfo":
        return cls(
            snapshot_id=data["snapshot_id"],
            world_id=data["world_id"],
            path=Path(data["path"]),
            created_at=data["created_at"],
            reason=data.get("reason", ""),
        )


@dataclass
class SensorEvent:
    source: str
    severity: Severity
    code: str
    message: str
    observed_at: str = field(default_factory=utc_now)
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "observed_at": self.observed_at,
            "data": self.data,
        }


@dataclass
class PerceptionReport:
    world_id: str
    observed_at: str
    events: list[SensorEvent]
    summary: dict[str, Any]

    @property
    def worst_severity(self) -> Severity:
        if any(event.severity == Severity.CRITICAL for event in self.events):
            return Severity.CRITICAL
        if any(event.severity == Severity.WARN for event in self.events):
            return Severity.WARN
        return Severity.INFO

    def to_dict(self) -> dict[str, Any]:
        return {
            "world_id": self.world_id,
            "observed_at": self.observed_at,
            "worst_severity": self.worst_severity.value,
            "summary": self.summary,
            "events": [event.to_dict() for event in self.events],
        }


@dataclass
class ObserverReport:
    world_id: str
    observed_at: str
    healthy: bool
    summary: dict[str, Any]
    events: list[SensorEvent]

    def to_dict(self) -> dict[str, Any]:
        return {
            "world_id": self.world_id,
            "observed_at": self.observed_at,
            "healthy": self.healthy,
            "summary": self.summary,
            "events": [event.to_dict() for event in self.events],
        }


@dataclass
class ActionProposal:
    action_type: ActionType
    reason: str
    risk: str
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_type": self.action_type.value,
            "reason": self.reason,
            "risk": self.risk,
            "params": self.params,
        }


@dataclass
class RecoveryResult:
    world_id: str
    before: dict[str, Any]
    observer: dict[str, Any]
    proposal: dict[str, Any]
    approved: bool
    executed: bool
    after: dict[str, Any]
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "world_id": self.world_id,
            "before": self.before,
            "observer": self.observer,
            "proposal": self.proposal,
            "approved": self.approved,
            "executed": self.executed,
            "after": self.after,
            "notes": self.notes,
        }
