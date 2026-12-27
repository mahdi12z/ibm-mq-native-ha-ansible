# Add-QM application provisioning (retained in RC6 candidate)

This is a separate, explicitly approved operation for a newly created **isolated** Native HA QM. It does not configure existing QMs, change NGINX or register mqweb. The validated implementation profile remains the dedicated IBM MQ Developer lab; do not run disruptive acceptance in production. No live MQ command execution is claimed by CI.

## Inputs and sequence

The inventory must explicitly define `mq_install_path`, `mq_data_root` and
`mq_installation`; these values are not restricted to the default
`/opt/mqm`, `/var/mqm` or `Installation1` layout. The application runner
checks the registered installation with `dspmqinst`, then resolves the target
QM's `Name`, `Directory`, `Prefix` and `InstallationName` using
`dspmqinf`. It proceeds only when the registered installation path/name and
the QM prefix agree with the inventory. It derives the application keystore
and recovery paths from that verified QM data directory; it never guesses a
fallback path. A QM with an alternate per-manager prefix must be represented
by a separately supported inventory contract before enrollment.

1. Preserve the immutable original inventory used for add-QM. Configure a unique `mq_client_connection_host` DNS FQDN on every MQ node **before** creating the add plan. The exact DNS name must resolve to that node from all peers and application clients.
2. Run add-QM plan, prepare, external replication CA signing and activate. Verify 3/3 health. Use optional monitoring enrollment **before** exposing the application listener. Keep original state; review and promote the expanded inventory only after enrollment.
3. Copy `add-qm-application.example.yml` to a private 0600 request outside Git. Set explicit listener/channel names, business queue names/max depths, dedicated **new** OS client identities and the per-queue authorities (put/get/browse/inq only). Use independent, approved application server and client CA SHA-256 pins, separate from replication. The current candidate accepts a direct root with a simple CN-only application client CA subject. It rejects existing OS identity adoption, privileged users, system object names, wildcard grants and CA reuse.
4. Plan and approve:

```bash
read -r -p 'Private application request path: ' APP_CONFIG
cp -n add-qm-application.example.yml "$APP_CONFIG"
chmod 600 "$APP_CONFIG"
# Edit variables, CA pins; keep authorize_application false for plan.
bash bin/add-qm-app.sh plan "$INV" "$ADD" "$APP_CONFIG"
# After change approval set authorize_application: true.
bash bin/add-qm-app.sh prepare "$INV" "$ADD" "$APP_CONFIG" --ask-pass --ask-become-pass
```

Preparation checks all QMs, original add markers, all client DNS names and identity conflicts on all three nodes; it creates new locked, nologin, dedicated OS identities and unique application CMS server key/CSR per node. The wrapper fetches the public installed CCDT schemas from all three nodes. It does not open a listener.

## External CA signing

Create `state_dir/application/signed` with controller ownership and mode 0700. Use the approved external CA process, never place a CA private key in this repository or copy endpoint private keys between nodes.

- `server-ca.crt`: approved application server root, RSA >=3072, direct-root policy.
- `client-ca.crt`: separate approved application client root, exact simple CN-only subject.
- `server-<node>.crt`: issued from each public `application/csr/server-<node>.csr`. CN and sole DNS SAN equal the inventory client FQDN, EKU serverAuth, correct key usage and lifetime.
- `client-<identity>.crt`: public approved client certificate, CN exactly the identity, no other subject attributes or SANs, EKU clientAuth. The client generates and retains its own unique private key/CSR externally. Do not copy client private keys into the controller state.

CA and leaf signatures, fingerprints, trust-domain separation, CSR key matching, unique key material, EKU, SAN and lifetime are validated on the controller. Existing replication leaf keys cannot be reused. Server and client certificates follow the existing direct-root policy; qualify organization-specific CA chains/rotation separately.

```bash
bash bin/add-qm-app.sh activate "$INV" "$ADD" "$APP_CONFIG" --ask-pass --ask-become-pass
```

Activation validates the identical vendor CCDT schema and writes `state_dir/application/application.ccdt.json` without overwriting conflicting files. Imports and verifies all three application CMS stores before changing MQSC. Only the synchronized Active configures persistent local queues, mTLS SVRCONN, deny-by-default CHLAUTH, exact subject+issuer mappings, per-user dedicated group OAM and a manual listener. It refuses incompatible CONNAUTH instead of weakening it. After readback and SSL refresh, listener control is switched to QMGR and the listener is started. A failed post-start check attempts to disable/stop only that new listener on the still-verified Active. All original QMs are checked again. Do not treat successful MQSC readback as evidence of actual client auth; the external firewall must restrict the approved listener network before exposure.

