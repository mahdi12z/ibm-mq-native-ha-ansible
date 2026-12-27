# Web console and remote queue managers

Browse `https://<nginx_public_fqdn>:<nginx_https_port>/ibmmq/console/` (omit :443 if default). Import independently verified public frontend CA to approved client trust store, never private CA key. Authenticate using authorized account from encrypted Vault. Test all three remote connections and role enforcement. NGINX routes with client-IP affinity; TLS re-encrypted and backend verified using common inventory SAN. Web sessions may require login after backend failover. Central proxy is a web SPOF; MQ app path remains direct.

Remote console: generated separate client JKS and server truststore per QM per node, separate CCDT, matching `remoteKeyfile`; registration uses private PTY, two interactive passwords, bare absolute CCDT path, validates stored fields without logging secrets, accepts visibility `console` or `['console']`, refuses conflicting definitions. Fresh deploy starts mqweb, registers then restarts only mqweb sequentially. `verify` checks readback again. Registration success is not UI login or authorization proof.

```bash
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
```

Frontend test includes normal DNS resolution, CA and hostname, wrong Host/SNI and IP-only rejection. Backend checks from NGINX to each MQ node use the separate backend trust root. For UI acceptance test login/logout, redirect URLs, CSRF, read-only and regular roles, authorized object action on test queue, and denial of unauthorized action. See IBM MQ 10 docs: https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=mccr-setmqweb-remote-set-mqweb-server-remote-queue-manager-configuration and https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-setmqweb-properties-set-mqweb-server-configuration-properties.

## Remote connection failure investigation (read-only)

The observed manual-lab failure combined MQWB2025E/MQRC2538 and AMQ9776E with a privileged client/mapped identity. This is not proof of a Native HA problem. Do not disable CHLAUTH, remove BLOCKUSER protections, allow privileged MCAUSER, change existing app channels or weaken TLS/CONNAUTH to make console login work. Determine the actual remote channel, source address, client user, presented certificate subject/issuer, active QM and listener. Compare configured remote CCDT, client JKS and trust JKS against the approved dedicated remote-admin trust plan; never print passwords or private keys. On the Active, inspect DISPLAY QMGR CHLAUTH CONNAUTH SSLKEYR CERTLABL, DISPLAY CHANNEL(<approved-web-channel>) ALL, DISPLAY CHLAUTH(<approved-web-channel>) ALL and DISPLAY CHSTATUS for the exact channel. Use the IBM DISPLAY CHLAUTH MATCH(RUNCHECK) documentation with the actual observed source and TLS subject/issuer; do not guess the mapping. Correlate MQWB/AMQ codes with the same connection attempt. Verify the mapped nonprivileged dedicated bridge identity and its approved OAM, and run all three real Web Console role tests. The isolated application workflow provisions the bridge channel, CHLAUTH and OAM; separate remote-admin certificates and node-local JKS remain PKI prerequisites. RC7 automatic reconciliation starts only after successful Web preflight and registration readback.

Use the new sanitized diagnostic helper on the actual Active as mqm. Provide the observed channel, source address, client user and certificate DNs from the same failed connection (no passwords):

```bash
sudo -u mqm python3 acceptance/mqweb-chlauth-diagnose.py \
  --qm "$QM" --channel "$WEB_CHANNEL" --source-ip "$SOURCE_IP" \
  --client-user "$CLIENT_USER" --peer-dn "$PEER_DN" --issuer-dn "$ISSUER_DN"
```

If no client certificate was presented, omit both DN flags. The helper issues only DISPLAY queries, reports selected attributes and error codes, never changes CHLAUTH. Run again with the actual expected nonprivileged bridge identity after a reviewed correction. A simulation of a rule is not a successful MQ Web login.

## RC6 additive enrollment for newly provisioned QMs (source candidate)

Use `bin/add-qm-web.sh` after the isolated add-QM and application provisioning workflows
have completed. This is **the official IBM MQ Console**, not a new dashboard. It registers
only an approved new QM on all three existing mqweb backends. It reuses the original
registration helper, the original encrypted Vault, and the per-QM derived JKS password.
The client-side CCDT contains all three DNS endpoints in stable inventory alias order;
it does not change just because the Active moves. It does not configure or use MQ channel
username/password authentication. Browser authentication is unchanged.

