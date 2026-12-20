# RC7 Native HA Auto Discovery and Reconciliation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a continuously running, fail-closed service that discovers Native HA queue managers on the three existing MQ nodes and reconciles approved monitoring and IBM MQ Web Console registrations without changing MQ runtime state.

**Architecture:** Extend the existing RC6 monitoring/discovery foundation. A least-privilege per-node agent enumerates local QMs, validates Native HA evidence, and writes atomic snapshots plus transition summaries. Approved Web policy files are generated only by the existing all-node Web enrollment workflow. A per-QM systemd timer checks local HA health and Web prerequisites, preserves exact existing remote definitions, and adds only a missing registration. No controller-side aggregator or dynamic Prometheus exporter enrollment is implemented in this phase.

**Tech Stack:** Python 3 standard library, systemd, IBM MQ 10.0 command-line interfaces (`dspmq`, `dspmqweb`, `setmqweb remote`), existing Ansible roles and monitoring exporter/discovery code.

**Spec:** RC7 approval in conversation; RC6 architecture, monitoring, bulk QM, Web Console, recovery, capacity and production-qualification documentation.

## Global Constraints

- Preserve the three MQ nodes plus one dedicated NGINX architecture, independent storage, Native HA groups, direct application CCDT/mTLS, and existing MQ data.
- Do not modify the existing Ansible fresh-install ecosystem or migrate/recreate queue managers as part of this feature.
- No runtime Internet access or new third-party Python dependencies; Python 3 standard library only.
- Do not invent certificates, private keys, passwords, CCDTs, channels, OAM grants, or privileged identities.
- Discovery is read-only. Reconciliation is allowlisted, additive, idempotent, checkpointed, and fail-closed.
- Never stop/restart a queue manager, change Native HA election, change CHLAUTH/CONNAUTH/OAM, or alter existing working Web registrations automatically.
- Detect QMs independently on every node; one node may be Active for QM-A and Replica for QM-B.
- Keep secrets, live inventories, credentials, private PKI, runtime state and raw logs outside Git.
- Preserve the RC6 CLI bulk workflow as the approved creation path; auto-discovery must not silently provision new QMs.
- Keep all changes on `feature/rc7-production-multi-qm`; do not merge to main or deploy to production without separate approval and runtime evidence.

## Review Focus

- A non-NativeHA or standalone QM must never be treated as an eligible Native HA group; test mixed local QM listings.
- Conflicting group identity, inconsistent node membership, stale role evidence, loss of quorum, or an unreachable node must block Web mutations; test partial and contradictory observations.
- A newly discovered QM without a complete approved Web identity/CCDT/trust/channel bundle must remain pending; test missing and malformed prerequisites.
- Existing remote Web definitions must never be overwritten, deleted, or re-keyed; test exact-match no-op and conflicting-registration refusal.
- Restart, crash, lock contention, partial command success, and state-file corruption must recover without duplicate registrations or destructive rollback; test checkpoint replay and atomic state persistence.

---

### Task 1: Discovery contract and parser

**Files:**
- Create: `tests/test_autodiscovery.py`
- Create: `monitoring/autodiscovery.py`

**Interfaces:**
- Implements `parse_local_qm_listing`, `parse_nativeha`, `discover`, and strict state classification.
- Consumes only local command output; no network or MQ mutations.

- [x] **Step 1: Write failing tests** for multiple local QMs, valid Native HA Active/Replica, standalone/not-configured QM, malformed output, duplicate names, underscores, and ambiguous group membership.
- [x] **Step 2: Run** focused tests and verify parser behavior.
- [x] **Step 3: Implement** strict parsers using documented `dspmq -o all` enumeration and per-QM `dspmq -m NAME -o nativeha -x` evidence; treat return code 5 and expected status codes explicitly.
- [x] **Step 4: Run focused tests** and repository regression suite.
- [x] **Step 5: Commit** the parser and tests.

### Task 2: Durable observation store and reconciliation state machine

**Files:**
- Modify: `monitoring/autodiscovery.py`
- Extend: `tests/test_autodiscovery.py`

