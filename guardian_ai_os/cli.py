from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .adapters import LibvirtBAdapter
from .b_soma_ingest import BSomaGuestReader, DEFAULT_B_SOMA_REPORT_PATH
from .controller import GuardianController
from .models import utc_now
from .vm_guardian import VmGuardianController


def print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="guardian",
        description="Guardian v0 local A/B AI-native OS prototype.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Project root that owns the .guardian runtime directory.",
    )
    parser.add_argument("--world", default="default", help="B world id.")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Initialize a simulated B world.")

    status = sub.add_parser("status", help="Read B-Soma and A-Observer status.")
    status.add_argument("--compact", action="store_true", help="Only show a compact summary.")

    snapshot = sub.add_parser("snapshot", help="Create a recovery snapshot.")
    snapshot.add_argument("--reason", default="manual", help="Reason stored with the snapshot.")

    breaker = sub.add_parser("break", help="Intentionally damage the simulated B world.")
    breaker.add_argument(
        "--mode",
        choices=["health", "delete-core", "ui", "data-loss"],
        default="health",
        help="Damage mode.",
    )

    sub.add_parser("recover", help="Plan, approve, execute, and verify recovery.")

    demo = sub.add_parser("demo", help="Run init -> snapshot -> break -> recover.")
    demo.add_argument(
        "--break-mode",
        choices=["health", "delete-core", "ui", "data-loss"],
        default="health",
        help="Damage mode used during the demo.",
    )

    vm = sub.add_parser("vm", help="Control a real B virtual machine through libvirt/virsh.")
    vm.add_argument("--vm-name", required=True, help="libvirt domain name for B.")
    vm.add_argument("--uri", default=None, help="Optional libvirt connection URI.")
    vm.add_argument("--virsh-path", default="virsh", help="Path to the virsh executable.")
    vm_sub = vm.add_subparsers(dest="vm_command", required=True)

    vm_sub.add_parser("check", help="Check whether virsh/libvirt is reachable.")
    vm_sub.add_parser("status", help="Read VM state, domain info, and snapshots.")
    vm_health = vm_sub.add_parser("health", help="Observe B VM health and propose a recovery action.")
    vm_health.add_argument(
        "--no-guest-agent-required",
        action="store_true",
        help="Treat missing qemu-guest-agent as a warning instead of a critical fault.",
    )
    vm_sub.add_parser("start", help="Start the B VM.")
    vm_sub.add_parser("shutdown", help="Request graceful shutdown for the B VM.")
    vm_sub.add_parser("reboot", help="Request graceful reboot for the B VM.")
    vm_sub.add_parser("destroy", help="Force power off the B VM. Use only when it is stuck.")

    vm_snapshot = vm_sub.add_parser("snapshot", help="Create a libvirt snapshot for B.")
    vm_snapshot.add_argument("--name", default=None, help="Snapshot name. Defaults to guardian timestamp.")
    vm_snapshot.add_argument("--description", default="guardian snapshot", help="Snapshot description.")

    vm_restore = vm_sub.add_parser("restore", help="Restore B from a libvirt snapshot.")
    vm_restore.add_argument("--name", required=True, help="Snapshot name to restore.")
    vm_restore.add_argument("--stopped", action="store_true", help="Do not force VM running after restore.")

    vm_recover = vm_sub.add_parser("recover", help="Plan or execute a conservative VM recovery action.")
    vm_recover.add_argument("--execute", action="store_true", help="Actually run the proposed VM action.")
    vm_recover.add_argument("--snapshot", default=None, help="Snapshot name to prefer when restore is proposed.")
    vm_recover.add_argument(
        "--no-guest-agent-required",
        action="store_true",
        help="Treat missing qemu-guest-agent as a warning instead of a critical fault.",
    )

    vm_sub.add_parser("guest-ping", help="Ping qemu-guest-agent inside B.")
    vm_sub.add_parser("guest-info", help="Read qemu-guest-agent info from B.")
    vm_b_soma = vm_sub.add_parser("b-soma", help="Read the in-guest B-Soma report through qemu-guest-agent.")
    vm_b_soma.add_argument("--path", default=DEFAULT_B_SOMA_REPORT_PATH, help="Path to report.json inside B.")
    vm_b_soma.add_argument("--full", action="store_true", help="Print the full report and raw read details.")

    vm_screenshot = vm_sub.add_parser("screenshot", help="Capture a VM screenshot through virsh.")
    vm_screenshot.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output file. Defaults to .guardian/screenshots/<vm>-<timestamp>.ppm.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "vm":
        adapter = LibvirtBAdapter(args.vm_name, uri=args.uri, virsh_path=args.virsh_path)
        if args.vm_command == "check":
            print_json(adapter.check_available())
            return 0
        if args.vm_command == "status":
            print_json(adapter.status())
            return 0
        if args.vm_command == "health":
            guardian = VmGuardianController(
                adapter,
                require_guest_agent=not args.no_guest_agent_required,
            )
            print_json(guardian.health().to_dict())
            return 0
        if args.vm_command == "start":
            print_json(adapter.start())
            return 0
        if args.vm_command == "shutdown":
            print_json(adapter.shutdown())
            return 0
        if args.vm_command == "reboot":
            print_json(adapter.reboot())
            return 0
        if args.vm_command == "destroy":
            print_json(adapter.destroy())
            return 0
        if args.vm_command == "snapshot":
            print_json(adapter.create_snapshot(args.name, args.description))
            return 0
        if args.vm_command == "restore":
            print_json(adapter.restore_snapshot(args.name, running=not args.stopped))
            return 0
        if args.vm_command == "recover":
            guardian = VmGuardianController(
                adapter,
                require_guest_agent=not args.no_guest_agent_required,
            )
            print_json(guardian.recover(execute=args.execute, snapshot_override=args.snapshot))
            return 0
        if args.vm_command == "guest-ping":
            print_json(adapter.guest_ping())
            return 0
        if args.vm_command == "guest-info":
            print_json(adapter.guest_info())
            return 0
        if args.vm_command == "b-soma":
            result = BSomaGuestReader(adapter).read_report(args.path)
            if args.full:
                print_json(result.to_dict())
            else:
                print_json(
                    {
                        "ok": result.ok,
                        "path": result.path,
                        "summary": result.summary,
                        "error": result.error,
                    }
                )
            return 0
        if args.vm_command == "screenshot":
            output = args.output
            if output is None:
                safe_stamp = utc_now().replace(":", "").replace("+", "Z")
                output = args.root / ".guardian" / "screenshots" / f"{args.vm_name}-{safe_stamp}.ppm"
            print_json(adapter.screenshot(output))
            return 0

    controller = GuardianController(args.root)

    if args.command == "init":
        print_json(controller.init_world(args.world))
        return 0

    if args.command == "status":
        status = controller.status(args.world)
        if args.compact:
            status = {
                "world_id": status["world_id"],
                "b_worst": status["perception"]["worst_severity"],
                "a_healthy": status["observer"]["healthy"],
                "snapshot_count": len(status["snapshots"]),
                "b_events": [
                    {
                        "severity": event["severity"],
                        "code": event["code"],
                        "message": event["message"],
                    }
                    for event in status["perception"]["events"]
                ],
            }
        print_json(status)
        return 0

    if args.command == "snapshot":
        print_json(controller.create_snapshot(args.world, args.reason))
        return 0

    if args.command == "break":
        print_json(controller.break_world(args.world, args.mode))
        return 0

    if args.command == "recover":
        print_json(controller.recover(args.world).to_dict())
        return 0

    if args.command == "demo":
        print_json(controller.demo(args.world, args.break_mode))
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 2
