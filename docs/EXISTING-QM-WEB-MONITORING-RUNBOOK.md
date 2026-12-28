# Existing QM: preserve Application, enroll Web and monitoring

## Scope and safety

Use this runbook for an existing healthy three-node Native HA QM whose
Application already works and whose Web registration is absent. The Application
may use OS password authentication or mTLS. The contract is read-only.
The supported layout is the project's canonical application CMS
(qmgrs/<QM>/ssl/application/keystore, labels site-ca, client-ca and
qm-application), a single non-system application channel, IDPWOS, enabled
CHLAUTH and the project's exact mapping/default-deny policy. The security
preflight rejects unexpected channels, trust, identities or authority.
A different CMS, multiple application channels, existing Web registration,
partial enrollment or another authentication policy requires a reviewed
adapter. Do not force adoption by weakening security checks.

The Web operation adds a public CA to the existing CMS, a dedicated Web
channel and OAM grants, refreshes TLS, and registers CCDT on three Web backends.
It does not reset Application passwords, replace its certificate or alter its
channel. TLS refresh can briefly affect existing connections. Monitoring
changes its own grants and MQ monitoring settings for ALL inventory QMs.
Obtain a maintenance window and review these effects first. No CA is created.
Keep private state, Vault, keys, reports and credentials outside Git.

## 1. Controller and inventory

Use the project virtualenv, trusted SSH host keys, approved offline packages
and an inventory containing all three MQ nodes and all QMs. See
[AIRGAP](AIRGAP.md) and [MONITORING](MONITORING.md) for bundle preparation.
Use absolute canonical paths. The inventory must have hosts.yml and
group_vars/all/site.yml. Set mq_client_connection_host on each MQ host to its
certificate DNS name. Set remote_admin_identities in site.yml to a unique,
dedicated OS user per inventory node, for example

```yaml
remote_admin_identities:
  node1: webuser1
  node2: webuser2
  node3: webuser3
```

Replace the example names with actual inventory aliases and approved identities.
Existing users must be locked, noninteractive system accounts with isolated
primary groups. The optional identity phase creates only absent accounts;
it rejects conflicting existing accounts. Legacy identity resolution is
available only by explicit opt-in during request generation. Confirm the
resolved mapping before using it. The installed MQ Web backend and its
fourvm-security root must already exist on each node.

```bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
umask 077
read -r -p 'Inventory directory: ' INV
read -r -p 'Existing CA config YAML: ' CA_CONFIG
read -r -p 'Encrypted Web Vault: ' WEB_VAULT
read -r -p 'Approved installed MQ CCDT schema on controller: ' SCHEMA
read -r -p 'Target QM name: ' QM
export INV CA_CONFIG WEB_VAULT SCHEMA QM
test -f "$INV/hosts.yml" && test -f "$CA_CONFIG" &&
  test -f "$WEB_VAULT" && test -f "$SCHEMA" || exit 1
export WORK="$(mktemp -d "$HOME/qm-web-review-XXXXXXXX")"
mkdir -m 0700 "$WORK/public" "$WORK/requests"
ansible-inventory -i "$INV/hosts.yml" --graph
python bin/check-existing-ca.py --config "$CA_CONFIG"
```

Use existing CA records and independently approved pins. See
[existing CA reuse](EXISTING-CA-REUSE.md) for discovery if the config is
missing. The remote-admin private key must be available to the authorized
controller signer. Never print or copy private keys to MQ nodes. The Vault
must contain mqweb_keystore_passwords for the three inventory aliases.
The schema must be from the installed MQ release and have no external refs.

## 2. Read-only audit and public certificate collection

```bash
ansible-playbook -i "$INV/hosts.yml" inspect-existing-qms.yml \
  -e "mq_audit_report_path=$WORK/report.json" --ask-pass --ask-become-pass

ansible-playbook -i "$INV/hosts.yml" export-existing-qm-public-certs.yml \
  -e "export_qm=$QM" -e "export_dir=$WORK/public" \
  --ask-pass --ask-become-pass
```

The export play extracts only the public qm-application certificate from the
canonical CMS into a temporary node directory, fetches it and removes the
temporary files. It does not export keys or change MQ configuration. The
controller checks its chain against the existing application-server CA.
Review node certificate identities and DNS against the site PKI records.
The report must show healthy HA and missing Web registrations for the target.
The initial audit without channel expectations can report
provide_expected_channel_names. Inspect the observed channels and rules using

```bash
python - <<'PY'
import json, os
from pathlib import Path
q = json.loads((Path(os.environ['WORK']) / 'report.json').read_text())['queue_managers'][os.environ['QM']]
print('HA:', q['ha'], 'Web:', q['web_registration'])
o = q.get('active_observation') or {}
for c in o.get('channels') or []:
    if c.get('CHLTYPE') == 'SVRCONN' and not (c.get('CHANNEL') or '').startswith('SYSTEM.'):
        print('Channel:', c.get('CHANNEL'), 'Client TLS:', c.get('SSLCAUTH'))
for r in o.get('rules') or []:
    if r.get('TYPE') in ('USERMAP', 'SSLPEERMAP'):
        print('Mapping:', r.get('CHLAUTH'), r.get('TYPE'), r.get('CLNTUSER'),
              r.get('SSLPEER'), r.get('MCAUSER'))
PY
```

