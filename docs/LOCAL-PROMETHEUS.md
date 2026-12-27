# Local Prometheus on MQ Native HA nodes

## Scope

The separate prometheus.yml playbook installs one local Prometheus per
mq_nodes host. Each instance reads only its own loopback HTTP discovery
endpoint and scrapes only local exporters. The existing MQ monitoring role
controls which QM exporter runs. Discovery returns enrolled, healthy local
Active QMs. New QMs enrolled by the bulk monitoring workflow appear without
editing the Prometheus config. Unknown/unregistered QMs are not automatically
authorized or enrolled.

The job rewrites discovered addresses to loopback while preserving the
advertised instance label and any discovery-provided metrics path. This
supports the existing direct and restricted-gateway discovery formats.
Prometheus also scrapes local Node Exporter, discovery health and itself.
Each node has its own TSDB. Historical series are not replicated between
these servers. A role change may cause scrape gaps during discovery and
exporter reconciliation. Central aggregation, remote write, Alertmanager,
Grafana and notification delivery are separate integrations.

This play does not change MQ, Native HA, TLS, Web Console, firewalls or
NGINX. It requires the existing MQ discovery and Node Exporter endpoints
to be reachable on loopback. Only Ubuntu 24.04 amd64 is supported here.
The distribution prometheus.service is masked to avoid a second server;
the managed service is ibm-mq-prometheus-server.service. An existing
unmanaged Prometheus installation or version mismatch is rejected.

## 1. Prepare on the controller

Use the approved revision and an activated project venv. Keep private
configuration and artifacts outside Git. Set paths for the current,
complete inventory and private environment. Do not initialize a new MQ site.

~~~bash
cd "$HOME/ibm-mq-native-ha-ansible"
source .venv/bin/activate
umask 077
read -r -p 'Current approved inventory directory: ' INV_CURRENT
read -r -p 'Private environment directory: ' ENV_DIR
export INV_CURRENT ENV_DIR
test -f "$INV_CURRENT/hosts.yml" && test -d "$ENV_DIR" || exit 1
bin/run native-verify "$INV_CURRENT" --ask-pass --ask-become-pass
~~~

Verify local discovery and Node Exporter are already installed. Use
the monitoring playbooks first if they are missing, with the approved
offline bundles and private monitoring configuration.

~~~bash
read -r -p 'Discovery port from approved monitoring config: ' DISCOVERY_PORT
read -r -p 'Local Node Exporter port: ' NODE_PORT
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://127.0.0.1:$DISCOVERY_PORT/discovery" --ask-pass
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://127.0.0.1:$NODE_PORT/metrics" --ask-pass
~~~

HTTP 200 and [] are valid for a node without an Active. Check discovery
health and roles before proceeding. Ansible command can report CHANGED
for read-only commands.

## 2. Prepare approved offline packages

On the controller collect target dpkg status privately, before changing
packages. The connected resolver must be Ubuntu 24.04 amd64 with approved
signed Ubuntu sources. Transfer status snapshots only through an approved
channel. They contain internal package inventory. No Internet is needed
on the MQ nodes.

~~~bash
export STATUS_ROOT="$ENV_DIR/prometheus-target-status"
install -d -m 700 "$STATUS_ROOT"
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -b -m ansible.builtin.fetch \
  -a "src=/var/lib/dpkg/status dest=$STATUS_ROOT/ flat=false" \
  --ask-pass --ask-become-pass
find "$STATUS_ROOT" -type f -name status -exec chmod 600 {} +
~~~

On the approved connected Noble resolver, make the same reviewed source
available and transfer the private status files. Obtain the exact approved
package version from the signed repository. Do not run apt-get update on
isolated MQ nodes.

~~~bash
sudo apt-get update
apt-cache policy prometheus
read -r -p 'Approved exact Ubuntu prometheus DEB version: ' PROM_VERSION
read -r -p 'Transferred status root: ' STATUS_ROOT
read -r -p 'New absolute resolver work directory: ' BUILD_ROOT
install -d -m 700 "$BUILD_ROOT"
# Supply actual inventory aliases, not management IPs or passwords.
read -r -a -p 'MQ inventory aliases, space separated: ' MQ_HOSTS
test "${#MQ_HOSTS[@]}" -eq 3 || exit 1
for host in "${MQ_HOSTS[@]}"; do
  [[ "$host" =~ ^[A-Za-z0-9_.-]+$ ]] || exit 1
  test -s "$STATUS_ROOT/$host/var/lib/dpkg/status" || exit 1
  sudo bash bin/collect-ubuntu-debs prometheus "$BUILD_ROOT/$host" \
    --status-file "$STATUS_ROOT/$host/var/lib/dpkg/status" "$PROM_VERSION" || exit 1
