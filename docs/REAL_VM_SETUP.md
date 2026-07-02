# Real VM Setup

This is the first real hardware/software target for Guardian:

```text
A: Ubuntu Server LTS + KVM/QEMU + libvirt
B: Ubuntu Desktop LTS VM
```

The goal is not to build a polished product yet. The goal is to move from the
simulated B world to a real B virtual machine while keeping A outside B.

## 1. Prepare A

Install Ubuntu Server LTS on the host machine, then install KVM/libvirt:

```bash
sudo apt update
sudo apt install -y qemu-kvm libvirt-daemon-system libvirt-clients virtinst bridge-utils ovmf
sudo usermod -aG libvirt,kvm "$USER"
```

Log out and back in so the group change applies.

Check libvirt:

```bash
virsh list --all
virsh version
```

Guardian should also be able to run:

```bash
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop check
```

## 2. Create B

Download an Ubuntu Desktop LTS ISO to A. One possible creation command:

```bash
sudo mkdir -p /var/lib/libvirt/boot
# Put the Ubuntu Desktop ISO at:
# /var/lib/libvirt/boot/ubuntu-desktop.iso

virt-install \
  --name b-ubuntu-desktop \
  --memory 8192 \
  --vcpus 4 \
  --disk path=/var/lib/libvirt/images/b-ubuntu-desktop.qcow2,size=80,bus=virtio,format=qcow2 \
  --cdrom /var/lib/libvirt/boot/ubuntu-desktop.iso \
  --os-variant ubuntu24.04 \
  --network network=default,model=virtio \
  --graphics spice \
  --video virtio \
  --boot uefi \
  --channel unix,target.type=virtio,target.name=org.qemu.guest_agent.0
```

Install Ubuntu Desktop normally inside B.

## 3. Prepare B

Inside the Ubuntu Desktop VM:

```bash
sudo apt update
sudo apt install -y qemu-guest-agent openssh-server python3
sudo systemctl enable --now qemu-guest-agent ssh
```

Back on A, verify that A can talk to the guest agent:

```bash
virsh qemu-agent-command b-ubuntu-desktop '{"execute":"guest-ping"}'
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop guest-ping
```

Install and test B-Soma inside B:

```bash
python -m guardian_ai_os.b_soma_agent --once --output-dir /tmp/b-soma --print-report
```

Later, install it as a service using `packaging/systemd/b-soma-agent.service`.

Read B-Soma from A through qemu-guest-agent:

```bash
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop b-soma
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop b-soma --full
```

## 4. First Guardian VM Commands

```bash
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop status
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop health
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop start
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop shutdown
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop reboot
```

Create a known-good snapshot:

```bash
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop snapshot --name baseline
```

Restore it:

```bash
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop restore --name baseline
```

Run a dry recovery plan:

```bash
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop recover
```

Execute the proposed conservative action:

```bash
python -m guardian_ai_os vm --vm-name b-ubuntu-desktop recover --execute
```

For real B, recovery is dry-run by default. Guardian only performs the action
when `--execute` is present.

## 5. Responsibility Split

What Codex can continue doing in this repo:

- build the libvirt adapter
- build VM health and recovery planning
- build B-Soma agent code
- build install scripts and docs
- add model planning later

What you must do on real hardware:

- install Ubuntu Server LTS on A
- enable CPU virtualization in BIOS/UEFI if needed
- install KVM/libvirt packages
- create the Ubuntu Desktop B VM
- install qemu-guest-agent inside B
- run the Guardian commands against the real VM

## Notes

Libvirt snapshot behavior depends on VM disk format and domain configuration.
For v1, use qcow2 disks and keep the first B simple. If libvirt internal
snapshots become limiting, the next storage track is ZFS/Btrfs or Proxmox
snapshot APIs owned by A.

`destroy` is available as a force power-off command, but it should only be used
when B is stuck and graceful shutdown does not work.
