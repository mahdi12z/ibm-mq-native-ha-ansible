# IBM MQ Native HA — Observability dashboard pack

**Release 1.0.0 · 27 December 2026 · engineering candidate**

Eight Grafana dashboards with 156 panels, central recording/alert rules, an independent inventory roster, a central federation configuration generator, optional last-PUT/GET metadata collector, and offline operations instructions. All Grafana panels use built-in visualizations. No online dashboard IDs, external panel plugins, hardcoded site IPs, fixed queue-manager names or IBM binaries are included.

| Dashboard | Coverage |
|---|---|
| 01 Fleet & availability | Expected QM inventory, active placement, unknown vs no Active observed, exporter missing, duplicate Active, state timeline, source reachability |
| 02 Traffic & queue managers | Persistent/nonpersistent throughput, bytes, connections, listeners, services, commits, rollbacks, errors, observed last PUT |
| 03 Queues & message flow | Depth, capacity, DLQ selection, oldest age, uncommitted, consumer/producer handles, rate, queue latency, exact optional last PUT/GET |
| 04 Native HA & recovery | Role, quorum, synchronization, freshness, replica backlog, log transmission, write latency, catch-up, throttling |
| 05 Channels, clients & Pub/Sub | Channel state/substate, negotiated protocol, instances, channel last-message indicator, publishers/subscribers |
| 06 Logs, storage & MQ resources | Log capacity, writes, utilization, storage, FDC, memory and CPU |
| 07 Hosts & monitoring pipeline | Node Exporter, Prometheus, discovery, scrape samples/duration, OS resources, exporter resource use |
| 08 Full metric explorer | Raw values and labels for all 249 supplied metric families and future emitted matching families |

Read [Offline operations](docs/OFFLINE-OPERATIONS.md) before importing. The supplied HELP/TYPE files establish metric names and types, not complete label sets, numeric scales or actual Grafana compatibility. Values with ambiguous units and vendor status enums are shown raw. A catalog of all 249 families is included in `docs/metric-catalog.csv`.

The validated lab currently has three local loopback-only Prometheus instances. **A fleet-wide datasource, expected roster and central rules are mandatory for the fleet dashboards.** This package does not change MQ, the local Prometheus deployment, firewalls or MQ Web Console. Deploy the extra central components separately. The independent roster must be refreshed automatically as part of your approved inventory promotion workflow.

Last-message semantics: the standard exporter exposes counters and oldest message age; the pack records *observed positive PUT deltas* as an approximation. Optional QSTATUS collects IBM MQ's reported last PUT/GET timestamp, not message content, and may be blank after QM restart. Do not equate either to an end-to-end business delivery timestamp.

## Validation status

- Python unit checks: inventory changes, roster schema, generated config, QSTATUS parsing including ambiguous DST, role changes, dashboard JSON/grid/variable references, metric catalog consistency, rule YAML.
- Promtool scenarios provided (9 scenarios); must be executed with the installed Prometheus version before deploying rules. Promtool was unavailable in the build workspace.
- Grafana import, rendered appearance, central federation, live QSTATUS, alert notification, scale/retention, and failure injection remain environment acceptance tasks.
- Existing lab's local Prometheus failover previously passed; it is not evidence that these new central rules are deployed.

The zip contains source and generated artifacts; regenerate via `python3 scripts/build_dashboards.py`. Verify `sha256sum -c SHA256SUMS` from its extracted root.
