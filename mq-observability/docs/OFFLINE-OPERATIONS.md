# Offline IBM MQ observability operations

## 1. Architecture and compatibility

The existing local deployment remains intact. Each MQ node has one Prometheus, its Node Exporter, discovery endpoint, and the role-aware MQ exporters. The central server federates all three local TSDBs with source labels preserved, and Grafana reads one central datasource. This distinguishes separate QMs sharing nodes and supports independent elections. The independent expected roster is served outside the MQ cluster. A failure of all three MQ nodes must leave that roster available so the names remain visible and critical alerts fire.

```mermaid
flowchart TD
  A["MQ node 1 / local Prometheus"] -->|protected federation| P["Central Prometheus"]
  B["MQ node 2 / local Prometheus"] -->|protected federation| P
  C["MQ node 3 / local Prometheus"] -->|protected federation| P
  I["Approved current inventory"] --> R["Independent roster service"]
  R --> P
  P --> G["Grafana dashboards"]
  P --> M["Alertmanager (optional)"]
```

Local jobs and labels expected: `ibmmq` with cluster,node,qmgr; `ibmmq-discovery`, `node`, `prometheus` with cluster,node; per-QM Native HA textfile gauges under the node job. Exporter v6 Native HA peer/group label is `nha`. Validate queue/channel labels in live data. The current lab runs Ubuntu 24.04 amd64, MQ 10.0.0.5 and local Ubuntu Prometheus 2.45.3+ds-2ubuntu0.3. Central config targets Prometheus 2.45-compatible functions; verify with the actual central version. Grafana classic dashboard schema 39 uses only standard panels. Import on your installed supported Grafana release and review migrations. A Grafana install is not required on each MQ node.

Federation retrieves current samples, with timestamps, not the complete local history. Central storage starts collecting after deployment; retain enough capacity and time for operational history. Do not use central federation for exact billing, audit counts or zero-loss delivery metrics. If strict historical continuity is required across central outages, implement an approved remote-write backend instead. Protect central Grafana, Prometheus and Alertmanager with site TLS, authentication and least privilege; do not make exporter or Prometheus APIs public.

## 2. Prepare approved media

If Grafana and a central Prometheus already exist, reuse their approved installation. Do not replace them. On the connected staging resolver (same operating system and architecture as central host), select approved supported versions. For Prometheus use the existing repository's offline collector and a freshly fetched dpkg status of the central host. On the connected resolver:

```bash
read -r -p 'Current MQ Ansible repository path: ' REPO
read -r -p 'Central host dpkg status snapshot: ' CENTRAL_STATUS
read -r -p 'Approved Prometheus version: ' PROM_VERSION
read -r -p 'Private new bundle destination: ' PROM_BUNDLE
cd "$REPO"
sudo apt-get update
apt-cache policy prometheus
sudo bash bin/collect-ubuntu-debs prometheus "$PROM_BUNDLE" \
  --status-file "$CENTRAL_STATUS" "$PROM_VERSION"
sudo chown -R "$(id -u):$(id -g)" "$PROM_BUNDLE"
(cd "$PROM_BUNDLE" && sha256sum -c SHA256SUMS)
python3 bin/check-prometheus-bundle.py "$PROM_BUNDLE" "$PROM_VERSION"
```

For Grafana OSS, use the official download page, select Linux amd64 DEB and the site's approved version. Copy the full download URL and publisher SHA256 from the approved release. Resolve dependencies on a clean connected clone of the central server. The following example resolves using that clone's installed package state. Do not use an unrelated controller package status.

