# Changelog

## 1.0.0-rc.4 — DNS replication and monitoring integration candidate

- Require DNS hostnames for Native HA `ReplicationAddress`; resolve all three peer names from every MQ node before creating a Queue Manager. Keep SSH/application management addresses separate.
- Issue replication certificates with DNS SANs rather than embedding replication IPs.
- Correct monitoring fixture expectations, execute monitoring tests in release validation, and scope active-exporter alert cardinality per Queue Manager.
- Add the operational Prometheus HTTP-SD, discovery-health, Node Exporter and NGINX exporter scrape profile using inventory-derived targets.
- Deploy the MQ HTTP-SD agent from monitoring.yml and the NGINX exporter from nginx.yml; add repeatable bin/run monitoring-node and bin/run monitoring stages.
- Extend the offline DEB collector with a Node Exporter bundle kind and include prometheus-nginx-exporter in the NGINX bundle.
- MQ Web Console Remote Queue Manager connection behavior remains unresolved and is deliberately excluded from this release's finalized scope.


- Review: align RC4 installation and architecture documents, record external HAProxy and unsupported QM naming/runtime enrollment boundaries, preserve loopback in discovery ACLs, and detect missing HTTP-SD targets while discovery health remains available.
