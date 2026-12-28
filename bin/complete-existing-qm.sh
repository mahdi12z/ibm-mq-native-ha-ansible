#!/usr/bin/env bash
# Coordinate Web bootstrap and monitoring with explicit independent approvals.
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
inv=$(realpath -e "${1:?inventory directory}")
draft=$(realpath -e "${2:?Web draft}")
contract=$(realpath -e "${3:?App contract}")
days=${4:?certificate days}
mon=$(realpath -e "${5:?reviewed monitoring config}")
shift 5
if [[ ${1:-} != --authorize-pki || ${2:-} != --authorize-tls-refresh || ${3:-} != --authorize-monitoring ]]; then
  echo 'STOP: explicit PKI, TLS refresh and monitoring approvals required' >&2
  exit 2
fi
shift 3
identity_flag=()
if [[ ${1:-} == --authorize-identities ]]; then
  identity_flag=(--authorize-identities); shift
fi
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
source bin/operation-lock.sh
mq_operation_lock "$inv"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
.venv/bin/python - "$inv" "$mon" <<'PY'
import sys
from pathlib import Path
import yaml
inventory, config = map(Path, sys.argv[1:])
cfg = yaml.safe_load(config.read_text())
allowed = set("""monitoring_bundle_dir monitoring_user monitoring_group
monitoring_bind_address monitoring_allow_remote_http monitoring_poll_interval
monitoring_rediscover_interval monitoring_manage_oam monitoring_enable_online
monitoring_level monitoring_queues monitoring_channels monitoring_topics
monitoring_subscriptions monitoring_hide_jobname monitoring_ports monitoring_cluster
monitoring_migrate_legacy monitoring_discovery_bind_address monitoring_discovery_port
monitoring_discovery_allowed_cidrs monitoring_discovery_proxy_exporters
monitoring_autodiscovery_enabled monitoring_autodiscovery_poll_interval""".split())
if not isinstance(cfg, dict) or set(cfg) - allowed:
    raise SystemExit('STOP: unexpected monitoring variables')
bundle = Path(cfg.get('monitoring_bundle_dir', ''))
if not bundle.is_absolute() or not bundle.is_dir():
    raise SystemExit('STOP: approved monitoring bundle missing')
site = yaml.safe_load((inventory / 'group_vars/all/site.yml').read_text())
names = {q['name'] for q in site['mq_queue_managers']}
ports = cfg.get('monitoring_ports')
if (not isinstance(ports, dict) or set(ports) != names or
    any(type(p) is not int or not 1024 <= p <= 65535 for p in ports.values()) or
    len(set(ports.values())) != len(ports)):
    raise SystemExit('STOP: explicit unique monitoring ports required for every QM')
PY
.venv/bin/ansible-playbook -i "$inv/hosts.yml" monitoring.yml -e "@$mon" --syntax-check
.venv/bin/ansible-playbook -i "$inv/hosts.yml" monitoring/verify.yml -e "@$mon" --syntax-check
bash bin/bootstrap-existing-web.sh "$inv" "$draft" "$contract" "$days" \
  --authorize-pki --authorize-tls-refresh "${identity_flag[@]}" "$@"
.venv/bin/ansible-playbook -i "$inv/hosts.yml" monitoring.yml -e "@$mon" "$@"
.venv/bin/ansible-playbook -i "$inv/hosts.yml" monitoring/verify.yml -e "@$mon" "$@"
echo 'WEB AND MONITORING CONFIGURATION VERIFIED. Browser, Grafana and failover acceptance remain separate.'
