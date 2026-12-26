#!/usr/bin/env bash
# Source-only regression and syntax gate. Never runs a deployment playbook.
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PY="$ROOT/.venv/bin/python"
AP="$ROOT/.venv/bin/ansible-playbook"
[[ -x "$PY" && -x "$AP" ]] || { echo "STOP: project virtualenv is incomplete" >&2; exit 2; }
unset PYTHONPATH ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
export ANSIBLE_CONFIG="$ROOT/ansible.cfg"
"$PY" -m unittest discover -s tests -v
"$PY" bin/scan-source.py
git diff --check
while IFS= read -r -d '' script; do bash -n "$script"; done < <(find bin monitoring -type f -name '*.sh' -print0)
for play in site.yml audit.yml syntax-all.yml add-queue-manager.yml add-qm-application.yml add-qm-web-pki.yml add-qm-web.yml monitoring.yml monitoring-node.yml monitoring/verify.yml; do
    "$AP" -i "$ROOT/inventories/example/hosts.yml" "$play" --syntax-check
done
echo 'STAGE10_SOURCE_REGRESSION_AND_SYNTAX: PASS'
