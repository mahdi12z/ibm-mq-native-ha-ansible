# Native IBM MQ monitoring — independent add-on

**Status:** automation candidate. The repository contains per-QM role-gated MQ exporters, a local HTTP service-discovery agent, Node Exporter support, and NGINX stub_status/exporter configuration. Manual MQ exporter metrics were observed in the lab; automated three-node discovery, exporter failover, NGINX scrape and alert delivery still require runtime acceptance. Do not treat this branch as production-qualified until acceptance passes.

## Architecture

```mermaid
flowchart TD
  A[MQ Native HA active] -->|local bindings / mqmetrics| E[mq_prometheus :9157]
  B[MQ replica 1] --> C[Local role collector]
  D[MQ replica 2] --> C
  A --> C
  C -->|atomic textfile on each node| N[Node Exporter :9100 on each node]
  C -->|local systemd start/stop| E
  E --> P[Existing central Prometheus]
  N --> P
  P --> G[Grafana]
  P --> R[Alertmanager]
```

All three MQ nodes receive identical binary and configuration; local role decides which exporter runs. This is not a new MQ HA mechanism. MQ alone controls active election. Root runs a narrowly scoped timer; it invokes dspmq as mqm and starts/stops only the monitoring unit. The network-facing MQ exporter uses a locked non-mqm service identity. Role changes are reconciled every ~15 seconds; overlap/gaps are possible and must be measured. No additional MQ channel, listener, certificate, password, Docker, MQ restart, clean deploy, CA rotation or PKI changes. The HTTP metrics endpoint is a separate TCP endpoint.

## Scope and compatibility

Existing healthy three-node Native HA group, one queue manager, Ubuntu 24.04 amd64, same exact configured MQ release and installation path. Existing inventory group mq_nodes and mq_queue_managers are authoritative. No new inventory or private deployment state is needed. The default configuration follows the tested manual lab except keepRunning=false and role-gated systemd, to prevent replica reconnect storms. Optional Node Exporter includes nginx_nodes for host metrics. The NGINX playbook also installs the Noble NGINX exporter from the offline dependency bundle and configures stub_status. Certificate probes, security log collection, synthetic application transactions and a full Grafana dashboard remain separate follow-on work.

## 1. Prepare online build host

Use matching Ubuntu Noble amd64 and MQ SDK (headers and threaded local library). On the lab build machine the successful Go version was 1.27.4. Obtain an approved Go distribution and verify its SHA256 against https://go.dev/dl/; install it in a private directory and export PATH. Do not install compilers on offline runtime hosts. On build host only:

```bash
sudo apt-get update
sudo apt-get -s --no-remove install git gcc build-essential curl ca-certificates
sudo apt-get install -y --no-remove git gcc build-essential curl ca-certificates
go version
gcc --version
test -r /opt/mqm/inc/cmqc.h
test -r /opt/mqm/lib64/libmqm_r.so
```

Clone this branch on the build/controller host (or transfer its approved source archive into airgap):

```bash
read -r -p 'Approved source ref: ' SOURCE_REF
read -r -p 'Approved repository URL: ' REPO_URL
git clone --branch "$SOURCE_REF" "$REPO_URL"
cd ibm-mq-native-ha-ansible
export ARTIFACT="$HOME/approved-mq-monitoring-v6"
bash monitoring/build-native.sh "$ARTIFACT" /opt/mqm 10.0.0.5
python3 monitoring/verify-bundle.py "$ARTIFACT" 10.0.0.5
```

Builder uses upstream v6.0.0, records resolved commit, Go version and MQ version, checks dynamic libraries, generates a manifest. Review the upstream commit and build metadata through your trusted media approval process. Checksums detect corruption, not provenance or tampering by a party replacing the entire bundle. Transfer only the approved bundle to the offline controller; never commit binaries or runtime data. Existing manually built binary can be reused only with independently verified source commit, Go/MQ version and generated build.json matching the verifier schema. Prefer rebuilding once for provenance.

## 2. Controller configuration and preflight

Use the existing project virtualenv and controller requirements.txt. Copy monitoring.example.yml outside git and set monitoring_bundle_dir to the absolute approved directory on the controller. Set MQ version, path and queue manager through existing inventory. Keep SSH host checking enabled and ensure sudo/become works. No secrets in these files. Existing user mqmetrics is adopted only if it is already a dedicated unprivileged system account with the expected group and shell.

