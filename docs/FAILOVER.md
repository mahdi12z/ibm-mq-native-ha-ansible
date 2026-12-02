# Isolated lab acceptance: failover and reboot

Never run disruptive acceptance in production or against the old manual lab. Confirm hypervisor access, idle dedicated test workload, no concurrent maintenance, all nodes synchronized and services enabled. Run read-only verify and web first. Pick a replica host from real inventory for web-only test; must be Replica for all configured QMs. Set `TARGET` to its alias, `QM` to an approved configured QM.

```bash
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run web-failover "$INV" "$CFG" "$TARGET" --ask-pass --ask-become-pass
bin/run native-failover "$INV" "$QM" --ask-pass --ask-become-pass
bin/run reboot "$INV" "$TARGET" --ask-pass --ask-become-pass
```

Each disruptive operation prompts for an exact approval phrase and verifies preconditions; run one at a time, never in parallel. Web outage checks new HTTPS request while selected mqweb stopped; correlate NGINX upstream logs to prove backend change. Native failover stops only active monitor unit, checks one new Active and one Replica with 2/3 quorum, attempts restoration in `always`, waits for 3/3 and verifies. Reboot one VM and verify full sync. Ansible `always` cannot guarantee recovery if controller crashes or host becomes unreachable; use independent operator recovery. If stop/recovery fails, do not stop another member; restore original monitor or mqweb service manually and verify. No auto-delete/rebuild.

For data-survival certification: before controlled failover, commit a unique persistent test message to the isolated empty test queue; verify depth and transaction commit, test client reconnect while active changes, GET only the designated test message and verify payload, then verify all replicas resync. Automated failover checks only roles/quorum, not client transaction semantics or persistent-message survival. Confirm NGINX-only outage leaves direct MQ clients available. Record exact timestamps and sanitized evidence per test.
