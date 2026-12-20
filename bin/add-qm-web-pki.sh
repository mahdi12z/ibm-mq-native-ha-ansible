#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
mode=${1:?prepare or import}
inv=$(realpath -e "${2:?original immutable inventory}")
req=$(realpath -e "${3:?private add request}")
web=$(realpath -e "${4:?private web request}")
shift 4
case "$mode" in prepare|import) ;; *) echo "Usage: $0 {prepare|import} INVENTORY ADD_REQUEST WEB_REQUEST [--ask-pass] [--ask-become-pass]"; exit 2;; esac
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
source "$ROOT/bin/operation-lock.sh"
mq_operation_lock "$inv"
extra=$(python "$ROOT/bin/add_qm_web.py" plan "$inv" "$req" "$web")
ansible-playbook --forks 3 -i "$inv/hosts.yml" "$ROOT/add-qm-web-pki.yml" \
  -e "$extra" -e "web_pki_phase=$mode" --ask-vault-pass "$@"
