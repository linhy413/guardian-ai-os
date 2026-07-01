from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import SensorEvent, Severity, utc_now
from .storage import write_json

DEFAULT_OUTPUT_DIR = Path("/var/lib/guardian/b-soma")
DEFAULT_INTERVAL_SECONDS = 10
DEFAULT_SERVICE_NAMES = [
    "qemu-guest-agent",
    "ssh",
    "gdm3",
    "NetworkManager",
]


@dataclass
class AgentConfig:
    output_dir: Path = DEFAULT_OUTPUT_DIR
    interval_seconds: int = DEFAULT_INTERVAL_SECONDS
    services: list[str] = field(default_factory=lambda: list(DEFAULT_SERVICE_NAMES))
    journal_lines: int = 80
    process_limit: int = 12


def run_command(command: list[str], timeout: int = 5) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return {
            "command": command,
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
        }
    except FileNotFoundError as exc:
        return {
            "command": command,
            "returncode": 127,
            "stdout": "",
            "stderr": str(exc),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "command": command,
            "returncode": 124,
            "stdout": exc.stdout or "",
            "stderr": exc.stderr or f"Command timed out after {timeout}s",
        }


def parse_meminfo(path: Path = Path("/proc/meminfo")) -> dict[str, int]:
    values: dict[str, int] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        parts = raw.strip().split()
        if not parts:
            continue
        try:
            values[key] = int(parts[0]) * 1024
        except ValueError:
            continue
    return values


def read_loadavg(path: Path = Path("/proc/loadavg")) -> dict[str, Any]:
    if not path.exists():
        return {}
    parts = path.read_text(encoding="utf-8", errors="replace").split()
    if len(parts) < 3:
        return {}
    return {
        "load_1m": float(parts[0]),
        "load_5m": float(parts[1]),
        "load_15m": float(parts[2]),
        "raw": " ".join(parts),
    }


def collect_system() -> dict[str, Any]:
    meminfo = parse_meminfo()
    total = meminfo.get("MemTotal", 0)
    available = meminfo.get("MemAvailable", 0)
    disk = shutil.disk_usage("/")
    boot_id = Path("/proc/sys/kernel/random/boot_id")
    uptime_seconds = None
    uptime_path = Path("/proc/uptime")
    if uptime_path.exists():
        raw = uptime_path.read_text(encoding="utf-8", errors="replace").split()
        if raw:
            uptime_seconds = float(raw[0])

    return {
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "boot_id": boot_id.read_text(encoding="utf-8", errors="replace").strip() if boot_id.exists() else None,
        "uptime_seconds": uptime_seconds,
        "load": read_loadavg(),
        "memory": {
            "total_bytes": total,
            "available_bytes": available,
            "used_ratio": round((total - available) / total, 4) if total else None,
        },
        "disk_root": {
            "total_bytes": disk.total,
            "used_bytes": disk.used,
            "free_bytes": disk.free,
            "used_ratio": round(disk.used / disk.total, 4) if disk.total else None,
        },
    }


def collect_services(service_names: list[str]) -> tuple[dict[str, Any], list[SensorEvent]]:
    states: dict[str, Any] = {}
    events: list[SensorEvent] = []
    for service in service_names:
        result = run_command(["systemctl", "is-active", service], timeout=5)
        state = result["stdout"].strip() or "unknown"
        states[service] = {
            "state": state,
            "returncode": result["returncode"],
            "stderr": result["stderr"].strip(),
        }
        if result["returncode"] == 127:
            events.append(
                SensorEvent(
                    source="b_soma_agent.service",
                    severity=Severity.WARN,
                    code="systemctl_missing",
                    message="systemctl is not available inside B.",
                )
            )
            break
        if state not in {"active", "activating"}:
            severity = Severity.CRITICAL if service in {"qemu-guest-agent", "ssh"} else Severity.WARN
            events.append(
                SensorEvent(
                    source="b_soma_agent.service",
                    severity=severity,
                    code="service_not_active",
                    message=f"Service {service} is {state}.",
                    data={"service": service, "state": state},
                )
            )
    return states, events


