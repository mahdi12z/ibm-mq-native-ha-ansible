# Managed bulk MQ lifecycle with existing CA, Web and monitoring

This is an opt-in orchestration of the existing bulk, application, monitoring,
federation and managed Web enrollment workflows. It never creates a new CA.
The default bulk and existing-QM enrollment commands remain available.
This path supports the existing managed three-node Native HA profile with
Prometheus federation already installed and a working Grafana datasource.
An external QM with unknown security policy still requires the existing
read-only observation and reviewed adoption procedure.

## Offline preparation and approval

Use the same reviewed Git revision on the controller. On a disconnected
controller, transfer a source archive or Git bundle from an authorized
connected reference system. See [AIRGAP.md](AIRGAP.md) for the approved
wheelhouse and DEB packages. No online install or external API is used by
this workflow. Keep IBM MQ media, its vendor schema, approved local
monitoring packages, existing CA keys and Vault available locally.
Do not commit private inputs or vendor binaries.

Prepare the original complete Inventory, approved bulk manifest with
`integrations.monitoring_config` and `integrations.applications` for
every new QM. Do not use the legacy `integrations.web` in this path.
Set the unique roster port in `additional_reserved_ports` of the bulk
manifest. Reserve other infrastructure ports as usual. Set each App to
its intended `os_password` or `mtls` mode before creating its plan.
For password mode, the required locked-down existing OS account and
password configuration must already be provisioned. See
[OS-APPLICATION-PASSWORDS.md](OS-APPLICATION-PASSWORDS.md).
For mTLS, stage the approved per-client public CSRs before execution.
The application and replication CA pins must match the existing CA
configuration. The workflow prepares signing input files using that CA;
it does not distribute CA private keys.

Copy `bulk-managed-lifecycle.example.yml` to a private file, set mode
0600, and create the separate mode-0700 lifecycle work directory outside Git.
Provide its paths, the approved existing Prometheus config (including
explicit cluster label and listen port), the existing roster port, the
original encrypted Web Vault and per-QM Web channel names. The Web
channel must be different from the App channel. Provide the per-QM
public CSR directory for mTLS applications only. Password mode does
not issue a client leaf. Use the existing CA role separation.
No environment name, hostname, IP or QM name is fixed by the runner.

Review the existing bulk plan and set approval booleans only after
review. The TLS refresh can interrupt connections for the selected QM.
Use an approved maintenance window and a single authorized controller.
HTTP federation must stay on an approved trusted monitoring network.
No firewall changes are made.

## Execution

Set INV_BASE, BULK and LIFECYCLE_POLICY to the private original inventory
directory, bulk manifest and lifecycle policy file respectively.
All paths must be canonical absolute paths; keep the original inventory
unchanged for subsequent resume.

```bash
source .venv/bin/activate
umask 077
bash bin/bulk-qm.sh plan "$INV_BASE" "$BULK"
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$LIFECYCLE_POLICY" --plan
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$LIFECYCLE_POLICY" \
  --ask-pass --ask-become-pass
```

The runner freezes its plan, checks the original CA and selects only new
QMs from the bulk manifest. It uses the existing serial checkpoints for
creation, monitoring and App activation. Once the complete batch passes,
it publishes the expected roster from the generated final inventory,
reconciles federation and enrolls the dedicated mTLS Web connection using
the original CA on all three nodes. Grafana continues to use the existing
datasource and dynamic dashboards. New QMs do not need a separate manually
constructed Web batch manifest. The candidate final inventory still needs
operator promotion after acceptance. The original inventory is preserved.

## Retry and verification

Repeat the same command with the original files and work directory on
failure. Do not remove any journal or private certificate. If interrupted
within a security refresh, follow [EXISTING-QM-WEB.md](EXISTING-QM-WEB.md)
for the guarded pre-channel resume; a different partial security state
requires evidence-driven recovery. Repeat the lifecycle command after
successful recovery. It won't replay a completed security refresh.
A batch that stopped before creation completed does not run the later
roster or Web steps.

For an already enrolled QM, use its existing `WORK/existing.yml`, with
CURRENT set to the authoritative complete current inventory directory.

```bash
bash bin/existing-qm-web.sh verify "$CURRENT" "$WORK/existing.yml" \
  --ask-pass --ask-become-pass
```

Confirm the remote QM appears Running in the browser through NGINX, open
its queues and verify intended App authentication. Registration and TLS
readback alone cannot establish browser connectivity. Check all peer
Prometheus targets, expected roster, native HA metrics and Grafana panels
for the new and previous QMs. Refresh the browser list if necessary.
Do not expose any Vault password or private key in diagnostic output.

For a dedicated idle lab, use the current complete inventory and approved
single-QM failover command, then repeat Web verification and browser/monitoring
checks. Set QM explicitly to the selected approved QM name.

```bash
bash bin/run native-failover "$CURRENT" "$QM" --ask-pass --ask-become-pass
bash bin/existing-qm-web.sh verify "$CURRENT" "$WORK/existing.yml" \
  --ask-pass --ask-become-pass
```

Do not execute a disruption on production merely to validate the code.
Record the old and new Active, recovery time, browser queue read and App
connectivity. Verify other QMs remain available. The new runner has
controller-side tests; it has not been live-qualified on IBM MQ.

## Rollback

Use the dedicated existing Web registration rollback for an operation-owned
definition only. It does not undo OAM, certificates or TLS changes.
Do not delete QMs or restore the complete shared Web registry. Keep all
private artifacts and review the partial rollout before resuming. The
roster must represent the actual complete approved inventory even if Web
enrollment fails for one QM. Revert any separate federation config change
using its documented backups and acceptance checks.