The generated CCDT contains all three DNS endpoints and the approved channel name. Clients configure their own CMS/JKS with the approved application server CA and their own identity certificate/private key, select the appropriate certificate label and validate server identity according to the client library's supported TLS configuration. Keep server CA trust scoped to this QM. Distribute only the intended public CCDT and public CA plus the separately protected client credential using your approved process.

## Retry and recovery

- Repeated plan is read-only. Repeated prepare is allowed only at the identical complete pre-TLS checkpoint; existing CSR is fetched again. Do not adopt an unrelated account or QM.
- Repeated activate on a complete checkpoint revalidates CMS public certificates, identities, MQSC, OAM and the running listener; no DEFINE/ALTER or grants are repeated. An interrupted CMS import or object creation without a complete checkpoint is not automatically repaired. Mixed checkpoints stop. Preserve state, logs and keys; review before resuming.
- No automatic destructive rollback. Do not run original deploy/site.yml to add an application. Do not remove any existing QM, reset PKI or revoke unrelated permissions. If the controller disconnects after listener startup, recover using approved operator access and inspect the new listener before attempting anything else.

## Required live acceptance

Run in a dedicated idle lab with the exact installed MQ version and private config. Verify real DNS and cert chain on a separate client; test authorized PUT/GET and denied untrusted/no-cert/wrong-DN clients, denied admin command queue, denied ungranted queue. Confirm actual CHSTATUS SSLPEER, SSLCERTI and mapped nonprivileged MCAUSER from the active QM. Test persistent message survival during controlled failover and verify all QMs return to 3/3. See [production qualification checklist](PRODUCTION-QUALIFICATION.md). Source fixtures do not certify these operations.

Read-only application verification after successful activation:

```bash
bash bin/add-qm-app.sh verify "$INV" "$ADD" "$APP_CONFIG" --ask-pass --ask-become-pass
```

Application-aware lab acceptance uses the same original inventory and completed application config:

```bash
bash bin/add-qm-acceptance.sh health "$INV" "$ADD" --application-config "$APP_CONFIG" --ask-pass --ask-become-pass
bash bin/add-qm-acceptance.sh failover "$INV" "$ADD" --application-config "$APP_CONFIG" --ask-pass --ask-become-pass
bash bin/add-qm-acceptance.sh reboot "$INV" "$ADD" "$TARGET" --application-config "$APP_CONFIG" --ask-pass --ask-become-pass
```

The wrapper verifies the completed application checkpoint and actual TLS/OAM/listener state before and after the lab operation. It verifies the reserved application port listens only on the elected Active. This still does not prove message delivery or persistence; run the explicit client tests with a dedicated lab queue.

For serial multi-QM lifecycle orchestration with optional application/monitoring and remote Web registration, see [bulk provisioning](BULK-QUEUE-MANAGERS.md). Remote-admin certificate and security requirements remain distinct; do not use application CA or bypass CHLAUTH to repair Web Console.


## Web bridge provisioning for the approved QM

For the **initial deployment**, the application template defines the dedicated
Web bridge channel and exact deny-by-default CHLAUTH mappings, and
`tasks/remote-oam.yml` applies the approved minimum console authorities on the
verified Active. Bridge account names come from the approved inventory
identity contract, not the queue manager name.

For the **add-QM workflow**, `bin/add_qm_app_objects.py` only configures the
application channel, its application users/queues and listener. Remote-console
CA import into the application CMS, dedicated Web channel/CHLAUTH and approved
Web OAM must be separately provisioned and verified for this new QM before
`add-qm-web.sh` can register it. The Web stage verifies these prerequisites and
does not create them implicitly or relax access. Existing bridge identities and
certificates must match the immutable identity mapping. See
[WEB-CONSOLE.md](WEB-CONSOLE.md) and [STAGE10-INTEGRATION.md](STAGE10-INTEGRATION.md).

## Explicit reuse of a locked application identity

For approved shared application identities, add an optional
`reuse_existing_users` list to the private application request. Every entry
must also appear in `clients` with explicit queue permissions. The default
remains creation of new dedicated users. Reuse verifies the existing locked,
non-interactive system account and primary group on every node and never
creates or modifies that account. A missing or incompatible account stops
preparation. Review existing effective MQ authorities across all QMs before
approval. Sharing an identity increases the impact of credential compromise.
Application certificates must still satisfy the approved client CA and CN
policy. Retain client private keys at the client. Do not change an already
frozen request or checkpoint to enable reuse.


## Optional Linux OS password authentication

The default workflow remains mTLS. For a new QM, an explicit
`authentication: os_password` request can reuse approved existing restricted
OS identities and require MQCSP passwords over TLS. See
[OS application passwords](OS-APPLICATION-PASSWORDS.md) for prerequisites,
limitations, Web mTLS separation and live acceptance. Frozen plans cannot be
edited to change authentication mode.
