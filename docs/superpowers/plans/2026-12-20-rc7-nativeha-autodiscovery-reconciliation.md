# RC7 Native HA Auto Discovery and Reconciliation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a continuously running, fail-closed service that discovers Native HA queue managers on the three existing MQ nodes and reconciles approved monitoring and IBM MQ Web Console registrations without changing MQ runtime state.

**Architecture:** Extend the existing RC6 monitoring/discovery foundation rather than replace it. A least-privilege per-node agent enumerates local QMs using documented IBM MQ commands, validates Native HA membership and role evidence, persists an atomic local state journal, and reconciles only explicitly approved integrations. Web registration is additive and idempotent on each mqweb node, using pre-provisioned per-QM CCDT, client identity, trust material, channel and credential references; missing prerequisites produce a visible WAITING_FOR_PREREQUISITES state, never guessed credentials or certificates. A controller-side inventory aggregator may provide cluster-wide status, but it is not a distributed lock or authority to mutate MQ.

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
- Produces `parse_local_qm_listing(text) -> list[str]`, `parse_qm_nativeha(text, qm) -> dict`, and `classify_observation(observations) -> dict`.
- Consumes only local command output; no network, filesystem writes, or MQ mutations.

- [ ] **Step 1: Write failing tests** for multiple local QMs, valid Native HA Active/Replica, standalone/not-configured QM, malformed output, duplicate names, underscores, and ambiguous group membership.
- [ ] **Step 2: Run** `python tests/test_autodiscovery.py`; verify expected missing-interface failures.
- [ ] **Step 3: Implement** strict parsers using documented `dspmq -o all` enumeration and per-QM `dspmq -m NAME -o nativeha -x` evidence; treat return code 5 and expected status codes explicitly.
- [ ] **Step 4: Run focused tests** and existing `tests/test_discovery.py`.
- [ ] **Step 5: Commit** the parser and tests.

### Task 2: Durable observation store and reconciliation state machine

**Files:**
- Modify: `monitoring/autodiscovery.py`
- Create: `tests/test_autodiscovery_state.py`

**Interfaces:**
- Produces `load_state(path) -> dict`, `atomic_write_state(path, state) -> None`, and `reconcile_observation(previous, current, policy) -> list[Action]`.
- State records schema version, node identity, boot ID, observation timestamps, QM/group identity, observed role/quorum, prerequisite readiness, per-integration status, last action fingerprint and checkpoint.

- [ ] **Step 1: Write failing tests** for atomic replace, corrupt/old schema, stale observation, boot change, no-op repeat, interrupted action, and safe retry.
- [ ] **Step 2: Run** the focused test module and verify failures are caused by missing behavior.
- [ ] **Step 3: Implement** strict schema validation, bounded file size, symlink refusal, restrictive permissions, fsync + atomic replace, and monotonic checkpoint transitions.
- [ ] **Step 4: Run** focused tests including temp-directory permission and corruption cases.
- [ ] **Step 5: Commit** state-store implementation.

### Task 3: Least-privilege local discovery daemon

**Files:**
- Modify: `monitoring/autodiscovery.py`
- Create: `roles/mq_monitoring/templates/ibm-mq-autodiscovery.service.j2`
- Modify: `roles/mq_monitoring/tasks/main.yml`
- Create: `tests/test_autodiscovery_service.py`

**Interfaces:**
- CLI: `python3 /opt/mq-exporter/autodiscovery.py --config /etc/mq-exporter/autodiscovery.json`.
- Service runs as dedicated non-login `mqm` identity; it may execute only allowlisted read-only MQ discovery commands and approved `setmqweb remote` reconciliation commands. No shell interpolation.

