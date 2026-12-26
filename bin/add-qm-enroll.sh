#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$ROOT/.venv/bin/python"
ANSIBLE_PLAYBOOK="$ROOT/.venv/bin/ansible-playbook"
[[ -x "$PYTHON" && -x "$ANSIBLE_PLAYBOOK" ]] || {
    echo "STOP: Project virtualenv is incomplete" >&2
    exit 2
}

inv=$(realpath -e "${1:?original immutable inventory}")
req=$(realpath -e "${2:?private add request}")
monitor=$(realpath -e "${3:?approved existing monitoring config}")
shift 3
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
source "$ROOT/bin/operation-lock.sh"
mq_operation_lock "$inv"
exec 9>"$inv/.add-qm.lock"
flock -n 9 || { echo 'STOP: another add-QM operation is using this inventory'; exit 2; }
# Materialize only private controller inputs; no original inventory files change.
expanded=$("$PYTHON" bin/add_qm_enroll.py "$inv" "$req" "$monitor")
# Prove the new instance belongs to this add plan and is healthy on all three nodes.
extra=$("$PYTHON" bin/add_qm_plan.py plan "$inv" "$req" | "$PYTHON" -c '
import sys,json
v=json.load(sys.stdin);v.update(acceptance_mode="health",acceptance_target="")
print(json.dumps(v))
')
"$ANSIBLE_PLAYBOOK" --forks 5 -i "$inv/hosts.yml" acceptance/add-qm.yml -e "$extra" "$@"
# Existing inventory-approved monitoring path; may refresh shared discovery service.
bash bin/run monitoring "$expanded/inventory" "$expanded/monitoring.yml" "$@"
printf 'Monitoring reconciliation complete. Review private expanded inventory before promotion: %s\n' "$expanded"
