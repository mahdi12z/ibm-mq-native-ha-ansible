# Stage 12–13 — additive Remote Console enrollment candidate

## Scope and approvals

This extends the Stage 11 late remote runner; its default PKI-only behavior is
unchanged. The full mode requires both `--enroll` and
`--authorize-tls-refresh` in addition to the existing approved Add, application,
Web, CA and (for batch) selection manifests. Use a single authorized controller
and a maintenance window. **TLS refresh disconnects TLS channels on the
selected QM** and clients need reconnect logic. A refresh is not a QM restart
but is not a zero-disruption operation. Never use these flags merely to check
source code. The run is additive only for the new, previously application-enabled
QM; no other QM or shared mqweb configuration is changed by the security phase.

The runner requires existing application verification, signed and imported JKS,
original encrypted Vault, dedicated identities, synchronized three-member Native
HA, DNS/TCP accessibility, active and enabled autodiscovery, and systemd support.
It does not automatically provision unrelated application or monitoring
configuration. Use Stage 11 manifests and original per-QM inventory snapshots.
No fixed QM names, node aliases, IPs or listener ports are introduced.

## Execution

After completing the source-only acceptance and obtaining live lab approval:

```bash
bash bin/late-remote-run.sh "$ORIGINAL_INVENTORY" \
  --add "$ADD_REQUEST" --application "$APPROVED_APP" --web "$APPROVED_WEB" \
  --ca-cert "$REMOTE_CA_CERT" --ca-key "$REMOTE_CA_KEY" --days "$LEAF_DAYS" \
  --enroll --authorize-tls-refresh --ask-pass --ask-become-pass
```

For selected QMs in an already completed bulk batch, with all approved per-QM
application and Web inputs prepared (see LATE-REMOTE-PKI.md):

```bash
bash bin/late-remote-batch.sh "$BATCH" --manifest "$MANIFEST" \
  --enroll --authorize-tls-refresh --ask-pass --ask-become-pass
```

The existing batch selection is validated locally in original order before any
remote operation. It runs each selected QM serially under the existing lock:
application verification → JKS prepare/sign/import/readback → security phase →
registration apply → registration verify. Existing all-stage bulk journal is
unchanged; no promotion is automatic. This is late enrollment for a completed
batch, not a rewrite of the original bulk-create workflow.

## Security phase

Read-only preflights validate all node identities and pinned JKS, application
checkpoint, CMS entries, role agreement, DNS, autodiscovery, and absence of an
existing remote registration or conflicting channel. The only new CMS entry is
the pinned public remote CA exported from the validated local JKS. Existing
labels are not overwritten. Unknown listing formats or trust entries stop.
The agreed Active is checked before each MQSC/OAM call. Configure an exact
channel deny and exact CN + issuer mapping, grant only the existing documented
bridge permission profiles to dedicated private groups, check effective
principal rights, then define the mTLS channel with MCAUSER(nobody). No REPLACE,
alteration of QMGR authentication, listener changes or mqweb restarts.
Refresh only the chosen QM's TLS, then read back the final settings and the
agreed role map. Registration uses the existing guarded apply/verify workflow.
No authenticated browser connection is claimed by this readback.

## Recovery

Separate per-QM `web/runner/enrollment` checkpoints bind signed Web config
and refresh approval. A lost security completion checkpoint or partial security
operation stops; never automatically issue another TLS refresh or overwrite
partial objects. Inspect CMS and role/status, CHLAUTH, OAM and vendor logs on
all nodes, preserve evidence and recover under an explicitly approved
maintenance plan. Do not delete checkpoints to force a retry. Registration
failure can resume using the existing collision/readback checks; a verified
run performs readback without another security mutation. No automatic
destructive rollback. Back up the affected application key repositories and
configuration securely before live use.

## Source-only acceptance

```bash
env -u PYTHONPATH .venv/bin/python -m unittest discover -s tests -p 'test_stage12_13_enrollment.py' -v
bash bin/validate-stage10.sh
git diff --check
```

Fixture tests exercise validation, 27-QM selection, mutation order, fail-closed
checks and resume. They are not IBM MQ command execution tests. In the live lab
verify exact GSKit listing/OAM output formats and behavior, TLS refresh on Native
HA, mTLS positive and negative connections, application reconnect, mqweb
authenticated roles, exporter state and failover before production promotion.

IBM reference:
- https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-runmqakm-cert-manage-certificates
- https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-setmqaut-grant-revoke-authority
- https://www.ibm.com/support/pages/diagnostic-improvements-mq-ssltls-error-amq9633
