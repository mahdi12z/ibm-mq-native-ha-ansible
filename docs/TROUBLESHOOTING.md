# Troubleshooting

| Symptom | Action |
|---|---|
| `clean: false` | Existing MQ/NGINX/data/listener; stop; no deletion/adoption; use fresh targets |
| `MEDIA MEMBER SAFETY` fails | Review exact approved IBM archive; preserve validated safe JRE alias logic; never allow unrestricted symlinks/extraction |
| Offline APT simulation fails | Rebuild complete dependency bundle from matching clean reference and verify hash; no Internet fallback |
| MQ package/version mismatch | Review exact DEB metadata and selected release; no implicit upgrade/purge |
| Quorum 0/3 or no Active | Check native peer topology, replication ports and actual secure connection logs; do not disable TLS; inspect monitor unit and MQ logs |
| Remote registration MQWB1159E | Inspect sanitized invalid-property status; verify bare CCDT path and exact schema; use PTY not raw stdin to vendor; no credential in argv |
| Readback visibility mismatch | Accepted console string or single-item list only; do not authorize messaging or overwrite existing conflicting entry |
| mqweb credential encode fails | Inspect protected Liberty input method/vendor version, not raw password output |
| Frontend DNS mismatch | Network/DNS team correct external record; certificate SAN must match inventory; no IP bypass |
| TLS backend verify fails | Inspect public root/leaf SAN, expiry, SNI and CA fingerprint; no `proxy_ssl_verify off` |
| Old CA password forgotten | Not part of fresh install; do not change existing lab or import old CA; new environments generate new material |
| Partial install | Stop. Save sanitized failure context/private state separately. Never rerun clean deploy against partial state. Clean external snapshots/new targets after fix |

Read-only checks on actual hosts: `dspmq -o nativeha -x`, `dspmqweb status`, `systemctl status`, `journalctl -u ...`, `nginx -t`. Do not paste raw web XML, remoteqmgrs.json, Vault, private keys or process env. If Ansible hides a task output due to no_log, prefer a sanitized diagnostic code, do not remove no_log. See OPERATIONS and FAILOVER for recovery constraints.
