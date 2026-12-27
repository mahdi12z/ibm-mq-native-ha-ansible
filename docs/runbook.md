# IBM MQ Native HA RC7 — Execution & Runtime Validation Runbook

**Repository:** `mahdi12z/ibm-mq-native-ha-ansible`  
**Branch:** `feature/rc7-production-multi-qm`  
**Controller:** `/root/ibm-mq-native-ha-rc7`  
**Private State:** `/root/ibm-mq-rc7-private`  
**Target:** Three-node IBM MQ Native HA cluster + dedicated NGINX  
**Current verified source commit:** `1ad2541`  
**Execution mode:** Offline-aware, additive, checkpoint-preserving

---

## 1. Critical safety rules

1. Never execute fresh deployment against the existing cluster.
2. Never reset, recreate or delete existing Queue Managers.
3. Preserve all original inventory snapshots, private state, Vault, certificates and checkpoints.
4. Never overwrite an existing bulk manifest or signed certificate.
5. Never execute an operation when the worktree contains unexplained modifications.
6. All disruptive operations require explicit approval and a dedicated lab change window.
7. Do not assume that passing source tests proves actual IBM MQ runtime compatibility.
8. Keep all private inputs and generated keys outside Git.
9. Only one authorized controller may operate on the cluster during a change window.

---

## 2. Synchronize the repository

Run on the Ansible controller:

```bash
sudo -i
cd /root/ibm-mq-native-ha-rc7

export BRANCH="feature/rc7-production-multi-qm"

echo "=== CURRENT STATE ==="
git status --short
git log -1 --oneline

# Stop if there are unexplained local changes.
test -z "$(git status --porcelain)" || {
    echo "STOP: Local changes detected. Preserve and inspect them."
    exit 1
}

echo "=== FETCH ==="
git fetch origin

echo "=== UPDATE ==="
git switch "$BRANCH"
git pull --ff-only origin "$BRANCH"

echo "=== VERIFY ==="
git log -1 --format='%H %s'
git status --short
```

Expected commit:

```text
1ad2541 (or a newer reviewed commit)
```

Verify remote and local references:

```bash
git rev-parse HEAD
git ls-remote origin "refs/heads/$BRANCH"
```

The two SHA values must match.

Do not push the old `1ab0aab` commit again.

---

## 3. Initialize the controller environment

```bash
cd /root/ibm-mq-native-ha-rc7

test -x .venv/bin/python || {
    echo "STOP: Project virtualenv missing"
    exit 1
}

source .venv/bin/activate

python --version
ansible --version

export PROJECT="$PWD"
export PRIVATE_ROOT="/root/ibm-mq-rc7-private"
export STATE="$PRIVATE_ROOT/bulk-batch-001"

test -d "$STATE" || {
    echo "STOP: Existing bulk state not found"
    exit 1
}
```

Do not recreate the existing private state directory.

If dependencies are missing, use the approved offline wheelhouse or the organization's approved package source. Do not assume Internet access.

---

## 4. Run automated validation

Execute the same validation entrypoint used by GitHub Actions:

```bash
cd "$PROJECT"

python bin/scan-source.py

bin/run validate inventories/example
```

This validates repository source, fixtures and Ansible syntax.

Also verify Python compilation:

```bash
python -m compileall -q bin tests
```

Expected:

- Source scan: PASS
- Unit and fixture tests: PASS
- Ansible validation: PASS
- Python compilation: PASS

Record the exact test count and skipped tests from the actual output. Do not infer the result from a previous CI execution.

**Important:** These checks do not contact IBM MQ nodes.

---

## 5. Verify the private inventory

Select the original immutable inventory for the QM being processed.

Do not automatically use `final-inventory` for an earlier QM's original add request.

```bash
find "$STATE" -maxdepth 4 -type f \
  \( -name 'hosts.yml' -o -name 'request.yml' \
  -o -name '*checkpoint*' -o -name '*report*' \) \
  -print
```

Inspect the inventory paths without displaying secrets:

```bash
python - <<'PY'
import yaml
from pathlib import Path

state = Path("/root/ibm-mq-rc7-private/bulk-batch-001")

for inv in sorted(state.glob("*/inventory/group_vars/all/site.yml")):
    data = yaml.safe_load(inv.read_text())
    print("\nInventory:", inv)
    for key in ("mq_install_path", "mq_data_root", "mq_installation"):
        print(f"{key}: {data.get(key)}")
PY
```

The currently qualified deployment profile is:

