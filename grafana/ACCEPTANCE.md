# Grafana and federation acceptance

## Observed lab results

- Three existing Prometheus instances federated raw MQ and host series.
- All three returned the expected three QMs with exporter up=1.
- Native HA collection was successful in the supplied samples, with
  collection ages below 48 seconds at observation time.
- The roster and recording rules were deployed on all three nodes.
  Promtool legacy and federation unit tests passed.
- Each instance returned the expected roster, three node_source_up
  values of 1 and three qm_state values of 1.
- Single Grafana installation completed with failed=0 and unreachable=0.
  Its health endpoint reported database ok, and all nine dashboard files
  were present. The operator confirmed viewing dashboards in the UI.
- Direct HTTP bind is supported using the inventory host address.

## Repeat validation

Run on the controller using the current approved inventory and private
configuration. Never commit credentials or private environment files.

~~~bash
cd ~/ibm-mq-native-ha-ansible
source .venv/bin/activate
ansible-playbook -i "$INV_TEST/hosts.yml" -i "$GRAFANA_INV" \
  grafana/install.yml -e "@$GRAFANA_CFG" --syntax-check
ansible -i "$GRAFANA_INV" grafana_nodes --ask-pass \
  -m ansible.builtin.command -a 'systemctl is-active grafana-server'
"$PROMTOOLS_DIR/usr/bin/promtool" test rules \
  mq-observability/tests/promtool.test.yml \
  mq-observability/tests/federation.test.yml
~~~

For network binding and the explicit confirmation prompt see README.md
in this directory. For roster regeneration after each approved QM
change see ../federation/OBSERVABILITY.md. Do not run the local-only
Prometheus playbook against the federated deployment without reviewing
the resulting configuration.

## Remaining production acceptance

Grafana has three independently provisioned datasources. Dashboards use
the configured primary UID. Automatic query failover has not been
implemented or demonstrated. A healthy secondary is available for a
controlled datasource switch. Federation does not backfill old history.

Check each datasource health in Grafana, panel queries and variables,
and alert rule evaluation on each instance. Validate complete QM loss
with synthetic tests or an approved isolated lab. Test notification
routing and Grafana administrator access according to site policy.
HTTP has no transport encryption; credentials and metrics can be
observed on the network. Restrict access according to site policy.
No firewall changes are managed by these playbooks.

The observed lab results do not certify end-to-end business delivery,
production capacity or failover of the Grafana service itself.
