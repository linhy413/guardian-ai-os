from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .adapters import LibvirtBAdapter
from .models import ActionProposal, ActionType, ObserverReport, SensorEvent, Severity, utc_now


def command_ok(result: dict[str, Any]) -> bool:
    return int(result.get("returncode", 1)) == 0


def normalize_domstate(raw: str) -> str:
    return raw.strip().lower()


@dataclass
class VmHealth:
    observer: ObserverReport
    proposal: ActionProposal

    def to_dict(self) -> dict[str, Any]:
        return {
            "observer": self.observer.to_dict(),
            "proposal": self.proposal.to_dict(),
        }


class VmAObserver:
    """A-owned external observer for a real libvirt B VM."""

    def __init__(self, adapter: LibvirtBAdapter, *, require_guest_agent: bool = True):
        self.adapter = adapter
        self.require_guest_agent = require_guest_agent

    def inspect(self) -> ObserverReport:
        events: list[SensorEvent] = []
        status = self.adapter.status()
        domstate_result = status["domstate"]
        snapshots_result = status["snapshots"]
        snapshot_names = snapshots_result.get("snapshot_names", [])
        domstate = normalize_domstate(domstate_result.get("stdout", ""))
        guest_ping: dict[str, Any] | None = None

        summary: dict[str, Any] = {
            "vm_name": self.adapter.vm_name,
            "domstate": domstate,
            "domstate_returncode": domstate_result.get("returncode"),
            "snapshot_count": len(snapshot_names),
            "snapshot_names": snapshot_names,
            "guest_agent_required": self.require_guest_agent,
        }

        if not command_ok(domstate_result):
            events.append(
                SensorEvent(
                    source="a_observer.libvirt",
                    severity=Severity.CRITICAL,
                    code="domstate_failed",
                    message="A could not read the B VM state through libvirt.",
                    data={"stderr": domstate_result.get("stderr", "")},
                )
            )
        elif domstate == "running":
            events.append(
                SensorEvent(
                    source="a_observer.vm",
                    severity=Severity.INFO,
                    code="vm_running",
                    message="B VM is running.",
                )
            )
            guest_ping = self.adapter.guest_ping()
            summary["guest_agent_returncode"] = guest_ping.get("returncode")
            summary["guest_agent_reachable"] = command_ok(guest_ping)
            if not command_ok(guest_ping):
                severity = Severity.CRITICAL if self.require_guest_agent else Severity.WARN
                events.append(
                    SensorEvent(
                        source="a_observer.qemu_guest_agent",
                        severity=severity,
                        code="guest_agent_unreachable",
                        message="A cannot reach qemu-guest-agent inside B.",
                        data={"stderr": guest_ping.get("stderr", "")},
                    )
                )
        elif domstate in {"shut off", "shutoff"}:
            events.append(
                SensorEvent(
                    source="a_observer.vm",
                    severity=Severity.WARN,
                    code="vm_shut_off",
                    message="B VM is shut off.",
                )
            )
            summary["guest_agent_reachable"] = False
        elif domstate:
            events.append(
                SensorEvent(
                    source="a_observer.vm",
                    severity=Severity.CRITICAL,
                    code="vm_not_running",
                    message=f"B VM is not in a usable running state: {domstate}.",
                )
            )
            summary["guest_agent_reachable"] = False

        if not snapshot_names:
            events.append(
                SensorEvent(
                    source="a_observer.snapshot",
                    severity=Severity.WARN,
                    code="vm_no_snapshot",
                    message="B VM has no libvirt recovery snapshot.",
                )
            )

        has_critical = any(event.severity == Severity.CRITICAL for event in events)
        healthy = domstate == "running" and not has_critical
        return ObserverReport(
            world_id=self.adapter.vm_name,
            observed_at=utc_now(),
            healthy=healthy,
            summary=summary,
            events=events,
        )


