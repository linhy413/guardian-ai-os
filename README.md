# Guardian AI OS v0

Guardian v0 is the first executable slice of the A/B AI-native OS idea:

- **A / Guardian** owns recovery, policy, snapshots, event logs, and external observation.
- **B / World** is a simulated interactive system that can be broken and restored.
- **B-Soma** is the internal perception layer for B: health, files, services, and UI quality.
- **A-Observer** is the external perception layer owned by A.
- **LocalRuleBrain** is a rule-based stand-in for the future LLM controller.

The purpose of v0 is not to replace an OS. It proves the core position:

```text
A stays outside B.
B can fail.
A can observe, decide, restore, and verify.
```

## Run

```powershell
python -m guardian_ai_os demo
```

Useful commands:

```powershell
python -m guardian_ai_os init
python -m guardian_ai_os snapshot --reason "known good baseline"
python -m guardian_ai_os break --mode health
python -m guardian_ai_os status --compact
python -m guardian_ai_os recover
```

The runtime data lives in `.guardian/`.

## Real VM Track

The first real A/B track is:

```text
A: Ubuntu Server LTS + KVM/QEMU + libvirt
B: Ubuntu Desktop LTS VM
```

After creating a libvirt domain for B, Guardian can talk to it through `virsh`:

```bash
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop check
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop status
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop health
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop start
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop guest-ping
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop b-soma
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop snapshot --name baseline
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop recover
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop recover --execute
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop restore --name baseline
```

See `docs/REAL_VM_SETUP.md` for the Ubuntu A and B setup path.
See `docs/B_SOMA_AGENT.md` for the in-guest B-Soma agent.

## Next Adapter Target

The simulated B adapter is deliberately narrow. The first real adapter is now:

- libvirt/KVM via `virsh`

Later adapters can add:

- Proxmox API
- QEMU QMP

The controller should keep the same high-level contract:

```text
init/start/stop/snapshot/restore/inspect/break-or-inject-fault
```
