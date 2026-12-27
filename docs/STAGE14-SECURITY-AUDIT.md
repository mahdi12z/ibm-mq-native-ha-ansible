# RC7 Stage 14 — source security hardening and regression gate

Scope: Stage 11 controller source plus Stage 12–13 Web enrollment patch.
This is a forward-only source candidate; no MQ node, inventory, Vault, signed
certificate, deployed unit or batch journal is modified by applying this patch.
No new queue manager, host, user or port is fixed in source. The existing
three-member Native HA contract and explicitly approved monitoring port map
remain unchanged. Do not start a live enrollment from this gate.

## Changes and rationale

| Finding | Hardening |
| --- | --- |
| Frozen input checked only before some remote actions | Recheck approved app, Web snapshot, runner plan, signed config, signing result and public bundle immediately before and after each relevant child invocation. Stop without advancing checkpoints on drift. Batch inputs are bound before the runner writes state. |
| Multiple selected QMs could share a remote CA | Compare certificate pins and CA public-key SPKI for the entire selected set before calling any remote runner. Reissued root with reused key is also rejected. Replication trust is not changed. |
| Private files could have alternate hardlink paths | Require one link for bulk private inputs and signer-controlled files. |
| CMS readback accepted extra trusted aliases | Check the exact expected aliases and types before certificate extraction/pin checks. |
| Weak role status checks | Require one local header, exactly the inventory peer set, healthy synchronized peers with zero backlog and exactly one Active, matching the local role. Reject duplicate fields. |
| Readback permitted additional rights and did not verify inherited Web rules | Require exact effective rights on the five known bridge profiles, inherited default deny and no conflicting matching wildcard rules. |
| Reconciliation verifier exposed enrollment flags | Ordinary command-line verifier no longer accepts security mutation flags. The three explicitly approved security tasks invoke a separate in-memory entry point. The underlying module still contains the enrollment functions; this is CLI isolation, not a sandbox or OS privilege boundary. |

Tests exercise negative paths, arbitrary identities and 27-QM selection using
fixtures. Certificate signatures/keys are exercised by the existing signer
tests. Exact permissions may reject previously overprivileged accounts rather
than automatically remove grants. No automatic policy repair is performed.

## Apply and verify on the controller

As the existing authorized repository operator, upload the source-only archive
and extract outside the checkout. Verify the archive checksum supplied with
the delivery before applying. From the existing project root:

```bash
PATCH_DIR=$(mktemp -d /root/rc7-stage14.XXXXXXXX)
tar -xzf /home/dev/rc7-stage14-audit.tar.gz -C "$PATCH_DIR"
git apply --check "$PATCH_DIR/stage14.patch" &&
git apply "$PATCH_DIR/stage14.patch"
env -u PYTHONPATH .venv/bin/python -m unittest discover -s tests -p 'test_stage14_security.py' -v
bash bin/validate-stage10.sh
git diff --check
```

All commands are source-only. The preexisting regression gate includes full
unit tests, basic source scan, shell syntax and Ansible syntax checks. If any
check fails, stop and retain the output. Do not run `--enroll` or
`--authorize-tls-refresh` as part of this stage.

## Recovery and residual security risks

* Existing same-controller UID/file-descriptor lock is not distributed;
  coordinate other controller hosts and manual MQ changes. Checks before and
  after subprocess execution do not eliminate adversarial same-UID TOCTOU.
* Batch CA isolation is limited to the selected manifest; this does not
  establish a site-wide CA registry or detect reuse in an unrelated batch.
* Effective OAM is checked on the documented five profiles, not every MQ
  object or overlapping group definition. The source scan is a basic marker
  scan, not a complete dependency/SAST/secret audit.
* Inherited Web rule checks are conservative and use matching channel
  patterns; full live trust-scope verification and actual IBM MQ/GSKit/Java
  output compatibility must be established in the authorized lab. The
  application preflight still checks the wider trust scope before enrollment.
* The security-started checkpoint remains deliberately non-replayable when
  completion evidence is missing. Even a failed preflight that has recorded
  security-started requires manual inspection; never delete it to force retry.
* TLS refresh may disconnect clients of the selected QM. Require a maintenance
  window, verified JKS/CMS backup and explicit approval for live tests.
* For source-only rollback, first ensure no intervening edits conflict:
  `git apply -R --check "$PATCH_DIR/stage14.patch"` then
  `git apply -R "$PATCH_DIR/stage14.patch"`. This does not roll back live
  security state; do not use it as a live MQ recovery procedure.

Stage 14 passes only when the controller regression and syntax gate passes.
Stage 15 (live lab acceptance) remains separate: check positive and negative
mTLS, readback on all members, client reconnect, role change and monitoring,
browser authenticated access, recovery and no changes to unrelated QMs.
