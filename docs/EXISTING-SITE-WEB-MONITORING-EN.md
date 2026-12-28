# Existing queue managers with working applications

## Scope and prerequisites

Preserve the existing Application channels, passwords, OAM, CONNAUTH, SSLKEYR and replication configuration. Web needs a separate mTLS channel, trusted remote-admin CA, per-backend identities and CCDT. Monitoring needs healthy Native HA, approved ports, offline artifacts and the current complete inventory.

This runbook covers the three-node Native HA contract. A registered Web definition is not evidence of a successful browser connection. External QMs without a compatible Web security bridge are not supported for automatic enrollment yet. Do not fabricate a managed state or run the new-QM creation workflow against an existing QM.

## Locate and validate existing CA material

Run on the controller from the repository root. Search only authorized private PKI directories. Obtain approved SHA256 pins independently from the PKI owner. The JSON must map replication, application_server, application_client and remote_admin to lowercase DER certificate SHA256 values. Role separation is enforced. A single CA for all roles requires a separate security design review.

```bash
source .venv/bin/activate
umask 077
read -r -p 'Absolute authorized PKI directory: ' PKI_ROOT
read -r -p 'Approved pins JSON path: ' APPROVED_PINS
read -r -p 'Existing private output directory: ' PRIVATE_ROOT
export CA_CONFIG="$PRIVATE_ROOT/existing-ca.yml"
python bin/discover-existing-ca.py --search-dir "$PKI_ROOT" \
  --approved-pins "$APPROVED_PINS" --output "$CA_CONFIG"
python bin/check-existing-ca.py --config "$CA_CONFIG"
```

Repeat --search-dir for additional authorized directories. The tool rejects ambiguous matches, symlinks and unsafe private keys and never overwrites the output. If keys are encrypted or held in an HSM, use the approved signing process. Never commit keys or print them.

## Audit

Use the complete current inventory. Follow [EXISTING-QM-OBSERVATION](EXISTING-QM-OBSERVATION.md) to supply expected channel names and monitoring units.

```bash
read -r -p 'Absolute inventory directory: ' INV
export AUDIT_DIR="$(mktemp -d "$PRIVATE_ROOT/audit-XXXXXXXX")"
ansible-inventory -i "$INV/hosts.yml" --graph
ansible-playbook -i "$INV/hosts.yml" inspect-existing-qms.yml \
  -e "mq_audit_report_path=$AUDIT_DIR/report.json" --ask-pass --ask-become-pass
read -r -p 'Selected QM: ' QM
python bin/classify-qm-workflow.py --report "$AUDIT_DIR/report.json" --qm "$QM"
```

Confirm the report includes all peers, one Active, synchronized replicas and the expected application policy. Audit observations do not establish successful client authentication.

## Web paths

For a QM created by this project with original state and a verified application checkpoint, follow [EXISTING-QM-WEB](EXISTING-QM-WEB.md) and bin/enroll-managed-existing-web.sh. Supply the original per-QM inventory, add request, approved App request, CA config, encrypted Vault, private work directory, dedicated channel and certificate lifetime. Review the script arguments before authorizing TLS refresh. Refresh can interrupt live clients.

For an external QM with a compatible bridge already provisioned, copy existing-qm-web.example.yml to a private file, populate the required pins and paths and follow [EXISTING-QM-WEB](EXISTING-QM-WEB.md). Only after explicit registration approval run

```bash
read -r -p 'Private approved Web request: ' WEB_REQUEST
bash bin/existing-qm-web.sh plan "$INV" "$WEB_REQUEST"
bash bin/existing-qm-web.sh apply "$INV" "$WEB_REQUEST" --ask-pass --ask-become-pass
bash bin/existing-qm-web.sh verify "$INV" "$WEB_REQUEST" --ask-pass --ask-become-pass
```

The registration-only path does not create a missing bridge or modify App. For a supported external password App with no Web bridge, follow [the constrained PKI bootstrap and monitoring workflow](EXTERNAL-PASSWORD-APP-WEB-SECURITY.md). Do not replace a shared CMS or change global authentication to force a pass.

## Monitoring

Prepare a private monitoring configuration based on monitoring.example.yml and [MONITORING](MONITORING.md). Set explicit monitoring_ports for all inventory QMs, bundle directory, cluster label, allowed network and discovery port. Review legacy service ownership and port conflicts. Do not enable legacy migration without approval.

```bash
read -r -p 'Private reviewed monitoring config: ' MON
ansible-inventory -i "$INV/hosts.yml" --graph
ansible-playbook -i "$INV/hosts.yml" monitoring.yml -e "@$MON" --syntax-check
bash monitoring/validate.sh
```

After reviewing the full plan and obtaining the change window, run the following. This may change MQ monitoring authorities and services on all inventory QMs.

```bash
ansible-playbook -i "$INV/hosts.yml" monitoring.yml -e "@$MON" --ask-pass --ask-become-pass
ansible-playbook -i "$INV/hosts.yml" monitoring/verify.yml -e "@$MON" --ask-pass --ask-become-pass
```

 Monitoring can modify OAM and online monitoring settings on each Active. Check Prometheus targets, roster/federation and Grafana data using the existing datasource. Follow MONITORING for the offline Prometheus/Grafana deployment commands.

## Acceptance and recovery

Check each Web backend through NGINX, open the QM queues and verify existing QMs remain visible. Verify discovery and metrics for the current Active. In an approved maintenance window use [FAILOVER](FAILOVER.md) for one selected QM, then repeat Web and monitoring checks. No application message test is required by this runbook.

Preserve journals and private state on failure. Registration rollback removes only an operation-owned definition and does not undo TLS, OAM or certificates. Review [RECOVERY](RECOVERY.md) and EXISTING-QM-WEB before retrying partial changes. Never delete the QM or shared Web registry to retry.

## Risks

Check DNS/SAN, certificate expiry and trust, installation paths, MQ version, socket ownership, quorum and disk capacity, OS identity/group collisions, TLS refresh impact, existing monitoring services, firewall and proxy rules. Keep all secrets outside Git and all inputs private.

## External password-App Web security

See [constrained external Web enrollment](EXTERNAL-PASSWORD-APP-WEB-SECURITY.md). The bootstrap creates node-local JKS using the existing CA. Isolated OS identities must already exist. Review compatibility and live-qualify before production.


## Site-driven existing QM workflow

Use [Existing QM Web and Monitoring Runbook](EXISTING-QM-WEB-MONITORING-RUNBOOK.md) for the complete site-driven procedure. It preserves supported password or mTLS Application configurations. The workflow requires an existing compatible CMS, CA and healthy Native HA; review the runbook before changes.
