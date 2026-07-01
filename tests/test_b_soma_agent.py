from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from guardian_ai_os.b_soma_agent import AgentConfig, collect_report, main, run_once


def fake_run_command(command: list[str], timeout: int = 5) -> dict[str, object]:
    if command[:2] == ["systemctl", "is-active"]:
        service = command[2]
        state = "active" if service in {"qemu-guest-agent", "ssh"} else "inactive"
        return {
            "command": command,
            "returncode": 0 if state == "active" else 3,
            "stdout": state + "\n",
            "stderr": "",
        }
    if command and command[0] == "ps":
        return {
            "command": command,
            "returncode": 0,
            "stdout": "PID PPID STAT COMMAND %CPU %MEM\n1 0 Ss systemd 0.0 0.1\n",
            "stderr": "",
        }
    if command and command[0] == "journalctl":
        return {
            "command": command,
            "returncode": 0,
            "stdout": "2026-07-01T00:00:00Z test-host kernel: warning sample\n",
            "stderr": "",
        }
    return {
        "command": command,
        "returncode": 0,
        "stdout": "",
        "stderr": "",
    }


class BSomaAgentTests(unittest.TestCase):
    @patch("guardian_ai_os.b_soma_agent.run_command", side_effect=fake_run_command)
    def test_collect_report_has_v1_schema_and_events(self, _mock: object) -> None:
        config = AgentConfig(services=["qemu-guest-agent", "ssh", "gdm3"])

        report = collect_report(config)

        self.assertEqual(report["schema"], "guardian.b_soma.report.v1")
        self.assertEqual(report["services"]["qemu-guest-agent"]["state"], "active")
        self.assertEqual(report["services"]["gdm3"]["state"], "inactive")
        event_codes = {event["code"] for event in report["events"]}
        self.assertIn("service_not_active", event_codes)

    @patch("guardian_ai_os.b_soma_agent.run_command", side_effect=fake_run_command)
    def test_run_once_writes_report_and_heartbeat(self, _mock: object) -> None:
        with tempfile.TemporaryDirectory() as temp:
            config = AgentConfig(output_dir=Path(temp), services=["qemu-guest-agent"])

            result = run_once(config)

            report_path = Path(result["paths"]["report"])
            heartbeat_path = Path(result["paths"]["heartbeat"])
            self.assertTrue(report_path.exists())
            self.assertTrue(heartbeat_path.exists())
            heartbeat = json.loads(heartbeat_path.read_text(encoding="utf-8"))
            self.assertEqual(heartbeat["schema"], "guardian.b_soma.heartbeat.v1")

    @patch("guardian_ai_os.b_soma_agent.run_command", side_effect=fake_run_command)
    def test_cli_once_exits_zero(self, _mock: object) -> None:
        with tempfile.TemporaryDirectory() as temp:
            with redirect_stdout(StringIO()):
                code = main(["--output-dir", temp, "--service", "qemu-guest-agent", "--once"])

            self.assertEqual(code, 0)
            self.assertTrue((Path(temp) / "report.json").exists())


if __name__ == "__main__":
    unittest.main()