```bash
export INV=/absolute/path/to/existing/inventory
export MON=/absolute/path/to/private/monitoring.yml
cp monitoring.example.yml "$MON"
# Edit MON: set monitoring_bundle_dir.
ansible-inventory -i "$INV" --graph
ansible-playbook -i "$INV" monitoring.yml -e "@$MON" --syntax-check
bash monitoring/validate.sh
ansible-playbook -i "$INV" monitoring.yml -e "@$MON" --ask-pass --ask-become-pass
```

Omit password flags if SSH keys and approved sudo are configured. Do not use --limit or --check for deployment. All three MQ nodes are mandatory. The playbook checks current healthy quorum, stages accounts/files, rechecks role and configures OAM and MONQ/MONCHL only on the current active. OAM adds missing rights; existing permissions are not revoked. Group identity is shared by name across the hosts; verify effective permissions after failover. STATMQI, STATINT, compression and CONNAUTH remain unchanged. Set monitoring_manage_oam or monitoring_enable_online false if a separate change process owns those settings. The configuration helper checks the configured AUTHINFO CHCKLOCL before OAM changes. Required local password authentication is not supported by this passwordless configuration. If required, abort; do not weaken security policy.

## 3. Verification and repeated execution

```bash
ansible-playbook -i "$INV" monitoring/verify.yml --ask-pass --ask-become-pass
ansible-playbook -i "$INV" monitoring.yml -e "@$MON" --ask-pass --ask-become-pass
```

On each MQ node:
```bash
sudo systemctl status ibm-mq-monitoring.timer --no-pager
sudo journalctl -u ibm-mq-monitoring.service -n 50 --no-pager
cat /var/lib/ibm-mq-monitoring/textfile/ibm_mq_nativeha.prom
sudo -u mqm /opt/mqm/bin/dspmq -m QM01 -o nativeha -x
sudo systemctl is-active ibm-mq-prometheus
```

On active only:
```bash
sudo systemctl status ibm-mq-prometheus --no-pager
sudo journalctl -u ibm-mq-prometheus -n 50 --no-pager
sudo -u mqm /opt/mqm/bin/dspmqaut -m QM01 -t qmgr -p mqmetrics
sudo -u mqm /opt/mqm/bin/dspmqaut -m QM01 -t queue -n LAB.TEST -p mqmetrics
umask 077
curl -fsS http://127.0.0.1:9157/metrics > "$HOME/ibmmq-metrics.txt"
grep -c '^# TYPE ibmmq_' "$HOME/ibmmq-metrics.txt"
```

Do not scrape in rapid succession. The upstream exporter resets publication vectors during each Collect; closely spaced scrapes may return only object-status metrics. Use a single scraper at 30s initially; validate publication freshness over several minutes. Do not require exactly 214 families on other workloads. Check actual metrics after workload changes. If zero/absent metrics persist, inspect logs, publication intervals, OAM and local role. Avoid automatic destructive reset of MQ stats.

## 4. Optional Node Exporter (required for central HA textfile scraping)

On an online Ubuntu Noble amd64 host, collect approved prometheus-node-exporter DEBs with complete missing dependency closure for each target's installed package state. Existing bin/collect-ubuntu-debs and docs/AIRGAP.md document the offline workflow; consult its --help. Use a dedicated approved directory containing only the package archives and SHA256SUMS. Do not reuse the MQ package directory blindly. The add-on reuses the repository private-file APT installer, with no network sources, no removals or downgrades. Review package provenance and possible upgrades. The node override explicitly sets Node Exporter command line; if already managed elsewhere, review its current options before running this playbook.

```bash
cp monitoring-node.example.yml /absolute/private/node-monitoring.yml
# Edit monitoring_node_deb_dir and binding policy.
ansible-playbook -i "$INV" monitoring-node.yml -e @/absolute/private/node-monitoring.yml --ask-pass --ask-become-pass
```

The optional play targets all MQ and NGINX hosts. No Docker. Node Exporter reads atomic textfiles on MQ hosts.

## 5. Central Prometheus

Local loopback is the default for both exporters. Before opening the endpoints, restrict inbound TCP 9157 and 9100 to the trusted central scraper IP(s) using the existing firewall. Set monitoring_bind_address and monitoring_node_bind to approved private bind addresses (per-host extra vars/inventory if needed; example file extra-vars overrides host vars). Explicitly set the respective allow_remote_http flag. This implementation uses HTTP and is not appropriate for untrusted networks without a protected transport. Use an existing authenticated TLS proxy if required; not deployed by this add-on. Reapply the relevant playbook after approving access. Do not expose publicly.

