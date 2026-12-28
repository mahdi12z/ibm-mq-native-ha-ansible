#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
CURRENT=$(realpath -e "${1:?current inventory directory}")
ORIGINAL=$(realpath -e "${2:?original per-QM inventory directory}")
ADD=$(realpath -e "${3:?original add request}")
APP=$(realpath -e "${4:?approved application request}")
CA=$(realpath -e "${5:?existing CA config}")
VAULT=$(realpath -e "${6:?original Vault}")
WORK=$(realpath -e "${7:?private existing directory for this QM}")
CHANNEL=${8:?dedicated Web channel}
DAYS=${9:?approved certificate days}
shift 9
[[ "${1:-}" == --authorize-tls-refresh ]] || { echo "STOP: explicit TLS refresh approval required"; exit 2; }
shift
for flag in "$@"; do case "$flag" in --ask-pass|--ask-become-pass) ;; *) exit 2;; esac; done
cd "$ROOT"
PYTHON="$ROOT/.venv/bin/python"
source bin/operation-lock.sh
mq_operation_lock "$CURRENT"
# Original and current snapshots must lock exactly the same physical cluster.
"$PYTHON" - "$ORIGINAL" "$CURRENT" "$ADD" "$WORK" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,'bin')
from add_qm_plan import load, require
from bulk_qm import require_operation_lock, private_dir, private_file
old,current,add,work=map(Path,sys.argv[1:])
require_operation_lock(old)
private_dir(work); private_file(add)
request=load(add); target=request['queue_manager']
site=load(current/'group_vars/all/site.yml')
require(target in site['mq_queue_managers'],'Target inventory drift')
require(load(old/'hosts.yml')==load(current/'hosts.yml'),'Physical inventory drift')
PY
STATE=$("$PYTHON" -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["state_dir"])' "$ADD")
# Existing App verified only; no APP activation/password changes here.
bash bin/add-qm-app.sh verify "$ORIGINAL" "$ADD" "$APP" "$@"
"$PYTHON" bin/make-managed-web-request.py --app-state "$STATE/application" --ca-config "$CA" \
  --vault "$VAULT" --channel "$CHANNEL" --output "$WORK/web.yml" --approve
# PKI preparation/import/checkpoints; existing private CA is never distributed.
CA_CERT=$("$PYTHON" -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["remote_admin"]["certificate"])' "$CA")
CA_KEY=$("$PYTHON" -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["remote_admin"]["private_key"])' "$CA")
bash bin/late-remote-run.sh "$ORIGINAL" --add "$ADD" --application "$APP" \
  --web "$WORK/web.yml" --ca-cert "$CA_CERT" --ca-key "$CA_KEY" --days "$DAYS" "$@"
FINAL="$STATE/web/runner/final-web.yml"
# Never replay partially completed security refresh. Persist intent before mutation.
"$PYTHON" - "$WORK" "$FINAL" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,'bin')
from add_qm_plan import load, require
from bulk_qm import write_exact, private_file, present
work,final=map(Path,sys.argv[1:])
private_file(final)
write_exact(work/'security-plan.yml',load(final))
started=work/'security-started.json'
done=work/'security-complete.json'
if present(done):
    private_file(done); private_file(started)
    require(load(done)==load(started)=={'status':'approved'},'Security journal drift')
else:
    require(not present(started),'Interrupted security enrollment; investigate before retry')
    write_exact(started,{'status':'approved'},as_json=True)
PY
if [[ ! -f "$WORK/security-complete.json" ]]; then
  bash bin/add-qm-web.sh secure "$ORIGINAL" "$ADD" "$FINAL" --authorize-tls-refresh "$@"
  "$PYTHON" - "$WORK" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,'bin')
from bulk_qm import write_exact
write_exact(Path(sys.argv[1])/'security-complete.json',{'status':'approved'},as_json=True)
PY
fi
# Register against the current complete inventory, not the historical snapshot.
"$PYTHON" - "$WORK" "$STATE" "$CA" "$FINAL" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,'bin')
from add_qm_plan import load
from bulk_qm import write_exact
work,state,ca,final=map(Path,sys.argv[1:])
app=load(state/'application/app-plan.json')
node=sorted(app['base']['nodes'])[0]
write_exact(work/'existing.yml',{
    'authorize_registration':True,'queue_manager':app['base']['qm']['name'],
    'state_dir':str(work),'ca_config':str(ca),
    'schema':str(state/'application'/('ccdt-schema-'+node+'.json')),
    'web':load(final)
})
PY
bash bin/existing-qm-web.sh apply "$CURRENT" "$WORK/existing.yml" "$@"