The approved add-QM application workflow creates the per-QM `FOURVM.WEB.SVRCONN` bridge channel, deny-by-default CHLAUTH mappings and minimum bridge OAM from the existing templates. The base installation creates the three non-privileged bridge OS identities (`mqrweb1/2/3`) once on all MQ nodes; they are reused, not manually created per QM. JKS creation, local private-key generation, CSR collection, signed-certificate import and alias verification are automated by the staged `bin/add-qm-web-pki.sh` workflow below. The external CA must still approve/sign the three CSRs and supply the public trust certificates; no private key leaves its MQ node. The separate CMS trust addition and final Web preflight remain required before `add-qm-web.sh apply`. It does not repair or adopt arbitrary manual runtime QMs (including an existing failing FRA_FDCS), and no production or live MQ connection has been tested. Do not copy one peer's keystore identity or global remote encryption key to another node. Keep the application and web-management channels independent.

### Automated node-local JKS workflow

Run this only after the new QM is provisioned, the application bridge and OAM stage is complete, and the original encrypted Vault is available. The workflow is staged because the organization-controlled CA signing step must remain an explicit approval boundary.

1. Generate a unique RSA-3072 private key and CSR on each MQ node. Private keys remain in that node's client.jks; only public CSRs are fetched to the controller.

```bash
bash bin/add-qm-web-pki.sh prepare "$INV" "$ADD" "$WEB" --ask-pass --ask-become-pass
```

The public CSRs are collected under the immutable Web state directory: csr/<inventory-host>.csr. The prepare command requires both add-QM and Web approvals but does not require the future leaf fingerprints; it uses temporary, non-persisted placeholders for planning only. Send each CSR to the approved PKI team. The issued client certificate must have the exact expected bridge CN (mqrweb1, mqrweb2, or mqrweb3), clientAuth EKU, approved key usage, and a chain to the dedicated remote-admin CA. Do not send private keys.

2. Place only the signed public material in the Web state bundle, preserving these exact names:

- bundle/ca/remote-admin-<QM>.crt — dedicated remote-admin CA.
- bundle/issued/<inventory-host>.crt — signed leaf corresponding to that node's CSR.
- bundle/ca/application-server-<QM>.crt — application server CA used by the remote truststore.

3. Update the private Web request's SHA-256 DER pins to the actual approved CA and leaf certificates. Then import the signed material into the node-local JKS stores:

```bash
bash bin/add-qm-web-pki.sh import "$INV" "$ADD" "$WEB" --ask-pass --ask-become-pass
```

Before any MQ node is modified, the controller validates the remote-admin CA constraints and pin, all three CSR signatures and exact expected subjects, each issued leaf's issuer, validity, clientAuth EKU, key usage, public-key match to its CSR, uniqueness and configured SHA-256 pin. The import stage refuses missing files, symlinks, partial stores and an already-existing truststore rather than overwriting it. It imports the leaf into the existing CSR key entry (remote-console), the remote-admin CA as site-ca, and the application server CA into trust.jks as server-ca; it then checks the expected aliases. The existing per-node Vault-derived password convention is used without exposing the password in arguments or logs.

4. On the new QM's three local CMS repositories, add the approved remote-admin CA under the documented remote-ca label using the existing controlled CMS procedure below. Do not change the application identity, existing CA labels, global mqweb remoteKeyfile, or any other QM. Run the normal read-only PKI/Web preflight and then the additive registration workflow:

```bash
bash bin/add-qm-web.sh plan "$INV" "$ADD" "$WEB"
bash bin/add-qm-web.sh apply "$INV" "$ADD" "$WEB" --ask-pass --ask-become-pass
bash bin/add-qm-web.sh verify "$INV" "$ADD" "$WEB" --ask-pass --ask-become-pass
```

If a stage is interrupted, preserve the node-local JKS, CSR, controller state and signed bundle. prepare can re-fetch an existing CSR when the matching JKS/CSR pair is intact. import deliberately refuses an existing trust.jks; inspect and verify a partially imported store before deciding on a separately reviewed recovery. Never delete or regenerate a private key to clear an error. A successful JKS import is not proof of TLS authentication or browser login.

### Prerequisites (read-only verification, no security bypass)

- Preserve the original immutable private inventory and add request from the completed
  add-QM workflow; require the three-node application checkpoint and a healthy listener
  on the elected Active. This enrollment only supports the existing approved developer
  lab layout, not arbitrary commercial deployment layouts.
- Use three separate bridge users already created by the original installation:
  `mqrweb1`, `mqrweb2`, `mqrweb3` corresponding to the sorted MQ-node aliases. Each has
  only its private primary group and is locked/noninteractive. No privileged group
  membership or shared MQ account password.