Merge monitoring/prometheus.example.yml and monitoring/alerts.example.yml into central Prometheus configuration; replace example addresses and cluster label. Run promtool check config and promtool check rules before reloading. The replicas' MQ exporter endpoints are intentionally down; alert on aggregate active reachability, not each individual MQ target. Node Exporter should be reachable on every target. Keep the existing Grafana/Alertmanager installation independent.

Verified v6 metric examples: ibmmq_channel_cur_inst repeats total count per channel connection; use max by(cluster,qmgr,channel), not sum. ibmmq_nha_log_file_system_free_space_bytes represented percentage 84.61 in the observed lab despite its suffix. Validate units against the actual MQ version. For PUT/GET throughput verify counters over time before applying rate. Alert examples are starting thresholds, not workload-calibrated. If all collector series disappear, node up alerts must fire; add inventory-aware missing-series alerts in central monitoring.

## 6. Failover acceptance (planned maintenance only)

Record the current role on every node, verify three synchronized members, and use the repository's existing approved native-failover procedure (docs/FAILOVER.md). Do not invoke clean deployment or force an election for monitoring installation. After failover, confirm timer stops exporter on former active, starts it on new active, publications return and only one exporter is reachable. Run monitoring/verify.yml again; test application via existing approved mTLS client. Record interruption and scrape gaps; verify original OAM grants effective on new active and no Business Queue PUT/GET granted to monitoring. Reboot acceptance separately. Repeat deployment to check changes and reconcile timing. This is an acceptance gate, not evidence that failover has already passed.

## 7. Rollback and recovery

On each MQ host, disable and stop only monitoring units:
```bash
sudo systemctl disable --now ibm-mq-monitoring.timer
sudo systemctl stop ibm-mq-monitoring.service ibm-mq-prometheus.service
sudo systemctl disable ibm-mq-prometheus.service
```
Restore saved configuration/unit backups only after review, then daemon-reload. Remove obsolete central scrape targets or silence planned maintenance. The optional node exporter override can be removed and its service restarted if the previous service is to be restored; do not uninstall a shared exporter. Do not delete the MQ system queues, runtime data, accounts, or PKI. OAM and MONQ/MONCHL rollback require a separate reviewed change on active only, based on the previous settings and authorization records; never blindly remove grants or set levels OFF. Reapply monitoring.yml to recover files and resume timers after correcting the blocker. No installation playbook needed.

## 8. Outstanding validation

- Actual replica dspmq output and role parser under degraded states.
- Three-node rollout, idempotency, local OAM after failover, HTTP scrape freshness.
- Offline Node Exporter package closure, central firewall, Prometheus rules and delivery.
- Additional collectors: listener, certificate, error logs, per-application and synthetic mTLS tests.
- Full dashboard and rules based on captured live metric definitions, not guessed names.

The manually tested MQ endpoint had 208 then 214 metric families and successful restricted local authentication. Existing channels stayed intact. The Dead Letter Queue exists but QMGR DEADQ was empty; this branch deliberately does not assign it or change message routing.


## 9. Operational Prometheus scrape profile (December 2026)

The deployed scrape design uses inventory DNS names rather than embedding production IPs:

| Component | Endpoint | Purpose |
|---|---:|---|
| MQ exporter | per-QM configured port (for example 9157/9158) | Metrics from the current Active instance |
| MQ HTTP service discovery | TCP 9160, /discovery | Returns current exporter target groups; refreshed every 30 seconds |
| Discovery health | TCP 9160, /metrics | Health of the local discovery endpoint; scraped every 15 seconds |
| Node Exporter | TCP 9100 | Host and Native HA textfile metrics on all three MQ nodes and NGINX |
| NGINX stub_status | TCP 18080, /stub_status | Local input to NGINX exporter |
| NGINX exporter | TCP 9113, /metrics | NGINX metrics for central Prometheus |

monitoring/prometheus.example.yml is a scrape-profile example for an existing Prometheus server. Replace .example.invalid DNS names with the same inventory FQDNs used by the environment. The repository deploys monitoring/discovery.py as ibm-mq-discovery.service on all three MQ nodes. It reads local Native HA role/quorum state and returns a target only when that local QM is Active, in sync and has quorum. It exposes standard Prometheus HTTP-SD JSON at /discovery and health metrics at /metrics. The Ansible playbook validates both endpoints locally; remote reachability and real Prometheus ingestion still require runtime acceptance. Set monitoring_discovery_bind_address to 0.0.0.0 and provide only trusted monitoring_discovery_allowed_cidrs (local loopback is always retained for self-verification) when central Prometheus must reach port 9160; the default is loopback-only.

