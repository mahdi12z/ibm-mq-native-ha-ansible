# Existing Native HA queue managers: Web enrollment

This workflow is deliberately additive and offline. It does not create a
queue manager, CA, replication key, application queue, application user or
password. It does not change NGINX, firewall, exporters, federation, Grafana,
or restart mqweb. The selected QM is accessed through an independent
certificate-only Web SVRCONN and a three-endpoint CCDT. Each mqweb node uses
its own private key. Existing registered QMs are not rewritten.

## Scope and supported profiles

| Observed state | Procedure |
|---|---|
| Existing managed QM, application already provisioned by this repository | Managed automation below; verifies App before issuing per-node Web leaf certificates from original CA. |
| Existing managed QM, no application listener/security | Provision application separately using the original immutable bulk state, with explicit password or mTLS choice. Then use managed automation. |
| Existing external QM with compatible application/CMS and dedicated secure Web bridge/JKS already provisioned | Registration-only playbook, using explicit approved certificate pins and CCDT schema. No fabricated Add-QM checkpoint. |
| External QM with unknown keystore labels, custom paths, other trust anchors, incompatible CONNAUTH, LDAP, conflicting channel rules, or no Web security material | Stop after audit. A reviewed migration to the supported security contract is required; do not replace the application's TLS configuration. |

Both repository application modes (OS password over TLS, and mTLS) remain
unchanged. Existing application TLS must not be downgraded. Even for password
mode, Web is mTLS. Reuse the **original distinct CA for each trust domain**,
not one root for all purposes. New Web private keys are generated locally,
and only public CSRs go to the controller for signing. No new CA is generated.
Private CA keys remain on the controller. The managed path adds the pinned
remote-admin CA to the supported application CMS and provisions a separate
bridge channel/OAM; it does not rewrite the existing application channel.
TLS refresh can interrupt connections for the selected QM. Schedule an approved
maintenance window; do not run the managed path on a live application without
that approval. If a preflight rejects existing policy, stop.

## Inputs and offline prerequisites

Use the current complete inventory directory with hosts.yml and
group_vars/all/site.yml. Keep all runtime configuration, original bulk state,
Vault, CSR bundles, and approved CA configuration outside Git with mode 0600
(files) and 0700 (directories). Use the already installed IBM MQ and its
runmqakm/runmqktool, openssl, Python, systemd and the existing controller virtual
environment (Ansible, PyYAML, cryptography, jsonschema). No downloads are
performed. Use approved locally staged packages if a dependency is missing.
Read [the existing CA reuse guide](EXISTING-CA-REUSE.md) and
[OS password guide](OS-APPLICATION-PASSWORDS.md). Use a single authorized
controller/change window; the shared cluster lock is local, not distributed.
Do not export private keys or Vault passwords into command lines/logs.

## Preflight

~~~bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
umask 077
git pull --ff-only
python -m unittest discover -s tests -p 'test_existing_web*.py' -v
ansible-playbook -i "$INV_TEST/hosts.yml" existing-qm-web.yml --syntax-check
python bin/check-existing-ca.py --config "$CA_CONFIG"
export AUDIT_DIR="$(mktemp -d "$ENV_DIR/web-audit-XXXXXXXX")"
ansible-playbook -i "$INV_TEST/hosts.yml" inspect-existing-qms.yml \
  -e "mq_audit_report_path=$AUDIT_DIR/report.json" --ask-pass --ask-become-pass
~~~

All inventory QMs must have one Active, two synchronized replicas, and
the expected monitoring services. The registration playbook independently
rechecks live membership, DNS ownership, leaf pins, JKS, CMS, exact TLS
channel, OAM, existing registration, and reachability of the current Active.
An audit result or a TCP connection is not proof of authenticated Web access.

## Managed QM, application not yet provisioned

Only for a previously completed isolated bulk creation with no application
state. Locate the original immutable batch for the selected QM (do not use
the newest inventory as an old creation snapshot). For example, on a controller
with ENV_DIR, gather the inputs without logging secrets:

