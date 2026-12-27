import os
import yaml
from pathlib import Path

cfg = yaml.safe_load(Path(os.environ["MON_CURRENT"]).read_text())
ports = cfg["monitoring_ports"]
assert len(set(ports.values())) == len(ports), "Duplicate ports"
for name, port in ports.items():
    print(f"{name}: {port}")
print("MONITORING PORTS: PASS")
