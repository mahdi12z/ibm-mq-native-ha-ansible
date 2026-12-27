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

Add a separate inventory file for the single Grafana host. Replace all
values with your approved SSH settings. The existing MQ inventory is
preserved. Example structure follows.

```yaml
all:
  children:
    grafana_nodes:
      hosts:
        YOUR_GRAFANA_ALIAS:
          ansible_host: YOUR_GRAFANA_ADDRESS
          ansible_user: YOUR_SSH_USER
```

```bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
umask 077
read -r -p 'Grafana inventory absolute path: ' GRAFANA_INV
read -r -p 'Private Grafana config absolute path: ' GRAFANA_CFG
install -m 600 grafana/example.yml "$GRAFANA_CFG"
"${EDITOR:-vi}" "$GRAFANA_CFG"
ansible-inventory -i "$GRAFANA_INV" --graph
ansible-playbook -i "$GRAFANA_INV" grafana/install.yml -e "@$GRAFANA_CFG" --syntax-check
ansible-playbook -i "$GRAFANA_INV" grafana/install.yml -e "@$GRAFANA_CFG" --ask-pass --ask-become-pass
```

Set grafana_deb_dir, grafana_package_version and grafana_prometheus_url
to the approved actual values. Set the HTTP bind address and port for
your access architecture. Default bind is loopback. For remote access,
explicitly enable grafana_allow_remote_http and configure the approved
TLS reverse proxy and firewall first. Never expose the default admin
interface to untrusted networks. Set basic authentication only over HTTPS
and supply secrets with Ansible Vault using --ask-vault-pass. Restrict
access to provisioning files and backups. Configure Grafana admin
credentials and SSO according to site policy before user access.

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
ansible -i "$GRAFANA_INV" grafana_nodes --ask-pass \
  -m ansible.builtin.command -a 'systemctl is-active grafana-server'
ansible-playbook -i "$GRAFANA_INV" grafana/install.yml -e "@$GRAFANA_CFG" --ask-pass --ask-become-pass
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