~~~bash
find "$ENV_DIR" -path '*/state/*/add/add-plan.json' -type f -print
~~~

Set QM, BATCH and APP_SOURCE from the selected original batch and previously
reviewed application request. Set APP_USER from the approved application
account, not a Web bridge identity. Prepare a new work directory and password
mode revision if the original frozen plan was mTLS and has never activated.

~~~bash
export WORK="$(mktemp -d "$ENV_DIR/existing-web-XXXXXXXX")"
export APP_REVIEW="$WORK/application-review.yml"
python bin/make-os-password-app-request.py \
  --source "$APP_SOURCE" --output "$APP_REVIEW" --reuse "$APP_USER"
python bin/late_application_plan.py --batch "$BATCH" --qm "$QM" \
  --application "$APP_REVIEW" --create-revision
~~~

Record the exact revision fingerprint. Review the queue, permissions,
listener/channel names, endpoints and authentication selection. The password
mode requires explicitly configured ChlauthEarlyAdopt=Y, effective IDPWOS /
ADOPTCTX(YES), secure CHLAUTH, and a usable OS credential on every node.
If missing, stop for a reviewed configuration/maintenance change; no automatic
global QM changes are made. For an already configured application do not run
this application initialization. For mTLS use the original approved frozen
request and provide client CA key and client CSRs to the late runner (see
ADD-QM-APPLICATION.md). Do not convert an already configured mTLS application
to password mode.

Set OS password hashes in the encrypted Vault as documented; coordinate existing
clients using that account. The password playbook requires explicit approval.
Do not print the Vault.

~~~bash
ansible-playbook -i "$INV_TEST/hosts.yml" os-passwords.yml \
  -e "@$OS_PASSWORD_VAULT" -e mq_os_password_change_approved=true \
  --ask-vault-pass --ask-pass --ask-become-pass
~~~

After review, copy the reviewed application request to a new private file
with authorize_application set to true (do not edit the frozen plan). Set
APP_APPROVED to that file and REVISION to the recorded fingerprint. Read the
paths from the approved CA configuration locally:

~~~bash
export SERVER_CERT="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["CA_CONFIG"]))["application_server"]["certificate"])')"
export SERVER_KEY="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["CA_CONFIG"]))["application_server"]["private_key"])')"
export CLIENT_CERT="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["CA_CONFIG"]))["application_client"]["certificate"])')"
bash bin/late-application-run.sh "$BATCH" "$QM" \
  --application "$APP_APPROVED" --revision "$REVISION" \
  --server-cert "$SERVER_CERT" --server-key "$SERVER_KEY" \
  --client-cert "$CLIENT_CERT" --days "$CERT_DAYS" \
  --ask-pass --ask-become-pass
~~~

CERT_DAYS is an explicit approved leaf lifetime (31–3650 days, within CA
validity). If the password revision is not necessary, omit --revision and
use the matching original frozen request. No new application client leaf is
issued in password mode. Preserve all state on failure.

## Managed QM, application ready: one command for Web

Set the current inventory, original per-QM batch, QM, approved application
request, original Vault path, original CA config, dedicated Web channel name
and approved certificate days. Use a separate persistent WORK directory per
QM. For each target, the wrapper runs App verify, prepares unique node-local
JKS/CSRs, signs using the already pinned remote-admin CA, imports and verifies
JKS, performs the separately approved TLS security enrollment and then registers
on all three nodes using the **current complete inventory**. No new CA is
created and the existing application configuration is preserved. Reuse the
same WORK directory on retry.

~~~bash
bash bin/enroll-managed-existing-web.sh \
  "$INV_TEST" "$BATCH/$QM/inventory" "$BATCH/$QM/request.yml" \
  "$APP_APPROVED" "$CA_CONFIG" "$ENV_DIR/mqweb.vault.yml" \
  "$WORK" "$WEB_CHANNEL" "$CERT_DAYS" --authorize-tls-refresh \
  --ask-pass --ask-become-pass
