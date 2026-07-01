from __future__ import annotations

from .models import ActionProposal, ActionType, WorldRef
from .storage import GuardianPaths, ensure_inside


class PolicyGuard:
    """Deterministic gate between model-like proposals and system execution."""

    AUTO_APPROVED = {
        ActionType.NO_OP,
        ActionType.CREATE_SNAPSHOT,
        ActionType.RESTORE_SNAPSHOT,
        ActionType.REPAIR_SIMULATED_WORLD,
    }

    def __init__(self, paths: GuardianPaths):
        self.paths = paths

    def approve(self, world: WorldRef, proposal: ActionProposal) -> tuple[bool, str]:
        if proposal.action_type not in self.AUTO_APPROVED:
            return False, "Action type is not approved by v0 policy."

        ensure_inside(self.paths.guardian, world.live_path)

        snapshot_path = proposal.params.get("snapshot_path")
        if snapshot_path:
            ensure_inside(self.paths.guardian, self.paths.root / snapshot_path)

        if proposal.risk not in {"none", "low", "medium", "high"}:
            return False, "Unknown risk level."

        return True, "Approved by v0 policy."