```bash
umask 077
read -r -p 'Approved Grafana DEB URL: ' GRAFANA_URL
read -r -p 'Publisher SHA256: ' GRAFANA_SHA
export GRAFANA_BUNDLE="$(mktemp -d)"
wget -O "$GRAFANA_BUNDLE/grafana.deb" "$GRAFANA_URL"
printf '%s  %s\n' "$GRAFANA_SHA" "$GRAFANA_BUNDLE/grafana.deb" | sha256sum -c -
dpkg-deb -f "$GRAFANA_BUNDLE/grafana.deb" Package Version Architecture Depends
mkdir "$GRAFANA_BUNDLE/deps"
sudo apt-get update
sudo apt-get -s --no-install-recommends --no-remove install "$GRAFANA_BUNDLE/grafana.deb"
sudo apt-get --download-only --no-install-recommends --no-remove \
  -o Dir::Cache::archives="$GRAFANA_BUNDLE/deps" install "$GRAFANA_BUNDLE/grafana.deb"
sudo find "$GRAFANA_BUNDLE/deps" -maxdepth 1 -name '*.deb' -exec cp -t "$GRAFANA_BUNDLE" {} +
sudo chown -R "$(id -u):$(id -g)" "$GRAFANA_BUNDLE"
(cd "$GRAFANA_BUNDLE" && sha256sum ./*.deb > SHA256SUMS && sha256sum -c SHA256SUMS)
```

Also verify the central host has python3, python3-yaml, openssh-client, curl, ca-certificates and tzdata. The roster server and live-check script require only the standard library; the config generator and tests use PyYAML. If missing, collect exact approved packages and dependencies on the same connected clone in a separate private bundle, using:

```bash
export TOOLS_BUNDLE="$(mktemp -d)"
sudo apt-get -s --no-install-recommends --no-remove install \
  python3 python3-yaml openssh-client curl ca-certificates tzdata
sudo apt-get --download-only --no-install-recommends --no-remove \
  -o Dir::Cache::archives="$TOOLS_BUNDLE" \
  install python3 python3-yaml openssh-client curl ca-certificates tzdata
sudo chown -R "$(id -u):$(id -g)" "$TOOLS_BUNDLE"
# If no packages were downloaded, the matching clone already has all tools.
(cd "$TOOLS_BUNDLE" && if compgen -G '*.deb' >/dev/null; then sha256sum ./*.deb > SHA256SUMS; fi)
```

Review simulated transaction and versions; transfer the root package, resolved dependencies, manifest, and this pack to the offline server via approved media. Validate on a matching clone before production; a checksum does not authenticate a substituted manifest. For central install use the organization's existing offline APT process, or use approved packages in a private local directory. On an offline matching Ubuntu host, with network access blocked, first simulate with explicit file paths and no repository source lists. Run installation only after reviewing no removals or unexpected changes.

```bash
read -r -p 'Approved local bundle directory: ' BUNDLE
(cd "$BUNDLE" && sha256sum -c SHA256SUMS) || exit 1
# APT sees only supplied DEBs and installed state. Use an empty, private lists dir.
APT_EMPTY="$(mktemp -d)"
sudo apt-get -s --no-install-recommends --no-remove \
  -o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts=- \
  -o Dir::State::lists="$APT_EMPTY" install "$BUNDLE"/*.deb
# After review; --no-download is a second safeguard (local DEBs are arguments).
sudo apt-get --no-download --no-install-recommends --no-remove \
  -o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts=- \
  -o Dir::State::lists="$APT_EMPTY" install "$BUNDLE"/*.deb
```

Before enabling a new central Prometheus/Grafana service, configure its loopback or protected management interface and firewall. Mask package services before installation if default startup would violate your network policy. Configure Grafana's admin identity and TLS privately. No additional Grafana plugin is needed. A separate Alertmanager installation and secured notification integration are required for delivery.

## 3. Publish the authoritative roster

On Ansible controller with the existing project venv active, use the *latest approved* inventory and monitoring configuration (after every successful bulk addition). For removal/decommission, publish only after approved lifecycle changes. Do not use the initial inventory if later QMs exist.

```bash
read -r -p 'Extracted observability pack: ' PACK
read -r -p 'Current inventory directory: ' INV_CURRENT
read -r -p 'Current monitoring YAML: ' MON_CURRENT
read -r -p 'Absolute private roster output JSON: ' ROSTER_JSON
export PACK INV_CURRENT MON_CURRENT ROSTER_JSON
python "$PACK/scripts/roster.py" publish \
  --inventory "$INV_CURRENT/hosts.yml" --monitoring "$MON_CURRENT" --output "$ROSTER_JSON"
```

