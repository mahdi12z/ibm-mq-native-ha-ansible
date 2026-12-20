# RC6 source validation and limitations

Validation date: 2026-12-20 (Asia/Tehran). Base source:
`8b903edc9e1e7c9d431fad1fdb8b8cc092d1f9ca` (RC5). The RC6 Git commit
identifies this candidate; no production deployment occurred. Local source
tests use a fresh Python 3.12.16 environment with the direct pins from
requirements.txt and ansible-core 2.21.7. The actual dependency resolution is
point-in-time; the requirements are not a fully locked transitive wheelhouse.

## Results

| Gate | Actual result |
|---|---|
| Local validation | PASS (125 tests across 19 invoked test modules; 22 Ansible playbook syntax checks) |
| Focused Python lint | PASS (E9/F63/F7/F82) |
| Bash syntax, topology contract, source scan | PASS |
| Dependency resolution | PASS (pip check; pip-audit 16 packages, no known vulnerabilities after fix) |
| Static analysis | 8 existing Bandit flags, no new medium/high flags; see review below |
| IBM MQ runtime / load / Web authentication | NOT RUN; independent lab evidence mandatory |

## Commands and evidence

- `bin/run validate inventories/example`: source contract, source scan, each
  Python test module in isolation, Bash syntax and real Ansible syntax checks.
  This is source-only with fictional documentation inventory; no target contacted.
- `ruff check --select E9,F63,F7,F82 bin acceptance monitoring roles tests`:
  focused Python syntax/undefined-name lint. This is not exhaustive style lint.
- `python -m pip check`: checked the tested controller virtualenv.
- `pip-audit --path <venv>/lib/python3.12/site-packages`: audited installed
  dependency resolution, 16 packages.
- `bandit -r bin acceptance monitoring roles -ll -ii`: medium/high confidence
  and severity scan, with base-vs-candidate comparison. Findings assessed below.
- Actual service-runtime tests were not performed; the Ansible local RPC execution
  simulation attempted separately could not initialize its local RPC server.
- `promtool`, real IBM MQ/Liberty, licensed test cluster, client SDK and real
  workload were not available. No claims are made for production capacity,
  authenticated UI sessions, persistent-message recovery or outage-free rotation.

## Security review

Initial dependency audit on the RC5 pin found 13 report entries (seven distinct
advisory identifiers) in cryptography 46.0.4, including PYSEC-2026-35,
PYSEC-2026-36, PYSEC-2026-2141, PYSEC-2026-3552, PYSEC-2026-3553,
PYSEC-2026-3554, and GHSA-537c-gmf6-5ccf. After installing 50.0.0, the
same audit reported no known vulnerabilities in the current resolved environment.
No real target packages were scanned. Rebuild the approved offline wheelhouse.

Bandit reported eight pre-existing findings on both the base and candidate
and no new medium/high findings at the selected threshold. Review:

- B506: custom YAML loader subclasses `yaml.SafeLoader` and rejects duplicate
  mapping keys; do not replace it with a general unsafe loader.
- B324: installed NGINX conffile drift check compares Debian's legacy recorded
  MD5, not a cryptographic trust check; keep signed package and approved media
  integrity gates. It is not a defense against a maliciously crafted collision.
- B104: supported all-interface monitoring binding is subject to explicit
  management/network allowlists and approval. Review target exposure.
- B108: existing paths used for read-only inspection or secure randomized
  temporary client test directories. Verify target permissions and isolated-lab
  execution; do not run the security client test against business queues.

The basic source scan is conservative, not a guarantee of no secrets or
vulnerabilities. No real Vault, credentials, data, keys or package media were
included in this review or committed. Manual review and a real environment
security test remain required. No dedicated independent penetration test,
comprehensive Ansible Lint or functional performance benchmark was run.

## Qualification decision

**Implemented source candidate, not runtime-certified.** Real validation
requires production-like staging with the exact installed MQ version and
license, 27+ independent HA groups, approved certificates, actual console
login and remote session, controlled one-node failure and preserved workload.
Full cluster Backup/DR remains separate. See [production qualification](PRODUCTION-QUALIFICATION.md)
and [handover](RC6-HANDOVER.md).
