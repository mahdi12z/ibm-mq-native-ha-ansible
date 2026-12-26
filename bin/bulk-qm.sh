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

mode=${1:?plan, apply, resume, validate or web-enroll}; inv=$(realpath -e "${2:?inventory directory}")
manifest=$(realpath -e "${3:?private bulk manifest YAML}"); shift 3
extra=()
case "$mode" in
  plan|apply|resume|validate) ;;
  web-enroll) extra+=("$(realpath -e "${1:?private per-QM web manifest directory}")"); shift ;;
  *) exit 2;;
esac
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
if [[ "$mode" != plan ]]; then
  source "$ROOT/bin/operation-lock.sh"
  mq_operation_lock "$inv"
fi
exec "$PYTHON" "$ROOT/bin/bulk_qm.py" "$mode" "$inv" "$manifest" "${extra[@]}" "$@"