The script uses Ansible's resolved host variables and verifies all three nodes agree on the name list. It does not publish passwords, raw inventory or IPs. The file is atomically overwritten. Integrate the exact command into the deployment pipeline immediately after the immutable final inventory is promoted. Transfer the published JSON securely to the monitoring host as a staged file, then atomically replace the active JSON using `mv -T` on the same filesystem. If controller and central host are separate, automate this transfer as part of the same promotion. If a QM exists outside the approved inventory, it is not automatically enrolled. Reject publication failures, keep old reference inventory and alert the deployment operator. Do not derive expected inventory only from currently healthy exporters. There is no automatic integration into the existing bulk wrapper in this package.

On the central host, run the roster exporter as a dedicated non-root user. Example for Ubuntu (choose site-specific path/port).

```bash
read -r -p 'Absolute extracted pack on central host: ' PACK
read -r -p 'Transferred validated roster file: ' RECEIVED_ROSTER
read -r -p 'Local roster service port: ' ROSTER_PORT
export PACK ROSTER_PORT
sudo adduser --system --group --no-create-home mqroster
sudo install -d -m 0755 /usr/local/lib/ibmmq-observability
sudo install -m 0644 "$PACK/scripts/roster.py" /usr/local/lib/ibmmq-observability/
sudo install -d -o root -g mqroster -m 0750 /var/lib/ibmmq-roster
sudo install -o mqroster -g mqroster -m 0600 "$RECEIVED_ROSTER" /var/lib/ibmmq-roster/roster.json.next
sudo mv -T /var/lib/ibmmq-roster/roster.json.next /var/lib/ibmmq-roster/roster.json
printf 'ROSTER_FILE=/var/lib/ibmmq-roster/roster.json\nROSTER_PORT=%s\n' "$ROSTER_PORT" | sudo tee /etc/mq-roster.env >/dev/null
sudo chmod 0600 /etc/mq-roster.env
sudo install -m 0644 "$PACK/examples/mq-roster.service" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mq-roster
curl -fsS "http://127.0.0.1:$ROSTER_PORT/metrics"
```

For later updates, repeat only the stage/install/atomic rename of the JSON. The service reads it on each scrape without restart. The current implementation is one roster per service/cluster. Use separate ports/jobs with compatible labels or extend the service for multiple inventories; this pack's tested scope is one three-node cluster. A zero-QM retirement intentionally removes QM rows; a roster outage generates a global alert, never silently treats missing rows as healthy.

## 4. Protected central federation

The current local Prometheus binds 127.0.0.1, so a central instance cannot curl its management IP port directly. Do not broaden listener exposure casually. For a lab or protected central server, use SSH local forwarding with independently verified host keys and a restricted dedicated forwarding account/key. A production alternative is an approved mutually authenticated HTTPS reverse proxy exposing only /federate; preserve source labels and verify certificates. Neither method modifies MQ data-plane listeners.

For each MQ node choose a unique unused **central** loopback forwarding port. Verify SSH host key fingerprint out of band and load the known_hosts and dedicated private key. Restrict on target SSH server to local forwarding and exact PermitOpen 127.0.0.1:<local Prometheus port>; no shell/PTY or agent forwarding. For a single tunnel foreground test, on the central host:

```bash
read -r -p 'MQ SSH DNS name: ' MQ_HOST
read -r -p 'Restricted SSH user: ' SSH_USER
read -r -p 'Central unused loopback forward port: ' LOCAL_PORT
read -r -p 'Local MQ Prometheus port: ' REMOTE_PORT
read -r -p 'Private SSH key path: ' SSH_KEY
read -r -p 'Verified known_hosts path: ' KNOWN_HOSTS
ssh -NT -i "$SSH_KEY" -o BatchMode=yes -o StrictHostKeyChecking=yes \
  -o UserKnownHostsFile="$KNOWN_HOSTS" -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
  -L "127.0.0.1:$LOCAL_PORT:127.0.0.1:$REMOTE_PORT" "$SSH_USER@$MQ_HOST"
```

Repeat independently for all three nodes; supervise each with a site-approved service manager in production (restart on failure), with key paths outside Git. Verify each from another central shell:

