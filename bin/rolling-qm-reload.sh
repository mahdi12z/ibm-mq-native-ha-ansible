#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
inv=$(realpath -e "${1:?inventory directory required}")
cfg=$(realpath -e "${2:?private early-adopt config required}")
qm=${3:?one QM required}
shift 3
[[ $qm =~ ^[A-Z][A-Z0-9_]{0,47}$ && -f "$inv/hosts.yml" ]] || exit 2
for flag in "$@"; do
  case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac
done
source bin/operation-lock.sh
mq_operation_lock "$inv"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
exec .venv/bin/ansible-playbook -i "$inv/hosts.yml" acceptance/rolling-qm-reload.yml \
  -e "@$cfg" -e "rolling_qm=$qm" -e rolling_approved=true "$@"
