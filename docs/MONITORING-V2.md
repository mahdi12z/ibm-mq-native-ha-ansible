# IBM MQ Native HA monitoring v2 — Ansible integration

## Deployment sequence

The complete monitoring workflow is an explicit post-install Ansible operation:

1. monitoring.yml installs the approved MQ exporter, creates the dedicated mqmetrics account/group on all MQ nodes, validates Native HA and applies OAM only to Queue Managers explicitly listed in the private inventory.
2. monitoring-node.yml installs Node Exporter from the approved offline Ubuntu 24.04 DEB bundle and configures the textfile collector.
3. monitoring-v2.yml deploys the all-QM Native HA discovery/reconciliation service, HTTP service-discovery gateway, per-QM Active-only exporters, NGINX stub_status endpoint and a Prometheus scrape-job fragment.

Run it with:

    bin/run monitoring-stack "$INV" "$MONITORING_CONFIG" --ask-pass --ask-become-pass

The private inventory must list every QM approved for monitoring under mq_queue_managers. Add FRA_FDCS and its actual replication/listener/log values before running the stack. The OAM grant for mqmetrics is intentionally not given to every discovered QM automatically. Newly created QMs are discovered dynamically, but they must be approved in inventory and receive OAM through Ansible before their metrics exporter can connect.

## Ended-preemptively local state

The observed local state on a non-active node is:

- dspmq -o status: STATUS(Ended preemptively)
- dspmq -m QM -o nativeha -x: ROLE(Unknown), QUORUM(0/3), INSYNC(no)

This exact combination is recorded as a non-running local instance, never as Active. Its exporter is stopped, local HA validity metrics are set to zero, and its per-QM object-metrics endpoint returns HTTP 503. It no longer makes the complete all-QM reconciliation timer fail. Any other unknown role/status remains fail-closed.

A Replica never starts an exporter. A local exporter starts only when the parsed local role is Active and quorum is at least 2/3. Prometheus up alone is not a Native HA health signal.

## DNS and endpoint model

ansible_host remains the SSH/management IPv4 address. replication_address remains the Native HA replication endpoint. mq_client_connection_host is now a required unique DNS FQDN per MQ node and is used in application and web CCDTs. The monitoring gateway advertises monitoring_v2_advertise_host when set, otherwise the Ansible inventory hostname. Ensure these names resolve from the client and Prometheus networks.

No node IP is embedded in reusable CCDT-generation or monitoring code. Actual hostnames, addresses, scraper CIDRs, port maps and bundle paths belong in private inventory/configuration.

## Offline package preparation

On an approved Ubuntu 24.04 amd64 reference host with trusted APT sources, download the Node Exporter package and dependency closure without installing it:

    sudo bin/collect-ubuntu-debs monitoring /absolute/new/node-exporter-debs
    cd /absolute/new/node-exporter-debs
    sha256sum -c SHA256SUMS

Transfer the directory to the offline controller using the approved transfer process. Set monitoring_node_deb_dir in the private monitoring configuration. The MQ exporter binary bundle is separately approved and passed through monitoring_bundle_dir. No binary or DEB payload is stored in Git.

## Port and network matrix

All values are variables; these are the reference defaults.

| Endpoint | Default | Direction | Purpose |
|---|---:|---|---|
| Existing legacy QM exporter | 9157 | Prometheus to MQ nodes if retained | Existing direct exporter |
| Node Exporter | 9100 | Prometheus to MQ and NGINX nodes | Host and textfile metrics |
| MQ discovery gateway | 9160 | Prometheus to MQ nodes | /discovery and health /metrics |
| Dynamic exporter ports | 19157–20156 | Loopback only | One local exporter per dynamic QM |
| NGINX status | 18080 | Prometheus to NGINX | Raw stub_status |

monitoring_v2_allowed_sources must contain actual Prometheus scraper IPs/CIDRs. Never use 0.0.0.0/0. The discovery gateway and NGINX status endpoint enforce this allowlist. Node Exporter remote binding is separately controlled by monitoring_node_bind; enforce its source restriction in the environment firewall because this project does not manage firewalls. Dynamic exporter ports remain loopback-only.

NGINX stub_status is raw status text, not Prometheus exposition. A separately approved NGINX Prometheus exporter is required before Prometheus can scrape NGINX metrics. This release configures and validates the endpoint but does not claim that the exporter is installed.

## Prometheus integration

Ansible generates a fragment at monitoring_v2_prometheus_jobs_output on the controller. Review it, back up the existing prometheus.yml, and merge the MQ health and HTTP service-discovery jobs under scrape_configs. Do not replace existing Node Exporter, HAProxy or application jobs.

If monitoring_v2_include_legacy is false, keep the existing direct scrape for configured legacy QMs to avoid a monitoring gap. If it is true, the gateway proxies the legacy exporter and the old direct scrape should be removed after validation to avoid duplicate targets.

Validate before reload:

    promtool check config /etc/prometheus/prometheus.yml
    systemctl kill --signal=HUP prometheus

Check mq_discovery_success, mq_discovery_registered, mq_discovery_active, mq_discovery_quorum_members and mq_discovery_exporter_control_success together with existing mq_nativeha metrics. Preserve existing labels and verify actual exporter output before creating dashboards.

## Known exclusions

- The mqweb FRA_FDCS Remote Console connection error is not resolved by this monitoring release and is intentionally not changed.
- The mqmetrics AMQ8077W connect denial is addressed only for QMs explicitly present in mq_queue_managers by the monitoring.yml OAM provisioning step. Add a new QM to private inventory and rerun the approved monitoring stack.
- NGINX stub_status is configured, but a separate NGINX Prometheus exporter remains a prerequisite for NGINX metrics.
- Local mocked tests do not certify live MQ OAM, installed exporter compatibility, Prometheus runtime configuration or Native HA failover.

## Rollback

Restore Ansible backups and the previous Prometheus configuration. Disable only v2 monitoring units after checking their names:

    systemctl disable --now ibm-mq-discovery.timer
    systemctl disable --now ibm-mq-discovery-http.service
    systemctl stop 'ibm-mq-prometheus-auto@*.service'

Restore previous per-QM timers/services if they were migrated. Do not stop mqmonitor, stop Queue Managers, delete MQ data or delete the port ledger as part of monitoring rollback.
