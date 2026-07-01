from __future__ import annotations

import unittest
from typing import Any, Sequence

from guardian_ai_os.adapters import LibvirtBAdapter
from guardian_ai_os.vm_guardian import VmGuardianController


class FakeVirsh:
    def __init__(
        self,
        *,
        domstate: str = "running\n",
        snapshots: str = "baseline\n",
        guest_ping_returncode: int = 0,
    ):
        self.domstate = domstate
        self.snapshots = snapshots
        self.guest_ping_returncode = guest_ping_returncode
        self.calls: list[list[str]] = []

    def __call__(self, command: Sequence[str], timeout: int) -> dict[str, Any]:
        self.calls.append(list(command))
        args = list(command)
        if "domstate" in args:
            return self.result(stdout=self.domstate)
        if "dominfo" in args:
            return self.result(stdout="Name: b-ubuntu-desktop\n")
        if "snapshot-list" in args:
            return self.result(stdout=self.snapshots)
        if "qemu-agent-command" in args:
            return self.result(returncode=self.guest_ping_returncode, stderr="guest agent unavailable")
        if "start" in args:
            return self.result(stdout="Domain started\n")
        if "snapshot-create-as" in args:
            return self.result(stdout="Snapshot created\n")
        if "snapshot-revert" in args:
            return self.result(stdout="Snapshot reverted\n")
        return self.result()

    def result(self, *, stdout: str = "", stderr: str = "", returncode: int = 0) -> dict[str, Any]:
        return {
            "returncode": returncode,
            "stdout": stdout,
            "stderr": stderr,
        }


def make_guardian(fake: FakeVirsh) -> VmGuardianController:
    adapter = LibvirtBAdapter("b-ubuntu-desktop", runner=fake)
    return VmGuardianController(adapter)


class VmGuardianTests(unittest.TestCase):
    def test_shut_off_vm_proposes_start(self) -> None:
        fake = FakeVirsh(domstate="shut off\n", snapshots="baseline\n")
        guardian = make_guardian(fake)

        result = guardian.recover()

        self.assertEqual(result["proposal"]["action_type"], "start_vm")
        self.assertFalse(result["executed"])
        self.assertIn("Dry run only", result["notes"][-1])

    def test_execute_start_runs_virsh_start(self) -> None:
        fake = FakeVirsh(domstate="shut off\n", snapshots="baseline\n")
        guardian = make_guardian(fake)

        result = guardian.recover(execute=True)

        self.assertTrue(result["executed"])
        self.assertIn(["virsh", "start", "b-ubuntu-desktop"], fake.calls)

    def test_healthy_vm_without_snapshot_proposes_baseline_snapshot(self) -> None:
        fake = FakeVirsh(domstate="running\n", snapshots="", guest_ping_returncode=0)
        guardian = make_guardian(fake)

        result = guardian.recover()

        self.assertEqual(result["proposal"]["action_type"], "create_vm_snapshot")
        self.assertEqual(result["proposal"]["params"]["snapshot_name"], "baseline")

    def test_guest_agent_failure_with_snapshot_proposes_restore(self) -> None:
        fake = FakeVirsh(domstate="running\n", snapshots="baseline\n", guest_ping_returncode=1)
        guardian = make_guardian(fake)

        result = guardian.recover()

        self.assertEqual(result["proposal"]["action_type"], "restore_vm_snapshot")
        self.assertEqual(result["proposal"]["params"]["snapshot_name"], "baseline")

    def test_execute_restore_runs_snapshot_revert(self) -> None:
        fake = FakeVirsh(domstate="running\n", snapshots="baseline\n", guest_ping_returncode=1)
        guardian = make_guardian(fake)

        result = guardian.recover(execute=True)

        self.assertTrue(result["executed"])
        self.assertIn(["virsh", "snapshot-revert", "b-ubuntu-desktop", "baseline", "--running"], fake.calls)


if __name__ == "__main__":
    unittest.main()