done
sudo chown -R "$(id -u):$(id -g)" "$BUILD_ROOT"
~~~

The collector simulates and downloads only; it does not install. The
root DEB is included even if already installed on the reference. Review
APT plans and package provenance. Transfer the per-target bundles to
the controller by approved means. On the controller merge only identical
package versions and bytes. A conflict stops the merge. Use a new
destination; discard only a failed new output after review.

~~~bash
read -r -p 'Transferred resolver work directory: ' BUILD_ROOT
read -r -p 'Approved exact DEB version: ' PROM_VERSION
read -r -a -p 'MQ inventory aliases, space separated: ' MQ_HOSTS
test "${#MQ_HOSTS[@]}" -eq 3 || exit 1
export PROM_DEBS="$ENV_DIR/prometheus-approved-debs"
inputs=()
for host in "${MQ_HOSTS[@]}"; do inputs+=("$BUILD_ROOT/$host"); done
python bin/merge-prometheus-debs.py "$PROM_VERSION" "$PROM_DEBS" "${inputs[@]}"
python bin/check-prometheus-bundle.py "$PROM_DEBS" "$PROM_VERSION"
(cd "$PROM_DEBS" && sha256sum -c SHA256SUMS)
export PROM_VERSION
~~~

Checksums detect corruption against the manifest; independently approve
publisher provenance and the manifest. Validate the complete dependency
closure on a matching offline clone. A resolver with an unrelated installed
package state can omit dependencies. APT installation on targets uses the
existing private file-only repository helper and rejects removal/downgrade.
Missing dependencies stop the play; rebuild on the resolver.

## 3. Configure and deploy

Copy the example to a private file. Review retention against available
storage and set discovery and Node Exporter ports to the actual local
values. The listener is loopback-only. Do not put credentials in the
configuration. Set the cluster label to the approved monitoring cluster.

~~~bash
export PROM_CFG="$ENV_DIR/prometheus.yml"
install -m 600 prometheus.example.yml "$PROM_CFG"
python - <<'PY'
import os
from pathlib import Path
import yaml
p = Path(os.environ["PROM_CFG"])
c = yaml.safe_load(p.read_text())
c["mq_prometheus_deb_dir"] = os.environ["PROM_DEBS"]
c["mq_prometheus_package_version"] = os.environ["PROM_VERSION"]
p.write_text(yaml.safe_dump(c, sort_keys=False))
PY
"${EDITOR:-vi}" "$PROM_CFG"
ansible-playbook -i "$INV_CURRENT/hosts.yml" prometheus.yml -e "@$PROM_CFG" --syntax-check
bin/run prometheus "$INV_CURRENT" "$PROM_CFG" --ask-pass --ask-become-pass
~~~

The role validates the approved bundle and exact package version, checks
local discovery and Node Exporter, masks the distribution service and
installs the separate managed service. Config and rules are checked with
the installed promtool before replacement. Reapplication restarts only on
configuration/unit changes. Package version drift and unmanaged existing
installations are refused. Do not use --check or partial host limits to
claim full acceptance.

## 4. Verify

Use the configured local listen address. All commands below are read-only.

~~~bash
export PROM_ADDR="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["PROM_CFG"]))["mq_prometheus_listen"])')"
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -b -m ansible.builtin.command \
  -a 'systemctl is-active ibm-mq-prometheus-server.service' --ask-pass --ask-become-pass
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://$PROM_ADDR/-/ready" --ask-pass
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://$PROM_ADDR/api/v1/targets" --ask-pass
ansible -i "$INV_CURRENT/hosts.yml" mq_nodes -m ansible.builtin.command \
  -a "curl -fsS --max-time 15 http://$PROM_ADDR/api/v1/query?query=up" --ask-pass
~~~

Check targets and lastError, and confirm up=1 for node, prometheus,
ibmmq-discovery and each locally discovered ibmmq target. No ibmmq target
on a replica-only node is normal. Inspect each QM label across the three
instances. A missing target is different from up=0. Alert rules are
local and visible in /api/v1/rules; notification delivery requires a
separately configured Alertmanager.

For an approved isolated failover, follow [FAILOVER](FAILOVER.md).
Check discovery and /api/v1/targets on all nodes before and after the
guarded test. Confirm the new Active has up=1 and the old node no longer
has that target after refresh. Do not force a failover solely to scrape.
Add a future QM through [BULK-QUEUE-MANAGERS](BULK-QUEUE-MANAGERS.md)
with monitoring integration enabled, then repeat target checks. No change
to the Prometheus QM list is needed.

