# PKI and trust boundaries

For one QM the controller generates six independent direct-root trust anchors: web-frontend, web-backend, replication-QM, application-server-QM, application-client-QM and remote-admin-QM. Fourteen leaf endpoints for one client: frontend 1, web backend 3, replication 3, app server 3, remote-admin clients 3, app client 1. RSA >=3072, SHA256, CA BasicConstraints and key usage, leaf SAN/EKU and CSR public-key matching checked. Frontend DNS SAN from inventory; backend common DNS SAN plus node name/address; Native HA replication leaf SAN uses the inventory `replication_address` DNS hostname (no replication IP SAN). Application endpoint SAN uses the node identity and configured application address. Client leaves use clientAuth and exact certificate CN. No reuse of former lab CA or passphrase.

New lab CAs and all signed endpoint certificates are valid for ten calendar years from their X.509 start date, with a five-minute clock-skew allowance at issuance. Each leaf shares its issuer’s validity window. A February 29 start expires on February 28 in the tenth year. This policy applies to the private lab PKI. Existing installs retain their original certificates and expiry dates.

Controller state contains `plan.json`, `csr/`, `bundle/ca/`, `bundle/issued/`, `ca-private/`, `client-private/`, CA pins and CCDT. Only signed public material goes back to servers. Client private key delivery must use an authenticated protected channel or secret manager. Public trust roots may be distributed after independent fingerprint verification. NGINX stores separate frontend/backend roots under `/etc/fourvm-nginx-tls`; MQ per-QM CMS repositories are under `/var/mqm/qmgrs/<QM>/ssl/`. JKS on each mqweb node. Restrict key/stash permissions and back up encrypted. Renewal/rotation is **not** automated; never rerun fresh installer to rotate a certificate. Prepare a reviewed maintenance/rotation plan, including trust overlap and rollback, before expiry.

Public-only checks (from controller with actual environment paths):

```bash
STATE=$(python -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["release_state_dir"])' "$CFG")
python bin/pki_policy.py "$STATE/bundle" --inventory "$INV" --security "$ENV_DIR/security-inputs.yml"
python bin/csr_policy.py "$STATE/csr" --inventory "$INV" --security "$ENV_DIR/security-inputs.yml" --bundle "$STATE/bundle" --pins "$STATE/ca-pins.json"
openssl x509 -in "$STATE/bundle/ca/web-frontend.crt" -noout -subject -issuer -dates -fingerprint -sha256
```

Pins generated during initial sign detect later drift but are not independent third-party CA approval. Confirm organizational CA policy separately.
