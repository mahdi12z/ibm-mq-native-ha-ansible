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
# PKI key creation/import is a mutation: require both original explicit approvals.
python - "$req" "$web" <<'PY'
import pathlib,sys,yaml
add=yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
web=yaml.safe_load(pathlib.Path(sys.argv[2]).read_text())
if not isinstance(add,dict) or add.get("authorize_add") is not True:
    raise SystemExit("STOP: original add-QM approval is not enabled")
if not isinstance(web,dict) or web.get("authorize_web") is not True:
    raise SystemExit("STOP: explicit Web/PKI approval is not enabled")
PY
web_for_plan="$web"
tmp_web=""
if [[ "$mode" == prepare ]]; then
  # The leaf fingerprints do not exist until the PKI team signs the generated CSRs.
  # Use ephemeral, non-persisted placeholders for planning only; never for import/preflight.
  tmp_web=$(mktemp "${TMPDIR:-/tmp}/mq-web-pki-prepare.XXXXXX")
  chmod 600 "$tmp_web"
  python - "$web" "$tmp_web" <<'PY'
import hashlib,pathlib,sys,yaml
cfg=yaml.safe_load(pathlib.Path(sys.argv[1]).read_text())
nodes=cfg.get("node_client_sha256")
if not isinstance(nodes,dict):
    raise SystemExit("STOP: node_client_sha256 must map every MQ node")
cfg["node_client_sha256"]={name:hashlib.sha256(("prepare-only:"+name).encode()).hexdigest() for name in nodes}
pathlib.Path(sys.argv[2]).write_text(yaml.safe_dump(cfg,sort_keys=True))
PY
  web_for_plan="$tmp_web"
  trap 'rm -f -- "$tmp_web"' EXIT
fi
extra=$(python "$ROOT/bin/add_qm_web.py" plan "$inv" "$req" "$web_for_plan")
ansible-playbook --forks 3 -i "$inv/hosts.yml" "$ROOT/add-qm-web-pki.yml" \
  -e "$extra" -e "web_pki_phase=$mode" --ask-vault-pass "$@"
