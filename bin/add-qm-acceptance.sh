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

mode=${1:?health, failover or reboot}
inv=$(realpath -e "${2:?immutable base inventory directory}")
request=$(realpath -e "${3:?private add request YAML}")
shift 3
target=
case "$mode" in
  health|failover) ;;
  reboot) target=${1:?approved replica hostname}; shift ;;
  *) exit 2 ;;
esac
app=
flags=()
while (( $# )); do
  case "$1" in
    --application-config) [[ -z "$app" && $# -ge 2 ]] || exit 2; app=$(realpath -e "$2"); shift 2 ;;
    --ask-pass|--ask-become-pass) flags+=("$1"); shift ;;
    *) exit 2 ;;
  esac
done
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
source "$ROOT/bin/operation-lock.sh"
mq_operation_lock "$inv"
exec 9>"$inv/.add-qm.lock"
flock -n 9 || { echo 'STOP: another add-QM operation is using this inventory'; exit 2; }
app_extra=
app_fingerprint=
if [[ -n "$app" ]]; then
  app_extra=$("$PYTHON" bin/add_qm_app.py verify "$inv" "$request" "$app")
  app_fingerprint=$(printf '%s' "$app_extra" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["app_plan"]["fingerprint"])')
  "$ANSIBLE_PLAYBOOK" --forks 5 -i "$inv/hosts.yml" add-qm-application.yml -e "$app_extra" "${flags[@]}"
fi
extra=$("$PYTHON" bin/add_qm_plan.py plan "$inv" "$request" | "$PYTHON" -c '
import json,sys
data=json.load(sys.stdin)
mode,target,app_fingerprint=sys.argv[1:]
if mode=="reboot" and target not in data["add_qm_plan"]["nodes"]:
    raise SystemExit("STOP: unknown reboot target")
data.update(acceptance_mode=mode,acceptance_target=target,acceptance_application=bool(app_fingerprint),acceptance_application_fingerprint=app_fingerprint)
print(json.dumps(data))
' "$mode" "$target" "$app_fingerprint")
"$ANSIBLE_PLAYBOOK" --forks 5 -i "$inv/hosts.yml" acceptance/add-qm.yml -e "$extra" "${flags[@]}"
if [[ -n "$app" ]]; then
  "$ANSIBLE_PLAYBOOK" --forks 5 -i "$inv/hosts.yml" add-qm-application.yml -e "$app_extra" "${flags[@]}"
fi
