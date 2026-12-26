# Late application plan candidate

Offline controller-only planning. Requires a completed batch, original immutable snapshots, verified replication certificates, and a private application YAML with actual approved CA pins and `authorize_application: false`. No remote commands, CA creation, or listener activation. The candidate is stored separately under `late-application-plans/<QM>.json`; identical retries are accepted, changed inputs rejected. Do not edit the original batch journal. This is not an activation authorization; a future enrollment runner must verify the candidate and explicit approval before invoking the existing wrappers.

```sh
.venv/bin/python bin/late_application_plan.py --batch "$STATE" --qm "$QM" --application "$APP_CONFIG"
```

Tests: `python -m unittest discover -s tests -p test_late_application_plan.py -v`. Replication verification is mocked in these tests; live enrollment is not tested. Rollback of the code only: remove the three newly added files after review; retain any generated candidate as audit evidence.