~~~

Repeat for each explicitly selected QM, with its own original batch and
WORK directory. Do not choose an already registered production QM just to
test new enrollment. For a future bulk-created QM run this same enrollment
after App verification; this wrapper is not an automatic hook into every bulk
creation. The legacy bulk-wide remote runner has its own independent CA
isolation policy; do not use it to bypass shared existing-CA approval.

## Multiple existing managed QMs (including across historical batches)

After preparing/validating the application for each explicitly selected QM,
copy existing-web-batch.example.yml to a private manifest. Set the original
CA configuration and Vault once, enter an approved leaf lifetime, and give
each selected QM its own original batch, approved application request, Web
channel, and existing private work directory. Set both approval booleans to
true only after review. The wrapper validates each historical plan against
the current inventory, confirms the original CA contract and completed
application artifacts for the complete selection before beginning remote
work, then runs the same staged enrollment under one local cluster lock.
Names and the number of selected QMs are not hardcoded. For future QMs,
include the newly approved application-ready entries in a new selection; do
not add old unselected QMs to the manifest just to re-run enrollment.

~~~bash
bash bin/enroll-existing-web-batch.sh "$INV_TEST" "$WEB_BATCH_MANIFEST" \
  --ask-pass --ask-become-pass
~~~

On partial failure preserve each work directory and its checkpoints. The batch
is intentionally sequential, not an atomic transaction across QMs; correct
the failed step and use the same approved manifest. No application enrollment
is performed implicitly by this batch. Use the registration-only rollback
for the individual selected QM if required.

## Registration-only path for compatible preconfigured existing QMs

Copy existing-qm-web.example.yml to a private request outside Git. Specify
the target QM, approved CA config, private state directory (create it first),
IBM CCDT schema copied from the installed MQ version, approved Web channel,
issuer CN, distinct per-node leaf fingerprints and original Vault. The
current supported profile uses the repository's existing application CMS
aliases, paths, bridge identities, JKS labels/password derivation, and
dedicated Web channel rules. It does not modify unfamiliar TLS stores or
channel policy. For managed automation the request is generated in
WORK/existing.yml with no manual fingerprint entry.

~~~bash
bash bin/existing-qm-web.sh plan "$INV_TEST" "$WORK/existing.yml"
bash bin/existing-qm-web.sh apply "$INV_TEST" "$WORK/existing.yml" \
  --ask-pass --ask-become-pass
bash bin/existing-qm-web.sh verify "$INV_TEST" "$WORK/existing.yml" \
  --ask-pass --ask-become-pass
~~~

The registration is added only when absent; exact existing definitions
are preserved. All three mqweb backends use the same CCDT endpoint list, so
the current Active is not hardcoded. Each backend has a separate client key.
No active-selector daemon or shared timer changes are required for this
registration workflow; actual console reconnect behavior must be tested on
the installed MQ version.

## Acceptance, failure and rollback

1. Verify each backend through the approved HTTPS endpoint and original CA,
   then normal login through NGINX. Confirm all previously visible QMs remain
   visible. Open the selected remote QM and list queues; test read-only role
   and intended admin role. Check that an untrusted certificate is denied.
2. Run the verify command and record the reported Active alias. During an
   approved idle lab maintenance test, use the existing single-QM failover
   acceptance workflow (see the repository HA runbook). Never stop all QMs
   or a VM. Wait until three members synchronize again, then rerun verify.
   Confirm Active changed and log in/open the same remote QM through each
   backend and NGINX. Confirm other QMs and monitoring remain available.
   An existing browser session may need reconnect/refresh; no zero-gap
   guarantee is made.
3. Run apply again; exact definitions are preserved, with no App or CA changes.
   Verify Prometheus and Grafana continue seeing all inventory QMs. Run the
   normal App positive and negative authentication tests for its selected mode.
4. Roll back only the selected registration introduced by this workflow:

~~~bash
bash bin/existing-qm-web.sh rollback "$INV_TEST" "$WORK/existing.yml" \
  --ask-pass --ask-become-pass
