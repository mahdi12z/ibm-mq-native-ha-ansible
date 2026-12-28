# Existing password-App QM: constrained Web security enrollment

This is a restricted adoption path for three-node Native HA. It preserves the
App channel, password and grants. It requires an existing canonical application
CMS (SSLKEYR under qmgrs/<QM>/ssl/application/keystore, labels site-ca,
client-ca and qm-application), IDPWOS, CHLAUTH enabled, an exact password
USERMAP and default-deny rules. Other non-system channels or unexpected trust
entries cause rejection. The shared CMS receives only the pinned public
remote-admin CA; the new channel and its dedicated Web identities receive
separate OAM grants. TLS refresh can interrupt existing connections.

## Prerequisites

Use the complete current inventory and the existing CA config and encrypted
Web Vault. Existing Web backend OS identities must have isolated primary
groups and pass the existing identity verification. Node-local client.jks,
trust.jks and request.csr must already be provisioned and pinned as described
in [EXISTING-QM-WEB](EXISTING-QM-WEB.md). The current implementation does not
bootstrap those files for external QMs. Do not copy private keys between
nodes. A different CMS layout or additional application channels require
a reviewed adapter. The application contract below describes observed
settings; it does not authorize changes to App.

Create a private application contract outside Git:

```yaml
authentication: os_password
application_channel: REPLACE.APP.SVRCONN
application_users:
  - replaceapp
```

Prepare the private Web request using existing-qm-web.example.yml and
independently approved certificate pins and DNS. Set its state_dir to a
new private 0700 directory outside Git. Review CA, schema and Vault paths.
The Web channel must be distinct from the App channel.

## Preflight

```bash
source .venv/bin/activate
umask 077
read -r -p 'Current inventory directory: ' INV
read -r -p 'Private Web request: ' WEB
read -r -p 'Private application contract: ' APP_CONTRACT
bash bin/existing-qm-web-security.sh "$INV" "$WEB" "$APP_CONTRACT" \
  --ask-pass --ask-become-pass
```

This runs read-only security checks. A failure stops the workflow. The script
uses the existing Vault and prompts for its passphrase. Do not print secrets.

## Enroll and register

Only in the approved maintenance window, after reviewing the preflight and
request, run:

```bash
bash bin/existing-qm-web-security.sh "$INV" "$WEB" "$APP_CONTRACT" \
  --authorize-tls-refresh --ask-pass --ask-become-pass
bash bin/existing-qm-web.sh verify "$INV" "$WEB" --ask-pass --ask-become-pass
```

Registration must be explicitly approved in the Web request. The script
records a private started journal before security writes. It refuses a second
write after an interrupted or completed operation. Use the registration
verify command for readback. Inspect partial CMS, channel and OAM changes
with the site owner before recovery. Never delete the journal to bypass
the guard. Existing registration rollback does not undo TLS or OAM.

## Monitoring

Use the complete inventory and a reviewed monitoring config for all QMs.

```bash
read -r -p 'Private monitoring config: ' MON
ansible-playbook -i "$INV/hosts.yml" monitoring.yml -e "@$MON" --syntax-check
# After approval
ansible-playbook -i "$INV/hosts.yml" monitoring.yml -e "@$MON" --ask-pass --ask-become-pass
ansible-playbook -i "$INV/hosts.yml" monitoring/verify.yml -e "@$MON" --ask-pass --ask-become-pass
```

See [MONITORING](MONITORING.md) for Prometheus, federation and Grafana.
Monitoring changes its own OAM and MQ monitoring settings. Check queues in
the browser, current Active metrics and prior QMs. Test failover only in an
approved window using [FAILOVER](FAILOVER.md). Live MQ acceptance is pending.
