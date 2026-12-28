# Installation and operations offline

## Choose the correct path

For a fresh three-node Native HA cluster and NGINX, follow [INSTALLATION](INSTALLATION.md). For installed MQ, follow [existing-site guide](EXISTING-SITE-WEB-MONITORING-EN.md). Never run clean deployment on an existing cluster. Supported versions and topology are documented in the installation guide.

## Prepare offline media

Follow [AIRGAP](AIRGAP.md) for licensed IBM media, approved OS packages, Python wheels and checksums. Transfer verified artifacts to the controller and required local mirrors. Keep secrets, inventories and CA private keys outside Git.

```bash
umask 077
read -r -p 'New absolute private environment directory: ' ENV_DIR
[[ "$ENV_DIR" == /* && ! -e "$ENV_DIR" ]] || { echo 'STOP: invalid directory'; exit 1; }
install -d -m 0700 "$ENV_DIR"
export ENV_DIR INV="$ENV_DIR/inventory" CFG="$ENV_DIR/deployment.yml"
cp -a inventories/example "$INV"
install -m 0600 deployment.example.yml "$CFG"
install -m 0600 security.example.yml "$ENV_DIR/security-inputs.yml"
${EDITOR:-vi} "$INV/hosts.yml"
${EDITOR:-vi} "$INV/group_vars/all/site.yml"
${EDITOR:-vi} "$ENV_DIR/security-inputs.yml"
${EDITOR:-vi} "$CFG"
```

Enter actual DNS, addresses, ports, installation paths, package checksums and private state paths. YAML does not expand shell variables. Follow INSTALLATION for PKI and Vault initialization; use the existing CA procedure for an existing cluster.

```bash
source .venv/bin/activate
python bin/check_contract.py "$INV"
python bin/security_plan.py "$INV" "$ENV_DIR/security-inputs.yml"
python bin/init-vault.py "$INV" "$ENV_DIR/security-inputs.yml" "$ENV_DIR/mqweb.vault.yml"
ansible-vault view "$ENV_DIR/mqweb.vault.yml" >/dev/null
bin/run validate "$INV"
bin/run audit "$INV" --ask-pass --ask-become-pass
```

Review the audit and required approval flags in INSTALLATION. Deployment changes real hosts. Only proceed on a clean, approved site.

```bash
bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run security "$INV" "$CFG" --ask-pass --ask-become-pass
```

## Add new QMs to a managed cluster

Follow [BULK-MANAGED-LIFECYCLE](BULK-MANAGED-LIFECYCLE.md). The original inventory must describe all current QMs. Prepare private bulk and lifecycle policy files.

```bash
umask 077
read -r -p 'Authoritative inventory directory: ' INV_BASE
read -r -p 'Private working parent directory: ' PRIVATE_ROOT
export INV_BASE PRIVATE_ROOT
export BULK="$(mktemp "$PRIVATE_ROOT/bulk-XXXXXXXX.yml")"
export POLICY="$(mktemp "$PRIVATE_ROOT/lifecycle-XXXXXXXX.yml")"
cp bulk-qm.example.yml "$BULK"
cp bulk-managed-lifecycle.example.yml "$POLICY"
chmod 600 "$BULK" "$POLICY"
${EDITOR:-vi} "$BULK"
${EDITOR:-vi} "$POLICY"
```

Set separate canonical private state and work directories, all existing and new ports, approved CA pins, capacity, per-QM App request files, monitoring config, Web channels, Vault and federation inputs. For OS-password App, prepare restricted OS accounts and use os_password in each request. For mTLS App, supply approved client CSRs. Web uses its independent mTLS channel in either case. Review every approval flag before setting it true.

```bash
bash bin/bulk-qm.sh plan "$INV_BASE" "$BULK"
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$POLICY" --plan
```

After review and approval, run in a maintenance window. TLS refresh can interrupt clients.

```bash
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$POLICY" \
  --ask-pass --ask-become-pass
```

Read the generated final inventory and promote it through change control after acceptance.

```bash
export STATE="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["BULK"]))["state_dir"])')"
export CURRENT="$STATE/final-inventory"
ansible-inventory -i "$CURRENT/hosts.yml" --graph
```

## Acceptance and recovery

Check Web queues, current Active metrics, Prometheus targets, federation and Grafana for old and new QMs. Browser registration alone does not prove connectivity. Run failover only with approval using [FAILOVER](FAILOVER.md). Preserve journals and private state on failure. See [RECOVERY](RECOVERY.md) and [EXISTING-QM-WEB](EXISTING-QM-WEB.md). Registration rollback does not undo TLS or OAM changes.