## 5. Troubleshooting, upgrade and rollback

- Empty targets: compare local /discovery and native roles, then inspect
  /metrics on discovery and the MQ monitoring timer. A healthy replica
  should return no QM target.
- Down target: inspect /api/v1/targets lastError, local exporter service,
  port map and Prometheus journal. Check discovery refresh and collector
  freshness. Do not expose exporters publicly to fix a local scrape.
- Package or version failure: preserve data and logs. Verify SHA256SUMS,
  exact approved version, target dpkg state and missing dependencies.
  Rebuild the bundle on the connected resolver. Never enable Internet
  sources on MQ targets.
- Upgrade: plan a maintenance window, back up configuration and take an
  approved consistent TSDB backup. The role deliberately rejects version
  changes. Use the organization's approved offline package upgrade
  procedure after validating the new version and dependency closure on
  a clone. Verify promtool compatibility, then update the approved version
  and bundle and rerun. Do not downgrade in place without compatibility
  review of the TSDB format.
- Rollback: stop and disable only ibm-mq-prometheus-server.service after
  approval. Restore reviewed configuration/unit backups and compatible
  TSDB backup if required. Preserve the data directory. The distribution
  service remains masked to prevent duplicate listeners. Never stop MQ
  or delete its data as a Prometheus rollback.
- Inspect logs with sudo journalctl -u ibm-mq-prometheus-server.service
  -n 100 --no-pager. Confirm local firewall and port conflicts before
  changing any binding.

