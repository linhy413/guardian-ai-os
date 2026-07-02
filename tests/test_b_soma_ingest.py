from __future__ import annotations

import unittest
from typing import Any

from guardian_ai_os.b_soma_ingest import BSomaGuestReader, summarize_b_soma_report


class FakeAdapter:
    def __init__(self, response: dict[str, Any]):
        self.response = response
        self.paths: list[str] = []

    def guest_file_read_text(self, path: str) -> dict[str, Any]:
        self.paths.append(path)
        return self.response


class BSomaIngestTests(unittest.TestCase):
    def test_summarize_b_soma_report_counts_events(self) -> None:
        report = {
            "schema": "guardian.b_soma.report.v1",
            "agent": {"observed_at": "2026-07-02T00:00:00+00:00"},
            "health": {"status": "warn", "worst_severity": "warn"},
            "system": {
                "hostname": "b",
                "uptime_seconds": 12.0,
                "memory": {"used_ratio": 0.4},
                "disk_root": {"used_ratio": 0.7},
            },
            "events": [
                {"severity": "warn", "code": "desktop_session_not_detected", "message": "No desktop", "source": "b"},
                {"severity": "critical", "code": "disk_pressure_high", "message": "Disk high", "source": "b"},
            ],
        }

        summary = summarize_b_soma_report(report)

        self.assertEqual(summary["status"], "warn")
        self.assertEqual(summary["event_count"], 2)
        self.assertEqual(summary["critical_count"], 1)
        self.assertEqual(summary["warning_count"], 1)

    def test_reader_parses_report(self) -> None:
        adapter = FakeAdapter(
            {
                "ok": True,
                "content": '{"schema":"guardian.b_soma.report.v1","health":{"status":"ok"},"events":[]}',
            }
        )

        result = BSomaGuestReader(adapter).read_report("/report.json")  # type: ignore[arg-type]

        self.assertTrue(result.ok)
        self.assertEqual(result.summary["status"], "ok")
        self.assertEqual(adapter.paths, ["/report.json"])

    def test_reader_reports_invalid_json(self) -> None:
        adapter = FakeAdapter({"ok": True, "content": "not json"})

        result = BSomaGuestReader(adapter).read_report("/bad.json")  # type: ignore[arg-type]

        self.assertFalse(result.ok)
        self.assertEqual(result.summary["status"], "invalid_json")


if __name__ == "__main__":
    unittest.main()

