# Isolated lab acceptance: multi-QM failover and reboot

Never run disruptive acceptance in production or against the old manual lab. Confirm hypervisor access, idle dedicated test workload, no concurrent maintenance (including from another controller), full synchronization, and enabled services. Run read-only Native HA verification first. Web acceptance remains a separate check for sites with complete Web enrollment. The inventory must contain **every** registered Native HA QM on all three nodes; the maintenance guards refuse unknown, missing or duplicate QMs. Do not edit the inventory merely to hide an instance. The isolated add-QM acceptance path likewise checks complete registration for disruptive failover/reboot modes; its health-only onboarding path remains unchanged.

```bash
bin/run native-verify "$INV" --ask-pass --ask-become-pass
# Optional separate Web acceptance after all QMs are enrolled:
# bin/run verify "$INV" --ask-pass --ask-become-pass
# bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run native-failover "$INV" "$QM" --ask-pass --ask-become-pass
```

Set `QM` to an approved configured QM. Native HA roles belong to individual queue managers, not to entire servers. If QM01 is Active on node A and QM02 is Active on node B, stopping the IBM monitor-managed instance for QM01 on A does not instruct MQ to stop QM02.

The native failover test:

1. Reads every registered QM on all three nodes; checks each independently observed role map, correct member identity, one Active and two Replicas, 3/3 quorum, zero backlog, in-sync/normal peers, enabled and active monitor.
2. Selects and pins the agreed Active of the one requested QM; prompts for `HAFAIL` approval showing the exact target.
3. Rechecks every group after approval and rejects migration of the selected Active. Reads the selected local role again immediately before disruption.
4. Stops exactly `mqmonitor@<QM>.service` on the approved Active. It verifies the local MQ instance has ended and its monitor is inactive (the unit stop alone is insufficient proof).
5. Checks the remaining two instances agree on the new Active and 2/3 quorum, while **every other** QM remains healthy with 3/3 quorum and no observed role change.
6. Attempts to start only the originally stopped monitor in an Ansible `always` block, then checks unanimous 3/3 role maps and synchronization for every QM before final verification.

A native failover intentionally tests election from the **Active** and is not a Replica-only backup workflow. It does not claim zero client-visible interruption: connections may need to reconnect. For monitor-managed Native HA, IBM documents `systemctl stop mqmonitor@<QM>` and `systemctl start mqmonitor@<QM>`; direct `endmqm` while the monitor is running can trigger automatic restart. `endmqm -x <QM>` is a Replica-only stop primitive for appropriately managed instances, not a substitute for coordinating the IBM monitor service. The command's own safety checks are not a guarantee against simultaneous failures. No automated backup/restore or pause-monitor implementation is supplied.

## Replica-only host maintenance

Pick `TARGET` from the real inventory only if it is Replica for **every** QM. With many QMs distributed across hosts there might be no such node. In that case skip the host reboot and web outage acceptance rather than overriding the checks or forcing unrelated migration.

```bash
bin/run web-failover "$INV" "$CFG" "$TARGET" --ask-pass --ask-become-pass
bin/run reboot "$INV" "$TARGET" --ask-pass --ask-become-pass
```

Web outage checks new HTTPS request while selected mqweb stopped; correlate NGINX upstream logs to prove backend change. The reboot acceptance independently checks exact registered QM inventory and all three nodes' role maps before and again after `REBOOT` approval. It reboots only the common Replica VM; if any QM is Active there, no reboot is attempted. It waits for unanimous full synchronization and normal status of all QMs afterward.

## Safety and verification boundaries

- Run tests serially and use one authorized maintenance controller. Health observations are sequential snapshots, not a distributed transaction. The local pre-stop check reduces, but cannot eliminate, a role change or peer failure racing the command.
- Ansible `always` cannot guarantee recovery if controller crashes or a host becomes unreachable. Use independent operator recovery. If stop/recovery fails, do not stop another member; restore the original monitor or mqweb service manually and verify. No auto-delete/rebuild.
- The maintenance tests are laboratory-only. The Python fixture tests simulate 27 QMs, inconsistent role maps, stale targets, hidden QMs and an individual-instance outage, plus the controller role-agreement CLI. They do not execute MQ or certify IBM MQ runtime.
- For data-survival certification: before controlled failover, commit a unique persistent test message to the isolated empty test queue; verify depth and transaction commit, test client reconnect while Active changes, GET only the designated test message and verify payload, then verify all replicas resync. Automated failover checks only roles/quorum/monitor states, not client transaction semantics or persistent-message survival.
- Confirm NGINX-only outage leaves direct MQ clients available. Record exact timestamps and sanitized evidence per test.

IBM references for version 10:
- [Monitoring, restarting, and ending queue manager instances](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=ha-monitoring-restarting-ending-queue-manager-instances)
- [Viewing Native HA status](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=operating-viewing-status-native-ha-queue-managers)
- [IBM MQ Administration Reference](https://public.dhe.ibm.com/software/integration/wmq/docs/V10.0/PDFs/mq100.refadmin.pdf) (`endmqm`, `dspmq` and Native HA command behavior).

## Native HA acceptance without Web enrollment

`native-verify` checks the three MQ members, synchronized quorum, per-QM role cardinality and monitor units. `native-failover` uses it before and after the existing guarded outage. The selected QM alone is stopped. The full `verify` command still checks Web registration and NGINX. Run Web acceptance separately after onboarding. Native acceptance does not prove client traffic or Web availability.

### Recovery stability gate

After restoring the selected monitor and checking quorum, failover acceptance
waits for all local monitor units to report active for consecutive samples on
each node before final Native verification. Defaults are 180 seconds total,
3 seconds between samples and 3 consecutive samples. Override with inventory
variables `native_monitor_stability_timeout`, `native_monitor_stability_interval`
and `native_monitor_stability_samples` when justified. A timeout fails acceptance
and reports the last observed states. This gate never starts or stops services.
Investigate sustained deactivation with systemctl status and journalctl on the
affected node. The original outage and restoration checks remain in force.

Lab evidence before this change showed a successful role move and subsequent
3/3 health, but final verification caught a deactivating monitor. A later
independent check passed. The new stability gate still requires live lab
acceptance; it does not prove application continuity or central scraping.
