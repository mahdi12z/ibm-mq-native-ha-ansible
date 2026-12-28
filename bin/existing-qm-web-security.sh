#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
inv=$(realpath -e "${1:?inventory directory}")
request=$(realpath -e "${2:?existing Web request}")
app=$(realpath -e "${3:?private application contract}")
shift 3
approval=false
verify=false
if [[ ${1:-} == --authorize-tls-refresh ]]; then approval=true; shift; fi
if [[ ${1:-} == --verify-only ]]; then verify=true; shift; fi
[[ $approval != true || $verify != true ]] || exit 2
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
source bin/operation-lock.sh
mq_operation_lock "$inv"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
.venv/bin/python bin/plan-existing-web-security.py --inventory "$inv" --request "$request" --app-contract "$app" > "$work/vars.json"
play=(.venv/bin/ansible-playbook -i "$inv/hosts.yml" existing-qm-web-security.yml -e "@$work/vars.json" --ask-vault-pass)
if [[ $verify == true ]]; then
  "${play[@]}" -e external_phase=preflight -e external_verify_existing=true "$@"
  echo 'EXISTING WEB SECURITY VERIFIED'
  exit 0
fi
"${play[@]}" -e external_phase=preflight "$@"
if [[ $approval != true ]]; then
  echo 'PREFLIGHT ONLY. Explicit --authorize-tls-refresh required for changes.'
  exit 0
fi
state=$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1]))["external_web_plan"]["state_dir"])' "$work/vars.json")
journal="$state/external-security-started.json"
.venv/bin/python - "$journal" "$work/vars.json" <<'PY'
import hashlib,json,os,sys
data=open(sys.argv[2],'rb').read()
fd=os.open(sys.argv[1],os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
with os.fdopen(fd,'w') as f:
    json.dump({'plan_sha256':hashlib.sha256(data).hexdigest(),'status':'started'},f)
    f.flush(); os.fsync(f.fileno())
PY
"${play[@]}" -e external_phase=enroll -e external_tls_approved=true "$@"
bash bin/existing-qm-web.sh apply "$inv" "$request" "$@"
echo 'Web registration completed. Verify browser and monitoring. Preserve security journal.'
