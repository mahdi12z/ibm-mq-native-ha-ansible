#!/usr/bin/env bash
# Reuse approved CA material with the existing Add-QM replication workflow.
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$ROOT/.venv/bin/python"
[[ -x "$PYTHON" ]] || { echo 'STOP: Project virtualenv required' >&2; exit 2; }
if [[ $# -lt 4 ]]; then
  echo "Usage: $0 {plan|prepare|activate} INVENTORY REQUEST EXISTING_CA_CONFIG [--ask-pass] [--ask-become-pass]" >&2
  exit 2
fi
phase=$1
inventory=$2
request=$3
config=$4
shift 4
case "$phase" in plan|prepare|activate) ;; *) echo 'STOP: invalid phase' >&2; exit 2;; esac
for flag in "$@"; do
  case "$flag" in --ask-pass|--ask-become-pass) ;; *) echo 'STOP: invalid flag' >&2; exit 2;; esac
done
if [[ "$phase" == activate ]]; then
  "$PYTHON" "$ROOT/bin/check-existing-ca.py" --config "$config" >&2
  # Paths only. The existing activation gate checks the immutable plan's pin.
  paths=$("$PYTHON" - "$config" <<'PY'
import sys
import yaml
from pathlib import Path
cfg = yaml.safe_load(Path(sys.argv[1]).read_text())["replication"]
paths = [cfg["certificate"], cfg["private_key"]]
if any(not isinstance(p, str) or not Path(p).is_absolute() or "\n" in p for p in paths):
    raise SystemExit("STOP: invalid CA paths")
print(*paths, sep="\n")
PY
)
  mapfile -t ca_paths <<< "$paths"
  [[ ${#ca_paths[@]} == 2 ]] || { echo 'STOP: invalid CA paths' >&2; exit 2; }
  export MQ_REPLICATION_CA_CERT="${ca_paths[0]}"
  export MQ_REPLICATION_CA_KEY="${ca_paths[1]}"
fi
exec bash "$ROOT/bin/add-qm.sh" "$phase" "$inventory" "$request" "$@"
