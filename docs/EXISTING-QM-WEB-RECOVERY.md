# Enroll Web for an existing Native HA queue manager

This runbook uses FRA_FDCS as an example target. Set QM to the actual inventory
name in any environment. Preserve the working Application and other QMs.
The supported path requires three healthy Native HA nodes, the canonical
application CMS (ssl/application/keystore), the project's Application channel
and mapping policy, an existing Web security installation, and no existing
Web registration or partial Web stores for the target. It uses existing CA
material. It will stop on unsupported layouts. It does not automatically
convert an older ssl/key CMS or adopt an arbitrary MQ installation.

## Prerequisites

Use the controller's prepared Python virtual environment and offline dependencies.
The inventory must contain the three MQ nodes, their actual MQ install/data
paths, installation name, client DNS names and all QMs. Verify SSH host keys,
MQ version, DNS resolution from each Web node to each listener, firewall rules,
time synchronization, CA validity, and existing Web service health. Use the
installed release's approved local CCDT JSON schema. Do not download packages
on isolated nodes. The controller must have access to the existing CA signing
key and its CA config. Keep all private files outside Git. The encrypted Web
Vault must contain mqweb_keystore_passwords keyed by inventory host alias.

```bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
git switch main
git pull --ff-only
umask 077
read -r -p 'Inventory directory: ' INV
read -r -p 'Existing CA config YAML: ' CA_CONFIG
read -r -p 'Local CCDT schema: ' SCHEMA
read -r -p 'Encrypted Web Vault: ' WEB_VAULT
read -r -p 'Target QM: ' QM
export INV CA_CONFIG SCHEMA WEB_VAULT QM
test -f "$INV/hosts.yml" && test -f "$CA_CONFIG" &&
  test -f "$SCHEMA" && test -f "$WEB_VAULT" || exit 1
export PRIVATE_PARENT="$(mktemp -d "$HOME/qm-web-XXXXXXXX")"
ansible-inventory -i "$INV/hosts.yml" --graph
python bin/check-existing-ca.py --config "$CA_CONFIG"
```

See [existing CA reuse](EXISTING-CA-REUSE.md) for discovery and pin validation.
Do not print private keys or Vault contents. Use approved site identities in
remote_admin_identities in site.yml. Existing Web accounts must be isolated,
locked system accounts as required by the project.

## Inspect before defining policy

```bash
export AUDIT="$(mktemp -d "$PRIVATE_PARENT/audit-XXXXXXXX")"
ansible-playbook -i "$INV/hosts.yml" inspect-existing-qms.yml \
  -e "mq_audit_report_path=$AUDIT/report.json" --ask-pass --ask-become-pass
python bin/classify-qm-workflow.py --report "$AUDIT/report.json" --qm "$QM"
```

Inspect the private report for the target's active_observation channels,
rules, qmgr SSLKEYR/CERTLABL and auth. Verify the current mapped identities
against site records. A healthy HA result alone does not prove Web connectivity.

## Define the target policy

```bash
install -m 0600 existing-qm-site-policy.example.yml "$PRIVATE_PARENT/policy.yml"
export POLICY="$PRIVATE_PARENT/policy.yml"
```

Edit POLICY outside Git. Replace REPLACE_QM with the target name, and set
application.authentication to os_password or mtls, application.channel to the
observed existing channel, application.users to its existing mapped users,
and web_channel to an unused dedicated SVRCONN name. Set client_endpoints
to the three inventory aliases and certificate DNS names, or remove that
field when mq_client_connection_host is set per host. These are observations
and approved inputs, not new Application configuration. Check that the Web
channel name does not overlap an existing channel. Do not put passwords here.

## Audit and prepare

```bash
bash bin/prepare-existing-qm-web.sh "$INV" "$QM" "$POLICY" \
  "$CA_CONFIG" "$SCHEMA" "$WEB_VAULT" "$PRIVATE_PARENT" \
  --ask-pass --ask-become-pass
```

This reads MQ state and temporarily extracts only the public application
certificate on each node. It writes a private report, public certificates and
a draft request to the printed review directory. Enter that directory below.
If preparation stops, retain the report. Check the HA roles, registration
and actual CMS and channel layout. Do not override a failed check or run
enrollment on a different CMS. A pre-existing or partial registration requires
a separate review. If the CMS is not canonical, provide sanitized channel,
SSLKEYR, CERTLABL, CHLAUTH and HA observations for an adapter review.

```bash
read -r -p 'Printed private review directory: ' WORK
export WORK
export WEB="$WORK/requests/$QM/web-draft.yml"
export APP_CONTRACT="$WORK/requests/$QM/app-contract.yml"
test -f "$WEB" && test -f "$APP_CONTRACT" || exit 1
read -r -p 'Approved certificate lifetime in days: ' DAYS
export DAYS
```

Review the draft, public CA
pins, DNS, identities, existing Application contract and intended changes.
After site approval edit the draft's authorize_registration,
web.authorize_web and web.authorize_security_refresh values to true.
No Application password is reset. Back up existing MQ/Web configuration and
arrange a maintenance window. After setting the three approval flags, validate the local plan with

```bash
bash bin/bootstrap-existing-web.sh "$INV" "$WEB" "$APP_CONTRACT" "$DAYS"
```

TLS refresh can briefly interrupt connections
and the public remote CA is added to the shared application CMS.

## Enroll Web

```bash
bash bin/bootstrap-existing-web.sh "$INV" "$WEB" "$APP_CONTRACT" "$DAYS" \
  --authorize-pki --authorize-tls-refresh --ask-pass --ask-become-pass
```

If isolated Web OS accounts are missing, review the identity plan and add
--authorize-identities immediately after --authorize-tls-refresh only when
account creation is approved. Existing conflicting accounts are rejected.
The workflow generates node-local Web keys, signs CSRs using the existing CA,
imports public trust, configures the dedicated Web channel and OAM, then
registers CCDT. It leaves Application channel, passwords and certificates in
place. Do not use this command for a QM already enrolled.

## Verify

```bash
bash bin/bootstrap-existing-web.sh "$INV" "$WEB" "$APP_CONTRACT" "$DAYS" \
  --authorize-pki --authorize-tls-refresh --ask-pass --ask-become-pass
```

On successful completion the repeated invocation verifies the saved plan and
configuration. Open MQ Console through the site's normal NGINX URL, confirm
the target is Running and inspect queues. Confirm other QMs and existing
Application remain healthy. A controlled Active switch requires a separately
approved maintenance window. Repeat Web and monitoring checks on the new
Active. For monitoring follow [monitoring](MONITORING.md) with the site's
reviewed port map; verify real Prometheus scrapes and Grafana panels.

## Interrupted operations and rollback

Keep the private state and journals. An interrupted run stops on existing
state. Do not delete journals or blindly retry writes. Inspect the failing
stage and follow [recovery](RECOVERY.md). Web registration rollback alone does
not undo CMS, OAM or TLS changes. Review ownership before removing dedicated
Web objects or trust. Never remove shared CA entries or change Application
credentials. Restore from approved backups if required.
