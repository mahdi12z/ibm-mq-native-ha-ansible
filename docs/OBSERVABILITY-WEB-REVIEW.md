# Monitoring to Web review

## Code review

- monitoring.yml derives the QM list from inventory. monitoring/plan.py requires an explicit unique monitoring port per QM and rejects collisions with listener and replication ports. Defaults include reserved infrastructure ports. Update the inventory and port registry together.
- Prometheus discovers local exporters through HTTP SD. Federation is opt-in and targets peers from the inventory. Check peer reachability and labels after changes. Do not expose loopback services without reviewing access controls.
- Grafana installation and dashboard provisioning are separate from MQ Web registration. The offline runbooks and bundled dashboards are retained.
- existing-qm-web.yml checks the selected QM, live HA agreement, DNS, security stores, channel and registration. The CCDT uses inventory endpoints. Registration preserves other definitions. The managed wrapper requires explicit TLS-refresh authorization and private checkpoints.
- Bulk orchestration supports optional Web phases when configured. The managed-existing wrapper is a separate explicit operation. Creating a QM alone does not guarantee Web enrollment. Do not mark future automatic enrollment as complete.

## Acceptance checklist

1. Validate the complete inventory, unique ports, CA pins and approved private requests.
2. Verify monitoring targets, recording rules, federation and Grafana data for the selected QM and existing QMs.
3. Verify Web registration on every backend and open queues through the console. Verify intended App password or mTLS authentication independently.
4. Repeat verification and confirm no unintended changes. Test a single-QM failover only in an approved window, then check Web reconnection and monitoring on the new Active.
5. Preserve journals on failure. Registration rollback removes only owned registrations; security changes and TLS refresh require separate reviewed recovery.

## Offline and evidence limits

Keep approved MQ media, package bundles, Python wheels, schemas and encrypted Vault locally. Do not commit private keys, passwords or site inventory. No network access is needed by the reviewed deployment paths when prerequisites are staged.

This is source review and an operator checklist. It does not certify live federation, failover, automatic enrollment or production readiness. Browser visibility must be recorded independently for each QM. Do not infer authenticated connectivity from a registration list alone.

## Follow-up implementation

The opt-in [managed bulk lifecycle](BULK-MANAGED-LIFECYCLE.md) now orchestrates the existing stages and generates the Web selection for every approved new QM. The base bulk command remains unchanged. The roster deployment rejects a foreign or stale inventory before writing, and the lifecycle preserves an unchanged roster timestamp. HA acceptance now validates and uses the configured absolute MQ paths instead of limiting them to the default vendor layout.

Controller validation on a subset of the checked-out source: five lifecycle tests, three existing Web batch tests, two acceptance-path tests, one roster reconciliation test, and 29 existing bulk tests (one skipped due to root requirements). A real two-QM planner fixture with monitoring and password App integration also passed. Shell syntax, Python compilation and YAML parsing passed. A complete Ansible syntax run, the full unit suite and live MQ acceptance remain to be run on the target controller. No VM changes were made by this review.
