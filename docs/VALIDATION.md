# Validation status

RC6 is an implementation candidate. Source validation and fixtures do not certify new runtime behavior. Previous deployment evidence is not proof of the RC4 installer. New four-VM runtime qualification remains mandatory.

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

## RC4 additional gates

| Gate | Required result |
|---|---|
| Peer DNS | All peers resolve on every MQ node; DNS SANs verify; no IP replication literals |
| Discovery | Trusted scraper and local probes succeed; untrusted remote access denied; only healthy local active QMs advertised |
| Monitoring | Explicit Node Exporter and MQ monitoring stages, NGINX exporter from offline bundle; independent QM labels and no-target alert |
| Central rules | promtool checks, actual target ingestion and controlled failover scrape-gap measurement |
| Known open gaps | Underscore QM name support has source fixtures, not runtime qualification; remote web behavior, arbitrary runtime QM enrollment and external HAProxy topology are not qualified |

Do not infer full production parity from passing static fixtures. No clean four-VM run or external HAProxy validation was performed during this review.

## RC5 new-QM gates

See [production qualification](PRODUCTION-QUALIFICATION.md) and [application provisioning](ADD-QM-APPLICATION.md). GitHub CI runs fixtures and syntax checks, not a live IBM MQ cluster. The old release SHA256SUMS and VALIDATION-LOCAL.txt are historical package evidence, not a checksum of the current Git tree. Git commit identity identifies current source. Media and offline DEB integrity checks remain mandatory.

## RC6 additional gates

See [RC6 validation evidence](RC6-VALIDATION.md), [upgrade](UPGRADE-RC6.md)
and [capacity planning](CAPACITY-PLANNING.md). The 27-QM tests exercise planner,
capacity and monitoring fixtures, not live IBM MQ. Registration readback
is distinct from authenticated MQ session and browser authorization evidence.
Controller operations cannot be considered distributed-lock protected.
No backup/DR or automatic certificate rotation is qualified.


## RC7 validation status

RC7 automated validation and outstanding production gates are recorded in [RC7-VALIDATION.md](RC7-VALIDATION.md). CI covers repository tests, source scanning, Ansible syntax and the new systemd Web reconciler service/timer unit syntax. These checks do not replace live IBM MQ 10.0.0.5, mTLS, three-node failover, Web Console authentication or 27+ QM workload testing.
