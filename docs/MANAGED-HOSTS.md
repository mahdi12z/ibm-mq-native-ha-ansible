# Inventory-managed hosts entries

The optional `configure-hosts.yml` playbook manages a marked block in
`/etc/hosts` on all three MQ nodes and the NGINX node. It reads
`replication_address`, optional `mq_client_connection_host`,
`ansible_host` and `nginx_public_fqdn` from the private inventory.
It leaves other entries intact, refuses conflicting unmanaged mappings and
backs up the original file when changing it. It verifies IPv4 resolution
through the system resolver after writing. It does not configure DNS servers.

Run after preparing the private inventory and before the installation audit.

```bash
ansible-playbook -i "$INV/hosts.yml" configure-hosts.yml --syntax-check
ansible-playbook -i "$INV/hosts.yml" configure-hosts.yml --ask-pass --ask-become-pass
```

Omit password prompts only when SSH keys and sudo are already configured.
Run the same command again to check idempotence. Do not use `--limit`.
The controller is unchanged by default. To include it, add
`-e mq_hosts_manage_controller=true` to the second command. This requires
local sudo. Use the same private inventory.

Additional names can be supplied in a private YAML file with
`-e @/absolute/path/to/extra-hosts.yml` using this structure:

```yaml
mq_hosts_extra:
  - name: proxy.example.invalid
    address: 192.0.2.10
```

Replace the example with approved environment values. The shared backend TLS
name is an SNI identity and need not resolve for this architecture. The frontend
name must resolve on browser clients as well. If a mapping conflicts with an
unmanaged hosts entry, review it and resolve the conflict explicitly.
A resolution failure after writing leaves the managed block in place for
inspection. Backups are saved beside the hosts file. Restore a reviewed backup
or remove only the marked block through an approved change if rollback is needed.
