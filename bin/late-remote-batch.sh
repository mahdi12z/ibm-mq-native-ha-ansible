#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
batch=$(realpath -e "${1:?completed batch directory}")
shift
source "$ROOT/bin/operation-lock.sh"
mq_operation_lock "$batch/final-inventory"
exec "$ROOT/.venv/bin/python" "$ROOT/bin/late_remote_batch.py" --batch "$batch" "$@"
