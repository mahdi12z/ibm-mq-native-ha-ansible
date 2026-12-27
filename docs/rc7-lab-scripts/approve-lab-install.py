import os
import yaml
from pathlib import Path

path = Path(os.environ["CFG"])
cfg = yaml.safe_load(path.read_text())

if cfg["mq_environment"] != "lab":
    raise SystemExit("STOP: Expected approved lab environment")

keys = [
    "release_authorize_clean_install",
    "mq_license_accept",
    "release_lab_ca",
    "release_app_oam_approved",
    "release_remote_console_oam_approved",
]

for key in keys:
    cfg[key] = True

path.write_text(yaml.safe_dump(cfg, sort_keys=False))
print("LAB INSTALL APPROVALS: ENABLED")
