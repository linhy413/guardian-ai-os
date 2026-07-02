from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path
from typing import Any, Callable, Sequence

from .models import WorldRef, utc_now
from .storage import ensure_inside, read_json, write_json

CommandRunner = Callable[[Sequence[str], int], dict[str, Any]]


class SimulatedBAdapter:
    """A fake B system adapter that can later be replaced by KVM or Proxmox."""

    def __init__(self, guardian_root: Path):
        self.guardian_root = guardian_root.resolve()

    def initialize(self, world: WorldRef) -> None:
        ensure_inside(self.guardian_root, world.live_path)
        (world.live_path / "system").mkdir(parents=True, exist_ok=True)
        (world.live_path / "home" / "user" / "workspace").mkdir(parents=True, exist_ok=True)
        write_json(
            world.live_path / "system" / "health.json",
            {
                "status": "ok",
                "services": {
                    "desktop": "running",
                    "workspace": "running",
                    "b_soma": "running",
                },
                "last_boot": utc_now(),
            },
        )
        write_json(
            world.live_path / "system" / "ui.json",
            {
                "screen": "desktop",
                "blocked": False,
                "layout_score": 0.88,
                "visual_notes": ["primary workspace visible", "controls are reachable"],
            },
        )
        write_json(
            world.live_path / "home" / "user" / "workspace" / "task.json",
            {
                "goal": "Keep the simulated B system usable and recoverable.",
                "status": "ready",
                "updated_at": utc_now(),
            },
        )
        self.append_boot_log(world, "Simulated B initialized")

    def append_boot_log(self, world: WorldRef, line: str) -> None:
        log_path = world.live_path / "system" / "boot.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as file:
            file.write(f"{utc_now()} {line}\n")

    def break_world(self, world: WorldRef, mode: str) -> dict[str, Any]:
        if mode == "health":
            health = read_json(world.live_path / "system" / "health.json", default={})
            health["status"] = "degraded"
            health.setdefault("services", {})["desktop"] = "crashed"
            health.setdefault("services", {})["workspace"] = "stalled"
            health["last_error"] = "Simulated desktop crash"
            write_json(world.live_path / "system" / "health.json", health)
            self.append_boot_log(world, "ERROR desktop crashed")
            return {"mode": mode, "message": "health degraded"}

        if mode == "delete-core":
            target = world.live_path / "system" / "health.json"
            ensure_inside(self.guardian_root, target)
            if target.exists():
                target.unlink()
            self.append_boot_log(world, "ERROR health manifest deleted")
            return {"mode": mode, "message": "core health manifest deleted"}

        if mode == "ui":
            ui = read_json(world.live_path / "system" / "ui.json", default={})
            ui["blocked"] = True
            ui["layout_score"] = 0.19
            ui["visual_notes"] = ["modal covers primary action", "contrast is poor"]
            write_json(world.live_path / "system" / "ui.json", ui)
            self.append_boot_log(world, "WARN UI blocked by simulated modal")
            return {"mode": mode, "message": "ui blocked"}

        if mode == "data-loss":
            target = world.live_path / "home" / "user" / "workspace" / "task.json"
            ensure_inside(self.guardian_root, target)
            if target.exists():
                target.unlink()
            self.append_boot_log(world, "ERROR workspace task data deleted")
            return {"mode": mode, "message": "workspace task data deleted"}

        raise ValueError(f"Unknown break mode: {mode}")

    def repair_minimal(self, world: WorldRef) -> None:
        """Fallback repair when no snapshot exists."""
        self.initialize(world)
        self.append_boot_log(world, "Minimal repair applied without snapshot")


