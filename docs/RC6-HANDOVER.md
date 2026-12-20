# RC6 engineering handover

This candidate extends existing single-QM automation; it is not a new installer.
Preserve existing data and approved security controls. See the architecture,
operation, upgrade, bulk, web, capacity and validation runbooks for exact commands.

| Layer | Responsibility |
|---|---|
| Provisioning | Immutable single-QM plan/prepare/activate and serial bulk orchestration, external CA approval |
| Native HA | Independent 3-member groups; full cluster role agreement before disruptive tests and after recovery |
| Controller | Cluster key from the three MQ management IPs, local flock by controller UID, private state and explicit phase authorization |
| Web | Dedicated certificate-based mTLS connection prerequisites, stable 3-endpoint CCDT, additive remote registration and readback |
| Observability | Inventory-defined QMs, fresh role evidence, fail-closed discovery and exporter reconciliation |
| Capacity | Operator-measured per-QM all-active budget plus conservative per-node free capacity |
| PKI | Read-only expiry checks on supplied public certificates; independent CA and identity policies |

## Remaining runtime requirements

- Root cause of existing FRA_FDCS JSSE/authentication errors is **not proven**;
  collect real MQ/mqweb trace, identity and credential evidence with private,
  redacted logs before altering a stable registration. The new additive
  workflow does not modify existing definitions.
- Remote client/server certificate stores, application identities and approved
  dedicated web channel prerequisites must be provisioned and tested. Confirm
  actual UI admin/read-only/user roles and session reconnect in a staging lab.
- Full 27+ QM workload, persistent messages across failover, CPU/RAM, disk IO,
  controller/host reboot, external CA policies, air-gap artifact completeness
  and licensed commercial deployment need actual evidence.
- The lock is not distributed; prohibit simultaneous direct Ansible operations,
  differing controller UIDs, or multiple controllers. No automatic arbitrary
  drift repair or destructive rollback.
- Automated certificate rotation and full cluster Backup/DR remain open.
  A stopped, synchronized Replica (endmqm -x when not supervised; follow the
  actual vendor systemd unit lifecycle when supervised) can be explored as a
  per-QM backup candidate, but complete restore from a single Replica is not
  certified. Never stop an entire production node for backup without checking
  every hosted group; a node can be Active for other QMs.
