import os
import yaml
from pathlib import Path

path = Path(os.environ["NODE_MON"])
cfg = yaml.safe_load(path.read_text())
cfg["monitoring_node_deb_dir"] = str(
    Path(os.environ["FINAL_BUNDLES"]) / "node-ubuntu-debs"
)
path.write_text(yaml.safe_dump(cfg, sort_keys=False))
print("NODE MONITORING CONFIG: OK")
