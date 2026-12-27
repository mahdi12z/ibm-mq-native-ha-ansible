import os
import json
from pathlib import Path

plan = json.loads((Path(os.environ["BULK_ROOT"]) / "plan.json").read_text())
print("=== CAPACITY ===")
print(json.dumps(plan["capacity"], indent=2))
print("\n=== FINAL QUEUE MANAGERS ===")
for qm in plan["final_site"]["mq_queue_managers"]:
    print(qm["name"], "Replication:", qm["replication_port"],
          "Listener:", qm["listener_port"])
print("\n=== MONITORING PORTS ===")
print(json.dumps(plan["final_monitoring_ports"], indent=2))
print("\n=== CA FINGERPRINT ===")
print(plan["steps"][0]["request"]["replication_ca_sha256"])