```yaml
mq_install_path: /opt/mqm
mq_data_root: /var/mqm
mq_installation: Installation1
```

Keep these values for the existing lab unless a complete custom-layout compatibility qualification has been performed.

The new application helper receives explicit inventory paths and verifies the registered MQ installation. This does not independently certify arbitrary installation layouts throughout the entire deployment.

---

## 6. Read-only target verification

Before application provisioning, verify all three MQ nodes.

```bash
ansible -i "$INV/hosts.yml" mq_nodes -b \
  -m command \
  -a '/opt/mqm/bin/dspmqinst' \
  --ask-pass --ask-become-pass
```

For the selected QM:

```bash
export QM="QM02"

ansible -i "$INV/hosts.yml" mq_nodes -b \
  -m command \
  -a "/opt/mqm/bin/dspmqinf $QM" \
  --ask-pass --ask-become-pass
```

Verify:

- Registered installation name matches the inventory.
- Installation path matches the inventory.
- Queue Manager name matches the requested QM.
- Directory and Prefix are valid.
- All three nodes report consistent registration.
- The Queue Manager data directory exists.
- No unexpected symlink or path substitution exists.

Then check Native HA:

```bash
ansible -i "$INV/hosts.yml" mq_nodes -b \
  -m command \
  -a "/opt/mqm/bin/dspmq -m $QM -o nativeha -x" \
  --ask-pass --ask-become-pass
```

Expected:

- One Active.
- Two Replicas.
- Quorum 3/3.
- All members synchronized.
- Zero backlog.
- Normal HA status.

Stop if the outputs disagree or the cluster is unhealthy.

---

## 7. Application provisioning

This stage is for a newly created and approved isolated QM. It is not a replacement for the bulk creation workflow.

First identify the original immutable inventory and original add request:

```bash
read -r -p "Original QM inventory directory: " INV
read -r -p "Original add request YAML: " ADD
read -r -p "Private application request YAML: " APP_CONFIG

test -f "$INV/hosts.yml"
test -f "$INV/group_vars/all/site.yml"
test -f "$ADD"
```

Create a new private application request without overwriting an existing file:

```bash
cd "$PROJECT"

umask 077

test ! -e "$APP_CONFIG" || {
    echo "STOP: Application request already exists"
    exit 1
}

install -m 0600 \
  add-qm-application.example.yml \
  "$APP_CONFIG"
```

Edit the private request:

```bash
${EDITOR:-vi} "$APP_CONFIG"
```

Configure:

- Unique application listener.
- Unique SVRCONN channel.
- Approved application queues.
- Dedicated non-privileged client identities.
- Exact per-queue permissions.
- Independent application server CA fingerprint.
- Independent application client CA fingerprint.

Do not reuse replication CA credentials.

### 7.1 Plan

```bash
bash bin/add-qm-app.sh plan \
  "$INV" "$ADD" "$APP_CONFIG"
```

Review the generated plan.

Do not proceed if:

- QM identity is wrong.
- Port conflicts exist.
- DNS mappings are incomplete.
- Certificate fingerprints are incorrect.
- Existing identities would be adopted.
- Application privileges exceed the approved scope.

### 7.2 Prepare

Only after the original add-QM approval and application approval have been granted:

```yaml
authorize_add: true
```

in the original add request, and:

```yaml
authorize_application: true
```

in the application request.

Then:

```bash
bash bin/add-qm-app.sh prepare \
  "$INV" "$ADD" "$APP_CONFIG" \
  --ask-pass --ask-become-pass
```

The operation creates dedicated identities and per-node application keys/CSRs. It does not expose the application listener.

### 7.3 External CA signing

Use the approved external CA process.

Required public files:

```text
application/signed/
├── server-ca.crt
├── client-ca.crt
├── server-ibm01.crt
├── server-ibm02.crt
├── server-ibm03.crt
└── client-orderapp.crt
```

The exact filenames must match the configured client identities and inventory aliases.

Never transfer endpoint private keys between nodes.

Verify:

- Approved CA fingerprints.
- Certificate validity.
- Correct SAN and subject.
- Correct EKU.
- CSR/public-key matching.
- Separate server and client trust domains.

### 7.4 Activate

After all signed public certificates are placed in the approved private state:

```bash
bash bin/add-qm-app.sh activate \
  "$INV" "$ADD" "$APP_CONFIG" \
  --ask-pass --ask-become-pass
```

The playbook validates all three nodes before configuring MQSC, application TLS, queues, channel, CHLAUTH, OAM and listener state.

