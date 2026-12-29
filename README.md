# IBM MQ Native HA Ansible

**Version 1.0.0-rc.6 — multi-QM management candidate; not runtime-certified.**

Automates a fresh four-VM IBM MQ Native HA lab: three Ubuntu 24.04 amd64 MQ nodes and one dedicated NGINX HTTPS reverse proxy. Application connections go directly to MQ through CCDT and mTLS; NGINX serves only the web console. No Kubernetes, shared storage, CRR, RDQM, Keepalived, managed firewall, external DNS changes, or runtime Internet downloads. IBM MQ binaries are not included.

## Consolidated runbook

Start with [Complete installation and operations runbook](INSTALLATION-COMPLETE-EN.md) for IBM MQ, Prometheus, Federation and Grafana. Original documents remain available below.

## Quick start

Read [the historical fresh-install runbook](IBM-MQ-Native-HA-Ansible-Runbook-EN.md), [the installation reference](docs/INSTALLATION.md), [inventory reference](docs/INVENTORY.md), [architecture](docs/ARCHITECTURE.md), and [security policy](SECURITY.md) before deploying. Install controller Python 3.12 and approved dependencies (`requirements.txt`); for an offline controller use the wheelhouse procedure in [AIRGAP](docs/AIRGAP.md).

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt  # connected controller only
bin/run validate inventories/example
```

The example uses documentation-only IPs and DNS names under `.invalid`; do not deploy it. `replication_address` must be a resolvable DNS hostname; `ansible_host` remains the SSH/management address. Create a private environment directory **outside** this repository and edit its inventory, deployment and security inputs. Generate a fresh encrypted Vault using `bin/init-vault.py`. See the exact commands in the installation runbook. All actual addresses, frontend and backend names, credentials and package paths belong outside Git.

| Command | Scope |
|---|---|
| `bin/run validate "$INV"` | local fixtures, source scan, Ansible syntax only |
| `bin/run audit "$INV" --ask-pass --ask-become-pass` | read-only target preflight |
| `bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass` | fresh or verified checkpoint continuation; prompts for Vault |
| `bin/run controller-check "$INV" "$CFG"` | verify restored controller inputs and signed PKI state locally |
| `bin/run monitoring-node "$INV" "$NODE_MON" --ask-pass --ask-become-pass` | approved offline Node Exporter on all four targets |
| `bin/run monitoring "$INV" "$MQ_MON" --ask-pass --ask-become-pass` | role-gated MQ exporters and HTTP-SD; requires approved private vars |
| `bin/run verify "$INV" --ask-pass --ask-become-pass` | read-only Native HA, systemd, remote definitions and NGINX |
| `bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass` | backend TLS, frontend DNS/HTTPS, wrong Host/SNI/IP |
| `bin/run security "$INV" "$CFG" --ask-pass --ask-become-pass` | inspect MQSC/OAM prerequisites; separate client probes required |
| `bin/run web-failover "$INV" "$CFG" "$TARGET" --ask-pass --ask-become-pass` | approved single replica web-service outage |
| `bin/run reboot "$INV" "$TARGET" --ask-pass --ask-become-pass` | approved single lab VM reboot |
| `bin/run native-failover "$INV" "$QM" --ask-pass --ask-become-pass` | approved single active QM monitor outage |

Omit password flags only when SSH keys and sudo are already configured and verified. Do not pass passwords on command lines. Do not invoke internal tasks with tags/limits or execute `syntax-all.yml` normally. Do not adopt unrelated MQ/NGINX systems. Deploy classifies private state and verifies supported checkpoints. Preserve original State and Vault; unknown partial states stop. See [Recovery](docs/RECOVERY.md). The backup runbook covers controller replacement.

## Add an additional Native HA QM (isolated candidate)

Use [the independent add-QM runbook](docs/ADD-QUEUE-MANAGER.md) and `bash bin/add-qm.sh {plan|prepare|activate} INVENTORY_DIR PRIVATE_REQUEST.yml` for a new isolated TLS-protected Native HA group on already installed MQ nodes. This is not a clean deployment. Run the independent isolated acceptance, optional `bin/add-qm-enroll.sh` monitoring enrollment and [application provisioning](docs/ADD-QM-APPLICATION.md) stages under separate approval. Application provisioning includes DNS CCDT and mTLS with external CA signing. The core add-QM stage stays isolated. Runtime and commercial production qualification remain mandatory.

## RC7 approved scope

The approved RC7 requirements and explicit exclusions are recorded in [RC7-SCOPE](docs/RC7-SCOPE.md). Do not expand the release into independent lifecycle, capacity, audit, distributed-lock, DR or backup subsystems.

## RC6 multi-QM operations

For an installed three-node cluster, do not rerun the fresh installer. Use
[Bulk Queue Managers](docs/BULK-QUEUE-MANAGERS.md), [Web Console](docs/WEB-CONSOLE.md),
[RC5 to RC6](docs/UPGRADE-RC6.md) and
the [developer handover](docs/RC6-HANDOVER.md). The bulk controller uses explicit
private plans, deterministic port allocation and a sequential, checkpointed
workflow. External signing, unknown partial states, new web identities and
real client/UI validation remain explicit gates. There is no automatic
adoption of arbitrary runtime-created QMs or replacement of a working registration. The
opt-in [RC7 Auto Discovery and Web Reconciliation](docs/AUTO-DISCOVERY.md) phase provides local read-only
Native HA observation and policy-gated automatic Web Console remote registration; dynamic Prometheus exporter enrollment remains pending.

All supported mutation wrappers share a cluster-keyed **controller-local**
lock, even when private inventory snapshots differ; this is not distributed
coordination. Only one authorized controller/UID may operate the cluster and an
exclusive change window is required. Direct Ansible invocations and other
controllers are not covered by this lock.

## Documentation

- [Installation](docs/INSTALLATION.md), [Air-gap media and dependencies](docs/AIRGAP.md), [Inventory](docs/INVENTORY.md)
- [Architecture](docs/ARCHITECTURE.md), [PKI](docs/PKI.md), [Security](SECURITY.md)
- [Client connection](docs/CLIENT-CONNECTION.md), [Web console](docs/WEB-CONSOLE.md)
- [Monitoring installation and acceptance](docs/MONITORING.md)
- [Production qualification](docs/PRODUCTION-QUALIFICATION.md), [Add-QM application](docs/ADD-QM-APPLICATION.md)
- [RC7 execution runbook (completed stages and remaining lab acceptance)](docs/RC7-EXECUTION-RUNBOOK-EN.md)
- [Operations](docs/OPERATIONS.md), [Failover](docs/FAILOVER.md), [Backup/restore](docs/BACKUP-RESTORE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md), [Validation](docs/VALIDATION.md), [GitHub publication](docs/GITHUB.md), [Changelog](CHANGELOG.md)

## Boundaries

Supported candidate: IBM MQ 10.0 Developer lab media, default DEB installation `/opt/mqm`, data `/var/mqm`, `Installation1`, exactly three MQ hosts plus one proxy, IPv4. Historical manual lab used 10.0.0.5. Other fix packs and multiple QMs need runtime qualification; commercial licensing/CA, arbitrary drift repair, certificate rotation and full disaster recovery are not implemented. Independent local storage is mandatory. Dedicated NGINX is a web SPOF. Developer licensing is not production licensing.

Source adapted from `logical-minds-foundry/mq-resiliency-lab-for-linux`, commit `6a73329bf4341ca347e93ad6bbd650213033b1fa`. Original MIT attribution is retained in `UPSTREAM-LICENSE.txt` and `LICENSE`; IBM binaries/trademarks remain subject to IBM terms. See [Validation](docs/VALIDATION.md) for what was actually tested.

**Known RC6 limitations:** arbitrary runtime-created QMs are not automatically granted monitoring privileges; the inventory is authoritative. Underscore QM names, bulk provisioning and remote Web Console enrollment require actual MQ runtime validation; the existing FRA_FDCS authentication issue is not certified fixed. External HAProxy nodes, where present, are outside this four-VM installer and are not configured by it. See [architecture](docs/ARCHITECTURE.md) and [validation](docs/VALIDATION.md).

## Local Prometheus

The optional [local Prometheus playbook](docs/LOCAL-PROMETHEUS.md) installs a loopback-only Prometheus on each MQ node from approved offline Ubuntu packages. It follows the existing local MQ discovery service, including newly enrolled QMs. Web and Native HA settings remain unchanged.


### Existing installations

Use the [read-only existing QM audit](docs/EXISTING-QM-OBSERVATION.md) to
inspect Native HA health, application policy, Web registrations and
monitoring before planning changes to an existing site.

For existing Native HA queue managers, see the
[existing-QM Web enrollment and rollback runbook](docs/EXISTING-QM-WEB.md).
It preserves the existing application authentication method, reuses approved
trust roots, and registers the selected compatible QM on all three mqweb
nodes. External nonconforming security configurations require reviewed adoption.

## New managed bulk lifecycle (opt-in)

See [Managed bulk lifecycle with existing CA](docs/BULK-MANAGED-LIFECYCLE.md)
for a single controller command integrating approved new QM creation, App,
monitoring, roster/federation and Web enrollment. Live browser and failover
acceptance remain separate.

## Offline operations

See the [offline lifecycle runbook](docs/OPERATIONS-OFFLINE-LIFECYCLE.md) for managed new QMs, existing QM enrollment, prerequisites, validation and recovery. Live browser and failover acceptance remain separate.


### English offline runbooks

- [Installation and operations](docs/INSTALL-TO-OPERATIONS-EN.md)
- [Existing site, Web and monitoring](docs/EXISTING-SITE-WEB-MONITORING-EN.md)
- [Two QM scenarios](docs/TWO-QM-SCENARIOS-EN.md)

## Offline bundle downloader

See [Offline bundle download](docs/OFFLINE-BUNDLE-DOWNLOAD.md).

## External password-App Web security candidate

See [constrained external Web enrollment](docs/EXTERNAL-PASSWORD-APP-WEB-SECURITY.md). The constrained bootstrap creates node-local JKS from the existing CA and enrolls Web while preserving password App. Isolated Web OS identities must already exist. The combined workflow also applies MQ monitoring. Live qualification remains required.


## Site-driven existing QM workflow

Use [Existing QM Web and Monitoring Runbook](docs/EXISTING-QM-WEB-MONITORING-RUNBOOK.md) for the complete site-driven procedure. It preserves supported password or mTLS Application configurations. The workflow requires an existing compatible CMS, CA and healthy Native HA; review the runbook before changes.

## Learning guide

[IBM MQ and Kafka illustrated learning guide](docs/IBM-MQ-KAFKA-LEARNING-GUIDE-EN.md) covers messaging, syncpoint, channels, Native HA, security and production operations.
