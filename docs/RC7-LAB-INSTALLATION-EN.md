# IBM MQ Native HA RC7 — offline lab installation and multi-QM operations

## Scope and evidence

This is the operator runbook for the installation session on branch
`feature/rc7-production-multi-qm`. The controller was Ubuntu 24.04 amd64,
Python 3.12.3, with IBM MQ Advanced for Developers 10.0.0.5 media.
The controller/reference build environment had approved Internet access;
MQ and NGINX targets do not need Internet. Use approved licensed media and
repositories for the actual environment. Developer licensing is for the lab.

Sanitized lab topology (documentation-only addresses and aliases, replace with inventory values)

| Role | Alias | Management address |
|---|---|---|
| Controller | controller01 | 192.0.2.44 |
| MQ | mq01 | 192.0.2.41 |
| MQ | mq02 | 192.0.2.42 |
| MQ | mq03 | 192.0.2.43 |
| NGINX | nginx01 | 192.0.2.40 |

The session created two QMs (shown as QM01 and QM02) and then completed the bulk workflow for the second through the bulk workflow.
Replication/listener/metrics ports were QM01 9501/14101/9157 and
QM02 9500/14100/9158. These are allocated site values, not defaults to
copy into another environment. Both were Active on the second MQ node at the last
observation. HTTP discovery returned both on that node and empty lists
on the two replicas. A repeat validation reported zero failures and
changed=0 on the MQ nodes. This does not establish a tested failover,
central Prometheus ingestion, actual application traffic or Web enrollment
for QM02. See the acceptance section.

All environment files, package bundles, Vault, signed material, CA keys,
status snapshots and checkpoints stay outside Git. The scripts below are
also provided in `docs/rc7-lab-scripts/`. They use environment variables
and private files. Review inputs and use Bash on the controller. Never
paste passwords, private keys or Vault contents into logs or commits.

## 1. Prepare the controller

Obtain the approved source revision through your normal GitHub access
or transfer a source archive into the air gap. Record the revision.

~~~bash
read -r -p 'Approved branch or tag: ' SOURCE_REF
read -r -p 'Repository URL: ' REPO_URL
git clone --branch "$SOURCE_REF" --single-branch "$REPO_URL" ibm-mq-native-ha-ansible
cd ibm-mq-native-ha-ansible
export PROJECT="$PWD"
git branch --show-current
git rev-parse HEAD
git status --short
python3 --version
~~~

Install python3.12-venv, SSH client, sshpass if password authentication is
needed, OpenSSL and dpkg tools from approved Ubuntu sources on the
controller. If ensurepip is missing, install the matching venv package
before recreating the failed, unused venv. Do not remove an existing
working environment.

~~~bash
# Connected controller only, or use approved offline OS packages.
sudo apt-get update
sudo apt-get install python3.12-venv openssh-client sshpass openssl dpkg-dev
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
ansible --version
~~~

For an offline controller, prepare a wheelhouse on a matching connected
Python/OS/architecture reference and transfer it by approved means.

~~~bash
read -r -p 'New absolute wheelhouse directory: ' WHEELHOUSE
install -d -m 700 "$WHEELHOUSE"
python -m pip download --only-binary=:all: -r requirements.txt -d "$WHEELHOUSE"
(cd "$WHEELHOUSE" && sha256sum -- *.whl > SHA256SUMS)
# On the isolated controller, after independent provenance verification
(cd "$WHEELHOUSE" && sha256sum -c SHA256SUMS)
python -m pip install --no-index --find-links "$WHEELHOUSE" -r requirements.txt
~~~

Run the final install command only in the controller venv. Direct pins
are not a complete transitive lock. Keep approved wheels and checksums
under artifact control. No Galaxy download is needed for built-in modules.

## 2. Acquire and inspect IBM media

Obtain the approved release from IBM. The lab downloaded the following
IBM Developer distribution. Confirm availability, entitlement and the
publisher-approved checksum through the approved distribution process.
The locally computed hash alone does not authenticate the publisher.

~~~bash
umask 077
install -d -m 700 "$HOME/ibm-mq-media"
cd "$HOME/ibm-mq-media"
wget -c 'https://public.dhe.ibm.com/ibmdl/export/pub/software/websphere/messaging/mqadv/10.0.0.5-IBM-MQ-Advanced-for-Developers-UbuntuLinuxX64.tar.gz'
export MEDIA="$PWD/10.0.0.5-IBM-MQ-Advanced-for-Developers-UbuntuLinuxX64.tar.gz"
sha256sum "$MEDIA"
export MQ_VERSION=10.0.0.5
cd "$PROJECT"
python roles/mq_install/files/check-media.py "$MEDIA"
export MEDIA_WORKDIR="$(mktemp -d "$HOME/ibm-mq-media/work-XXXXXXXX")"
export EXTRACT_DIR="$MEDIA_WORKDIR/unpacked"
stat -c '%a %U %n' "$MEDIA_WORKDIR"
python roles/mq_install/files/check-media.py "$MEDIA" --extract "$EXTRACT_DIR"
python roles/mq_install/files/select-debs.py "$EXTRACT_DIR/MQServer" "$MQ_VERSION"
~~~

The extraction parent must be owned by the operator and not group/world
writable or a symlink. If extraction is refused, use a fresh private
directory as above. Do not continue to select packages after a failed
extraction. The session archive passed safety checks with 335 files,
84 directories and 163 normalized internal JRE symlinks.

## 3. Collect target package state

Check each target OS and architecture before resolving offline packages.
Verify SSH host fingerprints independently. Keep host-key checking on.
A password prompt is supported; keys and approved sudo are preferable.

