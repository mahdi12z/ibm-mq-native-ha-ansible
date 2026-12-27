#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
batch=$(realpath -e "${1:?batch directory}")
qm=${2:?queue manager}
shift 2
[[ "$qm" =~ ^[A-Z][A-Z0-9_]{0,47}$ ]] || { echo 'STOP: invalid QM name' >&2; exit 2; }
source "$ROOT/bin/operation-lock.sh"
mq_operation_lock "$batch/$qm/inventory"
exec "$ROOT/.venv/bin/python" "$ROOT/bin/late_application_run.py" --batch "$batch" --qm "$qm" "$@"
