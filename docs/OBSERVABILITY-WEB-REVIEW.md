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
