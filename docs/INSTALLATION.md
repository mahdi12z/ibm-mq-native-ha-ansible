# Clean installation runbook

Status: RC4 candidate; do not run against unrelated MQ or NGINX hosts. The previous lab's manual CA recovery is excluded. No old certificate, password, queue or state is required or reused.

## 1. Prerequisites

- One controller with Python 3.12, Ansible, OpenSSH, `dpkg-deb`, OpenSSL, curl and sufficient space for approved media. See AIRGAP for offline dependencies.
- Four **fresh** Ubuntu 24.04 amd64 VMs. Three MQ instances on independent ext4/XFS local disks/failure domains, one dedicated NGINX proxy. Hostnames match inventory aliases. No previous MQ packages, data, NGINX config, protected deployment paths or listeners. Allocate storage and validate IOPS; preflight checks >=15 GiB per relevant filesystem, not workload sizing.
- Verify target SSH fingerprints independently and enroll known_hosts. Never disable host key checking. Use a dedicated SSH user with reviewed sudo privileges. Install `sshpass` on controller only if using password auth.
- Confirm DNS externally: frontend record points to proxy IPv4. Set each MQ replication_address to its resolvable DNS hostname, distinct from management addressing. Verify all peer DNS names from all three MQ hosts before preparing QMs; replication certificates use DNS SANs. Backend TLS name is an SNI/SAN identity and does not require resolving to one host because connections target inventory IPs. Required network paths in ARCHITECTURE; no firewall rules modified.
- Authorize exact IBM MQ Developer media and use lab only. Verify release digest against approved source. Do not assume a later fix pack is qualified.

## 2. Prepare controller and environment

From the repository root in an activated controller venv:

```bash
umask 077
read -r -p 'Absolute private environment directory (outside Git): ' ENV_DIR
[[ "$ENV_DIR" == /* && ! -e "$ENV_DIR" ]] || { echo 'STOP: new absolute path required'; exit 1; }
install -d -m 0700 "$ENV_DIR"
cp -a inventories/example "$ENV_DIR/inventory"
install -m 0600 deployment.example.yml "$ENV_DIR/deployment.yml"
install -m 0600 security.example.yml "$ENV_DIR/security-inputs.yml"
export INV="$ENV_DIR/inventory" CFG="$ENV_DIR/deployment.yml"
${EDITOR:-vi} "$INV/hosts.yml"
${EDITOR:-vi} "$INV/group_vars/all/site.yml"
${EDITOR:-vi} "$ENV_DIR/security-inputs.yml"
${EDITOR:-vi} "$CFG"
```

Replace all documentation addresses/names and paths. Set actual media digest, approved Ubuntu DEB directories, `release_security_inputs`, `release_vault_file` (e.g. `$ENV_DIR/mqweb.vault.yml` expanded in YAML), and **new non-existing** `release_state_dir`. Do not put shell variables literally inside YAML; edit actual absolute values. All approvals default false. Review OAM in SECURITY before enabling.

```bash
python bin/check_contract.py "$INV"
python bin/security_plan.py "$INV" "$ENV_DIR/security-inputs.yml"
python bin/init-vault.py "$INV" "$ENV_DIR/security-inputs.yml" "$ENV_DIR/mqweb.vault.yml"
# Verify file is encrypted and restricted without printing content.
stat -c '%a %U %n' "$ENV_DIR/mqweb.vault.yml"
ansible-vault view "$ENV_DIR/mqweb.vault.yml" >/dev/null
```

Use a new long Vault passphrase stored in an approved password manager; passwords are generated randomly, not printed. For approved local credential retrieval only, use `ansible-vault view "$ENV_DIR/mqweb.vault.yml"` in a private terminal without recording or screen sharing; do not capture its output in logs. Prefer transfer to the approved password manager. Never paste Vault contents, even encrypted, into Git. Fresh environments get fresh credentials. `init-vault.py` refuses overwrite.

## 3. Validate and audit (no target configuration changes)

```bash
bin/run validate "$INV"
bin/run audit "$INV" --ask-pass --ask-become-pass
```

Expected `clean: true` on all four hosts; audit reports dirty state without mutating. Do not treat audit exit zero as clean: examine every result. Ansible may create temporary module files during remote probes. Verify actual OS, IPs, free space and independent storage. `validate` does not test vendor binaries. Use exact local media and dependencies from AIRGAP. Confirm DNS and route reachability separately. Set the five explicit approvals to true only after reviewing scope, license, PKI and OAM:

`release_authorize_clean_install`, `mq_license_accept`, `release_lab_ca`, `release_app_oam_approved`, `release_remote_console_oam_approved`.

## 4. Deploy or continue

```bash
bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
```

