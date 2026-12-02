# Backup and restore policy (not an automated DR solution)

Native HA replication is not a backup. It does not protect against logical deletion, operator error, credential loss or simultaneous site failure. Use an approved IBM MQ-consistent backup procedure and storage policy; determine RPO/RTO, test restore in isolated environment and verify exact IBM release. Do not copy live `/var/mqm` as if it were a consistent backup. Preserve private controller state, encrypted Vault, inventory and configuration in approved encrypted access-controlled backup; protect CA/client keys and service key repositories, stash files, mqweb AES/keyfile and remote definitions. Maintain independently stored passphrases in a password manager. Preserve media hashes and repo version, not proprietary media in Git. Back up NGINX config/public roots and required private key securely. Never put runtime material in source repo.

For a failed fresh install, preserve evidence and restore clean snapshots externally with separate authorization. For real data recovery use documented IBM procedure and test recovery of queue data, TLS trust, authorization, remote registrations, service state and reconnect. Do not use the fresh installer for restore/adoption. Automated backup, rotation and recovery playbooks are not supplied.

## Replace the Ansible controller

1. Record the deployed Git commit, controller dependency versions, wheelhouse or approved package source, MQ media hash, and the current inventory and deployment inputs. Copy the protected environment directory and controller state as a consistent snapshot using encrypted backup and transfer.
2. On the replacement Linux controller, check out the required revision and build the Python 3.12 environment from `requirements.txt` or the verified offline wheelhouse. Re-enroll the target SSH host keys using verified fingerprints and restore the authorized SSH authentication method. Ensure the replacement controller can reach the target SSH ports and resolve the console name.
3. Restore the original inventory, security inputs, encrypted Vault, and state. Preserve private directory/key permissions. Restore the approved package bundles and MQ media. Update only the controller-local absolute paths in `deployment.yml`: `mq_media_path`, `ubuntu_mq_deb_dir`, `ubuntu_nginx_deb_dir`, `release_state_dir`, `release_security_inputs`, and `release_vault_file`. Keep MQ/NGINX host identities, ports, certificate subjects and existing CA pins.
4. With `INV` pointing to the restored inventory directory and `CFG` to the restored deployment file, run:

```bash
bin/run validate "$INV"
bin/run controller-check "$INV" "$CFG"
ansible-vault view --ask-vault-pass "$VAULT" >/dev/null
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
```

Set `VAULT` to the restored path in `release_vault_file` before the Vault check. Omit SSH/sudo password prompts when the configured authentication does not require them. The controller check validates the media and dependency bundles, signed certificate chain, original CA pins, and private key matches without connecting to any VM. The web check validates the existing deployment from the new controller. After those checks, move scheduled operations to the new controller.
