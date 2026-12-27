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
