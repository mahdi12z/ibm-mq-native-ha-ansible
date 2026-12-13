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
