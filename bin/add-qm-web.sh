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

mode=${1:?plan, preflight, secure, apply or verify}
inv=$(realpath -e "${2:?original immutable inventory}")
req=$(realpath -e "${3:?private add request}")
web=$(realpath -e "${4:?private web request}")
shift 4
case "$mode" in plan|preflight|secure|apply|verify) ;; *) exit 2;; esac
flags=()
refresh=false
resume=false
for flag in "$@"; do
    case "$flag" in
      --ask-pass|--ask-become-pass) flags+=("$flag");;
      --authorize-tls-refresh) refresh=true;;
      --resume-security) resume=true;;
      *) exit 2;;
    esac
done
if [[ "$mode" == secure ]]; then
    [[ "$refresh" == true ]] || { echo "STOP: explicit TLS refresh authorization required" >&2; exit 2; }
else
    [[ "$refresh" == false ]] || exit 2
fi
if [[ "$resume" == true && "$mode" != secure && "$mode" != preflight ]]; then exit 2; fi
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
# Common controller-local cluster lock; operator exclusivity is still required across controllers.
if [[ $mode != plan ]]; then
    source "$ROOT/bin/operation-lock.sh"
    mq_operation_lock "$inv"
fi
plan_mode="$mode"
preflight_only=false
if [[ "$mode" == preflight ]]; then
    plan_mode=secure
    preflight_only=true
fi
extra=$("$PYTHON" bin/add_qm_web.py "$plan_mode" "$inv" "$req" "$web")
if [[ "$mode" == plan ]]; then printf '%s\n' "$extra"; exit 0; fi
"$ANSIBLE_PLAYBOOK" --forks 5 -i "$inv/hosts.yml" add-qm-web.yml -e "$extra" --ask-vault-pass -e "{\"web_security_refresh_authorized\":$refresh,\"web_security_preflight_only\":$preflight_only,\"web_security_resume\":$resume}" "${flags[@]}"
