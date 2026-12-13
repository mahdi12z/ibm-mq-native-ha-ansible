# Application client handover

Application traffic uses the three inventory-defined DNS endpoints in each generated QM CCDT, not NGINX. `mq_client_connection_host` is the DNS FQDN per MQ node; `ansible_host` remains the SSH/management IP and `replication_address` remains the Native HA replication endpoint. Ensure all three DNS names resolve from application hosts before distributing the CCDT. Give developer the QM name, queue name, `FOURVM.APP.SVRCONN`, the generated `<QM>.ccdt.json`, application-server CA, assigned client certificate and securely enrolled private key. Do not give remote-console or CA signing keys, other users' credentials, or backend/web certificates. Clients must use IBM-compatible library, `ANY_TLS12`, select the approved client certificate label, enable supported automatic reconnect and handle retry/duplicate semantics. Validate server certificate chain; for stronger endpoint identity constraints configure approved MQ SSL peer identity controls and test with client owner. Never disable verification.

The installer issues PEM client key/cert; CMS/JKS/PKCS12 enrollment is client-side work. Example Linux client using IBM MQ client + samples: create a dedicated restricted client directory and OS identity matching approved CN. Receive only assigned cert/key and server CA. Convert to approved CMS key repository using reviewed IBM tooling and prompt-protected credentials, select a local certificate label and set `MQCERTLABL` to that label. MQ maps the certificate subject DN to the authorized server principal. The Linux client account name can differ. Use certificate/key handling per your client's IBM docs; do not pass passwords in argv or copy a controller CA key. The resulting directory contains `ccdt.json`, `keystore.kdb`, `keystore.sth`, `server-ca.crt`, owned by client user and restricted. Sample env (replace via interactive inputs):

```bash
read -r -p 'IBM MQ client installation root: ' CLIENT_MQ_ROOT
read -r -p 'Absolute client repository: ' CLIENT_DIR
source "$CLIENT_MQ_ROOT/bin/setmqenv" -s
read -r -p 'Certificate label: ' CLIENT_LABEL
read -r -p 'QM name: ' QM
read -r -p 'Dedicated test queue: ' QUEUE
export MQCCDTURL="file://$CLIENT_DIR/ccdt.json"
export MQSSLKEYR="$CLIENT_DIR/keystore"
export MQCERTLABL="$CLIENT_LABEL"
# As the dedicated client user, with approved sample installation:
"$CLIENT_MQ_ROOT/samp/bin/amqsputc" "$QUEUE" "$QM"
"$CLIENT_MQ_ROOT/samp/bin/amqsgetc" "$QUEUE" "$QM"
```

Use only a dedicated empty test queue and unique non-sensitive test message; never consume business messages. Actual persistent-message and reconnect test required. For negative probes, `bin/run security` first verifies an idle queue and policy. On a prepared isolated client as root (not in app runtime):

```bash
read -r -p 'Approved local client OS identity: ' CLIENT_USER
python3 acceptance/security.py --repo "$CLIENT_DIR" --user "$CLIENT_USER" \
  --certificate-label "$CLIENT_LABEL" --mq-install-path "$CLIENT_MQ_ROOT" \
  --qm "$QM" --queue "$QUEUE" --isolated-lab
```

Define `CLIENT_USER` as the approved unprivileged OS identity. Script tests empty-input MQOPEN, admin-queue denial, application cert on remote channel, missing/untrusted client certificates, and positive post-control. 2059/2397 alone are inconclusive; correlate server TLS logs and verify wrong-DN test separately. No credentials printed, no test messages intentionally written. Actual client enrollment and native probes have not run in packaging sandbox. Validate exact IBM CCDT schema during deployment; application reconnect still depends on client settings.

## Move an existing client identity to a new host

1. Install the approved IBM MQ client and required samples, or the approved runtime library for your application, on the replacement host. Set the installation and repository paths locally. Give the service account read access only to its own client material.
2. Transfer the application CCDT and application-server CA. Restore the authorized identity's CMS repository and stash from encrypted backup, or enroll the assigned certificate and private key in the new client's repository format. Verify the CA fingerprint through the approved channel. Only the assigned identity's private key is needed.
3. Set the local repository path and label. Keep the assigned certificate subject DN and the QM/channel contract. Verify the new host can resolve and reach all three DNS endpoints listed in the application CCDT. For a different operating system or client library, map these inputs into that library's repository and reconnect configuration.
4. Run the positive test against the empty test queue and check that the new client can reconnect after a separately approved failover. Switch application traffic after successful verification. Retire access from the old host and handle identity revocation or rotation according to the agreed policy.
