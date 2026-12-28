# IBM MQ Native HA, Prometheus and Grafana — Complete installation and operations runbook

## Start here

This is the consolidated English operator guide for the three-node Native HA
lab, one NGINX Web Console host, three existing Prometheus instances and one
Grafana host. It includes the source runbooks as appendices. Original files
remain in the repository. Commands in the main workflow take precedence over
historical examples in the appendices. Review the source version and
site-specific inputs before every change.

The recorded lab used Ubuntu 24.04 amd64 and IBM MQ Developer 10.0.0.5.
Commercial licensing, capacity, recovery, security and production acceptance
remain site responsibilities. HTTP federation and direct Grafana HTTP were
chosen for the trusted lab network. They expose data and credentials in
cleartext. No firewall or monitoring certificates are managed in this
workflow. IBM MQ's own TLS and PKI requirements remain in force.

## Contents

1. [Preparation](#preparation)
2. [Offline media](#offline-media)
3. [Fresh IBM MQ installation](#fresh-ibm-mq-installation)
4. [Monitoring and federation](#monitoring-and-federation)
5. [Grafana](#grafana)
6. [Adding QMs](#adding-qms)
7. [Acceptance and recovery](#acceptance-and-recovery)
8. [Source runbooks and full command reference](#source-runbooks)

## Preparation

Use a dedicated authorized controller. The fresh installer is for clean
machines only. Existing MQ installations use the additive workflows.
Verify SSH host keys independently, DNS, sudo permissions, independent
MQ storage and vendor licensing. Keep all private files outside Git.
Use only one authorized controller and an exclusive change window.

Set these variables to approved absolute paths in your shell. Values below
are placeholders and must be replaced with actual site paths. Do not paste
credentials into commands or logs.

~~~bash
cd /path/to/ibm-mq-native-ha-ansible
export PROJECT="$PWD"
export ENV_DIR=/absolute/private/site-directory
export INV="$ENV_DIR/inventory"
export CFG="$ENV_DIR/deployment.yml"
export PROM_CFG="$ENV_DIR/prometheus.yml"
export MON_CFG="$ENV_DIR/monitoring.yml"
export GRAFANA_CFG="$ENV_DIR/grafana.yml"
export GRAFANA_INV="$ENV_DIR/grafana-inventory.yml"
source .venv/bin/activate
umask 077
git status --short
git rev-parse HEAD
~~~

For a new controller install Python 3.12, OpenSSH, OpenSSL, curl, dpkg tools
and the approved wheelhouse. Use the offline commands in the AIRGAP appendix.
Keep SSH passwords, Vault passphrases, CA private keys and generated secrets
out of Git. The repository examples contain placeholders.

For a new site create a private directory with mode 0700 and copy
`inventories/example`, `deployment.example.yml` and
`security.example.yml` as described in the Installation appendix.
Edit the real inventory, media paths, digests and approval flags.
Initialize the encrypted Vault with `bin/init-vault.py`. Do not reuse
another site's credentials or state. Existing sites retain their state.

### Initialize a new private site

Skip initialization for an existing deployment. Create the private directory
outside the checkout and edit the example files with the approved site values.
Do not enable approval flags until the scope, license and OAM have been reviewed.

~~~bash
install -d -m 0700 "$ENV_DIR"
cp -a inventories/example "$INV"
install -m 0600 deployment.example.yml "$CFG"
install -m 0600 security.example.yml "$ENV_DIR/security-inputs.yml"
${EDITOR:-vi} "$INV/hosts.yml"
${EDITOR:-vi} "$INV/group_vars/all/site.yml"
${EDITOR:-vi} "$CFG"
${EDITOR:-vi} "$ENV_DIR/security-inputs.yml"
python bin/check_contract.py "$INV"
python bin/security_plan.py "$INV" "$ENV_DIR/security-inputs.yml"
python bin/init-vault.py "$INV" "$ENV_DIR/security-inputs.yml" "$ENV_DIR/mqweb.vault.yml"
ansible-vault view "$ENV_DIR/mqweb.vault.yml" >/dev/null
~~~

Set the absolute Vault and state paths in deployment.yml. Use a new state
directory and a new Vault passphrase for a fresh site. The Installation and
Airgap appendices describe each input and the approval flags.

## Offline media

Prepare approved IBM media, Ubuntu DEB dependency closures, Node Exporter,
MQ exporter and Grafana packages on approved connected reference systems.
Use target package status files and matching Ubuntu/architecture to resolve
dependencies. Detailed commands for media safety, package collection,
exporter builds and signed Grafana packages are in the AIRGAP, Local
Prometheus and Grafana appendices. Never download packages on targets.

~~~bash
python roles/mq_install/files/check-media.py "$MEDIA"
python roles/mq_install/files/check-media.py "$MEDIA" --extract "$EXTRACT_DIR"
python roles/mq_install/files/select-debs.py "$EXTRACT_DIR/MQServer" "$MQ_VERSION"
(cd "$PROM_DEBS" && sha256sum -c SHA256SUMS)
(cd "$GRAFANA_BUNDLE" && sha256sum -c SHA256SUMS)
python monitoring/verify-bundle.py "$ARTIFACT" "$MQ_VERSION"
~~~

Set MEDIA, EXTRACT_DIR, MQ_VERSION, PROM_DEBS, GRAFANA_BUNDLE and ARTIFACT
to the approved prepared paths first. EXTRACT_DIR must be a new path in
a private user-owned directory. Verify publisher provenance separately
from local checksums.

## Fresh IBM MQ installation

Run only on clean approved targets after reviewing all inputs. The audit
must report clean on every target. Read the Installation and Security
appendices for the required approval flags and Vault generation.

~~~bash
python bin/check_contract.py "$INV"
python bin/security_plan.py "$INV" "$ENV_DIR/security-inputs.yml"
bin/run validate "$INV"
bin/run audit "$INV" --ask-pass --ask-become-pass
bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run security "$INV" "$CFG" --ask-pass --ask-become-pass
~~~

Stop at any failed check. Preserve the original Vault and state for
supported recovery checkpoints. Never run the clean installer to add a QM.

## Monitoring and federation

Prepare the approved private Node Exporter and MQ monitoring configurations
from the repository examples. Set complete QM-to-port mappings, cluster
label, verified bundle paths and discovery settings. Enroll only approved
QMs. Use the Monitoring appendix for exporter build and installation.

~~~bash
install -m 0600 monitoring-node.example.yml "$ENV_DIR/monitoring-node.yml"
install -m 0600 monitoring.example.yml "$MON_CFG"
export NODE_MON="$ENV_DIR/monitoring-node.yml"
${EDITOR:-vi} "$NODE_MON"
${EDITOR:-vi} "$MON_CFG"
install -m 0600 prometheus.example.yml "$PROM_CFG"
${EDITOR:-vi} "$PROM_CFG"
bin/run monitoring-node "$INV" "$NODE_MON" --ask-pass --ask-become-pass
bin/run monitoring "$INV" "$MON_CFG" --ask-pass --ask-become-pass
ansible-playbook -i "$INV/hosts.yml" monitoring/verify.yml \
  -e "@$MON_CFG" --ask-pass --ask-become-pass
ansible-playbook -i "$INV/hosts.yml" prometheus.yml \
  -e "@$PROM_CFG" --ask-pass --ask-become-pass
~~~

After local Prometheus is healthy, explicitly approve network HTTP before
running federation. This restarts managed Prometheus services sequentially
and exposes their HTTP APIs on the inventory addresses. No firewall changes.

~~~bash
ansible-playbook -i "$INV/hosts.yml" federation/deploy.yml \
  -e "@$PROM_CFG" -e mq_federation_http_approved=true --syntax-check
ansible-playbook -i "$INV/hosts.yml" federation/deploy.yml \
  -e "@$PROM_CFG" -e mq_federation_http_approved=true \
  --ask-pass --ask-become-pass
~~~

Publish the authoritative roster after the complete inventory is promoted.
Set INV to that current inventory, MON_CFG to its monitoring configuration,
MQ_ROSTER_PORT to an unused loopback port and PROMTOOL to the approved
matching promtool binary. Check the rules before deployment.

~~~bash
export ROSTER_JSON="$ENV_DIR/expected-mq-roster.json"
python mq-observability/scripts/roster.py publish \
  --inventory "$INV/hosts.yml" --monitoring "$MON_CFG" --output "$ROSTER_JSON"
"$PROMTOOL" test rules mq-observability/tests/promtool.test.yml \
  mq-observability/tests/federation.test.yml
ansible-playbook -i "$INV/hosts.yml" federation/observability.yml \
  -e "@$PROM_CFG" -e "mq_roster_json=$ROSTER_JSON" \
  -e "mq_roster_port=$MQ_ROSTER_PORT" -e mq_federation_http_approved=true \
  --ask-pass --ask-become-pass
~~~

Use the Observability appendix for validation. Each Prometheus must return
expected QM and node series and valid QM states. Ordinary local-only
Prometheus playbooks can remove federation and roster references. Reapply
the managed federation/observability workflow for subsequent changes.

## Grafana

Prepare and verify the official Grafana OSS DEB and its dependency closure
on an approved connected reference system. Transfer the verified bundle
to the controller. See the Grafana appendix for download and verification.
Set GRAFANA_HOST and PRIMARY_PROM to inventory aliases and GRAFANA_BUNDLE
to the approved bundle directory. The inventory must contain the selected
host and all mq_nodes.

~~~bash
export GRAFANA_SITE="$ENV_DIR/grafana-site-$(date +%Y%m%d%H%M%S)"
python grafana/prepare.py --inventory "$INV/hosts.yml" \
  --grafana-host "$GRAFANA_HOST" --primary "$PRIMARY_PROM" \
  --bundle "$GRAFANA_BUNDLE" --prom-config "$PROM_CFG" \
  --output-dir "$GRAFANA_SITE" --network-bind
export GRAFANA_INV="$GRAFANA_SITE/inventory.yml"
export GRAFANA_CFG="$GRAFANA_SITE/config.yml"
ansible-inventory -i "$INV/hosts.yml" -i "$GRAFANA_INV" --graph
ansible-playbook -i "$INV/hosts.yml" -i "$GRAFANA_INV" \
  grafana/install.yml -e "@$GRAFANA_CFG" --syntax-check
ansible-playbook -i "$INV/hosts.yml" -i "$GRAFANA_INV" \
  grafana/install.yml -e "@$GRAFANA_CFG" --ask-pass --ask-become-pass
~~~

Confirm the exact inventory hostname when prompted. Configure a strong
administrator password before network exposure. Omit --network-bind
for loopback access. Grafana provisions nine dashboards and independent
Prometheus data sources. Dashboards use the primary datasource UID;
automatic query failover is not implemented. Verify each datasource and
dashboard in the UI. See Grafana acceptance for outstanding checks.

## Adding QMs

Set BULK to a new absolute private manifest path. Use the approved bulk workflow and a new private manifest. Preserve the
original inventory and state. Plan, review ports and CA pins, authorize,
apply, sign external CSRs and resume the same manifest. A
WAITING_FOR_PKI exit is an intentional pause.

~~~bash
cp -n bulk-qm.example.yml "$BULK"
chmod 600 "$BULK"
# Edit the private manifest and prepare its private state directory.
bash bin/bulk-qm.sh plan "$INV" "$BULK" > "$ENV_DIR/bulk-plan-review.json"
# After approval and setting authorize_add in the manifest
bash bin/bulk-qm.sh apply "$INV" "$BULK" --ask-pass --ask-become-pass
# After approved external signing, when requested
bash bin/bulk-qm.sh resume "$INV" "$BULK" --ask-pass --ask-become-pass
bash bin/bulk-qm.sh validate "$INV" "$BULK" --ask-pass --ask-become-pass
~~~

Application OAM, external signing, CCDT, Web Console registration and
monitoring enrollment are separate approved stages. Follow the Bulk,
Application and Web appendices. Promote the complete final inventory,
regenerate the roster, and rerun observability. Unknown QMs are not
automatically authorized. No dashboard edits are required for enrolled QMs.

## Acceptance and recovery

Record sanitized evidence of role placement, quorum, exporter health,
recording rules, datasource health, dashboards, Web authentication and
client messaging. Test isolated failover only under an approved window.
Preserve private state and backups on failure. Do not force a checkpoint,
delete MQ data or disable authentication. Review the Recovery, Failover,
Backup and Troubleshooting appendices before recovery actions.

## Source runbooks

The appendices preserve the source text and commands at consolidation time.
They include historical examples, old release boundaries and lab evidence.
They are reference material. Use the main workflow and current source
playbook contracts for execution. Relative links within each appendix
refer to its original source path. Original files are retained unchanged.


---

## Appendix 1 — docs/RC7-EXECUTION-RUNBOOK-EN.md

Original source `docs/RC7-EXECUTION-RUNBOOK-EN.md`.

# RC7 Execution Runbook — Completed Work and Remaining Lab Acceptance

**Branch:** \`feature/rc7-production-multi-qm\`  
**Repository:** \`https://github.com/mahdi12z/ibm-mq-native-ha-ansible\`  
**Lab profile:** Ubuntu 24.04 amd64, IBM MQ 10.0.0.5 Developer edition, three Native HA MQ nodes and one dedicated NGINX node.  
**Release status:** RC7 implementation candidate. Source CI is green; live RC7 discovery, bulk provisioning, Web reconciliation, mTLS/JKS, failover and 27+ QM capacity are not runtime-certified.

> **Safety:** The current lab has already been deployed and the HTTPS acceptance probe passed. Do not rerun \`bin/run deploy\` on this cluster. Continue with additive stages only, after the read-only checks below.

## 1. Scope and operating model

RC7 adds local read-only Native HA discovery and policy-gated Web Console remote-definition reconciliation. Existing add-QM/bulk workflows create approved QMs and prepare application, monitoring and Web prerequisites.

- Every QM has its own Active/Replica election; different QMs may be Active on different nodes.
- Discovery of an unknown QM is read-only. It does not create QMs, allocate ports, grant OAM, create certificates or enroll Web remotes.
- Only QMs explicitly enrolled through approved add-QM/bulk workflows receive monitoring and Web policies.
- Web reconciliation adds a missing approved remote definition only after health and IBM-aware preflight. It preserves exact existing definitions and refuses conflicts.
- The operation lock is controller-local, not distributed. Use one authorized controller and one exclusive change window.
- MQ application traffic remains direct through CCDT; NGINX serves only Web Console.
- Backup/restore is outside this RC7 scope.

## 2. Current execution record

### 2.1 Completed on the controller

| Item | Recorded result |
|---|---|
| Working directory | \`/root/ibm-mq-native-ha-rc6\` |
| Private environment | \`/root/ibm-mq-rc6-private\` |
| MQ media | \`/opt/ibm-mq-media/10.0.0.5-IBM-MQ-Advanced-for-Developers-UbuntuLinuxX64.tar.gz\` |
| Locally calculated media SHA-256 | \`0ea5d9ef9fc8eb39a7ee48e3ca4ba012064779c4d7d40c0f63ca4e1a276ee4f6\` |
| Safe media extraction | PASS; 335 files, 84 directories, 163 symlinks normalized |
| MQ package selection | 9 IBM MQ 10.0.0.5 DEBs selected |
| Private Vault | Created with \`bin/init-vault.py\`; mode 0600; \`ansible-vault view\` passed |
| Offline package manifests | MQ, NGINX and Node Exporter SHA256 manifests passed |
| Target reachability | Ansible ping passed on ibm01, ibm02, ibm03 and ibm-nginx |
| Target base packages | Python 3, OpenSSL, CA certificates and curl verified on all four targets |
| MQ build prerequisites | MQ runtime + SDK 10.0.0.5 installed locally on controller; license accepted; headers/library verified |
| Go toolchain | Go 1.27.5 installed under \`/opt/toolchains/go-1.27.5\`; downloaded archive checksum verified |
| MQ exporter | Built from upstream \`ibm-messaging/mq-metric-samples\` tag \`v6.0.0\`; bundle validation and local SHA256 manifest passed |
| Deployment approvals | Five clean-install/lab/OAM approval flags were enabled in the private deployment file before the recorded deployment |

The media digest above is the locally calculated digest from this session, not independent proof of IBM publisher provenance. Retain the media and verify it through the organization's approved vendor-media process.

### 2.2 Completed on the four targets

- Fresh lab deployment reached the final HTTPS acceptance probe.
- Initial DNS for \`web.mq.internal\` failed. DNS was corrected outside Ansible.
- Subsequent strict Web acceptance passed: frontend TLS, wrong Host rejection, IP rejection, wrong SNI rejection, DNS IPv4, DNS match and DNS HTTPS.
- \`QM01\` inspection showed Active on \`ibm01\`, Replicas on \`ibm02\` and \`ibm03\`, 3/3 quorum, all in sync, zero backlog and Normal HA status.
- Node Exporter was installed and active on all four nodes. \`127.0.0.1:9100/metrics\` returned metrics.
- The MQ exporter bundle is built and verified on the controller, but has not yet been deployed through the MQ monitoring playbook.

### 2.3 Prepared, not deployed

- Private monitoring config: \`$ENV_DIR/monitoring.yml\`.
- Its recorded port map contains only \`QM01: 9157\`.
- The displayed config did not contain \`monitoring_autodiscovery_enabled: true\`.
- \`bin/run monitoring ...\` has not been recorded as executed.
- RC7 autodiscovery and per-QM Web reconciliation services/timers have not been verified on targets.
- New-QM staged JKS workflow has not been run against MQ targets.
- Actual Web UI login/authorization, multi-QM, failover and 27+ QM load tests remain outstanding.

### 2.4 CI evidence

GitHub Actions run **394** passed on commit \`45857e39310b2fb9a33934ecd91fec73c9c1bbeb\`: source scan, \`bin/run validate inventories/example\`, and 191 tests across 23 unittest suites. CI did not connect to IBM MQ targets; this is source/fixture/syntax evidence only.

## 3. Re-establish the controller session

Run in the existing checkout. Do not overwrite or recreate the private environment.

\`\`\`bash
cd /root/ibm-mq-native-ha-rc6

# If this is not empty, stop and inspect before switching/pulling.
git status --short
git fetch origin
git switch feature/rc7-production-multi-qm
git pull --ff-only origin feature/rc7-production-multi-qm
git branch --show-current
git rev-parse HEAD

source .venv/bin/activate

export PROJECT="$PWD"
export ENV_DIR="/root/ibm-mq-rc6-private"
export INV="$ENV_DIR/inventory"
export CFG="$ENV_DIR/deployment.yml"
export MEDIA="/opt/ibm-mq-media/10.0.0.5-IBM-MQ-Advanced-for-Developers-UbuntuLinuxX64.tar.gz"
export MQ_VERSION="10.0.0.5"
export MQ_DEBS="/opt/ibm-mq-media/mq-ubuntu-debs"
export NGINX_DEBS="/opt/ibm-mq-media/nginx-ubuntu-debs"
export NODE_DEBS="/opt/ibm-mq-media/node-ubuntu-debs"
export MON_CFG="$ENV_DIR/monitoring.yml"
export ARTIFACT="/opt/ibm-mq-media/mq-monitoring-v6-rc6"

test -d "$INV"
test -f "$CFG"
test -f "$ENV_DIR/mqweb.vault.yml"
test -f "$MEDIA"
test -x "$ARTIFACT/mq_prometheus"
\`\`\`

If Git has local modifications, do not discard them. Inspect and preserve them before switching branches. Shell variables are session-local; re-export them after reconnecting.

Check private permissions without displaying secret contents:

\`\`\`bash
stat -c '%a %U %n' "$ENV_DIR" "$CFG" \
  "$ENV_DIR/security-inputs.yml" "$ENV_DIR/mqweb.vault.yml" "$MON_CFG"
ansible-vault view "$ENV_DIR/mqweb.vault.yml" >/dev/null
echo "Vault validation: PASS"
\`\`\`

## 4. Read-only preflight

### 4.1 Source and inventory

\`\`\`bash
test "$(git branch --show-current)" = "feature/rc7-production-multi-qm"
git status --short
bin/run validate "$INV"
ansible-inventory -i "$INV/hosts.yml" --graph
ansible -i "$INV/hosts.yml" all -m ping --ask-pass
\`\`\`

Expected: validation completes locally and all four targets return \`pong\`.

### 4.2 Native HA health

\`\`\`bash
ansible -i "$INV/hosts.yml" mq_nodes -b -m shell \
  -a 'for q in $(/opt/mqm/bin/dspmq -o all | sed -n "s/.*QMNAME(\\([^)]*\\)).*/\\1/p"); do /opt/mqm/bin/dspmq -m "$q" -o nativeha -x; done' \
  --ask-pass --ask-become-pass
\`\`\`

For every configured QM, review all three nodes. Require one Active, two Replicas, 3/3 quorum, all members in sync, zero backlog and Normal status. Stop on missing, stale, ambiguous or unhealthy output.

### 4.3 Existing services and frontend

\`\`\`bash
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
\`\`\`

The HTTPS probe does not prove browser authentication or user-role authorization.

**Do not run \`bin/run deploy\` again.** The current lab is already installed.

## 5. Deploy MQ monitoring and RC7 autodiscovery

Node Exporter is already installed. The MQ exporter bundle is built. The MQ monitoring role and RC7 discovery service remain to be deployed.

### 5.1 Verify the exporter bundle

\`\`\`bash
python monitoring/verify-bundle.py "$ARTIFACT" "$MQ_VERSION"
(cd "$ARTIFACT" && sha256sum -c SHA256SUMS)
\`\`\`

Expected: binary format verified and both \`mq_prometheus\` and \`build.json\` report \`OK\`. The manifest detects accidental corruption; it is not a publisher signature or supply-chain attestation.

### 5.2 Update the private monitoring configuration

The private config must enumerate every approved QM with a unique, stable exporter port. The current lab has only \`QM01\`; retain its current assignment. Add every future QM and its reserved port when that QM is approved.

Required RC7 settings:

\`\`\`yaml
monitoring_bundle_dir: /opt/ibm-mq-media/mq-monitoring-v6-rc6
monitoring_ports:
  QM01: 9157
monitoring_cluster: ibm-native-ha-lab
monitoring_bind_address: "127.0.0.1"
monitoring_allow_remote_http: false
monitoring_discovery_bind_address: "127.0.0.1"
monitoring_discovery_port: 9160
monitoring_discovery_allowed_cidrs: []
monitoring_discovery_proxy_exporters: false
monitoring_migrate_legacy: false
monitoring_autodiscovery_enabled: true
monitoring_autodiscovery_poll_interval: 30
\`\`\`

Preserve the other existing approved values in \`$MON_CFG\` (user/group, poll intervals, queue/channel/topic selections and online monitoring settings). Do not replace the entire file with this fragment. For multiple QMs, every name must have a unique stable port; the planner rejects missing or duplicate mappings.

Inspect the relevant values:

\`\`\`bash
grep -nE '^(monitoring_bundle_dir|monitoring_ports|monitoring_cluster|monitoring_bind_address|monitoring_allow_remote_http|monitoring_discovery_bind_address|monitoring_discovery_port|monitoring_discovery_allowed_cidrs|monitoring_discovery_proxy_exporters|monitoring_migrate_legacy|monitoring_autodiscovery_enabled|monitoring_autodiscovery_poll_interval):' "$MON_CFG"
\`\`\`

### 5.3 Deploy

Confirm the authoritative inventory contains every QM managed by this monitoring config. Then:

\`\`\`bash
bin/run monitoring "$INV" "$MON_CFG" \
  --ask-pass \
  --ask-become-pass
\`\`\`

The playbook validates all configured Native HA groups before configuring monitoring. It installs the exporter and helpers, per-QM role-gated exporter services/timers, local HTTP discovery and, only when enabled, RC7 Native HA autodiscovery.

Unknown discovered QMs are not granted OAM or automatically given an exporter port. They remain pending until enrolled through the approved add-QM/bulk workflow.

### 5.4 Verify discovery on all three MQ nodes

\`\`\`bash
ansible -i "$INV/hosts.yml" mq_nodes -b -m shell \
  -a 'systemctl is-active ibm-mq-autodiscovery.service; systemctl is-enabled ibm-mq-autodiscovery.service; systemctl is-active ibm-mq-discovery.service' \
  --ask-pass --ask-become-pass
\`\`\`

Inspect state on each node:

\`\`\`bash
sudo systemctl status ibm-mq-autodiscovery.service --no-pager
sudo journalctl -u ibm-mq-autodiscovery.service -n 100 --no-pager
sudo -u mqm python3 -c 'import json; d=json.load(open("/var/lib/ibm-mq-autodiscovery/state.json")); print(json.dumps({"node":d["node"],"observed_at_epoch":d["observed_at_epoch"],"queue_managers":[{"qmgr":q["qmgr"],"classification":q["classification"],"state":q["state"],"role":q.get("role")} for q in d["queue_managers"]],"transitions":d.get("transitions",[])},indent=2))'
\`\`\`

Each snapshot must identify the correct inventory node and current local QM role. Unknown/stale observations must remain unknown; do not hand-edit approval policies.

### 5.5 Verify exporter role and scrape

\`\`\`bash
ansible -i "$INV/hosts.yml" mq_nodes -b -m shell \
  -a 'systemctl list-units --type=service --all "ibm-mq-prometheus@*.service"; ss -lntp | grep -E ":(915[0-9]|9160|9100)\\b" || true' \
  --ask-pass --ask-become-pass
\`\`\`

For each approved QM, verify one exporter on its healthy Active only, no duplicate exporter on Replicas, Node Exporter active on all four hosts, HTTP-SD loopback-only unless an explicit scraper ACL is approved, and correct Prometheus targets/labels. Validate central Prometheus configuration with \`promtool check config\` before reload. Measure role-change scrape gaps.

## 6. Provision additional QMs using the bulk workflow

Never rerun the fresh site deployment to add another QM. Use an authoritative private inventory and a private immutable manifest outside Git.

### 6.1 Prepare the private manifest

\`\`\`bash
export BULK="$ENV_DIR/bulk-qm.yml"
umask 077
cp -n bulk-qm.example.yml "$BULK"
chmod 0600 "$BULK"
\`\`\`

Edit privately. Include every new QM, the complete existing monitoring port map, unique replication/listener/monitoring ports, independently approved replication CA SHA-256 pin, a new empty state directory mode 0700, and capacity thresholds based on measured hardware. Keep \`authorize_add: false\` until the plan is reviewed. Sample QM names, ports, max count and storage estimates in the example are illustrative only.

### 6.2 Plan and review

\`\`\`bash
bash bin/bulk-qm.sh plan "$INV" "$BULK" > "$ENV_DIR/bulk-plan-review.json"
chmod 0600 "$ENV_DIR/bulk-plan-review.json"
\`\`\`

Review all per-QM inventories, port assignments, certificate identities, log requirements, monitoring map and final inventory. Confirm no existing names, duplicate ports or collisions with SSH/Web/discovery/monitoring. A fixture accepting 27 names does not certify actual 27-QM capacity.

After formal change approval, set \`authorize_add: true\` in the private manifest.

### 6.3 Apply and resume

\`\`\`bash
bash bin/bulk-qm.sh apply "$INV" "$BULK" --ask-pass --ask-become-pass
\`\`\`

The workflow processes one QM at a time and pauses for external CA signing. Exit code 3 / \`WAITING_FOR_PKI\` is an intentional pause, not completion.

For the current QM, preserve the private state and three public CSRs. Have the approved CA sign them; verify CA pin, SAN, EKU, validity, chain and CSR/public-key match. Place only public signed certificates and public CA in the paths specified in \`docs/BULK-QUEUE-MANAGERS.md\`. Then resume the same manifest:

\`\`\`bash
bash bin/bulk-qm.sh resume "$INV" "$BULK" --ask-pass --ask-become-pass
\`\`\`

Repeat the sign/resume cycle until completion. Do not delete progress files, alter the immutable plan, replace the original inventory or rerun the fresh installer.

Validate:

\`\`\`bash
bash bin/bulk-qm.sh validate "$INV" "$BULK" --ask-pass --ask-become-pass
\`\`\`

Require full 3/3 health for every new and existing QM. This does not prove application connectivity, Web authentication or persistent-message failover.

## 7. Application, Web Console and JKS enrollment

Complete application channel/OAM and PKI prerequisites before exposing a listener or registering a Web remote.

### 7.1 Application provisioning

For each new QM, create a separate private request from \`add-qm-application.example.yml\`. Configure unique client DNS on all three MQ nodes, unique application identities and certificate DNs, separate approved application CA pins, exact channel/listener and queue settings, and minimum OAM. Keep \`authorize_application: false\` until approved.

Follow \`docs/ADD-QM-APPLICATION.md\` for prepare, external signing, activation, CCDT generation and verification. Never weaken CHLAUTH, CONNAUTH, TLS or OAM to bypass an authentication failure.

### 7.2 Generate node-local JKS and CSRs

Create a private Web request from \`add-qm-web.example.yml\`. Replace all sample values with actual approved per-QM CA/leaf SHA-256 fingerprints and the private Vault path. Do not reuse sample QM names, node aliases, CA subjects or fingerprints.

Keep the already approved add request's \`authorize_add: true\`; set \`authorize_web: true\` only after separate Web/PKI approval.

\`\`\`bash
bash bin/add-qm-web-pki.sh prepare \
  "$INV" "$ADD_REQUEST" "$WEB_REQUEST" \
  --ask-pass --ask-become-pass
\`\`\`

The private key remains on its MQ node; only public CSRs are fetched to the controller.

### 7.3 External CA signing and JKS import

Have the approved CA sign each CSR. Place only public CA and issued public leaf files in the exact bundle paths expected by the immutable Web plan. Verify the approved fingerprints independently. The controller-side validator rejects CSR/key mismatch, wrong subject, wrong chain, wrong EKU, wrong fingerprint and reused endpoint keys before the MQ-node import play.

\`\`\`bash
bash bin/add-qm-web-pki.sh import \
  "$INV" "$ADD_REQUEST" "$WEB_REQUEST" \
  --ask-pass --ask-become-pass
\`\`\`

The playbook checks expected aliases in client and trust JKS. It does not complete the separate CMS trust configuration or prove a successful authenticated Web session. Follow the remaining CMS trust and Web preflight steps in \`docs/WEB-CONSOLE.md\`.

### 7.4 Register in the official IBM MQ Web Console

After application bridge, OAM, remote-admin certificates, CMS trust and Web preflight all pass:

\`\`\`bash
bash bin/add-qm-web.sh plan "$INV" "$ADD_REQUEST" "$WEB_REQUEST"
\`\`\`

Review the plan. After approval:

\`\`\`bash
bash bin/add-qm-web.sh apply "$INV" "$ADD_REQUEST" "$WEB_REQUEST" \
  --ask-pass --ask-become-pass

bash bin/add-qm-web.sh verify "$INV" "$ADD_REQUEST" "$WEB_REQUEST" \
  --ask-pass --ask-become-pass
\`\`\`

The workflow requires healthy local discovery on all three nodes, validates the approved plan, performs IBM-aware preflight and exact readback, then creates the node-scoped Web policy, host-bound encrypted credential and per-QM reconciliation timer. It must not overwrite a conflicting remote definition.

Verify the timer/service for the exact QM (set the variable to the approved QM name):

\`\`\`bash
export QM="APPROVED_QM_NAME"
sudo systemctl status "ibm-mq-web-reconcile@$QM.timer" --no-pager
sudo journalctl -u "ibm-mq-web-reconcile@$QM.service" -n 100 --no-pager
\`\`\`

A discovered but unapproved QM remains pending. Do not create a policy by hand.

## 8. Required live acceptance

Run only in the dedicated lab with an approved change window. Record sanitized output, timestamps, exact source commit, package versions and QM/node mapping. Never run disruptive tests on production or business queues.

### 8.1 Native HA role placement

For every QM, collect \`dspmq -m <QM> -o nativeha -x\` from all three nodes. Require one Active, two Replicas, correct local identity, 3/3 quorum, in-sync members, zero backlog and Normal status. Demonstrate different QMs Active on different nodes.

### 8.2 Web Console authentication and authorization

Verify every approved QM is visible in the official Web Console. Test login/logout and administrator, read-only and regular-user roles. Verify allowed actions succeed and prohibited actions are denied. Correlate failures with the actual channel, source address, mapped non-privileged bridge identity, certificate subject/issuer and MQ/AMQ error. Never disable CHLAUTH or grant administrative MCAUSER as a workaround.

### 8.3 Monitoring and discovery

Verify one exporter per approved QM on its healthy Active only; no duplicate exporter on Replicas. Test role handover and measure scrape gap. Confirm stale/unknown observations fail closed. Confirm unapproved QMs are discovered but not granted OAM or enrolled. Enroll a new approved QM through bulk workflow and verify its unique port and scrape labels while existing QMs remain healthy.

### 8.4 Single-QM failover

Before disruption:

\`\`\`bash
bin/run verify "$INV" --ask-pass --ask-become-pass
\`\`\`

Use a dedicated empty acceptance queue and a real client to put and commit one uniquely identifiable persistent message. Record message ID and payload. Never use a business queue.

\`\`\`bash
export QM="APPROVED_QM_NAME"
bin/run native-failover "$INV" "$QM" --ask-pass --ask-become-pass
\`\`\`

The wrapper prompts for explicit \`HAFAIL\` approval and stops only the monitor-managed instance for the selected QM's verified Active. Verify that only this QM elects a new Active and unrelated QMs retain their healthy roles and quorum. The wrapper attempts to restore the original monitor in an Ansible \`always\` block; controller/host failure may still require operator recovery.

Reconnect the client, retrieve only the recorded message ID, verify the exact payload and commit, then confirm full 3/3 resynchronization. Role/quorum checks alone do not prove message durability.

### 8.5 27+ QM capacity

27-QM fixtures are not a capacity benchmark. Measure CPU, RAM, processes/threads, file descriptors, log/data IOPS and latency, disk growth, network throughput/retransmits, replication backlog, exporter overhead, Prometheus scrape duration/sample volume and failover/resynchronization behavior on the intended hardware. Set the operational maximum from measured results with reserve. Do not infer that 27+ QMs are supported just because the planner accepts 27 names.

## 9. Troubleshooting and rollback

- **DNS/HTTPS:** verify external DNS, certificate SAN, trust and NGINX-to-backend TLS. Do not weaken Host/SNI or IP rejection.
- **Exporter missing:** inspect bundle, \`ldd\`, service instance, local role and OAM. Do not manually start it on a Replica.
- **Discovery unknown/stale:** inspect service, journal and local state JSON. Unknown is not approval.
- **Web conflict:** preserve remote definition and policy; investigate exact stored fields and certificate identity. Do not delete the definition to force re-add.
- **Vault/systemd credential mismatch:** stop. Do not guess/print passwords, delete encrypted credentials or copy a node's encrypted credential to another node.
- **Bulk operation interrupted:** preserve manifest, state, CSR, signed public material and progress journal. Resume only from a verified checkpoint. Unknown/partial state requires manual investigation.
- **Failover did not restore monitor:** do not stop another QM/node. Restore only the originally approved monitor under operator control and verify every QM's role map and synchronization.

Pause only the per-QM Web timer if required:

\`\`\`bash
sudo systemctl disable --now "ibm-mq-web-reconcile@$QM.timer"
\`\`\`

Disable local discovery separately only if required:

\`\`\`bash
sudo systemctl disable --now ibm-mq-autodiscovery.service
\`\`\`

Do not automatically delete Web remotes, CCDTs, JKS/truststores, policies, encrypted credentials or discovery state. Preserve evidence. Do not stop or recreate any QM as part of this rollback.

## 10. Release completion checklist

- [ ] CI green on exact release commit.
- [ ] Independent second-engineer code/security review completed.
- [ ] Existing four-node health and HTTPS acceptance re-confirmed.
- [ ] MQ monitoring role deployed and verified on all three MQ nodes.
- [ ] RC7 autodiscovery active and validated on all three MQ nodes.
- [ ] Every configured QM has a unique exporter port and correct Active-only exporter behavior.
- [ ] Bulk new-QM workflow completed with external CA signing and no per-QM playbook edits.
- [ ] Application, OAM, client mTLS and CCDT tests passed.
- [ ] New-QM JKS import, CMS trust, Web preflight and Web registration passed.
- [ ] Official Web Console login and admin/read-only/regular role tests passed.
- [ ] Real single-QM failover passed with unrelated QMs unaffected.
- [ ] Persistent-message survival and full resynchronization verified with a real client.
- [ ] 27+ QM capacity/load test completed on intended hardware and licensed MQ edition.
- [ ] Offline deployment/recovery replay tested with approved local media.
- [ ] Sanitized evidence, rollback notes and release decision recorded.
- [ ] Only after approval, open/review the RC7 PR to \`main\`; do not merge before all release gates pass.

## 11. Supporting documentation

- \`docs/RC7-SCOPE.md\` — approved requirements and exclusions.
- \`docs/RC7-VALIDATION.md\` — implementation evidence and outstanding gates.
- \`docs/AUTO-DISCOVERY.md\` — local discovery, Web policy and reconciliation.
- \`docs/MONITORING.md\` — exporter build, install and monitoring acceptance.
- \`docs/BULK-QUEUE-MANAGERS.md\` — bulk creation and resumable CA-signing workflow.
- \`docs/ADD-QUEUE-MANAGER.md\` — isolated single-QM creation.
- \`docs/ADD-QM-APPLICATION.md\` — application identities, channel, OAM and client mTLS.
- \`docs/WEB-CONSOLE.md\` — Web remote enrollment and authentication troubleshooting.
- \`docs/PKI.md\` — trust boundaries, certificates and fingerprints.
- \`docs/FAILOVER.md\` — controlled single-QM failover.
- \`docs/PRODUCTION-QUALIFICATION.md\` — mandatory live qualification.
- \`docs/RECOVERY.md\` and \`docs/UPGRADE-RC7.md\` — recovery and rollback.

**Current decision:** the lab installation and frontend HTTPS probe are complete. Node Exporter is installed and the MQ exporter binary is built. The next actionable stage is to deploy the private monitoring config with RC7 autodiscovery enabled, then verify discovery and monitoring on all three MQ nodes. Do not claim full Multi-QM, Web Console, failover or 27+ QM production readiness until the live acceptance checklist is complete.


---

## Appendix 2 — docs/INSTALLATION.md

Original source `docs/INSTALLATION.md`.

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



---

## Appendix 3 — docs/AIRGAP.md

Original source `docs/AIRGAP.md`.

# Offline preparation

Only the controller/reference systems may contact approved repositories. Target playbooks use local verified archives, `apt-get --no-remove` with both APT source locations disabled for each invocation, no repository modification and no internet fallback. Keep APT's local archive acquisition enabled so it can resolve the absolute file paths passed to dpkg. Keep binary artifacts outside Git. Provenance matters: SHA256 detects alteration relative to approved hash; it is not publisher authentication.

## Controller

On a connected reference controller matching OS/CPU/Python 3.12, use approved Python package source and OS repositories. Download dependencies including transitive wheels; review and hash them.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
read -r -p 'Absolute wheelhouse path: ' WHEELHOUSE
mkdir -p "$WHEELHOUSE"
python -m pip download --only-binary=:all: -r requirements.txt -d "$WHEELHOUSE"
(cd "$WHEELHOUSE" && sha256sum -- *.whl > SHA256SUMS)
```

Transfer to offline controller using an approved method. Verify external trusted hash/provenance, then `cd "$WHEELHOUSE" && sha256sum -c SHA256SUMS` in a subshell. In a clean controller venv run `python -m pip install --no-index --find-links "$WHEELHOUSE" -r requirements.txt`. Capture `python -m pip freeze` outside Git. Direct pins are not a complete transitive lock; test the actual resolver, build a reviewed hash-locked wheelhouse before certification. Install controller SSH client, sshpass if needed, curl, OpenSSL and dpkg tools from approved Ubuntu packages. Only builtin Ansible modules are required; `requirements.yml` is empty deliberately.

## IBM media and OS dependencies

Obtain authorized IBM MQ Advanced for Developers Ubuntu Linux x64 media for selected release (10.0.0.5 baseline). No binary redistributed here. Verify trusted digest and archive:

```bash
read -r -p 'Approved IBM MQ archive absolute path: ' MEDIA
sha256sum "$MEDIA"
python roles/mq_install/files/check-media.py "$MEDIA"
EXTRACT_DIR="$(mktemp -d)/unpacked"
python roles/mq_install/files/check-media.py "$MEDIA" --extract "$EXTRACT_DIR"
read -r -p 'Exact MQ version: ' MQ_VERSION
python roles/mq_install/files/select-debs.py "$EXTRACT_DIR/MQServer" "$MQ_VERSION"
```

The archive validator allows reviewed internal links, including narrow IBM JRE legal alias normalization; traversal, special files, unknown/escaping links and overwrite are refused. Base packages: runtime, server, java, jre, gskit, web, sdk, client, samples. Optional MFT/AMS/AMQP/XR and MQ Explorer not installed by this candidate; MQ Explorer is separate client software. IBM licenses still apply.

Use a matching clean Ubuntu 24.04 reference image with trusted signed APT indices and `bin/collect-ubuntu-debs`. On that reference as root, with the approved media already extracted and repo source available:

```bash
set -euo pipefail
read -r -p 'New absolute MQ dependency directory: ' MQ_DEBS
read -r -p 'New absolute NGINX dependency directory: ' NGINX_DEBS
selected="$(python roles/mq_install/files/select-debs.py "$EXTRACT_DIR/MQServer" "$MQ_VERSION")"
mapfile -t SELECTED < <(printf '%s' "$selected" | python -c 'import json,sys; print("\n".join(json.load(sys.stdin)))')
test "${#SELECTED[@]}" -eq 9
bin/collect-ubuntu-debs mq "$MQ_DEBS" "${SELECTED[@]}"
bin/collect-ubuntu-debs nginx "$NGINX_DEBS"
read -r -p 'New absolute Node Exporter dependency directory: ' NODE_DEBS
bin/collect-ubuntu-debs node "$NODE_DEBS"
```

Helper downloads only, removes copied IBM DEBs from the OS bundle, creates SHA256SUMS. APT resolution on a dirty or already-installed reference may omit needed dependencies. Simulate exact local install on clean offline clone of each target image and record complete dependency closure. Do not add a network fallback. Configure media/digest and bundle paths in deployment config. A mismatch stops the workflow; do not bypass archive, digest or package-version checks.

## Target-aware resolution (RC3)

Fetch each approved target's /var/lib/dpkg/status using Ansible fetch before building its bundle. Resolve on Ubuntu 24.04 amd64 with the approved Noble indices, even if the physical download machine is 22.04 (use a Noble VM/container). Pass `--status-file /absolute/path/to/status` after the destination and before the selected IBM package paths. Build per-target bundles, merge DEBs by filename only when identical, regenerate SHA256SUMS and test on exact target images. The target uses a private, digest-verified file-only APT index, installs missing roots instead of forcing all archives, rejects removal/downgrade, and never enables a network repository. The approved IBM media is installed using that same dependency resolver. Source manifests are not a validation gate; media and DEB checksums remain required.


---

## Appendix 4 — docs/INVENTORY.md

Original source `docs/INVENTORY.md`.

# Inventory and variables

Copy `inventories/example/` to a new private environment directory. Its two required files are `hosts.yml` and `group_vars/all/site.yml`. Only `mq_nodes` (exactly 3) and `nginx_nodes` (exactly 1) are allowed. Each alias equals actual OS hostname; all IPv4 addresses unique. Each MQ node has `ansible_host` (management and app/web address) and `replication_address` (DNS hostname used by `NativeHAInstance.ReplicationAddress`; IP literals are rejected). The replication hostname must resolve from all three MQ nodes before QM creation. Keep DNS names and management IPs separate; DNS is not written to external DNS by this project. Global `ansible_user`/`ansible_port` are the SSH settings. No credentials in inventory. Use SSH agent or interactive passwords. No inventory plugins or arbitrary extra vars.

| Site variable | Meaning |
|---|---|
| `nginx_public_fqdn` | actual externally managed web name; frontend SAN |
| `mqweb_backend_tls_name` | common backend SAN and upstream TLS SNI; distinct from frontend |
| `nginx_https_port`, `mqweb_port` | HTTPS ports, unique under conservative global allocation |
| `nginx_status_bind_address`, `nginx_status_port`, `nginx_status_path`, `nginx_status_allowed_cidrs` | NGINX stub_status listener; default 0.0.0.0:18080 with loopback-only allowlist |
| `nginx_exporter_bind_address`, `nginx_exporter_port` | NGINX exporter listener; default 0.0.0.0:9113, restrict via external firewall |
| `mq_queue_managers` | list of objects with `name` (A-Z then uppercase letters, digits or underscore, <=48), `replication_port`, `listener_port`, `log_file_pages`, `log_primary`, `log_secondary` |
| `mq_version` | exact 10.0.x.y DEB version; only lab history on 10.0.0.5; certify any other release |
| `mq_install_path`, `mq_data_root`, `mq_installation` | default `/opt/mqm`, `/var/mqm`, `Installation1`; intentionally restricted pending custom-layout validation |
| `mq_nofile` | integer >=10240; file descriptor limits |
| `mq_license_profile` | `developer_lab` only |
| `mq_storage_mode`, `mq_client_route` | fixed `independent_local`, `direct_ccdt` |
| `nginx_domain_only`, `nginx_verify_backend_tls`, `mq_replication_tls_required`, `mq_application_mtls_required`, `mq_first_start_requires_tls`, `mq_independent_private_keys`, `site_offline_required` | must be true |
| `nginx_allow_ip_frontend`, `site_deployment_ready` | must be false; legacy safety guard, not deploy authorization |

MQ ports >=1024. Use globally distinct configured ports including SSH/web; per-QM log sizes/counts positive. Actual file paths are fixed vendor layout; controller paths are configurable. The 3 internal bridge service users `mqrweb1`..`mqrweb3` are reserved implementation identities derived from sorted node aliases, not existing operator accounts. Each environment must supply fresh identities and Vault. Multiple QMs are represented and fixture-tested; full runtime test pending. One configured `release_lab_queue` name is applied separately to each QM.

`deployment.example.yml` documents every required config key: exact media path/digest, two dependency bundles, fresh state directory, security input and vault paths, lab queue, `mq_environment: lab`, five approval flags. Use absolute paths without spaces or shell interpolation. `security.example.yml` defines approved `web_accounts` (`name`, `role`), `client_identities` (`name`, `queue_manager`, exact `certificate_dn: CN=<name>`), and mandatory unmanaged firewall + empty CIDR lists. Account names are restricted to <=12 lowercase letters/digits/underscore/hyphen and not reserved admin/service names. No passwords in security inputs. A distinct identity is required per QM. Fresh encrypted Vault contains three mappings: `mqweb_account_passwords`, `mqweb_keystore_passwords`, `mqweb_aes_keys`; generated by `bin/init-vault.py` and checked against inventory.

### Client DNS endpoints

Set `mq_client_connection_host` to a unique DNS FQDN on **all three** MQ inventory hosts to generate application and web CCDTs with DNS, not management IPs. The full-install app certificate plan adds these names to DNS SANs. Legacy inventories without this key retain the existing IP behavior for compatibility; do not silently regenerate existing signed PKI or overwrite existing CCDTs. Migrate DNS/PKI with a separate approved change. Replication DNS and SSH management IP remain independent.


---

## Appendix 5 — docs/ARCHITECTURE.md

Original source `docs/ARCHITECTURE.md`.

# Architecture

```mermaid
flowchart TD
  C[Ansible controller] -. SSH / configuration .-> M1[MQ node 1]
  C -. SSH / configuration .-> M2[MQ node 2]
  C -. SSH / configuration .-> M3[MQ node 3]
  C -. SSH / configuration .-> N[Dedicated NGINX]
  W[Browser] -->|HTTPS / frontend CA| N
  N -->|HTTPS / backend CA| M1
  N -->|HTTPS / backend CA| M2
  N -->|HTTPS / backend CA| M3
  M1 <-->|Native HA TLS| M2
  M2 <-->|Native HA TLS| M3
  M3 <-->|Native HA TLS| M1
  A[Application CCDT / mTLS] --> M1
  A --> M2
  A --> M3
```

Each QM has one active and two replicas; roles can change independently per QM. No shared disk; quorum requires two of three members. MQ application connects directly to active via supported client reconnect behavior; proxy is not in this data path. Each mqweb uses a distinct remote-console client identity and dedicated CCDT to access active QM. Session affinity does not replicate login sessions. NGINX failure affects the central web entry only; no secondary proxy by design.

| Flow | Default port (inventory variable) |
|---|---|
| Controller → all VMs | SSH 22 (`ansible_port`) |
| Browser → NGINX | 443 (`nginx_https_port`) |
| NGINX → all mqweb | 9443 (`mqweb_port`) |
| MQ peer ↔ peer | per QM `replication_port`, example 9501; peer identities are inventory DNS names |
| MQ client and all mqweb → MQ nodes | per QM `listener_port`, example 14101 |
| Prometheus → MQ HTTP discovery | `monitoring_discovery_port`, default 9160 |
| Prometheus → MQ exporter | per-QM `monitoring_ports` (example 9157/9158) |
| Prometheus → Node Exporter | TCP 9100 |
| Prometheus → NGINX exporter | TCP 9113; local NGINX status source TCP 18080 |

Network team owns reachability and restrictions; no rule, CIDR or DNS is installed automatically. Domain-only means validated TLS SNI and Host header, not proof of DNS-origin access or network isolation. Direct backend reachability remains governed by external security policy. Independent failure domains must be verified outside Ansible.
 
## Monitoring and role ownership

```mermaid
flowchart LR
  P[External central Prometheus] -->|HTTP-SD and health| D1[MQ node 1 discovery]
  P -->|HTTP-SD and health| D2[MQ node 2 discovery]
  P -->|HTTP-SD and health| D3[MQ node 3 discovery]
  D1 -->|read-only dspmq| Q1[Local QM state]
  D2 -->|read-only dspmq| Q2[Local QM state]
  D3 -->|read-only dspmq| Q3[Local QM state]
  P -->|discovered per-QM target| E[Exporter on current Active]
  P -->|static host scrape| NE[Node Exporter on MQ and NGINX hosts]
  P -->|static scrape| NG[NGINX exporter]
  NG -->|loopback stub_status| N[NGINX]
  P --> G[Grafana / Alertmanager]
```

- Native HA alone owns election and replication. The timer for each configured QM controls its local exporter, while the independent read-only HTTP-SD service reports local role and quorum; neither moves the active instance. Failover produces bounded-by-observation scrape gaps, not a zero-loss guarantee.
- Inventory, private deployment configuration and private monitoring vars define topology, DNS, paths, port allocation, cluster labels and CIDRs. Sample addresses, labels and port defaults are examples, not site-specific constants. The default vendor installation layout, three-member topology, one NGINX and IPv4 contract are deliberate supported-scope constraints.
- ReplicationAddress uses peer DNS and replication certificates use DNS SANs. SSH, application CCDT and NGINX upstream connections use inventory management addresses under the current contract; these are not all converted to DNS. DNS is not provisioned by this installer.
- Prometheus must reach discovery, host and active exporter endpoints through external firewall policy. NGINX status is an exporter-local source; only the NGINX exporter needs remote scraping. HTTP monitoring requires a trusted isolated network or an externally managed protected transport.
- The two HAProxy hosts discussed in operational monitoring are external to this four-VM source tree. No HAProxy installation, VIP, or HAProxy-to-MQ data path is implemented here; their actual routing, exporter configuration and availability are not verified by this PR. Do not silently substitute HAProxy for direct application CCDT.
- The current web remote-QM configuration is retained, not newly certified. FRA_FDCS web registration/authentication and automatic registration of newly created QMs are open work. Inventory and several validators still reject underscores in QM names; parser fixtures alone do not establish end-to-end support.
- Monitoring configuration and Prometheus scrape/rules samples are separate from base deployment. No central Prometheus instance or external firewall is installed. See [monitoring](MONITORING.md), [installation](INSTALLATION.md) and [validation](VALIDATION.md).

## RC6 multi-QM management plane (candidate)

The data path, three independent Native HA instances per QM, NGINX-only web
routing, and per-domain trust model are unchanged. The controller adds a serial
bulk orchestration layer around the existing isolated single-QM workflow:

- Private batch manifest -> deterministic port plan and successive immutable
  inventory snapshots -> prepare, external signing, activate, health.
- Optional approved enrollment stages reuse the application/monitoring paths
  and a dedicated additive IBM Web Console registration workflow with stable
  all-three-node DNS CCDT. Separate approved bridge and JKS prerequisites
  remain necessary. An exact registration readback is not an authenticated
  browser session.
- Supported mutation wrappers on one controller/UID share an operation lock
  derived from the three MQ management IPs. The lock does not coordinate
  independent controllers, direct MQ commands or humans.
- The HTTP-SD service reads fresh per-QM atomic role snapshots to avoid a full
  vendor CLI poll on each request. Exporter state depends on healthy local
  Active status. Use [Monitoring](MONITORING.md) to qualify actual visibility
  and scrape gap after failover.
- Capacity estimation uses explicit operator-observed per-QM measurements;
  every host must be sized as a possible Active survivor. No 27-QM workload
  certification is implied by source testing.

See [bulk provisioning](BULK-QUEUE-MANAGERS.md), [capacity planning](CAPACITY-PLANNING.md)
and [RC6 handover](RC6-HANDOVER.md). Backup/DR and automated in-place certificate
rotation are not implemented. No new proxy or shared storage is introduced.


## RC7 Native HA discovery and Web Console reconciliation

RC7 adds a separate opt-in, read-only local discovery agent on each MQ node. It enumerates each local queue manager independently and records Native HA role, member, quorum and health evidence in an atomic state snapshot. Node identity is supplied by the Ansible inventory; it is not inferred from DNS. The discovery agent does not change MQ runtime state.

For Web Console enrollment, the existing all-node Web apply workflow creates a root-owned node-scoped policy only after the approved plan, PKI prerequisites, preflight and remote-definition readback succeed. A per-QM systemd timer uses a host-bound encrypted credential and the existing IBM-aware helpers to verify the local state and add only a missing remote definition. Existing exact definitions and MQ application configuration are preserved. Dynamic Prometheus exporter enrollment is not part of this phase; see [AUTO-DISCOVERY.md](AUTO-DISCOVERY.md).


---

## Appendix 6 — docs/PKI.md

Original source `docs/PKI.md`.

# PKI and trust boundaries

For one QM the controller generates six independent direct-root trust anchors: web-frontend, web-backend, replication-QM, application-server-QM, application-client-QM and remote-admin-QM. Fourteen leaf endpoints for one client: frontend 1, web backend 3, replication 3, app server 3, remote-admin clients 3, app client 1. RSA >=3072, SHA256, CA BasicConstraints and key usage, leaf SAN/EKU and CSR public-key matching checked. Frontend DNS SAN from inventory; backend common DNS SAN plus node name/address; Native HA replication leaf SAN uses the inventory `replication_address` DNS hostname (no replication IP SAN). Application endpoint SAN uses the node identity and configured application address. Client leaves use clientAuth and exact certificate CN. No reuse of former lab CA or passphrase.

New lab CAs and all signed endpoint certificates are valid for ten calendar years from their X.509 start date, with a five-minute clock-skew allowance at issuance. Each leaf shares its issuer’s validity window. A February 29 start expires on February 28 in the tenth year. This policy applies to the private lab PKI. Existing installs retain their original certificates and expiry dates.

Controller state contains `plan.json`, `csr/`, `bundle/ca/`, `bundle/issued/`, `ca-private/`, `client-private/`, CA pins and CCDT. Only signed public material goes back to servers. Client private key delivery must use an authenticated protected channel or secret manager. Public trust roots may be distributed after independent fingerprint verification. NGINX stores separate frontend/backend roots under `/etc/fourvm-nginx-tls`; MQ per-QM CMS repositories are under `/var/mqm/qmgrs/<QM>/ssl/`. JKS on each mqweb node. Restrict key/stash permissions and back up encrypted. Renewal/rotation is **not** automated; never rerun fresh installer to rotate a certificate. Prepare a reviewed maintenance/rotation plan, including trust overlap and rollback, before expiry.

Public-only checks (from controller with actual environment paths):

```bash
STATE=$(python -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["release_state_dir"])' "$CFG")
python bin/pki_policy.py "$STATE/bundle" --inventory "$INV" --security "$ENV_DIR/security-inputs.yml"
python bin/csr_policy.py "$STATE/csr" --inventory "$INV" --security "$ENV_DIR/security-inputs.yml" --bundle "$STATE/bundle" --pins "$STATE/ca-pins.json"
openssl x509 -in "$STATE/bundle/ca/web-frontend.crt" -noout -subject -issuer -dates -fingerprint -sha256
```

Pins generated during initial sign detect later drift but are not independent third-party CA approval. Confirm organizational CA policy separately.

## RC6 public certificate expiry report

Maintain an explicit private YAML mapping of safe labels to canonical absolute
paths of **public PEM certificates or PEM certificate bundles** for all approved
replication, application, web and remote-admin trust domains. Use public
certificates extracted through supported tooling, not private keys, JKS or CMS
files. The controller reads the supplied copies, not the live TLS endpoint.

```bash
python bin/cert_expiry.py "$PRIVATE_PUBLIC_CERT_MANIFEST" --warn-days "$WARN_DAYS"
```

Exit 0 = valid outside warning window, 1 = approaching expiry, 2 = invalid,
expired, or malformed input. The earliest expiry in each PEM bundle is reported;
no key bytes or secrets are printed. Schedule with the organization's private
monitoring system if desired. This does not verify signature chains, whether
live processes have loaded the same certificate, or automatically rotate
certificates. Existing PKI policy verification remains mandatory.

For rotation qualify a new CA/leaf set separately; record current fingerprints
and trust topology, validate new SAN/EKU/chain/keys and overlap trust where
supported. Use an approved staged maintenance window; do not overwrite existing
private keys or remove a trusted CA before all peers and clients are verified.
Validate one QM and endpoint group first, monitor actual TLS/replication and
restore previous verified trust/keys through the approved procedure if needed.
Automated in-place rotation is out of this candidate until tested.


---

## Appendix 7 — SECURITY.md

Original source `SECURITY.md`.

# Security policy (RC2)

Developer lab scope only. No raw passwords, Vault, keys, certificate bundles, operational inventory, runtime state, media or logs in Git. Strong new Vault passphrase; password manager and restricted backups. `no_log` protects credential-handling Ansible tasks; do not enable debug, callback dumps, shell tracing or Ansible log path. Secrets in process environments/files remain accessible to privileged OS accounts; isolate controller and service accounts. Baseline regex scanner is not a comprehensive secret scanner; use independent secret scanning before publication and review staged content. Report security issues privately to the repository owner.

TLS required before first QM start. Independent per-endpoint private keys; separate replication, application-server, application-client, remote-admin, web-backend, web-frontend trust domains. NGINX verifies backend CA and hostname; valid frontend name and SNI required. No disabling CHLAUTH, no `MCAUSER(mqm)`, no IP allowlists or firewall modifications. Address wildcard NOACCESS is authentication default deny; exact certificate DN + issuer mapping authorizes approved identities. Application grant: QM connect/inquire + named queue put/get/browse/inquire, never admin. Dedicated locked bridge service users receive sensitive minimum console OAM (`+altusr`, `+setall`, SYSTEM command and reply objects, limited named test queue administration); review and approve explicitly. No arbitrary production object CRUD guarantee. Web admin/read-only/user roles need actual positive/negative UI tests. MQWebUser OAM limited to approved test queue; default CONNAUTH behavior must be validated, not disabled to fix a test.

CA and client private PEM keys remain in protected controller state (directory 0700/files 0600); lab CA keys are **not encrypted at rest by the application**. Use encrypted storage and restricted backup. External/offline CA signing, intermediate chain support, revocation and renewal workflow require separate implementation and certification. Service private keys remain on target (CMS stash/JKS/PEM); public CSRs only fetched. Never distribute CA keys. See PKI and BACKUP-RESTORE. A commercial deployment needs approved IBM licensing, organizational PKI, hardened network and a new authorization review.

## RC6 security review

The RC6 controller uses the same private inventory/Vault separation and explicit
PKI approvals. New bulk inputs and checkpoints are private and immutable.
The controller lock is local, not a distributed security boundary. Do not run
unsupported direct playbook invocations or unapproved simultaneous operations.
The additive web workflow checks independent trust-domain pins and refuses
conflicting definition/credentials; it never disables CHLAUTH/CONNAUTH or
overwrites an existing registration. Browser authentication is separate from
the mqweb service connection; never grant mqm just to make a connection pass.

The controller cryptography pin is updated from 46.0.4 to 50.0.0 after a known
vulnerability audit; build a new approved wheelhouse and repeat dependency
audit in your connected packaging environment. Audit results are point-in-time
for the tested dependency set, not a proof of absence of all vulnerabilities.
See [RC6 validation](docs/RC6-VALIDATION.md) for static-scan review and actual
test evidence. Public-certificate validity reports do not replace validation
of active trust stores or a reviewed rotation procedure.


---

## Appendix 8 — docs/MONITORING.md

Original source `docs/MONITORING.md`.

# Native IBM MQ monitoring — independent add-on

**Status:** automation candidate. The repository contains per-QM role-gated MQ exporters, a local HTTP service-discovery agent, Node Exporter support, and NGINX stub_status/exporter configuration. Manual MQ exporter metrics were observed in the lab; automated three-node discovery, exporter failover, NGINX scrape and alert delivery still require runtime acceptance. Do not treat this branch as production-qualified until acceptance passes.

## Architecture

```mermaid
flowchart TD
  A[MQ Native HA active] -->|local bindings / mqmetrics| E[mq_prometheus :configured per-QM port]
  B[MQ replica 1] --> C[Local role collector]
  D[MQ replica 2] --> C
  A --> C
  C -->|atomic textfile on each node| N[Node Exporter :9100 on each node]
  C -->|local systemd start/stop| E
  E --> P[Existing central Prometheus]
  N --> P
  P --> G[Grafana]
  P --> R[Alertmanager]
```

All three MQ nodes receive identical binary and configuration; local role decides which exporter runs. This is not a new MQ HA mechanism. MQ alone controls active election. Root runs a narrowly scoped timer; it invokes dspmq as mqm and starts/stops only the monitoring unit. The network-facing MQ exporter uses a locked non-mqm service identity. Each inventory QM has its own role-gated exporter and timer (15 seconds after the previous invocation completes, plus up to five seconds of randomized delay). Actual refresh timing, scrape overlap and gaps must be measured under load. No additional MQ channel, listener, certificate, password, Docker, MQ restart, clean deploy, CA rotation or PKI changes. The HTTP metrics endpoint is a separate TCP endpoint.

## Scope and compatibility

Existing healthy three-node Native HA groups, one or multiple queue managers, Ubuntu 24.04 amd64, same exact configured MQ release and installation path. Existing inventory group mq_nodes and mq_queue_managers are authoritative. Each enrolled QM must have a unique stable exporter port, supplied explicitly in `monitoring_ports` even for one QM. Empty maps no longer implicitly assume a port. Record actual approved existing ports before enrollment; never renumber an exporter as part of Add-QM. For new QMs, use the existing inventory/monitoring enrollment workflow; discovery does not grant privileges to arbitrary unregistered QMs. The default configuration follows the tested manual lab except keepRunning=false and role-gated systemd, to prevent replica reconnect storms. Optional Node Exporter includes nginx_nodes for host metrics. The NGINX playbook also installs the Noble NGINX exporter from the offline dependency bundle and configures stub_status. Certificate probes, security log collection, synthetic application transactions and a full Grafana dashboard remain separate follow-on work.

## 1. Prepare online build host

Use matching Ubuntu Noble amd64 and MQ SDK (headers and threaded local library). On the lab build machine the successful Go version was 1.27.4. Obtain an approved Go distribution and verify its SHA256 against https://go.dev/dl/; install it in a private directory and export PATH. Do not install compilers on offline runtime hosts. On build host only:

```bash
sudo apt-get update
sudo apt-get -s --no-remove install git gcc build-essential curl ca-certificates
sudo apt-get install -y --no-remove git gcc build-essential curl ca-certificates
go version
gcc --version
test -r /opt/mqm/inc/cmqc.h
test -r /opt/mqm/lib64/libmqm_r.so
```

Clone this branch on the build/controller host (or transfer its approved source archive into airgap):

```bash
read -r -p 'Approved source ref: ' SOURCE_REF
read -r -p 'Approved repository URL: ' REPO_URL
git clone --branch "$SOURCE_REF" "$REPO_URL"
cd ibm-mq-native-ha-ansible
export ARTIFACT="$HOME/approved-mq-monitoring-v6"
bash monitoring/build-native.sh "$ARTIFACT" /opt/mqm 10.0.0.5
python3 monitoring/verify-bundle.py "$ARTIFACT" 10.0.0.5
```

Builder uses upstream v6.0.0, records resolved commit, Go version and MQ version, checks dynamic libraries, generates a manifest. Review the upstream commit and build metadata through your trusted media approval process. Checksums detect corruption, not provenance or tampering by a party replacing the entire bundle. Transfer only the approved bundle to the offline controller; never commit binaries or runtime data. Existing manually built binary can be reused only with independently verified source commit, Go/MQ version and generated build.json matching the verifier schema. Prefer rebuilding once for provenance.

## 2. Controller configuration and preflight

Use the existing project virtualenv and controller requirements.txt. Copy monitoring.example.yml outside git and set monitoring_bundle_dir to the absolute approved directory on the controller. Set MQ version, path and queue manager through existing inventory. Keep SSH host checking enabled and ensure sudo/become works. No secrets in these files. Existing user mqmetrics is adopted only if it is already a dedicated unprivileged system account with the expected group and shell.

```bash
export INV=/absolute/path/to/existing/inventory
export MON=/absolute/path/to/private/monitoring.yml
cp monitoring.example.yml "$MON"
# Edit MON: set monitoring_bundle_dir and monitoring_ports for every inventory QM.
ansible-inventory -i "$INV" --graph
ansible-playbook -i "$INV" monitoring.yml -e "@$MON" --syntax-check
bash monitoring/validate.sh
ansible-playbook -i "$INV" monitoring.yml -e "@$MON" --ask-pass --ask-become-pass
```

Omit password flags if SSH keys and approved sudo are configured. Do not use --limit or --check for deployment. All three MQ nodes are mandatory. The playbook checks current healthy quorum, stages accounts/files, rechecks role and configures OAM and MONQ/MONCHL only on the current active. OAM adds missing rights; existing permissions are not revoked. Group identity is shared by name across the hosts; verify effective permissions after failover. STATMQI, STATINT, compression and CONNAUTH remain unchanged. Set monitoring_manage_oam or monitoring_enable_online false if a separate change process owns those settings. The configuration helper checks the configured AUTHINFO CHCKLOCL before OAM changes. Required local password authentication is not supported by this passwordless configuration. If required, abort; do not weaken security policy.

## 3. Verification and repeated execution

```bash
ansible-playbook -i "$INV" monitoring/verify.yml -e "@$MON" --ask-pass --ask-become-pass
ansible-playbook -i "$INV" monitoring.yml -e "@$MON" --ask-pass --ask-become-pass
```

On each MQ node:
```bash
QM=QM01 # Change to an enrolled queue manager.
sudo systemctl status "ibm-mq-monitoring@$QM.timer" --no-pager
sudo journalctl -u "ibm-mq-monitoring@$QM.service" -n 50 --no-pager
cat "/var/lib/ibm-mq-monitoring/textfile/ibm_mq_nativeha_$QM.prom"
sudo -u mqm /opt/mqm/bin/dspmq -m "$QM" -o nativeha -x
sudo systemctl is-active "ibm-mq-prometheus@$QM.service"
```

On active only:
```bash
sudo systemctl status "ibm-mq-prometheus@$QM.service" --no-pager
sudo journalctl -u "ibm-mq-prometheus@$QM.service" -n 50 --no-pager
sudo -u mqm /opt/mqm/bin/dspmqaut -m QM01 -t qmgr -p mqmetrics
sudo -u mqm /opt/mqm/bin/dspmqaut -m QM01 -t queue -n LAB.TEST -p mqmetrics
umask 077
curl -fsS http://127.0.0.1:9157/metrics > "$HOME/ibmmq-metrics.txt"
grep -c '^# TYPE ibmmq_' "$HOME/ibmmq-metrics.txt"
```

Do not scrape in rapid succession. The upstream exporter resets publication vectors during each Collect; closely spaced scrapes may return only object-status metrics. Use a single scraper at 30s initially; validate publication freshness over several minutes. Do not require exactly 214 families on other workloads. Check actual metrics after workload changes. If zero/absent metrics persist, inspect logs, publication intervals, OAM and local role. Avoid automatic destructive reset of MQ stats.

## 4. Optional Node Exporter (required for central HA textfile scraping)

On an online Ubuntu Noble amd64 host, collect approved prometheus-node-exporter DEBs with complete missing dependency closure for each target's installed package state. Existing bin/collect-ubuntu-debs and docs/AIRGAP.md document the offline workflow; consult its --help. Use a dedicated approved directory containing only the package archives and SHA256SUMS. Do not reuse the MQ package directory blindly. The add-on reuses the repository private-file APT installer, with no network sources, no removals or downgrades. Review package provenance and possible upgrades. The node override explicitly sets Node Exporter command line; if already managed elsewhere, review its current options before running this playbook.

```bash
cp monitoring-node.example.yml /absolute/private/node-monitoring.yml
# Edit monitoring_node_deb_dir and binding policy.
ansible-playbook -i "$INV" monitoring-node.yml -e @/absolute/private/node-monitoring.yml --ask-pass --ask-become-pass
```

The optional play targets all MQ and NGINX hosts. No Docker. Node Exporter reads atomic textfiles on MQ hosts.

## 5. Central Prometheus

Local loopback is the default for both exporters. Before opening the endpoints, restrict inbound TCP on the approved per-QM exporter ports and the configured Node Exporter port (default 9100) to the trusted central scraper IP(s) using the existing firewall. Set monitoring_bind_address and monitoring_node_bind to approved private bind addresses (per-host extra vars/inventory if needed; example file extra-vars overrides host vars). Explicitly set the respective allow_remote_http flag. This implementation uses HTTP and is not appropriate for untrusted networks without a protected transport. Use an existing authenticated TLS proxy if required; not deployed by this add-on. Reapply the relevant playbook after approving access. Do not expose publicly.

Merge monitoring/prometheus.example.yml and monitoring/alerts.example.yml into central Prometheus configuration; replace example addresses and cluster label. Run promtool check config and promtool check rules before reloading. The replicas' MQ exporter endpoints are intentionally down; alert on aggregate active reachability, not each individual MQ target. Node Exporter should be reachable on every target. Keep the existing Grafana/Alertmanager installation independent.

Verified v6 metric examples: ibmmq_channel_cur_inst repeats total count per channel connection; use max by(cluster,qmgr,channel), not sum. ibmmq_nha_log_file_system_free_space_bytes represented percentage 84.61 in the observed lab despite its suffix. Validate units against the actual MQ version. For PUT/GET throughput verify counters over time before applying rate. Alert examples are starting thresholds, not workload-calibrated. If all collector series disappear, node up alerts must fire; add inventory-aware missing-series alerts in central monitoring.

## 6. Failover acceptance (planned maintenance only)

Record the current role on every node, verify three synchronized members, and use the repository's existing approved native-failover procedure (docs/FAILOVER.md). Do not invoke clean deployment or force an election for monitoring installation. After failover, confirm timer stops exporter on former active, starts it on new active, publications return and only one exporter is reachable. Run monitoring/verify.yml again; test application via existing approved mTLS client. Record interruption and scrape gaps; verify original OAM grants effective on new active and no Business Queue PUT/GET granted to monitoring. Reboot acceptance separately. Repeat deployment to check changes and reconcile timing. This is an acceptance gate, not evidence that failover has already passed.

## 7. Rollback and recovery

On each MQ host, disable and stop only monitoring units:
```bash
sudo systemctl disable --now ibm-mq-discovery.service
# Repeat only for each enrolled QM after checking its name.
QM=QM01
sudo systemctl disable --now "ibm-mq-monitoring@$QM.timer"
sudo systemctl stop "ibm-mq-monitoring@$QM.service" "ibm-mq-prometheus@$QM.service"
sudo systemctl disable "ibm-mq-prometheus@$QM.service" # If manually enabled
```
Restore saved configuration/unit backups only after review, then daemon-reload. Remove obsolete central scrape targets or silence planned maintenance. The optional node exporter override can be removed and its service restarted if the previous service is to be restored; do not uninstall a shared exporter. Do not delete the MQ system queues, runtime data, accounts, or PKI. OAM and MONQ/MONCHL rollback require a separate reviewed change on active only, based on the previous settings and authorization records; never blindly remove grants or set levels OFF. Reapply monitoring.yml to recover files and resume timers after correcting the blocker. No installation playbook needed.

## 8. Outstanding validation

- Actual replica dspmq output and role parser under degraded states.
- Three-node rollout, idempotency, local OAM after failover, HTTP scrape freshness.
- Offline Node Exporter package closure, central firewall, Prometheus rules and delivery.
- Additional collectors: listener, certificate, error logs, per-application and synthetic mTLS tests.
- Full dashboard and rules based on captured live metric definitions, not guessed names.

The manually tested MQ endpoint had 208 then 214 metric families and successful restricted local authentication. Existing channels stayed intact. The Dead Letter Queue exists but QMGR DEADQ was empty; this branch deliberately does not assign it or change message routing.


## 9. Operational Prometheus scrape profile (December 2026)

The deployed scrape design uses inventory DNS names rather than embedding production IPs:

| Component | Endpoint | Purpose |
|---|---:|---|
| MQ exporter | per-QM configured port (for example 9157/9158) | Metrics from the current Active instance |
| MQ HTTP service discovery | TCP 9160, /discovery | Returns current exporter target groups; refreshed every 30 seconds |
| Discovery health | TCP 9160, /metrics | Health of the local discovery endpoint; scraped every 15 seconds |
| Node Exporter | TCP 9100 | Host and Native HA textfile metrics on all three MQ nodes and NGINX |
| NGINX stub_status | TCP 18080, /stub_status | Local input to NGINX exporter |
| NGINX exporter | TCP 9113, /metrics | NGINX metrics for central Prometheus |

monitoring/prometheus.example.yml is a scrape-profile example for an existing Prometheus server. Replace .example.invalid DNS names with the same inventory FQDNs used by the environment. The repository deploys monitoring/discovery.py as ibm-mq-discovery.service on all three MQ nodes. In this candidate it reads the local, atomic per-QM collector snapshots rather than launching a separate MQ query on every HTTP request. It returns a target only for a fresh local Active in sync, Normal and with majority quorum. It exposes standard Prometheus HTTP-SD JSON at /discovery and health metrics at /metrics. The Ansible playbook validates both endpoints locally; remote reachability and real Prometheus ingestion still require runtime acceptance. Set monitoring_discovery_bind_address to 0.0.0.0 and provide only trusted monitoring_discovery_allowed_cidrs (local loopback is always retained for self-verification) when central Prometheus must reach port 9160; the default is loopback-only.

The NGINX exporter is configured to read http://127.0.0.1:18080/stub_status and expose its metrics on 0.0.0.0:9113. The stub_status listener in the current runtime was configured on 0.0.0.0:18080. Keep TCP 18080 restricted to the NGINX host or trusted local access; do not expose it to untrusted networks. Allow TCP 9113 only from the Prometheus scraper. The NGINX playbook installs the Ubuntu Noble prometheus-nginx-exporter package from ubuntu_nginx_deb_dir and manages a dedicated hardened systemd unit. The package-provided service is disabled to avoid competing listeners. TCP 9113 must be allowed only from the central Prometheus scraper by the external firewall.

The alert examples now aggregate active exporter reachability by both cluster and qmgr, not only by cluster. This is required when multiple independent Native HA Queue Managers share the same three hosts. Ensure the HTTP-SD endpoint attaches a stable qmgr label to each discovered target. Validate the final central configuration with promtool check config and promtool check rules before reload.


## 10. Run the monitoring stages after the base deployment

The main site playbook deploys the NGINX stub_status endpoint and NGINX exporter as part of nginx.yml. MQ exporters and the HTTP-SD agent, plus Node Exporter on MQ/NGINX nodes, are explicit post-deployment stages so their offline bundles and remote-scrape ACLs must be approved before enabling them.

```bash
# First: Node Exporter on all MQ nodes and NGINX. Use a private vars file copied from monitoring-node.example.yml.
bin/run monitoring-node inventories/production /secure/config/monitoring-node.yml

# Second: per-QM exporters, OAM and Active-aware HTTP service discovery.
# Use a private vars file copied from monitoring.example.yml.
bin/run monitoring inventories/production /secure/config/monitoring.yml
```

Run Node Exporter before the MQ monitoring stage because the latter writes Native HA textfile metrics into its configured textfile directory. For a central Prometheus scraper, explicitly set the MQ exporter and Node Exporter bind addresses to the intended reachable interface, enable their remote HTTP flags, set the discovery bind address to 0.0.0.0 and populate the discovery CIDR allowlist with only the Prometheus source addresses. Apply firewall allowlists for TCP 9100, the configured per-QM exporter ports, TCP 9160 and TCP 9113. Keep NGINX stub_status TCP 18080 loopback-only; the NGINX exporter reads it locally. Do not expose TCP 18080 to Prometheus or untrusted networks.

### RC4 review notes

The HTTP-SD allowlist always retains loopback for local probes, even when only remote scraper CIDRs are configured. Dynamic role discovery covers **inventory-defined QMs**, not enrollment of arbitrary new QMs. The source name contract now permits underscores (such as FRA_FDCS). Runtime validation of names and discovery remains necessary. Use the same private monitoring YAML in `monitoring/verify.yml` via `-e @...` so custom ports and labels are respected. In rollback, disable `ibm-mq-discovery.service` and the per-QM `ibm-mq-monitoring@<QM>.timer` / `ibm-mq-prometheus@<QM>.service` units after enumerating configured QMs; do not stop the MQ instances. The no-exporter alert uses discovery's per-QM role series as a zero-valued expected set, so a vanished HTTP-SD target is detectable while discovery itself remains reachable; independent discovery endpoint alerts cover failed discovery scrapes. All-discovery loss still prevents per-QM attribution and requires an external expected-inventory rule if needed. Validate rules with promtool on the central server. HAProxy monitoring is external and not automated by this source tree.

### Optional loopback exporter gateway

Keep existing direct exporter targets unless an approved migration is planned. For new installations that expose HTTP-SD to central Prometheus but keep MQ exporters loopback-only, set `monitoring_discovery_proxy_exporters: true`, `monitoring_bind_address: 127.0.0.1`, configure the discovery bind address and a narrow scraper CIDR allowlist. HTTP-SD will emit the discovery endpoint with a per-QM `__metrics_path__` and preserve the original instance label. The gateway only reads an approved local exporter on a healthy local Active, checks its fresh collector snapshot and live MQ role before and after the exporter read, and returns an error on drift. It does not forward arbitrary URLs or requests. Unknown state fails closed; only the exact `Ended preemptively`, `ROLE(Unknown)`, `QUORUM(0/3)`, `INSYNC(no)` combination is recognized as non-active. Existing direct target mode stays the default. Validate ACL/firewall and scrape continuity in staging; no live validation claimed.


## 11. Multi-QM reliability and refresh budget (RC6 candidate)

The reconciliation service already reads local Native HA state with `dspmq` on each timer invocation. HTTP-SD and discovery-health previously each repeated a serial `dspmq` per QM for every request. With 27 QMs, that duplicated potentially expensive MQ subprocesses and a single slow QM could cause a scrape timeout.

Reapply the monitoring add-on to install the matching reconciliation and discovery helpers **and** generated configuration. The new generated discovery configuration points to the existing protected textfile directory with a 60-second maximum snapshot age. The discovery endpoint examines an atomic snapshot for each enrolled QM; it never falls back to a live query or previous success if a configured snapshot is missing, malformed, contains another boot identity, reports collection failure or is stale. An error for one QM does not remove a different QM's healthy target. A boot marker in the textfile is a comment, not a Prometheus metric. Old snapshots without the marker are ignored until the upgraded collector has run. Pre-RC6 custom discovery JSON without the snapshot option still uses the former live probe path for compatibility; do not use that mode for bulk deployments.

The exporter starts only after a local Active, Normal, in-sync instance with a majority quorum is observed. A failed parse, failed systemd request or failed status publication triggers a stop request for that **QM's exporter only**, not the MQ server or queue manager. Successful collection means the local state was parsed and the exporter action was queued; it does not prove a running HTTP endpoint. Continue to verify exporter reachability, actual metric families and OAM after failover. Timer restarts, process termination and disk exhaustion may leave a previous snapshot visible briefly until expiry; proxy mode additionally checks live role before and after each exporter scrape. In direct mode a Prometheus HTTP-SD refresh may retain the prior target until its next successful refresh; direct scrape access is not live role enforcement. Use the existing restricted gateway where immediate role rechecking is required.

New collector/discovery metrics and semantics (generated by the repository's local helpers, not IBM MQ exporter metrics):

| Metric | Meaning |
|---|---|
| `mq_http_sd_qmgr_active{qmgr="..."}` | 1 when the local role is a healthy Active and eligible for publication, 0 otherwise |
| `mq_http_sd_qmgr_collection_success{qmgr="..."}` | 1 when this QM snapshot could be read and validated, 0 on missing/expired/error/invalid state |
| `mq_http_sd_up` | 1 if every enrolled QM's discovery state was collected successfully, otherwise 0 |
| `mq_http_sd_last_refresh_timestamp_seconds` | Time of HTTP discovery refresh, not time of the underlying role sample |
| `mq_nativeha_last_collection_timestamp_seconds{qmgr="..."}` | Underlying local collector timestamp; pair with `mq_nativeha_collection_success` |

An out-of-sync or quorum-degraded state may be successfully collected but is not eligible for publication unless the local role meets all health gates. A stopped/preempted instance recognized by the previous strict state check is reported non-active. Unknown output remains a collection failure. Alerts now include the per-QM discovery failure and use the discovery expected-set to detect loss of all fresh Active reports for an individual QM. If all discovery and all node collectors disappear, existing endpoint alerts remain necessary; a separate independent expected inventory is required for per-QM attribution.

After upgrading and enabling all timers:

```bash
curl -fsS http://127.0.0.1:9160/metrics
curl -fsS http://127.0.0.1:9160/discovery
```

Check `mq_http_sd_up 1` and a collection-success sample for each expected QM. Across the three nodes, verify exactly one eligible discovery target for each healthy QM. Separate alert test cases include stopped timer, unavailable local exporter, stale snapshots, failed role collection and role switch. Exercise those cases only on a staging cluster, one QM at a time; the provided unit tests cover mixed roles for 27 QMs and state failures using local fixtures, **not** IBM MQ runtime behavior or SLA. Measure CPU, memory, I/O, timer scheduling, exporter publication and Prometheus scrape latency for the intended workload before enabling large-scale production. Restrict HTTP access to the trusted scraper, since the optional proxy still performs live MQ probes per scrape. Certificate-expiration collection from actual deployed CMS/JKS stores and a verified live-metric dashboard require separate runtime qualification; no guessed exporter metric or private key access is introduced here.

Official field semantics: [IBM MQ Native HA status](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=operating-viewing-status-native-ha-queue-managers) and [dspmq reference](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-dspmq-display-queue-managers).


## RC7 local Native HA discovery

The optional `monitoring_autodiscovery_enabled` setting installs a local read-only Native HA inventory agent. Its state snapshot is also the health gate used by the RC7 Web Console reconciler. This does not yet replace the configured Prometheus exporter inventory: exporter configuration, OAM prerequisites and HTTP service-discovery targets remain inventory-driven until the separate dynamic monitoring phase is completed. See [AUTO-DISCOVERY.md](AUTO-DISCOVERY.md).


---

## Appendix 9 — docs/LOCAL-PROMETHEUS.md

Original source `docs/LOCAL-PROMETHEUS.md`.

# Local Prometheus on MQ Native HA nodes

## Scope

The separate prometheus.yml playbook installs one local Prometheus per
mq_nodes host. Each instance reads only its own loopback HTTP discovery
endpoint and scrapes only local exporters. The existing MQ monitoring role
controls which QM exporter runs. Discovery returns enrolled, healthy local
Active QMs. New QMs enrolled by the bulk monitoring workflow appear without
editing the Prometheus config. Unknown/unregistered QMs are not automatically
authorized or enrolled.

The job rewrites discovered addresses to loopback while preserving the
advertised instance label and any discovery-provided metrics path. This
supports the existing direct and restricted-gateway discovery formats.
Prometheus also scrapes local Node Exporter, discovery health and itself.
Each node has its own TSDB. Historical series are not replicated between
these servers. A role change may cause scrape gaps during discovery and
exporter reconciliation. Central aggregation, remote write, Alertmanager,
Grafana and notification delivery are separate integrations.

This play does not change MQ, Native HA, TLS, Web Console, firewalls or
NGINX. It requires the existing MQ discovery and Node Exporter endpoints
to be reachable on loopback. Only Ubuntu 24.04 amd64 is supported here.
The distribution prometheus.service is masked to avoid a second server;
the managed service is ibm-mq-prometheus-server.service. An existing
unmanaged Prometheus installation or version mismatch is rejected.

## 1. Prepare on the controller

Use the approved revision and an activated project venv. Keep private
configuration and artifacts outside Git. Set paths for the current,
complete inventory and private environment. Do not initialize a new MQ site.

~~~bash
cd "$HOME/ibm-mq-native-ha-ansible"
source .venv/bin/activate
umask 077
read -r -p 'Current approved inventory directory: ' INV_CURRENT
read -r -p 'Private environment directory: ' ENV_DIR
export INV_CURRENT ENV_DIR
test -f "$INV_CURRENT/hosts.yml" && test -d "$ENV_DIR" || exit 1
bin/run native-verify "$INV_CURRENT" --ask-pass --ask-become-pass
~~~

Verify local discovery and Node Exporter are already installed. Use
the monitoring playbooks first if they are missing, with the approved
offline bundles and private monitoring configuration.

~~~bash
read -r -p 'Discovery port from approved monitoring config: ' DISCOVERY_PORT
read -r -p 'Local Node Exporter port: ' NODE_PORT
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://127.0.0.1:$DISCOVERY_PORT/discovery" --ask-pass
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://127.0.0.1:$NODE_PORT/metrics" --ask-pass
~~~

HTTP 200 and [] are valid for a node without an Active. Check discovery
health and roles before proceeding. Ansible command can report CHANGED
for read-only commands.

## 2. Prepare approved offline packages

On the controller collect target dpkg status privately, before changing
packages. The connected resolver must be Ubuntu 24.04 amd64 with approved
signed Ubuntu sources. Transfer status snapshots only through an approved
channel. They contain internal package inventory. No Internet is needed
on the MQ nodes.

~~~bash
export STATUS_ROOT="$ENV_DIR/prometheus-target-status"
install -d -m 700 "$STATUS_ROOT"
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -b -m ansible.builtin.fetch \
  -a "src=/var/lib/dpkg/status dest=$STATUS_ROOT/ flat=false" \
  --ask-pass --ask-become-pass
find "$STATUS_ROOT" -type f -name status -exec chmod 600 {} +
~~~

On the approved connected Noble resolver, make the same reviewed source
available and transfer the private status files. Obtain the exact approved
package version from the signed repository. Do not run apt-get update on
isolated MQ nodes.

~~~bash
sudo apt-get update
apt-cache policy prometheus
read -r -p 'Approved exact Ubuntu prometheus DEB version: ' PROM_VERSION
read -r -p 'Transferred status root: ' STATUS_ROOT
read -r -p 'New absolute resolver work directory: ' BUILD_ROOT
install -d -m 700 "$BUILD_ROOT"
# Supply actual inventory aliases, not management IPs or passwords.
read -r -a -p 'MQ inventory aliases, space separated: ' MQ_HOSTS
test "${#MQ_HOSTS[@]}" -eq 3 || exit 1
for host in "${MQ_HOSTS[@]}"; do
  [[ "$host" =~ ^[A-Za-z0-9_.-]+$ ]] || exit 1
  test -s "$STATUS_ROOT/$host/var/lib/dpkg/status" || exit 1
  sudo bash bin/collect-ubuntu-debs prometheus "$BUILD_ROOT/$host" \
    --status-file "$STATUS_ROOT/$host/var/lib/dpkg/status" "$PROM_VERSION" || exit 1
done
sudo chown -R "$(id -u):$(id -g)" "$BUILD_ROOT"
~~~

The collector simulates and downloads only; it does not install. The
root DEB is included even if already installed on the reference. Review
APT plans and package provenance. Transfer the per-target bundles to
the controller by approved means. On the controller merge only identical
package versions and bytes. A conflict stops the merge. Use a new
destination; discard only a failed new output after review.

~~~bash
read -r -p 'Transferred resolver work directory: ' BUILD_ROOT
read -r -p 'Approved exact DEB version: ' PROM_VERSION
read -r -a -p 'MQ inventory aliases, space separated: ' MQ_HOSTS
test "${#MQ_HOSTS[@]}" -eq 3 || exit 1
export PROM_DEBS="$ENV_DIR/prometheus-approved-debs"
inputs=()
for host in "${MQ_HOSTS[@]}"; do inputs+=("$BUILD_ROOT/$host"); done
python bin/merge-prometheus-debs.py "$PROM_VERSION" "$PROM_DEBS" "${inputs[@]}"
python bin/check-prometheus-bundle.py "$PROM_DEBS" "$PROM_VERSION"
(cd "$PROM_DEBS" && sha256sum -c SHA256SUMS)
export PROM_VERSION
~~~

Checksums detect corruption against the manifest; independently approve
publisher provenance and the manifest. Validate the complete dependency
closure on a matching offline clone. A resolver with an unrelated installed
package state can omit dependencies. APT installation on targets uses the
existing private file-only repository helper and rejects removal/downgrade.
Missing dependencies stop the play; rebuild on the resolver.

## 3. Configure and deploy

Copy the example to a private file. Review retention against available
storage and set discovery and Node Exporter ports to the actual local
values. The listener is loopback-only. Do not put credentials in the
configuration. Set the cluster label to the approved monitoring cluster.

~~~bash
export PROM_CFG="$ENV_DIR/prometheus.yml"
install -m 600 prometheus.example.yml "$PROM_CFG"
python - <<'PY'
import os
from pathlib import Path
import yaml
p = Path(os.environ["PROM_CFG"])
c = yaml.safe_load(p.read_text())
c["mq_prometheus_deb_dir"] = os.environ["PROM_DEBS"]
c["mq_prometheus_package_version"] = os.environ["PROM_VERSION"]
p.write_text(yaml.safe_dump(c, sort_keys=False))
PY
"${EDITOR:-vi}" "$PROM_CFG"
ansible-playbook -i "$INV_CURRENT/hosts.yml" prometheus.yml -e "@$PROM_CFG" --syntax-check
bin/run prometheus "$INV_CURRENT" "$PROM_CFG" --ask-pass --ask-become-pass
~~~

The role validates the approved bundle and exact package version, checks
local discovery and Node Exporter, masks the distribution service and
installs the separate managed service. Config and rules are checked with
the installed promtool before replacement. Reapplication restarts only on
configuration/unit changes. Package version drift and unmanaged existing
installations are refused. Do not use --check or partial host limits to
claim full acceptance.

## 4. Verify

Use the configured local listen address. All commands below are read-only.

~~~bash
export PROM_ADDR="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["PROM_CFG"]))["mq_prometheus_listen"])')"
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -b -m ansible.builtin.command \
  -a 'systemctl is-active ibm-mq-prometheus-server.service' --ask-pass --ask-become-pass
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://$PROM_ADDR/-/ready" --ask-pass
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://$PROM_ADDR/api/v1/targets" --ask-pass
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://$PROM_ADDR/api/v1/query?query=up" --ask-pass
~~~

Check targets and lastError, and confirm up=1 for node, prometheus,
ibmmq-discovery and each locally discovered ibmmq target. No ibmmq target
on a replica-only node is normal. Inspect each QM label across the three
instances. A missing target is different from up=0. Alert rules are
local and visible in /api/v1/rules; notification delivery requires a
separately configured Alertmanager.

For an approved isolated failover, follow [FAILOVER](FAILOVER.md).
Check discovery and /api/v1/targets on all nodes before and after the
guarded test. Confirm the new Active has up=1 and the old node no longer
has that target after refresh. Do not force a failover solely to scrape.
Add a future QM through [BULK-QUEUE-MANAGERS](BULK-QUEUE-MANAGERS.md)
with monitoring integration enabled, then repeat target checks. No change
to the Prometheus QM list is needed.

## 5. Troubleshooting, upgrade and rollback

- Empty targets: compare local /discovery and native roles, then inspect
  /metrics on discovery and the MQ monitoring timer. A healthy replica
  should return no QM target.
- Down target: inspect /api/v1/targets lastError, local exporter service,
  port map and Prometheus journal. Check discovery refresh and collector
  freshness. Do not expose exporters publicly to fix a local scrape.
- Package or version failure: preserve data and logs. Verify SHA256SUMS,
  exact approved version, target dpkg state and missing dependencies.
  Rebuild the bundle on the connected resolver. Never enable Internet
  sources on MQ targets.
- Upgrade: plan a maintenance window, back up configuration and take an
  approved consistent TSDB backup. The role deliberately rejects version
  changes. Use the organization's approved offline package upgrade
  procedure after validating the new version and dependency closure on
  a clone. Verify promtool compatibility, then update the approved version
  and bundle and rerun. Do not downgrade in place without compatibility
  review of the TSDB format.
- Rollback: stop and disable only ibm-mq-prometheus-server.service after
  approval. Restore reviewed configuration/unit backups and compatible
  TSDB backup if required. Preserve the data directory. The distribution
  service remains masked to prevent duplicate listeners. Never stop MQ
  or delete its data as a Prometheus rollback.
- Inspect logs with sudo journalctl -u ibm-mq-prometheus-server.service
  -n 100 --no-pager. Confirm local firewall and port conflicts before
  changing any binding.

References: [Prometheus HTTP SD](https://prometheus.io/docs/prometheus/latest/http_sd/),
[configuration](https://prometheus.io/docs/prometheus/2.45/configuration/configuration/),
[Ubuntu Noble package](https://packages.ubuntu.com/noble/prometheus).

## Lab acceptance record — Ubuntu 24.04 amd64

The lab used IBM MQ 10.0.0.5 and Ubuntu Prometheus DEB
`2.45.3+ds-2ubuntu0.3`. This is a historical tested version, not a
required version for every site. Select an approved supported package
from the site's signed repository. The controller used a private
complete inventory for three MQ nodes and an approved offline bundle.
The config directory was `/etc/ibm-mq/prometheus`, data directory
`/var/lib/ibm-mq-prometheus`, retention 15d, and listener
127.0.0.1:9090. Discovery was 9160 and Node Exporter 9100.

- Initial validation rejected the former two-component default config
  path before changes. The example and role defaults now use the
  validated nested path.
- Offline installation and readiness passed on all three nodes.
  Reapplication changed only temporary package staging tasks, with
  no config or service restart handler changes observed.
- Three QMs were scraped successfully, including two Active on one
  node. During the isolated TESTQM failover, the Active moved from
  ibm022 to ibm1. The old target briefly reported down and disappeared
  from the current query after refresh. The new target reported up=1.
  The other two QMs remained up on ibm033. Native HA readback showed
  3/3 synchronization after recovery.
- This verifies observed scrape behavior, not zero scrape gaps,
  application reconnect, alert delivery or 27+ QM capacity.

### Site-specific configuration and repeat testing

Use the current full inventory and monitoring configuration after each
add-QM operation. Enroll each new QM via the monitoring workflow and
allocate a unique exporter port. Discovery advertises eligible local
Actives; the Prometheus config has no fixed QM list. New names alone
do not provision exporters. Check all three local Prometheus APIs.
A replica-only node legitimately has no ibmmq target.

The following example uses private paths and reads the actual monitoring
settings. Keep these files outside Git. Set NODE_TARGET to the verified
local Node Exporter address before running.

~~~bash
read -r -p 'Current inventory directory: ' INV_CURRENT
read -r -p 'Private monitoring YAML: ' MON_CFG
read -r -p 'Private environment directory: ' ENV_DIR
read -r -p 'Approved bundle directory: ' PROM_DEBS
read -r -p 'Approved exact DEB version: ' PROM_VERSION
read -r -p 'Local Node Exporter address: ' NODE_TARGET
export INV_CURRENT MON_CFG ENV_DIR PROM_DEBS PROM_VERSION NODE_TARGET
export PROM_CFG="$ENV_DIR/prometheus.yml"
test -f "$INV_CURRENT/hosts.yml" && test -f "$MON_CFG" || exit 1
python bin/check-prometheus-bundle.py "$PROM_DEBS" "$PROM_VERSION" || exit 1
umask 077
python - <<'PYCONFIG'
import os
from pathlib import Path
import yaml
e = os.environ
m = yaml.safe_load(Path(e["MON_CFG"]).read_text())
c = yaml.safe_load(Path("prometheus.example.yml").read_text())
c.update(mq_prometheus_deb_dir=e["PROM_DEBS"],
         mq_prometheus_package_version=e["PROM_VERSION"],
         mq_prometheus_cluster=m["monitoring_cluster"],
         mq_prometheus_discovery_port=m["monitoring_discovery_port"],
         mq_prometheus_node_target=e["NODE_TARGET"])
p = Path(e["PROM_CFG"])
if p.exists():
    raise SystemExit("STOP: review existing config before replacing")
with p.open("x") as f:
    yaml.safe_dump(c, f, sort_keys=False)
p.chmod(0o600)
PYCONFIG
ansible-playbook -i "$INV_CURRENT/hosts.yml" prometheus.yml -e "@$PROM_CFG" --syntax-check
~~~

After reviewing inputs, run the deployment and verification in sections
3 and 4. For a repeat deployment use the existing reviewed config.
No internet is required on the MQ nodes. Provide Ansible controller
Python dependencies, the approved MQ and monitoring artifacts, Ubuntu
dependency bundles and private inventory through the approved offline
transfer process. Never commit private keys, Vault passwords or site
credentials. The Prometheus bundle does not replace the MQ exporter,
discovery or Node Exporter installation bundles.

## VM monitoring validation

The local Prometheus node job already scrapes the local Node Exporter.
The deployment now checks CPU, available/total memory, filesystem,
network and boot-time metric families before installing or changing
Prometheus. A reachable exporter alone does not establish collector
coverage. The local alert rules add CPU, memory, inode and missing
collector checks. Thresholds are initial operational defaults and should
be reviewed against site SLOs. Existing filesystem space and exporter
availability rules remain enabled.

After pulling the change, use the same complete inventory and approved
Prometheus configuration used for installation.

~~~bash
cd "$HOME/ibm-mq-native-ha-ansible"
source .venv/bin/activate
ansible-playbook -i "$INV_TEST/hosts.yml" prometheus.yml \
  -e "@$PROM_CFG" --syntax-check
ansible-playbook -i "$INV_TEST/hosts.yml" prometheus.yml \
  -e "@$PROM_CFG" --ask-pass --ask-become-pass
~~~

This updates the local Prometheus rules and restarts the managed service
when the rule file changes. MQ and Node Exporter are left running.
Check the node job and actual samples after at least two scrape intervals.

~~~bash
export PROM_ADDR="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["PROM_CFG"]))["mq_prometheus_listen"])')"
for query in 'up{job="node"}' 'node_memory_MemAvailable_bytes{job="node"}' \
  'node_filesystem_avail_bytes{job="node"}' \
  'rate(node_cpu_seconds_total{job="node",mode="idle"}[5m])' \
  'rate(node_network_receive_bytes_total{job="node"}[5m])'; do
  curl -fsSG "http://$PROM_ADDR/api/v1/query" --data-urlencode "query=$query"
  printf '\n'
done
~~~

Run these curl commands on each MQ host, or use SSH/Ansible to execute
them there. Loopback on the controller refers to the controller itself.
Central Grafana requires the node job to be federated with original labels
and the central datasource and rules described in mq-observability.
NGINX and other VMs require their own Node Exporter scrape configuration.

## VM monitoring lab acceptance

The three-node Ubuntu lab passed the updated host metric assertions and
local Prometheus readiness on all nodes. The Ansible recap reported
failed=0 and unreachable=0 on each node. The alert rules were updated
and the managed Prometheus service restarted. MQ and Node Exporter
were not restarted by this play.

A subsequent instant query counted 37 matching CPU, memory, filesystem
and network series per node across the selected families. Series counts
depend on CPU cores, mounts and interfaces. This aggregate is evidence
of ingestion; the playbook separately checks each required family at
the Node Exporter endpoint.

To repeat the per-family check through Prometheus, run on the controller
using the current inventory and configuration:

~~~bash
export PROM_PORT="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["PROM_CFG"]))["mq_prometheus_listen"].split(":")[-1])')"
ansible -i "$INV_TEST/hosts.yml" mq_nodes --ask-pass \
  -m ansible.builtin.command \
  -a "curl -fsSG --max-time 20 http://127.0.0.1:$PROM_PORT/api/v1/query --data-urlencode 'query=count by (node, __name__) ({job=\"node\",__name__=~\"node_cpu_seconds_total|node_memory_MemAvailable_bytes|node_filesystem_avail_bytes|node_network_receive_bytes_total|node_network_transmit_bytes_total\"})'"
~~~

Verify every listed family appears for each node. Grafana import,
central federation, alert delivery and workload capacity remain
separate acceptance steps. See [the dashboard pack](../mq-observability/README.md).


---

## Appendix 10 — federation/README.md

Original source `federation/README.md`.

# Existing Prometheus HTTP federation

This opt-in playbook reconfigures the existing managed Prometheus service on
each MQ node, one at a time. It does not install Prometheus, change MQ,
configure firewalls or create certificates. HTTP exposes the entire
Prometheus API to anyone who can reach the listener. There is no encryption
or authentication. Use only on the explicitly approved trusted network.

The listener moves from loopback to each inventory ansible_host on the
existing configured port. Local clients using 127.0.0.1 must be updated.
Each node scrapes only the named peer's original node-labelled jobs through
/federate. Imported samples retain source labels. The peer selector and
ingestion filter prevent forwarding another peer's samples. Network
partitions and scrape intervals can cause gaps. Historical data is not
backfilled. Federation is not replicated storage.

## Deploy

Use the latest complete MQ inventory and the same approved Prometheus
configuration used for the existing installation. Check that the selected
inventory addresses are reachable on the configured port and that the
existing unit is managed by this project. The playbook validates the
configuration with promtool, backs up changed files and rolls back the
current host on failure. Earlier successful hosts remain changed.

~~~bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
ansible-playbook -i "$INV_TEST/hosts.yml" federation/deploy.yml \
  -e "@$PROM_CFG" --syntax-check
ansible-playbook -i "$INV_TEST/hosts.yml" federation/deploy.yml \
  -e "@$PROM_CFG" -e mq_federation_http_approved=true \
  --ask-pass --ask-become-pass
~~~

The second play checks that peer node scrapes are up on every instance.
Use a maintenance window. Re-run this play after inventory changes.
Running the original prometheus.yml without the federation flag restores
local-only configuration and removes peer scrape jobs. Do not mix the
two deployment paths. Backups are next to the managed files. To revert,
run the original prometheus.yml with the original approved configuration
and inventory, then verify loopback readiness. Review any partial rollout
and backups before retrying.

## Grafana

Use the combined inventory containing mq_nodes and the single grafana_nodes
host. Set grafana_federation_datasources_enabled to true,
grafana_primary_prometheus_node to the chosen MQ inventory alias,
grafana_prometheus_peer_port to the existing Prometheus port, and
grafana_prometheus_url to that node's HTTP URL. Supply these values in
the private Grafana variables file. The primary datasource UID remains
stable for existing dashboards. Other sources are provisioned separately.
Grafana does not automatically fail over between these sources. To switch
all dashboards, update the primary node and URL in the private config and
rerun grafana/install.yml with the combined inventory and approved bundle.
No Grafana deployment is performed by federation/deploy.yml.

Federation carries the raw selected jobs. The MQ dashboard pack's separate
roster and recording rules still require deployment on each instance used
as a dashboard datasource. Federation alone does not create those rules,
roster or alert delivery. Validate those separately before production use.


---

## Appendix 11 — federation/OBSERVABILITY.md

Original source `federation/OBSERVABILITY.md`.

# Fleet rules and roster on existing Prometheus

Run after HTTP federation acceptance. No Prometheus installation, firewall
changes or certificates are required. The roster service binds to loopback.
The expected inventory must be independently maintained, including failed QMs.
The rules use the local node job as a source observation when the legacy
mq-federate job is absent. Source loss may take a scrape/staleness interval
to propagate. Node exporter failure also makes observation unavailable.

On the controller, use the latest promoted inventory and monitoring file.

~~~bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
umask 077
export ROSTER_JSON="$ENV_DIR/expected-mq-roster.json"
python mq-observability/scripts/roster.py publish \
  --inventory "$INV_TEST/hosts.yml" --monitoring "$MON_TEST" \
  --output "$ROSTER_JSON"
python -m json.tool "$ROSTER_JSON"
"$PROMTOOLS_DIR/usr/bin/promtool" test rules mq-observability/tests/promtool.test.yml
"$PROMTOOLS_DIR/usr/bin/promtool" test rules mq-observability/tests/federation.test.yml
~~~

Choose an unused local roster port on all MQ nodes. The same port is used on
each host. Confirm it does not conflict with existing listeners.

~~~bash
read -r -p 'Approved unused roster port: ' MQ_ROSTER_PORT
ansible-playbook -i "$INV_TEST/hosts.yml" federation/observability.yml \
  -e "@$PROM_CFG" -e "mq_roster_json=$ROSTER_JSON" \
  -e "mq_roster_port=$MQ_ROSTER_PORT" \
  -e mq_federation_http_approved=true --syntax-check
ansible-playbook -i "$INV_TEST/hosts.yml" federation/observability.yml \
  -e "@$PROM_CFG" -e "mq_roster_json=$ROSTER_JSON" \
  -e "mq_roster_port=$MQ_ROSTER_PORT" \
  -e mq_federation_http_approved=true --ask-pass --ask-become-pass
~~~

The play stages rules, starts one local roster service per node, updates the
existing Prometheus configuration and reloads rules. Review partial changes
if a host fails. Existing federation deployment rollback covers its own
config and unit, not the staged roster and rule files. Back up these files
before upgrading an existing deployment. No MQ services are restarted.

After successful deployment query mq:qm_state, mq:expected_qmgr and
mq:node_source_up on each Prometheus. Allow multiple evaluation intervals.
A missing roster or incomplete observations must not be interpreted as healthy.
After each approved QM addition or removal regenerate the roster from the
new complete inventory and rerun this play. The ordinary federation or
Prometheus play without mq_observability_enabled removes the new scrape and
rule references; use this play for managed updates.

HTTP endpoints remain unauthenticated on the network. Grafana provisioning
and notification delivery require separate acceptance. For rollback restore
the previous Prometheus configuration and rule files from backups, reload
Prometheus, then disable only ibm-mq-roster if no longer used.


---

## Appendix 12 — grafana/README.md

Original source `grafana/README.md`.

# Single-instance Grafana for IBM MQ and VM monitoring

This separate playbook installs one Grafana OSS instance on a dedicated
Ubuntu 24.04 amd64 host. It provisions the eight MQ dashboards and the VM
dashboard from version-controlled JSON. It uses one Prometheus datasource.
The central datasource must contain the federated series and recording
rules described in ../mq-observability/docs/OFFLINE-OPERATIONS.md.
The local MQ Prometheus listeners remain unchanged.

## Prepare offline media

On an approved connected Ubuntu 24.04 amd64 clone of the Grafana host,
obtain the approved Grafana OSS DEB and publisher checksum from Grafana.
Verify provenance and resolve dependencies against the matching host state.
The deployment host needs no Internet.

```bash
umask 077
read -r -p 'Approved Grafana DEB URL: ' GRAFANA_URL
read -r -p 'Publisher SHA256: ' GRAFANA_SHA
export BUNDLE="$(mktemp -d)"
wget -O "$BUNDLE/grafana.deb" "$GRAFANA_URL"
printf '%s  %s\n' "$GRAFANA_SHA" "$BUNDLE/grafana.deb" | sha256sum -c -
dpkg-deb -f "$BUNDLE/grafana.deb" Package Version Architecture
sudo apt-get update
sudo apt-get -s --no-install-recommends --no-remove install "$BUNDLE/grafana.deb"
sudo apt-get --download-only --no-install-recommends --no-remove \
  -o Dir::Cache::archives="$BUNDLE" install "$BUNDLE/grafana.deb"
sudo chown -R "$(id -u):$(id -g)" "$BUNDLE"
(cd "$BUNDLE" && sha256sum ./*.deb > SHA256SUMS && sha256sum -c SHA256SUMS)
```

Review the plan and all dependencies. Transfer the bundle through the
approved offline channel to the Ansible controller. The package name must
be grafana. Record the exact Debian version from dpkg-deb. A checksum
manifest alone does not establish publisher authenticity. Install the
project Python requirements from the approved offline wheelhouse.

## Inventory and configuration

Use the latest promoted inventory containing the MQ nodes and NGINX host.
The preparation script creates a separate group for the selected Grafana
host. Keep both inventories on the Ansible command line. Supply the actual
bundle, Prometheus config and host aliases for your site.

~~~bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
umask 077
export GRAFANA_HOST="ibm-nginx01"  # replace with inventory alias
export PRIMARY_PROM="ibm022"     # replace with an MQ inventory alias
export GRAFANA_BUNDLE="$ENV_DIR/grafana-debs-xPj2cKrt"  # approved bundle
export GRAFANA_SITE="$ENV_DIR/grafana-site-$(date +%Y%m%d%H%M%S)"

python grafana/prepare.py --inventory "$INV_TEST/hosts.yml" \
  --grafana-host "$GRAFANA_HOST" --primary "$PRIMARY_PROM" \
  --bundle "$GRAFANA_BUNDLE" --prom-config "$PROM_CFG" \
  --output-dir "$GRAFANA_SITE" --network-bind

export GRAFANA_INV="$GRAFANA_SITE/inventory.yml"
export GRAFANA_CFG="$GRAFANA_SITE/config.yml"
ansible-inventory -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" --graph
ansible-playbook -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" \
  grafana/install.yml -e "@$GRAFANA_CFG" --syntax-check
ansible-playbook -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" \
  grafana/install.yml -e "@$GRAFANA_CFG" --ask-pass --ask-become-pass
~~~

Replace the example aliases and bundle path before running. The playbook
asks for the Grafana inventory alias to confirm installation. Omit
`--network-bind` to bind only to loopback. The script refuses to overwrite
an existing output directory. Review the generated private config before
deployment. The network option exposes HTTP to reachable clients and does
not modify the firewall. Configure a strong admin password before allowing
network access. HTTP does not encrypt credentials or session cookies.
Keep private configs and credentials out of Git.

## Data and import

The play provisions all nine dashboard files and the Prometheus
datasource with a stable configurable UID. Grafana reads provisioned
files on startup and polls for changes. No manual import is required.
The dashboards use cluster, node and QM variables. The central recording
rules, inventory roster and federation must be deployed separately as
described in the observability runbook. Select the central Prometheus
URL reachable from the Grafana host. A loopback URL on Grafana refers
to that host. Local MQ servers alone cannot provide fleet-wide queries.

Changing cluster names, host aliases and QMs requires updating the
approved inventory, discovery and roster. Preserve metric/job/label
contracts in the runbook. Changing those contracts requires reviewed
query changes. Newly enrolled QMs appear after roster promotion and
monitoring collection. No automatic provisioning of unknown QMs occurs.

## Verify

```bash
ansible -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" grafana_nodes --ask-pass \
  -m ansible.builtin.command -a 'systemctl is-active grafana-server'
ansible-playbook -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" grafana/install.yml -e "@$GRAFANA_CFG" --ask-pass --ask-become-pass
```

Open the approved Grafana URL. In Connections > Data sources test
IBM MQ Prometheus. In Dashboards open the configured folder. Confirm
all nine dashboards, VM CPU/RAM/filesystem/network data, QM state and
recording rules. Check Grafana logs with
`sudo journalctl -u grafana-server -n 100 --no-pager` on the host.
If panels show no data, check the central datasource, source jobs,
recording rules and label values. Run promtool checks from the
observability runbook. An empty metric can indicate a missing collector.

## Upgrade and rollback

Use a maintenance window, back up Grafana's database, configuration
and provisioning files, and preserve the previous dashboard revision.
The role rejects installed version drift. Follow the approved offline
upgrade procedure on a clone first, then update the exact version and
bundle. Restore prior provisioning and database backup when required
with the service stopped and the change approved. Preserve MQ services
and Prometheus data. Dashboard UIDs are stable. File provisioning owns
these dashboards, so changes in the UI are not persisted to Git.

## Validation scope

Dashboard rendering, JSON uniqueness and YAML parsing were checked
locally. Live Ansible execution, Grafana rendering, package install,
central datasource queries and authentication require lab acceptance.

## Confirm the installation host

Each installation run asks for the exact inventory alias of the single
Grafana host. For the lab, add the existing NGINX host to the separate
Grafana inventory using its existing SSH settings. Enter its alias at
the prompt. A mismatch stops before changes. NGINX is not reconfigured.
Check port availability and host capacity before installing alongside
NGINX. For approved unattended runs pass `-e grafana_confirm_host=ALIAS`
with the same alias as the inventory. Keep credentials in Vault.

## Direct network access for an existing installation

The example uses the inventory host's ansible_host as the bind address.
For an existing private config, update the address explicitly using the
selected Grafana inventory host. Preserve all other site values.

~~~bash
python - <<'PY'
import os, json, subprocess, yaml
from pathlib import Path
e = os.environ
inventory = str(Path(e["INV_TEST"]) / "hosts.yml")
host = e["GRAFANA_HOST"]
hv = json.loads(subprocess.check_output(
    ["ansible-inventory", "-i", inventory, "--host", host], text=True))
address = hv.get("ansible_host")
import ipaddress
ip = ipaddress.ip_address(address)
if ip.version != 4 or ip.is_loopback or ip.is_unspecified:
    raise SystemExit("STOP: Expected a non-loopback IPv4 address")
path = Path(e["GRAFANA_CFG"])
cfg = yaml.safe_load(path.read_text())
cfg.update(grafana_http_address=str(ip), grafana_allow_remote_http=True)
path.write_text(yaml.safe_dump(cfg, sort_keys=False))
path.chmod(0o600)
print("Grafana network bind:", ip, cfg["grafana_http_port"])
PY
ansible-playbook -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" \
  grafana/install.yml -e "@$GRAFANA_CFG" --ask-pass --ask-become-pass
~~~

Confirm the inventory hostname when prompted. The service restarts if the
configuration changes. Access Grafana at http://HOST_ADDRESS:PORT using the
printed address and configured port. No firewall, NGINX or MQ settings
are modified. Configure a strong Grafana administrator password before
allowing network access. Anyone with network access can reach the login
page. If the port is unreachable, check existing network policy with the
site administrator. To revert, set the bind to 127.0.0.1 and disable
grafana_allow_remote_http in the private config and rerun the playbook.


---

## Appendix 13 — grafana/ACCEPTANCE.md

Original source `grafana/ACCEPTANCE.md`.

# Grafana and federation acceptance

## Observed lab results

- Three existing Prometheus instances federated raw MQ and host series.
- All three returned the expected three QMs with exporter up=1.
- Native HA collection was successful in the supplied samples, with
  collection ages below 48 seconds at observation time.
- The roster and recording rules were deployed on all three nodes.
  Promtool legacy and federation unit tests passed.
- Each instance returned the expected roster, three node_source_up
  values of 1 and three qm_state values of 1.
- Single Grafana installation completed with failed=0 and unreachable=0.
  Its health endpoint reported database ok, and all nine dashboard files
  were present. The operator confirmed viewing dashboards in the UI.
- Direct HTTP bind is supported using the inventory host address.

## Repeat validation

Run on the controller using the current approved inventory and private
configuration. Never commit credentials or private environment files.

~~~bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
ansible-playbook -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" \
  grafana/install.yml -e "@$GRAFANA_CFG" --syntax-check
ansible -i "$GRAFANA_INV" grafana_nodes --ask-pass \
  -m ansible.builtin.command -a 'systemctl is-active grafana-server'
"$PROMTOOLS_DIR/usr/bin/promtool" test rules \
  mq-observability/tests/promtool.test.yml \
  mq-observability/tests/federation.test.yml
~~~

For network binding and the explicit confirmation prompt see README.md
in this directory. For roster regeneration after each approved QM
change see ../federation/OBSERVABILITY.md. Do not run the local-only
Prometheus playbook against the federated deployment without reviewing
the resulting configuration.

## Remaining production acceptance

Grafana has three independently provisioned datasources. Dashboards use
the configured primary UID. Automatic query failover has not been
implemented or demonstrated. A healthy secondary is available for a
controlled datasource switch. Federation does not backfill old history.

Check each datasource health in Grafana, panel queries and variables,
and alert rule evaluation on each instance. Validate complete QM loss
with synthetic tests or an approved isolated lab. Test notification
routing and Grafana administrator access according to site policy.
HTTP has no transport encryption; credentials and metrics can be
observed on the network. Restrict access according to site policy.
No firewall changes are managed by these playbooks.

The observed lab results do not certify end-to-end business delivery,
production capacity or failover of the Grafana service itself.


---

## Appendix 14 — mq-observability/docs/OFFLINE-OPERATIONS.md

Original source `mq-observability/docs/OFFLINE-OPERATIONS.md`.

# Offline IBM MQ observability operations

## 1. Architecture and compatibility

The existing local deployment remains intact. Each MQ node has one Prometheus, its Node Exporter, discovery endpoint, and the role-aware MQ exporters. The central server federates all three local TSDBs with source labels preserved, and Grafana reads one central datasource. This distinguishes separate QMs sharing nodes and supports independent elections. The independent expected roster is served outside the MQ cluster. A failure of all three MQ nodes must leave that roster available so the names remain visible and critical alerts fire.

```mermaid
flowchart TD
  A["MQ node 1 / local Prometheus"] -->|protected federation| P["Central Prometheus"]
  B["MQ node 2 / local Prometheus"] -->|protected federation| P
  C["MQ node 3 / local Prometheus"] -->|protected federation| P
  I["Approved current inventory"] --> R["Independent roster service"]
  R --> P
  P --> G["Grafana dashboards"]
  P --> M["Alertmanager (optional)"]
```

Local jobs and labels expected: `ibmmq` with cluster,node,qmgr; `ibmmq-discovery`, `node`, `prometheus` with cluster,node; per-QM Native HA textfile gauges under the node job. Exporter v6 Native HA peer/group label is `nha`. Validate queue/channel labels in live data. The current lab runs Ubuntu 24.04 amd64, MQ 10.0.0.5 and local Ubuntu Prometheus 2.45.3+ds-2ubuntu0.3. Central config targets Prometheus 2.45-compatible functions; verify with the actual central version. Grafana classic dashboard schema 39 uses only standard panels. Import on your installed supported Grafana release and review migrations. A Grafana install is not required on each MQ node.

Federation retrieves current samples, with timestamps, not the complete local history. Central storage starts collecting after deployment; retain enough capacity and time for operational history. Do not use central federation for exact billing, audit counts or zero-loss delivery metrics. If strict historical continuity is required across central outages, implement an approved remote-write backend instead. Protect central Grafana, Prometheus and Alertmanager with site TLS, authentication and least privilege; do not make exporter or Prometheus APIs public.

## 2. Prepare approved media

If Grafana and a central Prometheus already exist, reuse their approved installation. Do not replace them. On the connected staging resolver (same operating system and architecture as central host), select approved supported versions. For Prometheus use the existing repository's offline collector and a freshly fetched dpkg status of the central host. On the connected resolver:

```bash
read -r -p 'Current MQ Ansible repository path: ' REPO
read -r -p 'Central host dpkg status snapshot: ' CENTRAL_STATUS
read -r -p 'Approved Prometheus version: ' PROM_VERSION
read -r -p 'Private new bundle destination: ' PROM_BUNDLE
cd "$REPO"
sudo apt-get update
apt-cache policy prometheus
sudo bash bin/collect-ubuntu-debs prometheus "$PROM_BUNDLE" \
  --status-file "$CENTRAL_STATUS" "$PROM_VERSION"
sudo chown -R "$(id -u):$(id -g)" "$PROM_BUNDLE"
(cd "$PROM_BUNDLE" && sha256sum -c SHA256SUMS)
python3 bin/check-prometheus-bundle.py "$PROM_BUNDLE" "$PROM_VERSION"
```

For Grafana OSS, use the official download page, select Linux amd64 DEB and the site's approved version. Copy the full download URL and publisher SHA256 from the approved release. Resolve dependencies on a clean connected clone of the central server. The following example resolves using that clone's installed package state. Do not use an unrelated controller package status.

```bash
umask 077
read -r -p 'Approved Grafana DEB URL: ' GRAFANA_URL
read -r -p 'Publisher SHA256: ' GRAFANA_SHA
export GRAFANA_BUNDLE="$(mktemp -d)"
wget -O "$GRAFANA_BUNDLE/grafana.deb" "$GRAFANA_URL"
printf '%s  %s\n' "$GRAFANA_SHA" "$GRAFANA_BUNDLE/grafana.deb" | sha256sum -c -
dpkg-deb -f "$GRAFANA_BUNDLE/grafana.deb" Package Version Architecture Depends
mkdir "$GRAFANA_BUNDLE/deps"
sudo apt-get update
sudo apt-get -s --no-install-recommends --no-remove install "$GRAFANA_BUNDLE/grafana.deb"
sudo apt-get --download-only --no-install-recommends --no-remove \
  -o Dir::Cache::archives="$GRAFANA_BUNDLE/deps" install "$GRAFANA_BUNDLE/grafana.deb"
sudo find "$GRAFANA_BUNDLE/deps" -maxdepth 1 -name '*.deb' -exec cp -t "$GRAFANA_BUNDLE" {} +
sudo chown -R "$(id -u):$(id -g)" "$GRAFANA_BUNDLE"
(cd "$GRAFANA_BUNDLE" && sha256sum ./*.deb > SHA256SUMS && sha256sum -c SHA256SUMS)
```

Also verify the central host has python3, python3-yaml, openssh-client, curl, ca-certificates and tzdata. The roster server and live-check script require only the standard library; the config generator and tests use PyYAML. If missing, collect exact approved packages and dependencies on the same connected clone in a separate private bundle, using:

```bash
export TOOLS_BUNDLE="$(mktemp -d)"
sudo apt-get -s --no-install-recommends --no-remove install \
  python3 python3-yaml openssh-client curl ca-certificates tzdata
sudo apt-get --download-only --no-install-recommends --no-remove \
  -o Dir::Cache::archives="$TOOLS_BUNDLE" \
  install python3 python3-yaml openssh-client curl ca-certificates tzdata
sudo chown -R "$(id -u):$(id -g)" "$TOOLS_BUNDLE"
# If no packages were downloaded, the matching clone already has all tools.
(cd "$TOOLS_BUNDLE" && if compgen -G '*.deb' >/dev/null; then sha256sum ./*.deb > SHA256SUMS; fi)
```

Review simulated transaction and versions; transfer the root package, resolved dependencies, manifest, and this pack to the offline server via approved media. Validate on a matching clone before production; a checksum does not authenticate a substituted manifest. For central install use the organization's existing offline APT process, or use approved packages in a private local directory. On an offline matching Ubuntu host, with network access blocked, first simulate with explicit file paths and no repository source lists. Run installation only after reviewing no removals or unexpected changes.

```bash
read -r -p 'Approved local bundle directory: ' BUNDLE
(cd "$BUNDLE" && sha256sum -c SHA256SUMS) || exit 1
# APT sees only supplied DEBs and installed state. Use an empty, private lists dir.
APT_EMPTY="$(mktemp -d)"
sudo apt-get -s --no-install-recommends --no-remove \
  -o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts=- \
  -o Dir::State::lists="$APT_EMPTY" install "$BUNDLE"/*.deb
# After review; --no-download is a second safeguard (local DEBs are arguments).
sudo apt-get --no-download --no-install-recommends --no-remove \
  -o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts=- \
  -o Dir::State::lists="$APT_EMPTY" install "$BUNDLE"/*.deb
```

Before enabling a new central Prometheus/Grafana service, configure its loopback or protected management interface and firewall. Mask package services before installation if default startup would violate your network policy. Configure Grafana's admin identity and TLS privately. No additional Grafana plugin is needed. A separate Alertmanager installation and secured notification integration are required for delivery.

## 3. Publish the authoritative roster

On Ansible controller with the existing project venv active, use the *latest approved* inventory and monitoring configuration (after every successful bulk addition). For removal/decommission, publish only after approved lifecycle changes. Do not use the initial inventory if later QMs exist.

```bash
read -r -p 'Extracted observability pack: ' PACK
read -r -p 'Current inventory directory: ' INV_CURRENT
read -r -p 'Current monitoring YAML: ' MON_CURRENT
read -r -p 'Absolute private roster output JSON: ' ROSTER_JSON
export PACK INV_CURRENT MON_CURRENT ROSTER_JSON
python "$PACK/scripts/roster.py" publish \
  --inventory "$INV_CURRENT/hosts.yml" --monitoring "$MON_CURRENT" --output "$ROSTER_JSON"
```

The script uses Ansible's resolved host variables and verifies all three nodes agree on the name list. It does not publish passwords, raw inventory or IPs. The file is atomically overwritten. Integrate the exact command into the deployment pipeline immediately after the immutable final inventory is promoted. Transfer the published JSON securely to the monitoring host as a staged file, then atomically replace the active JSON using `mv -T` on the same filesystem. If controller and central host are separate, automate this transfer as part of the same promotion. If a QM exists outside the approved inventory, it is not automatically enrolled. Reject publication failures, keep old reference inventory and alert the deployment operator. Do not derive expected inventory only from currently healthy exporters. There is no automatic integration into the existing bulk wrapper in this package.

On the central host, run the roster exporter as a dedicated non-root user. Example for Ubuntu (choose site-specific path/port).

```bash
read -r -p 'Absolute extracted pack on central host: ' PACK
read -r -p 'Transferred validated roster file: ' RECEIVED_ROSTER
read -r -p 'Local roster service port: ' ROSTER_PORT
export PACK ROSTER_PORT
sudo adduser --system --group --no-create-home mqroster
sudo install -d -m 0755 /usr/local/lib/ibmmq-observability
sudo install -m 0644 "$PACK/scripts/roster.py" /usr/local/lib/ibmmq-observability/
sudo install -d -o root -g mqroster -m 0750 /var/lib/ibmmq-roster
sudo install -o mqroster -g mqroster -m 0600 "$RECEIVED_ROSTER" /var/lib/ibmmq-roster/roster.json.next
sudo mv -T /var/lib/ibmmq-roster/roster.json.next /var/lib/ibmmq-roster/roster.json
printf 'ROSTER_FILE=/var/lib/ibmmq-roster/roster.json\nROSTER_PORT=%s\n' "$ROSTER_PORT" | sudo tee /etc/mq-roster.env >/dev/null
sudo chmod 0600 /etc/mq-roster.env
sudo install -m 0644 "$PACK/examples/mq-roster.service" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mq-roster
curl -fsS "http://127.0.0.1:$ROSTER_PORT/metrics"
```

For later updates, repeat only the stage/install/atomic rename of the JSON. The service reads it on each scrape without restart. The current implementation is one roster per service/cluster. Use separate ports/jobs with compatible labels or extend the service for multiple inventories; this pack's tested scope is one three-node cluster. A zero-QM retirement intentionally removes QM rows; a roster outage generates a global alert, never silently treats missing rows as healthy.

## 4. Protected central federation

The current local Prometheus binds 127.0.0.1, so a central instance cannot curl its management IP port directly. Do not broaden listener exposure casually. For a lab or protected central server, use SSH local forwarding with independently verified host keys and a restricted dedicated forwarding account/key. A production alternative is an approved mutually authenticated HTTPS reverse proxy exposing only /federate; preserve source labels and verify certificates. Neither method modifies MQ data-plane listeners.

For each MQ node choose a unique unused **central** loopback forwarding port. Verify SSH host key fingerprint out of band and load the known_hosts and dedicated private key. Restrict on target SSH server to local forwarding and exact PermitOpen 127.0.0.1:<local Prometheus port>; no shell/PTY or agent forwarding. For a single tunnel foreground test, on the central host:

```bash
read -r -p 'MQ SSH DNS name: ' MQ_HOST
read -r -p 'Restricted SSH user: ' SSH_USER
read -r -p 'Central unused loopback forward port: ' LOCAL_PORT
read -r -p 'Local MQ Prometheus port: ' REMOTE_PORT
read -r -p 'Private SSH key path: ' SSH_KEY
read -r -p 'Verified known_hosts path: ' KNOWN_HOSTS
ssh -NT -i "$SSH_KEY" -o BatchMode=yes -o StrictHostKeyChecking=yes \
  -o UserKnownHostsFile="$KNOWN_HOSTS" -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
  -L "127.0.0.1:$LOCAL_PORT:127.0.0.1:$REMOTE_PORT" "$SSH_USER@$MQ_HOST"
```

Repeat independently for all three nodes; supervise each with a site-approved service manager in production (restart on failure), with key paths outside Git. Verify each from another central shell:

```bash
curl -fsS "http://127.0.0.1:$LOCAL_PORT/-/ready"
curl -fsSG "http://127.0.0.1:$LOCAL_PORT/federate" --data-urlencode 'match[]=up'
```

Create a private endpoint YAML mapping actual inventory aliases to their central forwarded loopback addresses. Example placeholders in examples/central-scrape.yml are not deployment values. The generator verifies exact alias coverage and unique ports.

```bash
read -r -p 'Endpoint map YAML (actual alias: 127.0.0.1:port): ' ENDPOINTS
read -r -p 'New absolute output fragment: ' SCRAPES
python3 "$PACK/scripts/generate_central_scrapes.py" \
  --roster /var/lib/ibmmq-roster/roster.json --endpoints "$ENDPOINTS" \
  --roster-port "$ROSTER_PORT" --output "$SCRAPES"
```

Run the generator with read access to the private roster file (or transferred controller copy). Install central rule files into the central Prometheus configuration directory, merge the two scrape jobs into the *existing* central configuration and append the two rule file paths under rule_files. Preserve every existing job, rule and alertmanager setting. If job names already exist, review and replace only those two owned jobs. Use absolute paths; rule order recording then alert. For HTTPS mTLS use reviewed TLS config and endpoints instead of the loopback generator. Do not change local Prometheus configs.

```bash
cd "$PACK"
python3 -m unittest discover -s tests -v
promtool check rules rules/ibmmq-recording.yml rules/ibmmq-alerts.yml
promtool test rules tests/promtool.test.yml
# after merging into a staged full central config:
read -r -p 'Absolute staged central prometheus.yml: ' STAGED_CONFIG
promtool check config "$STAGED_CONFIG"
```

Only after all checks pass, back up live config/rules, apply the reviewed staged files and reload the central process using its supported service-manager reload procedure (SIGHUP if configured). Confirm /-/ready and /api/v1/status/config. Evaluate rules before importing dashboards. With the default intervals allow multiple scrape/evaluation cycles. Rule freshness is 120 seconds as a starting value for the tested 30-second scrapes; tune only after measured load and clock synchronization.

## 5. Grafana import and acceptance

Create a Prometheus datasource using the central Prometheus address reachable from the Grafana server. If they share a host and namespace, use its configured local URL. Set the datasource scrape interval to the central 30s interval (or the measured configured value) for $__rate_interval. Save and test. Create folder IBM MQ Native HA. Import the eight JSON files from dashboards/ in order using Dashboards > New > Import. Select the central Prometheus datasource from each dashboard's dropdown. Keep stable UIDs. The menu links use the IBM MQ tag. Time picker default 6h, refresh 30s. For large deployments select a cluster/QM and use top-N to control cardinality. The node variable is used on host-level panels; fleet availability is global for selected QMs regardless of node filtering. Historical top-N may change at each evaluation.

```bash
read -r -p 'Central Prometheus URL: ' CENTRAL_URL
curl -fsS "$CENTRAL_URL/-/ready"
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=mq:qm_state'
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=mq:qm_active'
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=mq:node_source_up'
python3 "$PACK/scripts/check_live.py" --url "$CENTRAL_URL" --require-healthy
# Examine actual labels and sample values before accepting queue/channel panels.
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=ibmmq_queue_depth{job="ibmmq"}'
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=ibmmq_channel_status{job="ibmmq"}'
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=mq_nativeha_quorum_members{job="node"}'
curl -fsS "$CENTRAL_URL/api/v1/rules"
```

The state codes:
- 0: all expected observers fresh, no Active reported.
- 1: a single Active with a matching scrape, full observation coverage. This is not a full HA quorum/sync or application health certification; see Native HA panels.
- 2: unknown due to incomplete observations and no reliable Active.
- 3: one Active reported but matching exporter unavailable.
- 4: multiple fresh Active reports.
- 5: one Active and exporter reachable, but incomplete observation coverage.

Expected QM absent from all discovery endpoints remains visible because the central roster survives. A disappearing old exporter during failover does not equal a complete outage if the new active becomes reachable. Test one isolated QM with the previously approved native-failover workflow; verify all others unchanged and exact active count returns to one. Measure scrape gap; no zero-gap claim. For a complete outage test, use synthetic promtool fixtures first and a separately approved isolated lab. Do not stop all production instances.

Add a new QM by the normal bulk workflow including monitoring enrollment, promote the complete new inventory and atomically republish the roster. Confirm it appears without modifying dashboards or federation jobs. Removal uses the same promotion path after approved decommission. Historical samples remain until retention; current roster rows and query-result QM variables reflect current membership after refresh/reopen. No static QM name list in dashboards.

## 6. Last message, DLQ and traffic policy

The exporter catalog does not contain exact last PUT/GET timestamp metrics. Positive counter deltas yield observation time only, which is not the true event time and can trail the last actual PUT. Blank means no observed activity in the chosen history window; it does not mean complete outage. The optional QSTATUS collector below obtains MQ-reported dates/times, since QM start, without browsing or consuming messages. It needs queue monitoring enabled and correct local timezone, and cannot guarantee survival of exact event history across restart. Central max_over_time preserves last observed timestamp within selected retention. Queue recreation can reuse a name; historical timestamps then need review. No payload, IDs, personal content or arbitrary MQ management commands are collected.

DLQ monitoring requires the actual DLQ names and queue exporter selection. Default monitoring excludes SYSTEM.* and AMQ.*; explicitly review how to include the designated DLQ(s) without expanding unnecessary system queues. Configure the dashboard's Approved DLQ regex with those exact names. Do not assume all queues named DLQ are the real QM dead-letter queue. Apply per-queue business idle/age/latency SLO alerts only after owner-approved thresholds; idle queues can be normal. Queue status data is not end-to-end business delivery confirmation.

### Optional QSTATUS textfile collection (lab before production)

The script reads local discovery, then runs only DISPLAY QSTATUS of eligible Active QMs under an explicitly approved non-root MQ command user. It rechecks discovery before publishing, writes one atomic .prom file, skips blank/ambiguous date/time and suppresses raw MQSC output. At scale, MQSC status polling has a cost. Start at two minutes or longer, measure with 27+ QMs and tune. No new grants are made by this pack. Use a dedicated approved identity with minimum display permissions and verify it can execute this command locally; do not grant full MQ administration for monitoring. Treat clock drift, DST ambiguity or unavailable data as unknown. Validate timezone of actual MQ output; do not assume UTC.

On one MQ node first, as authorized operator:

```bash
read -r -p 'Exact installed MQ bin path: ' MQ_BIN
read -r -p 'Approved read-only MQ command account: ' MQ_USER
read -r -p 'Local Active test QM: ' TEST_QM
read -r -p 'Local discovery port: ' DISCOVERY_PORT
read -r -p 'MQ-reported IANA timezone: ' MQ_TIMEZONE
read -r -p 'Actual Node Exporter textfile collector directory: ' TEXTFILE_DIR
printf '%s\n' 'DISPLAY QSTATUS(*) TYPE(QUEUE) LPUTDATE LPUTTIME LGETDATE LGETTIME' END \
  | sudo runuser -u "$MQ_USER" -- "$MQ_BIN/runmqsc" "$TEST_QM"
sudo install -d -m 0755 /usr/local/lib/ibmmq-observability
sudo install -m 0644 "$PACK/scripts/qstatus_textfile.py" /usr/local/lib/ibmmq-observability/
export QSTATUS_OUTPUT="$TEXTFILE_DIR/ibm_mq_qstatus.prom"
sudo /usr/bin/python3 /usr/local/lib/ibmmq-observability/qstatus_textfile.py \
  --discovery-port "$DISCOVERY_PORT" --mq-bin "$MQ_BIN" --mq-user "$MQ_USER" \
  --timezone "$MQ_TIMEZONE" --output "$QSTATUS_OUTPUT"
sudo cat "$QSTATUS_OUTPUT"
```

Verify a known test queue receives a message via an approved existing client test, then compare LPUTDATE/LPUTTIME with the emitted timestamp. Test an empty idle queue, blank time, failed authority, and failover. If accepted, deploy via Ansible or equivalent controlled change on all three nodes (same scripts and units, node-specific verified inputs). The timer defaults are editable; set Timeouts to the measured capacity. Root service writes to the approved existing textfile directory while the MQ command runs as the non-root identity. Place root-owned script/config in trusted directories; check textfile dir ownership and no untrusted symlink aliases.

```bash
printf 'DISCOVERY_PORT=%s\nMQ_BIN=%s\nMQ_USER=%s\nMQ_TIMEZONE=%s\nQSTATUS_OUTPUT=%s\n' \
 "$DISCOVERY_PORT" "$MQ_BIN" "$MQ_USER" "$MQ_TIMEZONE" "$QSTATUS_OUTPUT" \
 | sudo tee /etc/mq-qstatus.env >/dev/null
sudo chmod 0600 /etc/mq-qstatus.env
sudo install -m 0644 "$PACK/examples/mq-qstatus.service" "$PACK/examples/mq-qstatus.timer" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mq-qstatus.timer
sudo systemctl start mq-qstatus.service
sudo journalctl -u mq-qstatus.service -n 50 --no-pager
```

No new Prometheus jobs are necessary for the optional metrics if the existing Node Exporter textfile collector is enabled and federated. Validate collection success, known timestamps and no stale publication after a role change. Metadata can reveal queue names; restrict access.

## 7. Production gates, problems and rollback

- Missing fleet rows: check independent roster, its scrape, recording rules, current inventory, job names and labels. Do not substitute zero for unknown. If source job names differ, update central selectors in a reviewed change.
- Missing queue/channel data: compare actual label samples and configured exporter filters/OAM/MONQ/MONCHL. Metric HELP/TYPE alone cannot establish values, label cardinality, vendor enum codes or percentage scaling. Use Explorer. Do not add blanket channel-down alert to every configured inactive channel.
- Verify every critical Grafana panel and data type using actual API samples. Verify rules with promtool on installed version, then evaluate rule/alert state in central Prometheus. Configure Alertmanager and test a synthetic notification before on-call acceptance.
- Tune default 80/95% queue depth, 10% filesystem, freshness, observation windows and alerts against operational SLOs. Queue depth alerts are technical capacity alerts, not business SLA. Disable/tune no-input-handle warning for queues where that is expected. No hardcoded queue or channel policy is assumed.
- Collect scrape duration, sample count, series cardinality, TSDB growth, disk, CPU and exporter load during 27+ QM workload and failover. Central federation every 30s of all job series can be expensive; use measured retention, approved selectors and capacity.
- A single central Prometheus/Grafana is a monitoring SPOF. Production may need redundant independent central scrapers, HA storage and notification deduplication; these deployments are outside this dashboard pack. Monitor central reachability out of band.
- Missing data areas: exact per-message payload or ID, actual app end-to-end delivery, client availability, per-certificate expiry, security/audit logs and OS/Node Exporter optional collectors cannot be inferred. Add explicit probes or log integrations later. Native HA status codes, percentages and ambiguous units should be verified before custom thresholds.
- Rollback: export Grafana dashboards before replacing their UIDs; restore prior JSON. Restore central Prometheus config/rules from backup and reload after promtool checks. Disable only new roster/federation services after removing their central scrape jobs. Optional QSTATUS rollback: disable its timer, stop its service and remove only its own .prom file after review. Preserve all MQ data, local Prometheus TSDBs, existing inventory, monitoring services and Web Console. Do not stop any MQ merely to remove dashboards.

## References

- IBM MQ 10 DISPLAY QSTATUS: https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-display-qstatus-display-queue-status
- IBM MQ exporter project (Native HA metric labels): https://github.com/ibm-messaging/mq-metric-samples
- Prometheus federation: https://prometheus.io/docs/prometheus/latest/federation/
- Prometheus rule unit tests: https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/
- Grafana template variables: https://grafana.com/docs/grafana/latest/datasources/prometheus/template-variables/
- Grafana import: https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/import-dashboards/
- Grafana offline DEB preparation: https://grafana.com/docs/grafana/latest/setup-grafana/installation/debian/


---

## Appendix 15 — docs/BULK-QUEUE-MANAGERS.md

Original source `docs/BULK-QUEUE-MANAGERS.md`.

# Bulk Native HA queue managers — RC6 candidate

The bulk orchestrator runs the existing supported `add-qm.sh` prepare / activate and isolated health entrypoints against private, successive inventory snapshots. The original inventory is never overwritten. There is no fresh deployment, deletion, guessed adoption, automatic failover, shared storage, or internet dependency in this workflow. The controller serializes one new QM across the same three hosts at a time. This is a staged candidate for a dedicated three-node lab; it is **not** IBM MQ runtime-certified for commercial production or 27 active workloads.

## Plan 27 or more QMs

1. Start with the **authoritative private inventory containing every existing QM** and every current monitoring port. Verify exact MQ version, three members of each group, all groups healthy, and approved product licensing. Do not select one server as global Active: each QM owns its own role.
2. Reserve listener and replication ranges and the existing monitoring, discovery, SSH, NGINX and environment-specific ports. Ensure network reachability/firewall policy is handled externally. Measure CPU, RAM, FD, log/data I/O and network under a one-node failure; choose the maximum QM count, free reserve and estimated per-QM data capacity explicitly. The `capacity` manifest fields are operator thresholds/estimates, not performance or sizing claims.
3. Copy `bulk-qm.example.yml` outside the checkout, restrict its permissions and create its uniquely named empty private state directory. Set the approved CA fingerprint. Supply a `queue_managers` entry for each desired new QM (to add 27, list all 27 unique names). Do not commit the manifest, state or PKI.

```bash
read -r -p 'Private authoritative inventory directory: ' INV
read -r -p 'New private bulk manifest file: ' BULK
umask 077
cp -n bulk-qm.example.yml "$BULK"
chmod 600 "$BULK"
# Edit privately; pre-create the chosen state_dir with mode 0700, owner controller user.
bash bin/bulk-qm.sh plan "$INV" "$BULK" > /secure/private/bulk-plan-review.json
```

`plan` does not write controller state or contact target servers. Review the JSON (also private): `steps[].site`, `steps[].request`, `steps[].fingerprint`, `final_site`, `final_monitoring_ports` and aggregate requested log/data space. Allocation is deterministic by sorted QM name, reserving explicit assignments before consuming free ports. Ports are globally distinct (even across port classes); exhausted pools, unknown inputs, an existing/duplicate name, monitoring map mismatch, invalid ports or an exceeded maximum QM count are rejected. Each step's minimum disk-free threshold = all remaining requested log extents + estimated remaining data + final free-space reserve, per MQ node. The current single-QM playbook checks both target data/log filesystem free space and availability of that step's ports before creating a QM. Conservative separate filesystem checks can reject placements that actually fit; measure and approve alternatives rather than weakening checks. Live capacity/readiness is not proved by an offline plan, and a count limit does not certify performance. Use measured per-node resource and storage values to set the explicit capacity thresholds before authorizing a batch; the manifest guard is not a capacity benchmark or sizing certification.

## Apply and resume

```bash
# After change approval, set authorize_add: true in the private manifest.
bash bin/bulk-qm.sh apply "$INV" "$BULK" --ask-pass --ask-become-pass
```

The orchestrator records the immutable plan and private `progress.json` journal, and materializes `state_dir/<QM>/inventory`, `request.yml` and `add/` for every approved entry. The first entry that needs externally signed replication certificates stops the batch with **exit code 3 (`WAITING_FOR_PKI`)**, not success. No other QM is prepared while the current one is incomplete. Sign the current entry's three public CSRs at `state_dir/<QM>/add/csr/<node>.csr` with the approved CA, following [ADD-QUEUE-MANAGER.md](ADD-QUEUE-MANAGER.md). Put only public signed certificates and CA into `state_dir/<QM>/add/signed` (expected `<node>.crt` files and `replication-ca.crt`). Each distinct node/QM retains its own private key. Use a central approved signing process; never place a CA private key in batch state.

```bash
bash bin/bulk-qm.sh resume "$INV" "$BULK" --ask-pass --ask-become-pass
# Repeat after signing the next entry until exit 0.
bash bin/bulk-qm.sh validate "$INV" "$BULK" --ask-pass --ask-become-pass
```

The journal stages include `pending`, `preparing`, `prepared`, `activating`, `isolated_ready`, optional integration checkpoints (`monitoring`, `monitored`, `app_preparing`, `app_prepared`, `app_activating`, `app_ready`, `web_applying`), and `complete`. A command failure stops the batch and leaves the same phase in progress; the next invocation replays only the existing safe checkpoint-aware entrypoint. A completed entry is rechecked through its live health/ownership readback before skipping it, with application-aware validation and optional monitoring and Web readback when requested. This conservative validation may repeat earlier group checks as the batch grows. If partial node creation, an ambiguous certificate import, a changed source inventory, changed manifest/plan, altered private inputs, drift, or health failure is detected, stop and inspect that exact checkpoint. Do not falsify progress, remove markers, change the original inventory, run fresh deploy, or delete an existing QM to make the workflow continue. `validate` requires a fully completed batch and performs read-only acceptance for every entry with optional application/monitoring/Web checks. It does not certify actual application messages or browser connectivity.

The operation lock serializes cooperating commands on the same controller for the same three MQ target management addresses, including different private snapshots. It is not a distributed lock: prohibit other controllers, human changes and non-cooperating commands during the approved change window. Release the change window only when the current step is in a known safe state. An offline signing pause releases the lock, so the operator must retain change ownership across pauses. No concurrent storage/HA maintenance or certificate rotation is permitted. If an application not included in the immutable integration plan is exposed early, the isolated health validation deliberately refuses to continue. Do not make out-of-band changes to an in-progress batch.

## Optional automatic integrations (before the next QM)

By default, the batch only creates isolated QMs. Before generating the initial plan, optionally add the following structure to the private bulk manifest. Every input is separately approved and private (mode 0600, absolute path outside Git); the contents are copied into the immutable step plan. Do **not** put a password or private key in any manifest.

```yaml
integrations:
  # Optional: approved existing exporter configuration; all new QMs will be enrolled.
  monitoring_config: /secure/private/monitoring.yml
  # Optional: approved application configuration per named new QM.
  applications:
    QM02: /secure/private/QM02-application.yml
    ORDER_QM: /secure/private/ORDER_QM-application.yml
  # Optional: only if actual signed leaf pins already exist. For new QMs omit web here.
  web:
    QM02: /secure/private/QM02-web.yml
    ORDER_QM: /secure/private/ORDER_QM-web.yml
```

For fresh QMs, omit the `web` mapping: actual leaf certificate pins cannot be known before CSR signing. Use the late Web batch mode below after application enrollment. The initial `web` mapping is intended only when all actual approved pins and prerequisites already exist; do not guess pins. All configs are validated before the first remote command. Application identity names must be distinct across entries, and all three client DNS names must be specified in inventory. Web requires the separate application config, distinct approved channel name, matching application CA pins, and the original encrypted Vault. Do not use shared privileged identities. Plan output contains private metadata and paths, so keep it protected.

After creating each new QM and verifying 3/3 health, the batch automatically runs these requested stages, in order, before preparing the next QM:

1. Monitoring enrollment (optional): preserve current port assignments and run the existing inventory-approved monitoring workflow. This workflow can refresh shared discovery or restart exporters whose inputs changed; approve that scope explicitly.
2. Application prepare (optional): create only approved new identities and per-node keys/CSRs. If application certificates are not yet present, exit 3 with `WAITING_FOR_PKI`; sign via the approved independent application CA process. See [ADD-QM-APPLICATION.md](ADD-QM-APPLICATION.md), using `state_dir/<QM>/add/application/signed`. Then run `resume` to activate, enable the separately approved listener and verify TLS/CCDT/OAM and health.
3. Web apply and verify (optional): after the separately approved bridge channel/CHLAUTH/OAM and remote CA trust have been provisioned and the per-QM remote-admin certificates/JKS have been signed, imported and independently verified, use `add-qm-web.sh` to register the requested QM in the **official IBM MQ Web Console** on all MQ nodes. The initial deployment can provision the Web bridge automatically; the add-QM application stage currently provisions application objects only. New-QM Web bridge objects and remote CA trust require a separate approved provisioning step. The Web stage still requires the per-QM remote-admin CA-signed client certificates and node-local JKS/trust material; it refuses missing/invalid PKI prerequisites and conflicting definitions. See [WEB-CONSOLE.md](WEB-CONSOLE.md). It prompts for the original encrypted Vault when needed; no passwords are placed on a command line. The batch stops at this stage on failure, and `resume` rechecks/retries only the approved step. A registration readback is not proof of actual browser login, remote MQ authentication or successful Web failover; complete the separate lab acceptance.

Omit optional sections or entries that are not yet approved. A configured stage is never silently skipped on failure. If configurations change, retain the original batch and do not edit the manifest/checkpoints mid-flight. Application and Web enrollment planned for existing isolated batch QMs can also use their preserved per-step snapshots and the independent add-QM workflows after the batch is complete; do not re-run the isolated acceptance after a listener has been intentionally exposed. See the Application and Web runbooks for exact commands. No arbitrary runtime QM is adopted and no existing remote definition is overwritten.

An exit 0 creates a **candidate** `state_dir/final-inventory` plus `state_dir/final-monitoring-ports.yml` (and `final-monitoring.yml` if requested). Review, preserve the original inventory and each immutable step snapshot, and promote the candidate under change control. Do not use the expanded final inventory with an older step's own add request (its fingerprint requires the original step inventory). A successful batch without optional integration does not mean monitoring/Web is enabled. If monitoring was deferred, combine final port map with the approved original monitoring config and run `bin/run monitoring` with the reviewed final inventory following [MONITORING.md](MONITORING.md).

## Batch Web enrollment after fresh certificate signing (recommended)

For a fresh batch, supply only the optional `applications` (and, if approved, monitoring) integration at first. Complete `apply`/`resume` and `validate`, sign distinct application leaves, prepare the dedicated certificate-only management bridge and node-local remote Web JKS, and collect the **actual** DER SHA256 pins. Follow [WEB-CONSOLE.md](WEB-CONSOLE.md) for all prerequisites and checks. Do not edit the initial bulk manifest, private plan or journal to inject these new pins.

Create a separate **0700** private directory outside the checkout containing only selected, independently approved **0600** `<QM>.yml` files, one from `add-qm-web.example.yml` for each QM to enroll. Each must correspond to an application-enabled completed entry in the original bulk plan (never an arbitrary preexisting QM). Set `authorize_web: true` only after review, including the actual signed leaf pins and original encrypted Vault path. The directory can select all 27 new QMs or a smaller approved subset.

```bash
read -r -p 'Private per-QM Web manifests directory: ' WEB_DIR
bash bin/bulk-qm.sh web-enroll "$INV" "$BULK" "$WEB_DIR" --ask-pass --ask-become-pass
```

This mode verifies the immutable original plan and completed journal, validates every selected manifest, verifies approved application CAs and actual signed server leaf fingerprints against the Web manifest on the controller, and checks prior application state. It preserves separate immutable Web inputs under `state_dir/web-enrollment-inputs/` without changing the bulk plan or journal. It then uses the original per-QM inventory and add request to automatically run official Console registration and readback serially on all three nodes. Actual node-local Web leaf pins/bridge are verified by the single-QM wrapper before each mutation. A missing or mismatched prerequisite or failed registration stops the sequence; rerun the same command after controlled recovery. Matching definitions are preserved; conflicting definitions are rejected. An additional subset may be supplied in another approved directory, but a previously saved per-QM Web manifest cannot be changed by this mode.

This is additive registration and readback, not automatic creation of Web bridge/JKS, and it does not prove browser connection or resolve the historical authentication issue. Complete real browser and failover acceptance in an approved lab. No existing Remote QM is overwritten. `validate` remains the original batch workflow validation and does not retroactively claim subsequent Web enrollment; rerun `web-enroll` to repeat registration/readback checks on that separate selection.

There is no automatic rollback that deletes a QM, private key or messages. Stop at a failed checkpoint, preserve state and recover under [RECOVERY.md](RECOVERY.md). For deployment/upgrade use the approved release and lab qualification procedure; no operational certification is supplied by the local fixture tests.


## RC7 Web Console automation

For each QM that must appear automatically in the IBM MQ Web Console, include its approved Web enrollment in the bulk manifest and run the existing Web apply stage after application/channel/OAM provisioning. The Web apply stage requires autodiscovery to be enabled and active on all three nodes; after fresh-state checks, all-node preflight and remote readback succeed, RC7 creates the per-node encrypted credential and reconciliation policy automatically. This removes ongoing manual Web registration after all prerequisites pass. New-QM bridge channel, remote CA trust and OAM provisioning are still a separate approved operation; existing bridge users are reused. QMs without completed Web enrollment remain pending and are not auto-registered. See [AUTO-DISCOVERY.md](AUTO-DISCOVERY.md).

## Shared replication CA policy

For an approved environment, multiple Queue Managers may use the same direct-root replication CA. Set `replication_ca_sha256` to the SHA-256 fingerprint of that approved CA certificate. Preserve the same pin for subsequent batches while that CA remains approved and valid. This setting does not configure the signer or issue certificates by itself.

Each QM and each node still requires its own distinct private key and leaf certificate with the node's configured replication DNS SAN and the required EKUs. Keep the CA private key in the approved signing system, never in the batch manifest or target inventory. Verify the CA fingerprint independently before signing. Shared CA use broadens the impact of a CA compromise and expiry, so follow the site's trust policy and rotation process. Existing QMs and their certificates are not changed by planning a new batch.

## Worked lab procedure

For the separate isolated-QM plus monitoring workflow, subsequent guarded Native HA failover and local metric checks, follow sections 13–14 of [RC7 lab installation](RC7-LAB-INSTALLATION-EN.md). This workflow leaves Web enrollment pending. Use the complete latest inventory for subsequent batches and preserve all previous state.


---

## Appendix 16 — docs/ADD-QUEUE-MANAGER.md

Original source `docs/ADD-QUEUE-MANAGER.md`.

# Add a Native HA queue manager (single-QM workflow; retained in RC6)

This independent operation provisions exactly one additional Native HA QM on the three existing MQ VMs. It never runs site.yml, package installation, clean recovery, NGINX, mqweb registration, or existing QM configuration. It does not expose a client listener. An optional, separately approved enrollment command prepares an expanded private inventory and runs the existing monitoring workflow. The new QM remains isolated until separately approved application security and monitoring changes. Developer media is not production licensing; qualify commercial MQ Advanced, supported maintenance, capacity, and organizational PKI first. No live VM test is claimed.

## Prerequisites and boundaries

- Current private inventory must describe **all existing QMs** and exactly three healthy MQ nodes, with DNS replication names. Existing installed release and layout must match the supported deployment contract.
- Schedule an exclusive maintenance/change window for all tools and operators; RC6 supported mutation wrappers share a local cluster lock on one controller/UID, but direct commands and other controllers are not locked.
- Ensure dedicated free log/data capacity on each independent local filesystem, correct DNS on every node, and externally approved replication firewall reachability. Reserve all TCP ports, including exporter ports and any external allocations.
- QM names may start with A-Z and contain uppercase letters, digits and underscores (up to 48 characters). The full-install PKI plan may impose additional length limits for generated certificate names.
- Obtain a dedicated, approved direct-root replication CA; verify its SHA256 fingerprint independently. This workflow does not transfer CA or endpoint private keys.
- Use an immutable private inventory snapshot during both phases. Do not add the new QM to that snapshot until activation is complete. Do not reuse deployment state.
- Only a fully prepared three-node checkpoint can be retried automatically. Partial creation/import, unknown ownership, drift, or mixed presence must stop for manual review. No automated deletion, force reset, rollback or failover.

## 1. Plan and prepare

From the repository root in the existing Python virtual environment:

```bash
read -r -p 'Private inventory directory: ' INV
read -r -p 'Private add request path: ' ADD
cp -n add-qm.example.yml "$ADD"
chmod 600 "$ADD"
# Edit every field; keep authorize_add false for plan.
# Create the selected state_dir owned by the controller user with mode 0700.
bash bin/add-qm.sh plan "$INV" "$ADD"
# After change approval set authorize_add: true.
bash bin/add-qm.sh prepare "$INV" "$ADD" --ask-pass --ask-become-pass
```

Preparation checks existing quorum, installed version, registered names, DNS, disk and port conflicts before creating the stopped QM on all three nodes. It generates an independent CMS private key and CSR on each MQ VM and fetches only the public CSR to state_dir/csr/<node>.csr. Never run a fresh installer on this cluster. No client listener is created.

## 2. Sign and activate

Use the approved CA process to issue a separate RSA >=3072 leaf from each CSR. The CN and exact DNS SAN must equal that node's inventory replication_address; no IP SAN. Leaf EKUs serverAuth and clientAuth, digitalSignature/keyEncipherment, no CA rights; SHA256 or stronger. Current RC4 direct-root certificate policy applies (valid at least 30 days, maximum ten calendar years; enforce shorter organization policy separately). Place only the public CA at state_dir/signed/replication-ca.crt and the public leaf at state_dir/signed/<node>.crt for each node. Verify the approved CA pin independently. Never copy a private CA or endpoint key.

```bash
bash bin/add-qm.sh activate "$INV" "$ADD" --ask-pass --ask-become-pass
```

Activation verifies the certificate/CSR key match, chain, pin, SAN, EKU and unique keys before contacting hosts. It extracts only the public CA and personal certificate from each local CMS database to a temporary directory, compares DER fingerprints to the approved values, and removes the temporary public files. It repeats these checks on activation retries. Keep signed public files and CSR files controller-owned and not group/world-writable. Repeated preparation is rejected once activation has begun or the QM is running. It imports the certificates, configures Native HA TLS and validates every local peer/TLS stanza before starting any instance through the installed IBM mqmonitor unit. It checks full quorum, one Active and two Replicas, zero backlog and normal status before enabling new monitor autostart. No application listener is opened. Re-running activation after a complete checkpoint is supported in design; do not assume recovery of an interrupted certificate import.

## 3. Application and monitoring enrollment (separate change)

The separate [application provisioning workflow](ADD-QM-APPLICATION.md) automates new dedicated identities, independent application PKI, MQSC, OAM, CCDT and the listener. It requires separate approval and external CA signing. Remote mqweb registration is excluded from this single-QM application workflow; the separate RC6 [Web Console enrollment](WEB-CONSOLE.md) can be used after security prerequisites are approved. Perform the isolated acceptance and optional monitoring enrollment before exposing the new listener. Do not run original deploy/site.yml to achieve this.

Before opening the application listener, run the separately approved enrollment command from the original immutable inventory and approved monitoring config:

```bash
bash bin/add-qm-enroll.sh "$INV" "$ADD" "$MONITORING_CONFIG" --ask-pass --ask-become-pass
```

This creates an expanded private inventory and monitoring config below `state_dir/enrollment`, verifies the new QM health and checkpoints, and reconciles monitoring using the existing workflow. Existing port assignments are preserved; legacy migration cannot be combined. Review and promote the expanded inventory only after successful validation. It reconciles all inventory QMs, so this is not a guaranteed no-impact operation. Verify HTTP-SD shows the new QM only on its Active and existing targets remain healthy. Web Console registration is not included in monitoring enrollment; use the separate RC6 [Web Console enrollment](WEB-CONSOLE.md). Existing authentication issues and runtime connection tests remain open. External HAProxy and firewall changes remain separate.

## 4. Acceptance and recovery

- Collect dspmq -m <new-QM> -o nativeha -x on all three nodes; verify one Active, two Replicas, QUORUM(3/3), all members in sync, BACKLOG(0), HASTATUS(Normal).
- Confirm original groups still meet same conditions and their clients have no observed outage.
- Verify mqmonitor@<new-QM>.service enabled on all nodes. Check no new client listener is listening; the configured application port is reserved only.
- In staging, test repeated prepare before activation, repeated activate, port collision, wrong CA, DNS failure, interrupted creation and interrupted import, and planned failover/reboot of only new QM. Verify monitoring and client negative probes after separate enrollment.
- On failure retain controller state, CMS files, qm.ini and logs; inspect exact checkpoint. Never issue dltmqm, endmqm against existing QMs, or reinitialize PKI. No rollback that deletes a QM is authorized. The wrapper must use the original inventory snapshot for activation retries.
- Source/CI results are not a production certificate. Complete live three-node tests before promoting this candidate.

## 5. Independent isolated-lab runtime acceptance

The existing full-install verify and failover playbooks assume remote Web Console enrollment. Use this independent acceptance entrypoint before exposing the new isolated QM; for a completed application add `--application-config "$APP_CONFIG"` (see ADD-QM-APPLICATION.md). It is not a production outage test. Use the same immutable inventory snapshot and add-request used at preparation and activation.

```bash
bash bin/add-qm-acceptance.sh health "$INV" "$ADD" --ask-pass --ask-become-pass
bash bin/add-qm-acceptance.sh failover "$INV" "$ADD" --ask-pass --ask-become-pass
# Set TARGET to an actual MQ node alias that is Replica for every QM.
bash bin/add-qm-acceptance.sh reboot "$INV" "$ADD" "$TARGET" --ask-pass --ask-become-pass
```

Health checks include full role maps independently from all three VMs, exact checkpoint ownership, monitor enabled/running, and confirmation that the reserved application port is not listening. Failover requires interactive ISOLATED-LAB approval, stops only the new active monitor, checks both survivors agree on the new Active with 2/3 quorum, attempts restoration in always, and checks all groups return to 3/3. Reboot is separately approved and requires a common replica for every QM; if none exists, stop instead of disrupting an existing active group. Never run these disruptive tests against production or without independent recovery access. If the controller disconnects, always cannot guarantee restoration; use the approved manual recovery procedure in FAILOVER.md. No second node is stopped. Collect sanitized actual logs and record the precise Git commit, MQ version, topology, test start/end, and result.

The fixture suite exercises role election, synchronized recovery, missing peers, wrong identity, duplicate status, backlog, quorum loss and multiple active rejection. It does not execute IBM MQ. Persistent message survival, actual application mTLS/CCDT, HTTP-SD enrollment, web console and production integration remain separate live acceptance gates. Do not mark those passed using these fixtures. Live test status remains unexecuted until a dedicated lab and installed MQ media are available.

For many QMs use [Bulk Queue Managers](BULK-QUEUE-MANAGERS.md); run [capacity planning](CAPACITY-PLANNING.md) and review all requested application/Web/monitoring integrations first.


---

## Appendix 17 — docs/ADD-QM-APPLICATION.md

Original source `docs/ADD-QM-APPLICATION.md`.

# Add-QM application provisioning (retained in RC6 candidate)

This is a separate, explicitly approved operation for a newly created **isolated** Native HA QM. It does not configure existing QMs, change NGINX or register mqweb. The validated implementation profile remains the dedicated IBM MQ Developer lab; do not run disruptive acceptance in production. No live MQ command execution is claimed by CI.

## Inputs and sequence

The inventory must explicitly define `mq_install_path`, `mq_data_root` and
`mq_installation`; these values are not restricted to the default
`/opt/mqm`, `/var/mqm` or `Installation1` layout. The application runner
checks the registered installation with `dspmqinst`, then resolves the target
QM's `Name`, `Directory`, `Prefix` and `InstallationName` using
`dspmqinf`. It proceeds only when the registered installation path/name and
the QM prefix agree with the inventory. It derives the application keystore
and recovery paths from that verified QM data directory; it never guesses a
fallback path. A QM with an alternate per-manager prefix must be represented
by a separately supported inventory contract before enrollment.

1. Preserve the immutable original inventory used for add-QM. Configure a unique `mq_client_connection_host` DNS FQDN on every MQ node **before** creating the add plan. The exact DNS name must resolve to that node from all peers and application clients.
2. Run add-QM plan, prepare, external replication CA signing and activate. Verify 3/3 health. Use optional monitoring enrollment **before** exposing the application listener. Keep original state; review and promote the expanded inventory only after enrollment.
3. Copy `add-qm-application.example.yml` to a private 0600 request outside Git. Set explicit listener/channel names, business queue names/max depths, dedicated **new** OS client identities and the per-queue authorities (put/get/browse/inq only). Use independent, approved application server and client CA SHA-256 pins, separate from replication. The current candidate accepts a direct root with a simple CN-only application client CA subject. It rejects existing OS identity adoption, privileged users, system object names, wildcard grants and CA reuse.
4. Plan and approve:

```bash
read -r -p 'Private application request path: ' APP_CONFIG
cp -n add-qm-application.example.yml "$APP_CONFIG"
chmod 600 "$APP_CONFIG"
# Edit variables, CA pins; keep authorize_application false for plan.
bash bin/add-qm-app.sh plan "$INV" "$ADD" "$APP_CONFIG"
# After change approval set authorize_application: true.
bash bin/add-qm-app.sh prepare "$INV" "$ADD" "$APP_CONFIG" --ask-pass --ask-become-pass
```

Preparation checks all QMs, original add markers, all client DNS names and identity conflicts on all three nodes; it creates new locked, nologin, dedicated OS identities and unique application CMS server key/CSR per node. The wrapper fetches the public installed CCDT schemas from all three nodes. It does not open a listener.

## External CA signing

Create `state_dir/application/signed` with controller ownership and mode 0700. Use the approved external CA process, never place a CA private key in this repository or copy endpoint private keys between nodes.

- `server-ca.crt`: approved application server root, RSA >=3072, direct-root policy.
- `client-ca.crt`: separate approved application client root, exact simple CN-only subject.
- `server-<node>.crt`: issued from each public `application/csr/server-<node>.csr`. CN and sole DNS SAN equal the inventory client FQDN, EKU serverAuth, correct key usage and lifetime.
- `client-<identity>.crt`: public approved client certificate, CN exactly the identity, no other subject attributes or SANs, EKU clientAuth. The client generates and retains its own unique private key/CSR externally. Do not copy client private keys into the controller state.

CA and leaf signatures, fingerprints, trust-domain separation, CSR key matching, unique key material, EKU, SAN and lifetime are validated on the controller. Existing replication leaf keys cannot be reused. Server and client certificates follow the existing direct-root policy; qualify organization-specific CA chains/rotation separately.

```bash
bash bin/add-qm-app.sh activate "$INV" "$ADD" "$APP_CONFIG" --ask-pass --ask-become-pass
```

Activation validates the identical vendor CCDT schema and writes `state_dir/application/application.ccdt.json` without overwriting conflicting files. Imports and verifies all three application CMS stores before changing MQSC. Only the synchronized Active configures persistent local queues, mTLS SVRCONN, deny-by-default CHLAUTH, exact subject+issuer mappings, per-user dedicated group OAM and a manual listener. It refuses incompatible CONNAUTH instead of weakening it. After readback and SSL refresh, listener control is switched to QMGR and the listener is started. A failed post-start check attempts to disable/stop only that new listener on the still-verified Active. All original QMs are checked again. Do not treat successful MQSC readback as evidence of actual client auth; the external firewall must restrict the approved listener network before exposure.

The generated CCDT contains all three DNS endpoints and the approved channel name. Clients configure their own CMS/JKS with the approved application server CA and their own identity certificate/private key, select the appropriate certificate label and validate server identity according to the client library's supported TLS configuration. Keep server CA trust scoped to this QM. Distribute only the intended public CCDT and public CA plus the separately protected client credential using your approved process.

## Retry and recovery

- Repeated plan is read-only. Repeated prepare is allowed only at the identical complete pre-TLS checkpoint; existing CSR is fetched again. Do not adopt an unrelated account or QM.
- Repeated activate on a complete checkpoint revalidates CMS public certificates, identities, MQSC, OAM and the running listener; no DEFINE/ALTER or grants are repeated. An interrupted CMS import or object creation without a complete checkpoint is not automatically repaired. Mixed checkpoints stop. Preserve state, logs and keys; review before resuming.
- No automatic destructive rollback. Do not run original deploy/site.yml to add an application. Do not remove any existing QM, reset PKI or revoke unrelated permissions. If the controller disconnects after listener startup, recover using approved operator access and inspect the new listener before attempting anything else.

## Required live acceptance

Run in a dedicated idle lab with the exact installed MQ version and private config. Verify real DNS and cert chain on a separate client; test authorized PUT/GET and denied untrusted/no-cert/wrong-DN clients, denied admin command queue, denied ungranted queue. Confirm actual CHSTATUS SSLPEER, SSLCERTI and mapped nonprivileged MCAUSER from the active QM. Test persistent message survival during controlled failover and verify all QMs return to 3/3. See [production qualification checklist](PRODUCTION-QUALIFICATION.md). Source fixtures do not certify these operations.

Read-only application verification after successful activation:

```bash
bash bin/add-qm-app.sh verify "$INV" "$ADD" "$APP_CONFIG" --ask-pass --ask-become-pass
```

Application-aware lab acceptance uses the same original inventory and completed application config:

```bash
bash bin/add-qm-acceptance.sh health "$INV" "$ADD" --application-config "$APP_CONFIG" --ask-pass --ask-become-pass
bash bin/add-qm-acceptance.sh failover "$INV" "$ADD" --application-config "$APP_CONFIG" --ask-pass --ask-become-pass
bash bin/add-qm-acceptance.sh reboot "$INV" "$ADD" "$TARGET" --application-config "$APP_CONFIG" --ask-pass --ask-become-pass
```

The wrapper verifies the completed application checkpoint and actual TLS/OAM/listener state before and after the lab operation. It verifies the reserved application port listens only on the elected Active. This still does not prove message delivery or persistence; run the explicit client tests with a dedicated lab queue.

For serial multi-QM lifecycle orchestration with optional application/monitoring and remote Web registration, see [bulk provisioning](BULK-QUEUE-MANAGERS.md). Remote-admin certificate and security requirements remain distinct; do not use application CA or bypass CHLAUTH to repair Web Console.


## Web bridge provisioning for the approved QM

For the **initial deployment**, the application template defines the dedicated
Web bridge channel and exact deny-by-default CHLAUTH mappings, and
`tasks/remote-oam.yml` applies the approved minimum console authorities on the
verified Active. Bridge account names come from the approved inventory
identity contract, not the queue manager name.

For the **add-QM workflow**, `bin/add_qm_app_objects.py` only configures the
application channel, its application users/queues and listener. Remote-console
CA import into the application CMS, dedicated Web channel/CHLAUTH and approved
Web OAM must be separately provisioned and verified for this new QM before
`add-qm-web.sh` can register it. The Web stage verifies these prerequisites and
does not create them implicitly or relax access. Existing bridge identities and
certificates must match the immutable identity mapping. See
[WEB-CONSOLE.md](WEB-CONSOLE.md) and [STAGE10-INTEGRATION.md](STAGE10-INTEGRATION.md).


---

## Appendix 18 — docs/AUTO-DISCOVERY.md

Original source `docs/AUTO-DISCOVERY.md`.

# RC7 Native HA Auto Discovery and Web Reconciliation

**Implementation status:** Local Native HA discovery, durable transition snapshots, and policy-gated Web Console reconciliation are implemented on `feature/rc7-production-multi-qm`. Approved bulk workflows enroll new QMs in monitoring; runtime discovery of unknown QMs is read-only. Live production qualification remains pending. Do not treat CI/unit tests as proof of production readiness.

## Architecture and safety boundaries

Each MQ node runs a read-only discovery agent. It enumerates local QMs with IBM MQ `dspmq -o all`, then queries each independently using `dspmq -m QM -o nativeha -x`. It understands IBM MQ 10 documented return code 5 (`Queue manager running`), Native HA roles, explicit `Not configured`, transitional health states, and quorum. Unknown command output remains unknown; standalone QMs are classified only when IBM explicitly reports `ROLE(Not configured)` or `GRPROLE(Not configured)`.

The agent writes an atomic local snapshot and bounded transition summary. Each QM observation has its own timestamp; a per-QM query timeout marks that QM unknown and leaves other observations independent. It reports first-seen QMs, role/health changes, node reboot, stale state, unknown observations, and QMs no longer present in the current enumeration. A new QM is pending until a node-scoped approved Web policy is generated by the existing add-QM Web enrollment workflow.

The separate Web reconciler runs as `mqm` on each node every five minutes for QMs with an approved policy. It validates a fresh local Native HA snapshot from the current OS boot (three members, 3/3 quorum, unique Active, all members in sync and Normal), runs the existing IBM-aware Web preflight, checks the exact remote definition, and only adds a missing definition. Existing exact definitions are preserved. Cooperating registration helpers serialize updates to the shared local remote configuration; a busy timer retries without a success checkpoint. Conflicts, stale state, incomplete prerequisites, bad credentials, and unrecognized states fail closed.

The feature does **not** create QMs, users, channels, OAM grants, CHLAUTH/CONNAUTH rules, certificates, private keys, CCDTs, or MQ listeners. It does not alter Native HA elections, restart queue managers or mqweb, overwrite/delete remote registrations, or change application traffic. The existing bulk provisioning and add-QM application workflow remains responsible for creating the approved MQ objects and preparing the per-QM Web prerequisites.

## Components and runtime

### Local discovery

- Agent: `/opt/mq-exporter/autodiscovery.py`
- Root-owned config: `/etc/mq-exporter/autodiscovery.json` (0640, group `mqm`)
- Unit: `ibm-mq-autodiscovery.service`
- State directory: `/var/lib/ibm-mq-autodiscovery/` (systemd-created, `mqm`, 0750)
- Snapshot: `/var/lib/ibm-mq-autodiscovery/state.json` (atomic, 0600)
- Default poll interval: 30 seconds; accepted range 10–300 seconds.
- Stable node identity is rendered from Ansible `inventory_hostname`, not guessed from DNS.

### Per-QM Web reconciliation

- Agent: `/opt/mq-exporter/web_reconcile.py`
- Approved policy: `/etc/mq-exporter/web-policy/QM.json` (root:`mqm`, 0640)
- Host-bound encrypted credential: `/etc/credstore.encrypted/ibm-mq-web/QM` (root, 0600)
- Unit: `ibm-mq-web-reconcile@QM.service`
- Timer: `ibm-mq-web-reconcile@QM.timer` (five-minute interval with jitter)
- Checkpoint: `/var/lib/ibm-mq-web-reconcile/QM.json` (atomic, 0600)

The encrypted credential is created from the existing Vault-derived per-node/per-QM Web JKS password using `systemd-creds --with-key=host`. The service receives it through `LoadCredentialEncrypted=`; the plaintext is not stored in the repository or a persistent plaintext file. Existing encrypted credentials are decrypted and compared before reuse. A mismatch is refused; credential rotation must be an explicit operation.

## Enable local discovery

In the private monitoring configuration, set:

```yaml
monitoring_autodiscovery_enabled: true
monitoring_autodiscovery_poll_interval: 30
```

Deploy using the existing monitoring wrapper, inventory and private variables. The setting is opt-in and defaults to false. The agent's policy directory is `/etc/mq-exporter/web-policy`; the agent reads only root-owned, non-writable, node-matching policy files in that directory to derive the approved-QM state. No static per-QM allowlist needs to be maintained.

## Enable automatic Web reconciliation

1. Deploy and verify the RC7 autodiscovery service on all three MQ nodes.
2. Run the existing `add-qm-web` apply workflow for the approved QM after the application/channel/OAM and PKI prerequisites have passed.
3. The workflow already verifies all three nodes, validates the approved plan, checks the active listener, registers only missing remote definitions, and performs exact readback.
4. The `add-qm-web` apply workflow requires the autodiscovery service to be enabled and active on all three nodes and waits for a fresh, node-matched observation of the QM before any remote-registration mutation. After successful Web preflight and exact readback, it creates the node-scoped approved policy and host-bound encrypted credential, installs the per-QM systemd timer, and performs one initial idempotent reconciliation.
5. The timer checks the local Native HA state and Web prerequisites every five minutes. It does not modify an existing exact remote definition.

A manually created QM without a policy generated by the approved Web enrollment workflow remains pending and is never enrolled merely because it was discovered. Bulk QM provisioning can continue to use the existing bulk workflow; its per-QM application and Web steps produce the policy and encrypted credential automatically.

## Verification

On each MQ node:

```bash
sudo systemctl status ibm-mq-autodiscovery.service --no-pager
sudo journalctl -u ibm-mq-autodiscovery.service -n 50 --no-pager
sudo -u mqm python3 -c 'import json; d=json.load(open("/var/lib/ibm-mq-autodiscovery/state.json")); print(json.dumps({"node":d["node"],"observed_at_epoch":d["observed_at_epoch"],"queue_managers":[{"qmgr":q["qmgr"],"classification":q["classification"],"state":q["state"],"role":q.get("role")} for q in d["queue_managers"]],"transitions":d.get("transitions",[])},indent=2))'
sudo systemctl status ibm-mq-web-reconcile@QM.timer --no-pager
sudo journalctl -u ibm-mq-web-reconcile@QM.service -n 50 --no-pager
```

Replace `QM` with the exact uppercase queue-manager name. The Web reconciler logs only a sanitized result/reason; it never logs credentials, raw helper output, or policy contents.

## Rollback and credential handling

Disable the per-QM timer without changing the existing remote registration:

```bash
sudo systemctl disable --now ibm-mq-web-reconcile@QM.timer
```

Disable local discovery separately if required:

```bash
sudo systemctl disable --now ibm-mq-autodiscovery.service
```

Do not automatically delete the remote definition, CCDT, JKS, truststore, policy, or encrypted credential during rollback. Preserve them for diagnosis and remove only through the approved change process. The host-bound systemd credential is tied to that OS installation; after a host rebuild, re-enroll it through the approved Vault-backed workflow. Do not overwrite an existing encrypted credential when the Vault-derived value differs.

## Test evidence and remaining gates

- `tests/test_autodiscovery.py`: strict IBM MQ 10 parser, documented roles/return codes, atomic state, approval markers, transition handling and fail-closed cases.
- `tests/test_web_reconcile.py`: policy ownership, credential validation, healthy 3-node state, preflight, exact no-op, missing registration add/readback, and conflict refusal.
- `systemd-analyze verify` was run locally against the new service/timer unit structure; encrypted credential encrypt/decrypt syntax was tested with systemd-creds 257.
- GitHub Actions validates repository tests and Ansible syntax on the branch.

Still required before production: CI green on the final commit, Ansible syntax/role validation, and live lab verification on the exact IBM MQ 10.0.0.5 / Ubuntu 24.04 nodes. Test a new QM, a QM with missing Web prerequisites, all three local role placements, failover, quorum loss, a missing remote definition, a conflicting remote definition, credential mismatch, service restart, and timer retry. Dynamic Prometheus exporter enrollment remains a separate unfinished phase.


---

## Appendix 19 — docs/WEB-CONSOLE.md

Original source `docs/WEB-CONSOLE.md`.

# Web console and remote queue managers

Browse `https://<nginx_public_fqdn>:<nginx_https_port>/ibmmq/console/` (omit :443 if default). Import independently verified public frontend CA to approved client trust store, never private CA key. Authenticate using authorized account from encrypted Vault. Test all three remote connections and role enforcement. NGINX routes with client-IP affinity; TLS re-encrypted and backend verified using common inventory SAN. Web sessions may require login after backend failover. Central proxy is a web SPOF; MQ app path remains direct.

Remote console: generated separate client JKS and server truststore per QM per node, separate CCDT, matching `remoteKeyfile`; registration uses private PTY, two interactive passwords, bare absolute CCDT path, validates stored fields without logging secrets, accepts visibility `console` or `['console']`, refuses conflicting definitions. Fresh deploy starts mqweb, registers then restarts only mqweb sequentially. `verify` checks readback again. Registration success is not UI login or authorization proof.

```bash
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
```

Frontend test includes normal DNS resolution, CA and hostname, wrong Host/SNI and IP-only rejection. Backend checks from NGINX to each MQ node use the separate backend trust root. For UI acceptance test login/logout, redirect URLs, CSRF, read-only and regular roles, authorized object action on test queue, and denial of unauthorized action. See IBM MQ 10 docs: https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=mccr-setmqweb-remote-set-mqweb-server-remote-queue-manager-configuration and https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-setmqweb-properties-set-mqweb-server-configuration-properties.

## Remote connection failure investigation (read-only)

The observed manual-lab failure combined MQWB2025E/MQRC2538 and AMQ9776E with a privileged client/mapped identity. This is not proof of a Native HA problem. Do not disable CHLAUTH, remove BLOCKUSER protections, allow privileged MCAUSER, change existing app channels or weaken TLS/CONNAUTH to make console login work. Determine the actual remote channel, source address, client user, presented certificate subject/issuer, active QM and listener. Compare configured remote CCDT, client JKS and trust JKS against the approved dedicated remote-admin trust plan; never print passwords or private keys. On the Active, inspect DISPLAY QMGR CHLAUTH CONNAUTH SSLKEYR CERTLABL, DISPLAY CHANNEL(<approved-web-channel>) ALL, DISPLAY CHLAUTH(<approved-web-channel>) ALL and DISPLAY CHSTATUS for the exact channel. Use the IBM DISPLAY CHLAUTH MATCH(RUNCHECK) documentation with the actual observed source and TLS subject/issuer; do not guess the mapping. Correlate MQWB/AMQ codes with the same connection attempt. Verify the mapped nonprivileged dedicated bridge identity and its approved OAM, and run all three real Web Console role tests. The isolated application workflow provisions the bridge channel, CHLAUTH and OAM; separate remote-admin certificates and node-local JKS remain PKI prerequisites. RC7 automatic reconciliation starts only after successful Web preflight and registration readback.

Use the new sanitized diagnostic helper on the actual Active as mqm. Provide the observed channel, source address, client user and certificate DNs from the same failed connection (no passwords):

```bash
sudo -u mqm python3 acceptance/mqweb-chlauth-diagnose.py \
  --qm "$QM" --channel "$WEB_CHANNEL" --source-ip "$SOURCE_IP" \
  --client-user "$CLIENT_USER" --peer-dn "$PEER_DN" --issuer-dn "$ISSUER_DN"
```

If no client certificate was presented, omit both DN flags. The helper issues only DISPLAY queries, reports selected attributes and error codes, never changes CHLAUTH. Run again with the actual expected nonprivileged bridge identity after a reviewed correction. A simulation of a rule is not a successful MQ Web login.

## RC6 additive enrollment for newly provisioned QMs (source candidate)

Use `bin/add-qm-web.sh` after the isolated add-QM and application provisioning workflows
have completed. This is **the official IBM MQ Console**, not a new dashboard. It registers
only an approved new QM on all three existing mqweb backends. It reuses the original
registration helper, the original encrypted Vault, and the per-QM derived JKS password.
The client-side CCDT contains all three DNS endpoints in stable inventory alias order;
it does not change just because the Active moves. It does not configure or use MQ channel
username/password authentication. Browser authentication is unchanged.

The approved add-QM application workflow creates the per-QM `FOURVM.WEB.SVRCONN` bridge channel, deny-by-default CHLAUTH mappings and minimum bridge OAM from the existing templates. The base installation creates the three non-privileged bridge OS identities (`mqrweb1/2/3`) once on all MQ nodes; they are reused, not manually created per QM. JKS creation, local private-key generation, CSR collection, signed-certificate import and alias verification are automated by the staged `bin/add-qm-web-pki.sh` workflow below. The external CA must still approve/sign the three CSRs and supply the public trust certificates; no private key leaves its MQ node. The separate CMS trust addition and final Web preflight remain required before `add-qm-web.sh apply`. It does not repair or adopt arbitrary manual runtime QMs (including an existing failing FRA_FDCS), and no production or live MQ connection has been tested. Do not copy one peer's keystore identity or global remote encryption key to another node. Keep the application and web-management channels independent.

### Automated node-local JKS workflow

Run this only after the new QM is provisioned, the application bridge and OAM stage is complete, and the original encrypted Vault is available. The workflow is staged because the organization-controlled CA signing step must remain an explicit approval boundary.

1. Generate a unique RSA-3072 private key and CSR on each MQ node. Private keys remain in that node's client.jks; only public CSRs are fetched to the controller.

```bash
bash bin/add-qm-web-pki.sh prepare "$INV" "$ADD" "$WEB" --ask-pass --ask-become-pass
```

The public CSRs are collected under the immutable Web state directory: csr/<inventory-host>.csr. The prepare command requires both add-QM and Web approvals but does not require the future leaf fingerprints; it uses temporary, non-persisted placeholders for planning only. Send each CSR to the approved PKI team. The issued client certificate must have the exact expected bridge CN (mqrweb1, mqrweb2, or mqrweb3), clientAuth EKU, approved key usage, and a chain to the dedicated remote-admin CA. Do not send private keys.

2. Place only the signed public material in the Web state bundle, preserving these exact names:

- bundle/ca/remote-admin-<QM>.crt — dedicated remote-admin CA.
- bundle/issued/<inventory-host>.crt — signed leaf corresponding to that node's CSR.
- bundle/ca/application-server-<QM>.crt — application server CA used by the remote truststore.

3. Update the private Web request's SHA-256 DER pins to the actual approved CA and leaf certificates. Then import the signed material into the node-local JKS stores:

```bash
bash bin/add-qm-web-pki.sh import "$INV" "$ADD" "$WEB" --ask-pass --ask-become-pass
```

Before any MQ node is modified, the controller validates the remote-admin CA constraints and pin, all three CSR signatures and exact expected subjects, each issued leaf's issuer, validity, clientAuth EKU, key usage, public-key match to its CSR, uniqueness and configured SHA-256 pin. The import stage refuses missing files, symlinks, partial stores and an already-existing truststore rather than overwriting it. It imports the leaf into the existing CSR key entry (remote-console), the remote-admin CA as site-ca, and the application server CA into trust.jks as server-ca; it then checks the expected aliases. The existing per-node Vault-derived password convention is used without exposing the password in arguments or logs.

4. On the new QM's three local CMS repositories, add the approved remote-admin CA under the documented remote-ca label using the existing controlled CMS procedure below. Do not change the application identity, existing CA labels, global mqweb remoteKeyfile, or any other QM. Run the normal read-only PKI/Web preflight and then the additive registration workflow:

```bash
bash bin/add-qm-web.sh plan "$INV" "$ADD" "$WEB"
bash bin/add-qm-web.sh apply "$INV" "$ADD" "$WEB" --ask-pass --ask-become-pass
bash bin/add-qm-web.sh verify "$INV" "$ADD" "$WEB" --ask-pass --ask-become-pass
```

If a stage is interrupted, preserve the node-local JKS, CSR, controller state and signed bundle. prepare can re-fetch an existing CSR when the matching JKS/CSR pair is intact. import deliberately refuses an existing trust.jks; inspect and verify a partially imported store before deciding on a separately reviewed recovery. Never delete or regenerate a private key to clear an error. A successful JKS import is not proof of TLS authentication or browser login.

### Prerequisites (read-only verification, no security bypass)

- Preserve the original immutable private inventory and add request from the completed
  add-QM workflow; require the three-node application checkpoint and a healthy listener
  on the elected Active. This enrollment only supports the existing approved developer
  lab layout, not arbitrary commercial deployment layouts.
- Use three separate bridge users already created by the original installation:
  `mqrweb1`, `mqrweb2`, `mqrweb3` corresponding to the sorted MQ-node aliases. Each has
  only its private primary group and is locked/noninteractive. No privileged group
  membership or shared MQ account password.
- PKI team must issue three distinct clientAuth leaves, exact CN matching each bridge
  identity, from one separate remote-admin CA with a simple CN-only subject. Use the
  original per-host Vault-derived JKS password convention from the remote-csr and
  remote-receive tasks, with independent client private keys generated locally, never
  transferred off-node. Existing JKS stores must reside under
  `/var/mqm/web/installations/Installation1/servers/mqweb/fourvm-security/remote/<QM>/`
  with aliases `remote-console` (client private key), `site-ca` (remote-admin CA), and
  `server-ca` (application server truststore). Certificate validity must exceed 30 days.
  The original `remote-key` must be protected and already configured as mqweb's
  `remoteKeyfile` on each host. Do not change global key configuration during enrollment.
- The target new QM's `ssl/application/keystore.kdb` must contain the separate application
  server CA, application client CA and remote-admin CA under `site-ca`, `client-ca`,
  `remote-ca`, and the local identity `qm-application`. Verify all signed leaves, key
  separation, CA constraints, SAN and EKU during approved PKI onboarding; the enrollment
  checks public fingerprints and expiry but does not replace organizational PKI review.
- Use a new dedicated SVRCONN with `SSLCIPH(ANY_TLS12)`, `SSLCAUTH(REQUIRED)`,
  `MCAUSER(nobody)`, an exact deny-all ADDRESSMAP and three exact SSLPEERMAPs for
  CN=mqrweb1/2/3 using the approved remote-admin issuer. Keep the global
  `BLOCKUSER(*MQADMIN)` protection and CHLAUTH enabled. Only use certificate-only
  authentication if the existing IDPWOS CONNAUTH is OPTIONAL or REQDADM with
  `CHCKCLNT(ASQMGR)` on the specific mappings; no CONNAUTH changes are automated.
  Follow the reference `templates/application.mqsc.j2` and `tasks/remote-oam.yml` for
  approved policy, but never replay the entire initial deployment against a live QM.
  Bridge OAM and user-specific role policies need explicit separate security approval
  (especially altusr and admin command access); the verifier checks the documented
  bridge prerequisites, not every possible effective authority or final web-user role.
- Copy only the public approved SHA256 DER certificate fingerprints into the web request
  and point it to the original encrypted Vault file. Both application CA pins must match
  the immutable application plan. Never put credential values in the web request.
  Obtain a public certificate fingerprint using
  `openssl x509 -in CERT.crt -noout -fingerprint -sha256` and normalize to lowercase hex
  without colons. Replace **every** example value and node alias before execution.
  Use an exclusive change window across controllers/operators.

```bash
# From the repository root in the existing controller virtual environment.
cp -n add-qm-web.example.yml "$WEB_CONFIG"
chmod 600 "$WEB_CONFIG"
# Fill the approved pins, node aliases, issuer and original encrypted vault_file.
bash bin/add-qm-web.sh plan "$INV" "$ADD" "$WEB_CONFIG"
# After security/preflight approval, set authorize_web: true.
bash bin/add-qm-web.sh apply "$INV" "$ADD" "$WEB_CONFIG" --ask-pass --ask-become-pass
bash bin/add-qm-web.sh verify "$INV" "$ADD" "$WEB_CONFIG" --ask-pass --ask-become-pass
```

All hostname, certificate and shared-key checks run before registration. The controller
validates the CCDT against the existing application workflow's three identical installed MQ
schemas, checks each live schema's hash, and writes immutable plan/CCDT artifacts below the
new QM's private add-state directory. It verifies all three node views of HA health,
per-node JKS/CMS public fingerprints, and the Active's certificate-only channel and OAM.
It checks each existing remote definition before writing; an alternate unique name for the
same QM, stored MQ login credentials, duplicate records, or CCDT drift is a conflict, not
an instruction to delete or overwrite. A pre-existing exact definition is preserved.
The helper supplies passwords interactively from the Vault via private stdin and a no-echo
terminal, not command-line arguments. All checks use local vendor commands with timeouts
and an Ansible TCP reachability probe. The enrollment uses a controller-local common
operation lock; it is not distributed synchronization.

Only missing registrations are added. No automatic mqweb restart is required by this
workflow; IBM documents that a newly registered remote QM appears when the remote list
is refreshed. No global setting, queue object, operating system identity, application
listener or application channel is modified by this workflow. If registration was
interrupted, rerun with the original immutable inputs: complete matching definitions
are skipped, absent definitions are added, and ambiguous state stops. Do not manually
reset `remoteqmgrs.json`, change `remoteKeyfile`, delete records, or assume successful
credential encryption on conflicting readback. Inspect only sanitized diagnostic codes
using the approved incident procedure.

### What the result means / acceptance gate

`discovery: synchronized`, `registration: readback_verified` and
`tcp_listener: reachable` are independent checks. They do **not** prove successful
authenticated MQ connections; the output deliberately reports
`authenticated_console_connection: not_verified`. Do not substitute the admin REST
gateway for this check: it has a different MQ data path. Before production acceptance,
refresh the remote list and use the exact <QM>-remote identifier on every backend
(through normal approved TLS and without relaxing NGINX/host security). Exercise all
Web roles, open the target QM objects, test authorized and unauthorized lab actions,
and correlate the exact client source, SSL subject/issuer and MCAUSER on the active
SVRCONN with DISPLAY CHSTATUS and the MQWB/AMQ logs. Re-test after a controlled isolated
lab failover and verify the original CCDT works without re-registration.

Official references:
- [IBM MQ 10: adding a remote QM from the command line](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=mcarqm-adding-remote-queue-manager-mq-console-from-command-line)
- [IBM MQ 10: mqweb properties and remoteKeyfile](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-setmqweb-properties-set-mqweb-server-configuration-properties)
- [IBM MQ 10: CHLAUTH and CONNAUTH interaction](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=records-interaction-chlauth-connauth)
- [IBM MQ 9.4: remote Console user authorizations (review against exact 10.0.x installation)](https://www.ibm.com/docs/en/ibm-mq/9.4.x?topic=mcarqm-authorizing-users-administer-remote-queue-managers-in-mq-console)

### Scoped preparation commands for the dedicated web bridge (new isolated QM only)

The commands below are **separately approved prerequisites**, not part of the automatic
registration. Do not execute on existing production QMs or replay the initial deployment.
Use the local existing bridge identity appropriate to each node (sorted aliases as above).
Keep all three new-QM application endpoints inaccessible to business traffic until this is
finished and validated; confirm external access isolation and that no application or admin
TLS channels are in use. IBM documents that refreshing SSL security can stop/restart TLS
channels; if unable to prove the new QM is isolated, stop and obtain a dedicated maintenance
window. Never refresh SSL globally or touch existing QMs.

On each of the three nodes, generate its unique private key/CSR locally:

```bash
sudo -iu mqm
MQBIN=/opt/mqm/bin
QM=QM02                        # replace only with the approved new QM
BRIDGE=mqrweb1                  # mqrweb2/mqrweb3 on their respective nodes
DIR=/var/mqm/web/installations/Installation1/servers/mqweb/fourvm-security/remote/$QM
umask 077
# Stop if the directory or any certificate store already exists. Never regenerate over existing files.
test ! -e "$DIR" && test ! -L "$DIR" || exit 1
mkdir -m 700 -- "$DIR"
# Supply the existing per-node Vault-derived SHA256 password, not an MQ account password.
read -rsp 'Derived JKS password: ' FOURVM_JKS; printf '\n'
export FOURVM_JKS
"$MQBIN/runmqktool" -genkeypair -alias remote-console -keyalg RSA -keysize 3072 \
  -sigalg SHA256withRSA -dname "CN=$BRIDGE" -storetype JKS -keystore "$DIR/client.jks" \
  -storepass:env FOURVM_JKS -keypass:env FOURVM_JKS
"$MQBIN/runmqktool" -certreq -alias remote-console -keystore "$DIR/client.jks" \
  -storepass:env FOURVM_JKS -file "$DIR/request.csr"
unset FOURVM_JKS
```

Send only the public CSR to the approved PKI process and request a direct-root,
clientAuth-only signed certificate matching the exact CN. Verify the approved CA
and leaf fingerprints, chain and CSR key match before import. Place public
`remote-ca.crt`, `leaf.crt` and `server-ca.crt` in the protected directory from approved
sources. On the same node, using its original JKS password:

```bash
read -rsp 'Derived JKS password: ' FOURVM_JKS; printf '\n'
export FOURVM_JKS
"$MQBIN/runmqktool" -importcert -noprompt -alias site-ca -file "$DIR/remote-ca.crt" \
  -storetype JKS -keystore "$DIR/client.jks" -storepass:env FOURVM_JKS
"$MQBIN/runmqktool" -importcert -noprompt -alias remote-console -file "$DIR/leaf.crt" \
  -storetype JKS -keystore "$DIR/client.jks" -storepass:env FOURVM_JKS
# A new truststore only; do not overwrite any existing truststore.
test ! -e "$DIR/trust.jks" && test ! -L "$DIR/trust.jks" || exit 1
"$MQBIN/runmqktool" -importcert -noprompt -alias server-ca -file "$DIR/server-ca.crt" \
  -storetype JKS -keystore "$DIR/trust.jks" -storepass:env FOURVM_JKS
unset FOURVM_JKS
```

On each isolated new-QM instance, after verifying the existing server CMS trust state
and that label `remote-ca` is absent, add only that authorized public remote-admin CA:

```bash
"$MQBIN/runmqakm" -cert -add \
  -db "/var/mqm/qmgrs/$QM/ssl/application/keystore.kdb" -stashed \
  -label remote-ca -file "$DIR/remote-ca.crt" -format ascii
```

If the label exists, compare its exported public SHA256 DER fingerprint instead;
stop on mismatch. No CA/private key replacement. On the agreed current Active of this
new QM only, after verified isolation, create the dedicated channel and deny-by-default
rules using the explicit example below. Replace the issuer with the independently verified
exact simple CA DN. Do not use REPLACE to overwrite any existing web channel or TLS
mapping. Validate existing objects first and stop if present or if quorum is degraded.

```text
DISPLAY QMGR CHLAUTH CONNAUTH SSLKEYR CERTLABL
DISPLAY CHANNEL('FOURVM.WEB.SVRCONN') ALL
DISPLAY CHLAUTH(*) ALL
DEFINE CHANNEL('FOURVM.WEB.SVRCONN') CHLTYPE(SVRCONN) TRPTYPE(TCP) SSLCIPH('ANY_TLS12') SSLCAUTH(REQUIRED) MCAUSER('nobody')
SET CHLAUTH('FOURVM.WEB.SVRCONN') TYPE(ADDRESSMAP) ADDRESS('*') USERSRC(NOACCESS) ACTION(ADD)
SET CHLAUTH('FOURVM.WEB.SVRCONN') TYPE(SSLPEERMAP) SSLPEER('CN=mqrweb1') SSLCERTI('CN=FourVM remote-admin-QM02') USERSRC(MAP) MCAUSER('mqrweb1') CHCKCLNT(ASQMGR) ACTION(ADD)
SET CHLAUTH('FOURVM.WEB.SVRCONN') TYPE(SSLPEERMAP) SSLPEER('CN=mqrweb2') SSLCERTI('CN=FourVM remote-admin-QM02') USERSRC(MAP) MCAUSER('mqrweb2') CHCKCLNT(ASQMGR) ACTION(ADD)
SET CHLAUTH('FOURVM.WEB.SVRCONN') TYPE(SSLPEERMAP) SSLPEER('CN=mqrweb3') SSLCERTI('CN=FourVM remote-admin-QM02') USERSRC(MAP) MCAUSER('mqrweb3') CHCKCLNT(ASQMGR) ACTION(ADD)
```

A security administrator must grant approved OAM to the existing dedicated bridge
identities; no new OS identity per QM is necessary. For each of mqrweb1/2/3, these
are the existing candidate's documented bridge permission prerequisites (scope only
to the new QM, review against organizational policies and IBM role requirements):

```bash
for BRIDGE in mqrweb1 mqrweb2 mqrweb3; do
  "$MQBIN/setmqaut" -m "$QM" -p "$BRIDGE" -t qmgr +inq +setall +dsp +connect +altusr
  "$MQBIN/setmqaut" -m "$QM" -p "$BRIDGE" -t topic -n SYSTEM.ADMIN.TOPIC +sub +dsp
  "$MQBIN/setmqaut" -m "$QM" -p "$BRIDGE" -t queue -n SYSTEM.REST.REPLY.QUEUE +put +get +browse +inq
  "$MQBIN/setmqaut" -m "$QM" -p "$BRIDGE" -t queue -n SYSTEM.ADMIN.COMMAND.QUEUE +put +setall
  "$MQBIN/setmqaut" -m "$QM" -p "$BRIDGE" -t queue -n SYSTEM.REST.REPLY.QUEUE.TZ +crt +inq +dlt
done
```

Review exact bridge and MQWebUser OAM including application object access separately.
Only in the approved isolated new-QM maintenance window, use the vendor TLS reload
procedure for that QM and recheck all three Native HA views. Then run the automatic
registration workflow and perform authenticated Console acceptance above. No automatic
grant, TLS refresh, or bridge provisioning is performed by `bin/add-qm-web.sh`.


## RC7 automatic reconciliation

An approved `add-qm-web` apply requires RC7 autodiscovery to be enabled and active on all three nodes and a fresh Native HA observation before any registration mutation. After preflight and remote-registration readback, it installs a node-scoped policy and host-bound systemd credential. A per-QM timer rechecks Native HA health and the exact remote definition every five minutes. It adds only a missing registration; it never overwrites or deletes an existing definition. See [AUTO-DISCOVERY.md](AUTO-DISCOVERY.md) for credential handling, prerequisites, verification and rollback.


---

## Appendix 20 — docs/CLIENT-CONNECTION.md

Original source `docs/CLIENT-CONNECTION.md`.

# Application client handover

Application traffic uses the configured three MQ listener endpoints, not NGINX. Give developer the QM name, queue name, `FOURVM.APP.SVRCONN`, the generated `<QM>.ccdt.json`, application-server CA, assigned client certificate and securely enrolled private key. Do not give remote-console or CA signing keys, other users' credentials, or backend/web certificates. Clients must use IBM-compatible library, `ANY_TLS12`, select the approved client certificate label, enable supported automatic reconnect and handle retry/duplicate semantics. Validate server certificate chain; for stronger endpoint identity constraints configure approved MQ SSL peer identity controls and test with client owner. Never disable verification.

The installer issues PEM client key/cert; CMS/JKS/PKCS12 enrollment is client-side work. Example Linux client using IBM MQ client + samples: create a dedicated restricted client directory and OS identity matching approved CN. Receive only assigned cert/key and server CA. Convert to approved CMS key repository using reviewed IBM tooling and prompt-protected credentials, select a local certificate label and set `MQCERTLABL` to that label. MQ maps the certificate subject DN to the authorized server principal. The Linux client account name can differ. Use certificate/key handling per your client's IBM docs; do not pass passwords in argv or copy a controller CA key. The resulting directory contains `ccdt.json`, `keystore.kdb`, `keystore.sth`, `server-ca.crt`, owned by client user and restricted. Sample env (replace via interactive inputs):

```bash
read -r -p 'IBM MQ client installation root: ' CLIENT_MQ_ROOT
read -r -p 'Absolute client repository: ' CLIENT_DIR
source "$CLIENT_MQ_ROOT/bin/setmqenv" -s
read -r -p 'Certificate label: ' CLIENT_LABEL
read -r -p 'QM name: ' QM
read -r -p 'Dedicated test queue: ' QUEUE
export MQCCDTURL="file://$CLIENT_DIR/ccdt.json"
export MQSSLKEYR="$CLIENT_DIR/keystore"
export MQCERTLABL="$CLIENT_LABEL"
# As the dedicated client user, with approved sample installation:
"$CLIENT_MQ_ROOT/samp/bin/amqsputc" "$QUEUE" "$QM"
"$CLIENT_MQ_ROOT/samp/bin/amqsgetc" "$QUEUE" "$QM"
```

Use only a dedicated empty test queue and unique non-sensitive test message; never consume business messages. Actual persistent-message and reconnect test required. For negative probes, `bin/run security` first verifies an idle queue and policy. On a prepared isolated client as root (not in app runtime):

```bash
read -r -p 'Approved local client OS identity: ' CLIENT_USER
python3 acceptance/security.py --repo "$CLIENT_DIR" --user "$CLIENT_USER" \
  --certificate-label "$CLIENT_LABEL" --mq-install-path "$CLIENT_MQ_ROOT" \
  --qm "$QM" --queue "$QUEUE" --isolated-lab
```

Define `CLIENT_USER` as the approved unprivileged OS identity. Script tests empty-input MQOPEN, admin-queue denial, application cert on remote channel, missing/untrusted client certificates, and positive post-control. 2059/2397 alone are inconclusive; correlate server TLS logs and verify wrong-DN test separately. No credentials printed, no test messages intentionally written. Actual client enrollment and native probes have not run in packaging sandbox. Validate exact IBM CCDT schema during deployment; application reconnect still depends on client settings.

## Move an existing client identity to a new host

1. Install the approved IBM MQ client and required samples, or the approved runtime library for your application, on the replacement host. Set the installation and repository paths locally. Give the service account read access only to its own client material.
2. Transfer the application CCDT and application-server CA. Restore the authorized identity's CMS repository and stash from encrypted backup, or enroll the assigned certificate and private key in the new client's repository format. Verify the CA fingerprint through the approved channel. Only the assigned identity's private key is needed.
3. Set the local repository path and label. Keep the assigned certificate subject DN and the QM/channel contract. Verify the new host can reach all three listener endpoints listed in the application CCDT. For a different operating system or client library, map these inputs into that library's repository and reconnect configuration.
4. Run the positive test against the empty test queue and check that the new client can reconnect after a separately approved failover. Switch application traffic after successful verification. Retire access from the old host and handle identity revocation or rotation according to the agreed policy.


---

## Appendix 21 — docs/OPERATIONS.md

Original source `docs/OPERATIONS.md`.

# Operations

On controller in activated venv, set `INV` and `CFG` to actual private environment paths. `bin/run verify "$INV" --ask-pass --ask-become-pass` is read-only. Check each node as root/authorized operator:

```bash
read -r -p 'Queue manager name: ' QM
sudo -u mqm /opt/mqm/bin/dspmq -m "$QM" -o nativeha -x
systemctl status "mqmonitor@$QM.service" mqweb.service --no-pager
sudo -u mqm /opt/mqm/bin/dspmqweb status
journalctl -u "mqmonitor@$QM.service" --since '-30 minutes' --no-pager
```

Expect one Active/two Replicas, 3/3 quorum, zero backlog and normal peers. Run `nginx -t`, `systemctl status nginx`, and inspect dedicated access/error logs on proxy. Use systemd to control monitor-managed QMs, not direct `endmqm` (monitor can restart it). Never stop another member while one down. Use externally approved patch/maintenance plan; no rolling upgrade or automatic PKI rotation supplied. Log retention, alerts, dashboards, DR automation are out of scope. Use monitored disk, replication/backlog, listener, certificate expiry, mqweb and frontend availability. Sanitize log excerpts; do not share raw configuration containing credentials.


---

## Appendix 22 — docs/FAILOVER.md

Original source `docs/FAILOVER.md`.

# Isolated lab acceptance: multi-QM failover and reboot

Never run disruptive acceptance in production or against the old manual lab. Confirm hypervisor access, idle dedicated test workload, no concurrent maintenance (including from another controller), full synchronization, and enabled services. Run read-only Native HA verification first. Web acceptance remains a separate check for sites with complete Web enrollment. The inventory must contain **every** registered Native HA QM on all three nodes; the maintenance guards refuse unknown, missing or duplicate QMs. Do not edit the inventory merely to hide an instance. The isolated add-QM acceptance path likewise checks complete registration for disruptive failover/reboot modes; its health-only onboarding path remains unchanged.

```bash
bin/run native-verify "$INV" --ask-pass --ask-become-pass
# Optional separate Web acceptance after all QMs are enrolled:
# bin/run verify "$INV" --ask-pass --ask-become-pass
# bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run native-failover "$INV" "$QM" --ask-pass --ask-become-pass
```

Set `QM` to an approved configured QM. Native HA roles belong to individual queue managers, not to entire servers. If QM01 is Active on node A and QM02 is Active on node B, stopping the IBM monitor-managed instance for QM01 on A does not instruct MQ to stop QM02.

The native failover test:

1. Reads every registered QM on all three nodes; checks each independently observed role map, correct member identity, one Active and two Replicas, 3/3 quorum, zero backlog, in-sync/normal peers, enabled and active monitor.
2. Selects and pins the agreed Active of the one requested QM; prompts for `HAFAIL` approval showing the exact target.
3. Rechecks every group after approval and rejects migration of the selected Active. Reads the selected local role again immediately before disruption.
4. Stops exactly `mqmonitor@<QM>.service` on the approved Active. It verifies the local MQ instance has ended and its monitor is inactive (the unit stop alone is insufficient proof).
5. Checks the remaining two instances agree on the new Active and 2/3 quorum, while **every other** QM remains healthy with 3/3 quorum and no observed role change.
6. Attempts to start only the originally stopped monitor in an Ansible `always` block, then checks unanimous 3/3 role maps and synchronization for every QM before final verification.

A native failover intentionally tests election from the **Active** and is not a Replica-only backup workflow. It does not claim zero client-visible interruption: connections may need to reconnect. For monitor-managed Native HA, IBM documents `systemctl stop mqmonitor@<QM>` and `systemctl start mqmonitor@<QM>`; direct `endmqm` while the monitor is running can trigger automatic restart. `endmqm -x <QM>` is a Replica-only stop primitive for appropriately managed instances, not a substitute for coordinating the IBM monitor service. The command's own safety checks are not a guarantee against simultaneous failures. No automated backup/restore or pause-monitor implementation is supplied.

## Replica-only host maintenance

Pick `TARGET` from the real inventory only if it is Replica for **every** QM. With many QMs distributed across hosts there might be no such node. In that case skip the host reboot and web outage acceptance rather than overriding the checks or forcing unrelated migration.

```bash
bin/run web-failover "$INV" "$CFG" "$TARGET" --ask-pass --ask-become-pass
bin/run reboot "$INV" "$TARGET" --ask-pass --ask-become-pass
```

Web outage checks new HTTPS request while selected mqweb stopped; correlate NGINX upstream logs to prove backend change. The reboot acceptance independently checks exact registered QM inventory and all three nodes' role maps before and again after `REBOOT` approval. It reboots only the common Replica VM; if any QM is Active there, no reboot is attempted. It waits for unanimous full synchronization and normal status of all QMs afterward.

## Safety and verification boundaries

- Run tests serially and use one authorized maintenance controller. Health observations are sequential snapshots, not a distributed transaction. The local pre-stop check reduces, but cannot eliminate, a role change or peer failure racing the command.
- Ansible `always` cannot guarantee recovery if controller crashes or a host becomes unreachable. Use independent operator recovery. If stop/recovery fails, do not stop another member; restore the original monitor or mqweb service manually and verify. No auto-delete/rebuild.
- The maintenance tests are laboratory-only. The Python fixture tests simulate 27 QMs, inconsistent role maps, stale targets, hidden QMs and an individual-instance outage, plus the controller role-agreement CLI. They do not execute MQ or certify IBM MQ runtime.
- For data-survival certification: before controlled failover, commit a unique persistent test message to the isolated empty test queue; verify depth and transaction commit, test client reconnect while Active changes, GET only the designated test message and verify payload, then verify all replicas resync. Automated failover checks only roles/quorum/monitor states, not client transaction semantics or persistent-message survival.
- Confirm NGINX-only outage leaves direct MQ clients available. Record exact timestamps and sanitized evidence per test.

IBM references for version 10:
- [Monitoring, restarting, and ending queue manager instances](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=ha-monitoring-restarting-ending-queue-manager-instances)
- [Viewing Native HA status](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=operating-viewing-status-native-ha-queue-managers)
- [IBM MQ Administration Reference](https://public.dhe.ibm.com/software/integration/wmq/docs/V10.0/PDFs/mq100.refadmin.pdf) (`endmqm`, `dspmq` and Native HA command behavior).

## Native HA acceptance without Web enrollment

`native-verify` checks the three MQ members, synchronized quorum, per-QM role cardinality and monitor units. `native-failover` uses it before and after the existing guarded outage. The selected QM alone is stopped. The full `verify` command still checks Web registration and NGINX. Run Web acceptance separately after onboarding. Native acceptance does not prove client traffic or Web availability.

### Recovery stability gate

After restoring the selected monitor and checking quorum, failover acceptance
waits for all local monitor units to report active for consecutive samples on
each node before final Native verification. Defaults are 180 seconds total,
3 seconds between samples and 3 consecutive samples. Override with inventory
variables `native_monitor_stability_timeout`, `native_monitor_stability_interval`
and `native_monitor_stability_samples` when justified. A timeout fails acceptance
and reports the last observed states. This gate never starts or stops services.
Investigate sustained deactivation with systemctl status and journalctl on the
affected node. The original outage and restoration checks remain in force.

Lab evidence before this change showed a successful role move and subsequent
3/3 health, but final verification caught a deactivating monitor. A later
independent check passed. The new stability gate still requires live lab
acceptance; it does not prove application continuity or central scraping.


---

## Appendix 23 — docs/RECOVERY.md

Original source `docs/RECOVERY.md`.

# RC3 recovery and repeat deployment

Preserve the original inventory, encrypted Vault, private State, MQ data and certificate identities. No change to three MQ hosts plus one NGINX, independent disks, replication TLS, direct CCDT/mTLS, or console OAM.

```bash
bin/run validate "$INV"
bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
```

| Checkpoint | Action |
|---|---|
| Fresh | Clean admission or verified exact package-only MQ |
| Initial client CSR state | Reuse existing client identities; require clean or package-only targets |
| Complete pre-JKS | Original stopped-QM and CMS request checks |
| Signed before CCDT | Read-only resume-web or resume-oam probe; continue only on successful gate |
| Signed after CCDT schema fetch | Validate healthy HA, ownership markers, installed version, CMS/JKS certificates and original Vault; continue CCDT, remote registration, NGINX |
| Unknown/ambiguous | Stop without deletion or credential regeneration |

Late recovery does not reapply MQSC/OAM or restart Native HA. Existing CCDT content must match. Registration restart marker survives interrupted registration. NGINX starts if stopped, reloads when changed, and retains domain-only TLS. External DNS is not managed. The strict web command requires actual DNS plus verified HTTPS; the forced-address probe isolates DNS. Source manifest is not a gate; approved media and DEB checksums remain required.

Partial CSR creation, incomplete certificate import, unrecognized service-start policy, dpkg half-configured state, foreign proxy configuration, changed inventory, broken quorum, or partial MQSC/OAM outside a supported checkpoint requires operator review. Do not remove private state to bypass a gate. This is not a general in-place repair or upgrade system.

Qualification on disposable four-VM lab: fresh install, unchanged rerun, interruption at each supported checkpoint, invalid Vault, mismatched state, package conflicts, frontend DNS failure, positive/negative mTLS, native failover and reboot. Record sanitized evidence outside Git. CI does not certify real MQ runtime or commercial production use.

## RC6 multi-QM operations

Preserve the immutable per-step inventory, add request, accepted public CA and
certificate artifacts, bulk plan and progress journal. Do not edit the journal
to mark a failed action complete. Resume using the same inputs and the same
controller account; completed entries are rechecked through actual health
commands. Unknown mixed provisioning state still stops for manual investigation.
Do not rerun fresh site.yml to resume an add-QM operation.

Controller-local lock files live in the controller user's home directory, not
in the Git checkout or MQ target paths. Locks are held by open file descriptions;
do not remove a lock file to bypass a live operation. Check the owning process
and exclusive change window first. Losing the controller may release the lock
while an SSH operation's result is ambiguous; recover and verify real remote
state before issuing any new command. This does not implement a distributed
lease or recover an arbitrary interrupted remote write.

For web registration readback conflicts, keep the existing remote definitions,
CCDT, keyfile and approved stores unchanged. Continue only missing additive
registrations after verified preflight. Existing FRA_FDCS incident requires
separate live evidence. For source rollback see [Upgrade RC6](UPGRADE-RC6.md).


---

## Appendix 24 — docs/BACKUP-RESTORE.md

Original source `docs/BACKUP-RESTORE.md`.

# Backup and restore policy (not an automated DR solution)

Native HA replication is not a backup. It does not protect against logical deletion, operator error, credential loss or simultaneous site failure. Use an approved IBM MQ-consistent backup procedure and storage policy; determine RPO/RTO, test restore in isolated environment and verify exact IBM release. Do not copy live `/var/mqm` as if it were a consistent backup. Preserve private controller state, encrypted Vault, inventory and configuration in approved encrypted access-controlled backup; protect CA/client keys and service key repositories, stash files, mqweb AES/keyfile and remote definitions. Maintain independently stored passphrases in a password manager. Preserve media hashes and repo version, not proprietary media in Git. Back up NGINX config/public roots and required private key securely. Never put runtime material in source repo.

For a failed fresh install, preserve evidence and restore clean snapshots externally with separate authorization. For real data recovery use documented IBM procedure and test recovery of queue data, TLS trust, authorization, remote registrations, service state and reconnect. Do not use the fresh installer for restore/adoption. Automated backup, rotation and recovery playbooks are not supplied.

## Replace the Ansible controller

1. Record the deployed Git commit, controller dependency versions, wheelhouse or approved package source, MQ media hash, and the current inventory and deployment inputs. Copy the protected environment directory and controller state as a consistent snapshot using encrypted backup and transfer.
2. On the replacement Linux controller, check out the required revision and build the Python 3.12 environment from `requirements.txt` or the verified offline wheelhouse. Re-enroll the target SSH host keys using verified fingerprints and restore the authorized SSH authentication method. Ensure the replacement controller can reach the target SSH ports and resolve the console name.
3. Restore the original inventory, security inputs, encrypted Vault, and state. Preserve private directory/key permissions. Restore the approved package bundles and MQ media. Update only the controller-local absolute paths in `deployment.yml`: `mq_media_path`, `ubuntu_mq_deb_dir`, `ubuntu_nginx_deb_dir`, `release_state_dir`, `release_security_inputs`, and `release_vault_file`. Keep MQ/NGINX host identities, ports, certificate subjects and existing CA pins.
4. With `INV` pointing to the restored inventory directory and `CFG` to the restored deployment file, run:

```bash
bin/run validate "$INV"
bin/run controller-check "$INV" "$CFG"
ansible-vault view --ask-vault-pass "$VAULT" >/dev/null
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
```

Set `VAULT` to the restored path in `release_vault_file` before the Vault check. Omit SSH/sudo password prompts when the configured authentication does not require them. The controller check validates the media and dependency bundles, signed certificate chain, original CA pins, and private key matches without connecting to any VM. The web check validates the existing deployment from the new controller. After those checks, move scheduled operations to the new controller.


---

## Appendix 25 — docs/TROUBLESHOOTING.md

Original source `docs/TROUBLESHOOTING.md`.

# Troubleshooting

| Symptom | Action |
|---|---|
| `clean: false` | Existing MQ/NGINX/data/listener; stop; no deletion/adoption; use fresh targets |
| `MEDIA MEMBER SAFETY` fails | Review exact approved IBM archive; preserve validated safe JRE alias logic; never allow unrestricted symlinks/extraction |
| Offline APT simulation fails | Rebuild complete dependency bundle from matching clean reference and verify hash; no Internet fallback |
| MQ package/version mismatch | Review exact DEB metadata and selected release; no implicit upgrade/purge |
| Quorum 0/3 or no Active | Check native peer topology, replication ports and actual secure connection logs; do not disable TLS; inspect monitor unit and MQ logs |
| Remote registration MQWB1159E | Inspect sanitized invalid-property status; verify bare CCDT path and exact schema; use PTY not raw stdin to vendor; no credential in argv |
| Readback visibility mismatch | Accepted console string or single-item list only; do not authorize messaging or overwrite existing conflicting entry |
| mqweb credential encode fails | Inspect protected Liberty input method/vendor version, not raw password output |
| Frontend DNS mismatch | Network/DNS team correct external record; certificate SAN must match inventory; no IP bypass |
| TLS backend verify fails | Inspect public root/leaf SAN, expiry, SNI and CA fingerprint; no `proxy_ssl_verify off` |
| Old CA password forgotten | Not part of fresh install; do not change existing lab or import old CA; new environments generate new material |
| Partial install | Stop. Save sanitized failure context/private state separately. Never rerun clean deploy against partial state. Clean external snapshots/new targets after fix |

Read-only checks on actual hosts: `dspmq -o nativeha -x`, `dspmqweb status`, `systemctl status`, `journalctl -u ...`, `nginx -t`. Do not paste raw web XML, remoteqmgrs.json, Vault, private keys or process env. If Ansible hides a task output due to no_log, prefer a sanitized diagnostic code, do not remove no_log. See OPERATIONS and FAILOVER for recovery constraints.


---

## Appendix 26 — docs/VALIDATION.md

Original source `docs/VALIDATION.md`.

# Validation status

RC6 is an implementation candidate. Source validation and fixtures do not certify new runtime behavior. Previous deployment evidence is not proof of the RC4 installer. New four-VM runtime qualification remains mandatory.

| Gate | Required result |
|---|---|
| Local source | YAML/Python/shell checks, fixtures, secret review and real Ansible syntax |
| Offline artifacts | Approved publisher digest, exact DEB metadata, dependency closure on clean matching image |
| Clean room | Fresh four VMs, one complete deploy, no manual repair |
| Native HA | 1 Active / 2 Replica per QM, secure replication logs, zero backlog, 3/3 quorum |
| Remote console | Three verified remote registrations, login and correct admin/RO/user rights |
| TLS | Separate valid frontend/backend roots, valid SAN, DNS and negative Host/SNI/IP checks |
| Application | positive PUT/GET, denied absent/untrusted/wrong-DN certificate, cross-channel and unauthorized OAM denial |
| Failover | controlled single active stop, new leader, persistent message survives, client reconnect, recovered full sync |
| Web outage | verify service remains accessible and log-correlated backend switch |
| Reboot | single node returns with unchanged keys and data, all services active/enabled, full sync |
| Multi-QM | repeat with >1 QM; independent role changes, different ports and client identity |
| Repeatability | verify/audit repeatedly; test fresh install and supported checkpoint recovery; unknown partial state must fail closed |
| GitHub | independent secret scan, private repo, CI pass, no media or runtime material |

No commercial license approval, live failover/reboot, installed MQ schema, actual MQ command/JKS/CMS/Liberty behavior, client auth or UI login was verified by this packaging run. Do not tag stable or claim production readiness until independently reviewed evidence passes. The older `VALIDATION-LOCAL.txt` is historical evidence only. See current GitHub Actions for source validation and record new lab acceptance privately.

## RC4 additional gates

| Gate | Required result |
|---|---|
| Peer DNS | All peers resolve on every MQ node; DNS SANs verify; no IP replication literals |
| Discovery | Trusted scraper and local probes succeed; untrusted remote access denied; only healthy local active QMs advertised |
| Monitoring | Explicit Node Exporter and MQ monitoring stages, NGINX exporter from offline bundle; independent QM labels and no-target alert |
| Central rules | promtool checks, actual target ingestion and controlled failover scrape-gap measurement |
| Known open gaps | Underscore QM name support has source fixtures, not runtime qualification; remote web behavior, arbitrary runtime QM enrollment and external HAProxy topology are not qualified |

Do not infer full production parity from passing static fixtures. No clean four-VM run or external HAProxy validation was performed during this review.

## RC5 new-QM gates

See [production qualification](PRODUCTION-QUALIFICATION.md) and [application provisioning](ADD-QM-APPLICATION.md). GitHub CI runs fixtures and syntax checks, not a live IBM MQ cluster. The old release SHA256SUMS and VALIDATION-LOCAL.txt are historical package evidence, not a checksum of the current Git tree. Git commit identity identifies current source. Media and offline DEB integrity checks remain mandatory.

## RC6 additional gates

See [RC6 validation evidence](RC6-VALIDATION.md), [upgrade](UPGRADE-RC6.md)
and [capacity planning](CAPACITY-PLANNING.md). The 27-QM tests exercise planner,
capacity and monitoring fixtures, not live IBM MQ. Registration readback
is distinct from authenticated MQ session and browser authorization evidence.
Controller operations cannot be considered distributed-lock protected.
No backup/DR or automatic certificate rotation is qualified.


## RC7 validation status

RC7 automated validation and outstanding production gates are recorded in [RC7-VALIDATION.md](RC7-VALIDATION.md). CI covers repository tests, source scanning, Ansible syntax and the new systemd Web reconciler service/timer unit syntax. These checks do not replace live IBM MQ 10.0.0.5, mTLS, three-node failover, Web Console authentication or 27+ QM workload testing.


---

## Appendix 27 — docs/PRODUCTION-QUALIFICATION.md

Original source `docs/PRODUCTION-QUALIFICATION.md`.

# Production qualification — evidence gates, not a production certificate

This source candidate is not a certified production release. The GitHub CI runner does not have IBM MQ media, private CA, target VM connectivity or a commercial license. Never run disruptive tests against production or an existing shared workload. Use four dedicated clean Ubuntu 24.04 amd64 VMs (three MQ nodes and one NGINX), the exact licensed MQ fix pack, independent disks, approved firewall/DNS and offline bundles. Keep sensitive output outside Git. Record source commit, package versions, date, exact topology and actual sanitized evidence privately.

| Gate | Actual required evidence |
|---|---|
| Offline installation | Complete fresh deployment on disconnected VMs using approved local DEBs/media; no runtime network download; verify dependencies and vendor versions |
| Repeatability | Repeat supported audit/verify and add-QM plan/prepare/activate; identical completed state; simulate interrupted prepare/import only on disposable lab and prove fail-closed behavior |
| New QM | Separate new QM with underscores, independent log and replication ports, native TLS, 3/3 all nodes; unchanged original groups |
| Application | Separate CAs, 3 unique keys, real MQSC/OAM, client DNS CCDT, positive PUT/GET and negative TLS/DN/OAM probes; verify actual mapped identity |
| Persistent messages | Use only a newly provisioned dedicated empty acceptance queue, put one unique persistent message and commit; record message ID/expected payload; controlled single active outage; reconnect and retrieve only that exact message ID; compare payload and commit; verify full sync. Never clear or consume a business queue |
| Reboot | Single common replica reboot and verified full recovery of original/new groups; if none exists, plan a separate approved lab test |
| Monitoring | Actual exporter OAM, scrape targets, HTTP-SD source ACL, proxy/direct mode, role handover and scrape gap, per-QM alerts; confirm Prometheus config with promtool |
| Web | Read-only diagnostic evidence for remote registration, TLS/client identity, MQRC and AMQ errors, actual admin/RO/user UI tests; no privilege bypass |
| Recovery | Backup controller inputs/PKI/Vault, document restore; partial unknown state must stop; no destructive reset |
| Promotion | Independent review, commercial license and supported maintenance/PKI, operational approval and evidence for every gate |

The separate add-QM acceptance wrapper tests isolated health/failover/reboot before exposure, or the completed application with `--application-config "$APP_CONFIG"` (see ADD-QM-APPLICATION.md). The existing full-install acceptance expects Web Console enrollment and the original deployment state; do not misuse it for an isolated new QM. Persistent-message and positive/negative client tests require an authorized real client and approved empty acceptance queue; use the actual client API with explicit persistence, syncpoint, message-ID selection, and rollback on mismatch.

If any live gate fails or lacks evidence, keep the release candidate label and report it as unexecuted or failed. CI green is source-only.

## Dedicated persistent-message client harness

The repository includes `acceptance/mq-persistence.c` for the vendor MQ C client SDK on a separate approved lab client. The SDK and compiler are not present in GitHub CI; compilation against the actual installed MQ headers and real execution are required. Do not install a compiler on a production MQ server merely for this test.

```bash
MQ_INSTALL=/opt/mqm # supported vendor layout; adjust only for the lab client SDK
cc -std=c11 -O2 -Wall -Wextra -Werror \
  -I"$MQ_INSTALL/inc" acceptance/mq-persistence.c \
  -L"$MQ_INSTALL/lib64" -Wl,-rpath,"$MQ_INSTALL/lib64" -lmqic_r -o /tmp/mq-persistence
# Set MQCCDTURL=file:///absolute/path/to/application.ccdt.json,
# MQSSLKEYR=/absolute/path/to/client-keystore (without .kdb), MQCERTLABL=approved-client-label.
# Use a dedicated approved lab identity with PUT/GET/INQ on a new LAB.* queue only.
TOKEN=$(openssl rand -hex 16)
/tmp/mq-persistence put "$QM" "$LAB_QUEUE" "$TOKEN" --isolated-lab
# Record MESSAGE_ID and PUT_COMMIT_OK privately; never retry a PUT after an ambiguous commit.
# On controller, run approved application-aware failover (see ADD-QM-APPLICATION.md).
/tmp/mq-persistence get "$QM" "$LAB_QUEUE" "$TOKEN" "$MESSAGE_ID" --isolated-lab
```

The helper refuses non-LAB queue names, nonempty PUT queue, nonpersistent queue default, alternate routing variables, or missing explicit TLS inputs. PUT uses MQPER_PERSISTENT and MQPMO_SYNCPOINT with explicit MQCMIT. GET uses exact MsgId selection, checks payload and persistence, commits only on match, attempts MQBACK on failure. Do not clear the queue or consume other messages. A successful new client connection after failover proves CCDT reconnection, not uninterrupted in-flight reconnect; certify that separately with the actual application library. No real compilation or runtime result is claimed here.


---

## Appendix 28 — IBM-MQ-Native-HA-Ansible-Runbook-EN.md

Original source `IBM-MQ-Native-HA-Ansible-Runbook-EN.md`.

# IBM MQ Native HA Ansible — RC4 end-to-end installation and recovery runbook

For the RC7 offline lab session, multi-QM enrollment and complete helper source, see [RC7 lab installation](docs/RC7-LAB-INSTALLATION-EN.md).

**Release:** 1.0.0-rc.4 (implementation candidate)  
**Baseline:** IBM MQ 10.0.0.5 Developer media, Ubuntu 24.04 LTS amd64 targets, Python 3.12 controller.  
**Scope:** three MQ Linux VMs, one dedicated NGINX VM, separate Ansible controller. No Docker, Kubernetes, additional NGINX, VIP, shared disk or CRR.

This runbook consolidates the installation sequence and lessons from the earlier deployment: target-aware offline dependencies, APT simulation failures, existing MQ packages, primary installation, Vault, interrupted deployment, State reuse and frontend HTTPS. It documents the current RC4 implementation, not a verbatim transcript of the older RC2 commands. No host identities, private network addresses, proxy addresses, actual credentials, private paths or raw deployment logs are included. Every value must come from the operator's private environment. CI success is not a new four-VM acceptance test. Developer media is for the authorized lab only; commercial production use is not certified.

## 1. Architecture and network prerequisites

| Flow | Destination | Example port (inventory-controlled) |
|---|---|---:|
| Controller SSH | All four targets | 22 |
| Browser HTTPS | Dedicated NGINX frontend FQDN | 443 |
| NGINX HTTPS upstream | Each of three MQ nodes | 9443 |
| MQ application client, mTLS | Each of three MQ listener endpoints via CCDT | 14101 |
| Native HA TLS replication | Between three MQ nodes | 9501 |

Queue manager, listener and replication port are per-QM inventory values. Application traffic never goes through NGINX. Each QM has one Active instance and two Replicas. NGINX is a web-only single point of failure. Allocate independent ext4/XFS local storage, sufficient capacity and separate failure domains; the initial free-space gate checks at least 15 GiB per relevant filesystem, not workload sizing. Set each MQ node's inventory `replication_address` to its actual DNS hostname (not an IP). All three MQ nodes must resolve each peer; replication certificates use DNS SANs. Keep `ansible_host` as the management address. Verify DNS and firewall paths externally; this project does not manage firewall or DNS.

Keep the frontend FQDN (DNS SAN and NGINX server_name) separate from the shared backend SNI/SAN identity. The backend name is not a load-balanced DNS endpoint. NGINX connects to the actual inventory addresses and validates backend TLS.

## 2. Obtain source and prepare the controller

Run as an approved unprivileged operator with sudo when needed. Use a connected Ubuntu 24.04 reference machine for downloads; if the physical download host is Ubuntu 22.04, use a matching Ubuntu 24.04 amd64 reference VM or container for package resolution. Never use Jammy package metadata to build Noble bundles.

On a connected Ubuntu 24.04 controller with approved signed APT repositories:

~~~bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  git python3 python3-venv openssh-client sshpass curl openssl \
  dpkg-dev ca-certificates util-linux
python3 --version
dpkg --print-architecture
~~~

For an offline controller, provision the same prerequisites through its approved internal signed APT repository or a separately resolved offline controller OS bundle before continuing. Do not run network package downloads on isolated targets. SSH passwords are optional; omit sshpass if keys are used.

Obtain the approved Git source on the connected machine, or transfer an approved source export to an isolated controller:

~~~bash
umask 077
read -r -p 'Approved Git repository URL: ' REPO_URL
read -r -p 'New absolute source checkout path: ' PROJECT
read -r -p 'Approved branch or tag: ' SOURCE_REF
git clone --branch "$SOURCE_REF" "$REPO_URL" "$PROJECT"
cd "$PROJECT"
git rev-parse HEAD
cat VERSION
~~~

Use approved Git authentication without embedding tokens in URLs. Record the reviewed commit ID privately. Do not clone or overwrite an existing deployment directory. Use the same reviewed source revision on both reference and controller. A source-only archive may be transferred when Git is unavailable offline.

Connected reference/controller:

~~~bash
read -r -p 'Absolute virtual environment path: ' VENV
python3 -m venv "$VENV"
source "$VENV/bin/activate"
python -m pip install -r requirements.txt
ansible-playbook --version
~~~

For an isolated controller, first download wheels on the matching connected reference:

~~~bash
read -r -p 'New absolute wheelhouse path: ' WHEELHOUSE
test ! -e "$WHEELHOUSE"
install -d -m 0700 "$WHEELHOUSE"
python -m pip download --only-binary=:all: -r requirements.txt -d "$WHEELHOUSE"
(cd "$WHEELHOUSE" && sha256sum -- *.whl > SHA256SUMS)
~~~

Transfer the wheelhouse through the approved boundary; independently verify its provenance and digest manifest. On the offline controller:

~~~bash
(cd "$WHEELHOUSE" && sha256sum -c SHA256SUMS)
python3 -m venv "$VENV"
source "$VENV/bin/activate"
cd "$PROJECT"
python -m pip install --no-index --find-links "$WHEELHOUSE" -r requirements.txt
ansible-playbook --version
~~~

The project uses pinned Python dependencies and built-in Ansible modules. The empty Galaxy requirements file needs no collection download. See [AIRGAP](docs/AIRGAP.md) for wheelhouse qualification.

## 3. Create a private environment

On the controller with the venv active:

~~~bash
umask 077
read -r -p 'New absolute private environment path outside source: ' ENV_DIR
test "$ENV_DIR" != "$PROJECT"
test ! -e "$ENV_DIR"
install -d -m 0700 "$ENV_DIR"
cp -a inventories/example "$ENV_DIR/inventory"
chmod -R go-rwx "$ENV_DIR/inventory"
install -m 0600 deployment.example.yml "$ENV_DIR/deployment.yml"
install -m 0600 security.example.yml "$ENV_DIR/security-inputs.yml"
export INV="$ENV_DIR/inventory"
export CFG="$ENV_DIR/deployment.yml"
export ANSIBLE_CONFIG="$PROJECT/ansible.cfg"
export ANSIBLE_HOST_KEY_CHECKING=True
~~~

Use absolute paths outside the source tree. An existing environment must instead reuse its original inventory, config, Vault and State; do not repeat the initialization commands.

Edit the private inventory and site parameters first:

~~~bash
"${EDITOR:-vi}" "$INV/hosts.yml"
"${EDITOR:-vi}" "$INV/group_vars/all/site.yml"
"${EDITOR:-vi}" "$ENV_DIR/security-inputs.yml"
~~~

The example inventory uses documentation-only addresses and names; the installer rejects them for deployment. Supply the actual three MQ aliases, one NGINX alias, management addresses, replication addresses, SSH user and port. Each alias must equal its target OS hostname. Supply actual frontend/backend DNS identities, desired QM names and ports, approved MQ version and log sizing. Keep required TLS, mTLS, independent storage and direct CCDT policies unchanged. See [Inventory](docs/INVENTORY.md) for every key.

Optionally persist only the local shell paths (no credentials) in a private environment script:

~~~bash
{
  printf 'export PROJECT=%q\n' "$PROJECT"
  printf 'export VENV=%q\n' "$VENV"
  printf 'export ENV_DIR=%q\n' "$ENV_DIR"
  printf 'export INV=%q\n' "$INV"
  printf 'export CFG=%q\n' "$CFG"
  printf 'export ANSIBLE_CONFIG=%q\n' "$PROJECT/ansible.cfg"
  printf 'export ANSIBLE_HOST_KEY_CHECKING=True\n'
  printf 'source "$VENV/bin/activate"\ncd "$PROJECT"\n'
} > "$ENV_DIR/controller-env.sh"
chmod 0600 "$ENV_DIR/controller-env.sh"
~~~

After reconnecting to the controller, source that private script using its actual location. This restores variables without changing deployment state.

## 4. SSH, target facts and target package inventory

Enroll each target SSH host key only after independent fingerprint verification. Do not disable SSH host-key checking. Validate network reachability, actual hostnames and sudo:

~~~bash
cd "$PROJECT"
python bin/check_contract.py "$INV"
ansible all -i "$INV/hosts.yml" -m ping --ask-pass
ansible all -i "$INV/hosts.yml" -b -m command \
  -a 'id -u' --ask-pass --ask-become-pass
ansible all -i "$INV/hosts.yml" -m setup \
  -a 'filter=ansible_distribution*' --ask-pass
ansible all -i "$INV/hosts.yml" -m command \
  -a 'dpkg --print-architecture' --ask-pass
~~~

All four must be reachable and Ubuntu 24.04 amd64. Use SSH key authentication when available. Run the initial audit to inspect existing packages, listeners and storage; this is read-only and its exit code alone is not proof of clean state.

~~~bash
bin/run audit "$INV" --ask-pass --ask-become-pass
~~~

Collect each target's package database privately, before package installation or OS changes. Default fetch layout creates one directory per inventory alias.

~~~bash
export STATUS_ROOT="$ENV_DIR/target-package-status"
install -d -m 0700 "$STATUS_ROOT"
ansible all -i "$INV/hosts.yml" -b -m fetch \
  -a "src=/var/lib/dpkg/status dest=$STATUS_ROOT/ flat=false" \
  --ask-pass --ask-become-pass
find "$STATUS_ROOT" -type f -name status -exec chmod 0600 {} +
~~~

These snapshots expose target package inventories and hostnames through their directory names. Never commit them. Transfer them to the approved connected Noble resolver only if policy permits. If transfer is prohibited, use an approved identical reference image and verify dependency closure on disposable offline clones.

## 5. Prepare IBM MQ and offline DEB dependencies

Run this section on the connected Noble reference machine, not on production targets. Use approved signed Ubuntu Noble package indices, plus authorized IBM media obtained through IBM's official distribution. No IBM binary is included in Git.

~~~bash
cd "$PROJECT"
read -r -p 'Absolute approved IBM MQ archive path: ' MQ_ARCHIVE
read -r -p 'Approved exact MQ version: ' MQ_VERSION
read -r -p 'Independently approved SHA256 digest: ' MQ_SHA256
test -s "$MQ_ARCHIVE"
[[ "$MQ_SHA256" =~ ^[0-9a-f]{64}$ ]]
printf '%s  %s\n' "$MQ_SHA256" "$MQ_ARCHIVE" | sha256sum -c -
python roles/mq_install/files/check-media.py "$MQ_ARCHIVE"
read -r -p 'New absolute private build directory: ' BUILD
test ! -e "$BUILD"
install -d -m 0700 "$BUILD"
python roles/mq_install/files/check-media.py "$MQ_ARCHIVE" \
  --extract "$BUILD/unpacked"
selected="$(python roles/mq_install/files/select-debs.py \
  "$BUILD/unpacked/MQServer" "$MQ_VERSION")"
mapfile -t SELECTED < <(printf '%s' "$selected" | python -c \
  'import json,sys; print("\n".join(json.load(sys.stdin)))')
test "${#SELECTED[@]}" -eq 9
sudo apt-get update
~~~

The selected IBM packages are runtime, server, java, jre, gskit, web, sdk, client and samples. MQ Explorer is a separate standalone product and is not included in this DEB install.

Read the target aliases from the private inventory or obtain them from the operator. In the following interactive step, enter only the names used in the fetched status directories. The resolver must use target snapshots, not the package state of a different distribution.

~~~bash
read -r -p 'Absolute transferred target status root: ' STATUS_ROOT
read -r -p 'Three MQ inventory aliases, space separated: ' -a MQ_HOSTS
read -r -p 'NGINX inventory alias: ' NGINX_HOST
test "${#MQ_HOSTS[@]}" -eq 3
for host in "${MQ_HOSTS[@]}"; do
  [[ "$host" =~ ^[A-Za-z0-9][A-Za-z0-9-]*$ ]] || exit 1
  sudo bin/collect-ubuntu-debs mq "$BUILD/mq-$host" \
    --status-file "$STATUS_ROOT/$host/var/lib/dpkg/status" \
    "${SELECTED[@]}"
done
[[ "$NGINX_HOST" =~ ^[A-Za-z0-9][A-Za-z0-9-]*$ ]] || exit 1
sudo bin/collect-ubuntu-debs nginx "$BUILD/nginx-ubuntu-debs" \
  --status-file "$STATUS_ROOT/$NGINX_HOST/var/lib/dpkg/status"
~~~

The collector performs APT simulation and download-only resolution. It does not install MQ or NGINX on the reference. Merge MQ dependency bundles only when duplicate filenames contain identical bytes. Keep all versioned archives needed by different targets; do not indiscriminately install the union.

~~~bash
sudo python3 - "$BUILD/mq-ubuntu-debs" "$BUILD" "${MQ_HOSTS[@]}" <<'PY'
from pathlib import Path
import hashlib, shutil, sys, subprocess
out, root = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(mode=0o700)
def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()
for host in sys.argv[3:]:
    source = root / ('mq-' + host)
    subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=source,check=True)
    for archive in source.glob('*.deb'):
        target = out / archive.name
        if target.exists():
            if digest(target) != digest(archive):
                raise SystemExit('STOP: same-name DEB content differs')
        else:
            shutil.copyfile(archive,target)
            target.chmod(0o600)
archives = sorted(out.glob('*.deb'))
if not archives:
    raise SystemExit('STOP: empty MQ dependency bundle')
(out/'SHA256SUMS').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in archives))
(out/'SHA256SUMS').chmod(0o600)
PY
sudo chown -R "$(id -u):$(id -g)" \
  "$BUILD/mq-ubuntu-debs" "$BUILD/nginx-ubuntu-debs"
(cd "$BUILD/mq-ubuntu-debs" && sha256sum -c SHA256SUMS)
(cd "$BUILD/nginx-ubuntu-debs" && sha256sum -c SHA256SUMS)
~~~

If APT simulation fails, rebuild against the correct Noble repositories and the actual target state. A package that is installed on the download host is not necessarily installed on the targets. Do not use blanket force-depends, allow-removal, allow-downgrades or network fallback. Simulate on disposable matching offline target images before approving the bundles.

## 6. Transfer approved artifacts to the controller

Transfer only the IBM archive, the two verified dependency directories and any required source/wheelhouse artifacts through an approved offline boundary. Do not transfer target snapshots to Git or copy an entire private environment. For an authorized SSH transfer into an already-created, access-controlled directory on the controller:

~~~bash
read -r -p 'Approved transfer destination (SSH user@host:absolute-directory): ' TRANSFER_DEST
scp -r "$MQ_ARCHIVE" "$BUILD/mq-ubuntu-debs" \
  "$BUILD/nginx-ubuntu-debs" "$TRANSFER_DEST"
~~~

If no network path crosses the boundary, use approved removable media or the organization's transfer process. The four targets do not need internet or registry access. On the controller verify again:

~~~bash
read -r -p 'Absolute transferred IBM archive: ' MQ_ARCHIVE
read -r -p 'Absolute MQ dependency bundle: ' MQ_DEBS
read -r -p 'Absolute NGINX dependency bundle: ' NGINX_DEBS
read -r -p 'Independently approved IBM archive digest: ' MQ_SHA256
[[ "$MQ_SHA256" =~ ^[0-9a-f]{64}$ ]]
printf '%s  %s\n' "$MQ_SHA256" "$MQ_ARCHIVE" | sha256sum -c -
(cd "$MQ_DEBS" && sha256sum -c SHA256SUMS)
(cd "$NGINX_DEBS" && sha256sum -c SHA256SUMS)
~~~

Keep every artifact outside Git. RC4 removes the mandatory **source** SHA256 manifest gate only; media and dependency integrity checks are still required.

## 7. Configure deployment and create Vault

Edit the private config:

~~~bash
"${EDITOR:-vi}" "$CFG"
~~~

Set mq_media_path, mq_media_sha256, ubuntu_mq_deb_dir, ubuntu_nginx_deb_dir, release_security_inputs, release_vault_file and release_state_dir using actual absolute paths. For new deployment, State must not exist. For a retry, preserve its original path and contents. Do not put shell variable syntax into YAML. Set the test queue name and the five explicit approvals only after reviewing license, lab CA and OAM:

- release_authorize_clean_install
- mq_license_accept
- release_lab_ca
- release_app_oam_approved
- release_remote_console_oam_approved

The current release requires mq_environment=lab and developer_lab license profile. Use the actual authorized MQ media. Do not weaken the certificate or access policies.

For a new environment only:

~~~bash
python bin/security_plan.py "$INV" "$ENV_DIR/security-inputs.yml"
python bin/init-vault.py "$INV" "$ENV_DIR/security-inputs.yml" \
  "$ENV_DIR/mqweb.vault.yml"
stat -c '%a %U' "$ENV_DIR/mqweb.vault.yml"
ansible-vault view "$ENV_DIR/mqweb.vault.yml" >/dev/null
~~~

The Vault contains randomly generated web credentials, per-node JKS passwords and AES keys. Use a strong passphrase held in the approved password manager. Ensure its path matches release_vault_file. Do not print or commit Vault data, credentials, private keys or certificate stores. Never rerun init-vault against an existing deployment.

## 8. Validate and deploy

On the controller, with the original venv and private variables loaded:

~~~bash
cd "$PROJECT"
bash bin/run validate "$INV"
bash bin/run audit "$INV" --ask-pass --ask-become-pass
bash bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
~~~

Enter SSH, sudo and Vault passphrases interactively when prompted. Inspect audit results and preserve evidence outside Git. The deploy workflow validates controller inputs, checks the target identities and admission gate, resolves offline OS/MQ dependencies, confirms exact installed MQ version and primary status, prepares stopped QMs, generates independent CSRs, signs and validates certificates, configures replication TLS, starts Native HA, configures channels/OAM on the Active instance, generates separate CCDTs, configures remote console registration and validates NGINX HTTPS. A valid package-only existing installation can be admitted; unrelated installations, existing unknown QM data or conflicting services are not automatically adopted.

Do not run an old manual patch, edit audit gates, delete State, purge MQ, disable certificate validation or recreate a Vault merely to continue a failed step.

## 9. Verify the cluster

~~~bash
bash bin/run verify "$INV" --ask-pass --ask-become-pass
~~~

The expected healthy result is exactly one Active and two Replica instances per QM, QUORUM(3/3), INSYNC(yes), BACKLOG(0), HASTATUS(Normal), mqweb and monitor services active/enabled, remote definition readback and active NGINX with valid syntax. Successful read-only verification should have no target changes.

On each MQ VM, for local diagnostics only:

~~~bash
read -r -p 'Queue manager name from private inventory: ' QM
sudo -u mqm /opt/mqm/bin/dspmqver
sudo -u mqm /opt/mqm/bin/dspmq -m "$QM" -o nativeha -x
sudo -u mqm /opt/mqm/bin/dspmqweb status
systemctl status "mqmonitor@$QM.service" mqweb.service --no-pager
sudo ss -lntp
~~~

On the currently Active instance only, inspect (do not alter) the listener and channels:

~~~bash
sudo -u mqm /opt/mqm/bin/runmqsc "$QM" <<'MQSC'
DISPLAY LISTENER(*) ALL
DISPLAY LSSTATUS(*) ALL
DISPLAY CHANNEL('FOURVM.APP.SVRCONN') SSLCAUTH SSLCIPH
DISPLAY CHANNEL('FOURVM.WEB.SVRCONN') SSLCAUTH SSLCIPH
MQSC
~~~

Do not publish raw MQSC output, network details or logs.

## 10. Verify frontend DNS and HTTPS

The actual frontend domain resolves to NGINX, not to an MQ node. Obtain its address and configured port from the private inventory. No IP-based browser fallback is supported.

~~~bash
bash bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
~~~

This is strict acceptance. The forced-address probe isolates DNS from connectivity and certificate validation. Actual DNS must also match and succeed. For direct troubleshooting on the controller:

~~~bash
export STATE_DIR="$(python -c \
  'import yaml,sys; print(yaml.safe_load(open(sys.argv[1]))["release_state_dir"])' "$CFG")"
read -r -p 'Frontend FQDN from inventory: ' WEB_FQDN
read -r -p 'NGINX inventory IPv4 address: ' NGINX_IP
read -r -p 'Frontend HTTPS port: ' HTTPS_PORT
FRONTEND_CA="$STATE_DIR/bundle/ca/web-frontend.crt"
getent ahostsv4 "$WEB_FQDN"
curl --noproxy '*' --cacert "$FRONTEND_CA" \
  --connect-timeout 5 --max-time 20 \
  --resolve "$WEB_FQDN:$HTTPS_PORT:$NGINX_IP" \
  -sS -o /dev/null -w 'HTTP %{http_code}\n' \
  "https://$WEB_FQDN:$HTTPS_PORT/ibmmq/console/"
curl --noproxy '*' --cacert "$FRONTEND_CA" \
  --connect-timeout 5 --max-time 20 \
  -sS -o /dev/null -w 'HTTP %{http_code}\n' \
  "https://$WEB_FQDN:$HTTPS_PORT/ibmmq/console/"
~~~

If the first works but the second fails, review DNS and routing. If both fail, inspect NGINX service, port binding, public CA/SAN and the backend TLS path. On NGINX:

~~~bash
sudo nginx -t
sudo systemctl status nginx --no-pager
sudo ss -lntp
sudo journalctl -u nginx --since '-30 minutes' --no-pager
sudo tail -n 50 /var/log/nginx/ibmmq-error.log
~~~

Share sanitized error classifications only. Do not use curl --insecure or disable proxy_ssl_verify as a fix. Browser clients must trust the verified frontend public CA; use the actual FQDN with /ibmmq/console/. If approved DNS is not yet available, a temporary local hosts mapping must be made outside Git and managed by the operator. See [Web Console](docs/WEB-CONSOLE.md) for authorization tests. HTTP reachability does not establish successful UI login.

## 11. Application and MQ Explorer handover

Application client connects to the three MQ listener addresses from the generated application CCDT, with mTLS. Read actual values from the private inventory and state locally; never send the remote-console CCDT or CA private keys to an application developer.

~~~bash
read -r -p 'QM name from private inventory: ' QM
read -r -p 'Dedicated test queue from deployment config: ' QUEUE
test -f "$STATE_DIR/$QM.ccdt.json"
test -f "$STATE_DIR/bundle/ca/application-server-$QM.crt"
~~~

Handover items: QM name, queue name, application channel FOURVM.APP.SVRCONN, listener port per QM, application CCDT, server public CA, authorized client certificate and securely enrolled client private key. Use ANY_TLS12 as configured. Do not give application identities administrative rights. Automatic reconnect depends on the client library/options and must be tested separately.

Follow [Client connection](docs/CLIENT-CONNECTION.md) for client-side CMS/JKS enrollment, MQCERTLABL, MQCCDTURL, MQSSLKEYR, amqsputc/amqsgetc and negative mTLS/OAM probes. Use only a dedicated empty lab queue; never consume business messages. Run:

~~~bash
bash bin/run security "$INV" "$CFG" --ask-pass --ask-become-pass
~~~

MQ Explorer is a separate standalone download obtained through IBM's authorized distribution (not a current MQ server DEB). Prefer a separate management workstation. Its administrative connection requires a separately approved administrative channel/identity and authorities; an application credential does not automatically grant Explorer access. Do not use NGINX as the MQ listener.

## 12. Recovery and repeat deployment

Use the original inventory, config, State and Vault for a retry. The RC4 deploy command selects a recognized checkpoint. Only retry after reviewing the failure and the supported checkpoint conditions.

~~~bash
python bin/prepare.py recover-mode "$INV" "$CFG"
bash bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
~~~

| Observed checkpoint | Intended behavior |
|---|---|
| Fresh | Clean admission or exact package-only MQ adoption |
| Initial | Reuse original controller client identities |
| Pre-JKS | Reuse validated existing CMS requests and stopped QMs |
| Signed | Read-only resume-web/resume-oam gates select supported continuation |
| Late | Validate original certs, ownership, healthy HA and Vault; continue CCDT, mqweb and NGINX |
| Unknown or inconsistent | Stop; preserve evidence and review manually |

Specialized resume-tls, resume-web, resume-oam and resume-nginx commands remain available. See [Recovery](docs/RECOVERY.md) for exact prerequisites. Never run two deployment processes concurrently. Unchanged late recovery is intended to avoid Native HA restart and unnecessary mqweb restart/NGINX reload. This is not general convergent repair of arbitrary partial states. Broken quorum, partially imported certificates, foreign service configuration, half-configured dpkg or a changed inventory require manual review.

## 13. Lessons and troubleshooting

| Previous problem | RC4 action / safe diagnosis |
|---|---|
| Dependency download from wrong OS | Noble amd64 resolver with target dpkg status |
| APT Exit 100 / incompatible dependencies | Review simulation, rebuild bundle, no forced install |
| All DEBs installed as mandatory roots | Private offline APT index; resolve only requested roots |
| Source manifest mismatch | No mandatory source SHA256 gate; preserve artifact checks |
| Vault load failed | Verify original path, file mode and passphrase using ansible-vault view redirected to /dev/null |
| MQ already installed | Exact package-only admission; no unknown queue-manager adoption |
| Repeated deploy rejected | Recognized checkpoint recovery; unknown state remains fail-closed |
| Existing State directory | Preserve original keys, CA and Vault; validate state |
| Primary Installation: No | Reconcile primary only after exact installation validation |
| Manual adoption patch rerun | Integrated admission and primary checks; no patch required |
| Frontend curl failure | Distinguish DNS, TLS, NGINX and backend reachability |

For package problems, use read-only inspection on the affected node:

~~~bash
sudo dpkg --audit
sudo apt-get -s --no-remove check
dpkg-query -W -f='${Package}\t${db:Status-Status}\t${Version}\n' 'ibmmq-*'
~~~

If dpkg reports unfinished transactions, stop and arrange approved package repair. Do not blindly run apt --fix-broken against isolated nodes or delete installed packages. If certificate/state validation fails, do not rotate or regenerate credentials to bypass it.

## 14. Acceptance checklist and backups

- [ ] Source scan, fixtures, Ansible syntax and reviewed commit.
- [ ] Verified offline artifacts and target dependency closure.
- [ ] Fresh four-VM deployment, no manual patch required.
- [ ] Native HA health, monitor and listener validation.
- [ ] Verified HTTPS, actual DNS, UI login and authorization.
- [ ] Positive and negative mTLS/OAM tests, dedicated test queue put/get.
- [ ] Repeat deployment and interruption at supported checkpoints without unintended changes.
- [ ] Controlled Native HA failover and client reconnect, persistent message survives.
- [ ] Controlled web outage and single-node reboot.
- [ ] Approved license and operational handover.

Failover and reboot commands are disruptive; run only on a disposable/authorized lab after healthy quorum and approved change window. Use [Failover](docs/FAILOVER.md) and [Backup/restore](docs/BACKUP-RESTORE.md). Retain encrypted backup of private State, inventory, Vault and authorized credentials outside Git. Keep CA/private keys access-controlled. Do not claim RC4 runtime qualification solely from earlier deployment results or GitHub Actions.

## 15. Repository hygiene

Before publication, run:

~~~bash
python bin/scan-source.py
bash bin/run validate inventories/example
git status --short
git diff --cached --stat
~~~

Review the staged diff in a private terminal. Do not commit actual inventory, proxy/DNS settings, package status snapshots, deployment state, media, SSH keys, Vault, certificate/key stores, logs or credentials. Examples may use RFC 5737 documentation addresses and reserved example DNS names only; vendor versions and default service ports are not server identities.

Sanitizing current files does not remove previously committed data from Git history, other refs, forks or caches. History remediation is a separate approved operation; avoid force-pushing or rewriting history without authorization. If credentials are ever exposed, rotate/revoke them through the approved procedure.


## Monitoring installation after base deployment

The central Prometheus/Grafana/Alertmanager stack is external. NGINX status and its exporter are installed by the base NGINX play; MQ and Node Exporter require explicit post-deployment stages. Prepare the Node Exporter DEBs with the `node` collector and the MQ exporter build bundle using [the monitoring reference](docs/MONITORING.md) (from the repository root). Use approved Noble amd64 dependencies for each target's package state; the NGINX bundle must contain prometheus-nginx-exporter.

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

See [Architecture](docs/ARCHITECTURE.md) for the monitoring diagram, external HAProxy boundary, supported names and known unresolved items.


## Managed bulk lifecycle after the initial installation

For future approved managed QMs using an existing CA, follow
[the integrated bulk lifecycle](docs/BULK-MANAGED-LIFECYCLE.md). It reuses
the original CA and the existing offline packages, preserves the original
inventory, registers each approved new QM on all Web backends and refreshes
the observability roster after monitoring enrollment. Existing QMs continue
to use the [existing QM Web procedure](docs/EXISTING-QM-WEB.md).
