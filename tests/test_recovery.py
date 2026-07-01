from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from guardian_ai_os.controller import GuardianController


class RecoveryTests(unittest.TestCase):
    def make_controller(self) -> tuple[tempfile.TemporaryDirectory[str], GuardianController]:
        temp = tempfile.TemporaryDirectory()
        return temp, GuardianController(Path(temp.name))

    def test_health_break_restores_latest_snapshot(self) -> None:
        temp, controller = self.make_controller()
        with temp:
            controller.init_world()
            controller.create_snapshot(reason="baseline")
            controller.break_world(mode="health")
            before = controller.status()
            self.assertEqual(before["perception"]["worst_severity"], "critical")

            result = controller.recover()

            self.assertTrue(result.approved)
            self.assertTrue(result.executed)
            self.assertEqual(result.after["worst_severity"], "info")

    def test_ui_break_restores_latest_snapshot(self) -> None:
        temp, controller = self.make_controller()
        with temp:
            controller.init_world()
            controller.create_snapshot(reason="baseline")
            controller.break_world(mode="ui")

            result = controller.recover()

            self.assertEqual(result.proposal["action_type"], "restore_snapshot")
            self.assertEqual(result.after["worst_severity"], "info")

    def test_no_snapshot_uses_minimal_repair(self) -> None:
        temp, controller = self.make_controller()
        with temp:
            controller.init_world()
            controller.break_world(mode="delete-core")

            result = controller.recover()

            self.assertEqual(result.proposal["action_type"], "repair_simulated_world")
            self.assertTrue(result.executed)
            self.assertEqual(result.after["worst_severity"], "info")


if __name__ == "__main__":
    unittest.main()

