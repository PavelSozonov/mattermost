# Mattermost — Ansible deployment

[![CI](https://github.com/PavelSozonov/mattermost/actions/workflows/ci.yml/badge.svg)](https://github.com/PavelSozonov/mattermost/actions/workflows/ci.yml)

Infrastructure-as-code for deploying a small self-hosted [Mattermost](https://mattermost.com/)
instance (Team Edition) onto a single Ubuntu 24.04 server with Ansible and Docker Compose.

Designed for a personal / small-team server (2 vCPU, 4 GB RAM) that may already run
other services: the playbook is idempotent, never reinstalls an existing Docker Engine,
and by default publishes the app only on the loopback interface so it can sit behind an
existing reverse proxy.

## Stack

| Component | Image | Notes |
|---|---|---|
| Mattermost | `mattermost/mattermost-team-edition` (pinned ESR) | app, published on `127.0.0.1:8065` |
| PostgreSQL | `postgres:16-alpine` | internal network only, no published ports |
| Caddy (optional) | `caddy:2-alpine` | TLS edge with automatic Let's Encrypt, ports 80/443 |
| fail2ban | host package (not a container) | SSH brute-force protection with escalating bans |

```
                       ┌──────────────────────── target host ───────────────────────┐
        HTTPS 443      │  ┌───────────┐        ┌────────────┐       ┌────────────┐  │
  users ──────────────►│  │ Caddy edge│───────►│ Mattermost │──────►│ PostgreSQL │  │
                       │  │ (optional)│        │            │       │            │  │
                       │  └───────────┘        └─────┬──────┘       └────────────┘  │
                       │  or existing reverse ▲      │ 127.0.0.1:8065               │
                       │  proxy on the host ──┘      ▼                              │
                       │                      /opt/mattermost (compose project)     │
                       └────────────────────────────────────────────────────────────┘
```

## Requirements

- **Target server**: Ubuntu 24.04, SSH access with a key, root or passwordless sudo.
  Docker and the Compose plugin are installed automatically if missing (an existing
  installation is left untouched).
- **Your machine**: `ssh` access to the server (root or passwordless sudo), `python3`
  and Ansible (see [Deployment](#deployment)).
- **DNS**: an A/AAAA record for your Mattermost domain pointing at the server.

## Quick start

1. Clone this repository and install Ansible:

   ```bash
   python3 -m pip install "ansible-core>=2.17,<2.19"
   ansible-galaxy collection install -r requirements.yml
   ```

2. Deploy from your own machine over your own SSH access. A deploy is an
   operator action: there is no CI deploy key, nothing in GitHub can reach the
   server. Start with a dry run (see [Deployment](#deployment)):

   ```bash
   scripts/deploy-local.sh --host <server> --mode check
   scripts/deploy-local.sh --host <server> --mode apply
   ```

   On a first install export `MM_DOMAIN` (the public FQDN) and
   `MM_POSTGRES_PASSWORD` (for example `openssl rand -hex 32`) first; afterwards the
   script reads both from `/opt/mattermost/.env` on the server.

3. Create the first admin account (open signup is not enabled):

   ```bash
   ssh <server> docker exec mattermost mmctl --local user create \
     --email you@example.com --username admin --password '<strong-password>' --system-admin
   ```

Open `https://chat.example.com` and log in.

Mobile push notifications for the official apps work out of the box via Mattermost's
free [Test Push Notification Service](https://docs.mattermost.com/administration-guide/configure/push-notification-server-configuration-settings.html)
(suitable for personal, non-commercial servers; no uptime SLA). Licensed
Professional/Enterprise servers should switch to HPNS with
`mattermost_push_notification_mode: hpns`.

## Deployment

Deployment runs from the operator's machine with the same playbook (`site.yml`)
over the operator's own SSH access. `scripts/deploy-local.sh` wraps the
`ansible-playbook` call:

```bash
# dry run: --check --diff, changes nothing
scripts/deploy-local.sh --host <server> --mode check
# deploy
scripts/deploy-local.sh --host <server> --mode apply
```

Options: `--user` (default `root`), `--port` (default `22`), `--edge true|false`,
`--edge-network <name>` (external Docker network shared with an existing proxy, see
below) and `--no-baseline` (do not manage the host baseline, see below).

The script reads the domain and the database password from the server's
`/opt/mattermost/.env` (or from `MM_DOMAIN` and `MM_POSTGRES_PASSWORD` in the
environment), writes them to a `0600` temporary extra-vars file that is removed on
exit, and then runs:

```bash
ansible-playbook site.yml [--check --diff] -i "<server>," -u <user> -e @<extra-vars.json>
```

The `.env` task sets `diff: false`, so the password never reaches the terminal.
Without the script, use your own inventory instead:

```bash
cp -r inventories/example inventories/local   # gitignored; put real values here
$EDITOR inventories/local/hosts.yml
ansible-playbook site.yml -i inventories/local/hosts.yml
```

## Configuration

All knobs live in [`roles/mattermost/defaults/main.yml`](roles/mattermost/defaults/main.yml)
and can be overridden per-host or via `--extra-vars`. The important ones:

| Variable | Default | Purpose |
|---|---|---|
| `mattermost_domain` | — (required) | public FQDN, used for the site URL and TLS |
| `mattermost_postgres_password` | — (required) | URL-safe DB password (`openssl rand -hex 32`) |
| `mattermost_edge_enabled` | `false` | deploy the Caddy TLS edge on ports 80/443 |
| `mattermost_edge_external_network` | `""` | external Docker network to join for a containerized reverse proxy |
| `mattermost_bind_address` / `mattermost_http_port` | `127.0.0.1` / `8065` | where the app is published on the host (reverse-proxy target) |
| `mattermost_image_tag` | pinned ESR + `@sha256:` digest | Mattermost version and immutable digest; bump deliberately |
| `mattermost_image_pull_timeout` | `900` | seconds allowed for pulling missing images; a stalled registry fails the deploy instead of hanging it |
| `mattermost_push_notifications_enabled` | `true` | mobile push notifications for the official apps |
| `mattermost_push_notification_mode` | `tpns` | `tpns` (free, no SLA), `hpns` (licensed servers), or `custom` |
| `mattermost_push_notification_server` | `""` | push proxy URL, used only with the `custom` mode |
| `mattermost_base_dir` | `/opt/mattermost` | compose project and data location on the server |
| `*_mem_limit` | 2g / 1g / 256m | container memory caps sized for a 4 GB host |

SSH hardening lives in [`roles/fail2ban/defaults/main.yml`](roles/fail2ban/defaults/main.yml):

| Variable | Default | Purpose |
|---|---|---|
| `fail2ban_enabled` | `true` | set to `false` if fail2ban on the host is managed elsewhere |
| `fail2ban_maxretry` / `fail2ban_findtime` | `5` / `10m` | failed SSH auths from one IP that trigger a ban |
| `fail2ban_bantime` (+ increment/factor/maxtime) | `1h`, ×2, cap `1w` | first ban duration, doubling for repeat offenders |
| `fail2ban_ignoreip` | loopback only | IPs/CIDRs never banned (add your static IP if desired) |

`scripts/deploy-local.sh` passes the domain and the database password as extra vars
(see [Deployment](#deployment)).

### Running behind an existing reverse proxy

With `mattermost_edge_enabled: false` (the default) nothing binds 80/443. Two ways to
wire up an existing proxy on the same host:

- **Proxy runs on the host** (or with `network_mode: host`): point it at
  `http://127.0.0.1:8065` and make sure it forwards WebSocket upgrades (for Caddy: a
  plain `reverse_proxy 127.0.0.1:8065` is enough).
- **Proxy runs in a container** on its own bridge network (host loopback unreachable):
  set `mattermost_edge_external_network` to a shared external network name (script:
  `--edge-network`). The playbook creates the network if
  missing and attaches the app to it; the proxy joins the same network and targets
  `mattermost:8065`. Database traffic stays on the project's internal network.

### Host managed by another tool

If the server's own baseline (Docker Engine, fail2ban, SSH access) is owned by a
separate host-configuration tool, set `manage_host_baseline: false` (script:
`--no-baseline`). The playbook then
deploys only the Mattermost stack and leaves the host layer alone. Without it the
two tools would fight: the other removes this playbook's fail2ban drop-in, and
every deploy puts it back.

### Dry run

`scripts/deploy-local.sh --host <server> --mode check` runs the playbook with
`--check --diff` and changes nothing: it shows whether the server still matches the
repository. `--mode apply` deploys. The dry run is the default, so a bare invocation
never changes production.

## Operations

- **Upgrade Mattermost (or Postgres/Caddy)**: update the tag and `@sha256:`
  OCI index digest in `roles/mattermost/defaults/main.yml` (prefer
  [ESR versions](https://docs.mattermost.com/product-overview/release-policy.html)
  for Mattermost; resolve the index digest with e.g.
  `docker buildx imagetools inspect <image>:<tag>`), commit, and run the deploy
  script again. Compose pulls the new digest and recreates only changed
  containers.
- **Re-deploy / reconcile**: the playbook is idempotent — re-run it any time.
- **Drift check**: `scripts/deploy-local.sh --host <server> --mode check` — expected
  result is no changes.
- **Backups**: application data lives in `/opt/mattermost/volumes/`. Dump the database with
  `docker exec mattermost-postgres pg_dump -U mmuser mattermost | gzip > backup.sql.gz`
  and copy `volumes/mattermost/data` for uploaded files.
- **Logs**: `docker compose -f /opt/mattermost/docker-compose.yml logs -f mattermost`.
- **SSH bans**: `fail2ban-client status sshd` (counters), `fail2ban-client banned`
  (current bans), `fail2ban-client unban <ip>` (release one IP).

## Security model

- No secrets, hostnames, or domains in the repository — everything host-specific is
  kept out of the repository; local inventories are gitignored.
- SSH brute-force protection via fail2ban (systemd/journald backend, aggressive sshd
  jail, escalating ban times). The role only manages its own drop-in in
  `/etc/fail2ban/jail.d/` and never touches the ban database, so an existing
  fail2ban setup and accumulated bans survive re-runs; if the ban policy is managed
  by another tool, set `fail2ban_enabled: false`.
- No CI deploy credential exists: deploys run from the operator's machine with the
  operator's own SSH access and strict host-key checking, so a leaked repository
  setting or a compromised workflow cannot reach the server.
- PostgreSQL is reachable only from the compose network; the app binds to loopback
  unless the TLS edge is enabled.
- Containers run with `no-new-privileges`, PID limits, memory caps, and a read-only
  root filesystem where possible; images are pinned by immutable `sha256` digest
  (enforced both in CI/pre-commit and before deploy).
- The rendered `/opt/mattermost/.env` (contains the DB password) is `0600 root:root`.
- `gitleaks` and `detect-private-key` run in pre-commit and CI to keep credentials
  out of the history.

## Development

```bash
python3 -m pip install pre-commit
pre-commit install          # run checks on every commit
pre-commit run --all-files  # run the full suite manually
```

CI runs exactly the same suite (yamllint, ansible-lint, shellcheck, actionlint,
gitleaks, plus an Ansible syntax check).

## License

[MIT](LICENSE)
