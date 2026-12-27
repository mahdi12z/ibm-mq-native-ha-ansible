# Fleet rules and roster on existing Prometheus

Run after HTTP federation acceptance. No Prometheus installation, firewall
changes or certificates are required. The roster service binds to loopback.
The expected inventory must be independently maintained, including failed QMs.
The rules use the local node job as a source observation when the legacy
mq-federate job is absent. Source loss may take a scrape/staleness interval
to propagate. Node exporter failure also makes observation unavailable.

On the controller, use the latest promoted inventory and monitoring file.

~~~bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
umask 077
export ROSTER_JSON="$ENV_DIR/expected-mq-roster.json"
python mq-observability/scripts/roster.py publish \
  --inventory "$INV_TEST/hosts.yml" --monitoring "$MON_TEST" \
  --output "$ROSTER_JSON"
python -m json.tool "$ROSTER_JSON"
"$PROMTOOLS_DIR/usr/bin/promtool" test rules mq-observability/tests/promtool.test.yml
"$PROMTOOLS_DIR/usr/bin/promtool" test rules mq-observability/tests/federation.test.yml
~~~

Choose an unused local roster port on all MQ nodes. The same port is used on
each host. Confirm it does not conflict with existing listeners.

~~~bash
read -r -p 'Approved unused roster port: ' MQ_ROSTER_PORT
ansible-playbook -i "$INV_TEST/hosts.yml" federation/observability.yml \
  -e "@$PROM_CFG" -e "mq_roster_json=$ROSTER_JSON" \
  -e "mq_roster_port=$MQ_ROSTER_PORT" \
  -e mq_federation_http_approved=true --syntax-check
ansible-playbook -i "$INV_TEST/hosts.yml" federation/observability.yml \
  -e "@$PROM_CFG" -e "mq_roster_json=$ROSTER_JSON" \
  -e "mq_roster_port=$MQ_ROSTER_PORT" \
  -e mq_federation_http_approved=true --ask-pass --ask-become-pass
~~~

The play stages rules, starts one local roster service per node, updates the
existing Prometheus configuration and reloads rules. Review partial changes
if a host fails. Existing federation deployment rollback covers its own
config and unit, not the staged roster and rule files. Back up these files
before upgrading an existing deployment. No MQ services are restarted.

After successful deployment query mq:qm_state, mq:expected_qmgr and
mq:node_source_up on each Prometheus. Allow multiple evaluation intervals.
A missing roster or incomplete observations must not be interpreted as healthy.
After each approved QM addition or removal regenerate the roster from the
new complete inventory and rerun this play. The ordinary federation or
Prometheus play without mq_observability_enabled removes the new scrape and
rule references; use this play for managed updates.

HTTP endpoints remain unauthenticated on the network. Grafana provisioning
and notification delivery require separate acceptance. For rollback restore
the previous Prometheus configuration and rule files from backups, reload
Prometheus, then disable only ibm-mq-roster if no longer used.
