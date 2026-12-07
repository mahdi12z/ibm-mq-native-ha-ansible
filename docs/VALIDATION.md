# Validation status

RC3 is an implementation candidate. Source validation and fixtures do not certify new runtime behavior. Previous deployment evidence is not proof of the RC3 installer. New four-VM runtime qualification remains mandatory.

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
| Repeatability | verify/audit repeatedly; test fresh install and supported checkpoint recovery; unknown partial state must fail closed |
| GitHub | independent secret scan, private repo, CI pass, no media or runtime material |

No commercial license approval, live failover/reboot, installed MQ schema, actual MQ command/JKS/CMS/Liberty behavior, client auth or UI login was verified by this packaging run. Do not tag stable or claim production readiness until independently reviewed evidence passes. The older `VALIDATION-LOCAL.txt` is historical evidence only. See current GitHub Actions for source validation and record new lab acceptance privately.
