# Changelog

## Unreleased

- Issue all private lab roots and signed endpoint certificates for ten calendar years. Keep validation compatible with existing shorter-lived deployments.

## 1.0.0-rc.2

- Based on the supplied 61-file integrity-verified integration bundle, including the revised safe media archive parser and tests.
- Generalized Stage24C PTY helper with bounded two-password input, absolute CCDT path, console-list readback, exact identifier matching, config path and keyfile parameters, post-start readback, and sequential web-only restart. Previous lab-only recovery excluded.
- Standalone inventory/example inputs, encrypted credential generation, dependency and controller paths, stronger validation and no old environment addresses in reusable logic.
- Added portable health, backend TLS/frontend DNS, policy and native client tests, controlled web/native failover and reboot commands. Added schema validation against actual installed IBM CCDT schema.
- Added English runbooks, private-repository publication instructions, CI source checks, and baseline secret scanning. RC2 is not certified; no new VM contacted.