```bash
curl -fsS "http://127.0.0.1:$LOCAL_PORT/-/ready"
curl -fsSG "http://127.0.0.1:$LOCAL_PORT/federate" --data-urlencode 'match[]=up'
```

Create a private endpoint YAML mapping actual inventory aliases to their central forwarded loopback addresses. Example placeholders in examples/central-scrape.yml are not deployment values. The generator verifies exact alias coverage and unique ports.

```bash
read -r -p 'Endpoint map YAML (actual alias: 127.0.0.1:port): ' ENDPOINTS
read -r -p 'New absolute output fragment: ' SCRAPES
python3 "$PACK/scripts/generate_central_scrapes.py" \
  --roster /var/lib/ibmmq-roster/roster.json --endpoints "$ENDPOINTS" \
  --roster-port "$ROSTER_PORT" --output "$SCRAPES"
```

Run the generator with read access to the private roster file (or transferred controller copy). Install central rule files into the central Prometheus configuration directory, merge the two scrape jobs into the *existing* central configuration and append the two rule file paths under rule_files. Preserve every existing job, rule and alertmanager setting. If job names already exist, review and replace only those two owned jobs. Use absolute paths; rule order recording then alert. For HTTPS mTLS use reviewed TLS config and endpoints instead of the loopback generator. Do not change local Prometheus configs.

```bash
cd "$PACK"
python3 -m unittest discover -s tests -v
promtool check rules rules/ibmmq-recording.yml rules/ibmmq-alerts.yml
promtool test rules tests/promtool.test.yml
# after merging into a staged full central config:
read -r -p 'Absolute staged central prometheus.yml: ' STAGED_CONFIG
promtool check config "$STAGED_CONFIG"
```

Only after all checks pass, back up live config/rules, apply the reviewed staged files and reload the central process using its supported service-manager reload procedure (SIGHUP if configured). Confirm /-/ready and /api/v1/status/config. Evaluate rules before importing dashboards. With the default intervals allow multiple scrape/evaluation cycles. Rule freshness is 120 seconds as a starting value for the tested 30-second scrapes; tune only after measured load and clock synchronization.

## 5. Grafana import and acceptance

Create a Prometheus datasource using the central Prometheus address reachable from the Grafana server. If they share a host and namespace, use its configured local URL. Set the datasource scrape interval to the central 30s interval (or the measured configured value) for $__rate_interval. Save and test. Create folder IBM MQ Native HA. Import the eight JSON files from dashboards/ in order using Dashboards > New > Import. Select the central Prometheus datasource from each dashboard's dropdown. Keep stable UIDs. The menu links use the IBM MQ tag. Time picker default 6h, refresh 30s. For large deployments select a cluster/QM and use top-N to control cardinality. The node variable is used on host-level panels; fleet availability is global for selected QMs regardless of node filtering. Historical top-N may change at each evaluation.

```bash
read -r -p 'Central Prometheus URL: ' CENTRAL_URL
curl -fsS "$CENTRAL_URL/-/ready"
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=mq:qm_state'
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=mq:qm_active'
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=mq:node_source_up'
python3 "$PACK/scripts/check_live.py" --url "$CENTRAL_URL" --require-healthy
# Examine actual labels and sample values before accepting queue/channel panels.
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=ibmmq_queue_depth{job="ibmmq"}'
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=ibmmq_channel_status{job="ibmmq"}'
curl -fsSG "$CENTRAL_URL/api/v1/query" --data-urlencode 'query=mq_nativeha_quorum_members{job="node"}'
curl -fsS "$CENTRAL_URL/api/v1/rules"
```

The state codes:
- 0: all expected observers fresh, no Active reported.
- 1: a single Active with a matching scrape, full observation coverage. This is not a full HA quorum/sync or application health certification; see Native HA panels.
- 2: unknown due to incomplete observations and no reliable Active.
- 3: one Active reported but matching exporter unavailable.
- 4: multiple fresh Active reports.
- 5: one Active and exporter reachable, but incomplete observation coverage.

