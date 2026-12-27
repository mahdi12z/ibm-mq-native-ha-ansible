import os
import hashlib
import yaml
from pathlib import Path

env = os.environ
root = Path(env["ENV_DIR"])
media = Path(env["MEDIA"])
bundles = Path(env["FINAL_BUNDLES"])
artifact = Path(env["ARTIFACT"])

assert media.is_file()
assert (artifact / "SHA256SUMS").is_file()
for name in ("mq-ubuntu-debs", "nginx-ubuntu-debs", "node-ubuntu-debs"):
    assert (bundles / name / "SHA256SUMS").is_file()

def update(path, values):
    config = yaml.safe_load(path.read_text())
    config.update(values)
    path.write_text(yaml.safe_dump(config, sort_keys=False))

with media.open("rb") as stream:
    checksum = hashlib.file_digest(stream, "sha256").hexdigest()
update(root / "deployment.yml", {
    "mq_media_path": str(media),
    "mq_media_sha256": checksum,
    "ubuntu_mq_deb_dir": str(bundles / "mq-ubuntu-debs"),
    "ubuntu_nginx_deb_dir": str(bundles / "nginx-ubuntu-debs"),
    "release_state_dir": str(root / "clean-run"),
    "release_security_inputs": str(root / "security-inputs.yml"),
    "release_vault_file": str(root / "mqweb.vault.yml"),
})
update(root / "monitoring.yml", {
    "monitoring_bundle_dir": str(artifact),
    "monitoring_ports": {env["QM_NAME"]: int(env["INITIAL_MONITORING_PORT"])},
    "monitoring_cluster": env["MON_CLUSTER"],
    "monitoring_autodiscovery_enabled": True,
})
security = root / "security-inputs.yml"
data = yaml.safe_load(security.read_text())
for identity in data["client_identities"]:
    identity["queue_manager"] = env["QM_NAME"]
security.write_text(yaml.safe_dump(data, sort_keys=False))
print("DEPLOYMENT / MONITORING / SECURITY CONFIG: OK")
