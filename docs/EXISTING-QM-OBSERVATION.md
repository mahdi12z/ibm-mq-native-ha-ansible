# Inspect an existing Native HA installation

This read-only workflow inventories the three MQ nodes independently of the
repository's add-QM checkpoints. It is intended for an already installed MQ
site, including sites with application channels configured before this project
was introduced. It never creates QMs, changes passwords, imports certificates,
refreshes TLS, restarts services or registers Web definitions.

## Scope

| Observation | Result |
| --- | --- |
| Multiple healthy QMs with different Active nodes | Evaluated independently |
| Existing application with OS-password rules, Web absent | Review a Web-only enrollment; preserve the application |
| Existing Web registration and mTLS configuration | Verify actual client connections and failover separately |
| Partial Web registration, conflicting rules or unknown metadata | Review partial configuration before any mutation |
| Degraded, stopped, missing or inconsistent HA views | Review HA first; no automatic restart or repair |
| Unknown application or Web channel names | Discover the inventory, then supply expected names |

A configured channel, a registration and a healthy Native HA group do not
prove application authentication or a successful Web connection. The report
contains observations, not authorization to run the new-QM enrollment.
Existing-QM adoption and repair are not implemented by this audit. The
existing add-QM workflow requires its own immutable creation checkpoints.
Do not fabricate those checkpoints or run it against an unrelated QM.

## Requirements

Use the approved controller virtualenv and the existing inventory. The
`mq_nodes` group must contain exactly the three Native HA nodes. Each host
must supply `mq_install_path`, `mq_data_root` and `mq_installation`.
The default Native HA instance name is the inventory alias. If it differs,
set `mq_audit_instance_name` per host to the actual instance name shown by
`dspmq -o nativeha -x`. The controller needs SSH and privilege escalation.
The remote host needs Python 3, `runuser`, MQ commands and systemd.
The account used by `runuser` defaults to the MQ installation owner `mqm`;
override `mq_audit_os_user` if appropriate.

The Web metadata path defaults to the vendor layout under `mq_data_root`,
using `mq_installation`, as in `add-qm-web.yml`.
Override `mq_audit_web_config_path` per host for another location.
Only the QM name, remote definition name and mutual-TLS flag are returned.
No stored passwords or raw MQSC output are emitted. Set
`mq_audit_monitor_unit_template` to the site's unit name containing one
`{qm}` placeholder. The project default is `ibm-mq-monitoring@{qm}.timer`.
The audit accepts instantiated `.timer` or `.service` units. Timer state reports scheduling, not exporter health. Set it to an empty string to skip systemd monitoring observations. Service
status does not prove successful Prometheus scraping.

## Run

The first pass discovers all locally registered QMs. Use a new private report
directory outside the checkout. No Internet access is required.

~~~bash
source .venv/bin/activate
umask 077
read -r -p "Inventory hosts.yml absolute path: " AUDIT_INVENTORY
export AUDIT_DIR="$(mktemp -d "${HOME}/mq-audit-XXXXXXXX")"

ansible-playbook -i "$AUDIT_INVENTORY" inspect-existing-qms.yml \\
  -e "mq_audit_report_path=$AUDIT_DIR/report.json" \\
  --ask-pass --ask-become-pass

python -m json.tool "$AUDIT_DIR/report.json"
~~~

Use a new report path for each run. The report contains infrastructure names
and security metadata. Keep it private and sanitize it before sharing.
No credential values are needed. For key-based SSH omit `--ask-pass` if
appropriate. The playbook deliberately rejects a subset of the three nodes.

## Add expected channel names

Names cannot be inferred reliably from arbitrary existing configurations.
Provide a private YAML file with the desired mapping. The example below is
illustrative and must be replaced with approved site values.

~~~yaml
mq_audit_expectations:
  EXAMPLE_QM:
    application_channels: [EXAMPLE.APP]
    web_channels: [EXAMPLE.WEB]
~~~

~~~bash
read -r -p "Private expectations YAML path: " AUDIT_EXPECTATIONS
ansible-playbook -i "$AUDIT_INVENTORY" inspect-existing-qms.yml \\
  -e "@$AUDIT_EXPECTATIONS" \\
  -e "mq_audit_report_path=$AUDIT_DIR/expected-report.json" \\
  --ask-pass --ask-become-pass
~~~

The `next_review` field is a recommendation. `review_web_only_enrollment`
means a healthy group has an observed application policy and no expected Web
channel or registration. It does not establish that the application's real
password works. `review_ha_before_changes` covers degraded, unavailable and
inconsistent observations. `verify_live_web_and_application` requires
real connection tests. Inspect `web_source_state` to distinguish a missing
file from an unreadable configuration. No changes are made by either run.

## Validation and recovery

~~~bash
python -m unittest discover -s tests -p 'test_inspect_existing_qms.py' -v
ansible-playbook -i "$AUDIT_INVENTORY" inspect-existing-qms.yml --syntax-check
~~~

For unhealthy HA, investigate the affected QM's quorum, replication and
storage with the site's MQ recovery process before any Web change. Preserve
existing queues, channels, users, certificates and working applications.
Do not reset HA, rotate a shared password or refresh TLS as a diagnostic.
After remediation, rerun the audit and validate authorized/denied application
connections, Web mTLS, CCDT resolution and monitoring across a controlled
failover. Existing configurations require a separately reviewed adoption
and change plan before any write operation.
