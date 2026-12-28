# Rolling reload of one Native HA queue manager

This maintenance operation stops and starts the systemd monitor for one
instance of one explicitly selected QM at a time. It can cause client
disconnects and an active election. Use an approved maintenance window,
independent recovery access and a single controller with no concurrent changes.
It is not a zero-downtime guarantee. Verify the monitor unit's stop/start
behavior on the installed MQ version in a qualified environment first.

The wrapper uses the repository cluster lock. The private configuration is
the same reviewed file used for early-adopt.yml. All nodes must already
contain the canonical Y. The operation checks full HA health and stops if the
role matrix changes before the next step. After each stop it attempts to start
the same unit and waits for full health. If roles change after a successful
restart, the next step stops for review. Do not run the next QM until the
previous one is healthy. FARA and unrelated units are not stopped.

```bash
bash bin/rolling-qm-reload.sh "$INV_TEST" "$EARLY_CFG" "$QM_TO_RELOAD" \
  --ask-pass --ask-become-pass
```

Set QM_TO_RELOAD to one approved QM. The interactive RELOAD prompt is required.
A successful run verifies the sequence and HA, not application authentication.
Perform positive and negative client tests after application enrollment.

## Recovery

If a stop/start or health check fails, do not continue. Inspect the selected
unit and Native HA status on the affected node using independent access.
Restore only the selected unit under the approved recovery procedure. Confirm
3/3 quorum and synchronization before any further work. File rollback is
documented in EARLY-ADOPT.md and does not reload running instances.
