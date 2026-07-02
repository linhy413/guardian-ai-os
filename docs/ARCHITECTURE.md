# Guardian v0 Architecture

## Components

```text
Hardware / host OS
  |
  v
A: Guardian controller
  - state store
  - snapshot manager
  - policy guard
  - A-Observer
  - model-like planner
  |
  v
B: simulated world filesystem
  - system health
  - UI state
  - user workspace
  |
  v
B-Soma
  - internal perception report
  - semantic events
  - heartbeat
```

## Recovery Loop

```text
1. B-Soma scans B and emits semantic self-report.
2. A-Observer inspects B from outside.
3. Planner proposes an action.
4. PolicyGuard approves or rejects it.
5. Guardian executes the approved action.
6. B-Soma scans again to verify the result.
```

## Why v0 Uses A Simulated B

The important first milestone is architectural position, not virtualization
depth. A simulated B lets us test the control loop quickly:

- B can be damaged.
- A can keep its own state.
- A can restore known-good state.
- A can verify recovery.

Real VM support should be added behind the adapter boundary after this loop is
stable.

## Real VM Boundary

The first real VM adapter is `LibvirtBAdapter`:

```text
Guardian
  |
  v
virsh / libvirt
  |
  v
QEMU/KVM domain: Ubuntu Desktop B
```

It currently exposes VM-level operations:

- check libvirt availability
- read VM status
- start/shutdown/reboot/destroy
- create/list/restore snapshots
- ping qemu-guest-agent
- read B-Soma report files through qemu-guest-agent
- capture screenshots through virsh

This keeps A outside B while giving Guardian a real control surface.

## B-Soma Report Ingestion

Once B-Soma agent runs inside B, it writes:

```text
/var/lib/guardian/b-soma/report.json
/var/lib/guardian/b-soma/heartbeat.json
```

A reads the report through qemu-guest-agent file commands and summarizes it as a
small status object. This is the first bridge between B's internal perception
and A's external control plane.

## Real VM Recovery Loop

For real B, Guardian now supports a conservative dry-run loop:

```text
1. A asks libvirt for B's domain state.
2. A asks libvirt for B's snapshot list.
3. If B is running, A pings qemu-guest-agent.
4. VmRecoveryBrain proposes start/snapshot/restore/no-op.
5. VmPolicyGuard approves only low/medium-risk VM actions.
6. `recover` reports the plan.
7. `recover --execute` performs the approved action.
```

Real VM recovery is dry-run by default because it can affect a user's actual
running system.
