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
if [[ $mode == activate ]]; then
    gate=("$PYTHON" bin/add_qm_sign_gate.py
        --inventory "$inv"
        --request "$req")

    cert=${MQ_REPLICATION_CA_CERT:-}
    key=${MQ_REPLICATION_CA_KEY:-}

    if [[ -n $cert && -n $key ]]; then
        gate+=(--ca-cert "$cert" --ca-key "$key")
    elif [[ -n $cert || -n $key ]]; then
        echo 'STOP: Both replication CA paths must be supplied together'
        exit 2
    fi

    "${gate[@]}"
fi

extra=$("$PYTHON" bin/add_qm_plan.py "$mode" "$inv" "$req")
if [[ $mode == plan ]]; then printf '%s\n' "$extra"; exit 0; fi
"$ANSIBLE_PLAYBOOK" --forks 5 -i "$inv/hosts.yml" add-queue-manager.yml -e "$extra" "$@"
