# Late application lab CA integration

Use only for explicitly approved developer_lab deployments. Supply a private JSON/YAML template with the normal application fields, `authorize_application: false`, and omit both CA pins. Use a private existing parent directory for CA storage and candidate output, outside the repository. Never transfer CA keys to MQ nodes.

```bash
.venv/bin/python bin/late_application_ca.py --batch "$STATE" --qm "$QM" --template "$TEMPLATE" --ca-dir "$CA_DIR" --output "$CANDIDATE" --days "$CA_DAYS" --authorize-lab-ca
```

The command validates the completed batch, provisions or verifies independent roots, freezes the late plan and publishes an unapproved candidate. Review the printed fingerprints independently before copying the candidate to a private approved configuration and setting authorize_application true. The existing late runner accepts the approved configuration and CA paths. No activation is performed here. Retry with identical inputs; do not delete CA state or frozen plans to bypass drift. External CA workflows remain unchanged. The integration unit test mocks provisioning and plan validation; live enrollment is not covered.
