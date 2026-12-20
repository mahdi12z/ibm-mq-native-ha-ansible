# RC6 capacity envelope and workload qualification

Capacity is not inferred from the number of QMs or from an arbitrary reference
machine. With 27 independent groups, each MQ host carries 27 local instances
(81 total), not necessarily 9 Active. A healthy two-node quorum can sustain a
single host loss; it does not guarantee balanced election or performance.
Use a conservative all-Active resource envelope on **each** host.

## Read-only evidence

1. On a dedicated approved workload lab, measure peak per-QM Active CPU
   (millicores), memory (MiB), allocated file handles and concurrent threads with
   representative channel counts, persistent messages, transactions and local
   consumers. Measure actual data and inode requirements; include retention
   growth and recovery headroom. Use a defensible upper bound, not an average.
2. Copy `capacity-policy.example.yml` to a private file and set all fields.
   Reserve separately for OS, mqweb, exporters and maintenance. Set a short
   sample validity period compatible with synchronized clocks.
3. Produce the immutable bulk plan JSON with the bulk plan command or a JSON
   list of complete additional QM objects (same fields as site.yml). Store
   privately. Never submit production inventory or sample files into Git.
4. Collect `bin/capacity.py sample` read-only on **each** MQ host using its
   Python 3 standard library; use approved offline transport. Match inventory
   host aliases, clocks and paths. No MQ commands, root write or dependency
   installation are required for sample collection. On each host:

   ```bash
   umask 077
   python3 /approved/path/capacity.py sample --data-root /var/mqm > /private/path/host-sample.json
   ```

   Transfer each sample to a private controller directory as
   `<inventory-alias>.json`. Ensure cgroup/container limits, if any, are independently
   checked; this sampler uses Linux host counters and process CPU affinity.
5. On the controller using the pinned Python environment:

   ```bash
   python bin/capacity.py check "$INV" "$BULK_PLAN_JSON" "$CAPACITY_POLICY" "$SAMPLES_DIR"
   ```

   Exit 2 means insufficient capacity or invalid evidence. Never provision on a
   failed result. Recollect fresh samples and re-evaluate the **remaining** newly
   planned QMs after any successful additions; use the corresponding expanded
   inventory, not stale samples or duplicate names.

The evaluator checks all 3 expected nodes and fresh timestamps; it compares
all-active CPU/RAM/file/thread budgets to total host capacity and compares new
instance RAM/file/thread needs to current headroom. It computes new configured
log extent capacity at 4096 bytes/page, checks per-node free data/log space,
counts the combined requirement once when data/log share a device, and applies
an explicit disk reserve. It never writes target state.

## Beyond this check

The calculation is advisory and does **not** prove throughput, IO latency,
replication bandwidth, TLS negotiation performance, queue/channel limits,
per-process FD limits, per-user nproc, systemd TasksMax or actual license capacity.
The existing inventory `mq_nofile` is a separate per-process setting; verify it
against real process and service limits. Check filesystem quota, disk latency,
NIC errors, storage growth, and catch-up time separately. Shared storage between
instances remains forbidden.

Perform staging tests with 27 groups, realistic message sizes, persistent PUT/GET
and syncpoints; measure p95/p99 end-to-end delay, throughput, queue depth, CPU/RAM,
disk latency and replica backlog under normal traffic, one node failure and
rejoin. Test after changing data retention or concurrency. A simulation of 27
groups is not a production benchmark. Keep raw measurements private; record
sanitized methodology and release SHA.
