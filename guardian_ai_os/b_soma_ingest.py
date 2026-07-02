from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .adapters import LibvirtBAdapter

DEFAULT_B_SOMA_REPORT_PATH = "/var/lib/guardian/b-soma/report.json"
DEFAULT_B_SOMA_HEARTBEAT_PATH = "/var/lib/guardian/b-soma/heartbeat.json"


@dataclass
class BSomaReadResult:
    ok: bool
    path: str
    report: dict[str, Any] | None
    summary: dict[str, Any]
    raw: dict[str, Any]
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "path": self.path,
            "summary": self.summary,
            "report": self.report,
            "error": self.error,
            "raw": self.raw,
        }


class BSomaGuestReader:
    """A-side reader for the in-guest B-Soma report."""

    def __init__(self, adapter: LibvirtBAdapter):
        self.adapter = adapter

    def read_report(self, path: str = DEFAULT_B_SOMA_REPORT_PATH) -> BSomaReadResult:
        raw = self.adapter.guest_file_read_text(path)
        if not raw.get("ok"):
            return BSomaReadResult(
                ok=False,
                path=path,
                report=None,
                summary={"status": "unavailable"},
                raw=raw,
                error=str(raw.get("error") or "Could not read B-Soma report"),
            )

        content = raw.get("content", "")
        try:
            report = json.loads(content)
        except json.JSONDecodeError as exc:
            return BSomaReadResult(
                ok=False,
                path=path,
                report=None,
                summary={"status": "invalid_json"},
                raw=raw,
                error=f"B-Soma report is not valid JSON: {exc}",
            )

        return BSomaReadResult(
            ok=True,
            path=path,
            report=report,
            summary=summarize_b_soma_report(report),
            raw=raw,
        )


def summarize_b_soma_report(report: dict[str, Any]) -> dict[str, Any]:
    health = report.get("health", {})
    system = report.get("system", {})
    events = report.get("events", [])
    critical_events = [event for event in events if event.get("severity") == "critical"]
    warning_events = [event for event in events if event.get("severity") == "warn"]
    top_events = [
        {
            "severity": event.get("severity"),
            "code": event.get("code"),
            "message": event.get("message"),
            "source": event.get("source"),
        }
        for event in events[:8]
    ]
    return {
        "schema": report.get("schema"),
        "observed_at": report.get("agent", {}).get("observed_at"),
        "status": health.get("status", "unknown"),
        "worst_severity": health.get("worst_severity", "unknown"),
        "hostname": system.get("hostname"),
        "uptime_seconds": system.get("uptime_seconds"),
        "memory_used_ratio": system.get("memory", {}).get("used_ratio"),
        "disk_used_ratio": system.get("disk_root", {}).get("used_ratio"),
        "event_count": len(events),
        "critical_count": len(critical_events),
        "warning_count": len(warning_events),
        "top_events": top_events,
    }

