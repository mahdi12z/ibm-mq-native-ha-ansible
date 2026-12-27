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


## Optional Web security enrollment

A new Web request may explicitly set `authorize_security_refresh: true`.
When present in an approved bulk plan, the orchestrator runs the separate
Web security enrollment before registration. The refresh can interrupt TLS
connections for the selected QM. Schedule and authorize that impact. The
default is false and existing plans are unchanged. Web mTLS remains separate
from application OS-password authentication.

The journal records `web_securing` and `web_secured`. An interruption during
security enrollment can leave partial state. The existing security preflight
may refuse a retry. Preserve the state and inspect the selected QM before
any approved recovery. Do not force the journal or repeat a TLS refresh
blindly. Late Web enrollment still requires a separately authorized secure
phase before its apply phase.
