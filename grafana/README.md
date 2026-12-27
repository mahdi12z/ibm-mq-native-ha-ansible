# Single-instance Grafana for IBM MQ and VM monitoring

This separate playbook installs one Grafana OSS instance on a dedicated
Ubuntu 24.04 amd64 host. It provisions the eight MQ dashboards and the VM
dashboard from version-controlled JSON. It uses one Prometheus datasource.
The central datasource must contain the federated series and recording
rules described in ../mq-observability/docs/OFFLINE-OPERATIONS.md.
The local MQ Prometheus listeners remain unchanged.

## Prepare offline media

On an approved connected Ubuntu 24.04 amd64 clone of the Grafana host,
obtain the approved Grafana OSS DEB and publisher checksum from Grafana.
Verify provenance and resolve dependencies against the matching host state.
The deployment host needs no Internet.

```bash
umask 077
read -r -p 'Approved Grafana DEB URL: ' GRAFANA_URL
read -r -p 'Publisher SHA256: ' GRAFANA_SHA
export BUNDLE="$(mktemp -d)"
wget -O "$BUNDLE/grafana.deb" "$GRAFANA_URL"
printf '%s  %s\n' "$GRAFANA_SHA" "$BUNDLE/grafana.deb" | sha256sum -c -
dpkg-deb -f "$BUNDLE/grafana.deb" Package Version Architecture
sudo apt-get update
sudo apt-get -s --no-install-recommends --no-remove install "$BUNDLE/grafana.deb"
sudo apt-get --download-only --no-install-recommends --no-remove \
  -o Dir::Cache::archives="$BUNDLE" install "$BUNDLE/grafana.deb"
sudo chown -R "$(id -u):$(id -g)" "$BUNDLE"
(cd "$BUNDLE" && sha256sum ./*.deb > SHA256SUMS && sha256sum -c SHA256SUMS)
```

Review the plan and all dependencies. Transfer the bundle through the
approved offline channel to the Ansible controller. The package name must
be grafana. Record the exact Debian version from dpkg-deb. A checksum
manifest alone does not establish publisher authenticity. Install the
project Python requirements from the approved offline wheelhouse.

## Inventory and configuration

Use the latest promoted inventory containing the MQ nodes and NGINX host.
The preparation script creates a separate group for the selected Grafana
host. Keep both inventories on the Ansible command line. Supply the actual
bundle, Prometheus config and host aliases for your site.

~~~bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
umask 077
export GRAFANA_HOST="ibm-nginx01"  # replace with inventory alias
export PRIMARY_PROM="ibm022"     # replace with an MQ inventory alias
export GRAFANA_BUNDLE="$ENV_DIR/grafana-debs-xPj2cKrt"  # approved bundle
export GRAFANA_SITE="$ENV_DIR/grafana-site-$(date +%Y%m%d%H%M%S)"

python grafana/prepare.py --inventory "$INV_TEST/hosts.yml" \
  --grafana-host "$GRAFANA_HOST" --primary "$PRIMARY_PROM" \
  --bundle "$GRAFANA_BUNDLE" --prom-config "$PROM_CFG" \
  --output-dir "$GRAFANA_SITE" --network-bind

export GRAFANA_INV="$GRAFANA_SITE/inventory.yml"
export GRAFANA_CFG="$GRAFANA_SITE/config.yml"
ansible-inventory -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" --graph
ansible-playbook -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" \
  grafana/install.yml -e "@$GRAFANA_CFG" --syntax-check
ansible-playbook -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" \
  grafana/install.yml -e "@$GRAFANA_CFG" --ask-pass --ask-become-pass
~~~

Replace the example aliases and bundle path before running. The playbook
asks for the Grafana inventory alias to confirm installation. Omit
`--network-bind` to bind only to loopback. The script refuses to overwrite
an existing output directory. Review the generated private config before
deployment. The network option exposes HTTP to reachable clients and does
not modify the firewall. Configure a strong admin password before allowing
network access. HTTP does not encrypt credentials or session cookies.
Keep private configs and credentials out of Git.

## Data and import