- PKI team must issue three distinct clientAuth leaves, exact CN matching each bridge
  identity, from one separate remote-admin CA with a simple CN-only subject. Use the
  original per-host Vault-derived JKS password convention from the remote-csr and
  remote-receive tasks, with independent client private keys generated locally, never
  transferred off-node. Existing JKS stores must reside under
  `/var/mqm/web/installations/Installation1/servers/mqweb/fourvm-security/remote/<QM>/`
  with aliases `remote-console` (client private key), `site-ca` (remote-admin CA), and
  `server-ca` (application server truststore). Certificate validity must exceed 30 days.
  The original `remote-key` must be protected and already configured as mqweb's
  `remoteKeyfile` on each host. Do not change global key configuration during enrollment.
- The target new QM's `ssl/application/keystore.kdb` must contain the separate application
  server CA, application client CA and remote-admin CA under `site-ca`, `client-ca`,
  `remote-ca`, and the local identity `qm-application`. Verify all signed leaves, key
  separation, CA constraints, SAN and EKU during approved PKI onboarding; the enrollment
  checks public fingerprints and expiry but does not replace organizational PKI review.
- Use a new dedicated SVRCONN with `SSLCIPH(ANY_TLS12)`, `SSLCAUTH(REQUIRED)`,
  `MCAUSER(nobody)`, an exact deny-all ADDRESSMAP and three exact SSLPEERMAPs for
  CN=mqrweb1/2/3 using the approved remote-admin issuer. Keep the global
  `BLOCKUSER(*MQADMIN)` protection and CHLAUTH enabled. Only use certificate-only
  authentication if the existing IDPWOS CONNAUTH is OPTIONAL or REQDADM with
  `CHCKCLNT(ASQMGR)` on the specific mappings; no CONNAUTH changes are automated.
  Follow the reference `templates/application.mqsc.j2` and `tasks/remote-oam.yml` for
  approved policy, but never replay the entire initial deployment against a live QM.
  Bridge OAM and user-specific role policies need explicit separate security approval
  (especially altusr and admin command access); the verifier checks the documented
  bridge prerequisites, not every possible effective authority or final web-user role.
- Copy only the public approved SHA256 DER certificate fingerprints into the web request
  and point it to the original encrypted Vault file. Both application CA pins must match
  the immutable application plan. Never put credential values in the web request.
  Obtain a public certificate fingerprint using
  `openssl x509 -in CERT.crt -noout -fingerprint -sha256` and normalize to lowercase hex
  without colons. Replace **every** example value and node alias before execution.
  Use an exclusive change window across controllers/operators.

```bash
# From the repository root in the existing controller virtual environment.
cp -n add-qm-web.example.yml "$WEB_CONFIG"
chmod 600 "$WEB_CONFIG"
# Fill the approved pins, node aliases, issuer and original encrypted vault_file.
bash bin/add-qm-web.sh plan "$INV" "$ADD" "$WEB_CONFIG"
# After security/preflight approval, set authorize_web: true.
bash bin/add-qm-web.sh apply "$INV" "$ADD" "$WEB_CONFIG" --ask-pass --ask-become-pass
bash bin/add-qm-web.sh verify "$INV" "$ADD" "$WEB_CONFIG" --ask-pass --ask-become-pass
```

All hostname, certificate and shared-key checks run before registration. The controller
validates the CCDT against the existing application workflow's three identical installed MQ
schemas, checks each live schema's hash, and writes immutable plan/CCDT artifacts below the
new QM's private add-state directory. It verifies all three node views of HA health,
per-node JKS/CMS public fingerprints, and the Active's certificate-only channel and OAM.
It checks each existing remote definition before writing; an alternate unique name for the
same QM, stored MQ login credentials, duplicate records, or CCDT drift is a conflict, not
an instruction to delete or overwrite. A pre-existing exact definition is preserved.
The helper supplies passwords interactively from the Vault via private stdin and a no-echo
terminal, not command-line arguments. All checks use local vendor commands with timeouts
and an Ansible TCP reachability probe. The enrollment uses a controller-local common
operation lock; it is not distributed synchronization.

Only missing registrations are added. No automatic mqweb restart is required by this
workflow; IBM documents that a newly registered remote QM appears when the remote list
is refreshed. No global setting, queue object, operating system identity, application
listener or application channel is modified by this workflow. If registration was
interrupted, rerun with the original immutable inputs: complete matching definitions
are skipped, absent definitions are added, and ambiguous state stops. Do not manually
reset `remoteqmgrs.json`, change `remoteKeyfile`, delete records, or assume successful
credential encryption on conflicting readback. Inspect only sanitized diagnostic codes
using the approved incident procedure.

### What the result means / acceptance gate

