import os
import hashlib
import shutil
import subprocess
from pathlib import Path

source = Path(os.environ["BUNDLE_WORKDIR"])
destination = Path(os.environ["FINAL_BUNDLES"])
groups = {
    "mq-ubuntu-debs": sorted(source.glob("mq-*")),
    "nginx-ubuntu-debs": [source / "nginx"],
    "node-ubuntu-debs": sorted(source.glob("node-*")),
}
def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

for name, directories in groups.items():
    if not directories:
        raise SystemExit(f"STOP: Missing input for {name}")
    target = destination / name
    target.mkdir(mode=0o700)
    versions = {}
    for directory in directories:
        subprocess.run(["sha256sum", "--check", "--strict", "SHA256SUMS"],
                       cwd=directory, check=True, stdout=subprocess.DEVNULL)
        for package in sorted(directory.glob("*.deb")):
            identity = subprocess.check_output(
                ["dpkg-deb", "-f", str(package), "Package"], text=True).strip()
            version = subprocess.check_output(
                ["dpkg-deb", "-f", str(package), "Version"], text=True).strip()
            if identity in versions and versions[identity] != version:
                raise SystemExit(f"STOP: Version conflict: {identity}")
            versions[identity] = version
            output = target / package.name
            if output.exists():
                if digest(output) != digest(package):
                    raise SystemExit(f"STOP: Checksum conflict: {package.name}")
            else:
                shutil.copyfile(package, output)
    packages = sorted(target.glob("*.deb"))
    if not packages:
        raise SystemExit(f"STOP: Empty output: {name}")
    (target / "SHA256SUMS").write_text(
        "".join(f"{digest(p)}  {p.name}\n" for p in packages))
    print(f"{name}: {len(packages)} packages")
print("BUNDLE MERGE: PASS")
