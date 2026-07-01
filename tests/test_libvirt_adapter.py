from __future__ import annotations

import unittest
from typing import Any, Sequence

from guardian_ai_os.adapters import LibvirtBAdapter


class LibvirtAdapterTests(unittest.TestCase):
    def make_adapter(self) -> tuple[LibvirtBAdapter, list[list[str]]]:
        calls: list[list[str]] = []

        def runner(command: Sequence[str], timeout: int) -> dict[str, Any]:
            calls.append(list(command))
            return {
                "command": list(command),
                "returncode": 0,
                "stdout": "ok\n",
                "stderr": "",
                "timeout": timeout,
            }

        adapter = LibvirtBAdapter(
            "b-ubuntu-desktop",
            uri="qemu:///system",
            virsh_path="virsh",
            runner=runner,
        )
        return adapter, calls

    def test_start_uses_virsh_domain(self) -> None:
        adapter, calls = self.make_adapter()

        result = adapter.start()

        self.assertEqual(result["returncode"], 0)
        self.assertEqual(calls[0], ["virsh", "-c", "qemu:///system", "start", "b-ubuntu-desktop"])

    def test_snapshot_uses_atomic_snapshot_create_as(self) -> None:
        adapter, calls = self.make_adapter()

        result = adapter.create_snapshot("baseline", "known good")

        self.assertEqual(result["snapshot_name"], "baseline")
        self.assertEqual(
            calls[0],
            [
                "virsh",
                "-c",
                "qemu:///system",
                "snapshot-create-as",
                "b-ubuntu-desktop",
                "baseline",
                "known good",
                "--atomic",
            ],
        )

    def test_restore_snapshot_can_keep_vm_stopped(self) -> None:
        adapter, calls = self.make_adapter()

        adapter.restore_snapshot("baseline", running=False)

        self.assertEqual(
            calls[0],
            ["virsh", "-c", "qemu:///system", "snapshot-revert", "b-ubuntu-desktop", "baseline"],
        )

    def test_guest_ping_uses_qemu_agent_command(self) -> None:
        adapter, calls = self.make_adapter()

        adapter.guest_ping()

        self.assertEqual(
            calls[0],
            [
                "virsh",
                "-c",
                "qemu:///system",
                "qemu-agent-command",
                "b-ubuntu-desktop",
                '{"execute":"guest-ping"}',
            ],
        )


if __name__ == "__main__":
    unittest.main()

