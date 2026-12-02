# Web console and remote queue managers

Browse `https://<nginx_public_fqdn>:<nginx_https_port>/ibmmq/console/` (omit :443 if default). Import independently verified public frontend CA to approved client trust store, never private CA key. Authenticate using authorized account from encrypted Vault. Test all three remote connections and role enforcement. NGINX routes with client-IP affinity; TLS re-encrypted and backend verified using common inventory SAN. Web sessions may require login after backend failover. Central proxy is a web SPOF; MQ app path remains direct.

Remote console: generated separate client JKS and server truststore per QM per node, separate CCDT, matching `remoteKeyfile`; registration uses private PTY, two interactive passwords, bare absolute CCDT path, validates stored fields without logging secrets, accepts visibility `console` or `['console']`, refuses conflicting definitions. Fresh deploy starts mqweb, registers then restarts only mqweb sequentially. `verify` checks readback again. Registration success is not UI login or authorization proof.

```bash
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
```

Frontend test includes normal DNS resolution, CA and hostname, wrong Host/SNI and IP-only rejection. Backend checks from NGINX to each MQ node use the separate backend trust root. For UI acceptance test login/logout, redirect URLs, CSRF, read-only and regular roles, authorized object action on test queue, and denial of unauthorized action. See IBM MQ 10 docs: https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=mccr-setmqweb-remote-set-mqweb-server-remote-queue-manager-configuration and https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-setmqweb-properties-set-mqweb-server-configuration-properties.