The play provisions all nine dashboard files and the Prometheus
datasource with a stable configurable UID. Grafana reads provisioned
files on startup and polls for changes. No manual import is required.
The dashboards use cluster, node and QM variables. The central recording
rules, inventory roster and federation must be deployed separately as
described in the observability runbook. Select the central Prometheus
URL reachable from the Grafana host. A loopback URL on Grafana refers
to that host. Local MQ servers alone cannot provide fleet-wide queries.

Changing cluster names, host aliases and QMs requires updating the
approved inventory, discovery and roster. Preserve metric/job/label
contracts in the runbook. Changing those contracts requires reviewed
query changes. Newly enrolled QMs appear after roster promotion and
monitoring collection. No automatic provisioning of unknown QMs occurs.

## Verify

```bash
ansible -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" grafana_nodes --ask-pass \
  -m ansible.builtin.command -a 'systemctl is-active grafana-server'
ansible-playbook -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" grafana/install.yml -e "@$GRAFANA_CFG" --ask-pass --ask-become-pass
```

Open the approved Grafana URL. In Connections > Data sources test
IBM MQ Prometheus. In Dashboards open the configured folder. Confirm
all nine dashboards, VM CPU/RAM/filesystem/network data, QM state and
recording rules. Check Grafana logs with
`sudo journalctl -u grafana-server -n 100 --no-pager` on the host.
If panels show no data, check the central datasource, source jobs,
recording rules and label values. Run promtool checks from the
observability runbook. An empty metric can indicate a missing collector.

## Upgrade and rollback

Use a maintenance window, back up Grafana's database, configuration
and provisioning files, and preserve the previous dashboard revision.
The role rejects installed version drift. Follow the approved offline
upgrade procedure on a clone first, then update the exact version and
bundle. Restore prior provisioning and database backup when required
with the service stopped and the change approved. Preserve MQ services
and Prometheus data. Dashboard UIDs are stable. File provisioning owns
these dashboards, so changes in the UI are not persisted to Git.

## Validation scope

Dashboard rendering, JSON uniqueness and YAML parsing were checked
locally. Live Ansible execution, Grafana rendering, package install,
central datasource queries and authentication require lab acceptance.

## Confirm the installation host

Each installation run asks for the exact inventory alias of the single
Grafana host. For the lab, add the existing NGINX host to the separate
Grafana inventory using its existing SSH settings. Enter its alias at
the prompt. A mismatch stops before changes. NGINX is not reconfigured.
Check port availability and host capacity before installing alongside
NGINX. For approved unattended runs pass `-e grafana_confirm_host=ALIAS`
with the same alias as the inventory. Keep credentials in Vault.

## Direct network access for an existing installation

The example uses the inventory host's ansible_host as the bind address.
For an existing private config, update the address explicitly using the
selected Grafana inventory host. Preserve all other site values.

~~~bash
python - <<'PY'
import os, json, subprocess, yaml
from pathlib import Path
e = os.environ
inventory = str(Path(e["INV_TEST"]) / "hosts.yml")
host = e["GRAFANA_HOST"]
hv = json.loads(subprocess.check_output(
    ["ansible-inventory", "-i", inventory, "--host", host], text=True))
address = hv.get("ansible_host")
import ipaddress
ip = ipaddress.ip_address(address)
if ip.version != 4 or ip.is_loopback or ip.is_unspecified:
    raise SystemExit("STOP: Expected a non-loopback IPv4 address")
path = Path(e["GRAFANA_CFG"])
cfg = yaml.safe_load(path.read_text())
cfg.update(grafana_http_address=str(ip), grafana_allow_remote_http=True)
path.write_text(yaml.safe_dump(cfg, sort_keys=False))
path.chmod(0o600)
print("Grafana network bind:", ip, cfg["grafana_http_port"])
PY
ansible-playbook -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" \
  grafana/install.yml -e "@$GRAFANA_CFG" --ask-pass --ask-become-pass
~~~

Confirm the inventory hostname when prompted. The service restarts if the
configuration changes. Access Grafana at http://HOST_ADDRESS:PORT using the
printed address and configured port. No firewall, NGINX or MQ settings
are modified. Configure a strong Grafana administrator password before
allowing network access. Anyone with network access can reach the login
page. If the port is unreachable, check existing network policy with the
site administrator. To revert, set the bind to 127.0.0.1 and disable
grafana_allow_remote_http in the private config and rerun the playbook.
