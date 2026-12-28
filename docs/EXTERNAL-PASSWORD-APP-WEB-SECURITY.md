# Existing password application, Web mTLS and monitoring

## Scope

This workflow adopts one existing healthy three-node Native HA queue manager.
It preserves the existing application channel, OS password, authorization and
application CMS identity. It provisions a separate node-local Web client key,
signs its CSR with the existing remote-admin CA, imports the public certificates,
configures the dedicated Web channel and OAM, and registers the remote QM on
all three Web backends. It then applies and verifies inventory-driven MQ
monitoring. No CA is generated and no application password is reset.

This is a constrained adoption path. It requires the canonical application CMS
at qmgrs/<QM>/ssl/application/keystore, the existing site-ca, client-ca and
qm-application entries, IDPWOS, CHLAUTH enabled, the supported password
USERMAP and default-deny policy, and one non-system application channel. The
three Web OS identities must already exist with isolated primary groups.
The Web parent directory must already exist. Existing or partial target Web
stores are never overwritten. Unsupported layouts need a reviewed adapter.
A different authentication method or an existing Web enrollment must be
handled through its corresponding workflow. TLS refresh may interrupt clients.

## Prepare the controller

Use the complete inventory, including all three MQ nodes and their entire QM
registry. Run on the Ansible controller with the project virtualenv and
approved offline dependencies. SSH host keys must already be trusted. No
Internet access is required by the workflow.

```bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
umask 077
read -r -p 'Inventory directory: ' INV
read -r -p 'Private working directory outside Git: ' PRIVATE
test -d "$PRIVATE" && test "$(stat -c %a "$PRIVATE")" = 700 || exit 1
ansible-inventory -i "$INV/hosts.yml" --graph
```

Keep the original inventory and all private files outside Git. The site file
must contain the complete mq_queue_managers list and the approved
remote_admin_identities mapping, or the existing explicit legacy identity
contract. Use stable, unique listener and replication ports. Review the
inventory for SSH user and OS identity collisions.

## Existing CA and public server pins

Obtain the approved CA SHA-256 fingerprints from the original deployment
records. Do not derive trust solely from a discovered file. The discovery tool
locates matching existing certificates and private keys without generating
a CA. See [existing CA reuse](EXISTING-CA-REUSE.md).

```bash
read -r -p 'Authorized PKI search directory: ' PKI_ROOT
read -r -p 'Approved CA pins JSON: ' PINS
export CA_CONFIG="$PRIVATE/existing-ca.yml"
python bin/discover-existing-ca.py --search-dir "$PKI_ROOT" \
  --approved-pins "$PINS" --output "$CA_CONFIG"
python bin/check-existing-ca.py --config "$CA_CONFIG"
```

For each node, obtain the public qm-application certificate from the existing
application CMS using the site's approved read-only export procedure. Verify
its chain against the approved application-server CA and record its SHA-256
DER fingerprint. Do not export private keys or stash files. For a public PEM:

```bash
read -r -p 'Approved public server certificate PEM: ' SERVER_PEM
read -r -p 'Approved application-server CA certificate: ' SERVER_CA
openssl verify -CAfile "$SERVER_CA" "$SERVER_PEM"
openssl x509 -in "$SERVER_PEM" -noout -fingerprint -sha256 -subject -dates
```

Use the lowercase 64-character hex digest without colons in the request.
Server certificates must match the approved node identities and DNS policy.
Obtain the installed MQ CCDT JSON schema through the approved offline transfer
process. Use the same MQ release on all nodes. The schema must have only local
references. Obtain the existing encrypted Web Vault containing
mqweb_keystore_passwords keyed by inventory node name. Never display its values.

## Prepare private requests

```bash
install -m 0600 existing-qm-web-pki.example.yml "$PRIVATE/web-draft.yml"
install -m 0600 existing-qm-app-contract.example.yml "$PRIVATE/app-contract.yml"
```

Edit both files locally. Set the QM name, a new private state directory, CA
config, schema and Vault paths, exact channel and user names observed on the
existing QM, distinct Web channel, the remote CA CN and approved CA pins.
Set node_server_sha256 and client_endpoints to the exact inventory node names.
DNS endpoints must match inventory values when already specified. The App
contract describes the existing App. Keep node_client_sha256 empty because
the workflow generates new Web keys on each node. Set the three authorization
booleans to true only after change approval. Create the new state directory
with mode 0700 before planning. Do not reuse another QM's state directory.

