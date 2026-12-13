# Changelog

## 1.0.0-rc.4 — DNS CCDT and Native HA monitoring integration candidate

- Require a unique per-MQ-node `mq_client_connection_host` DNS FQDN and generate application/web CCDTs with DNS endpoints rather than management IPs. SSH and Native HA replication addresses remain separate.
- Add unified Native HA monitoring v2 reconciliation, HTTP service discovery, per-QM Active-only exporters, a persistent loopback port ledger and Ansible deployment.
- Treat the observed local `Ended preemptively` plus `ROLE(Unknown)`/`QUORUM(0/3)` state as non-running and non-active; stop the local exporter and continue reconciliation for other healthy QMs. Other unknown states remain fail-closed.
- Add source-restricted NGINX `stub_status`, Prometheus HTTP service-discovery job generation, DNS-advertised scrape targets and offline Node Exporter package collection.
- Apply `mqmetrics` OAM only to Queue Managers explicitly approved in private inventory; discovery does not grant authorization to arbitrary QMs.
- Keep the unresolved `FRA_FDCS` mqweb Remote Console connection issue unchanged; no web fix is claimed.

Validation: 10 new mocked Python tests are included. Full repository tests and Ansible syntax checks must pass in GitHub Actions. Live MQ OAM, installed exporter compatibility, Prometheus runtime configuration, NGINX reload and Native HA failover remain pending target-environment acceptance.

## 1.0.0-rc.3 — offline and recovery candidate

- Issue all private lab roots and signed endpoint certificates for ten calendar years. Keep validation compatible with existing shorter-lived deployments.

- Target-aware offline APT collection, private local package index, package-only MQ adoption and primary reconciliation.
- Remove mandatory source SHA256 gate; preserve IBM media, DEB and PKI checks.
- Reuse original State and Vault for supported deployment checkpoints, preserve registered remote definitions and CCDT, conditional mqweb restart and NGINX reload.
- Add explicit frontend DNS/TLS diagnostics and safe recovery boundaries. Runtime qualification on disposable four-VM lab remains required.

## 1.0.0-rc.2

- Based on the supplied 61-file integrity-verified integration bundle, including the revised safe media archive parser and tests.
- Generalized Stage24C PTY helper with bounded two-password input, absolute CCDT path, console-list readback, exact identifier matching, config path and keyfile parameters, post-start readback, and sequential web-only restart. Previous lab-only recovery excluded.
- Standalone inventory/example inputs, encrypted credential generation, dependency and controller paths, stronger validation and no old environment addresses in reusable logic.
- Added portable health, backend TLS/frontend DNS, policy and native client tests, controlled web/native failover and reboot commands. Added schema validation against actual installed IBM CCDT schema.
- Added English runbooks, private-repository publication instructions, CI source checks, and baseline secret scanning. RC2 is not certified; no new VM contacted.
