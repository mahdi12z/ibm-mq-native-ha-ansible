# Operations

On controller in activated venv, set `INV` and `CFG` to actual private environment paths. `bin/run verify "$INV" --ask-pass --ask-become-pass` is read-only. Check each node as root/authorized operator:

```bash
read -r -p 'Queue manager name: ' QM
sudo -u mqm /opt/mqm/bin/dspmq -m "$QM" -o nativeha -x
systemctl status "mqmonitor@$QM.service" mqweb.service --no-pager
sudo -u mqm /opt/mqm/bin/dspmqweb status
journalctl -u "mqmonitor@$QM.service" --since '-30 minutes' --no-pager
```

Expect one Active/two Replicas, 3/3 quorum, zero backlog and normal peers. Run `nginx -t`, `systemctl status nginx`, and inspect dedicated access/error logs on proxy. Use systemd to control monitor-managed QMs, not direct `endmqm` (monitor can restart it). Never stop another member while one down. Use externally approved patch/maintenance plan; no rolling upgrade or automatic PKI rotation supplied. Log retention, alerts, dashboards, DR automation are out of scope. Use monitored disk, replication/backlog, listener, certificate expiry, mqweb and frontend availability. Sanitize log excerpts; do not share raw configuration containing credentials.
