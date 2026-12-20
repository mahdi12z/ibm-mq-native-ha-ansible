# Changelog

## RC7 — unreleased engineering branch

- Forward inventory MQ paths to automated Web preflight and require the approved runtime fields.
- Serialize cooperating remote-registration writers on each node; busy timers retry without false success.
- Timestamp each discovery observation independently and isolate individual QM timeouts.
- Run the existing monitoring unit suites in CI and extend regression coverage with a 27-QM discovery fixture.
- Document explicit remaining three-node lab, PKI/JKS, authenticated Web, failover and capacity gates. No production release or version promotion is implied.

## 1.0.0-rc.6 — multi-QM engineering candidate

- Serial bulk plan/apply/resume and health validation, deterministic port
  allocation, immutable private checkpoints and optional per-QM monitoring,
  application and Web enrollment stages. External PKI/authorization gates remain.
- Additive IBM MQ Console registration using stable three-node CCDT, preflight
  TLS/identity/ownership checks and existing vendor helper. Conflicting
  registrations stop without deletion; authenticated Console session and the
  existing FRA_FDCS issue require runtime validation.
- Full-inventory multi-QM Native HA role agreement, single-instance failover
  and common-replica reboot guards; no disruptive test on production.
- Shared per-controller/UID cluster operation lock and public certificate
  expiry checks. No distributed lease or automated certificate rotation.
- Fresh snapshot-based discovery, healthy Active exporter gating, failure
  alerts, staggered reconciliation, 27-QM fixtures.
- Update controller cryptography to 50.0.0 after dependency audit.
- Extend validation gate, upgrade, recovery, capacity, Web and developer
  handover documentation. Runtime qualification and commercial support
  requirements remain mandatory. Full cluster Backup/DR remains out of scope.

## 1.0.0-rc.5 — new-QM automation candidate

- Allow uppercase QM names containing underscores across the existing contract, add-QM, monitoring and remote registration checks; reject unsafe paths and privileged identities.
- Optional explicit per-node client FQDNs in CCDT and application certificate SANs; preserve legacy inventory compatibility.
- Add isolated Native HA preparation/activation, independent acceptance, approved monitoring enrollment and dedicated application PKI/MQSC/OAM/CCDT workflow; no existing QM changes by the add workflow.
- Integrate selected Monitoring V2 behavior into the newer monitoring engine: exact preempted-state handling and optional source-restricted loopback exporter proxy. Retain the stable explicit port map and existing direct-mode behavior.
- Document qualification and recoverability. External CA, actual MQ/Prometheus/client runtime, persistent message survival and mqweb issue remain unverified; do not publish as stable.

## 1.0.0-rc.4 — DNS replication and monitoring integration candidate

- Require DNS hostnames for Native HA `ReplicationAddress`; resolve all three peer names from every MQ node before creating a Queue Manager. Keep SSH/application management addresses separate.
- Issue replication certificates with DNS SANs rather than embedding replication IPs.
- Correct monitoring fixture expectations, execute monitoring tests in release validation, and scope active-exporter alert cardinality per Queue Manager.
- Add the operational Prometheus HTTP-SD, discovery-health, Node Exporter and NGINX exporter scrape profile using inventory-derived targets.
- Deploy the MQ HTTP-SD agent from monitoring.yml and the NGINX exporter from nginx.yml; add repeatable bin/run monitoring-node and bin/run monitoring stages.
- Extend the offline DEB collector with a Node Exporter bundle kind and include prometheus-nginx-exporter in the NGINX bundle.
- MQ Web Console Remote Queue Manager connection behavior remains unresolved and is deliberately excluded from this release's finalized scope.


- Review: align RC4 installation and architecture documents, record external HAProxy and unsupported QM naming/runtime enrollment boundaries, preserve loopback in discovery ACLs, and detect missing HTTP-SD targets while discovery health remains available.
