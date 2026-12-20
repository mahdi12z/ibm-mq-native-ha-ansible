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
