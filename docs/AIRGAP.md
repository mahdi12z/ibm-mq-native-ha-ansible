# Offline preparation

Only the controller/reference systems may contact approved repositories. Target playbooks use local verified archives, `apt-get --no-remove` with both APT source locations disabled for each invocation, no repository modification and no internet fallback. Keep APT's local archive acquisition enabled so it can resolve the absolute file paths passed to dpkg. Keep binary artifacts outside Git. Provenance matters: SHA256 detects alteration relative to approved hash; it is not publisher authentication.

## Controller

On a connected reference controller matching OS/CPU/Python 3.12, use approved Python package source and OS repositories. Download dependencies including transitive wheels; review and hash them.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
read -r -p 'Absolute wheelhouse path: ' WHEELHOUSE
mkdir -p "$WHEELHOUSE"
python -m pip download --only-binary=:all: -r requirements.txt -d "$WHEELHOUSE"
(cd "$WHEELHOUSE" && sha256sum -- *.whl > SHA256SUMS)
```

Transfer to offline controller using an approved method. Verify external trusted hash/provenance, then `cd "$WHEELHOUSE" && sha256sum -c SHA256SUMS` in a subshell. In a clean controller venv run `python -m pip install --no-index --find-links "$WHEELHOUSE" -r requirements.txt`. Capture `python -m pip freeze` outside Git. Direct pins are not a complete transitive lock; test the actual resolver, build a reviewed hash-locked wheelhouse before certification. Install controller SSH client, sshpass if needed, curl, OpenSSL and dpkg tools from approved Ubuntu packages. Only builtin Ansible modules are required; `requirements.yml` is empty deliberately.

## IBM media and OS dependencies

Obtain authorized IBM MQ Advanced for Developers Ubuntu Linux x64 media for selected release (10.0.0.5 baseline). No binary redistributed here. Verify trusted digest and archive:

```bash
read -r -p 'Approved IBM MQ archive absolute path: ' MEDIA
sha256sum "$MEDIA"
python roles/mq_install/files/check-media.py "$MEDIA"
EXTRACT_DIR="$(mktemp -d)/unpacked"
python roles/mq_install/files/check-media.py "$MEDIA" --extract "$EXTRACT_DIR"
read -r -p 'Exact MQ version: ' MQ_VERSION
python roles/mq_install/files/select-debs.py "$EXTRACT_DIR/MQServer" "$MQ_VERSION"
```

The archive validator allows reviewed internal links, including narrow IBM JRE legal alias normalization; traversal, special files, unknown/escaping links and overwrite are refused. Base packages: runtime, server, java, jre, gskit, web, sdk, client, samples. Optional MFT/AMS/AMQP/XR and MQ Explorer not installed by this candidate; MQ Explorer is separate client software. IBM licenses still apply.

Use a matching clean Ubuntu 24.04 reference image with trusted signed APT indices and `bin/collect-ubuntu-debs`. On that reference as root, with the approved media already extracted and repo source available:

```bash
set -euo pipefail
read -r -p 'New absolute MQ dependency directory: ' MQ_DEBS
read -r -p 'New absolute NGINX dependency directory: ' NGINX_DEBS
selected="$(python roles/mq_install/files/select-debs.py "$EXTRACT_DIR/MQServer" "$MQ_VERSION")"
mapfile -t SELECTED < <(printf '%s' "$selected" | python -c 'import json,sys; print("\n".join(json.load(sys.stdin)))')
test "${#SELECTED[@]}" -eq 9
bin/collect-ubuntu-debs mq "$MQ_DEBS" "${SELECTED[@]}"
bin/collect-ubuntu-debs nginx "$NGINX_DEBS"
```

Helper downloads only, removes copied IBM DEBs from the OS bundle, creates SHA256SUMS. APT resolution on a dirty or already-installed reference may omit needed dependencies. Simulate exact local install on clean offline clone of each target image and record complete dependency closure. Do not add a network fallback. Configure media/digest and bundle paths in deployment config. A mismatch stops the workflow; do not bypass archive, digest or package-version checks.

## Target-aware resolution (RC3)

Fetch each approved target's /var/lib/dpkg/status using Ansible fetch before building its bundle. Resolve on Ubuntu 24.04 amd64 with the approved Noble indices, even if the physical download machine is 22.04 (use a Noble VM/container). Pass `--status-file /absolute/path/to/status` after the destination and before the selected IBM package paths. Build per-target bundles, merge DEBs by filename only when identical, regenerate SHA256SUMS and test on exact target images. The target uses a private, digest-verified file-only APT index, installs missing roots instead of forcing all archives, rejects removal/downgrade, and never enables a network repository. The approved IBM media is installed using that same dependency resolver. Source manifests are not a validation gate; media and DEB checksums remain required.


## Monitoring packages (Ubuntu 24.04 amd64)

On a representative connected Ubuntu 24.04 amd64 reference host with the approved APT sources, download Node Exporter and its dependency closure without installing packages:

```bash
sudo bin/collect-ubuntu-debs monitoring /absolute/new/node-exporter-debs
cd /absolute/new/node-exporter-debs
sha256sum -c SHA256SUMS
```

Transfer this verified directory to the offline controller using the approved transfer procedure and set `monitoring_node_deb_dir` in the private monitoring configuration. The MQ exporter binary bundle is separate and is supplied through `monitoring_bundle_dir`. The monitoring workflow is documented in [Monitoring v2](MONITORING-V2.md).
