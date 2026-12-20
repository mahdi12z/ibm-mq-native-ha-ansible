# RC7 Native HA Auto Discovery

**Implementation status:** Phase 1 (local read-only discovery and durable snapshots) is implemented on `feature/rc7-production-multi-qm`. Web Console enrollment and dynamic Prometheus exporter reconciliation are not implemented in this phase. Do not describe this phase as end-to-end automation or production-qualified.

## Scope and safety model

The optional per-node systemd service enumerates the local IBM MQ installation and queries each discovered QM independently. It writes one atomic, private JSON snapshot per MQ node. It classifies a standalone/non-NativeHA QM only when IBM MQ explicitly reports `ROLE(Not configured)` or `GRPROLE(Not configured)`. Command failures and unrecognized output remain `unknown`. Documented transitional states such as `Synchronizing`, `Checking`, `Rebasing`, `Disk full`, `Disconnected`, and `Unknown` are preserved as observations and never promoted to healthy Active.

The parser follows IBM MQ 10 documented `dspmq -o all` and `dspmq -o nativeha -x` fields, including return code 5 (`Queue manager running`) as a successful command result when output is present. `INSYNC` is parsed case-insensitively. The agent stores a bounded transition summary with each atomic snapshot: first-seen, role change, health change, node reboot, stale previous state, unknown observation and no-longer-listed QM. New QMs are `pending_approval` by default. A QM added to `monitoring_autodiscovery_approved_qms` is only marked `web_prerequisites_required`; this allowlist is not a substitute for certificate, CCDT, channel, OAM and credential readiness. Missing/contradictory/stale state blocks reconciliation. The service is read-only with respect to IBM MQ. It does not create, start, stop, alter, or delete QMs; does not change Native HA elections; does not change OAM, CHLAUTH, CONNAUTH, listeners, channels, CCDT, TLS stores or mqweb remote registrations; and does not start/stop exporters. The local role for each QM is discovered separately, so a node can be Active for one QM and Replica for another.

## Files and runtime

- Agent: `/opt/mq-exporter/autodiscovery.py`
- Root-owned configuration: `/etc/mq-exporter/autodiscovery.json` (0640, group mqm)
- systemd unit: `ibm-mq-autodiscovery.service`
- State directory: `/var/lib/ibm-mq-autodiscovery/` (created by systemd, owned by mqm, mode 0750)
- State snapshot: `/var/lib/ibm-mq-autodiscovery/state.json` (atomic replace, mode 0600)
- Default interval: 30 seconds; accepted range 10–300 seconds.

The process runs as the existing `mqm` account, uses only the local IBM MQ `dspmq` command, has no network address families, and has a narrowly scoped writable state directory. Command output and diagnostics are not copied into state or logs; only sanitized failure categories are logged.

## Enable in the existing monitoring deployment

First review the branch and test on a disposable/lab three-node MQ cluster. The setting is deliberately opt-in and defaults to false. On the controller's private monitoring variables, set:

```yaml
monitoring_autodiscovery_enabled: true
monitoring_autodiscovery_poll_interval: 30
# Add only QMs that have completed the separate security approval process.
monitoring_autodiscovery_approved_qms: []
```

Then run the existing monitoring deployment command with the approved inventory and private variables:

```bash
bin/run monitoring "$INV" "$MQ_MON" --ask-pass --ask-become-pass
```

Do not use the example inventory or run this against production without the separate change approval and runtime acceptance. The playbook continues to require its existing three-node healthy Native HA and monitoring prerequisites.

## Verify on each MQ node

```bash
sudo systemctl status ibm-mq-autodiscovery.service --no-pager
sudo journalctl -u ibm-mq-autodiscovery.service -n 50 --no-pager
sudo -u mqm python3 -c 'import json; p="/var/lib/ibm-mq-autodiscovery/state.json"; d=json.load(open(p)); print(json.dumps({"node":d["node"],"observed_at_epoch":d["observed_at_epoch"],"queue_managers":[{"qmgr":q["qmgr"],"classification":q["classification"],"state":q["state"],"role":q.get("role")} for q in d["queue_managers"]]},indent=2))'
```

Expected results: every local QM appears exactly once; a validated Native HA QM shows its local `Active` or `Replica` role, quorum, synchronization, member view and local backlog; Explicitly non-NativeHA QMs show `not_nativeha`; QMs whose Native HA query cannot be validated show `unknown`. A quorum below 2/3 is retained as an observation but never marked healthy. Compare the three nodes' snapshots manually before any later cross-node reconciliation is approved.

## Failure and rollback

- A failed top-level `dspmq -o all` enumeration aborts the pass and leaves the previous snapshot untouched.
- A per-QM Native HA command failure or unrecognized output records that QM as unknown; raw stderr is not persisted.
- Corrupt, stale-schema, symlinked, permissively readable or wrong-owner state files are rejected.
- The service uses a non-blocking local lock to prevent duplicate daemon instances.
- Disable only this optional agent to roll back; do not touch any QM or monitoring exporter:

```bash
sudo systemctl disable --now ibm-mq-autodiscovery.service
```

Retain the state file for diagnostics or remove it only under the normal host change process.

## Not yet delivered

Phase 1 is not a cluster-wide consensus service. Each node owns and reports only its own local view. It does not yet reconcile remote Web Console registrations, create CCDTs/certificates/identities, reconcile Prometheus targets dynamically, or provide an operator approval API. Those require separate policy, pre-provisioned per-QM credentials and PKI, supported IBM MQ Web Console command verification, three-node conflict handling, and integration tests. No existing remote registration is modified by Phase 1.

## Test evidence

The new parser/state-store suite is `tests/test_autodiscovery.py`. It covers multi-QM enumeration parsing, strict three-member Native HA views, Active/Replica distinction, quorum-loss health gating, unknown-state fail-closed behavior, private atomic snapshots, symlink/mode/schema rejection, and enumeration failures. Passing unit tests do not replace runtime validation against the exact installed IBM MQ 10.0.0.5 build.

## IBM MQ references

- [IBM MQ 10: dspmq command reference](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=reference-dspmq-display-queue-managers) — documented return codes, Native HA roles, group roles and member health states.
- [IBM MQ 10: viewing Native HA status](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=operating-viewing-status-native-ha-queue-managers) — representative Active, Replica, Unknown and Not configured outputs.
