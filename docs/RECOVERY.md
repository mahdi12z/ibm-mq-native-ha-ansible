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
