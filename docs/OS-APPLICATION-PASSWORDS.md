# Managed OS credentials for application connections

This separate playbook changes passwords of existing restricted OS accounts
on the MQ nodes. It does not configure MQ, TLS, Web or listeners. The
password change affects the OS identity across all queue managers.

## Important compatibility gate

The existing application enrollment currently requires password-locked
identities and certificate authentication. Do not run this password
playbook as part of that workflow until password-based application
enrollment and its verification have been implemented and qualified.
Web must continue using its separate mTLS channel and identity.

## Protected inputs

Use an encrypted Ansible Vault file outside the checkout containing
`mq_os_password_hashes`, a mapping of approved account names to Linux
SHA512 crypt hashes. Do not commit hashes or passwords. Generate hashes on
a trusted controller using an interactive password prompt, for example
`openssl passwd -6`, and enter the hash in the Vault using
`ansible-vault edit`. Treat hashes as secrets. Confirm the target identity
is non-interactive, has no privileged group membership, and is approved
for shared use. SSH restrictions must be checked independently.

After the compatibility gate and change approval, syntax-check the playbook
with the approved inventory. In check mode the password task can report a
prospective change. An actual run changes credentials on all inventory MQ
nodes. Supply the encrypted Vault with `-e @/absolute/private/file.yml`,
`--ask-vault-pass`, and explicit `mq_os_password_change_approved=true`.
Never supply a password or hash on the command line. Coordinate clients and
retain the approved credential recovery process before rotation.

~~~bash
ansible-playbook -i "$INV_TEST/hosts.yml" os-passwords.yml --syntax-check
~~~

The helper validates the existing restricted OS account before modification.
The playbook suppresses task output containing hashes. A failure may leave
some nodes updated. Inspect through authorized access and reconcile under
the same change window.