### 7.5 Verify

```bash
bash bin/add-qm-app.sh verify \
  "$INV" "$ADD" "$APP_CONFIG" \
  --ask-pass --ask-become-pass
```

Then:

```bash
bash bin/add-qm-acceptance.sh health \
  "$INV" "$ADD" \
  --application-config "$APP_CONFIG" \
  --ask-pass --ask-become-pass
```

Perform real client mTLS and authorized/unauthorized queue-operation tests separately.

---

## 8. Monitoring and Web Console

These are separate approval stages.

Do not assume application activation automatically completes:

- Monitoring OAM enrollment.
- Exporter registration.
- Web bridge provisioning.
- Remote-admin CA trust.
- JKS import.
- CMS trust.
- Web Console remote registration.
- Authenticated Web UI access.

Follow:

```text
docs/MONITORING.md
docs/AUTO-DISCOVERY.md
docs/WEB-CONSOLE.md
docs/ADD-QM-APPLICATION.md
docs/BULK-QUEUE-MANAGERS.md
```

Preserve the original inventory and each QM's immutable checkpoint.

---

## 9. Final verification

After every approved stage:

```bash
git status --short
git log -1 --oneline
```

Verify the cluster:

```bash
ansible -i "$INV/hosts.yml" mq_nodes -b \
  -m shell \
  -a 'dspmq -o all' \
  --ask-pass --ask-become-pass
```

Collect the results for every Queue Manager and every node.

Do not declare success based only on:

- Successful Ansible execution.
- Successful MQSC commands.
- Passing unit tests.
- A successful Web remote registration readback.

Actual client authentication, message delivery, persistent-message failover, browser authorization and recovery require separate runtime acceptance.

---

## 10. Recovery rules

If an operation fails:

1. Stop further mutations.
2. Preserve the original inventory and private request.
3. Preserve the immutable plan and checkpoint.
4. Preserve all CSR and signed certificate material.
5. Collect sanitized Ansible and MQ logs.
6. Identify the exact failed stage.
7. Resume only through the supported checkpoint-aware wrapper.
8. Never delete or recreate an existing QM to bypass an error.

Do not manually modify checkpoint fingerprints or progress journals.

---

## 11. Final acceptance status

| Gate | Required evidence |
|---|---|
| Source validation | GitHub Actions PASS |
| Local validation | `bin/run validate` PASS |
| Installation discovery | `dspmqinst` verified |
| QM registration | `dspmqinf` verified on all nodes |
| Native HA | 3/3 healthy |
| Application | Signed certificates and MQSC readback |
| Client mTLS | Real client connection tests |
| Monitoring | Active-only exporter verification |
| Web Console | JKS, CMS trust and real login |
| Failover | Persistent message survival |
| Multi-QM | Independent Active roles and no cross-QM disruption |
| Capacity | Measured workload and resource qualification |

**Release decision:** RC7 remains a candidate until all required live acceptance gates are independently verified.

Never promote it to production based on source CI alone.

## 12. Current RC7 Execution Status — 2026-12-26

### Completed and verified

- Bulk provisioning of QM02 and ORDER_QM.
- Existing QM01 preserved and healthy.
- Three MQ nodes and nine Native HA instances.
- Replication TLS and Native HA synchronization.
- One Active and two synchronized Replicas per QM.
- Quorum 3/3 across all three Queue Managers.
- Bulk checkpoints and resume workflow.
- Source validation and recorded automated regression tests.

### Partially completed

- Monitoring services and discovery infrastructure are present.
- QM01 exporter is operational on port 9157.
- QM02 and ORDER_QM monitoring enrollment remains incomplete.
- Exporter failure on ibm02 requires investigation.
- Monitoring configuration and fixture validation are not equivalent to full runtime monitoring acceptance.

### Pending

1. Complete monitoring enrollment for all Queue Managers.
2. Complete application provisioning and actual client mTLS verification.
3. Complete JKS/CMS trust and IBM MQ Web Console remote registration.
4. Verify real Web Console authentication and authorization.
5. Execute controlled single-QM failover.
6. Verify reboot recovery.
7. Verify persistent-message survival across failover.
8. Execute capacity and performance qualification for 27+ Queue Managers.

### Release decision

RC7 Bulk Deployment and Native HA provisioning have passed the recorded target-node checks.

RC7 is not yet production-qualified.

Web Console, complete monitoring, application security, failover, recovery and capacity acceptance remain outstanding.

Do not merge into main or declare production readiness until the mandatory release gates have passed.