```bash
read -r -p 'New private state directory (absolute): ' WEB_STATE
mkdir -m 0700 "$WEB_STATE"
export WEB="$PRIVATE/web-draft.yml" APP_CONTRACT="$PRIVATE/app-contract.yml"
```

Set state_dir in the draft to WEB_STATE. The template defaults to false for
all approvals. Review the certificate lifetime with your PKI policy.

## Monitoring preparation

Copy monitoring.example.yml outside Git and set the approved offline bundle,
stable explicit monitoring_ports for every inventory QM, cluster name,
network bindings and scraper allowlists. Review existing monitoring services
and OAM permissions. The bundle must be built and verified on an approved
matching build host and transferred offline. See [Monitoring](MONITORING.md)
and [Air-gap preparation](AIRGAP.md). Do not reuse an unrelated bundle.

```bash
install -m 0600 monitoring.example.yml "$PRIVATE/monitoring.yml"
export MON="$PRIVATE/monitoring.yml"
# Edit MON before deployment.
```

Node Exporter, central Prometheus, federation and Grafana have independent
installation and provisioning contracts. Follow MONITORING.md and the
existing prometheus and Grafana runbooks for those components. Do not
implicitly replace an existing central monitoring system.

## Validate and deploy

Local plan validation does not contact MQ. It checks CA separation and pins,
inventory, identity contract, CCDT schema and encrypted Vault format.

```bash
read -r -p 'Approved certificate lifetime in days: ' DAYS
bash bin/bootstrap-existing-web.sh "$INV" "$WEB" "$APP_CONTRACT" "$DAYS"
python -m unittest discover -s tests -p 'test_external_web_bootstrap.py' -v
ansible-playbook -i "$INV/hosts.yml" existing-qm-web-pki.yml --syntax-check
ansible-playbook -i "$INV/hosts.yml" monitoring.yml -e "@$MON" --syntax-check
```

After review and approval of the change window, run:

```bash
bash bin/complete-existing-qm.sh "$INV" "$WEB" "$APP_CONTRACT" "$DAYS" "$MON" \
  --authorize-pki --authorize-tls-refresh --authorize-monitoring \
  --ask-pass --ask-become-pass
```

The wrapper prompts for the Web Vault passphrase when needed. SSH and become
passwords may differ. Omit SSH password flags when approved keys and sudo
are configured. The workflow does not request application passwords.

The PKI phase creates independent keys on the MQ nodes, fetches only CSRs,
signs them on the controller and verifies the public bundle before import.
The security phase checks the existing CMS and App policy before changing
Web trust, channel and OAM. It refreshes MQ TLS and registers CCDT on the
three backends. Monitoring configures all inventory QMs, not only the selected
one. The monitoring playbook can change OAM and online monitoring settings.
Keep the controller operation lock and use one controller per cluster.

## Verification

```bash
bash bin/bootstrap-existing-web.sh "$INV" "$WEB" "$APP_CONTRACT" "$DAYS" \
  --authorize-pki --authorize-tls-refresh --ask-pass --ask-become-pass
ansible-playbook -i "$INV/hosts.yml" monitoring/verify.yml -e "@$MON" \
  --ask-pass --ask-become-pass
```

A completed bootstrap verifies security and registration on repetition. Check
the Web Console via NGINX, open the selected QM and inspect queues, and check
existing QMs remain available. Confirm the central Prometheus targets and
Grafana panels for the selected QM. Test Active switching only in an approved
window using [failover](FAILOVER.md); repeat Web and metrics checks afterward.
No application message test is required.

## Failure and rollback

Preserve the private state and journals. A partial bootstrap stops on retry.
Do not delete markers, overwrite JKS files, or generate a replacement CA.
Inspect the completed phases and follow [recovery](RECOVERY.md) with the site
owner. Registration rollback removes only a registration owned by the
operation. It does not undo CMS, OAM or TLS changes. Review those changes
separately before any rollback. Do not remove shared trust anchors or stop
other QMs. Monitoring rollback must preserve existing service ownership and
other QM exporters.

## Qualification

Local tests cover signing, wrong identities, repeat signing and shell syntax.
Live MQ, Web browser, failover, central scrape and production recovery require
site acceptance. Checksums and pins do not replace approved CA provenance.

## Site-driven existing QM workflow

Use [Existing QM Web and Monitoring Runbook](EXISTING-QM-WEB-MONITORING-RUNBOOK.md) for the complete site-driven procedure. It preserves supported password or mTLS Application configurations. The workflow requires an existing compatible CMS, CA and healthy Native HA; review the runbook before changes.
