# RC7 Upgrade and Rollback Runbook

## Scope

RC7 adds optional local Native HA discovery and policy-gated Web Console remote-definition reconciliation. It does not migrate or recreate queue managers, change application CCDTs, alter MQ channels/OAM/CHLAUTH, or modify existing Web remote definitions.

## Preconditions

- RC6 is backed up and its current operational state is recorded.
- The three MQ nodes are reachable and have the same approved RC6 code/config baseline.
- IBM MQ 10.0.0.5 and Ubuntu 24.04 are the intended target; verify the exact deployed versions first.
- systemd 250+ is required for `LoadCredentialEncrypted=` and `systemd-creds`; Ubuntu 24.04 normally supplies systemd 255.
- A tested backup exists for the monitoring config, Web Console remoteqmgrs.json, CCDT files, JKS/truststores, policy inputs and relevant certificates. Do not put private keys or passwords in Git.
- The current per-QM remote Web registration is readable and passes the existing readback checks.

## Upgrade sequence

1. Check out `feature/rc7-production-multi-qm` and review the branch diff. Do not merge to `main` as part of this runbook.
2. Run the repository validation command and verify the branch CI workflow is green.
3. Deploy the monitoring role with `monitoring_autodiscovery_enabled: true` on all three nodes. Keep the existing exporter inventory and configuration unchanged.
4. Verify `ibm-mq-autodiscovery.service` is enabled and active on all nodes and that each state snapshot reports the correct Ansible inventory node identity.
5. Check each node independently: QMs must be classified as Native HA, standalone/not-configured, or unknown. Unknown output must remain unknown; do not approve it.
6. For a QM requiring automatic Web registration, run the existing `add-qm-web` apply workflow after application/channel/OAM and PKI prerequisites pass on all three nodes.
7. The workflow waits for a fresh local discovery observation on all nodes. After successful Web preflight and exact remote readback, it creates the root-owned per-QM policy, host-bound encrypted credential, timer and one initial reconciliation.
8. Verify the per-QM timer and service on all nodes. Confirm that existing exact remote definitions are preserved and that a missing definition is only added after preflight.
9. For approved new QMs use the existing bulk monitoring integration and validate the resulting port map and live exporters. Do not auto-adopt unapproved discovered QMs.
10. Re-run the approved Web apply for previously generated RC7 policies to populate runtime-path fields. Mismatching credentials or existing definitions must stop; do not delete them.

## Upgrade safety

- The autodiscovery service is opt-in and defaults to disabled.
- A QM without an approved Web policy remains pending; discovery alone does not enroll it.
- Per-node encrypted credentials are bound to that host's systemd host key. Never copy an encrypted credential from one MQ node to another.
- Existing encrypted credentials are decrypted and compared with the Vault-derived value. A mismatch fails instead of silently rotating or overwriting.
- Existing remote Web definitions are never deleted or updated automatically. A conflicting definition is reported and left untouched.
- The Web reconciler does not create MQ users/channels, issue certificates, change OAM or alter queue-manager runtime state.

## Rollback

Disable only the per-QM reconciliation timer first:

```bash
sudo systemctl disable --now ibm-mq-web-reconcile@QM.timer
```

If discovery itself must be disabled:

```bash
sudo systemctl disable --now ibm-mq-autodiscovery.service
```

Leave existing Web remote definitions, CCDTs, JKS/truststores, policies and encrypted credentials in place until the incident/change review decides whether they should be retained or removed. Do not stop or recreate any QM as part of this rollback.

If the RC7 service code must be reverted, restore the previous approved monitoring scripts and systemd units from the RC6 backup, reload systemd, and validate the RC6 services. Do not delete the discovery state directory as a routine rollback step.

## Host rebuild and credential rotation

A host-bound systemd credential cannot be decrypted after the host's systemd credential key is lost or replaced. After a node rebuild, use the approved Vault-backed Web enrollment process to re-create that node's encrypted credential. Do not copy the other nodes' encrypted files.

A changed JKS password is an explicit credential-rotation operation. The current workflow refuses an existing encrypted credential whose decrypted value differs. Follow a reviewed rotation procedure; do not delete the old credential to bypass the refusal without a backup and change approval.

## Official references

- [systemd.exec — credentials and LoadCredentialEncrypted](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html)
- [systemd-creds](https://www.freedesktop.org/software/systemd/man/latest/systemd-creds.html)
- [IBM MQ documentation](https://www.ibm.com/docs/en/ibm-mq/10.0.0)
