# RC7 Validation Record

## Branch and scope

- Branch: `feature/rc7-production-multi-qm`
- Base: `feature/rc6-multi-qm`
- Scope implemented: local Native HA discovery, atomic state/transition reporting, explicit node-scoped Web policy, and per-QM automatic Web remote-definition reconciliation.
- Scope boundary: automatic enrollment for inventory-approved new QMs is implemented by the bulk monitoring integration. Runtime discovery of an unapproved QM is read-only; it does not allocate ports or grant OAM. A controller-side aggregator is not included.

## Automated evidence

The following checks passed on the recorded CI run for commit `828f6ab429895d138ecb3f3224f26345828799b0`:

- `bin/scan-source.py`
- `bin/run validate inventories/example`
- 34 Python tests for IBM MQ Native HA parsing, command return codes, standalone classification, quorum/member consistency, state persistence, node-scoped approval policy, role changes, stale-state handling, bounded subprocess execution, lock contention and SIGTERM shutdown.
- 19 Web reconciler tests for policy/credential validation, current-boot and three-member health gating, exact-registration no-op, missing-registration add/readback, preflight/add failure and conflict refusal.
- One systemd unit test validating the Web reconciler service and timer templates with `systemd-analyze verify`.
- Python tests for Web policy ownership, credential validation, three-member/current-boot health gating, exact-registration no-op, missing-registration add/readback, and conflict refusal.
- `systemd-analyze verify` for the Web reconciler service and timer unit templates.
- Ansible syntax and repository validation performed by the CI workflow.

Local environment checks also exercised `systemd-creds encrypt/decrypt` with host-bound credentials and systemd 257. The CI run on `828f6ab` completed successfully, including `bin/scan-source.py`, `bin/run validate inventories/example`, and Ansible syntax checks. This is a syntax/functional check on the development host, not proof of target-node behavior.

## Safety properties covered by tests

- Unknown or ambiguous MQ command output is never interpreted as a standalone or healthy Native HA QM.
- Local discovery is read-only and uses bounded argv-based subprocess calls; no shell interpolation.
- State and checkpoint writes use restrictive permissions and atomic replacement.
- Reboot, stale observations, role transitions and missing QM observations are recorded without performing MQ mutations.
- Web reconciliation requires a root-owned, node-matched approved policy and fresh healthy 3/3 Native HA view.
- Exact existing Web registrations are left unchanged; conflicting definitions are refused.
- Missing registrations are added only after the existing IBM-aware preflight and exact readback.
- Credentials are passed through systemd's encrypted credential mechanism and stdin, not command-line arguments or logs.

## RC7 follow-up source validation (2026-12-20)

- Fixed automatic Web preflight to pass the inventory-derived MQ binary path, data root and installation identity; Active-side SSLKEYR validation uses the same root.
- A single node-local lock around the shared remote registration file protects cooperating registration helpers across different QMs and the manual apply workflow. A busy timer retries later without recording success. No distributed locks or new subsystem.
- Each discovery observation records its individual start timestamp; a slow or timed-out QM cannot refresh another QM's stale observation or abort the entire sweep. Previous-format snapshots remain readable; upgrade all discovery agents before enabling new Web policies.
- Enabled two previously inert monitoring unit-test suites in the existing validation runner. Added explicit 27-QM enumeration, timeout isolation, stale individual sample, runtime-path forwarding and registration lock tests.
- Local source validation: 188 tests across 23 unittest suites passed using the available system Python and fixture dependencies; source scan, shell syntax and systemd fixture verification passed. NGINX executable and pinned Ansible controller were unavailable locally. GitHub CI supplies the pinned controller requirements; check the current branch run separately. No IBM MQ target was contacted.
- The full installer still supports only the qualified vendor DEB layout (see `bin/check_contract.py`); inventory-driven helper arguments are not certification of arbitrary installation paths.
- Old approved Web policy JSON lacks the new required runtime fields. Re-run the approved Web enrollment apply workflow to render policy on all nodes; don't hand-edit it or rotate credentials. Until updated, it fails closed.
- Added staged new-QM JKS automation via add-qm-web-pki.sh: local key/CSR generation and fetch, then signed public certificate import into client.jks/trust.jks using the existing vendor runmqktool workflow. Private keys never leave their MQ node. External CA signing and CMS trust remain explicit gates; the new playbook has not yet been executed against IBM MQ targets.

## PKI import and inventory-path hardening (2026-12-20)

