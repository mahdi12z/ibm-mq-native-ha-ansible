# Validation status

RC2 is an implementation candidate. Source archive CRC and all 61 original SHA256 entries checked before editing. Previous manual lab evidence is not proof of this clean installer. No targets contacted by packaging work; old CA fix excluded. Exact new runtime qualification remains mandatory.

| Gate | Required result |
|---|---|
| Local source | YAML/Python/shell checks, fixtures, secret review and real Ansible syntax |
| Offline artifacts | Approved publisher digest, exact DEB metadata, dependency closure on clean matching image |
| Clean room | Fresh four VMs, one complete deploy, no manual repair |
| Native HA | 1 Active / 2 Replica per QM, secure replication logs, zero backlog, 3/3 quorum |
| Remote console | Three verified remote registrations, login and correct admin/RO/user rights |
| TLS | Separate valid frontend/backend roots, valid SAN, DNS and negative Host/SNI/IP checks |
| Application | positive PUT/GET, denied absent/untrusted/wrong-DN certificate, cross-channel and unauthorized OAM denial |
| Failover | controlled single active stop, new leader, persistent message survives, client reconnect, recovered full sync |
| Web outage | verify service remains accessible and log-correlated backend switch |
| Reboot | single node returns with unchanged keys and data, all services active/enabled, full sync |
| Multi-QM | repeat with >1 QM; independent role changes, different ports and client identity |
| Repeatability | verify/audit repeatedly; deploy deliberately refuses existing/partial state (not convergent update) |
| GitHub | independent secret scan, private repo, CI pass, no media or runtime material |

No commercial license approval, live failover/reboot, installed MQ schema, actual MQ command/JKS/CMS/Liberty behavior, client auth or UI login was verified by this packaging run. Do not tag stable or claim production readiness until independently reviewed evidence passes. See `VALIDATION-LOCAL.txt` for exact local test record.