- [ ] **Step 1: Write failing tests** for command allowlist, timeouts, subprocess errors, SIGTERM handling, poll interval bounds, lock contention, and no shell invocation.
- [ ] **Step 2: Run** focused tests and verify failure.
- [ ] **Step 3: Implement** bounded polling with jitter, single-instance lock, graceful shutdown, per-QM failure isolation, and journald-safe structured status (no credentials or private paths).
- [ ] **Step 4: Add systemd hardening** (NoNewPrivileges, ProtectSystem, ProtectHome, PrivateTmp, restrictive capabilities, explicit writable state directory, restart policy); add Ansible install/verify/enable tasks without altering the existing fresh-deploy flow.
- [ ] **Step 5: Run** Python tests, Ansible syntax checks, and `systemd-analyze verify` in CI/lab; commit.

### Task 4: Approved Web Console enrollment and drift-safe reconciliation

**Files:**
- Create: `monitoring/web_reconcile.py`
- Create: `tests/test_web_reconcile.py`
- Modify: `roles/mq_monitoring/tasks/main.yml`
- Create: `roles/mq_monitoring/templates/mq-web-autodiscovery.json.j2`

**Interfaces:**
- Produces `load_web_policy(path) -> dict`, `inspect_remote_entries() -> dict`, `plan_web_action(observed, approved) -> Action`, and `apply_web_action(action) -> Result`.
- Per-QM approved policy contains a unique remote name, expected QM name, absolute CCDT URL, client key-store/trust-store references, channel identity, and a credential reference handled interactively or by the existing encrypted Vault workflow. No password is passed in argv or logged.

- [ ] **Step 1: Write failing tests** for exact existing entry (no-op), missing entry with complete approved prerequisites (add), missing prerequisites (pending), conflicting same-name/uniqueName (refuse), malformed CCDT/store paths, and command failure after submission.
- [ ] **Step 2: Run** focused tests and verify failure.
- [ ] **Step 3: Implement** additive-only reconciliation using supported `dspmqweb remote` readback and `setmqweb remote add`; never delete or update an existing entry automatically.
- [ ] **Step 4: Ensure** all three mqweb nodes reconcile independently and only against their local approved material; verify exact readback after each action and persist checkpoint before/after command.
- [ ] **Step 5: Run** tests and commit.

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

- [ ] **Step 1:** Document service lifecycle, policy schema, enrollment prerequisites, supported states, audit events, offline installation, upgrade, rollback and troubleshooting.
- [ ] **Step 2:** Document that discovered does not mean approved/connected; provide explicit pending and conflict states.
- [ ] **Step 3:** Add a no-mutation dry-run command and examples.
- [ ] **Step 4:** Cross-check docs against actual CLI, systemd units, Ansible tasks and tests.
- [ ] **Step 5: Commit** documentation.

### Task 7: Full regression and production-readiness gates

**Files:**
- Modify: CI workflow only if needed to run the new tests and static checks.
- Create: `docs/RC7-VALIDATION.md`

- [ ] **Step 1:** Run every existing Python test module in isolated processes, source scan, shell syntax, Ansible syntax, focused Ruff, Bandit comparison and secret scan.
- [ ] **Step 2:** Test service lifecycle on disposable Ubuntu 24.04 hosts with IBM MQ 10.0 lab media.
- [ ] **Step 3:** Test multiple QMs with different Active nodes, failover, node loss, daemon restart, state corruption, partial Web command and exact existing-registration preservation.
- [ ] **Step 4:** Test Web Console admin/read-only/user login and actual MQ authentication with dedicated non-privileged identities.
- [ ] **Step 5:** Record evidence, gaps and release decision. Do not mark production-ready without live runtime and load evidence.

---

## Acceptance boundaries

- The daemon automatically discovers and reports QMs created through the approved lifecycle, including per-node Active/Replica role changes.
- It never creates a QM, grants MQ privileges, creates certificates, or invents Web Console credentials.
- Once the per-QM Web prerequisites are approved and staged on all nodes, it registers that QM additively in each local IBM MQ Web Console and verifies the stored definition.
- Existing FRA_FDCS JSSE/authentication issue remains a separate unresolved incident until real trace and client identity evidence prove a fix.
- RC6 bulk provisioning remains available and backward-compatible.
- CI/static validation is not a substitute for real MQ Native HA, mTLS, Web Console, failover, persistent-message and 27+ QM workload qualification.
