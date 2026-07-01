from __future__ import annotations

from .models import ActionProposal, ActionType, ObserverReport, PerceptionReport, Severity
from .storage import StateStore


class LocalRuleBrain:
    """Rule-based stand-in for the future cloud/local LLM controller."""

    def __init__(self, store: StateStore):
        self.store = store

    def propose_recovery(self, perception: PerceptionReport, observer: ObserverReport) -> ActionProposal:
        latest = self.store.latest_snapshot(perception.world_id)

        critical = perception.worst_severity == Severity.CRITICAL or not observer.healthy
        if critical and latest:
            return ActionProposal(
                action_type=ActionType.RESTORE_SNAPSHOT,
                reason=(
                    "B-Soma or A-Observer found a critical problem. "
                    "Restore the latest known-good snapshot before further repair."
                ),
                risk="medium",
                params={"snapshot_id": latest.snapshot_id, "snapshot_path": str(latest.path)},
            )

        if critical and latest is None:
            return ActionProposal(
                action_type=ActionType.REPAIR_SIMULATED_WORLD,
                reason="B is unhealthy and no snapshot exists, so apply minimal simulated repair.",
                risk="high",
            )

        if observer.summary.get("snapshot_count", 0) == 0:
            return ActionProposal(
                action_type=ActionType.CREATE_SNAPSHOT,
                reason="B is healthy but has no recovery snapshot. Create a baseline.",
                risk="low",
                params={"reason": "automatic healthy baseline"},
            )

        return ActionProposal(
            action_type=ActionType.NO_OP,
            reason="B appears healthy and has at least one recovery snapshot.",
            risk="none",
        )

