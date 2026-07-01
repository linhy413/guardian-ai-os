from __future__ import annotations

from pathlib import Path
from typing import Any

from .adapters import SimulatedBAdapter
from .models import ActionType, RecoveryResult, SensorEvent, Severity, utc_now
from .observer import AObserver
from .planner import LocalRuleBrain
from .policy import PolicyGuard
from .sensors import BSoma
from .storage import GuardianPaths, SnapshotManager, StateStore, append_jsonl


class GuardianController:
    def __init__(self, root: Path):
        self.paths = GuardianPaths(root)
        self.paths.ensure()
        self.store = StateStore(self.paths)
        self.snapshots = SnapshotManager(self.paths, self.store)
        self.adapter = SimulatedBAdapter(self.paths.guardian)
        self.soma = BSoma()
        self.observer = AObserver(self.store)
        self.brain = LocalRuleBrain(self.store)
        self.policy = PolicyGuard(self.paths)

    def init_world(self, world_id: str = "default") -> dict[str, Any]:
        world = self.paths.world(world_id)
        self.adapter.initialize(world)
        self.store.upsert_world(world_id)
        event = {
            "type": "world_initialized",
            "world_id": world_id,
            "observed_at": utc_now(),
            "live_path": str(world.live_path),
        }
        append_jsonl(self.paths.events, event)
        return event

    def status(self, world_id: str = "default") -> dict[str, Any]:
        world = self.paths.world(world_id)
        perception = self.soma.scan(world)
        observer = self.observer.inspect(world)
        return {
            "world_id": world_id,
            "perception": perception.to_dict(),
            "observer": observer.to_dict(),
            "snapshots": [item.to_dict() for item in self.store.snapshots_for_world(world_id)],
        }

    def create_snapshot(self, world_id: str = "default", reason: str = "manual") -> dict[str, Any]:
        world = self.paths.world(world_id)
        snapshot = self.snapshots.create(world, reason)
        event = {
            "type": "snapshot_created",
            "world_id": world_id,
            "snapshot": snapshot.to_dict(),
            "observed_at": utc_now(),
        }
        append_jsonl(self.paths.events, event)
        return event

    def break_world(self, world_id: str = "default", mode: str = "health") -> dict[str, Any]:
        world = self.paths.world(world_id)
        result = self.adapter.break_world(world, mode)
        event = {
            "type": "world_broken",
            "world_id": world_id,
            "result": result,
            "observed_at": utc_now(),
        }
        append_jsonl(self.paths.events, event)
        return event

    def recover(self, world_id: str = "default") -> RecoveryResult:
        world = self.paths.world(world_id)
        before = self.soma.scan(world)
        observer = self.observer.inspect(world)
        proposal = self.brain.propose_recovery(before, observer)
        approved, note = self.policy.approve(world, proposal)
        notes = [note]
        executed = False

        if approved:
            if proposal.action_type == ActionType.RESTORE_SNAPSHOT:
                snapshot = self.store.latest_snapshot(world_id)
                if snapshot is None:
                    notes.append("No snapshot was available at execution time.")
                else:
                    self.snapshots.restore(world, snapshot)
                    executed = True
                    notes.append(f"Restored snapshot {snapshot.snapshot_id}.")
            elif proposal.action_type == ActionType.CREATE_SNAPSHOT:
                reason = proposal.params.get("reason", "automatic")
                snapshot = self.snapshots.create(world, reason)
                executed = True
                notes.append(f"Created snapshot {snapshot.snapshot_id}.")
            elif proposal.action_type == ActionType.REPAIR_SIMULATED_WORLD:
                self.adapter.repair_minimal(world)
                executed = True
                notes.append("Applied minimal simulated repair.")
            elif proposal.action_type == ActionType.NO_OP:
                notes.append("No system action was needed.")

        after = self.soma.scan(world)
        result = RecoveryResult(
            world_id=world_id,
            before=before.to_dict(),
            observer=observer.to_dict(),
            proposal=proposal.to_dict(),
            approved=approved,
            executed=executed,
            after=after.to_dict(),
            notes=notes,
        )
        append_jsonl(
            self.paths.events,
            {
                "type": "recovery_attempt",
                "world_id": world_id,
                "observed_at": utc_now(),
                "result": result.to_dict(),
            },
        )
        return result

    def demo(self, world_id: str = "default", break_mode: str = "health") -> dict[str, Any]:
        initialized = self.init_world(world_id)
        baseline = self.create_snapshot(world_id, "demo baseline")
        broken = self.break_world(world_id, break_mode)
        recovery = self.recover(world_id)
        final_status = self.status(world_id)
        return {
            "initialized": initialized,
            "baseline": baseline,
            "broken": broken,
            "recovery": recovery.to_dict(),
            "final_status": final_status,
        }

