# Existing QM policy review

Generate a read-only plan from the private report produced by
inspect-existing-qms.yml. This tool does not enroll, modify, or authorize QMs.
It does not verify actual client authentication or CA trust.

Create a private JSON file mapping observed QM names to policies. Example
names are placeholders. Omitted QMs retain their configuration.

~~~json
{
  "EXAMPLE_A": {"application_auth": "preserve", "web": "enroll_mtls"},
  "EXAMPLE_B": {"application_auth": "os_password", "web": "enroll_mtls"},
  "EXAMPLE_C": {"application_auth": "mtls", "web": "preserve"}
}
~~~

~~~bash
umask 077
read -r -p "Private policy JSON path: " POLICY_FILE
python bin/plan-existing-qms.py --report "$AUDIT_DIR/report.json" \
  --policies "$POLICY_FILE"
~~~

Policy changes require a separate reviewed implementation. Never use an
add-QM creation checkpoint to adopt an existing QM. Review HA health, current
channels and CA pins, Web identities, CCDT, rollback and application access
before authorizing any change. Preserve working mTLS channels by default.