~~~bash
# Populate these private files with actual environment values.
umask 077
export ENV_DIR="$(mktemp -d "$HOME/ibm-mq-env-XXXXXXXX")"
export INV="$ENV_DIR/inventory"
export CFG="$ENV_DIR/deployment.yml"
cp -a inventories/example "$INV"
install -m 600 deployment.example.yml "$CFG"
install -m 600 security.example.yml "$ENV_DIR/security-inputs.yml"
install -m 600 monitoring.example.yml "$ENV_DIR/monitoring.yml"
"${EDITOR:-vi}" "$INV/hosts.yml"
"${EDITOR:-vi}" "$INV/group_vars/all/site.yml"
"${EDITOR:-vi}" "$ENV_DIR/security-inputs.yml"
python bin/check_contract.py "$INV"
ansible-inventory -i "$INV/hosts.yml" --graph
ansible all -i "$INV/hosts.yml" -m ping --ask-pass
ansible all -i "$INV/hosts.yml" -b -m command -a 'id -u' --ask-pass --ask-become-pass
ansible all -i "$INV/hosts.yml" -m command -a 'cat /etc/os-release' --ask-pass
ansible all -i "$INV/hosts.yml" -m command -a 'dpkg --print-architecture' --ask-pass
~~~

Set the three MQ hosts, NGINX host, SSH users/addresses, DNS identities,
QM names, ports, storage paths and approved settings in the private
inventory. The example inventory is not a deployable production config.
Use separate replication/client DNS aliases that resolve consistently on
all three MQ nodes. Use `configure-hosts.yml` to manage inventory-derived
hosts entries, including the controller only if explicitly approved.
Do not hand-edit /etc/hosts on each node.

~~~bash
ansible-playbook -i "$INV/hosts.yml" configure-hosts.yml --syntax-check
ansible-playbook -i "$INV/hosts.yml" configure-hosts.yml \
  -e mq_hosts_manage_controller=true --ask-pass --ask-become-pass
# Repeat to verify idempotence.
ansible-playbook -i "$INV/hosts.yml" configure-hosts.yml \
  -e mq_hosts_manage_controller=true --ask-pass --ask-become-pass
ansible -i "$INV/hosts.yml" all -b -m command -a 'cat /etc/hosts' \
  --ask-pass --ask-become-pass
~~~

If the environment already resolves these names through managed DNS,
review the hosts-management policy before adding local overrides.
Ansible command reports changed by default even for read-only commands.

~~~bash
export STATUS_DIR="$ENV_DIR/target-status"
install -d -m 700 "$STATUS_DIR"
# One private status snapshot per inventory host.
ansible all -i "$INV/hosts.yml" -b -m fetch \
  -a "src=/var/lib/dpkg/status dest=$STATUS_DIR/ flat=false" \
  --ask-pass --ask-become-pass
find "$STATUS_DIR" -type f -name status -exec chmod 600 {} +
~~~

The session also fetched status by management IP. The collector accepts
either layout when passed the actual status file. Do not publish these
snapshots. Transfer to the approved connected Noble resolver only when
policy permits. The resolver must match target Ubuntu release and arch.

## 4. Resolve and verify offline DEBs

Use signed Ubuntu package indices on the connected reference. APT
resolution depends on the target status, so do not resolve only against
the build host's installed packages. Use separate output per target.
The following uses inventory aliases and the fetch layout above.

~~~bash
sudo apt-get update
export BUNDLE_WORKDIR="$(mktemp -d "$HOME/ibm-mq-media/bundles-XXXXXXXX")"
selected="$(python roles/mq_install/files/select-debs.py "$EXTRACT_DIR/MQServer" "$MQ_VERSION")"
mapfile -t SELECTED < <(printf '%s' "$selected" | python -c 'import json,sys; print("\n".join(json.load(sys.stdin)))')
test "${#SELECTED[@]}" -eq 9 || { echo 'STOP: package selection'; exit 1; }
read -r -p 'MQ inventory aliases, space separated: ' -a MQ_HOSTS
read -r -p 'NGINX inventory alias: ' NGINX_HOST
test "${#MQ_HOSTS[@]}" -eq 3 || exit 1
for host in "${MQ_HOSTS[@]}"; do
  test -s "$STATUS_DIR/$host/var/lib/dpkg/status" || exit 1
  sudo bash bin/collect-ubuntu-debs mq "$BUNDLE_WORKDIR/mq-$host" \
    --status-file "$STATUS_DIR/$host/var/lib/dpkg/status" "${SELECTED[@]}" || exit 1
done
sudo bash bin/collect-ubuntu-debs nginx "$BUNDLE_WORKDIR/nginx" \
  --status-file "$STATUS_DIR/$NGINX_HOST/var/lib/dpkg/status" || exit 1
for host in "${MQ_HOSTS[@]}" "$NGINX_HOST"; do
  sudo bash bin/collect-ubuntu-debs node "$BUNDLE_WORKDIR/node-$host" \
    --status-file "$STATUS_DIR/$host/var/lib/dpkg/status" || exit 1
