import os
import yaml
from pathlib import Path

path = Path(os.environ["BULK"])
cfg = yaml.safe_load(path.read_text())
cfg["authorize_add"] = True
path.write_text(yaml.safe_dump(cfg, sort_keys=False))
print("BULK APPROVED")
