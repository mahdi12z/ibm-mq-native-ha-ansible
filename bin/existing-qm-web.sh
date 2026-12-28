#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
phase=${1:?plan, apply, verify or rollback}
inv=$(realpath -e "${2:?current inventory directory}")
request=$(realpath -e "${3:?private adoption request}")
shift 3
case "$phase" in plan|apply|verify|rollback) ;; *) exit 2;; esac
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
if [[ "$phase" != plan ]]; then
  source bin/operation-lock.sh
  mq_operation_lock "$inv"
fi
extra=$(.venv/bin/python bin/existing_qm_web.py "$phase" "$inv" "$request")
if [[ "$phase" == plan ]]; then printf '%s\n' "$extra"; exit 0; fi
.venv/bin/ansible-playbook -i "$inv/hosts.yml" existing-qm-web.yml -e "$extra" --ask-vault-pass "$@"