class VmRecoveryBrain:
    """Rule-based placeholder for the future LLM VM recovery planner."""

    def propose(self, observer: ObserverReport, *, snapshot_override: str | None = None) -> ActionProposal:
        summary = observer.summary
        domstate = summary.get("domstate", "")
        snapshots = summary.get("snapshot_names", [])
        latest_snapshot = snapshot_override or (snapshots[-1] if snapshots else None)
        event_codes = {event.code for event in observer.events}

        if "domstate_failed" in event_codes:
            return ActionProposal(
                action_type=ActionType.NO_OP,
                reason="Cannot recover automatically because libvirt state could not be read.",
                risk="none",
            )

        if domstate in {"shut off", "shutoff"}:
            return ActionProposal(
                action_type=ActionType.START_VM,
                reason="B VM is powered off; start it before deeper diagnosis.",
                risk="low",
            )

        if "guest_agent_unreachable" in event_codes and latest_snapshot:
            return ActionProposal(
                action_type=ActionType.RESTORE_VM_SNAPSHOT,
                reason="B is running but qemu-guest-agent is unreachable; restore the latest known snapshot.",
                risk="medium",
                params={"snapshot_name": latest_snapshot},
            )

        if "vm_not_running" in event_codes and latest_snapshot:
            return ActionProposal(
                action_type=ActionType.RESTORE_VM_SNAPSHOT,
                reason="B VM is not in a usable running state; restore a known snapshot.",
                risk="medium",
                params={"snapshot_name": latest_snapshot},
            )

        if domstate == "running" and not snapshots and observer.healthy:
            return ActionProposal(
                action_type=ActionType.CREATE_VM_SNAPSHOT,
                reason="B VM is healthy but has no recovery snapshot; create a baseline snapshot.",
                risk="low",
                params={"snapshot_name": "baseline", "description": "guardian healthy baseline"},
            )

        return ActionProposal(
            action_type=ActionType.NO_OP,
            reason="B VM appears healthy enough for v1 and no recovery action is needed.",
            risk="none",
        )


class VmPolicyGuard:
    """Conservative deterministic gate for real VM actions."""

    APPROVED = {
        ActionType.NO_OP,
        ActionType.START_VM,
        ActionType.CREATE_VM_SNAPSHOT,
        ActionType.RESTORE_VM_SNAPSHOT,
    }

    def approve(self, proposal: ActionProposal) -> tuple[bool, str]:
        if proposal.action_type not in self.APPROVED:
            return False, "VM policy does not approve this action type."
        if proposal.action_type == ActionType.RESTORE_VM_SNAPSHOT and not proposal.params.get("snapshot_name"):
            return False, "Refusing to restore a VM without an explicit snapshot name."
        if proposal.risk == "high":
            return False, "High-risk VM actions require a future explicit confirmation flow."
        return True, "Approved by v1 VM policy."


class VmGuardianController:
    def __init__(self, adapter: LibvirtBAdapter, *, require_guest_agent: bool = True):
        self.adapter = adapter
        self.observer = VmAObserver(adapter, require_guest_agent=require_guest_agent)
        self.brain = VmRecoveryBrain()
        self.policy = VmPolicyGuard()

    def health(self, *, snapshot_override: str | None = None) -> VmHealth:
        observer = self.observer.inspect()
        proposal = self.brain.propose(observer, snapshot_override=snapshot_override)
        return VmHealth(observer=observer, proposal=proposal)

    def recover(self, *, execute: bool = False, snapshot_override: str | None = None) -> dict[str, Any]:
        health = self.health(snapshot_override=snapshot_override)
        proposal = health.proposal
        approved, note = self.policy.approve(proposal)
        command_result: dict[str, Any] | None = None
        executed = False
        notes = [note]

        if execute and approved:
            if proposal.action_type == ActionType.START_VM:
                command_result = self.adapter.start()
                executed = command_ok(command_result)
            elif proposal.action_type == ActionType.CREATE_VM_SNAPSHOT:
                command_result = self.adapter.create_snapshot(
                    proposal.params.get("snapshot_name"),
                    proposal.params.get("description", "guardian snapshot"),
                )
                executed = command_ok(command_result)
            elif proposal.action_type == ActionType.RESTORE_VM_SNAPSHOT:
                command_result = self.adapter.restore_snapshot(proposal.params["snapshot_name"])
                executed = command_ok(command_result)
            elif proposal.action_type == ActionType.NO_OP:
                notes.append("No VM action was needed.")
        elif not execute:
            notes.append("Dry run only. Re-run with --execute to perform the proposed VM action.")

        after = self.health(snapshot_override=snapshot_override) if executed else None
        return {
            "vm_name": self.adapter.vm_name,
            "before": health.observer.to_dict(),
            "proposal": proposal.to_dict(),
            "approved": approved,
            "execute_requested": execute,
            "executed": executed,
            "command_result": command_result,
            "after": after.to_dict() if after else None,
            "notes": notes,
        }