class LibvirtBAdapter:
    """Real B adapter for Ubuntu Server A controlling a libvirt/KVM VM.

    This adapter intentionally talks through `virsh` instead of importing Python
    libvirt bindings. It keeps v1 easy to install on a fresh Ubuntu Server A,
    and the command boundary is straightforward to audit.
    """

    def __init__(
        self,
        vm_name: str,
        *,
        uri: str | None = None,
        virsh_path: str = "virsh",
        timeout: int = 60,
        runner: CommandRunner | None = None,
    ):
        if not vm_name:
            raise ValueError("vm_name is required for the libvirt adapter")
        self.vm_name = vm_name
        self.uri = uri
        self.virsh_path = virsh_path
        self.timeout = timeout
        self.runner = runner

    def check_available(self) -> dict[str, Any]:
        return self._run(["version"], check=False)

    def status(self) -> dict[str, Any]:
        domstate = self._run(["domstate", self.vm_name], check=False)
        dominfo = self._run(["dominfo", self.vm_name], check=False)
        snapshots = self.list_snapshots()
        return {
            "vm_name": self.vm_name,
            "domstate": domstate,
            "dominfo": dominfo,
            "snapshots": snapshots,
        }

    def start(self) -> dict[str, Any]:
        return self._run(["start", self.vm_name], check=False)

    def shutdown(self) -> dict[str, Any]:
        return self._run(["shutdown", self.vm_name], check=False)

    def reboot(self) -> dict[str, Any]:
        return self._run(["reboot", self.vm_name], check=False)

    def destroy(self) -> dict[str, Any]:
        return self._run(["destroy", self.vm_name], check=False)

    def create_snapshot(self, name: str | None = None, description: str = "guardian snapshot") -> dict[str, Any]:
        snapshot_name = name or self._snapshot_name()
        result = self._run(
            [
                "snapshot-create-as",
                self.vm_name,
                snapshot_name,
                description,
                "--atomic",
            ],
            timeout=max(self.timeout, 300),
            check=False,
        )
        result["snapshot_name"] = snapshot_name
        return result

    def list_snapshots(self) -> dict[str, Any]:
        result = self._run(["snapshot-list", self.vm_name, "--name"], check=False)
        if result["returncode"] == 0:
            result["snapshot_names"] = [line.strip() for line in result["stdout"].splitlines() if line.strip()]
        else:
            result["snapshot_names"] = []
        return result

    def restore_snapshot(self, name: str, *, running: bool = True) -> dict[str, Any]:
        args = ["snapshot-revert", self.vm_name, name]
        if running:
            args.append("--running")
        return self._run(args, timeout=max(self.timeout, 300), check=False)

    def guest_ping(self) -> dict[str, Any]:
        return self.qemu_agent_command({"execute": "guest-ping"})

    def guest_info(self) -> dict[str, Any]:
        return self.qemu_agent_command({"execute": "guest-info"})

    def screenshot(self, output: Path) -> dict[str, Any]:
        output.parent.mkdir(parents=True, exist_ok=True)
        return self._run(["screenshot", self.vm_name, str(output)], timeout=max(self.timeout, 120), check=False)

    def qemu_agent_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._run(
            ["qemu-agent-command", self.vm_name, json.dumps(payload, separators=(",", ":"))],
            check=False,
        )

    def qemu_agent_json_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = self.qemu_agent_command(payload)
        stdout = result.get("stdout", "")
        try:
            result["qga"] = json.loads(stdout) if stdout else None
        except json.JSONDecodeError as exc:
            result["qga"] = None
            result["qga_error"] = f"Could not parse qemu guest agent JSON: {exc}"
        return result

    def guest_file_read_text(
        self,
        path: str,
        *,
        chunk_size: int = 65536,
        max_bytes: int = 2_000_000,
    ) -> dict[str, Any]:
        opened = self.qemu_agent_json_command(
            {
                "execute": "guest-file-open",
                "arguments": {"path": path, "mode": "r"},
            }
        )
        commands = [opened]
        if opened.get("returncode") != 0:
            return self._guest_file_result(path, commands, ok=False, error=opened.get("stderr", ""))

        qga = opened.get("qga") or {}
        if "error" in qga:
            return self._guest_file_result(path, commands, ok=False, error=qga["error"])

        handle = qga.get("return")
        if not isinstance(handle, int):
            return self._guest_file_result(path, commands, ok=False, error="qemu guest agent did not return a file handle")

        chunks: list[bytes] = []
        total = 0
        try:
            while True:
                read = self.qemu_agent_json_command(
                    {
                        "execute": "guest-file-read",
                        "arguments": {"handle": handle, "count": chunk_size},
                    }
                )
                commands.append(read)
                if read.get("returncode") != 0:
                    return self._guest_file_result(path, commands, ok=False, error=read.get("stderr", ""))

                read_qga = read.get("qga") or {}
                if "error" in read_qga:
                    return self._guest_file_result(path, commands, ok=False, error=read_qga["error"])

                payload = read_qga.get("return") or {}
                raw = payload.get("buf-b64", "")
                if raw:
                    decoded = base64.b64decode(raw)
                    chunks.append(decoded)
                    total += len(decoded)
                    if total > max_bytes:
                        return self._guest_file_result(
                            path,
                            commands,
                            ok=False,
                            error=f"Guest file exceeds max_bytes={max_bytes}",
                        )
                if payload.get("eof"):
                    break
        finally:
            close = self.qemu_agent_json_command(
                {
                    "execute": "guest-file-close",
                    "arguments": {"handle": handle},
                }
            )
            commands.append(close)

        content_bytes = b"".join(chunks)
        return self._guest_file_result(
            path,
            commands,
            ok=True,
            content=content_bytes.decode("utf-8", errors="replace"),
            byte_count=len(content_bytes),
        )

    def _guest_file_result(
        self,
        path: str,
        commands: list[dict[str, Any]],
        *,
        ok: bool,
        error: Any = None,
        content: str = "",
        byte_count: int = 0,
    ) -> dict[str, Any]:
        return {
            "ok": ok,
            "path": path,
            "content": content,
            "byte_count": byte_count,
            "error": error,
            "commands": commands,
        }

    def _snapshot_name(self) -> str:
        return "guardian-" + utc_now().replace(":", "").replace("+", "Z")

    def _base_command(self) -> list[str]:
        command = [self.virsh_path]
        if self.uri:
            command.extend(["-c", self.uri])
        return command

    def _run(
        self,
        args: Sequence[str],
        *,
        timeout: int | None = None,
        check: bool = False,
    ) -> dict[str, Any]:
        command = self._base_command() + list(args)
        effective_timeout = timeout or self.timeout

        if self.runner is not None:
            result = self.runner(command, effective_timeout)
        else:
            try:
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    check=False,
                    encoding="utf-8",
                    errors="replace",
                    timeout=effective_timeout,
                )
                result = {
                    "command": command,
                    "returncode": completed.returncode,
                    "stdout": completed.stdout,
                    "stderr": completed.stderr,
                }
            except FileNotFoundError as exc:
                result = {
                    "command": command,
                    "returncode": 127,
                    "stdout": "",
                    "stderr": str(exc),
                }
            except subprocess.TimeoutExpired as exc:
                result = {
                    "command": command,
                    "returncode": 124,
                    "stdout": exc.stdout or "",
                    "stderr": exc.stderr or f"Command timed out after {effective_timeout}s",
                }

        result.setdefault("command", command)
        result.setdefault("returncode", 0)
        result.setdefault("stdout", "")
        result.setdefault("stderr", "")

        if check and result["returncode"] != 0:
            raise RuntimeError(
                f"libvirt command failed ({result['returncode']}): {' '.join(command)}\n"
                f"{result['stderr']}"
            )
        return result
