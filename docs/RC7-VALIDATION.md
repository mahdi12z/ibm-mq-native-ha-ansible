# RC7 Validation Record

## Branch and scope

- Branch: `feature/rc7-production-multi-qm`
- Base: `feature/rc6-multi-qm`
- Scope implemented: local Native HA discovery, atomic state/transition reporting, explicit node-scoped Web policy, and per-QM automatic Web remote-definition reconciliation.
- Scope not implemented: dynamic Prometheus exporter enrollment/port allocation and controller-side cluster aggregator.

## Automated evidence

The following checks passed on the recorded CI run for commit `49ad37fcb379bc1edb0075e4d389bd68776d6443`:

- `bin/scan-source.py`
- `bin/run validate inventories/example`
- 34 Python tests for IBM MQ Native HA parsing, command return codes, standalone classification, quorum/member consistency, state persistence, node-scoped approval policy, role changes, stale-state handling, bounded subprocess execution, lock contention and SIGTERM shutdown.
- 19 Web reconciler tests for policy/credential validation, current-boot and three-member health gating, exact-registration no-op, missing-registration add/readback, preflight/add failure and conflict refusal.
- One systemd unit test validating the Web reconciler service and timer templates with `systemd-analyze verify`.
- Python tests for Web policy ownership, credential validation, three-member/current-boot health gating, exact-registration no-op, missing-registration add/readback, and conflict refusal.
- `systemd-analyze verify` for the Web reconciler service and timer unit templates.
- Ansible syntax and repository validation performed by the CI workflow.

Local environment checks also exercised `systemd-creds encrypt/decrypt` with host-bound credentials and systemd 257. The CI run on `49ad37f` completed successfully, including `bin/scan-source.py`, `bin/run validate inventories/example`, and Ansible syntax checks. This is a syntax/functional check on the development host, not proof of target-node behavior.

## Safety properties covered by tests

- Unknown or ambiguous MQ command output is never interpreted as a standalone or healthy Native HA QM.
- Local discovery is read-only and uses bounded argv-based subprocess calls; no shell interpolation.
- State and checkpoint writes use restrictive permissions and atomic replacement.
- Reboot, stale observations, role transitions and missing QM observations are recorded without performing MQ mutations.
- Web reconciliation requires a root-owned, node-matched approved policy and fresh healthy 3/3 Native HA view.
- Exact existing Web registrations are left unchanged; conflicting definitions are refused.
- Missing registrations are added only after the existing IBM-aware preflight and exact readback.
- Credentials are passed through systemd's encrypted credential mechanism and stdin, not command-line arguments or logs.

## Not yet validated

The following are release gates, not assumed successes:

1. Live deployment on the three production-equivalent Ubuntu 24.04 / IBM MQ 10.0.0.5 nodes.
2. Real `dspmq -o all` and `dspmq -o nativeha -x` output compatibility on every supported state.
3. End-to-end encrypted credential creation/decryption on each target node and actual per-QM JKS password verification.
4. Actual `dspmqweb remote` / `setmqweb remote add` behavior with the current Web Console remote configuration and mTLS material.
5. Three-node failover tests with different QMs Active on different nodes, node loss, quorum loss and recovery.
6. A newly provisioned QM through the full bulk workflow, including bridge user/channel/OAM creation, signed certificates, Web registration and automatic timer reconciliation.
7. Missing/expired certificates, changed passwords, missing JKS/truststore, malformed CCDT, stale policy, duplicate remote name and partial command completion.
8. Prometheus exporter discovery and monitoring reconciliation for newly created QMs; this is not part of the current implementation.
9. Load/performance qualification with the expected 27+ QMs and production message rates.

## Release decision

**Status: implementation branch; not production-approved.** Automated CI is green for the recorded commit, but live MQ, mTLS, Web Console, failover and scale validation remain mandatory. Do not merge or deploy to production until the outstanding gates have evidence attached.