- The staged JKS import now runs a controller-side public-bundle validation before the MQ-node play starts. It verifies the dedicated remote-admin CA pin/constraints, all three CSR signatures and expected bridge subjects, issued leaf chain/validity/clientAuth EKU/key usage, CSR-to-leaf public-key equality, unique endpoint keys and configured leaf fingerprints. A failed preflight prevents the target-node import play from starting.
- The validator accepts the immutable Web plan passed as JSON by Ansible, so the official wrapper does not need to reconstruct or guess controller paths. The original positional CLI remains supported.
- Kept `/opt/mqm`, `/var/mqm` and `Installation1` as explicit supported-layout gates in the staged PKI playbook. This is intentional and matches `bin/check_contract.py`, which currently qualifies only the default IBM DEB installation/data layout; removing the playbook checks alone would falsely imply support for arbitrary layouts. Helper commands still receive paths from inventory, but non-default layouts remain unsupported until the repository-wide contract and acceptance helpers are changed together. The fixed `mqrweb1/2/3` identities likewise match the base application bridge/OAM workflow.
- Added regression coverage for valid CSR/leaf pairing, mismatched key, wrong subject, wrong fingerprint, controller preflight ordering and absence of fixed runtime paths in the PKI playbook.
- GitHub Actions run 392 on commit `28c2a870972a09bbdd70006d516288b95e8f459f` passed: source scan and `bin/run validate inventories/example` completed successfully; 191 tests across 23 unittest suites passed. The runner did not contact IBM MQ targets.
- Review: implementation was self-reviewed against the RC7 PKI acceptance boundary and the complete four-commit diff. No independent reviewer run was available; obtain a second-engineer review before merge.

## Approved requirement evidence matrix

| Requirement (RC7-SCOPE) | Source/fixture evidence | Remaining gate |
|---|---|---|
| 1. RC6 defect correction | Web argument mismatch and shared-file registration race fixed; previous behavior covered by regression tests | Reproduce and resolve actual RC6 connection issues |
| 2. At least 27 QMs | Bulk plan fixture and 27-QM local discovery fixture | Measure three-node runtime capacity and load |
| 3. Config-driven creation | Bulk plan/apply/resume and staged PKI | Real offline provisioning |
| 4. Independent discovery | Per-QM state, timeout isolation, freshness | Real MQ output |
| 5. Monitoring enrollment | Approved bulk integration with unique port map, OAM and verification; monitoring tests active | Real scrape and failover; no unknown-QM auto-adoption |
| 6. Web registration | Approved additive registration, host-local lock, encrypted credential timer | Real IBM remote API and authenticated UI |
| 7. Per-QM Active/Replica | Independent role parser and fixtures | Real multiple Active placements |
| 8. Generic authentication repair | PKI/CHLAUTH/OAM/remote configuration preflight and diagnostics | Actual failed connection evidence and user-role tests |
| 9. mTLS/JKS | New staged automation generates node-local private keys/CSRs, collects CSRs, imports signed leaf/CA material into per-node client/trust JKS, and checks aliases; Vault-derived passwords remain off argv/logs | External CA signing, CMS remote-admin CA trust, pin-matched preflight and real mTLS/Web authentication still require PKI/lab acceptance |
| 10. Single-QM outage | Existing explicit lab approval and per-QM monitor stop/start acceptance | Real persistent-message/recovery test, all peers unchanged |
| 11. RC6/offline preservation | Existing workflow and regression fixtures | Offline lab installation/replay |
| 12. Qualification | Source regression evidence and qualification runbook | Mandatory lab, security, capacity and acceptance evidence |

## Not yet validated

The following are release gates, not assumed successes:

1. Live deployment on the three production-equivalent Ubuntu 24.04 / IBM MQ 10.0.0.5 nodes.
2. Real `dspmq -o all` and `dspmq -o nativeha -x` output compatibility on every supported state.
3. End-to-end encrypted credential creation/decryption on each target node and actual per-QM JKS password verification.
4. Actual `dspmqweb remote` / `setmqweb remote add` behavior with the current Web Console remote configuration and mTLS material.
5. Three-node failover tests with different QMs Active on different nodes, node loss, quorum loss and recovery.
6. A newly provisioned QM through the full bulk workflow, including bridge user/channel/OAM creation, signed certificates, Web registration and automatic timer reconciliation.
7. Missing/expired certificates, changed passwords, missing JKS/truststore, malformed CCDT, stale policy, duplicate remote name and partial command completion.
8. Runtime verification of the existing approved bulk monitoring enrollment and automatic Active exporter handoff. Unapproved discovery never grants monitoring OAM or allocates ports.
9. Load/performance qualification with the expected 27+ QMs and production message rates.

## Release decision

**Status: implementation branch; not production-approved.** Automated CI is green for the recorded commit, but live MQ, mTLS, Web Console, failover and scale validation remain mandatory. Do not merge or deploy to production until the outstanding gates have evidence attached.
