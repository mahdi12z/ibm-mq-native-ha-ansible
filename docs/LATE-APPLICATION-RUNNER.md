# Late application runner (developer lab candidate)

Requires a completed isolated bulk batch, frozen late application plan, separately approved application YAML with identical settings except `authorize_application: true`, approved CA certificates and private keys, and externally generated client CSRs. Use the original per-QM inventory; never promote or edit the bulk journal here. One authorized controller only.

```bash
bash bin/late-application-run.sh "$BATCH" "$QM" \
  --application "$APPROVED_APP" --server-cert "$SERVER_CA" --server-key "$SERVER_KEY" \
  --client-cert "$CLIENT_CA" --client-key "$CLIENT_KEY" --client-csrs "$CLIENT_CSRS" \
  --days "$LEAF_DAYS" --ask-pass --ask-become-pass
```

This is a mutation command: do not run until firewall, client DNS, monitoring, CA and identity approvals are complete. The shell holds the existing cluster lock and Python passes FD 8 to the existing wrappers. Checkpoints are separate, private, immutable and bound to the frozen plan. Repeat the same command after a recoverable failure; a completed run re-verifies. Existing playbook guards reject mixed remote markers and partial keystore imports may require manual recovery. Never delete markers or regenerate keys to bypass a failure. No automatic rollback of remote objects. Verification is configuration/health readback, not an external client TLS handshake or failover test. CA creation and bulk orchestration remain separate.

Tests: `python -m unittest discover -s tests -p 'test_late_application_run.py' -v`. Mocked wrapper/signing tests are not live MQ tests. To remove an unused candidate, remove only the three added files after review; never remove live enrollment state.
