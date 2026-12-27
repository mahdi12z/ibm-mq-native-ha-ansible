# Remote identity contract

`bin/remote_identity.py` is the single source of the node-to-bridge-account
contract. An optional private inventory field `remote_admin_identities` maps
exactly the three MQ inventory aliases to dedicated nonprivileged account names.
The map is unique, order-independent, lowercase, at most 12 characters per name,
and rejects reserved identities and the SSH login identity. Initial planning also
rejects collisions with approved application and Web users.

The map controls initial certificate CNs, CHLAUTH, OAM, Unix bridge accounts,
Add-QM application identity collision checks, remote-admin CSR/signing and Web
preflight/readback. It is bound into new explicit Add-QM plans (and their
application/Web fingerprints). Runtime metadata is checked against the same
base mapping. For older inventory and plans without the field, only the shared
resolver retains the previous deterministic sorted-node convention. Their
fingerprints and existing reconciliation policies remain compatible. Older Web
policies can be read without newly added runtime metadata; explicit-map policies
must contain it.

This is not an account-rename or certificate-rotation procedure. Never edit
existing immutable state, inventory snapshots, identities, or signed certificates
to adopt a different map. An explicit map for a different identity set is intended
for a fresh separately approved deployment. The existing lab and its completed
bulk batch can continue without adding the field. Migration of a running
deployment requires separate approval, coordinated identities, certificates, OAM,
CHLAUTH, state, and live acceptance.

Run `bash bin/validate-stage10.sh` from the complete source checkout; it does not
perform a deployment. See [Stage 10 integration](STAGE10-INTEGRATION.md).
