# Remote admin signer candidate

Requires the application signer, approved immutable Add-QM and application plans, application certificates, and remote CSR preparation using the existing Web PKI workflow. Use a separate approved remote-admin CA. Private endpoint keys remain on their originating nodes.

Run `python bin/sign_add_qm_remote.py --help`. Supply the original per-step inventory and add request, approved Web configuration (including distinct temporary node client pins for preparation), an explicit YAML node-to-CN mapping matching the existing Web identity policy, CA certificate and key, and validity days. The tool publishes `web/bundle` atomically and emits the final Web configuration with actual client pins. Review and save this configuration privately before import. Existing bundles are validated and never overwritten. Do not remove a bundle to retry an import; investigate partial imports separately.

The existing validator still requires the legacy mqrweb identity convention; arbitrary identities require a coordinated policy migration. This candidate does not provision CA roots, modify Web configuration on nodes, or perform import. Test with `python -m unittest discover -s tests -p test_sign_add_qm_remote.py -v`. Rollback before operational use: remove only the three candidate source files after reviewing git status. Never delete operational PKI state.
