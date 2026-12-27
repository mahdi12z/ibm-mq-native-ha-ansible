# Application CA provisioning (developer lab)

Additive controller-only candidate. Requires an approved immutable Add-QM request and verified replication certificate bundle. Use the original per-QM inventory snapshot, not the final inventory. No MQ commands or remote changes occur.

Create a dedicated private parent directory outside the repository and Add-QM state (0700). Run:

```bash
.venv/bin/python bin/provision_add_qm_application_ca.py \
  --inventory "$STEP_INVENTORY" --add "$ADD_REQUEST" \
  --output "$CA_OUTPUT" --days "$CA_VALIDITY_DAYS" --authorize-lab-ca
```

Output is a JSON mapping of application server/client SHA256 pins for review and insertion into the application request before approval. Each root has a separate RSA key; keys are unencrypted PEM with mode 0600 under a private directory. Protect and back up this directory; never commit or distribute private keys. Production CA issuance remains external. Existing root validity policy caps duration at ten calendar years. Retry with identical inputs validates existing files without overwrite; mismatches stop. Do not delete a CA used by issued certificates. No automatic trust approval, application activation or bulk integration is performed by this command.

Test: `.venv/bin/python -m unittest discover -s tests -p test_provision_add_qm_application_ca.py -v`.
