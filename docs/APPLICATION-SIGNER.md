# Application CSR signer (candidate)

This additive tool signs prepared application CSRs with two separately approved existing CA certificates and matching private keys. It does not generate roots, client private keys, or change MQ. Run on the authorized offline signing controller only. Keep client keys on the client. Copy only client CSR files (`client-<identity>.csr`, mode 0600) to a private 0700 directory. CA keys must be 0600; never commit them. Use the original per-QM inventory and request, not the final inventory. Follow ADD-QM-APPLICATION.md for plan and prepare, including approval and DNS checks.

```
.venv/bin/python bin/sign_add_qm_application.py \
  --inventory "$ORIGINAL_INVENTORY" --add "$ADD_REQUEST" \
  --application "$APP_CONFIG" --server-cert "$SERVER_CA_CERT" \
  --server-key "$SERVER_CA_KEY" --client-cert "$CLIENT_CA_CERT" \
  --client-key "$CLIENT_CA_KEY" --client-csrs "$CLIENT_CSR_DIR" \
  --days "$APP_CERT_DAYS"
```

Validity is explicit (31–3650 days, additionally capped by CA expiry and existing policy). The signer verifies the original replication bundle and application checkpoint, derives all names from the approved plan, checks key uniqueness, issues exact server/client EKUs and publishes atomically without replacement. Re-run with identical inputs to verify the existing bundle. A mismatch fails closed; do not delete or overwrite a deployed bundle. The existing activation workflow remains unchanged. This candidate does not yet implement CA provisioning, remote admin signing, bulk integration, or a new activation-time manifest gate. Do not activate until firewall and application approvals are reviewed.

Test: `.venv/bin/python -m unittest discover -s tests -p 'test_sign_add_qm_application.py' -v`. Rollback before use: remove only the three newly added files after checking local edits. No MQ rollback is needed for installing these source files alone.
