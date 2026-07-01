# Roadmap

## Phase 1: Guardian v0

Goal: prove the recovery loop with a simulated B system.

- Create B.
- Snapshot B.
- Break B.
- Detect failure through B-Soma and A-Observer.
- Recover B from snapshot or minimal repair.
- Verify B is healthy again.

## Phase 2: Real VM Adapter

Goal: replace simulated B with a real virtual machine.

- Add libvirt/KVM adapter.
- Start, stop, reboot, snapshot, and restore a Linux Desktop VM.
- Add VM health and conservative dry-run recovery planning.
- Capture screen state through noVNC/SPICE or QEMU tools.
- Keep the same controller and policy interface.

Chosen first target:

```text
A: Ubuntu Server LTS + KVM/QEMU + libvirt
B: Ubuntu Desktop LTS VM
```

Proxmox stays as the later lab/server track once the libvirt control contract is
stable.

## Phase 3: B-Soma Expansion

Goal: make B feel itself like a living workspace.

- B-Soma agent v1 heartbeat and report.
- Process and service sensor.
- systemd journal sensor.
- File change sensor.
- Browser sensor through Chrome DevTools Protocol.
- UI sensor using screenshots and accessibility tree.
- Semantic state summaries for the model.

## Phase 4: LLM Control Layer

Goal: replace LocalRuleBrain with a real model controller.

- Goal manager.
- World model.
- Planner.
- Tool router.
- Policy-aware executor.
- Verifier.
- Cloud API first, local model later.

## Phase 5: HumanOps Layer

Goal: make the agent operate B with computer literacy and workflow sense.

- Observe before acting.
- Maintain success criteria.
- Execute small coherent operation batches.
- Evaluate user experience, not just command success.
- Verify end-to-end goal completion.

## Phase 6: Multi-B Worlds

Goal: manage many B worlds as forkable workspaces.

- Clone.
- Fork.
- Freeze.
- Compare.
- Migrate.
- Template.