`discovery: synchronized`, `registration: readback_verified` and
`tcp_listener: reachable` are independent checks. They do **not** prove successful
authenticated MQ connections; the output deliberately reports
`authenticated_console_connection: not_verified`. Do not substitute the admin REST
gateway for this check: it has a different MQ data path. Before production acceptance,
refresh the remote list and use the exact <QM>-remote identifier on every backend
(through normal approved TLS and without relaxing NGINX/host security). Exercise all
Web roles, open the target QM objects, test authorized and unauthorized lab actions,
and correlate the exact client source, SSL subject/issuer and MCAUSER on the active
SVRCONN with DISPLAY CHSTATUS and the MQWB/AMQ logs. Re-test after a controlled isolated
lab failover and verify the original CCDT works without re-registration.

Official references:
- [IBM MQ 10: adding a remote QM from the command line](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=mcarqm-adding-remote-queue-manager-mq-console-from-command-line)
- [IBM MQ 10: mqweb properties and remoteKeyfile](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-setmqweb-properties-set-mqweb-server-configuration-properties)
- [IBM MQ 10: CHLAUTH and CONNAUTH interaction](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=records-interaction-chlauth-connauth)
- [IBM MQ 9.4: remote Console user authorizations (review against exact 10.0.x installation)](https://www.ibm.com/docs/en/ibm-mq/9.4.x?topic=mcarqm-authorizing-users-administer-remote-queue-managers-in-mq-console)

### Scoped preparation commands for the dedicated web bridge (new isolated QM only)

The commands below are **separately approved prerequisites**, not part of the automatic
registration. Do not execute on existing production QMs or replay the initial deployment.
Use the local existing bridge identity appropriate to each node (sorted aliases as above).
Keep all three new-QM application endpoints inaccessible to business traffic until this is
finished and validated; confirm external access isolation and that no application or admin
TLS channels are in use. IBM documents that refreshing SSL security can stop/restart TLS
channels; if unable to prove the new QM is isolated, stop and obtain a dedicated maintenance
window. Never refresh SSL globally or touch existing QMs.

On each of the three nodes, generate its unique private key/CSR locally:

```bash
sudo -iu mqm
MQBIN=/opt/mqm/bin
QM=QM02                        # replace only with the approved new QM
BRIDGE=mqrweb1                  # mqrweb2/mqrweb3 on their respective nodes
DIR=/var/mqm/web/installations/Installation1/servers/mqweb/fourvm-security/remote/$QM
umask 077
# Stop if the directory or any certificate store already exists. Never regenerate over existing files.
test ! -e "$DIR" && test ! -L "$DIR" || exit 1
mkdir -m 700 -- "$DIR"
# Supply the existing per-node Vault-derived SHA256 password, not an MQ account password.
read -rsp 'Derived JKS password: ' FOURVM_JKS; printf '\n'
export FOURVM_JKS
"$MQBIN/runmqktool" -genkeypair -alias remote-console -keyalg RSA -keysize 3072 \
  -sigalg SHA256withRSA -dname "CN=$BRIDGE" -storetype JKS -keystore "$DIR/client.jks" \
  -storepass:env FOURVM_JKS -keypass:env FOURVM_JKS
"$MQBIN/runmqktool" -certreq -alias remote-console -keystore "$DIR/client.jks" \
  -storepass:env FOURVM_JKS -file "$DIR/request.csr"
unset FOURVM_JKS
```

Send only the public CSR to the approved PKI process and request a direct-root,
clientAuth-only signed certificate matching the exact CN. Verify the approved CA
and leaf fingerprints, chain and CSR key match before import. Place public
`remote-ca.crt`, `leaf.crt` and `server-ca.crt` in the protected directory from approved
sources. On the same node, using its original JKS password:

```bash
read -rsp 'Derived JKS password: ' FOURVM_JKS; printf '\n'
export FOURVM_JKS
"$MQBIN/runmqktool" -importcert -noprompt -alias site-ca -file "$DIR/remote-ca.crt" \
  -storetype JKS -keystore "$DIR/client.jks" -storepass:env FOURVM_JKS
"$MQBIN/runmqktool" -importcert -noprompt -alias remote-console -file "$DIR/leaf.crt" \
  -storetype JKS -keystore "$DIR/client.jks" -storepass:env FOURVM_JKS
# A new truststore only; do not overwrite any existing truststore.
test ! -e "$DIR/trust.jks" && test ! -L "$DIR/trust.jks" || exit 1
"$MQBIN/runmqktool" -importcert -noprompt -alias server-ca -file "$DIR/server-ca.crt" \
  -storetype JKS -keystore "$DIR/trust.jks" -storepass:env FOURVM_JKS
unset FOURVM_JKS
```

On each isolated new-QM instance, after verifying the existing server CMS trust state
and that label `remote-ca` is absent, add only that authorized public remote-admin CA:

```bash
"$MQBIN/runmqakm" -cert -add \
  -db "/var/mqm/qmgrs/$QM/ssl/application/keystore.kdb" -stashed \
  -label remote-ca -file "$DIR/remote-ca.crt" -format ascii
```

If the label exists, compare its exported public SHA256 DER fingerprint instead;
stop on mismatch. No CA/private key replacement. On the agreed current Active of this
new QM only, after verified isolation, create the dedicated channel and deny-by-default
rules using the explicit example below. Replace the issuer with the independently verified
exact simple CA DN. Do not use REPLACE to overwrite any existing web channel or TLS
mapping. Validate existing objects first and stop if present or if quorum is degraded.

```text
DISPLAY QMGR CHLAUTH CONNAUTH SSLKEYR CERTLABL
DISPLAY CHANNEL('FOURVM.WEB.SVRCONN') ALL
DISPLAY CHLAUTH(*) ALL
DEFINE CHANNEL('FOURVM.WEB.SVRCONN') CHLTYPE(SVRCONN) TRPTYPE(TCP) SSLCIPH('ANY_TLS12') SSLCAUTH(REQUIRED) MCAUSER('nobody')
SET CHLAUTH('FOURVM.WEB.SVRCONN') TYPE(ADDRESSMAP) ADDRESS('*') USERSRC(NOACCESS) ACTION(ADD)
SET CHLAUTH('FOURVM.WEB.SVRCONN') TYPE(SSLPEERMAP) SSLPEER('CN=mqrweb1') SSLCERTI('CN=FourVM remote-admin-QM02') USERSRC(MAP) MCAUSER('mqrweb1') CHCKCLNT(ASQMGR) ACTION(ADD)
SET CHLAUTH('FOURVM.WEB.SVRCONN') TYPE(SSLPEERMAP) SSLPEER('CN=mqrweb2') SSLCERTI('CN=FourVM remote-admin-QM02') USERSRC(MAP) MCAUSER('mqrweb2') CHCKCLNT(ASQMGR) ACTION(ADD)
SET CHLAUTH('FOURVM.WEB.SVRCONN') TYPE(SSLPEERMAP) SSLPEER('CN=mqrweb3') SSLCERTI('CN=FourVM remote-admin-QM02') USERSRC(MAP) MCAUSER('mqrweb3') CHCKCLNT(ASQMGR) ACTION(ADD)
```

A security administrator must grant approved OAM to the existing dedicated bridge
identities; no new OS identity per QM is necessary. For each of mqrweb1/2/3, these
are the existing candidate's documented bridge permission prerequisites (scope only
to the new QM, review against organizational policies and IBM role requirements):