The NGINX exporter is configured to read http://127.0.0.1:18080/stub_status and expose its metrics on 0.0.0.0:9113. The stub_status listener in the current runtime was configured on 0.0.0.0:18080. Keep TCP 18080 restricted to the NGINX host or trusted local access; do not expose it to untrusted networks. Allow TCP 9113 only from the Prometheus scraper. The NGINX playbook installs the Ubuntu Noble prometheus-nginx-exporter package from ubuntu_nginx_deb_dir and manages a dedicated hardened systemd unit. The package-provided service is disabled to avoid competing listeners. TCP 9113 must be allowed only from the central Prometheus scraper by the external firewall.

The alert examples now aggregate active exporter reachability by both cluster and qmgr, not only by cluster. This is required when multiple independent Native HA Queue Managers share the same three hosts. Ensure the HTTP-SD endpoint attaches a stable qmgr label to each discovered target. Validate the final central configuration with promtool check config and promtool check rules before reload.


## 10. Run the monitoring stages after the base deployment

The main site playbook deploys the NGINX stub_status endpoint and NGINX exporter as part of nginx.yml. MQ exporters and the HTTP-SD agent, plus Node Exporter on MQ/NGINX nodes, are explicit post-deployment stages so their offline bundles and remote-scrape ACLs must be approved before enabling them.

```bash
# First: Node Exporter on all MQ nodes and NGINX. Use a private vars file copied from monitoring-node.example.yml.
bin/run monitoring-node inventories/production /secure/config/monitoring-node.yml

# Second: per-QM exporters, OAM and Active-aware HTTP service discovery.
# Use a private vars file copied from monitoring.example.yml.
bin/run monitoring inventories/production /secure/config/monitoring.yml
```

Run Node Exporter before the MQ monitoring stage because the latter writes Native HA textfile metrics into its configured textfile directory. For a central Prometheus scraper, explicitly set the MQ exporter and Node Exporter bind addresses to the intended reachable interface, enable their remote HTTP flags, set the discovery bind address to 0.0.0.0 and populate the discovery CIDR allowlist with only the Prometheus source addresses. Apply firewall allowlists for TCP 9100, the configured per-QM exporter ports, TCP 9160 and TCP 9113. Keep NGINX stub_status TCP 18080 loopback-only; the NGINX exporter reads it locally. Do not expose TCP 18080 to Prometheus or untrusted networks.

### RC4 review notes

The HTTP-SD allowlist always retains loopback for local probes, even when only remote scraper CIDRs are configured. Dynamic role discovery covers **inventory-defined QMs**, not enrollment of arbitrary new QMs. The current QM name contract excludes underscores; do not use FRA_FDCS as a supported inventory example yet. Use the same private monitoring YAML in `monitoring/verify.yml` via `-e @...` so custom ports and labels are respected. In rollback, disable `ibm-mq-discovery.service` and the per-QM `ibm-mq-monitoring@<QM>.timer` / `ibm-mq-prometheus@<QM>.service` units after enumerating configured QMs; do not stop the MQ instances. The no-exporter alert uses discovery's per-QM role series as a zero-valued expected set, so a vanished HTTP-SD target is detectable while discovery itself remains reachable; independent discovery endpoint alerts cover failed discovery scrapes. All-discovery loss still prevents per-QM attribution and requires an external expected-inventory rule if needed. Validate rules with promtool on the central server. HAProxy monitoring is external and not automated by this source tree.

### Optional loopback exporter gateway

Keep existing direct exporter targets unless an approved migration is planned. For new installations that expose HTTP-SD to central Prometheus but keep MQ exporters loopback-only, set `monitoring_discovery_proxy_exporters: true`, `monitoring_bind_address: 127.0.0.1`, configure the discovery bind address and a narrow scraper CIDR allowlist. HTTP-SD will emit the discovery endpoint with a per-QM `__metrics_path__` and preserve the original instance label. The gateway only reads an approved local exporter on a healthy local Active, checks the role again after reading, and returns an error on drift. It does not forward arbitrary URLs or requests. Unknown state fails closed; only the exact `Ended preemptively`, `ROLE(Unknown)`, `QUORUM(0/3)`, `INSYNC(no)` combination is recognized as non-active. Existing direct target mode stays the default. Validate ACL/firewall and scrape continuity in staging; no live validation claimed.