~~~

Rollback requires the exact frozen plan and matching owned registration
journal on the node. It deletes only the target remote unique name with the
vendor command and confirms absence; preexisting definitions are not removed.
CCDT, JKS, CMS, application channel, OAM, CA and logs are intentionally
retained. This is registration rollback, not reversal of TLS/security
provisioning. For failed or interrupted security enrollment, preserve
security-started.json, original state, CSR, CA, keystores and evidence; do
not delete checkpoints or replay the refresh. A targeted security rollback
requires a reviewed maintenance plan and application connectivity tests.
No rollback restores the entire shared remoteqmgrs.json.

This code has local tests, not live vendor acceptance. Ansible syntax and
real MQ 10 behavior must be verified in the target lab before promoting.

IBM reference:
- https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=mccr-setmqweb-remote-set-mqweb-server-remote-queue-manager-configuration
- https://www.ibm.com/docs/en/ibm-mq/9.4.x?topic=mccr-setmqweb-remote-set-mqweb-server-remote-queue-manager-configuration

### Password-mode Web preflight recovery

The remote runner must only check application client leaves for mTLS applications. OS-password applications have no such leaf. A preflight ValueError on the older runner can occur after application verification and before remote PKI preparation. Preserve the original work directory and checkpoints. Inspect the per-QM web runner and security journals before retrying. If security-started exists without security-complete, stop for manual recovery; never replay a TLS refresh. Use the same approved application revision, CA configuration, work directory and certificate lifetime. Browser authentication and failover acceptance remain separate.

### Read-only security preflight

Before authorizing TLS refresh, run the following against the original
immutable per-QM inventory, add request and signed Web configuration.

~~~bash
bash bin/add-qm-web.sh preflight "$ORIGINAL" "$ADD" "$FINAL" \
  --ask-pass --ask-become-pass
~~~

The wrapper validates the existing controller-side plan and may create
identical plan artifacts locally. On MQ nodes it checks roles, JKS, CMS,
MQ security and OAM, then ends the play before CMS enrollment, MQ changes,
TLS refresh or Web registration. It requires the same original Vault.
A failure reports a fixed stage code without credentials. Do not infer
successful Web connectivity from this check.

An interrupted security-started journal remains blocking for the managed
enrollment wrapper. Preserve it. Review the failed task and confirm whether
any writes occurred before approving a targeted recovery. Do not repeatedly
remove or archive the journal.


### Resume an interrupted pre-channel security enrollment

Use only for an interrupted enrollment whose approved journal and frozen
Web request still match. The resume path requires the pinned remote CA on
all nodes, the exact four approved Web CHLAUTH records, no Web channel,
healthy unchanged Native HA roles, and no excess OAM rights. It preserves
the rules and grants missing rights only. Any mismatch stops the play.
If the channel already exists, or a previous refresh may have run, use a
reviewed manual recovery plan. Do not delete the journal.

```bash
bash bin/resume-managed-web-security.sh "$WORK" "$ORIGINAL" "$ADD" "$FINAL" \
  --authorize-tls-refresh --ask-pass --ask-become-pass
```

The explicit authorization permits a queue-manager-wide TLS refresh, which
disconnects TLS clients until they reconnect. Run in the approved maintenance
window. A successful resume writes the completion marker locally. It does not
register the remote Web definition. Resume the managed wrapper with the same
work directory after reviewing the result; it skips the completed refresh.
Validate authenticated Web access, App connectivity and failover separately.

## Operational acceptance and offline handoff

The selected QM is supplied through the private request or original batch
manifest. Never substitute a lab QM name in scripts or copy a previous QM's
state. Review inventory membership, listener uniqueness and existing policy
before each enrollment. The Web enrollment wrapper requires an application-ready
managed QM and explicit approval for the TLS refresh. Existing password and
mTLS application policies are preserved by the registration-only workflow.

