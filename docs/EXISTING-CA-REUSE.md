# Reusing existing CA authorities for additional QMs

The controller may already hold the original CA keys. Reuse an approved
trust anchor for the same purpose across QMs only after reviewing its scope.
Replication, application server, application client and remote administration
remain separate trust roles. Do not collapse them into one CA. NGINX frontend
and backend trust anchors are unchanged.

## Read-only preflight

Copy existing-ca.example.yml to a new private controller file, populate
absolute existing certificate/key paths and independently approved public
certificate fingerprints. Do not copy keys or secrets into the repository.
Keys must be unencrypted PEM files owned by the invoking controller user
with no group/world permissions. Encrypted keys require an approved signer
integration and are not supported by this preflight.

~~~bash
umask 077
export CA_CONFIG=/absolute/private/existing-ca.yml
install -m 0600 existing-ca.example.yml "$CA_CONFIG"
${EDITOR:-vi} "$CA_CONFIG"
source .venv/bin/activate
python bin/check-existing-ca.py --config "$CA_CONFIG"
~~~

The checker validates CA constraints, validity, approved fingerprints,
key/certificate matching, ownership, permissions and separation of keys.
It emits only public fingerprints and status. It performs no signing,
creates no CA, changes no host and does not establish permission to issue.

## Generate a private configuration from existing files

The source QM identifies the original CA filenames, not the new QM.
Supply independently approved fingerprints in a private JSON file with keys
`replication`, `application_server`, `application_client`, and `remote_admin`.
Obtain these from your approved PKI records. A fingerprint computed from the
current file alone does not independently establish trust.

~~~bash
umask 077
source .venv/bin/activate
read -r -p "Existing source QM name: " SOURCE_QM
read -r -p "Absolute approved pins JSON path: " APPROVED_PINS
export CA_DIR="$ENV_DIR/clean-run/bundle/ca"
export CA_KEY_DIR="$ENV_DIR/clean-run/ca-private"
export CA_CONFIG="$ENV_DIR/existing-ca-preflight.yml"

python bin/make-existing-ca-config.py \
  --ca-dir "$CA_DIR" --key-dir "$CA_KEY_DIR" \
  --source-qm "$SOURCE_QM" --approved-pins "$APPROVED_PINS" \
  --output "$CA_CONFIG"

python bin/check-existing-ca.py --config "$CA_CONFIG"
~~~

The generator refuses to overwrite an existing file. Inspect an existing
configuration before reusing it. The source QM name selects the original
CA naming convention. For other filenames, use the example configuration
directly. Never send private keys or Vault contents in troubleshooting output.

## Enrollment sequence

Use the existing add-QM or bulk workflow with the approved replication
fingerprint. Generate unique endpoint keys and CSRs on their owning nodes.
Have the authorized signer use the existing CA for each corresponding
trust role. The existing workflows require signed public files and validate
their pins, CSR match, SAN, EKU, validity and chain before import. Never
copy endpoint private keys or CA private keys to MQ nodes. Preserve the
original Vault and immutable operation state.

For application and Web enrollment, use the approved application server,
application client and remote-admin CA pins in the private requests.
Do not change NGINX frontend/backend certificates or existing QMs.
The Web registration and reconciliation workflows remain subject to their
existing approval, OAM, CHLAUTH and health gates. See
[Web Console](WEB-CONSOLE.md), [application](ADD-QM-APPLICATION.md)
and [bulk](BULK-QUEUE-MANAGERS.md).

## Limits and production gates

This preflight does not implement automatic CA signing. Existing signing
remains an explicit authorized PKI step. A future local signer needs
per-request authorization, exact approved CSR identities and SAN/EKU policy,
serial uniqueness, audit, expiry limits and protected key access. Do not
use a generic openssl signing loop or grant unrestricted CA key access
to an Ansible service account. Verify revocation/rotation and backup policy
before enabling unattended issuance.

After enrollment, verify all three Native HA views, CCDT and real Web
login/role authorization, client TLS and OAM, monitoring discovery,
roster and rules. Preserve all existing services and data. Regenerate the
authoritative roster after approved inventory promotion.