```bash
for BRIDGE in mqrweb1 mqrweb2 mqrweb3; do
  "$MQBIN/setmqaut" -m "$QM" -p "$BRIDGE" -t qmgr +inq +setall +dsp +connect +altusr
  "$MQBIN/setmqaut" -m "$QM" -p "$BRIDGE" -t topic -n SYSTEM.ADMIN.TOPIC +sub +dsp
  "$MQBIN/setmqaut" -m "$QM" -p "$BRIDGE" -t queue -n SYSTEM.REST.REPLY.QUEUE +put +get +browse +inq
  "$MQBIN/setmqaut" -m "$QM" -p "$BRIDGE" -t queue -n SYSTEM.ADMIN.COMMAND.QUEUE +put +setall
  "$MQBIN/setmqaut" -m "$QM" -p "$BRIDGE" -t queue -n SYSTEM.REST.REPLY.QUEUE.TZ +crt +inq +dlt
done
```

Review exact bridge and MQWebUser OAM including application object access separately.
Only in the approved isolated new-QM maintenance window, use the vendor TLS reload
procedure for that QM and recheck all three Native HA views. Then run the automatic
registration workflow and perform authenticated Console acceptance above. No automatic
grant, TLS refresh, or bridge provisioning is performed by `bin/add-qm-web.sh`.


## RC7 automatic reconciliation

An approved `add-qm-web` apply requires RC7 autodiscovery to be enabled and active on all three nodes and a fresh Native HA observation before any registration mutation. After preflight and remote-registration readback, it installs a node-scoped policy and host-bound systemd credential. A per-QM timer rechecks Native HA health and the exact remote definition every five minutes. It adds only a missing registration; it never overwrites or deletes an existing definition. See [AUTO-DISCOVERY.md](AUTO-DISCOVERY.md) for credential handling, prerequisites, verification and rollback.
