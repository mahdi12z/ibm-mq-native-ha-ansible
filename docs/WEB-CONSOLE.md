# Web console and remote queue managers

Browse `https://<nginx_public_fqdn>:<nginx_https_port>/ibmmq/console/` (omit :443 if default). Import independently verified public frontend CA to approved client trust store, never private CA key. Authenticate using authorized account from encrypted Vault. Test all three remote connections and role enforcement. NGINX routes with client-IP affinity; TLS re-encrypted and backend verified using common inventory SAN. Web sessions may require login after backend failover. Central proxy is a web SPOF; MQ app path remains direct.

Remote console: generated separate client JKS and server truststore per QM per node, separate CCDT, matching `remoteKeyfile`; registration uses private PTY, two interactive passwords, bare absolute CCDT path, validates stored fields without logging secrets, accepts visibility `console` or `['console']`, refuses conflicting definitions. Fresh deploy starts mqweb, registers then restarts only mqweb sequentially. `verify` checks readback again. Registration success is not UI login or authorization proof.

```bash
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
```

Frontend test includes normal DNS resolution, CA and hostname, wrong Host/SNI and IP-only rejection. Backend checks from NGINX to each MQ node use the separate backend trust root. For UI acceptance test login/logout, redirect URLs, CSRF, read-only and regular roles, authorized object action on test queue, and denial of unauthorized action. See IBM MQ 10 docs: https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=mccr-setmqweb-remote-set-mqweb-server-remote-queue-manager-configuration and https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-setmqweb-properties-set-mqweb-server-configuration-properties.

## Remote connection failure investigation (read-only)

The observed manual-lab failure combined MQWB2025E/MQRC2538 and AMQ9776E with a privileged client/mapped identity. This is not proof of a Native HA problem. Do not disable CHLAUTH, remove BLOCKUSER protections, allow privileged MCAUSER, change existing app channels or weaken TLS/CONNAUTH to make console login work. Determine the actual remote channel, source address, client user, presented certificate subject/issuer, active QM and listener. Compare configured remote CCDT, client JKS and trust JKS against the approved dedicated remote-admin trust plan; never print passwords or private keys. On the Active, inspect DISPLAY QMGR CHLAUTH CONNAUTH SSLKEYR CERTLABL, DISPLAY CHANNEL(<approved-web-channel>) ALL, DISPLAY CHLAUTH(<approved-web-channel>) ALL and DISPLAY CHSTATUS for the exact channel. Use the IBM DISPLAY CHLAUTH MATCH(RUNCHECK) documentation with the actual observed source and TLS subject/issuer; do not guess the mapping. Correlate MQWB/AMQ codes with the same connection attempt. Verify the mapped nonprivileged dedicated bridge identity and its approved OAM, and run all three real Web Console role tests. The new isolated app workflow does not provision this bridge; a separately approved remote console change with separate trust and live evidence remains required.

Use the new sanitized diagnostic helper on the actual Active as mqm. Provide the observed channel, source address, client user and certificate DNs from the same failed connection (no passwords):

```bash
sudo -u mqm python3 acceptance/mqweb-chlauth-diagnose.py \
  --qm "$QM" --channel "$WEB_CHANNEL" --source-ip "$SOURCE_IP" \
  --client-user "$CLIENT_USER" --peer-dn "$PEER_DN" --issuer-dn "$ISSUER_DN"
```

If no client certificate was presented, omit both DN flags. The helper issues only DISPLAY queries, reports selected attributes and error codes, never changes CHLAUTH. Run again with the actual expected nonprivileged bridge identity after a reviewed correction. A simulation of a rule is not a successful MQ Web login.
