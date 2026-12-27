# Security policy (RC2)

Developer lab scope only. No raw passwords, Vault, keys, certificate bundles, operational inventory, runtime state, media or logs in Git. Strong new Vault passphrase; password manager and restricted backups. `no_log` protects credential-handling Ansible tasks; do not enable debug, callback dumps, shell tracing or Ansible log path. Secrets in process environments/files remain accessible to privileged OS accounts; isolate controller and service accounts. Baseline regex scanner is not a comprehensive secret scanner; use independent secret scanning before publication and review staged content. Report security issues privately to the repository owner.

TLS required before first QM start. Independent per-endpoint private keys; separate replication, application-server, application-client, remote-admin, web-backend, web-frontend trust domains. NGINX verifies backend CA and hostname; valid frontend name and SNI required. No disabling CHLAUTH, no `MCAUSER(mqm)`, no IP allowlists or firewall modifications. Address wildcard NOACCESS is authentication default deny; exact certificate DN + issuer mapping authorizes approved identities. Application grant: QM connect/inquire + named queue put/get/browse/inquire, never admin. Dedicated locked bridge service users receive sensitive minimum console OAM (`+altusr`, `+setall`, SYSTEM command and reply objects, limited named test queue administration); review and approve explicitly. No arbitrary production object CRUD guarantee. Web admin/read-only/user roles need actual positive/negative UI tests. MQWebUser OAM limited to approved test queue; default CONNAUTH behavior must be validated, not disabled to fix a test.

CA and client private PEM keys remain in protected controller state (directory 0700/files 0600); lab CA keys are **not encrypted at rest by the application**. Use encrypted storage and restricted backup. External/offline CA signing, intermediate chain support, revocation and renewal workflow require separate implementation and certification. Service private keys remain on target (CMS stash/JKS/PEM); public CSRs only fetched. Never distribute CA keys. See PKI and BACKUP-RESTORE. A commercial deployment needs approved IBM licensing, organizational PKI, hardened network and a new authorization review.

## RC6 security review

The RC6 controller uses the same private inventory/Vault separation and explicit
PKI approvals. New bulk inputs and checkpoints are private and immutable.
The controller lock is local, not a distributed security boundary. Do not run
unsupported direct playbook invocations or unapproved simultaneous operations.
The additive web workflow checks independent trust-domain pins and refuses
conflicting definition/credentials; it never disables CHLAUTH/CONNAUTH or
overwrites an existing registration. Browser authentication is separate from
the mqweb service connection; never grant mqm just to make a connection pass.

The controller cryptography pin is updated from 46.0.4 to 50.0.0 after a known
vulnerability audit; build a new approved wheelhouse and repeat dependency
audit in your connected packaging environment. Audit results are point-in-time
for the tested dependency set, not a proof of absence of all vulnerabilities.
See [RC6 validation](docs/RC6-VALIDATION.md) for static-scan review and actual
test evidence. Public-certificate validity reports do not replace validation
of active trust stores or a reviewed rotation procedure.