Expected QM absent from all discovery endpoints remains visible because the central roster survives. A disappearing old exporter during failover does not equal a complete outage if the new active becomes reachable. Test one isolated QM with the previously approved native-failover workflow; verify all others unchanged and exact active count returns to one. Measure scrape gap; no zero-gap claim. For a complete outage test, use synthetic promtool fixtures first and a separately approved isolated lab. Do not stop all production instances.

Add a new QM by the normal bulk workflow including monitoring enrollment, promote the complete new inventory and atomically republish the roster. Confirm it appears without modifying dashboards or federation jobs. Removal uses the same promotion path after approved decommission. Historical samples remain until retention; current roster rows and query-result QM variables reflect current membership after refresh/reopen. No static QM name list in dashboards.

## 6. Last message, DLQ and traffic policy

The exporter catalog does not contain exact last PUT/GET timestamp metrics. Positive counter deltas yield observation time only, which is not the true event time and can trail the last actual PUT. Blank means no observed activity in the chosen history window; it does not mean complete outage. The optional QSTATUS collector below obtains MQ-reported dates/times, since QM start, without browsing or consuming messages. It needs queue monitoring enabled and correct local timezone, and cannot guarantee survival of exact event history across restart. Central max_over_time preserves last observed timestamp within selected retention. Queue recreation can reuse a name; historical timestamps then need review. No payload, IDs, personal content or arbitrary MQ management commands are collected.

DLQ monitoring requires the actual DLQ names and queue exporter selection. Default monitoring excludes SYSTEM.* and AMQ.*; explicitly review how to include the designated DLQ(s) without expanding unnecessary system queues. Configure the dashboard's Approved DLQ regex with those exact names. Do not assume all queues named DLQ are the real QM dead-letter queue. Apply per-queue business idle/age/latency SLO alerts only after owner-approved thresholds; idle queues can be normal. Queue status data is not end-to-end business delivery confirmation.

### Optional QSTATUS textfile collection (lab before production)

The script reads local discovery, then runs only DISPLAY QSTATUS of eligible Active QMs under an explicitly approved non-root MQ command user. It rechecks discovery before publishing, writes one atomic .prom file, skips blank/ambiguous date/time and suppresses raw MQSC output. At scale, MQSC status polling has a cost. Start at two minutes or longer, measure with 27+ QMs and tune. No new grants are made by this pack. Use a dedicated approved identity with minimum display permissions and verify it can execute this command locally; do not grant full MQ administration for monitoring. Treat clock drift, DST ambiguity or unavailable data as unknown. Validate timezone of actual MQ output; do not assume UTC.

On one MQ node first, as authorized operator:

```bash
read -r -p 'Exact installed MQ bin path: ' MQ_BIN
read -r -p 'Approved read-only MQ command account: ' MQ_USER
read -r -p 'Local Active test QM: ' TEST_QM
read -r -p 'Local discovery port: ' DISCOVERY_PORT
read -r -p 'MQ-reported IANA timezone: ' MQ_TIMEZONE
read -r -p 'Actual Node Exporter textfile collector directory: ' TEXTFILE_DIR
printf '%s\n' 'DISPLAY QSTATUS(*) TYPE(QUEUE) LPUTDATE LPUTTIME LGETDATE LGETTIME' END \
  | sudo runuser -u "$MQ_USER" -- "$MQ_BIN/runmqsc" "$TEST_QM"
sudo install -d -m 0755 /usr/local/lib/ibmmq-observability
sudo install -m 0644 "$PACK/scripts/qstatus_textfile.py" /usr/local/lib/ibmmq-observability/
export QSTATUS_OUTPUT="$TEXTFILE_DIR/ibm_mq_qstatus.prom"
sudo /usr/bin/python3 /usr/local/lib/ibmmq-observability/qstatus_textfile.py \
  --discovery-port "$DISCOVERY_PORT" --mq-bin "$MQ_BIN" --mq-user "$MQ_USER" \
  --timezone "$MQ_TIMEZONE" --output "$QSTATUS_OUTPUT"
sudo cat "$QSTATUS_OUTPUT"
```

