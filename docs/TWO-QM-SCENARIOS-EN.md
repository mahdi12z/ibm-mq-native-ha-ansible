# Queue manager workflows

| Scenario | Path |
|---|---|
| Existing QM with healthy App | Preserve App. Audit HA and Web, then enroll only a compatible Web bridge and reconcile monitoring. See [existing-site guide](EXISTING-SITE-WEB-MONITORING-EN.md). |
| New QM on a managed cluster | Use the opt-in managed lifecycle for HA, OS-password App, Web mTLS and monitoring. See [bulk lifecycle](BULK-MANAGED-LIFECYCLE.md). |

For an existing QM, the following classifier is read-only and does not authorize deployment.

```bash
source .venv/bin/activate
read -r -p 'Audit report path: ' REPORT
read -r -p 'Queue manager name: ' QM
python bin/classify-qm-workflow.py --report "$REPORT" --qm "$QM"
```

Repeat --qm for multiple selected managers. Follow the existing-site guide for audit and registration commands. A missing external bridge remains a deployment blocker.

For new QMs, prepare the private manifest and policy as described in [installation and operations](INSTALL-TO-OPERATIONS-EN.md). Run the plan before any deployment.

```bash
bash bin/bulk-qm.sh plan "$INV_BASE" "$BULK"
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$POLICY" --plan
```

After approval, run the lifecycle command in that guide. Check Web queues, Prometheus targets, Grafana and HA role changes. Preserve state for recovery. These commands do not prove live connectivity.