def collect_processes(limit: int) -> dict[str, Any]:
    result = run_command(["ps", "-eo", "pid,ppid,stat,comm,%cpu,%mem", "--sort=-%cpu"], timeout=5)
    if result["returncode"] != 0:
        return {
            "available": False,
            "error": result["stderr"].strip(),
            "items": [],
        }
    lines = [line for line in result["stdout"].splitlines() if line.strip()]
    return {
        "available": True,
        "items": lines[: max(1, limit + 1)],
    }


def collect_journal(lines: int) -> dict[str, Any]:
    result = run_command(
        ["journalctl", "-p", "warning..alert", "-n", str(lines), "--no-pager", "--output", "short-iso"],
        timeout=8,
    )
    if result["returncode"] != 0:
        return {
            "available": False,
            "returncode": result["returncode"],
            "stderr": result["stderr"].strip(),
            "lines": [],
        }
    entries = [line for line in result["stdout"].splitlines() if line.strip()]
    return {
        "available": True,
        "lines": entries,
    }


def collect_desktop() -> tuple[dict[str, Any], list[SensorEvent]]:
    session_type = os.environ.get("XDG_SESSION_TYPE")
    current_desktop = os.environ.get("XDG_CURRENT_DESKTOP")
    display = os.environ.get("DISPLAY")
    wayland_display = os.environ.get("WAYLAND_DISPLAY")
    desktop = {
        "session_type": session_type,
        "current_desktop": current_desktop,
        "display": display,
        "wayland_display": wayland_display,
        "has_graphical_session_hint": bool(display or wayland_display or current_desktop),
    }
    events: list[SensorEvent] = []
    if not desktop["has_graphical_session_hint"]:
        events.append(
            SensorEvent(
                source="b_soma_agent.desktop",
                severity=Severity.WARN,
                code="desktop_session_not_detected",
                message="B-Soma did not detect a graphical desktop session from its environment.",
            )
        )
    return desktop, events


def evaluate_thresholds(system: dict[str, Any]) -> list[SensorEvent]:
    events: list[SensorEvent] = []
    memory_used = system.get("memory", {}).get("used_ratio")
    disk_used = system.get("disk_root", {}).get("used_ratio")
    load_1m = system.get("load", {}).get("load_1m")
    cpu_count = os.cpu_count() or 1

    if isinstance(memory_used, float) and memory_used > 0.9:
        events.append(
            SensorEvent(
                source="b_soma_agent.memory",
                severity=Severity.WARN,
                code="memory_pressure_high",
                message="Memory usage is above 90%.",
                data={"used_ratio": memory_used},
            )
        )

    if isinstance(disk_used, float) and disk_used > 0.9:
        events.append(
            SensorEvent(
                source="b_soma_agent.disk",
                severity=Severity.CRITICAL,
                code="disk_pressure_high",
                message="Root disk usage is above 90%.",
                data={"used_ratio": disk_used},
            )
        )

    if isinstance(load_1m, float) and load_1m > cpu_count * 2:
        events.append(
            SensorEvent(
                source="b_soma_agent.cpu",
                severity=Severity.WARN,
                code="load_high",
                message="1-minute load is high relative to CPU count.",
                data={"load_1m": load_1m, "cpu_count": cpu_count},
            )
        )

    return events


def worst_severity(events: list[SensorEvent]) -> Severity:
    if any(event.severity == Severity.CRITICAL for event in events):
        return Severity.CRITICAL
    if any(event.severity == Severity.WARN for event in events):
        return Severity.WARN
    return Severity.INFO


