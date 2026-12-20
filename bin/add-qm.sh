#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
mode=${1:?plan, prepare or activate}; inv=$(realpath -e "${2:?inventory directory}")
req=$(realpath -e "${3:?private request YAML}"); shift 3
case "$mode" in plan|prepare|activate) ;; *) exit 2;; esac
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
source "$ROOT/bin/operation-lock.sh"
mq_operation_lock "$inv"
# Serialize add-QM operations for this controller checkout (not a distributed lock).
exec 9>"$inv/.add-qm.lock"
flock -n 9 || { echo 'STOP: another add-QM operation is using this inventory'; exit 2; }
extra=$(python bin/add_qm_plan.py "$mode" "$inv" "$req")
if [[ $mode == plan ]]; then printf '%s\n' "$extra"; exit 0; fi
ansible-playbook --forks 5 -i "$inv/hosts.yml" add-queue-manager.yml -e "$extra" "$@"
