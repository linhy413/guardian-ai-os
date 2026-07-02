from __future__ import annotations

import base64
import json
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

    def test_guest_file_read_text_uses_open_read_close(self) -> None:
        calls: list[dict[str, Any]] = []
        content = b'{"schema":"guardian.b_soma.report.v1"}'

        def runner(command: Sequence[str], timeout: int) -> dict[str, Any]:
            payload = json.loads(command[-1])
            calls.append(payload)
            if payload["execute"] == "guest-file-open":
                stdout = json.dumps({"return": 7})
            elif payload["execute"] == "guest-file-read":
                stdout = json.dumps(
                    {
                        "return": {
                            "buf-b64": base64.b64encode(content).decode("ascii"),
                            "count": len(content),
                            "eof": True,
                        }
                    }
                )
            elif payload["execute"] == "guest-file-close":
                stdout = json.dumps({"return": {}})
            else:
                stdout = json.dumps({"error": "unexpected"})
            return {
                "command": list(command),
                "returncode": 0,
                "stdout": stdout,
                "stderr": "",
                "timeout": timeout,
            }

        adapter = LibvirtBAdapter("b-ubuntu-desktop", runner=runner)

        result = adapter.guest_file_read_text("/var/lib/guardian/b-soma/report.json")

        self.assertTrue(result["ok"])
        self.assertEqual(result["content"], content.decode("utf-8"))
        self.assertEqual([call["execute"] for call in calls], ["guest-file-open", "guest-file-read", "guest-file-close"])


if __name__ == "__main__":
    unittest.main()
