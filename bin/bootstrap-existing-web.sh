#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
inv=$(realpath -e "${1:?inventory directory}")
draft=$(realpath -e "${2:?private Web draft}")
contract=$(realpath -e "${3:?private App contract}")
days=${4:?certificate validity days}
shift 4
approved=false
identities=false
if [[ ${1:-} == --authorize-pki && ${2:-} == --authorize-tls-refresh ]]; then
  approved=true; shift 2
fi
if [[ ${1:-} == --authorize-identities ]]; then
  [[ $approved == true ]] || exit 2
  identities=true; shift
fi
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
source bin/operation-lock.sh
mq_operation_lock "$inv"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
args=(--inventory "$inv" --draft "$draft" --contract "$contract" --days "$days")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
.venv/bin/python bin/external-web-pki.py plan "${args[@]}" > "$work/vars.json"
state=$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1]))["bootstrap"]["state"])' "$work/vars.json")
stage="$state/bootstrap"
if [[ $approved != true ]]; then
  echo 'PLAN VALIDATED. No remote changes. Explicit PKI and TLS approvals required.'
  exit 0
fi
if [[ -f "$stage/complete.json" ]]; then
  .venv/bin/python - "$stage" "$work/vars.json" <<'PY'
import json,sys
from pathlib import Path
stage=Path(sys.argv[1])
if json.loads((stage/'plan.json').read_text()) != json.loads(Path(sys.argv[2]).read_text()):
    raise SystemExit('STOP: bootstrap input drift')
PY
  .venv/bin/python bin/external-web-pki.py verify "${args[@]}"
  bash bin/existing-qm-web-security.sh "$inv" "$stage/approved-web.yml" "$contract" --verify-only "$@"
  bash bin/existing-qm-web.sh verify "$inv" "$stage/approved-web.yml" "$@"
  echo 'EXISTING WEB VERIFIED'
  exit 0
fi
# mkdir is exclusive. Never overwrite or replay an interrupted PKI operation.
mkdir -m 0700 "$stage" || { echo 'STOP: partial bootstrap exists; inspect journal' >&2; exit 2; }
install -m 0600 "$work/vars.json" "$stage/plan.json"
mkdir -m 0700 "$stage/csr"
if [[ $identities == true ]]; then
  .venv/bin/ansible-playbook -i "$inv/hosts.yml" existing-qm-web-identities.yml \
    -e "@$stage/plan.json" -e bootstrap_identities_authorized=true "$@"
fi
play=(.venv/bin/ansible-playbook -i "$inv/hosts.yml" existing-qm-web-pki.yml -e "@$stage/plan.json" -e bootstrap_authorized=true --ask-vault-pass)
"${play[@]}" -e bootstrap_phase=prepare "$@"
.venv/bin/python bin/external-web-pki.py sign "${args[@]}"
.venv/bin/python bin/external-web-pki.py verify "${args[@]}"
"${play[@]}" -e bootstrap_phase=import "$@"
bash bin/existing-qm-web-security.sh "$inv" "$stage/approved-web.yml" "$contract" \
  --authorize-tls-refresh "$@"
.venv/bin/python - "$stage" <<'PY'
import os,sys,json
from pathlib import Path
path=Path(sys.argv[1])/'complete.json'
fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
with os.fdopen(fd,'w') as f:
    json.dump({'status':'complete'},f); f.flush(); os.fsync(f.fileno())
PY
echo 'WEB ENROLLMENT COMPLETE. Check browser and monitoring.'
