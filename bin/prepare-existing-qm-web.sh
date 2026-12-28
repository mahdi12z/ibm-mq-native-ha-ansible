#!/usr/bin/env bash
# Prepare a private Web enrollment request. Does not configure MQ or Web.
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if (( $# < 7 )); then
  echo 'Usage: prepare-existing-qm-web.sh INVENTORY QM POLICY CA_CONFIG SCHEMA WEB_VAULT PRIVATE_PARENT [--ask-pass] [--ask-become-pass]' >&2
  exit 2
fi
inv=$(realpath -e "$1"); qm=$2
policy=$(realpath -e "$3"); ca=$(realpath -e "$4")
schema=$(realpath -e "$5"); vault=$(realpath -e "$6")
parent=$(realpath -e "$7"); shift 7
[[ $qm =~ ^[A-Z][A-Z0-9_]{0,47}$ ]] || { echo 'STOP: invalid QM name' >&2; exit 2; }
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
[[ -f "$inv/hosts.yml" && -d "$parent" && ! -L "$parent" ]] || exit 2
[[ $(stat -c %a "$parent") == 700 && $(stat -c %u "$parent") == "$(id -u)" ]] || {
  echo 'STOP: private parent must be owned by caller with mode 0700' >&2; exit 2;
}
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/ansible.cfg" ANSIBLE_HOST_KEY_CHECKING=True
unset ANSIBLE_LOG_PATH ANSIBLE_DEBUG || true
work=$(mktemp -d "$parent/web-review-XXXXXXXX")
mkdir -m 0700 "$work/public" "$work/requests"
echo "Private review directory: $work"
.venv/bin/python bin/check-existing-ca.py --config "$ca" > "$work/ca-check.json"
.venv/bin/ansible-playbook -i "$inv/hosts.yml" inspect-existing-qms.yml \
  -e "mq_audit_report_path=$work/report.json" "$@"
.venv/bin/ansible-playbook -i "$inv/hosts.yml" export-existing-qm-public-certs.yml \
  -e "export_qm=$qm" -e "export_dir=$work/public" "$@"
.venv/bin/python bin/prepare-existing-qm-web.py --inventory "$inv" --qm "$qm" \
  --policy "$policy" --report "$work/report.json" --ca-config "$ca" \
  --schema "$schema" --vault "$vault" --public-certs "$work/public" --output "$work/requests"
echo "REVIEW ONLY: $work/requests/$qm"
