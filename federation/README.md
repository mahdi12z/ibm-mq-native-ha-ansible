# Existing Prometheus HTTP federation

This opt-in playbook reconfigures the existing managed Prometheus service on
each MQ node, one at a time. It does not install Prometheus, change MQ,
configure firewalls or create certificates. HTTP exposes the entire
Prometheus API to anyone who can reach the listener. There is no encryption
or authentication. Use only on the explicitly approved trusted network.

The listener moves from loopback to each inventory ansible_host on the
existing configured port. Local clients using 127.0.0.1 must be updated.
Each node scrapes only the named peer's original node-labelled jobs through
/federate. Imported samples retain source labels. The peer selector and
ingestion filter prevent forwarding another peer's samples. Network
partitions and scrape intervals can cause gaps. Historical data is not
backfilled. Federation is not replicated storage.

## Deploy

Use the latest complete MQ inventory and the same approved Prometheus
configuration used for the existing installation. Check that the selected
inventory addresses are reachable on the configured port and that the
existing unit is managed by this project. The playbook validates the
configuration with promtool, backs up changed files and rolls back the
current host on failure. Earlier successful hosts remain changed.

~~~bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
ansible-playbook -i "$INV_TEST/hosts.yml" federation/deploy.yml \
  -e "@$PROM_CFG" --syntax-check
ansible-playbook -i "$INV_TEST/hosts.yml" federation/deploy.yml \
  -e "@$PROM_CFG" -e mq_federation_http_approved=true \
  --ask-pass --ask-become-pass
~~~

The second play checks that peer node scrapes are up on every instance.
Use a maintenance window. Re-run this play after inventory changes.
Running the original prometheus.yml without the federation flag restores
local-only configuration and removes peer scrape jobs. Do not mix the
two deployment paths. Backups are next to the managed files. To revert,
run the original prometheus.yml with the original approved configuration
and inventory, then verify loopback readiness. Review any partial rollout
and backups before retrying.

## Grafana

Use the combined inventory containing mq_nodes and the single grafana_nodes
host. Set grafana_federation_datasources_enabled to true,
grafana_primary_prometheus_node to the chosen MQ inventory alias,
grafana_prometheus_peer_port to the existing Prometheus port, and
grafana_prometheus_url to that node's HTTP URL. Supply these values in
the private Grafana variables file. The primary datasource UID remains
stable for existing dashboards. Other sources are provisioned separately.
Grafana does not automatically fail over between these sources. To switch
all dashboards, update the primary node and URL in the private config and
rerun grafana/install.yml with the combined inventory and approved bundle.
No Grafana deployment is performed by federation/deploy.yml.

Federation carries the raw selected jobs. The MQ dashboard pack's separate
roster and recording rules still require deployment on each instance used
as a dashboard datasource. Federation alone does not create those rules,
roster or alert delivery. Validate those separately before production use.
