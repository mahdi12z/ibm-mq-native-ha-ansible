# RC7 Approved Scope

This document is the authoritative scope boundary for `feature/rc7-production-multi-qm`.
It does not claim that every item below is implemented or runtime-validated.

## Approved requirements

1. Correct all defects identified during the RC6 installation and validation.
2. Support 27 or more Queue Managers, subject to measured host, storage, network and MQ limits.
3. Create new Queue Managers through configuration and supported automation without editing Ansible playbooks for each QM.
4. Discover configured and newly created QMs and manage each QM independently.
5. Automatically enroll new QMs in the existing monitoring deployment.
6. Automatically register approved QMs in the official IBM MQ Web Console.
7. Detect the Active/Replica role independently for each QM on each node.
8. Resolve Web Console connection/authentication failures generically; do not special-case FRA_FDCS.
9. Complete the Web Console mTLS, certificate, JKS and credential prerequisites using environment-specific inputs.
10. Perform and validate failover of one QM without stopping or disrupting unrelated QMs.
11. Preserve verified RC6 behavior and support offline target environments.
12. Complete automated tests, lab integration tests, security review, operational documentation and release qualification.

## Explicitly out of scope as independent features

Do not introduce standalone products or subsystems for:

- QM Lifecycle Manager
- Declarative Configuration Engine
- Dynamic Port Allocator
- Resource Isolation
- Certificate Automation as a separate platform
- Credential Rotation
- HA Health Engine
- Generic Automatic Reconciliation Engine
- Distributed Lock / distributed coordination
- Audit Trail
- Capacity Manager
- Disaster Recovery Readiness
- Backup and Restore

The existing workflow may use small internal safeguards required by an approved requirement (for example deterministic port selection in the bulk-QM manifest, local process locking, certificate validation, and local HA health checks). Such implementation details must remain narrowly scoped and must not grow into the excluded independent features above.

## Engineering constraints

- No environment-specific hardcoding of QM names, node names, IPs, DNS names, ports, installation paths, data roots, credentials, CA subjects or certificate fingerprints.
- All environment-dependent values must come from validated inventory or private configuration. Secrets remain outside Git and are supplied through Vault/systemd credentials or approved secret handling.
- Preserve the original single-QM workflow and existing data. Do not silently adopt or overwrite an existing QM, channel, Web Console remote definition, key or certificate.
- Use staged, resumable workflows around external CA signing. A PKI pause must be reported as pending, never as success.
- A green source CI run is not proof of IBM MQ runtime compatibility, authenticated Web Console access, HA failover behavior or 27-QM production capacity.

## Release gates

RC7 must not be labelled Production Ready until all 12 approved requirements have implementation evidence, automated test evidence and the applicable three-node lab/runtime acceptance evidence. The exact outstanding gates are maintained in `RC7-VALIDATION.md`.