## 3. Site policy and request generation

```bash
install -m 0600 existing-qm-site-policy.example.yml "$WORK/site-policy.yml"
```

Edit the private policy using the observed channel and identities. Set
queue_managers to the target QM name, authentication to os_password or mtls,
and the existing application channel and users. Select a distinct unused
Web channel. Remove client_endpoints to use the inventory host values, or
supply all three approved DNS names explicitly. No password belongs here.
The generator checks the audited mapping and refuses existing Web
registrations. It calculates CA and public certificate pins automatically.

```bash
python bin/prepare-existing-qm-web.py --inventory "$INV" --qm "$QM" \
  --policy "$WORK/site-policy.yml" --report "$WORK/report.json" \
  --ca-config "$CA_CONFIG" --schema "$SCHEMA" --vault "$WEB_VAULT" \
  --public-certs "$WORK/public" --output "$WORK/requests"
export WEB="$WORK/requests/$QM/web-draft.yml"
export APP_CONTRACT="$WORK/requests/$QM/app-contract.yml"
```

For a site with legacy identity mapping, first verify the actual users on
all nodes and add an explicit remote_admin_identities map to the inventory.
Only if the project's legacy mapping is confirmed may the generator be run
with --allow-legacy-identities. Requests are exclusive and never overwritten.
The generator writes approvals as false. Review the generated files and
change authorize_registration, web.authorize_web and
web.authorize_security_refresh to true after approval to validate the plan.
These flags do not execute changes.

```bash
read -r -p 'Approved certificate lifetime (31-3650 days): ' DAYS
bash bin/bootstrap-existing-web.sh "$INV" "$WEB" "$APP_CONTRACT" "$DAYS"
```

The command without authorization flags is a local plan check only.

## 4. Monitoring input

```bash
install -m 0600 monitoring.example.yml "$WORK/monitoring.yml"
export MON="$WORK/monitoring.yml"
```

Edit MON with the approved offline monitoring bundle directory, cluster
label, bind addresses, scraper CIDRs and explicit unique monitoring_ports
for every inventory QM. Reuse existing ports; never renumber implicitly.
Review existing systemd ownership and port conflicts. Use an approved
Prometheus network allowlist before enabling remote HTTP. The wrapper
validates the port map and rejects unexpected variables.

```bash
ansible-playbook -i "$INV/hosts.yml" existing-qm-web-pki.yml --syntax-check
ansible-playbook -i "$INV/hosts.yml" existing-qm-web-identities.yml --syntax-check
ansible-playbook -i "$INV/hosts.yml" monitoring.yml -e "@$MON" --syntax-check
```

## 5. Approved deployment

The following command changes the target QM's Web security and monitoring
for all inventory QMs. Use --authorize-identities only when authorized to
create missing dedicated OS accounts. Omit that flag if all accounts already
exist and are verified. SSH and sudo prompts are separate from the Web Vault
passphrase. Omit SSH password flags when using approved key-based access.

```bash
bash bin/complete-existing-qm.sh "$INV" "$WEB" "$APP_CONTRACT" "$DAYS" "$MON" \
  --authorize-pki --authorize-tls-refresh --authorize-monitoring \
  --authorize-identities --ask-pass --ask-become-pass
```

The bootstrap creates node-local keys, signs CSRs with the existing CA,
validates the signed bundle, imports Web certificates, configures Web
security and registers CCDT. It never exports node private keys. The
monitoring play configures exporters and discovery. The original
Application settings are checked before the Web trust/channel changes.

## 6. Verify and operate

```bash
bash bin/bootstrap-existing-web.sh "$INV" "$WEB" "$APP_CONTRACT" "$DAYS" \
  --authorize-pki --authorize-tls-refresh --ask-pass --ask-become-pass
ansible-playbook -i "$INV/hosts.yml" monitoring/verify.yml -e "@$MON" \
  --ask-pass --ask-become-pass
```

After completion the bootstrap performs read-only verification. Open the
Web Console through NGINX, inspect the target queues, and confirm existing
QMs remain visible. Check Prometheus target discovery and Grafana panels.
Central Prometheus/federation/Grafana provisioning is a separate approved
operation. Follow [MONITORING](MONITORING.md) and
[federation](../federation/README.md) for existing managed installations.
A running timer alone does not prove successful scraping. Test a controlled
Active switch only in an approved window using [FAILOVER](FAILOVER.md),
then repeat Web and monitoring checks.

## Recovery and additional QMs

Keep the private state directory and journals. Interrupted bootstrap refuses
replay. Inspect which steps completed before following [RECOVERY](RECOVERY.md).
Do not delete journals, overwrite JKS, remove shared CA entries or rotate
Application credentials. Registration rollback alone does not revert CMS,
OAM or TLS. Review each change with the site owner. Monitoring rollback
must preserve other QM exporters. For another QM add its policy and use a
new report, public export directory and private request state. The same
scripts obtain names from inventory and the site policy.

Local tests and syntax checks do not establish live Web authentication or
failover acceptance. Qualify on a staging cluster before production.
