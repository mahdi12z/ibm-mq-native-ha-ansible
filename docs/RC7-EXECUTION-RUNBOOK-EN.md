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
