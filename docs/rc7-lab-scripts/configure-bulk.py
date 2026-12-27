import os
import hashlib
import subprocess
import yaml
from pathlib import Path

env = os.environ
cfg = yaml.safe_load(Path("bulk-qm.example.yml").read_text())
monitor = yaml.safe_load(Path(env["MON_CURRENT"]).read_text())
der = subprocess.check_output([
    "openssl", "x509", "-in", env["CA_CERT"], "-outform", "DER"
])
cfg.update({
    "state_dir": env["BULK_STATE"],
    "authorize_add": False,
    "replication_ca_sha256": hashlib.sha256(der).hexdigest(),
    "monitoring_ports": monitor["monitoring_ports"],
    "discovery_port": monitor["monitoring_discovery_port"],
    "queue_managers": [{"name": env["NEW_QM"]}],
    "integrations": {"monitoring_config": env["MON_CURRENT"]},
})
Path(env["BULK"]).write_text(yaml.safe_dump(cfg, sort_keys=False))
print("BULK CONFIG: OK")
