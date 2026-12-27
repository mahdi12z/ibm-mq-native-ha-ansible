# Stage 10.6–10.8 — Identity consumers, explicit monitoring ports and regression

## Scope

Source-only patch for RC7 after the Stage 10.5 remote-PKI integration patch.
No active queue manager, listener, certificate, Vault, exporter, service, inventory,
bulk progress file or branch is modified by installing it and running its tests.

- The initial deployment accepts an optional `remote_admin_identities` map
  from the private site inventory. All bridge identities share this contract.
- New Add-QM plans freeze an explicitly supplied map in the base fingerprint;
  application/Web planners and signer/PKI/preflight consumers use exactly that
  map. The target scripts consume the same offline resolver. A runtime map
  mismatch stops rather than adopting it. Existing Web policies without the new
  metadata still resolve the unchanged legacy convention.
- Newly enrolled Web reconciliation installs the resolver before the verifier.
  Its policy template already carries the full validated Web plan.
- Application objects and Web preflight remain separate. The Web PKI/enrollment
  preflight verifies that all bridge identities already exist, are locked and
  isolated before creating/importing node PKI or registering a remote QM.
- No implicit per-QM monitoring port: the private monitoring configuration must
  supply a nonempty explicit map, even for one QM. Enrollment rejects missing
  or changed existing ports. Monitoring enrollment and planning also reject
  a monitoring user/group that overlaps an approved bridge identity.
  Node/discovery/NGINX defaults remain configurable;
  reserve additional independently configured ports through the existing
  additional_reserved_ports contract.

## Install / validate

Work on the current controller checkout with all prior patches applied. Review
and apply the patch with `git apply --check` then `git apply`. The patch includes
updated tests whose previous expected closed gate is now a validated explicit
map. No change to a live configuration is necessary. Keep existing private
inventory and monitoring configuration, especially immutable bulk state.

Run from the checkout:

```bash
bash bin/validate-stage10.sh
```

This checks Python source, all unit/regression fixtures, source secret scanning,
Bash syntax, Git whitespace and Ansible syntax only. It never deploys to an MQ
node. Syntax-only Ansible does not certify templates at runtime or prove
authentication, TLS, OAM, failover, exporter service health or real client
connections. Those require a separate explicitly approved live acceptance.

If an old single-QM monitoring configuration omitted its exporter port,
read/verify its live assignment against the existing plan first, then add an
explicit mapping to a private config candidate. Never guess or renumber.

## Known operational prerequisite

The completed isolated bulk batch created Native HA QMs, not application or Web
enrollment. The new-QM application flow presently configures only its dedicated
application channel and listener. The new-QM Web flow checks remote-admin CA
trust in the application's CMS, a dedicated mTLS SVRCONN and exact CHLAUTH/OAM
grants; it does not create these prerequisites. Do not copy the initial
deployment MQSC onto a running queue manager. A separately approved additive
bridge-security provisioning workflow and genuine lab acceptance remain needed
before declaring end-to-end enrollment production-qualified.

## Source rollback

Before any deployment, reverse only this patch after checking it with
`git apply --reverse --check`. Preserve the previous changes and all runtime
state. If deployed later, do not roll back by removing users, certificates, or
MQ objects: use the approved runtime-specific recovery procedure instead.
