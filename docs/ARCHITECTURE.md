# Architecture

```mermaid
flowchart TD
  C[Ansible controller] -. SSH / configuration .-> M1[MQ node 1]
  C -. SSH / configuration .-> M2[MQ node 2]
  C -. SSH / configuration .-> M3[MQ node 3]
  C -. SSH / configuration .-> N[Dedicated NGINX]
  W[Browser] -->|HTTPS / frontend CA| N
  N -->|HTTPS / backend CA| M1
  N -->|HTTPS / backend CA| M2
  N -->|HTTPS / backend CA| M3
  M1 <-->|Native HA TLS| M2
  M2 <-->|Native HA TLS| M3
  M3 <-->|Native HA TLS| M1
  A[Application CCDT / mTLS] --> M1
  A --> M2
  A --> M3
```

Each QM has one active and two replicas; roles can change independently per QM. No shared disk; quorum requires two of three members. MQ application connects directly to active via supported client reconnect behavior; proxy is not in this data path. Each mqweb uses a distinct remote-console client identity and dedicated CCDT to access active QM. Session affinity does not replicate login sessions. NGINX failure affects the central web entry only; no secondary proxy by design.

| Flow | Default port (inventory variable) |
|---|---|
| Controller → all VMs | SSH 22 (`ansible_port`) |
| Browser → NGINX | 443 (`nginx_https_port`) |
| NGINX → all mqweb | 9443 (`mqweb_port`) |
| MQ peer ↔ peer | per QM `replication_port`, example 9501; peer identities are inventory DNS names |
| MQ client and all mqweb → MQ nodes | per QM `listener_port`, example 14101 |
| Prometheus → MQ HTTP discovery | `monitoring_discovery_port`, default 9160 |
| Prometheus → MQ exporter | per-QM `monitoring_ports` (example 9157/9158) |
| Prometheus → Node Exporter | TCP 9100 |
| Prometheus → NGINX exporter | TCP 9113; local NGINX status source TCP 18080 |

Network team owns reachability and restrictions; no rule, CIDR or DNS is installed automatically. Domain-only means validated TLS SNI and Host header, not proof of DNS-origin access or network isolation. Direct backend reachability remains governed by external security policy. Independent failure domains must be verified outside Ansible.
 
## Monitoring and role ownership

```mermaid
flowchart LR
  P[External central Prometheus] -->|HTTP-SD and health| D1[MQ node 1 discovery]
  P -->|HTTP-SD and health| D2[MQ node 2 discovery]
  P -->|HTTP-SD and health| D3[MQ node 3 discovery]
  D1 -->|read-only dspmq| Q1[Local QM state]
  D2 -->|read-only dspmq| Q2[Local QM state]
  D3 -->|read-only dspmq| Q3[Local QM state]
  P -->|discovered per-QM target| E[Exporter on current Active]
  P -->|static host scrape| NE[Node Exporter on MQ and NGINX hosts]
  P -->|static scrape| NG[NGINX exporter]
  NG -->|loopback stub_status| N[NGINX]
  P --> G[Grafana / Alertmanager]
```

- Native HA alone owns election and replication. The timer for each configured QM controls its local exporter, while the independent read-only HTTP-SD service reports local role and quorum; neither moves the active instance. Failover produces bounded-by-observation scrape gaps, not a zero-loss guarantee.
- Inventory, private deployment configuration and private monitoring vars define topology, DNS, paths, port allocation, cluster labels and CIDRs. Sample addresses, labels and port defaults are examples, not site-specific constants. The default vendor installation layout, three-member topology, one NGINX and IPv4 contract are deliberate supported-scope constraints.
- ReplicationAddress uses peer DNS and replication certificates use DNS SANs. SSH, application CCDT and NGINX upstream connections use inventory management addresses under the current contract; these are not all converted to DNS. DNS is not provisioned by this installer.
- Prometheus must reach discovery, host and active exporter endpoints through external firewall policy. NGINX status is an exporter-local source; only the NGINX exporter needs remote scraping. HTTP monitoring requires a trusted isolated network or an externally managed protected transport.
- The two HAProxy hosts discussed in operational monitoring are external to this four-VM source tree. No HAProxy installation, VIP, or HAProxy-to-MQ data path is implemented here; their actual routing, exporter configuration and availability are not verified by this PR. Do not silently substitute HAProxy for direct application CCDT.
- The current web remote-QM configuration is retained, not newly certified. FRA_FDCS web registration/authentication and automatic registration of newly created QMs are open work. Inventory and several validators still reject underscores in QM names; parser fixtures alone do not establish end-to-end support.
- Monitoring configuration and Prometheus scrape/rules samples are separate from base deployment. No central Prometheus instance or external firewall is installed. See [monitoring](MONITORING.md), [installation](INSTALLATION.md) and [validation](VALIDATION.md).

## RC6 multi-QM management plane (candidate)

The data path, three independent Native HA instances per QM, NGINX-only web
routing, and per-domain trust model are unchanged. The controller adds a serial
bulk orchestration layer around the existing isolated single-QM workflow:

- Private batch manifest -> deterministic port plan and successive immutable
  inventory snapshots -> prepare, external signing, activate, health.
- Optional approved enrollment stages reuse the application/monitoring paths
  and a dedicated additive IBM Web Console registration workflow with stable
  all-three-node DNS CCDT. Separate approved bridge and JKS prerequisites
  remain necessary. An exact registration readback is not an authenticated
  browser session.
- Supported mutation wrappers on one controller/UID share an operation lock
  derived from the three MQ management IPs. The lock does not coordinate
  independent controllers, direct MQ commands or humans.
- The HTTP-SD service reads fresh per-QM atomic role snapshots to avoid a full
  vendor CLI poll on each request. Exporter state depends on healthy local
  Active status. Use [Monitoring](MONITORING.md) to qualify actual visibility
  and scrape gap after failover.
- Capacity estimation uses explicit operator-observed per-QM measurements;
  every host must be sized as a possible Active survivor. No 27-QM workload
  certification is implied by source testing.

See [bulk provisioning](BULK-QUEUE-MANAGERS.md), [capacity planning](CAPACITY-PLANNING.md)
and [RC6 handover](RC6-HANDOVER.md). Backup/DR and automated in-place certificate
rotation are not implemented. No new proxy or shared storage is introduced.


## RC7 Native HA discovery and Web Console reconciliation

RC7 adds a separate opt-in, read-only local discovery agent on each MQ node. It enumerates each local queue manager independently and records Native HA role, member, quorum and health evidence in an atomic state snapshot. Node identity is supplied by the Ansible inventory; it is not inferred from DNS. The discovery agent does not change MQ runtime state.

For Web Console enrollment, the existing all-node Web apply workflow creates a root-owned node-scoped policy only after the approved plan, PKI prerequisites, preflight and remote-definition readback succeed. A per-QM systemd timer uses a host-bound encrypted credential and the existing IBM-aware helpers to verify the local state and add only a missing remote definition. Existing exact definitions and MQ application configuration are preserved. Dynamic Prometheus exporter enrollment is not part of this phase; see [AUTO-DISCOVERY.md](AUTO-DISCOVERY.md).
