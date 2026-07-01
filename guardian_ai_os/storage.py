from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from .models import SnapshotInfo, WorldRef, utc_now


class GuardianPaths:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.guardian = self.root / ".guardian"
        self.worlds = self.guardian / "worlds"
        self.snapshots = self.guardian / "snapshots"
        self.events = self.guardian / "events.jsonl"
        self.state_file = self.guardian / "guardian_state.json"

    def ensure(self) -> None:
        self.guardian.mkdir(parents=True, exist_ok=True)
        self.worlds.mkdir(parents=True, exist_ok=True)
        self.snapshots.mkdir(parents=True, exist_ok=True)

    def world(self, world_id: str) -> WorldRef:
        return WorldRef(world_id=world_id, live_path=self.worlds / world_id / "live")


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    temp.replace(path)


def append_jsonl(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(data, sort_keys=True))
        file.write("\n")


def ensure_inside(base: Path, target: Path) -> Path:
    base_resolved = base.resolve()
    target_resolved = target.resolve()
    if base_resolved == target_resolved:
        return target_resolved
    if base_resolved not in target_resolved.parents:
        raise ValueError(f"Refusing to operate outside {base_resolved}: {target_resolved}")
    return target_resolved


def directory_size(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            total += child.stat().st_size
    return total


class StateStore:
    def __init__(self, paths: GuardianPaths):
        self.paths = paths

    def load(self) -> dict[str, Any]:
        return read_json(
            self.paths.state_file,
            default={"worlds": {}, "snapshots": {}, "created_at": utc_now()},
        )

    def save(self, state: dict[str, Any]) -> None:
        write_json(self.paths.state_file, state)

    def upsert_world(self, world_id: str) -> None:
        state = self.load()
        worlds = state.setdefault("worlds", {})
        worlds.setdefault(world_id, {"created_at": utc_now()})
        state["current_world"] = world_id
        self.save(state)

    def add_snapshot(self, snapshot: SnapshotInfo) -> None:
        state = self.load()
        snapshots = state.setdefault("snapshots", {})
        snapshots[snapshot.snapshot_id] = snapshot.to_dict()
        self.save(state)

    def snapshots_for_world(self, world_id: str) -> list[SnapshotInfo]:
        state = self.load()
        snapshots = []
        for raw in state.get("snapshots", {}).values():
            if raw.get("world_id") == world_id:
                snapshots.append(SnapshotInfo.from_dict(raw))
        snapshots.sort(key=lambda item: item.created_at)
        return snapshots

    def latest_snapshot(self, world_id: str) -> SnapshotInfo | None:
        snapshots = self.snapshots_for_world(world_id)
        return snapshots[-1] if snapshots else None


class SnapshotManager:
    def __init__(self, paths: GuardianPaths, store: StateStore):
        self.paths = paths
        self.store = store

    def create(self, world: WorldRef, reason: str) -> SnapshotInfo:
        if not world.live_path.exists():
            raise FileNotFoundError(f"World {world.world_id} has no live filesystem")
        snapshot_id = utc_now().replace(":", "").replace("+", "Z") + "-" + uuid.uuid4().hex[:8]
        snapshot_path = self.paths.snapshots / world.world_id / snapshot_id
        ensure_inside(self.paths.guardian, snapshot_path)
        shutil.copytree(world.live_path, snapshot_path)
        snapshot = SnapshotInfo(
            snapshot_id=snapshot_id,
            world_id=world.world_id,
            path=snapshot_path,
            created_at=utc_now(),
            reason=reason,
        )
        self.store.add_snapshot(snapshot)
        return snapshot

    def restore(self, world: WorldRef, snapshot: SnapshotInfo) -> None:
        ensure_inside(self.paths.guardian, world.live_path)
        ensure_inside(self.paths.guardian, snapshot.path)
        if not snapshot.path.exists():
            raise FileNotFoundError(f"Snapshot not found: {snapshot.snapshot_id}")
        if world.live_path.exists():
            shutil.rmtree(world.live_path)
        shutil.copytree(snapshot.path, world.live_path)

