# Remote admin CA provisioning (developer lab)

After application signing, use the original immutable Add-QM inventory and request:

```sh
.venv/bin/python bin/provision_add_qm_remote_ca.py --inventory "$STEP_INV" --add "$ADD_REQUEST" --output "$PRIVATE_REMOTE_CA_DIR" --days "$CA_DAYS" --authorize-lab-ca
```

The output directory must be new or an exact matching checkpoint, outside the repository and add state, with a private existing parent. The tool returns the issuer CN and SHA256 pin for the reviewed Web configuration. Pass the resulting remote-ca.crt and remote-ca.key to the existing remote signer. Never copy the key to MQ nodes or Git. Back up private CA storage securely. No service changes occur. A mismatched checkpoint or insecure key fails closed; do not delete or replace an enrolled CA to retry. Production CA issuance is outside this lab tool's scope. Existing web identity mapping remains unchanged. This tool checks existing CA pins and key separation, not live application activation.

Test: `.venv/bin/python -m unittest discover -s tests -p test_provision_add_qm_remote_ca.py -v`.