done
sudo chown -R "$(id -u):$(id -g)" "$BUNDLE_WORKDIR"
export FINAL_BUNDLES="$(mktemp -d "$HOME/ibm-mq-media/approved-XXXXXXXX")"
python docs/rc7-lab-scripts/merge-offline-debs.py
for directory in "$FINAL_BUNDLES"/*; do
  (cd "$directory" && sha256sum -c SHA256SUMS) || exit 1
done
~~~

When using the session's IP-named status files, replace the status path
with `$STATUS_DIR/$host.status` and use the matching host values.
The merge script deliberately stops on conflicting package versions.
Review conflicts on the resolver; do not silently select a version.
Checksums detect corruption against a trusted manifest. Approve provenance
and test complete dependency closure on clean offline clones. Target
installation uses the repository's file-only APT workflow, with no network
fallback, removals or downgrades. Never run these download steps on
isolated MQ targets.

## 5. Build the MQ exporter bundle

Use a connected matching reference with the IBM MQ SDK and runtime
installed under the approved MQ installation path. Installing SDK on
the build host changes that host; obtain license approval first. Build
tools are not required on runtime nodes.

~~~bash
sudo apt-get --no-remove install -y gcc libc6-dev git
test -r /opt/mqm/inc/cmqc.h && test -r /opt/mqm/lib64/libmqm_r.so
# If SDK is not installed, review a simulation on the dedicated build host
sudo apt-get -s --no-remove install "${SELECTED[@]}"
# Only after approval of the simulation and IBM license
sudo "$EXTRACT_DIR/MQServer/mqlicense.sh" -accept
sudo apt-get --no-remove install "${SELECTED[@]}"
/opt/mqm/bin/dspmqver -b -f 2
~~~

Install an approved Go distribution on the connected build host if Go
is unavailable. Record the approved version, archive URL and independent
SHA256. The session used a local Go toolchain; do not assume the same
version or checksum is suitable for a new build.

~~~bash
read -r -p 'Approved Go archive URL: ' GO_URL
read -r -p 'Independently approved SHA256: ' GO_SHA256
[[ "$GO_SHA256" =~ ^[0-9a-f]{64}$ ]] || exit 1
export GO_DIR="$(mktemp -d "$HOME/ibm-mq-media/go-build-XXXXXXXX")"
(cd "$GO_DIR" && wget -O go.tar.gz "$GO_URL" &&
 printf '%s  go.tar.gz\n' "$GO_SHA256" | sha256sum -c - &&
 tar -xzf go.tar.gz) || exit 1
export PATH="$GO_DIR/go/bin:$PATH"
go version
bash -c 'command -v go && go version'
export BUILD_DIR="$(mktemp -d "$HOME/ibm-mq-media/exporter-XXXXXXXX")"
export ARTIFACT="$BUILD_DIR/bundle"
bash monitoring/build-native.sh "$ARTIFACT" /opt/mqm "$MQ_VERSION"
python monitoring/verify-bundle.py "$ARTIFACT" "$MQ_VERSION"
(cd "$ARTIFACT" && sha256sum -c SHA256SUMS)
~~~

The builder fetches pinned upstream source and Go modules. Run only on
the approved connected build host. Review build.json, resolved source
commit and dependency provenance. Transfer the approved bundle to the
offline controller. The verifier checks format and hashes, not publisher
identity. A PATH export in a subshell does not persist in the parent.

## 6. Configure private deployment inputs

Use the actual controller paths after any approved transfer. In the
session the initial QM was QM01 (sanitized label), the frontend was
mqweb.example.invalid, the backend TLS identity was
mq-backend.example.invalid and the monitoring cluster label was
example-mq-lab. Set the inventory and security inputs consistently.
The variables below are examples of interactive inputs.

~~~bash
read -r -p 'Frontend FQDN: ' WEB_FQDN
read -r -p 'Backend TLS FQDN: ' BACKEND_FQDN
read -r -p 'Initial QM name: ' QM_NAME
read -r -p 'Monitoring cluster label: ' MON_CLUSTER
read -r -p 'Approved initial monitoring port: ' INITIAL_MONITORING_PORT
export WEB_FQDN BACKEND_FQDN QM_NAME MON_CLUSTER INITIAL_MONITORING_PORT
# Edit site.yml and security-inputs.yml to match these approved values.
"${EDITOR:-vi}" "$INV/group_vars/all/site.yml"
"${EDITOR:-vi}" "$ENV_DIR/security-inputs.yml"
# Back up private files before updating.
cp -p "$CFG" "$ENV_DIR/deployment.before-config.yml"
python docs/rc7-lab-scripts/configure-deployment.py
python bin/check_contract.py "$INV"
python bin/security_plan.py "$INV" "$ENV_DIR/security-inputs.yml"
python monitoring/verify-bundle.py "$ARTIFACT" "$MQ_VERSION"
~~~

The configuration helper writes the locally computed media checksum and artifact paths and
initial monitoring/security values. Review all generated inputs. It does
not replace inventory edits. For the session, a hostname-alias adjustment
was used to avoid Ubuntu's 127.0.1.1 hostname mapping for replication.
This helper requires the original replication hostname to start with the
inventory alias; inspect before running it.

~~~bash
cp -p "$INV/hosts.yml" "$ENV_DIR/hosts.before-mq-aliases.yml"
python docs/rc7-lab-scripts/configure-mq-aliases.py
python bin/check_contract.py "$INV"
ansible-playbook -i "$INV/hosts.yml" configure-hosts.yml \
  -e mq_hosts_manage_controller=true --ask-pass --ask-become-pass
~~~

Run the alias adjustment once only, before deployment. Review certificate
SANs and rerun the hosts play after changing inventory. Never change live
replication identities using this initialization helper.

~~~bash
python bin/init-vault.py "$INV" "$ENV_DIR/security-inputs.yml" "$ENV_DIR/mqweb.vault.yml"
stat -c '%a %U %n' "$ENV_DIR/mqweb.vault.yml"
ansible-vault view "$ENV_DIR/mqweb.vault.yml" >/dev/null && echo 'VAULT: OK'
bin/run audit "$INV" --ask-pass --ask-become-pass
~~~

Enter a strong Vault passphrase interactively and retain it in the
approved secret store. Review audit results and all target identities.
The audit exit code alone is not deployment approval.

## 7. Approve and deploy the initial lab

**Fresh installation only.** This is not the command for adding a QM to a
running cluster. Confirm IBM license acceptance, security ownership and
change approval. The following helper enables lab-only approval flags
and refuses a non-lab environment. Do not use lab CA policy as a
production approval.

~~~bash
cp -p "$CFG" "$ENV_DIR/deployment.before-approval.yml"
python docs/rc7-lab-scripts/approve-lab-install.py
bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run verify "$INV" --ask-pass --ask-become-pass
~~~

Provide the Vault password when prompted. Inspect the controller
checkpoint and play recaps. On failure preserve state and follow the
specific resume phase in the main runbook. Do not rerun a fresh deploy
against an existing cluster or delete the checkpoint to bypass a gate.
See [the full recovery runbook](../IBM-MQ-Native-HA-Ansible-Runbook-EN.md).

## 8. Install monitoring

Node Exporter is installed on MQ and NGINX nodes; MQ monitoring is
enrolled per inventory QM. Both use approved offline artifacts. Exporters
and discovery default to loopback. Node Exporter installation is a
separate play.

~~~bash
export NODE_MON="$ENV_DIR/monitoring-node.yml"
install -m 600 monitoring-node.example.yml "$NODE_MON"
python docs/rc7-lab-scripts/configure-node-monitoring.py
bin/run monitoring-node "$INV" "$NODE_MON" --ask-pass --ask-become-pass
bin/run monitoring "$INV" "$ENV_DIR/monitoring.yml" --ask-pass --ask-become-pass
~~~

Review `monitoring_ports` for every inventory QM. The optional local
autodiscovery agent is enabled in the session configuration. Discovery
does not automatically authorize arbitrary newly created QMs. Use the
bulk enrollment workflow to update approved inventory and monitoring.

## 9. Add a new QM without recreating existing QMs

Start with the latest approved inventory and monitoring configuration.
For the first batch these are `$INV` and `$ENV_DIR/monitoring.yml`.
For later batches use the promoted final snapshot, not the original
inventory. Keep the current batch files immutable after planning.
Each QM has its own Native HA election. Allocate unique ports, and
preserve existing allocations. Review the capacity thresholds in
`bulk-qm.example.yml` against measured resources and storage, including
one-node failure. No count limit proves workload capacity.

The lab used one approved shared replication CA for both QMs. Pin the
same CA fingerprint for future batches while valid and approved. Every
QM/node still receives its own private key and leaf certificate with
the correct DNS SAN and EKUs. The CA private key must remain in the
approved signing system. The lab signer below is only appropriate where
local signing is explicitly authorized. Production may require an
external signer. Never copy a CA key into an inventory or target.

~~~bash
# First batch only. For later batches use the promoted values from section 10.
export INV_CURRENT="$INV"
export MON_CURRENT="$ENV_DIR/monitoring.yml"
read -r -p 'Approved shared replication CA certificate path: ' CA_CERT
export CA_CERT
openssl x509 -in "$CA_CERT" -noout -subject -issuer -dates -fingerprint -sha256
# Independently verify the fingerprint against the approved CA record.
export BULK_ROOT="$(mktemp -d "$ENV_DIR/bulk-review-XXXXXXXX")"
export BULK="$BULK_ROOT/bulk.yml"
export BULK_STATE="$BULK_ROOT/state"
install -d -m 700 "$BULK_STATE"
read -r -p 'New unique uppercase QM name: ' NEW_QM
export NEW_QM
python docs/rc7-lab-scripts/configure-bulk.py
# Review capacity, allowed port ranges, integrations and CA pin privately.
"${EDITOR:-vi}" "$BULK"
bash bin/bulk-qm.sh plan "$INV_CURRENT" "$BULK" > "$BULK_ROOT/plan.json"
python docs/rc7-lab-scripts/check-bulk-plan.py
~~~

The example helper plans one name; add more distinct names to
`queue_managers` before planning if approved. The plan is offline and
does not prove runtime capacity. Review every proposed port, name,
fingerprint and remaining capacity. Do not edit the manifest after
application starts.

~~~bash
# Only after explicit change approval
python docs/rc7-lab-scripts/approve-bulk.py
bash bin/bulk-qm.sh apply "$INV_CURRENT" "$BULK" --ask-pass --ask-become-pass
echo "EXIT CODE: $?"
~~~

Exit 3 / WAITING_FOR_PKI is a checkpoint, not success. The current QM
must be signed before resuming. For the lab only, if the approved shared
CA key is available to the authorized signer:

~~~bash
read -r -p 'Current approved QM name: ' NEW_QM
export NEW_QM
read -r -p 'Authorized shared CA key path on signing host: ' CA_KEY
test -r "$CA_KEY" || { echo 'STOP: CA key unavailable'; exit 1; }
python bin/add_qm_sign_gate.py \
  --inventory "$BULK_STATE/$NEW_QM/inventory" \
  --request "$BULK_STATE/$NEW_QM/request.yml" \
  --ca-cert "$CA_CERT" --ca-key "$CA_KEY"
bash bin/bulk-qm.sh resume "$INV_CURRENT" "$BULK" --ask-pass --ask-become-pass
# Repeat approved signing for the next pending entry, if any.
bash bin/bulk-qm.sh validate "$INV_CURRENT" "$BULK" --ask-pass --ask-become-pass
~~~

For an external CA follow [ADD-QUEUE-MANAGER](ADD-QUEUE-MANAGER.md)
and [BULK-QUEUE-MANAGERS](BULK-QUEUE-MANAGERS.md). Only signed public
certificates and the approved CA go back to the batch. Do not regenerate
keys on a retry. Preserve the journal and change ownership across PKI
pauses. The monitoring integration enrolls the new QM when
`integrations.monitoring_config` is set. Application listeners, channels
and Web registration require their separately approved stages. QM02
was validated as an isolated QM with monitoring in this session.

## 10. Review the candidate baseline and discovery

After successful validate, review the final inventory and monitoring
configuration. Preserve the original and the batch snapshots. Promote
only under change control. Set these variables to the latest reviewed
candidate for the next batch; do not rerun an old request against the
expanded inventory.

~~~bash
export INV_CURRENT="$BULK_STATE/final-inventory"
export MON_CURRENT="$BULK_STATE/final-monitoring.yml"
test -f "$INV_CURRENT/hosts.yml" && echo 'INVENTORY: OK'
test -f "$MON_CURRENT" && echo 'MONITORING CONFIG: OK'
python docs/rc7-lab-scripts/check-monitoring-ports.py
export DISCOVERY_PORT="$(python -c 'import yaml,os; print(yaml.safe_load(open(os.environ["MON_CURRENT"]))["monitoring_discovery_port"])')"
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.uri \
  -a "url=http://127.0.0.1:$DISCOVERY_PORT/discovery return_content=true use_proxy=false" --ask-pass
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.uri \
  -a "url=http://127.0.0.1:$DISCOVERY_PORT/metrics return_content=true use_proxy=false" --ask-pass
~~~

HTTP 200 with [] is expected on a node with no eligible active QMs.
Across the three nodes, verify exactly one eligible target per healthy
QM, fresh collection metrics and the expected labels. A 200 response
alone does not prove a healthy collection. Discovery is inventory driven.

## 11. Remaining central monitoring and acceptance

Central Prometheus was not connected during the session. Obtain its
actual source IP/CIDR and firewall policy before exposing any endpoint.
For a protected network the optional discovery gateway can retain
loopback MQ exporters. Review `monitoring_discovery_proxy_exporters`,
`monitoring_discovery_bind_address` and
`monitoring_discovery_allowed_cidrs` in the private monitoring config.
Enable only after approving ingress restrictions, and reapply monitoring
with the reviewed current inventory. HTTP is not encrypted. Use an
approved authenticated TLS proxy if required by policy. Node Exporter
and NGINX metrics require their own approved binding and firewall rules.
Keep stub_status private. Do not publish ports to untrusted networks.

Use [MONITORING](MONITORING.md) and `monitoring/prometheus.example.yml`
for the central scrape configuration. Validate with promtool before
reloading the existing Prometheus. Check target ingestion, freshness,
per-QM labels, alerts and Alertmanager delivery. A successful local
endpoint does not prove central ingestion.

Schedule failover and reboot acceptance separately. Follow
[FAILOVER](FAILOVER.md) in a maintenance window, one QM at a time.
Verify synchronized quorum before and after, active exporter movement,
OAM, publication freshness, application TLS and actual message flow
where approved. Record scrape gaps and interruption. No failover was
forced by this runbook.

## Troubleshooting and rollback

- Missing ensurepip: install matching python3.12-venv and recreate only
  the failed unused venv. Missing ansible: activate the intended venv and
  install requirements from the approved wheelhouse.
- Extraction STOP: use a new private owned parent with mode 0700. A
  following missing-DEB error means extraction did not complete.
- Offline dependency failure: check target status, architecture, approved
  indices and checksums. Rebuild the bundle on the reference. Never
  enable network fallback on targets.
- SSH or sudo failures: verify host keys, user permissions and inventory.
  Do not disable SSH verification to force progress.
- Bulk duplicate/invalid name: use an unused supported uppercase name.
  Review the plan before authorization. Exit 3 requires the approved PKI
  gate. Preserve checkpoints on any failure.
- Discovery empty everywhere: inspect per-QM timer, local snapshot
  freshness, role/quorum and service logs. Check each node individually.
  An empty replica response alone is normal.
- Rollback is a reviewed change. Stop only the affected monitoring units
  after enumerating actual QM names; never stop or delete MQ as a
  monitoring rollback. Preserve data, keys, certificates, OAM records and
  existing QMs. Follow MONITORING.md and BULK-QUEUE-MANAGERS.md for
  checkpoint-aware recovery. Restore configs only after review.

## Additional read-only checks used during the session

These diagnostics can be run before installation. Use the actual inventory
rather than the example addresses. A command module may report CHANGED
even when the command only reads data.

~~~bash
git branch --show-current
git rev-parse --short HEAD
git status --short
python3 --version
ansible --version
cat /etc/os-release
dpkg --print-architecture
whoami
apt-cache policy acl openssl python3-apt nginx prometheus-node-exporter prometheus-nginx-exporter
ansible -i "$INV/hosts.yml" all -b -m ansible.builtin.command \
  -a 'cat /etc/hosts' --ask-pass --ask-become-pass
# Inspect CA metadata without displaying private material.
openssl x509 -in "$CA_CERT" -noout -subject -issuer -dates -fingerprint -sha256
# Local signing only on an authorized lab signer.
test -r "$CA_KEY" && echo 'SHARED CA KEY: AVAILABLE'
~~~

To derive the CA pin from the certificate without accessing the key

~~~bash
openssl x509 -in "$CA_CERT" -outform DER | sha256sum
~~~

Compare the digest with the independently approved CA record. Never use
a pin copied from an unverified certificate as proof of trust.

## Appendix — Python helpers

The checked-in helper sources are included below for reproducibility.
Run the files as shown above using private inputs.

### approve-bulk.py

~~~python
import os
import yaml
from pathlib import Path

path = Path(os.environ["BULK"])
cfg = yaml.safe_load(path.read_text())
cfg["authorize_add"] = True
path.write_text(yaml.safe_dump(cfg, sort_keys=False))
print("BULK APPROVED")
~~~

### approve-lab-install.py

~~~python
import os
import yaml
from pathlib import Path

path = Path(os.environ["CFG"])
cfg = yaml.safe_load(path.read_text())

if cfg["mq_environment"] != "lab":
    raise SystemExit("STOP: Expected approved lab environment")

keys = [
    "release_authorize_clean_install",
    "mq_license_accept",
    "release_lab_ca",
    "release_app_oam_approved",
    "release_remote_console_oam_approved",
]

for key in keys:
    cfg[key] = True

path.write_text(yaml.safe_dump(cfg, sort_keys=False))
print("LAB INSTALL APPROVALS: ENABLED")
~~~

### check-bulk-plan.py

~~~python
import os
import json
from pathlib import Path

plan = json.loads((Path(os.environ["BULK_ROOT"]) / "plan.json").read_text())
print("=== CAPACITY ===")
print(json.dumps(plan["capacity"], indent=2))
print("\n=== FINAL QUEUE MANAGERS ===")
for qm in plan["final_site"]["mq_queue_managers"]:
    print(qm["name"], "Replication:", qm["replication_port"],
          "Listener:", qm["listener_port"])
print("\n=== MONITORING PORTS ===")
print(json.dumps(plan["final_monitoring_ports"], indent=2))
print("\n=== CA FINGERPRINT ===")
print(plan["steps"][0]["request"]["replication_ca_sha256"])
~~~

### check-monitoring-ports.py

~~~python
import os
import yaml
from pathlib import Path

cfg = yaml.safe_load(Path(os.environ["MON_CURRENT"]).read_text())
ports = cfg["monitoring_ports"]
assert len(set(ports.values())) == len(ports), "Duplicate ports"
for name, port in ports.items():
    print(f"{name}: {port}")
print("MONITORING PORTS: PASS")
~~~

### configure-bulk.py

~~~python
import os
import hashlib
import subprocess
import yaml
from pathlib import Path

env = os.environ
cfg = yaml.safe_load(Path("bulk-qm.example.yml").read_text())
monitor = yaml.safe_load(Path(env["MON_CURRENT"]).read_text())
der = subprocess.check_output([
    "openssl", "x509", "-in", env["CA_CERT"], "-outform", "DER"
])
cfg.update({
    "state_dir": env["BULK_STATE"],
    "authorize_add": False,
    "replication_ca_sha256": hashlib.sha256(der).hexdigest(),
    "monitoring_ports": monitor["monitoring_ports"],
    "discovery_port": monitor["monitoring_discovery_port"],
    "queue_managers": [{"name": env["NEW_QM"]}],
    "integrations": {"monitoring_config": env["MON_CURRENT"]},
})
Path(env["BULK"]).write_text(yaml.safe_dump(cfg, sort_keys=False))
print("BULK CONFIG: OK")
~~~

### configure-deployment.py

~~~python
import os
import hashlib
import yaml
from pathlib import Path

env = os.environ
root = Path(env["ENV_DIR"])
media = Path(env["MEDIA"])
bundles = Path(env["FINAL_BUNDLES"])
artifact = Path(env["ARTIFACT"])

assert media.is_file()
assert (artifact / "SHA256SUMS").is_file()
for name in ("mq-ubuntu-debs", "nginx-ubuntu-debs", "node-ubuntu-debs"):
    assert (bundles / name / "SHA256SUMS").is_file()

def update(path, values):
    config = yaml.safe_load(path.read_text())
    config.update(values)
    path.write_text(yaml.safe_dump(config, sort_keys=False))

with media.open("rb") as stream:
    checksum = hashlib.file_digest(stream, "sha256").hexdigest()
update(root / "deployment.yml", {
    "mq_media_path": str(media),
    "mq_media_sha256": checksum,
    "ubuntu_mq_deb_dir": str(bundles / "mq-ubuntu-debs"),
    "ubuntu_nginx_deb_dir": str(bundles / "nginx-ubuntu-debs"),
    "release_state_dir": str(root / "clean-run"),
    "release_security_inputs": str(root / "security-inputs.yml"),
    "release_vault_file": str(root / "mqweb.vault.yml"),
})
update(root / "monitoring.yml", {
    "monitoring_bundle_dir": str(artifact),
    "monitoring_ports": {env["QM_NAME"]: int(env["INITIAL_MONITORING_PORT"])},
    "monitoring_cluster": env["MON_CLUSTER"],
    "monitoring_autodiscovery_enabled": True,
})
security = root / "security-inputs.yml"
data = yaml.safe_load(security.read_text())
for identity in data["client_identities"]:
    identity["queue_manager"] = env["QM_NAME"]
security.write_text(yaml.safe_dump(data, sort_keys=False))
print("DEPLOYMENT / MONITORING / SECURITY CONFIG: OK")
~~~

### configure-mq-aliases.py

~~~python
import os
import yaml
from pathlib import Path

path = Path(os.environ["INV"]) / "hosts.yml"
data = yaml.safe_load(path.read_text())
nodes = data["all"]["children"]["mq_nodes"]["hosts"]

for name, node in nodes.items():
    old = node["replication_address"]
    first, domain = old.split(".", 1)
    if first != name:
        raise SystemExit(f"STOP: Unexpected hostname for {name}")

    alias = f"{name}-mq.{domain}"
    node["replication_address"] = alias
    node["mq_client_connection_host"] = alias
    print(name, "->", alias)

path.write_text(yaml.safe_dump(data, sort_keys=False))
~~~

### configure-node-monitoring.py

~~~python
import os
import yaml
from pathlib import Path

path = Path(os.environ["NODE_MON"])
cfg = yaml.safe_load(path.read_text())
cfg["monitoring_node_deb_dir"] = str(
    Path(os.environ["FINAL_BUNDLES"]) / "node-ubuntu-debs"
)
path.write_text(yaml.safe_dump(cfg, sort_keys=False))
print("NODE MONITORING CONFIG: OK")
~~~

### merge-offline-debs.py

~~~python
import os
import hashlib
import shutil
import subprocess
from pathlib import Path

source = Path(os.environ["BUNDLE_WORKDIR"])
destination = Path(os.environ["FINAL_BUNDLES"])
groups = {
    "mq-ubuntu-debs": sorted(source.glob("mq-*")),
    "nginx-ubuntu-debs": [source / "nginx"],
    "node-ubuntu-debs": sorted(source.glob("node-*")),
}
def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

for name, directories in groups.items():
    if not directories:
        raise SystemExit(f"STOP: Missing input for {name}")
    target = destination / name
    target.mkdir(mode=0o700)
    versions = {}
    for directory in directories:
        subprocess.run(["sha256sum", "--check", "--strict", "SHA256SUMS"],
                       cwd=directory, check=True, stdout=subprocess.DEVNULL)
        for package in sorted(directory.glob("*.deb")):
            identity = subprocess.check_output(
                ["dpkg-deb", "-f", str(package), "Package"], text=True).strip()
            version = subprocess.check_output(
                ["dpkg-deb", "-f", str(package), "Version"], text=True).strip()
            if identity in versions and versions[identity] != version:
                raise SystemExit(f"STOP: Version conflict: {identity}")
            versions[identity] = version
            output = target / package.name
            if output.exists():
                if digest(output) != digest(package):
                    raise SystemExit(f"STOP: Checksum conflict: {package.name}")
            else:
                shutil.copyfile(package, output)
    packages = sorted(target.glob("*.deb"))
    if not packages:
        raise SystemExit(f"STOP: Empty output: {name}")
    (target / "SHA256SUMS").write_text(
        "".join(f"{digest(p)}  {p.name}\n" for p in packages))
    print(f"{name}: {len(packages)} packages")
print("BUNDLE MERGE: PASS")
~~~

## 12. Controlled Native HA failover acceptance

Use the promoted complete inventory and retain the original batch state.
Only run in an idle isolated Developer lab with independent recovery access
and no concurrent maintenance. This stops and restarts the selected QM's
monitor and can interrupt client connections. Review the pinned node and type
HAFAIL only after approval. Web enrollment is a separate acceptance scope.

~~~bash
read -r -p 'Reviewed current inventory directory: ' INV_TEST
read -r -p 'Reviewed monitoring config path: ' MON_TEST
read -r -p 'Approved test QM name: ' QM
bin/run native-verify "$INV_TEST" --ask-pass --ask-become-pass
bin/run native-failover "$INV_TEST" "$QM" --ask-pass --ask-become-pass
# Read-only post-checks
bin/run native-verify "$INV_TEST" --ask-pass --ask-become-pass
export MON_TEST
DISCOVERY_PORT="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["MON_TEST"]))["monitoring_discovery_port"])')"
ansible -i "$INV_TEST/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://127.0.0.1:$DISCOVERY_PORT/discovery" --ask-pass
export QM
TEST_PORT="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["MON_TEST"]))["monitoring_ports"][os.environ["QM"]])')"
read -r -p 'Current Active inventory alias from discovery: ' ACTIVE_HOST
ansible -i "$INV_TEST/hosts.yml" "$ACTIVE_HOST" -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://127.0.0.1:$TEST_PORT/metrics" --ask-pass
~~~

Compare exactly one Active target per QM with the live Native role view.
Look for ibmmq_ metrics labelled with the selected QM. In the lab a role
move and subsequent metrics were observed. One automated acceptance run
failed during final verification with a monitor deactivating; a later
independent verification passed. The updated acceptance gate waits for
stable active monitor samples before final verification. Live acceptance
of this new gate remains pending. If a test fails, preserve output, check
monitor status and quorum, and investigate before another outage.
No client transaction survival or central Prometheus ingestion was proven.

## 13. Worked example — add one more QM to the existing cluster

This is the separate isolated-QM plus monitoring workflow used for the third
lab QM. Existing QMs remain in the inventory and are not recreated. The new
QM is enrolled in monitoring through the approved bulk integration. **It is
not registered in IBM MQ Web Console.** No application listener, application
bridge, or Web management identity is provisioned by this example. Web
onboarding is pending and must be planned separately. The full `verify` and
`web` commands require complete Web registration and can fail for this
reason. Use `native-verify` for Native HA acceptance. Do not remove the new QM
from inventory to make Web verification pass.

### Inputs and prerequisites

Use the latest reviewed `final-inventory` and `final-monitoring.yml` from
the last completed batch. Preserve its original inventory, manifest,
state and signing records. The existing CA must be approved and valid.
The same replication CA signs distinct per-QM, per-node leaf certificates.
The signing key stays on the authorized signing system. Use a private
controller directory outside Git and retain it across restarts. No Internet
is needed for this operation once the source, dependencies and binaries
have been staged. SSH and sudo access to all three MQ nodes are required.
Review capacity, available ports, current health and the change window.

~~~bash
cd "$HOME/ibm-mq-native-ha-ansible"
source .venv/bin/activate
umask 077
read -r -p 'Last approved inventory directory: ' INV_CURRENT
read -r -p 'Last approved monitoring YAML: ' MON_CURRENT
read -r -p 'Private environment directory: ' ENV_DIR
read -r -p 'Approved replication CA certificate: ' CA_CERT
export INV_CURRENT MON_CURRENT ENV_DIR CA_CERT
test -f "$INV_CURRENT/hosts.yml" && test -f "$MON_CURRENT" && test -r "$CA_CERT" || exit 1
openssl x509 -in "$CA_CERT" -noout -subject -issuer -dates -fingerprint -sha256
bin/run native-verify "$INV_CURRENT" --ask-pass --ask-become-pass
~~~

Compare the CA fingerprint with the independent approved record. Do not
continue if the verification fails. Create a new batch for each addition.

~~~bash
export BULK_ROOT="$(mktemp -d "$ENV_DIR/bulk-review-XXXXXXXX")"
export BULK="$BULK_ROOT/bulk.yml"
export BULK_STATE="$BULK_ROOT/state"
install -d -m 700 "$BULK_STATE"
read -r -p 'New unique uppercase QM name: ' NEW_QM
export NEW_QM
python docs/rc7-lab-scripts/configure-bulk.py
bash bin/bulk-qm.sh plan "$INV_CURRENT" "$BULK" > "$BULK_ROOT/plan.json" &&
  echo 'BULK PLAN: PASS'
python docs/rc7-lab-scripts/check-bulk-plan.py
~~~

The helper uses the latest monitoring port map, preserves existing
assignments and includes `integrations.monitoring_config`. Review the
manifest's capacity thresholds, port pools, CA pin, and all planned
assignments. Example lab allocations were 9157, 9158 and 9159 for monitoring
and 9500–9502 for replication. Actual allocations come from the plan.
Adjust approved capacity and pool settings before planning; regenerate
and review the plan if inputs change. Do not edit an in-progress batch.

~~~bash
"${EDITOR:-vi}" "$BULK"
# After any edits, rerun plan and review its output.
bash bin/bulk-qm.sh plan "$INV_CURRENT" "$BULK" > "$BULK_ROOT/plan.json" &&
  python docs/rc7-lab-scripts/check-bulk-plan.py
~~~

Only after approval, enable the explicit change gate and apply.

~~~bash
python docs/rc7-lab-scripts/approve-bulk.py
bash bin/bulk-qm.sh apply "$INV_CURRENT" "$BULK" --ask-pass --ask-become-pass
rc=$?
echo "APPLY EXIT: $rc"
~~~

Exit 3 with WAITING_FOR_PKI is the expected signing checkpoint. For any
other nonzero exit, stop and inspect the journal. If the operation is
already complete, skip signing and run validation. Do not sign a
different QM or regenerate existing keys. The following local signer is
only for the approved lab where the operator is authorized to use the CA
key. Otherwise transfer the public CSRs to the approved external signer
and follow ADD-QUEUE-MANAGER.md.

~~~bash
# Only at WAITING_FOR_PKI for the current approved QM:
read -r -p 'Authorized CA key path on signing host: ' CA_KEY
test -r "$CA_KEY" || exit 1
python bin/add_qm_sign_gate.py \
  --inventory "$BULK_STATE/$NEW_QM/inventory" \
  --request "$BULK_STATE/$NEW_QM/request.yml" \
  --ca-cert "$CA_CERT" --ca-key "$CA_KEY"
# Continue only after PKI GATE: PASS
bash bin/bulk-qm.sh resume "$INV_CURRENT" "$BULK" --ask-pass --ask-become-pass
bash bin/bulk-qm.sh validate "$INV_CURRENT" "$BULK" --ask-pass --ask-become-pass
~~~

For multiple new QMs, repeat the signing gate only for the current pending
entry and resume until exit 0. Review the final candidate after validation.
Keep the original state immutable. The new QM's monitoring port and local
discovery are enrolled by the bulk monitoring integration. Discovery alone
does not provision arbitrary unknown QMs.

~~~bash
export INV_TEST="$BULK_STATE/final-inventory"
export MON_TEST="$BULK_STATE/final-monitoring.yml"
export QM="$NEW_QM"
export MON_CURRENT="$MON_TEST"
python docs/rc7-lab-scripts/check-monitoring-ports.py
bin/run native-verify "$INV_TEST" --ask-pass --ask-become-pass
~~~

## 14. Controlled failover and metric verification

Only in the isolated idle Developer lab, with independent recovery access
and no concurrent maintenance, run the guarded acceptance. Review the
exact QM and Active in the HAFAIL prompt. This stops and restores the
selected monitor and can interrupt client connections. Preserve the output.
The stability gate waits for consecutive active monitor observations before
final verification.

~~~bash
bin/run native-failover "$INV_TEST" "$QM" --ask-pass --ask-become-pass
~~~

After successful completion, verify discovery on all three nodes.
An empty list is normal on a node with no eligible Active QMs. Compare
the discovered target with the live Native HA role. Select the inventory
alias from the target for the requested QM.

~~~bash
export DISCOVERY_PORT="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["MON_TEST"]))["monitoring_discovery_port"])')"
ansible -i "$INV_TEST/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://127.0.0.1:$DISCOVERY_PORT/discovery" --ask-pass

export TEST_PORT="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["MON_TEST"]))["monitoring_ports"][os.environ["QM"]])')"
read -r -p 'Active inventory alias from discovery: ' ACTIVE_HOST
ansible -i "$INV_TEST/hosts.yml" "$ACTIVE_HOST" -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://127.0.0.1:$TEST_PORT/metrics" --ask-pass
~~~

Inspect the output for `ibmmq_` samples with the requested `qmgr` label.
Use the inventory alias, never a password, at the Active prompt. Enter
SSH credentials only at the SSH password prompt. If a password was entered
into a command or shared in a transcript, rotate it through the approved
process. Ansible command may report CHANGED for a read-only curl.

The lab observed the new QM move between nodes and return to 3/3 quorum.
Discovery identified the new Active and local curl returned its MQ metrics.
The other QMs passed health checks. Local metrics do not establish central
Prometheus ingestion or application transaction survival. A previous run
failed on a transient monitor state; the stability gate was added and the
subsequent guarded run passed. Do not repeat an outage solely to scrape.

### Troubleshooting and rollback

- If Web readback fails for the new QM, keep Web onboarding pending. The
  full verify path includes Web and NGINX. Do not disable security controls.
  Future Web enrollment requires the separate application bridge/OAM,
  approved PKI, JKS and registration workflow in WEB-CONSOLE.md.
- If the monitor is deactivating, inspect `systemctl status` and
  `journalctl -u mqmonitor@<QM>.service` on the affected node through
  approved access. Check all three native roles and quorum before any
  further action. Preserve failure output and checkpoints.
- If a helper reports a command failure, confirm the destination connection
  and `mq_install_path` on each host. Update the source using a reviewed
  fast-forward pull. Do not bypass the health or approval gates.
- If discovery is stale or no metrics appear, inspect the per-QM monitoring
  timer, discovery service and exporter logs on the current Active. Review
  the latest port map. Keep exporters on loopback until approved scraper
  access is configured. Do not restart all MQ services.
- If restoration fails, use independent recovery access and the approved
  operator procedure for the originally stopped monitor. Never delete or
  recreate a QM to clear a failed acceptance. Recheck all groups and preserve
  all PKI and batch state.
