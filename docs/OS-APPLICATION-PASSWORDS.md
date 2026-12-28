# Application OS passwords and Web mTLS

Application and Web use separate SVRCONN channels and authorization rules.
The optional `authentication: os_password` application mode uses TLS server
authentication and IBM MQ connection authentication with Linux OS credentials.
The client must send the user ID and password in MQCSP over TLS. Web remains
on its separate certificate-required channel, remote-admin CA and identity
mapping. Replication certificates and HA configuration are unchanged.

The default remains `mtls` for existing requests. Authentication is part of
the immutable application plan fingerprint. Do not edit an approved or frozen
plan in place. This operation targets application enrollment on an otherwise
unconfigured new QM. It does not migrate an already configured FARA or other
QM. Existing application channels and frozen checkpoints require a separately
reviewed migration.

## Preconditions

- Use the original approved CA material and pinned fingerprints. No new CA is
  generated. The application server CA signs per-node server CSRs. Password
  mode does not issue application client certificates or require a client CA
  private key. The existing client CA public certificate and pin remain in the
  bundle for the current Web trust contract.
- Explicitly list every reused OS identity. Each must exist on every MQ node,
  have a dedicated nonprivileged primary group, a noninteractive shell and
  no supplementary groups. Check effective MQ authorities on every QM before
  sharing an identity. A password is shared across the OS account's QMs.
- The target QM must use IDPWOS, ADOPTCTX(YES), and global CHCKCLNT(OPTIONAL)
  or REQDADM. The new application rule requires CHCKCLNT(REQUIRED).
  The Channels stanza must explicitly contain ChlauthEarlyAdopt=Y.
  The code checks the file and MQSC settings; confirm the effective runtime
  setting with your MQ administrator. A file edit alone does not prove that
  the running QM has adopted it. No global setting or restart is performed.
- Confirm DNS, CA trust, TLS cipher compatibility, existing role health and
  network access policy. The playbook does not change firewall rules. Restrict
  the listener network using your approved infrastructure before exposure.
- The existing Web stage requires its own pinned remote certificate bundle,
  JKS, bridge identities, Vault and explicit security authorization. Run its
  secure/apply/verify workflow only after the application stage succeeds.

## Prepare a review request

Use a private directory outside Git. The source must be an unapproved private
application request. Supply one `--reuse` for each identity already listed in
its clients. Substitute your approved identities through shell variables.

~~~bash
umask 077
read -r -p "Private source application request: " APP_SOURCE
read -r -p "New private output path: " APP_REVIEW
read -r -p "Approved existing OS user: " APP_USER
python bin/make-os-password-app-request.py \
  --source "$APP_SOURCE" --output "$APP_REVIEW" --reuse "$APP_USER"
~~~

For multiple users repeat `--reuse` for each. The command creates a new file
with mode 0600 and refuses to overwrite. It does not approve or deploy it.
Review queue permissions, channel/listener names, endpoint DNS, CA pins and
identity reuse. Use the normal read-only planning workflow on the original
per-QM inventory and request. For late bulk enrollment, use
`bin/late_application_plan.py` with the original batch and QM. An existing
different frozen plan is rejected. For an unstarted frozen enrollment, use
the separate revision procedure below.

## Revise an unstarted frozen late enrollment

If a previous mTLS candidate was frozen but application state and checkpoints
do not yet exist, create a separate immutable password-mode revision. This
preserves the old plan. It allows only authentication and explicit reuse
changes. Use the original batch, QM and new unapproved request.

~~~bash
python bin/late_application_plan.py \
  --batch "$BATCH" --qm "$QM" \
  --application "$APP_REVIEW" --create-revision
~~~

Record the returned `fingerprint`. After independent review and explicit
approval of the new request, the late runner accepts
`--revision <fingerprint>` alongside its normal signing arguments. Password
mode omits `--client-key` and `--client-csrs`. If application state or
old checkpoints already exist, revision creation stops. Use a separately
reviewed migration instead. Never delete checkpoints to bypass the guard.

## Set OS credentials

Use an encrypted Vault outside the repository with `mq_os_password_hashes`
mapping each approved account to its SHA512 crypt hash. Never paste the
password or hash into chat, shell arguments, Git or logs. Generate the hash
interactively with `openssl passwd -6` on a trusted controller, then edit the
Vault using `ansible-vault edit`. Protect backups and coordinate all clients
using the shared account.

~~~bash
ansible-playbook -i "$INV_TEST/hosts.yml" os-passwords.yml --syntax-check
~~~

After approval of the password change and verifying the inventory, the actual
password playbook requires the encrypted Vault and
`mq_os_password_change_approved=true`. It changes the OS account on all MQ
nodes. It does not configure MQ. A partial failure can leave nodes with
different passwords; stop and reconcile using the approved credential
recovery process. No automatic rollback to an unknown password is possible.

## Signing and activation

Use the documented application workflow and existing per-QM state. In password
mode the signing command requires the server CA certificate/key and client
CA public certificate; omit client key and CSR arguments. Use explicit approved
validity days. The signer validates pinned CAs and per-node server CSRs.
Application activation requires active passwords on every node and checks
IDPWOS, ADOPTCTX and the explicit Channels setting. It creates a TLS channel
with SSLCAUTH(OPTIONAL), deny-by-default rules, exact USERMAP rules with
CHCKCLNT(REQUIRED), limited OAM grants and a listener. Web still uses
SSLCAUTH(REQUIRED) on its own channel.

## Acceptance and recovery

Before production use, qualify on the exact MQ and client versions. Confirm a
valid password succeeds without a client certificate, missing and incorrect
passwords fail, a different MQCSP identity cannot impersonate an allowed user,
and unauthorized queues and administrative access are denied. Verify the
Web mTLS connection still succeeds and rejects an untrusted certificate.
Confirm the effective MCAUSER and CHSTATUS and test persistent PUT/GET through
a controlled failover. Check all existing QMs and monitoring. A successful
MQSC readback alone does not prove authentication or delivery.

Use the normal read-only application/Web verification after activation.
If a step fails, preserve checkpoints and logs. Do not reset a QM, replace a
CA, change global CONNAUTH or restart mqweb automatically. Review the targeted
listener and partial state before an approved recovery. Existing frozen plans
cannot be silently converted to password mode.

IBM reference
- https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-set-chlauth-create-modify-channel-authentication-record
- https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=records-interaction-chlauth-connauth

### Password-mode signing interruption

If signing stopped with `NoneType` after preparation, preserve the per-QM state and revision. The corrected signer validates the pinned public client CA without requiring a client private key or client CSR in OS-password mode. Server CSRs are still signed with the existing server CA. Pull the fix and run the signer regression tests before retrying the same approved runner with the same revision, paths and validity. Check the preparation checkpoint and current HA health first. Preparation may have created local keys and CSRs on the nodes. Activation and client acceptance remain separate milestones. Do not delete checkpoints or change existing mTLS applications to recover.
