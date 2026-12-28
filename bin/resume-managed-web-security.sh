#!/usr/bin/env bash
# Resume only the exact, interrupted pre-channel Web security enrollment.
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
WORK=$(realpath -e "${1:?private work directory}")
ORIGINAL=$(realpath -e "${2:?original inventory directory}")
ADD=$(realpath -e "${3:?original add request}")
FINAL=$(realpath -e "${4:?frozen signed Web request}")
shift 4
[[ "${1:-}" == --authorize-tls-refresh ]] || { echo "STOP: TLS refresh approval required" >&2; exit 2; }
shift
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
source bin/operation-lock.sh
mq_operation_lock "$ORIGINAL"
.venv/bin/python - "$WORK" "$FINAL" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "bin")
from add_qm_plan import load, require
from bulk_qm import private_dir, private_file, present
work, final = map(Path, sys.argv[1:])
private_dir(work)
for p in (work / "security-started.json", work / "security-plan.yml", final):
    private_file(p)
require(not present(work / "security-complete.json"), "Security already complete")
require(load(work / "security-started.json") == {"status": "approved"}, "Unexpected journal")
require(load(work / "security-plan.yml") == load(final), "Security plan drift")
PY
bash bin/add-qm-web.sh secure "$ORIGINAL" "$ADD" "$FINAL" \
  --authorize-tls-refresh --resume-security "$@"
.venv/bin/python - "$WORK" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "bin")
from bulk_qm import write_exact
write_exact(Path(sys.argv[1]) / "security-complete.json", {"status": "approved"}, as_json=True)
print("SECURITY RESUME COMPLETE; Web registration remains separate")
PY
