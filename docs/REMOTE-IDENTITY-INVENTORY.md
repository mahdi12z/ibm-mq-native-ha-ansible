# Remote identity inventory candidate

Read-only preflight for a separate site YAML candidate. Copy the existing site YAML to a private candidate file and add `remote_admin_identities`, a mapping of every MQ inventory alias to its dedicated bridge account. Supply occupied application and web accounts using repeated `--occupied` arguments. Missing maps require explicit `--legacy`; null maps are rejected. Existing topology and safety gates are validated without mutation.

Run `python bin/remote_identity_inventory.py --inventory INVENTORY --site-candidate CANDIDATE`. Output is not deployment approval. The field is supported by new plans, but do not install a different map into a running deployment or an existing immutable inventory snapshot. The candidate itself performs no mutation or deployment approval. Old inventories without the field retain the exact legacy mapping and fingerprints. See [the identity contract](REMOTE-IDENTITY-CONTRACT.md).

Test: `python -m unittest discover -s tests -p 'test_remote_identity_inventory.py' -v`.