**Interfaces:**
- Produces `load_state(path) -> dict`, `atomic_write_state(path, state) -> None`, and `reconcile_observation(previous, current, policy) -> list[Action]`.
- State records schema version, node identity, boot ID, observation timestamps, QM/group identity, observed role/quorum, prerequisite readiness, per-integration status, last action fingerprint and checkpoint.

- [x] **Step 1: Write tests** for atomic replace, corrupt/old schema, stale observation, boot change, no-op repeat, interrupted action, and safe retry.
- [x] **Step 2: Run** focused state-store and transition tests.
- [x] **Step 3: Implement** strict schema validation, bounded file size, symlink refusal, restrictive permissions, fsync + atomic replace, and monotonic checkpoint transitions.
- [x] **Step 4: Run** focused tests including permission and corruption cases.
- [x] **Step 5: Commit** state-store implementation.

### Task 3: Least-privilege local discovery daemon

**Files:**
- Modify: `monitoring/autodiscovery.py`
- Create: `roles/mq_monitoring/templates/ibm-mq-autodiscovery.service.j2`
- Modify: `roles/mq_monitoring/tasks/main.yml`
- Extend: `tests/test_autodiscovery.py`
- Create: `tests/test_web_reconcile_units.py`

**Interfaces:**
- CLI: `python3 /opt/mq-exporter/autodiscovery.py --config /etc/mq-exporter/autodiscovery.json`.
- Discovery runs as non-login `mqm` and executes only read-only argv-based MQ commands. The separate Web oneshot runs as `mqm` with a systemd-encrypted per-QM credential and invokes the existing IBM-aware preflight/registration helpers. No shell interpolation.

- [x] **Step 1: Write tests** for bounded argv commands, timeouts, subprocess errors, SIGTERM handling, poll interval bounds, lock contention, and no shell invocation.
- [x] **Step 2: Run** focused tests.
- [x] **Step 3: Implement** bounded polling with jitter, single-instance lock, graceful shutdown, per-QM failure isolation, and journald-safe structured status (no credentials or private paths).
- [x] **Step 4: Add systemd hardening** (NoNewPrivileges, ProtectSystem, ProtectHome, PrivateTmp, restrictive capabilities, explicit writable state directory, restart policy); add Ansible install/verify/enable tasks without altering the existing fresh-deploy flow.
- [x] **Step 5: Run** Python tests, Ansible syntax checks, and `systemd-analyze verify` in CI; live lab validation remains a release gate.

### Task 4: Approved Web Console enrollment and drift-safe reconciliation

**Files:**
- Create: `monitoring/web_reconcile.py`
- Create: `tests/test_web_reconcile.py`
- Modify: `add-qm-web.yml`
- Create: `tasks/remote-auto-reconcile.yml`
- Create: `tasks/remote-autodiscovery-preflight.yml`
- Create: `roles/mq_monitoring/templates/mq-web-reconcile-policy.json.j2`
- Create: `roles/mq_monitoring/templates/ibm-mq-web-reconcile@.service.j2`
- Create: `roles/mq_monitoring/templates/ibm-mq-web-reconcile@.timer.j2`

**Interfaces:**
- Implements `load_policy`, `healthy_nativeha_for_web`, and `reconcile` in `monitoring/web_reconcile.py`.
- Policy is generated after the approved `add-qm-web` workflow completes all-node preflight and exact readback. A per-node host-bound encrypted credential is supplied through `LoadCredentialEncrypted`; no password is passed in argv or logged.

- [x] **Step 1: Write tests** for exact existing entry (no-op), missing entry with complete approved prerequisites (add), missing prerequisites (pending), conflicting same-name/uniqueName (refuse), malformed CCDT/store paths, and command failure after submission.
- [x] **Step 2: Run** focused tests.
- [x] **Step 3: Implement** additive-only reconciliation using supported `dspmqweb remote` readback and `setmqweb remote add`; never delete or update an existing entry automatically.
- [x] **Step 4: Ensure** all three mqweb nodes reconcile independently and only against their local approved material; verify exact readback after each action and persist a success checkpoint; an interrupted add is safely replayed through exact remote-definition readback.
- [x] **Step 5: Run** tests and commit.

### Task 5: Monitoring enrollment without privilege drift

