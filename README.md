# IBM MQ Native HA Ansible

**Version 1.0.0-rc.4 — offline/recovery/monitoring integration candidate, not runtime-certified.**

Automates a fresh four-VM IBM MQ Native HA lab: three Ubuntu 24.04 amd64 MQ nodes and one dedicated NGINX HTTPS reverse proxy. Application connections go directly to MQ through CCDT and mTLS; NGINX serves only the web console. No Kubernetes, shared storage, CRR, RDQM, Keepalived, managed firewall, external DNS changes, or runtime Internet downloads. IBM MQ binaries are not included.

## Quick start

Read [the step-by-step RC3 end-to-end runbook](IBM-MQ-Native-HA-Ansible-Runbook-EN.md), [the installation reference](docs/INSTALLATION.md), [inventory reference](docs/INVENTORY.md), [architecture](docs/ARCHITECTURE.md), and [security policy](SECURITY.md) before deploying. Install controller Python 3.12 and approved dependencies (`requirements.txt`); for an offline controller use the wheelhouse procedure in [AIRGAP](docs/AIRGAP.md).

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt  # connected controller only
bin/run validate inventories/example
```

The example uses documentation-only IPs and names under `.invalid`; do not deploy it. Each MQ node must define `mq_client_connection_host` as a DNS FQDN; generated application and web CCDTs use these DNS names, not `ansible_host` IPs. `ansible_host` remains the SSH/management IP and `replication_address` remains the Native HA replication endpoint. Create a private environment directory **outside** this repository and edit its inventory, deployment and security inputs. Generate a fresh encrypted Vault using `bin/init-vault.py`. See the exact commands in the installation runbook. All actual addresses, frontend and backend names, credentials and package paths belong outside Git.

| Command | Scope |
|---|---|
| `bin/run validate "$INV"` | local fixtures, source scan, tests and Ansible syntax checks |
| `bin/run audit "$INV" --ask-pass --ask-become-pass` | read-only target preflight |
| `bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass` | fresh or verified checkpoint continuation; prompts for Vault |
| `bin/run controller-check "$INV" "$CFG"` | verify restored controller inputs and signed PKI state locally |
| `bin/run verify "$INV" --ask-pass --ask-become-pass` | read-only Native HA, systemd, remote definitions and NGINX |
| `bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass` | backend TLS, frontend DNS/HTTPS, wrong Host/SNI/IP |
| `bin/run security "$INV" "$CFG" --ask-pass --ask-become-pass` | inspect MQSC/OAM prerequisites; separate client probes required |
| `bin/run web-failover "$INV" "$CFG" "$TARGET" --ask-pass --ask-become-pass` | approved single replica web-service outage |
| `bin/run reboot "$INV" "$TARGET" --ask-pass --ask-become-pass` | approved single lab VM reboot |
| `bin/run native-failover "$INV" "$QM" --ask-pass --ask-become-pass` | approved single active QM monitor outage |
| `bin/run monitoring-stack "$INV" "$MONITORING_CONFIG" --ask-pass --ask-become-pass` | offline MQ exporter/OAM, Node Exporter, Native HA auto-discovery and NGINX stub_status |

Omit password flags only when SSH keys and sudo are already configured and verified. Do not pass passwords on command lines. Do not invoke internal tasks with tags/limits or execute `syntax-all.yml` normally. Do not adopt unrelated MQ/NGINX systems. Deploy classifies private state and verifies supported checkpoints. Preserve original State and Vault; unknown partial states stop. See [Recovery](docs/RECOVERY.md). The backup runbook covers controller replacement.

## Documentation

- [Installation](docs/INSTALLATION.md), [Air-gap media and dependencies](docs/AIRGAP.md), [Inventory](docs/INVENTORY.md)
- [Architecture](docs/ARCHITECTURE.md), [PKI](docs/PKI.md), [Security](SECURITY.md)
- [Client connection](docs/CLIENT-CONNECTION.md), [Web console](docs/WEB-CONSOLE.md), [Monitoring v2](docs/MONITORING-V2.md)
- [Operations](docs/OPERATIONS.md), [Failover](docs/FAILOVER.md), [Backup/restore](docs/BACKUP-RESTORE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md), [Validation](docs/VALIDATION.md), [GitHub publication](docs/GITHUB.md), [Changelog](CHANGELOG.md)

## Boundaries

Supported candidate: IBM MQ 10.0 Developer lab media, default DEB installation `/opt/mqm`, data `/var/mqm`, `Installation1`, exactly three MQ hosts plus one proxy, IPv4. Historical manual lab used 10.0.0.5. Other fix packs and multiple QMs need runtime qualification; commercial licensing/CA, arbitrary drift repair, certificate rotation and full disaster recovery are not implemented. Independent local storage is mandatory. Dedicated NGINX is a web SPOF. Developer licensing is not production licensing.

Source adapted from `logical-minds-foundry/mq-resiliency-lab-for-linux`, commit `6a73329bf4341ca347e93ad6bbd650213033b1fa`. Original MIT attribution is retained in `UPSTREAM-LICENSE.txt` and `LICENSE`; IBM binaries/trademarks remain subject to IBM terms. See [Validation](docs/VALIDATION.md) for what was actually tested.

The mqweb Remote Console connection error for FRA_FDCS remains unresolved and is deliberately excluded from RC4 changes. The monitoring workflow is independent of mqweb remote connection setup. Monitoring OAM is applied only to Queue Managers explicitly listed in private inventory; NGINX stub_status requires a separate NGINX Prometheus exporter before NGINX metrics are available.
