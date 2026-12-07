# Changelog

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
