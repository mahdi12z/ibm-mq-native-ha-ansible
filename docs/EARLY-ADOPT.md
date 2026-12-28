# ChlauthEarlyAdopt file maintenance

This optional playbook changes only the explicit spelling in the selected
queue managers' Channels stanza. IBM documents `Y` and `N`. A file containing
`Yes` does not establish its effective runtime interpretation. The helper
accepts only the exact existing values `Yes` and `Y`; other values require
manual review. It never restarts MQ or changes CONNAUTH, channels, certificates,
or application permissions.

## Inputs

Supply an inventory and a private variables file outside Git. Set
`early_adopt_qms` to the reviewed selection and
`early_adopt_protected_qms` to all QMs to exclude. Set
`early_adopt_state_dir` to a canonical root-owned mode 0700 directory on each
node and `early_adopt_change_id` to a unique change identifier. Inventory must
provide mq_install_path, mq_data_root, mq_installation and mq_queue_managers.
Do not run concurrently with other MQ configuration work.

Example variables for this review, to be adapted to the site:

```yaml
early_adopt_qms: [MAHDI, TESTQM]
early_adopt_protected_qms: [FARA]
early_adopt_state_dir: /var/lib/ibm-mq-early-adopt
early_adopt_change_id: change-review-001
```

## Review and apply

```bash
ansible-playbook -i "$INV_TEST/hosts.yml" early-adopt.yml -e "@$EARLY_CFG" --ask-pass --ask-become-pass
```

Review every node and the approved change window. Apply only with explicit
approval:

```bash
ansible-playbook -i "$INV_TEST/hosts.yml" early-adopt.yml -e "@$EARLY_CFG" \
  -e early_adopt_mode=apply -e early_adopt_approved=true --ask-pass --ask-become-pass
ansible-playbook -i "$INV_TEST/hosts.yml" early-adopt.yml -e "@$EARLY_CFG" \
  -e early_adopt_mode=verify --ask-pass --ask-become-pass
```

Verification checks the file only. Do not assume a running QM has loaded
the change. Plan any required restart in a separate approved maintenance
window, one QM at a time, following Native HA procedures and verifying
connections and replication after recovery. Never restart all replicas
simultaneously. No restart is performed here.

## Rollback

Use the same inventory, variables, change ID and protected list. Rollback
requires the owned backup and rejects files changed by another operation.

```bash
ansible-playbook -i "$INV_TEST/hosts.yml" early-adopt.yml -e "@$EARLY_CFG" \
  -e early_adopt_mode=rollback -e early_adopt_approved=true --ask-pass --ask-become-pass
```

Rollback restores files only. Review runtime state and any required restart
separately. An interrupted operation can leave an incomplete journal. Stop
and inspect the root-only state directory before retrying. Do not remove
backups while the change is in use.
