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

## Add-QM replication with existing CA

The optional wrapper below validates the four pinned CA roles, then delegates
to the existing immutable Add-QM workflow. Activation uses only the
replication CA from the private preflight configuration. The original
signing gate checks the certificate against the Add-QM request pin. No CA is
created. The normal Add-QM authorization and state checks still apply.

~~~bash
# Set these to the approved inventory directory and private Add-QM request.
read -r -p "Approved inventory directory: " ADD_INV
read -r -p "Private Add-QM request: " ADD_REQUEST

bash bin/add-qm-existing-ca.sh plan "$ADD_INV" "$ADD_REQUEST" "$CA_CONFIG"
# Only after reviewing the plan and explicit request approval
bash bin/add-qm-existing-ca.sh prepare "$ADD_INV" "$ADD_REQUEST" "$CA_CONFIG" --ask-pass --ask-become-pass
# Only in the approved change window
bash bin/add-qm-existing-ca.sh activate "$ADD_INV" "$ADD_REQUEST" "$CA_CONFIG" --ask-pass --ask-become-pass
~~~

Prepare and activate change the target cluster. Do not run them for an existing
QM or a production environment without the normal change authorization.
Use the original immutable request and state for retries. A local lock does
not coordinate other controllers.

## Remaining enrollment stages

Replication activation alone does not register Web or enable monitoring.
Use the approved monitoring enrollment, application and Web workflows documented
in [Bulk QMs](BULK-QUEUE-MANAGERS.md),
[Application](ADD-QM-APPLICATION.md) and [Web](WEB-CONSOLE.md).
The application and remote-admin leaf signing approval remains separate.
Do not infer successful browser login, CCDT failover or metrics from a
successful CA preflight. Verify each stage with its existing acceptance checks.
Runtime-discovered unknown QMs are not automatically authorized for Web access.

## Optional local endpoint signing

`bin/sign-existing-endpoints.py` signs only application-server and
remote-admin CSRs for an already prepared, immutable Add-QM operation.
It uses the existing CA configuration, validates the application plan and
requires an explicit per-role approval file with exact CSR file hashes.
It does not sign application-client identities. Those clients retain their
own private keys and follow the existing approved client PKI process.

Complete the existing approved prepare stages first. For remote admin,
prepare the application and Web PKI stages using the Web runbook. The
controller must contain the fetched public CSRs and the private state
directories. Preserve all existing keys, plans and checkpoints.

Approval file example, stored outside Git with mode 0600

~~~yaml
queue_manager: REPLACE_WITH_APPROVED_QM
role: application_server
ca_sha256: REPLACE_WITH_APPROVED_CA_DER_SHA256
csr_sha256:
  REPLACE_WITH_INVENTORY_NODE: REPLACE_WITH_SHA256_OF_CSR_FILE
~~~

Include exactly all three nodes. For remote admin use `remote_admin`.
The CSR hashes are SHA256 of the exact PEM files. Review each CSR subject,
key and operation against the approved plan before authorizing issuance.
The tool constructs SAN and EKU from the application plan and identity
contract. CSR extensions are not copied. A repeated run checks existing
leaves and refuses mismatches.

Create the required private output directories under the original state
only after reviewing the plan. Application outputs go to
`application/signed/server-<node>.crt`. Remote outputs go to
`web/bundle/issued/<node>.crt`. Supply the pinned public CA certificates
and approved client certificates at the locations specified in the
Application and Web runbooks. No CA private key belongs in these directories.

~~~bash
read -r -p "Original absolute Add-QM state directory: " ADD_STATE
read -r -p "Private approved issuance YAML: " ISSUE_APPROVAL

# Run only after independent approval of this exact CSR set.
python bin/sign-existing-endpoints.py \
  --state "$ADD_STATE" --ca-config "$CA_CONFIG" \
  --approval "$ISSUE_APPROVAL" --authorize-issue
~~~

Update the private Web request's leaf pins from the approved issued
certificates before import, and use the existing validation/import gates.
The signer does not run Ansible, register Web, activate listeners or change
monitoring. Keep issuance approvals in the protected change record.
The controller holds unencrypted CA keys in this lab workflow. Production
requires an organizational PKI authorization, protected key storage,
revocation and rotation procedures. Do not enable unattended signing.