Verify a known test queue receives a message via an approved existing client test, then compare LPUTDATE/LPUTTIME with the emitted timestamp. Test an empty idle queue, blank time, failed authority, and failover. If accepted, deploy via Ansible or equivalent controlled change on all three nodes (same scripts and units, node-specific verified inputs). The timer defaults are editable; set Timeouts to the measured capacity. Root service writes to the approved existing textfile directory while the MQ command runs as the non-root identity. Place root-owned script/config in trusted directories; check textfile dir ownership and no untrusted symlink aliases.

```bash
printf 'DISCOVERY_PORT=%s\nMQ_BIN=%s\nMQ_USER=%s\nMQ_TIMEZONE=%s\nQSTATUS_OUTPUT=%s\n' \
 "$DISCOVERY_PORT" "$MQ_BIN" "$MQ_USER" "$MQ_TIMEZONE" "$QSTATUS_OUTPUT" \
 | sudo tee /etc/mq-qstatus.env >/dev/null
sudo chmod 0600 /etc/mq-qstatus.env
sudo install -m 0644 "$PACK/examples/mq-qstatus.service" "$PACK/examples/mq-qstatus.timer" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mq-qstatus.timer
sudo systemctl start mq-qstatus.service
sudo journalctl -u mq-qstatus.service -n 50 --no-pager
```

No new Prometheus jobs are necessary for the optional metrics if the existing Node Exporter textfile collector is enabled and federated. Validate collection success, known timestamps and no stale publication after a role change. Metadata can reveal queue names; restrict access.

## 7. Production gates, problems and rollback

- Missing fleet rows: check independent roster, its scrape, recording rules, current inventory, job names and labels. Do not substitute zero for unknown. If source job names differ, update central selectors in a reviewed change.
- Missing queue/channel data: compare actual label samples and configured exporter filters/OAM/MONQ/MONCHL. Metric HELP/TYPE alone cannot establish values, label cardinality, vendor enum codes or percentage scaling. Use Explorer. Do not add blanket channel-down alert to every configured inactive channel.
- Verify every critical Grafana panel and data type using actual API samples. Verify rules with promtool on installed version, then evaluate rule/alert state in central Prometheus. Configure Alertmanager and test a synthetic notification before on-call acceptance.
- Tune default 80/95% queue depth, 10% filesystem, freshness, observation windows and alerts against operational SLOs. Queue depth alerts are technical capacity alerts, not business SLA. Disable/tune no-input-handle warning for queues where that is expected. No hardcoded queue or channel policy is assumed.
- Collect scrape duration, sample count, series cardinality, TSDB growth, disk, CPU and exporter load during 27+ QM workload and failover. Central federation every 30s of all job series can be expensive; use measured retention, approved selectors and capacity.
- A single central Prometheus/Grafana is a monitoring SPOF. Production may need redundant independent central scrapers, HA storage and notification deduplication; these deployments are outside this dashboard pack. Monitor central reachability out of band.
- Missing data areas: exact per-message payload or ID, actual app end-to-end delivery, client availability, per-certificate expiry, security/audit logs and OS/Node Exporter optional collectors cannot be inferred. Add explicit probes or log integrations later. Native HA status codes, percentages and ambiguous units should be verified before custom thresholds.
- Rollback: export Grafana dashboards before replacing their UIDs; restore prior JSON. Restore central Prometheus config/rules from backup and reload after promtool checks. Disable only new roster/federation services after removing their central scrape jobs. Optional QSTATUS rollback: disable its timer, stop its service and remove only its own .prom file after review. Preserve all MQ data, local Prometheus TSDBs, existing inventory, monitoring services and Web Console. Do not stop any MQ merely to remove dashboards.

## References

- IBM MQ 10 DISPLAY QSTATUS: https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-display-qstatus-display-queue-status
- IBM MQ exporter project (Native HA metric labels): https://github.com/ibm-messaging/mq-metric-samples
- Prometheus federation: https://prometheus.io/docs/prometheus/latest/federation/
- Prometheus rule unit tests: https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/
- Grafana template variables: https://grafana.com/docs/grafana/latest/datasources/prometheus/template-variables/
- Grafana import: https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/import-dashboards/
- Grafana offline DEB preparation: https://grafana.com/docs/grafana/latest/setup-grafana/installation/debian/
