# Production qualification — evidence gates, not a production certificate

This source candidate is not a certified production release. The GitHub CI runner does not have IBM MQ media, private CA, target VM connectivity or a commercial license. Never run disruptive tests against production or an existing shared workload. Use four dedicated clean Ubuntu 24.04 amd64 VMs (three MQ nodes and one NGINX), the exact licensed MQ fix pack, independent disks, approved firewall/DNS and offline bundles. Keep sensitive output outside Git. Record source commit, package versions, date, exact topology and actual sanitized evidence privately.

| Gate | Actual required evidence |
|---|---|
| Offline installation | Complete fresh deployment on disconnected VMs using approved local DEBs/media; no runtime network download; verify dependencies and vendor versions |
| Repeatability | Repeat supported audit/verify and add-QM plan/prepare/activate; identical completed state; simulate interrupted prepare/import only on disposable lab and prove fail-closed behavior |
| New QM | Separate new QM with underscores, independent log and replication ports, native TLS, 3/3 all nodes; unchanged original groups |
| Application | Separate CAs, 3 unique keys, real MQSC/OAM, client DNS CCDT, positive PUT/GET and negative TLS/DN/OAM probes; verify actual mapped identity |
| Persistent messages | Use only a newly provisioned dedicated empty acceptance queue, put one unique persistent message and commit; record message ID/expected payload; controlled single active outage; reconnect and retrieve only that exact message ID; compare payload and commit; verify full sync. Never clear or consume a business queue |
| Reboot | Single common replica reboot and verified full recovery of original/new groups; if none exists, plan a separate approved lab test |
| Monitoring | Actual exporter OAM, scrape targets, HTTP-SD source ACL, proxy/direct mode, role handover and scrape gap, per-QM alerts; confirm Prometheus config with promtool |
| Web | Read-only diagnostic evidence for remote registration, TLS/client identity, MQRC and AMQ errors, actual admin/RO/user UI tests; no privilege bypass |
| Recovery | Backup controller inputs/PKI/Vault, document restore; partial unknown state must stop; no destructive reset |
| Promotion | Independent review, commercial license and supported maintenance/PKI, operational approval and evidence for every gate |

The separate add-QM acceptance wrapper tests isolated health/failover/reboot before exposure, or the completed application with `--application-config "$APP_CONFIG"` (see ADD-QM-APPLICATION.md). The existing full-install acceptance expects Web Console enrollment and the original deployment state; do not misuse it for an isolated new QM. Persistent-message and positive/negative client tests require an authorized real client and approved empty acceptance queue; use the actual client API with explicit persistence, syncpoint, message-ID selection, and rollback on mismatch.

If any live gate fails or lacks evidence, keep the release candidate label and report it as unexecuted or failed. CI green is source-only.

## Dedicated persistent-message client harness

The repository includes `acceptance/mq-persistence.c` for the vendor MQ C client SDK on a separate approved lab client. The SDK and compiler are not present in GitHub CI; compilation against the actual installed MQ headers and real execution are required. Do not install a compiler on a production MQ server merely for this test.

```bash
MQ_INSTALL=/opt/mqm # supported vendor layout; adjust only for the lab client SDK
cc -std=c11 -O2 -Wall -Wextra -Werror \
  -I"$MQ_INSTALL/inc" acceptance/mq-persistence.c \
  -L"$MQ_INSTALL/lib64" -Wl,-rpath,"$MQ_INSTALL/lib64" -lmqic_r -o /tmp/mq-persistence
# Set MQCCDTURL=file:///absolute/path/to/application.ccdt.json,
# MQSSLKEYR=/absolute/path/to/client-keystore (without .kdb), MQCERTLABL=approved-client-label.
# Use a dedicated approved lab identity with PUT/GET/INQ on a new LAB.* queue only.
TOKEN=$(openssl rand -hex 16)
/tmp/mq-persistence put "$QM" "$LAB_QUEUE" "$TOKEN" --isolated-lab
# Record MESSAGE_ID and PUT_COMMIT_OK privately; never retry a PUT after an ambiguous commit.
# On controller, run approved application-aware failover (see ADD-QM-APPLICATION.md).
/tmp/mq-persistence get "$QM" "$LAB_QUEUE" "$TOKEN" "$MESSAGE_ID" --isolated-lab
```

The helper refuses non-LAB queue names, nonempty PUT queue, nonpersistent queue default, alternate routing variables, or missing explicit TLS inputs. PUT uses MQPER_PERSISTENT and MQPMO_SYNCPOINT with explicit MQCMIT. GET uses exact MsgId selection, checks payload and persistence, commits only on match, attempts MQBACK on failure. Do not clear the queue or consume other messages. A successful new client connection after failover proves CCDT reconnection, not uninterrupted in-flight reconnect; certify that separately with the actual application library. No real compilation or runtime result is claimed here.