References: [Prometheus HTTP SD](https://prometheus.io/docs/prometheus/latest/http_sd/),
[configuration](https://prometheus.io/docs/prometheus/2.45/configuration/configuration/),
[Ubuntu Noble package](https://packages.ubuntu.com/noble/prometheus).

## Lab acceptance record — Ubuntu 24.04 amd64

The lab used IBM MQ 10.0.0.5 and Ubuntu Prometheus DEB
`2.45.3+ds-2ubuntu0.3`. This is a historical tested version, not a
required version for every site. Select an approved supported package
from the site's signed repository. The controller used a private
complete inventory for three MQ nodes and an approved offline bundle.
The config directory was `/etc/ibm-mq/prometheus`, data directory
`/var/lib/ibm-mq-prometheus`, retention 15d, and listener
127.0.0.1:9090. Discovery was 9160 and Node Exporter 9100.

- Initial validation rejected the former two-component default config
  path before changes. The example and role defaults now use the
  validated nested path.
- Offline installation and readiness passed on all three nodes.
  Reapplication changed only temporary package staging tasks, with
  no config or service restart handler changes observed.
- Three QMs were scraped successfully, including two Active on one
  node. During the isolated TESTQM failover, the Active moved from
  ibm022 to ibm1. The old target briefly reported down and disappeared
  from the current query after refresh. The new target reported up=1.
  The other two QMs remained up on ibm033. Native HA readback showed
  3/3 synchronization after recovery.
- This verifies observed scrape behavior, not zero scrape gaps,
  application reconnect, alert delivery or 27+ QM capacity.

### Site-specific configuration and repeat testing

Use the current full inventory and monitoring configuration after each
add-QM operation. Enroll each new QM via the monitoring workflow and
allocate a unique exporter port. Discovery advertises eligible local
Actives; the Prometheus config has no fixed QM list. New names alone
do not provision exporters. Check all three local Prometheus APIs.
A replica-only node legitimately has no ibmmq target.

The following example uses private paths and reads the actual monitoring
settings. Keep these files outside Git. Set NODE_TARGET to the verified
local Node Exporter address before running.

~~~bash
read -r -p 'Current inventory directory: ' INV_CURRENT
read -r -p 'Private monitoring YAML: ' MON_CFG
read -r -p 'Private environment directory: ' ENV_DIR
read -r -p 'Approved bundle directory: ' PROM_DEBS
read -r -p 'Approved exact DEB version: ' PROM_VERSION
read -r -p 'Local Node Exporter address: ' NODE_TARGET
export INV_CURRENT MON_CFG ENV_DIR PROM_DEBS PROM_VERSION NODE_TARGET
export PROM_CFG="$ENV_DIR/prometheus.yml"
test -f "$INV_CURRENT/hosts.yml" && test -f "$MON_CFG" || exit 1
python bin/check-prometheus-bundle.py "$PROM_DEBS" "$PROM_VERSION" || exit 1
umask 077
python - <<'PYCONFIG'
import os
from pathlib import Path
import yaml
e = os.environ
m = yaml.safe_load(Path(e["MON_CFG"]).read_text())
c = yaml.safe_load(Path("prometheus.example.yml").read_text())
c.update(mq_prometheus_deb_dir=e["PROM_DEBS"],
         mq_prometheus_package_version=e["PROM_VERSION"],
         mq_prometheus_cluster=m["monitoring_cluster"],
         mq_prometheus_discovery_port=m["monitoring_discovery_port"],
         mq_prometheus_node_target=e["NODE_TARGET"])
p = Path(e["PROM_CFG"])
if p.exists():
    raise SystemExit("STOP: review existing config before replacing")
with p.open("x") as f:
    yaml.safe_dump(c, f, sort_keys=False)
p.chmod(0o600)
PYCONFIG
ansible-playbook -i "$INV_CURRENT/hosts.yml" prometheus.yml -e "@$PROM_CFG" --syntax-check
~~~

After reviewing inputs, run the deployment and verification in sections
3 and 4. For a repeat deployment use the existing reviewed config.
No internet is required on the MQ nodes. Provide Ansible controller
Python dependencies, the approved MQ and monitoring artifacts, Ubuntu
dependency bundles and private inventory through the approved offline
transfer process. Never commit private keys, Vault passwords or site
credentials. The Prometheus bundle does not replace the MQ exporter,
discovery or Node Exporter installation bundles.

## VM monitoring validation

The local Prometheus node job already scrapes the local Node Exporter.
The deployment now checks CPU, available/total memory, filesystem,
network and boot-time metric families before installing or changing
Prometheus. A reachable exporter alone does not establish collector
coverage. The local alert rules add CPU, memory, inode and missing
collector checks. Thresholds are initial operational defaults and should
be reviewed against site SLOs. Existing filesystem space and exporter
availability rules remain enabled.

After pulling the change, use the same complete inventory and approved
Prometheus configuration used for installation.

~~~bash
cd "$HOME/ibm-mq-native-ha-ansible"
source .venv/bin/activate
ansible-playbook -i "$INV_TEST/hosts.yml" prometheus.yml \
  -e "@$PROM_CFG" --syntax-check
ansible-playbook -i "$INV_TEST/hosts.yml" prometheus.yml \
  -e "@$PROM_CFG" --ask-pass --ask-become-pass
~~~

This updates the local Prometheus rules and restarts the managed service
when the rule file changes. MQ and Node Exporter are left running.
Check the node job and actual samples after at least two scrape intervals.

~~~bash
export PROM_ADDR="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["PROM_CFG"]))["mq_prometheus_listen"])')"
for query in 'up{job="node"}' 'node_memory_MemAvailable_bytes{job="node"}' \
  'node_filesystem_avail_bytes{job="node"}' \
  'rate(node_cpu_seconds_total{job="node",mode="idle"}[5m])' \
  'rate(node_network_receive_bytes_total{job="node"}[5m])'; do
  curl -fsSG "http://$PROM_ADDR/api/v1/query" --data-urlencode "query=$query"
  printf '\n'
done
~~~

Run these curl commands on each MQ host, or use SSH/Ansible to execute
them there. Loopback on the controller refers to the controller itself.
Central Grafana requires the node job to be federated with original labels
and the central datasource and rules described in mq-observability.
NGINX and other VMs require their own Node Exporter scrape configuration.

## VM monitoring lab acceptance

The three-node Ubuntu lab passed the updated host metric assertions and
local Prometheus readiness on all nodes. The Ansible recap reported
failed=0 and unreachable=0 on each node. The alert rules were updated
and the managed Prometheus service restarted. MQ and Node Exporter
were not restarted by this play.

A subsequent instant query counted 37 matching CPU, memory, filesystem
and network series per node across the selected families. Series counts
depend on CPU cores, mounts and interfaces. This aggregate is evidence
of ingestion; the playbook separately checks each required family at
the Node Exporter endpoint.

To repeat the per-family check through Prometheus, run on the controller
using the current inventory and configuration:

~~~bash
export PROM_PORT="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["PROM_CFG"]))["mq_prometheus_listen"].split(":")[-1])')"
ansible -i "$INV_TEST/hosts.yml" mq_nodes --ask-pass \
  -m ansible.builtin.command \
  -a "curl -fsSG --max-time 20 http://127.0.0.1:$PROM_PORT/api/v1/query --data-urlencode 'query=count by (node, __name__) ({job=\"node\",__name__=~\"node_cpu_seconds_total|node_memory_MemAvailable_bytes|node_filesystem_avail_bytes|node_network_receive_bytes_total|node_network_transmit_bytes_total\"})'"
~~~

Verify every listed family appears for each node. Grafana import,
central federation, alert delivery and workload capacity remain
separate acceptance steps. See [the dashboard pack](../mq-observability/README.md).
