# RC5 -> RC6 controller upgrade (candidate)

This is a **source/controller upgrade**, not an IBM MQ binary upgrade and not
authorization to change a production Queue Manager. Ubuntu 24.04, IBM MQ
10.0.0.5 lab baseline, three MQ nodes, one web proxy, independent local storage,
TLS/mTLS, offline targets and private secrets remain unchanged.

1. Preserve the checked-out RC5 commit, private immutable inventories, deployment
   states, Vault, signed PKI, CCDT, offline MQ/DEB packages and monitoring inputs.
   Use supported encrypted controller backup; never copy private inputs into Git.
2. On the approved connected packaging host, build an updated dependency
   wheelhouse following [AIRGAP](AIRGAP.md). Controller cryptography is pinned
   to 50.0.0 in RC6; rebuild and verify all approved artifacts and test the
   wheelhouse for the **controller platform/Python 3.12**. Targets remain offline.
3. Check out the reviewed RC6 commit in a separate directory and create a fresh
   private controller virtualenv. Install dependencies from the approved offline
   wheelhouse only (on an offline controller):

   ```bash
   python3.12 -m venv "$RC6_VENV"
   source "$RC6_VENV/bin/activate"
   python -m pip install --no-index --find-links "$WHEELHOUSE" -r requirements.txt
   python -m pip check
   bin/run validate inventories/example
   # Use original immutable deployment inventory with matching controller state.
   bin/run controller-check "$ORIGINAL_DEPLOYMENT_INV" "$CFG"
   ```

4. Verify the actual installed environment read-only; compare MQ and NGINX
   versions, all registered QMs and actual inventory. Run `bin/run verify "$INV"`
   only against the approved environment; existing verify may report unresolved
   web definitions. Do not repair by rerunning the full installer.
5. On a dedicated lab, qualify the new workflows in order: capacity, bulk plan,
   prepare/sign/activate, application, remote web and monitoring. Reconcile
   monitoring only under approval using the existing workflow; verify actual
   scrape targets and alerts. Use [Production Qualification](PRODUCTION-QUALIFICATION.md).
6. Do not merge or deploy before independent review and lab evidence. Use the
   same controller account, exclusive change window and preserved private
   checkpoints for all operations.

## Rollback

A source-only upgrade can be rolled back by switching to the verified RC5
checkout and its separate RC5 virtualenv. This does **not** roll back remote
changes, revoke certificates, delete QM data or revert MQ configuration. Do not
apply RC5 with an old inventory against newly created QMs. For a partially
completed operation preserve logs, plan and all signed state; follow the
operation-specific resume/manual recovery guidance. Reconcile only the known
previous monitoring configuration after review of live topology. Never
delete or rebuild a QM to make the source version match.
