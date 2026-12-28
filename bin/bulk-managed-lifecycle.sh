#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
inv="$(realpath -e "${1:?original inventory directory}")"
bulk="$(realpath -e "${2:?private bulk manifest}")"
policy="$(realpath -e "${3:?private lifecycle policy}")"
shift 3
for flag in "$@"; do case "$flag" in --plan|--ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
if [[ " $* " != *" --plan "* ]]; then
  source bin/operation-lock.sh
  mq_operation_lock "$inv"
fi
exec "$ROOT/.venv/bin/python" bin/bulk-managed-lifecycle.py "$inv" "$bulk" "$policy" "$@"
