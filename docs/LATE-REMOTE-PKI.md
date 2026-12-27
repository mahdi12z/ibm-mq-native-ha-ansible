# Late remote-admin PKI (staged candidate)

This workflow covers node-local remote-admin JKS preparation, approved CA signing,
import and exact certificate/entry/chain readback. It does **not** configure
the MQ CMS trust or MQSC CHLAUTH/OAM, or register the remote QM in mqweb.
It requires a completed, verified application enrollment, original add inventory
and encrypted Vault, dedicated approved remote CA and separate application trust domains.
No private key is copied from the MQ nodes.

Single QM (mutation, do not run without the preceding approvals):
```bash
bash bin/late-remote-run.sh "$ORIGINAL_INVENTORY" \
  --add "$ADD_REQUEST" --application "$APPROVED_APP" --web "$APPROVED_WEB" \
  --ca-cert "$REMOTE_CA_CERT" --ca-key "$REMOTE_CA_KEY" --days "$LEAF_DAYS" \
  --ask-pass --ask-become-pass
```
The approved Web YAML uses the existing add-qm-web.example.yml schema. Before
signing, node_client_sha256 contains distinct temporary planning pins for every
inventory node; actual leaf pins are derived from signed CSRs, saved separately
in web/runner/final-web.yml and verified against the signed bundle. All other
fields must remain identical. It must include the approved CA subject, distinct
CA pins, and exact application server leaf pins. Do not copy CA keys to targets.

For a completed bulk batch, create a private manifest (mode 0600) outside the
repository with this structure; replace every illustrative value with an approved
configuration path and exact QM name from the immutable batch plan:
```yaml
authorize_remote_batch: false
queue_managers:
  FUTURE_42:
    application: /private/enrollment/app.yml
    web: /private/enrollment/web.yml
    ca_cert: /private/ca/remote-ca.crt
    ca_key: /private/ca/remote-ca.key
    days: 90
```
After independent approval, set authorize_remote_batch to true and use:
```bash
bash bin/late-remote-batch.sh "$BATCH" --manifest "$MANIFEST" \
  --ask-pass --ask-become-pass
```
All selected entries must pass local validation before remote work. Execution
uses original bulk order and one controller-local cluster lock across the batch.
Separate per-QM checkpoints allow safe resume; bulk progress.json is unchanged.
The operator must prevent concurrent changes from other controllers.

## Recovery

- Prepare/Signing: rerun exactly the same approved inputs. Existing CSR and
  signed bundle are preserved; conflicts fail closed.
- Before first import the runner records import-started. After any interruption,
  only readback is attempted, never automatic re-import. If readback fails,
  inspect all three nodes; partial JKS state or a failed attempt before import
  needs manual controlled recovery. Do not delete checkpoints to force a replay.
- Verified runs revalidate actual JKS entries, leaf and CA pins and certificate
  chain; this is not authenticated browser or client traffic acceptance.
- No automatic destructive rollback. Before live use take a protected backup
  of relevant existing state according to the existing release procedures.

## Source acceptance

```bash
env -u PYTHONPATH .venv/bin/python -m unittest discover -s tests -p 'test_late_remote*.py' -v
bash bin/validate-stage10.sh
```

Unit orchestration tests mock remote operations. Native HA and runmqktool
integration, actual remote authorization and Web Console traffic remain live gates.

For the opt-in combined security and Web registration workflow, see
[Stage 12–13 Web enrollment](STAGE12-13-WEB-ENROLLMENT.md). PKI-only remains
the default; the two additional flags explicitly approve the TLS refresh.