**Files:**
- Modify: `monitoring/discovery.py`
- Modify: `monitoring/reconcile.py`
- Create: `tests/test_autodiscovery_monitoring.py`

**Interfaces:**
- Discovery target set is generated from validated observations and approved exporter-port policy; existing HTTP-SD output schema remains compatible.
- Only a fully validated healthy Active QM may be advertised. Exporter startup is allowed only for already provisioned exporter config and OAM prerequisites.

- [ ] **Step 1: Write failing tests** for dynamic discovery, role handover, duplicate port collision, missing exporter bundle/config/OAM, and stale snapshot suppression.
- [ ] **Step 2: Run** focused tests and verify failure.
- [ ] **Step 3: Implement** dynamic target generation and safe exporter reconciliation without granting OAM, creating identities, or allocating unapproved ports automatically.
- [ ] **Step 4: Run** all discovery and monitoring tests; verify existing static inventory mode remains backward-compatible.
- [ ] **Step 5: Commit** monitoring integration.

### Task 6: Operator policy, lifecycle, diagnostics and upgrade documentation

**Files:**
- Create: `docs/AUTO-DISCOVERY.md`
- Create: `docs/UPGRADE-RC7.md`
- Modify: `README.md`
- Modify: `docs/ARCHITECTURE.md`
- Modify: `docs/MONITORING.md`
- Modify: `docs/WEB-CONSOLE.md`
- Modify: `docs/VALIDATION.md`

- [x] **Step 1:** Document service lifecycle, policy schema, enrollment prerequisites, supported states, audit events, offline installation, upgrade, rollback and troubleshooting.
- [x] **Step 2:** Document that discovered does not mean approved/connected; provide explicit pending and conflict states.
- [ ] **Step 3:** Add a no-mutation dry-run command and examples. (Deferred; not required for the implemented timer workflow.)
- [x] **Step 4:** Cross-check docs against actual CLI, systemd units, Ansible tasks and tests.
- [x] **Step 5: Commit** documentation.

### Task 7: Full regression and production-readiness gates

**Files:**
- Modify: CI workflow only if needed to run the new tests and static checks.
- Create: `docs/RC7-VALIDATION.md`

- [x] **Step 1:** Run repository Python tests, source scan, Ansible syntax and systemd unit verification in CI. Ruff/Bandit comparison and full secret-scan coverage remain additional hardening work.
- [ ] **Step 2:** Test service lifecycle on disposable Ubuntu 24.04 hosts with IBM MQ 10.0 lab media.
- [ ] **Step 3:** Test multiple QMs with different Active nodes, failover, node loss, daemon restart, state corruption, partial Web command and exact existing-registration preservation.
- [ ] **Step 4:** Test Web Console admin/read-only/user login and actual MQ authentication with dedicated non-privileged identities.
- [ ] **Step 5:** Record evidence, gaps and release decision. Do not mark production-ready without live runtime and load evidence.

---

## Implementation status (2026-12-20)

- Tasks 1–4: implemented and covered by automated tests on the feature branch.
- Task 5: not implemented; Prometheus exporter enrollment remains static/inventory-driven.
- Task 6: operator docs, upgrade/rollback and validation record added; dry-run CLI deferred.
- Task 7: CI/static validation passed for commit `49ad37fcb379bc1edb0075e4d389bd68776d6443`; live MQ/HA/Web/mTLS/failover/scale qualification remains outstanding.

## Acceptance boundaries

- The daemon automatically discovers and reports QMs created through the approved lifecycle, including per-node Active/Replica role changes.
- It never creates a QM, grants MQ privileges, creates certificates, or invents Web Console credentials.
- Once the per-QM Web prerequisites are approved and staged on all nodes, the existing Web workflow registers the QM and RC7 periodically verifies/adds only a missing remote definition in each local IBM MQ Web Console.
- Existing FRA_FDCS JSSE/authentication issue remains a separate unresolved incident until real trace and client identity evidence prove a fix.
- RC6 bulk provisioning remains available and backward-compatible.
- CI/static validation is not a substitute for real MQ Native HA, mTLS, Web Console, failover, persistent-message and 27+ QM workload qualification.