Prompts: SSH, become, Vault; no CA password from an old environment. The controller checks inputs, all hosts pass clean gate, packages are installed offline, QMs created stopped, CSRs generated locally, lab roots sign, TLS imports and peer configuration complete before start. Then all instances start, quorum and roles verified, application MQSC/OAM applied only to active, listeners started, CCDT generated and validated against the installed vendor schema, web registration uses PTY + two secret prompts + readback and only mqweb restarts, then NGINX backend TLS checks and HTTPS startup. Final verified HTTPS probe is not a full acceptance certificate.

## 5. Acceptance and handover

```bash
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run security "$INV" "$CFG" --ask-pass --ask-become-pass
```

Review every result. Follow CLIENT-CONNECTION for positive/negative client tests, WEB-CONSOLE for login/authorization, FAILOVER for disruptive tests, and VALIDATION for release gates. Save sanitized results outside Git. Fail if DNS, trust, permissions or runtime checks fail. For a failed install, stop; preserve private state and audit evidence; inspect TROUBLESHOOTING. Rerun the same deploy command only with the original State and Vault; unsupported checkpoints fail closed. See RECOVERY.md. Restore clean snapshots externally only with separate authorization or allocate fresh VMs, fresh state and Vault. Existing lab remains unchanged.

## Resume after the first mqweb JKS creation failed

Use `bin/run resume-tls "$INV" "$CFG" --ask-pass --ask-become-pass` when all MQ instances were created and stopped, all MQ CMS requests were fetched, the first web JKS task failed before writing files, and NGINX was untouched. Keep the original encrypted Vault and controller state in place. The command checks this checkpoint before continuing with JKS creation and the remaining install plays. If a later stage fails, preserve its evidence and inspect that stage before attempting recovery.

## Later recovery checkpoints

- `resume-web`: signed CSRs and all server key imports are complete, but mqweb configuration stopped before services were configured. Reuses all issued certificates and the existing Vault.
- `resume-oam`: all three Native HA instances are already running and synchronized, mqweb systemd configuration exists, and the application listener and mqweb are still stopped after the OAM stage failure. Continues OAM and the remaining install stages without restarting Native HA.
- `resume-nginx`: the MQ side and remote console registration are complete and NGINX was not installed. Preserves the staged frontend key and the signed controller state. Validates backend TLS before installing the proxy. The controller uses the same inventory and deployment YAML. For older retries, move the legacy `/var/tmp/fourvm-ubuntu-debs` directory out of the way if the clean-state audit reports it, keeping it outside the active staging path.

Use `bin/run MODE "$INV" "$CFG" --ask-pass --ask-become-pass` at the matching checkpoint. Set `MODE` to the appropriate command above. Keep the original state and Vault. If the checkpoint check fails, inspect the current deployment stage before continuing.

See [Recovery](RECOVERY.md) for automatic checkpoint selection and known limits.


## Monitoring installation after base deployment

The central Prometheus/Grafana/Alertmanager stack is external. NGINX status and its exporter are installed by the base NGINX play; MQ and Node Exporter require explicit post-deployment stages. Prepare the Node Exporter DEBs with the `node` collector and the MQ exporter build bundle using [the monitoring reference](MONITORING.md) (from the repository root). Use approved Noble amd64 dependencies for each target's package state; the NGINX bundle must contain prometheus-nginx-exporter.

~~~bash
install -m 0600 monitoring-node.example.yml "$ENV_DIR/monitoring-node.yml"
install -m 0600 monitoring.example.yml "$ENV_DIR/monitoring.yml"
export NODE_MON="$ENV_DIR/monitoring-node.yml" MQ_MON="$ENV_DIR/monitoring.yml"
${EDITOR:-vi} "$NODE_MON"
${EDITOR:-vi} "$MQ_MON"
bin/run monitoring-node "$INV" "$NODE_MON" --ask-pass --ask-become-pass
bin/run monitoring "$INV" "$MQ_MON" --ask-pass --ask-become-pass
ansible-playbook -i "$INV/hosts.yml" monitoring/verify.yml -e "@$MQ_MON" --ask-pass --ask-become-pass
~~~

Set bundle paths, the cluster label, explicit unique exporter ports for multiple inventory QMs, bind addresses and the trusted Prometheus source CIDRs in private files before running. Permit remote HTTP only on protected monitoring networks with an external firewall. Discovery runs on all three MQ nodes; only an inventory-defined local Active, synchronized QM with majority quorum is advertised. This is role-aware discovery, not automatic provisioning of arbitrary new QMs. Configure DNS-based HTTP-SD URLs for all three nodes in the external Prometheus, set the actual ports and cluster labels, and include static Node Exporter and NGINX exporter targets. Validate the full central configuration with `promtool check config` and `promtool check rules` before reload. Confirm target health, one active exporter per QM, discovery health, host metrics and NGINX metrics. Run the authorized failover procedure separately and measure discovery/scrape gaps. Do not scrape NGINX stub_status directly from Prometheus.

For existing manual deployments, do not run the clean installation path. Verify healthy quorum and ownership of existing service units first; enable legacy monitoring migration only after reviewing the affected units. The monitoring add-on does not resolve MQ Web Console registration or authentication issues.

