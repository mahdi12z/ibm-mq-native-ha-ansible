import os
import yaml
from pathlib import Path

path = Path(os.environ["INV"]) / "hosts.yml"
data = yaml.safe_load(path.read_text())
nodes = data["all"]["children"]["mq_nodes"]["hosts"]

for name, node in nodes.items():
    old = node["replication_address"]
    first, domain = old.split(".", 1)
    if first != name:
        raise SystemExit(f"STOP: Unexpected hostname for {name}")

    alias = f"{name}-mq.{domain}"
    node["replication_address"] = alias
    node["mq_client_connection_host"] = alias
    print(name, "->", alias)

path.write_text(yaml.safe_dump(data, sort_keys=False))
