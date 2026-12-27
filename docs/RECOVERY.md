# RC3 recovery and repeat deployment

Preserve the original inventory, encrypted Vault, private State, MQ data and certificate identities. No change to three MQ hosts plus one NGINX, independent disks, replication TLS, direct CCDT/mTLS, or console OAM.

```bash
bin/run validate "$INV"
bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
```

| Checkpoint | Action |
|---|---|
| Fresh | Clean admission or verified exact package-only MQ |
| Initial client CSR state | Reuse existing client identities; require clean or package-only targets |
| Complete pre-JKS | Original stopped-QM and CMS request checks |
| Signed before CCDT | Read-only resume-web or resume-oam probe; continue only on successful gate |
| Signed after CCDT schema fetch | Validate healthy HA, ownership markers, installed version, CMS/JKS certificates and original Vault; continue CCDT, remote registration, NGINX |
| Unknown/ambiguous | Stop without deletion or credential regeneration |

Late recovery does not reapply MQSC/OAM or restart Native HA. Existing CCDT content must match. Registration restart marker survives interrupted registration. NGINX starts if stopped, reloads when changed, and retains domain-only TLS. External DNS is not managed. The strict web command requires actual DNS plus verified HTTPS; the forced-address probe isolates DNS. Source manifest is not a gate; approved media and DEB checksums remain required.

Partial CSR creation, incomplete certificate import, unrecognized service-start policy, dpkg half-configured state, foreign proxy configuration, changed inventory, broken quorum, or partial MQSC/OAM outside a supported checkpoint requires operator review. Do not remove private state to bypass a gate. This is not a general in-place repair or upgrade system.

Qualification on disposable four-VM lab: fresh install, unchanged rerun, interruption at each supported checkpoint, invalid Vault, mismatched state, package conflicts, frontend DNS failure, positive/negative mTLS, native failover and reboot. Record sanitized evidence outside Git. CI does not certify real MQ runtime or commercial production use.

## RC6 multi-QM operations

Preserve the immutable per-step inventory, add request, accepted public CA and
certificate artifacts, bulk plan and progress journal. Do not edit the journal
to mark a failed action complete. Resume using the same inputs and the same
controller account; completed entries are rechecked through actual health
commands. Unknown mixed provisioning state still stops for manual investigation.
Do not rerun fresh site.yml to resume an add-QM operation.

Controller-local lock files live in the controller user's home directory, not
in the Git checkout or MQ target paths. Locks are held by open file descriptions;
do not remove a lock file to bypass a live operation. Check the owning process
and exclusive change window first. Losing the controller may release the lock
while an SSH operation's result is ambiguous; recover and verify real remote
state before issuing any new command. This does not implement a distributed
lease or recover an arbitrary interrupted remote write.

For web registration readback conflicts, keep the existing remote definitions,
CCDT, keyfile and approved stores unchanged. Continue only missing additive
registrations after verified preflight. Existing FRA_FDCS incident requires
separate live evidence. For source rollback see [Upgrade RC6](UPGRADE-RC6.md).