For subsequent QMs, repeat the managed enrollment with a separate private work
directory and the current inventory. Bulk creation does not automatically
invoke Web enrollment. Monitoring discovery and Web registration are separate
operations. Check the roster and Prometheus targets after inventory promotion,
and regenerate federation configuration when its inventory changes. Verify
Grafana dashboards against the federated metrics. Use the monitoring and
Grafana runbooks linked from the consolidated installation guide.

Keep approved packages, Python wheels, MQ media, schemas, Vaults and CA material
available locally. The deployed workflow does not download dependencies. Never
commit private inventories, credentials, keys or generated private state.

Record evidence separately for each selected QM. A successful remote
registration and a visible Running row establish console visibility at the
time of observation. Open the QM and inspect queues with the intended role,
verify application authentication and negative tests, and confirm Prometheus
and Grafana data. Active movement, reconnection and repeated apply require
separate acceptance evidence. Any planned failover or TLS refresh needs an
approved maintenance window. Preserve checkpoints on failure. Registration
rollback does not undo security provisioning.

## Automatic integration for new managed bulk QMs

For an explicitly approved new batch using the original CA, the
[managed bulk lifecycle](BULK-MANAGED-LIFECYCLE.md) wraps creation, App,
monitoring roster/federation and Web enrollment in one repeatable command.
The existing registration-only and managed-existing procedures remain
available for QMs already created.

### Registered QM missing from the browser

Use the existing verified request in the selected private WORK directory.
Refresh the Console Manage page, then repeat registration `verify` with the
current complete inventory. Do not add another definition merely because the
browser list is temporarily stale. If the entry remains missing, run the
read-only observer:

```bash
umask 077
AUDIT_DIR="$(mktemp -d "$ENV_DIR/web-audit-XXXXXXXX")"
ansible-playbook -i "$CURRENT/hosts.yml" inspect-existing-qms.yml \
  -e "mq_audit_report_path=$AUDIT_DIR/report.json" --ask-pass --ask-become-pass
```

Use the target name and channel from the frozen selected request to inspect
the current Active only. The following command checks channel status without
restarting mqweb, refreshing TLS or changing MQ objects:

```bash
export WEB_STATUS_INPUT="$(mktemp "$ENV_DIR/web-status-XXXXXXXX.json")"
python - <<'PY'
import os, json, re, yaml
from pathlib import Path
cfg = yaml.safe_load((Path(os.environ["WORK"]) / "existing.yml").read_text())
qm, channel = cfg["queue_manager"], cfg["web"]["channel_name"]
if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", qm):
    raise SystemExit("Invalid QM")
if not re.fullmatch(r"[A-Z][A-Z0-9_.]{0,19}", channel):
    raise SystemExit("Invalid Web channel")
Path(os.environ["WEB_STATUS_INPUT"]).write_text(json.dumps(
    {"diag_qm": qm, "diag_channel": channel}))
PY
ansible -i "$CURRENT/hosts.yml" mq_nodes -b --ask-pass --ask-become-pass \
  -e "@$WEB_STATUS_INPUT" -m ansible.builtin.shell -a '
    BIN="{{ mq_install_path }}/bin"
    QM="{{ diag_qm }}"
    CH="{{ diag_channel }}"
    status=$(runuser -u mqm -- "$BIN/dspmq" -m "$QM") || exit 1
    if ! printf "%s\n" "$status" | grep -F "QMNAME($QM)" | grep -q "STATUS(Running)"; then
      echo "SKIP: not Active"; exit 0
    fi
    printf "DISPLAY CHSTATUS(%s) STATUS\n" "$CH" |
      runuser -u mqm -- "$BIN/runmqsc" "$QM"
  '
```

No running channel instance in a snapshot can also mean that no browser
connection is currently open. Inspect the UI after opening the selected QM.
A log code count or the registration list alone cannot establish the cause
of an authentication failure. Keep raw logs private and share only sanitized
error codes and relevant evidence. Existing registered QMs must remain
visible. Do not disable mTLS, CHLAUTH, OAM or TLS peer validation to resolve
visibility problems.
