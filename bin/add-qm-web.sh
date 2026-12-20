#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
mode=${1:?plan, apply or verify}
inv=$(realpath -e "${2:?original immutable inventory}")
req=$(realpath -e "${3:?private add request}")
web=$(realpath -e "${4:?private web request}")
shift 4
case "$mode" in plan|apply|verify) ;; *) exit 2;; esac
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
# Common controller-local cluster lock; operator exclusivity is still required across controllers.
if [[ $mode != plan ]]; then
    source "$ROOT/bin/operation-lock.sh"
    mq_operation_lock "$inv"
fi
extra=$(python bin/add_qm_web.py "$mode" "$inv" "$req" "$web")
if [[ "$mode" == plan ]]; then printf '%s\n' "$extra"; exit 0; fi
ansible-playbook --forks 5 -i "$inv/hosts.yml" add-qm-web.yml -e "$extra" --ask-vault-pass "$@"