def collect_report(config: AgentConfig) -> dict[str, Any]:
    system = collect_system()
    services, service_events = collect_services(config.services)
    desktop, desktop_events = collect_desktop()
    events = service_events + desktop_events + evaluate_thresholds(system)

    if not events:
        events.append(
            SensorEvent(
                source="b_soma_agent",
                severity=Severity.INFO,
                code="b_soma_agent_ok",
                message="B-Soma agent reports no active problem.",
            )
        )

    severity = worst_severity(events)
    return {
        "schema": "guardian.b_soma.report.v1",
        "agent": {
            "name": "b-soma-agent",
            "version": "0.1.0",
            "observed_at": utc_now(),
        },
        "health": {
            "status": "critical" if severity == Severity.CRITICAL else "warn" if severity == Severity.WARN else "ok",
            "worst_severity": severity.value,
        },
        "system": system,
        "services": services,
        "processes": collect_processes(config.process_limit),
        "journal": collect_journal(config.journal_lines),
        "desktop": desktop,
        "events": [event.to_dict() for event in events],
    }


def write_report(report: dict[str, Any], output_dir: Path) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "report.json"
    heartbeat_path = output_dir / "heartbeat.json"
    write_json(report_path, report)
    write_json(
        heartbeat_path,
        {
            "schema": "guardian.b_soma.heartbeat.v1",
            "updated_at": report["agent"]["observed_at"],
            "status": report["health"]["status"],
            "worst_severity": report["health"]["worst_severity"],
            "event_count": len(report["events"]),
            "hostname": report["system"].get("hostname"),
        },
    )
    return {
        "report": report_path,
        "heartbeat": heartbeat_path,
    }


def run_once(config: AgentConfig) -> dict[str, Any]:
    report = collect_report(config)
    paths = write_report(report, config.output_dir)
    return {
        "report": report,
        "paths": {key: str(value) for key, value in paths.items()},
    }


def run_loop(config: AgentConfig) -> None:
    while True:
        try:
            run_once(config)
        except Exception as exc:  # noqa: BLE001 - agent should keep emitting best-effort state.
            fallback = {
                "schema": "guardian.b_soma.report.v1",
                "agent": {
                    "name": "b-soma-agent",
                    "version": "0.1.0",
                    "observed_at": utc_now(),
                },
                "health": {
                    "status": "critical",
                    "worst_severity": Severity.CRITICAL.value,
                },
                "events": [
                    SensorEvent(
                        source="b_soma_agent",
                        severity=Severity.CRITICAL,
                        code="agent_exception",
                        message="B-Soma agent failed during collection.",
                        data={"error": repr(exc)},
                    ).to_dict()
                ],
            }
            write_report(fallback, config.output_dir)
        time.sleep(config.interval_seconds)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="b-soma-agent",
        description="B-Soma v1 in-guest perception agent.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory where report.json and heartbeat.json are written.",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=DEFAULT_INTERVAL_SECONDS,
        help="Loop interval in seconds.",
    )
    parser.add_argument(
        "--service",
        action="append",
        dest="services",
        default=None,
        help="Service to watch. Can be passed multiple times.",
    )
    parser.add_argument("--journal-lines", type=int, default=80, help="Number of warning journal lines to capture.")
    parser.add_argument("--process-limit", type=int, default=12, help="Number of top CPU processes to include.")
    parser.add_argument("--once", action="store_true", help="Collect once, write files, print compact result, and exit.")
    parser.add_argument("--print-report", action="store_true", help="Print the full report JSON to stdout.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = AgentConfig(
        output_dir=args.output_dir,
        interval_seconds=max(1, args.interval),
        services=args.services or list(DEFAULT_SERVICE_NAMES),
        journal_lines=max(0, args.journal_lines),
        process_limit=max(1, args.process_limit),
    )

    if args.once:
        result = run_once(config)
        if args.print_report:
            print(json.dumps(result["report"], indent=2, ensure_ascii=False))
        else:
            print(json.dumps({"health": result["report"]["health"], "paths": result["paths"]}, indent=2))
        return 0

    run_loop(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

