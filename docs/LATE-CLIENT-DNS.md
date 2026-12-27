# Explicit late client DNS for existing RC7 Add-QM snapshots

Legacy Add-QM inventory snapshots may omit `mq_client_connection_host`.
Do not edit their inventory, batch journal, request, Add Plan, or replication
bundle: changing any of these would invalidate existing approvals.

The application and Web request schema now permits an optional
`client_endpoints` mapping from the exact three inventory aliases to unique
client DNS FQDNs. This is an explicitly reviewed input, never a fallback
to replication addresses or management IPs in code. If all three client
endpoints are already present in the inventory, an optional mapping must
match them exactly; partial inventory maps and invalid/missing/duplicate
FQDNs fail closed. Existing requests and fingerprints without the new
field retain their previous behavior.

For an unapproved application template, add the mapping before running
`late_application_ca.py` or freezing the application plan. Keep existing
templates unchanged and create a fresh private file. The mapping is part of
the frozen application config and fingerprint; changes after freezing stop.
Application certificate CN/SAN, CCDT, server CSR and target DNS checks
consume the same mapping. The application playbook verifies unique address
resolution and local endpoint ownership on all three peers before mutation.
Confirm the intended DNS from the actual application client too.

For later Web enrollment, the explicitly approved Web request must include
the same mapping if legacy inventory lacks client DNS. The controller checks
it against the approved application plan before registration/signing and
checks the matching application server leaf on the new overlay path. The
Web CCDT and connectivity preflight consume that mapping. No change to
replication PKI, JKS identity policy, or original Add-QM fingerprint.

This is source-only compatibility hardening, not a live enrollment.
Verify with the full regression/syntax gate; keep the application approval
false until reviewing DNS, CA pins, firewall and client identities. No
automatic recovery by deleting or overwriting frozen evidence.
