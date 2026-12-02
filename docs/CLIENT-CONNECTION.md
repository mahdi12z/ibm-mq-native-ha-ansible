# Application client handover

Application traffic uses the configured three MQ listener endpoints, not NGINX. Give developer the QM name, queue name, `FOURVM.APP.SVRCONN`, the generated `<QM>.ccdt.json`, application-server CA, assigned client certificate and securely enrolled private key. Do not give remote-console or CA signing keys, other users' credentials, or backend/web certificates. Clients must use IBM-compatible library, `ANY_TLS12`, select the approved client certificate label, enable supported automatic reconnect and handle retry/duplicate semantics. Validate server certificate chain; for stronger endpoint identity constraints configure approved MQ SSL peer identity controls and test with client owner. Never disable verification.

The installer issues PEM client key/cert; CMS/JKS/PKCS12 enrollment is client-side work. Example Linux client using IBM MQ client + samples: create a dedicated restricted client directory and OS identity matching approved CN. Receive only assigned cert/key and server CA. Convert to approved CMS key repository using reviewed IBM tooling and prompt-protected credentials, label equal to the authorized identity. Use certificate/key handling per your client's IBM docs; do not pass passwords in argv or copy a controller CA key. The resulting directory contains `ccdt.json`, `keystore.kdb`, `keystore.sth`, `server-ca.crt`, owned by client user and restricted. Sample env (replace via interactive inputs):

```bash
read -r -p 'Absolute client repository: ' CLIENT_DIR
read -r -p 'Certificate label: ' CLIENT_LABEL
read -r -p 'QM name: ' QM
read -r -p 'Dedicated test queue: ' QUEUE
export MQCCDTURL="file://$CLIENT_DIR/ccdt.json"
export MQSSLKEYR="$CLIENT_DIR/keystore"
export MQCERTLABL="$CLIENT_LABEL"
# As the dedicated client user, with approved sample installation:
/opt/mqm/samp/bin/amqsputc "$QUEUE" "$QM"
/opt/mqm/samp/bin/amqsgetc "$QUEUE" "$QM"
```

Use only a dedicated empty test queue and unique non-sensitive test message; never consume business messages. Actual persistent-message and reconnect test required. For negative probes, `bin/run security` first verifies an idle queue and policy. On a prepared isolated client as root (not in app runtime):

```bash
read -r -p 'Approved local client OS identity: ' CLIENT_USER
python3 acceptance/security.py --repo "$CLIENT_DIR" --user "$CLIENT_USER" --qm "$QM" --queue "$QUEUE" --isolated-lab
```

Define `CLIENT_USER` as the approved unprivileged OS identity. Script tests empty-input MQOPEN, admin-queue denial, application cert on remote channel, missing/untrusted client certificates, and positive post-control. 2059/2397 alone are inconclusive; correlate server TLS logs and verify wrong-DN test separately. No credentials printed, no test messages intentionally written. Actual client enrollment and native probes have not run in packaging sandbox. Validate exact IBM CCDT schema during deployment; application reconnect still depends on client settings.
