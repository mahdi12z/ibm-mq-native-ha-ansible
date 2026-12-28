#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
inv=$(realpath -e "${1:?current inventory directory}")
manifest=$(realpath -e "${2:?private batch manifest}")
shift 2
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
source bin/operation-lock.sh
mq_operation_lock "$inv"
exec "$ROOT/.venv/bin/python" bin/enroll_existing_web_batch.py "$inv" "$manifest" "$@"
