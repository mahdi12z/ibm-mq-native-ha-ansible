# Offline queue manager operations

All commands run on the authorized Ansible controller from the repository root. Keep inventories, Vaults, private keys and reports outside Git. Use a single controller for mutating operations.

## Prepare the controller

Transfer a verified source archive or Git bundle and approved offline dependencies. Follow [AIRGAP](AIRGAP.md) for OS packages and IBM licensed media. Verify checksums against independently approved values.

```bash
umask 077
read -r -p 'Absolute wheelhouse directory: ' WHEELHOUSE
(cd "$WHEELHOUSE" && sha256sum -c SHA256SUMS) || exit 1
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --no-index --find-links "$WHEELHOUSE" -r requirements.txt
python -m unittest discover -s tests -p 'test*managed*lifecycle*.py' -v
```

## Existing environment

Follow [EXISTING-SITE-WEB-MONITORING-EN](EXISTING-SITE-WEB-MONITORING-EN.md) for CA discovery, audit, Web compatibility checks and monitoring commands. Preserve working applications. External QMs without the required Web bridge cannot be automatically enrolled by the registration-only path.

## New managed QMs

Follow [BULK-MANAGED-LIFECYCLE](BULK-MANAGED-LIFECYCLE.md) and [INSTALL-TO-OPERATIONS-EN](INSTALL-TO-OPERATIONS-EN.md). Prepare private manifest and policy files from the examples. Use a complete original inventory, explicit OS-password or mTLS App policy, separate Web channel, existing CA, encrypted Vault, monitoring config and approved port allocations. The work and state directories must be private and distinct.

```bash
source .venv/bin/activate
umask 077
read -r -p 'Original inventory directory: ' INV_BASE
read -r -p 'Private bulk manifest: ' BULK
read -r -p 'Private lifecycle policy: ' POLICY
export INV_BASE BULK POLICY
bash bin/bulk-qm.sh plan "$INV_BASE" "$BULK"
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$POLICY" --plan
```

Review the plan and obtain the change window. TLS refresh can interrupt existing clients of the selected QM. HTTP federation must remain on a trusted network. Only after explicit approval:

```bash
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$POLICY" \
  --ask-pass --ask-become-pass
```

## Verify

```bash
export STATE="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["BULK"]))["state_dir"])')"
export CURRENT="$STATE/final-inventory"
ansible-inventory -i "$CURRENT/hosts.yml" --graph
```

Review the final inventory before promoting it to the authoritative inventory. Check Web queues, Prometheus targets, roster, Grafana and all existing QMs. For a previously enrolled QM with its private registration request:

```bash
read -r -p 'Private Web work directory: ' WORK
bash bin/existing-qm-web.sh verify "$CURRENT" "$WORK/existing.yml" \
  --ask-pass --ask-become-pass
```

In an approved maintenance window only, a single-QM failover can be tested using [FAILOVER](FAILOVER.md). Confirm the selected QM and its impact first.

```bash
read -r -p 'Approved QM for failover: ' QM
bash bin/run native-failover "$CURRENT" "$QM" --ask-pass --ask-become-pass
bash bin/existing-qm-web.sh verify "$CURRENT" "$WORK/existing.yml" \
  --ask-pass --ask-become-pass
```

Confirm the work directory belongs to the selected QM before running the second command. Check browser queues and monitoring again. Registration readback alone does not prove browser connectivity.

## Recovery and rollback

Keep original inputs, journals and state. Follow [RECOVERY](RECOVERY.md) and [EXISTING-QM-WEB](EXISTING-QM-WEB.md) for partial security operations. Never delete journals to bypass guards. Registration rollback only removes the operation-owned registration.

```bash
# Only after reviewing ownership and approving removal of this registration
bash bin/existing-qm-web.sh rollback "$CURRENT" "$WORK/existing.yml" \
  --ask-pass --ask-become-pass
```

TLS, OAM, certificates, federation and MQ data require separate recovery plans. Never remove the shared Web registry or delete a QM to retry.
