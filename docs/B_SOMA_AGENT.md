# B-Soma Agent v1

B-Soma agent v1 is the in-guest perception process for B.

It runs inside Ubuntu Desktop B and writes two files:

```text
/var/lib/guardian/b-soma/report.json
/var/lib/guardian/b-soma/heartbeat.json
```

The report schema is:

```text
guardian.b_soma.report.v1
```

## What It Senses

v1 collects:

- hostname, kernel, platform, boot id, uptime
- memory pressure
- root disk pressure
- load average
- selected systemd service states
- top CPU processes
- warning/error journal lines
- basic desktop session hints
- semantic events with severity

This is intentionally not the final "full skin" of B. It is the first reliable
heartbeat and internal state feed.

## Run Once

Inside B:

```bash
python -m guardian_ai_os.b_soma_agent --once --print-report
```

Or after package installation:

```bash
b-soma-agent --once --print-report
```

Use a writable output directory when not running as root:

```bash
python -m guardian_ai_os.b_soma_agent --once --output-dir /tmp/b-soma --print-report
```

## Run As A Service

Install the systemd unit:

```bash
sudo cp packaging/systemd/b-soma-agent.service /etc/systemd/system/b-soma-agent.service
sudo systemctl daemon-reload
sudo systemctl enable --now b-soma-agent
sudo systemctl status b-soma-agent
```

Check output:

```bash
sudo cat /var/lib/guardian/b-soma/heartbeat.json
sudo cat /var/lib/guardian/b-soma/report.json
```

## How A Reads It Later

The next A-side step is to read these files from outside B through one of:

- qemu-guest-agent file commands
- SSH
- a virtio/shared folder
- a guest HTTP endpoint later

For now, the agent is designed to be simple, durable, and easy to inspect.

