# Download the project offline bundle

Run on a connected, trusted Ubuntu 24.04 amd64 reference controller as a normal user with sudo access. The script downloads artifacts and resolves APT dependencies without installing packages or changing target VMs. It requires configured, signed Ubuntu repositories and approved repositories containing the exact Prometheus and Grafana versions. It does not add repositories or change trust settings.

## Contents

- Licensed IBM MQ archive with the nine selected installation packages
- Ubuntu dependency bundles for MQ, NGINX, Node Exporter, Prometheus and Grafana
- Approved Go toolchain archive and compiled IBM MQ Prometheus exporter
- Python wheels for requirements.txt, including resolved dependencies
- SHA256SUMS for the complete bundle and wheelhouse

The repository already contains dashboards, provisioning, discovery, roster and Ansible code. No additional Grafana plugins are downloaded. Optional IBM components and separate monitoring stacks are outside this project.

## Prepare the reference

Use approved signed APT sources. Follow the Grafana publisher instructions at https://grafana.com/docs/grafana/latest/setup-grafana/installation/debian/ and your organization's mirror policy. Refresh package indices and inspect available versions.

```bash
sudo apt-get update
apt-cache policy nginx prometheus prometheus-node-exporter grafana
apt-cache madison prometheus grafana
python3.12 -m venv .venv
source .venv/bin/activate
```

Provide a trusted Python package index through your normal pip configuration. The script invokes pip download, which resolves wheels for this reference interpreter. Do not embed credentials in the manifest.

Obtain licensed IBM MQ media from your authorized IBM channel, https://www.ibm.com/support/pages/downloading-ibm-mq-1000-lts . Use an independently approved SHA256. Go releases and checksums are published at https://go.dev/dl/ . Use an approved version compatible with the pinned exporter source and MQ SDK. Download sources may be HTTPS URLs or absolute local files. All three artifacts require independently approved SHA256 pins.

The MQ exporter is built against the exact MQ SDK version. On a trusted connected reference with the matching MQ SDK, Go and C compiler installed, build it using the existing project helper. The build helper fetches the pinned IBM source tag and verifies Go modules. Review and approve the resulting binary and its provenance before adding its hash to the bundle manifest.

```bash
read -r -p 'New absolute exporter output directory: ' EXPORT_BUILD
read -r -p 'MQ SDK installation path: ' MQ_SDK
read -r -p 'Exact MQ version: ' MQ_VERSION
bash monitoring/build-native.sh "$EXPORT_BUILD" "$MQ_SDK" "$MQ_VERSION"
(cd "$EXPORT_BUILD" && sha256sum -c SHA256SUMS)
```

Alternatively use a previously approved, matching executable. A Go toolchain archive is collected for reproducible rebuilding, not installed on MQ nodes.

## Collect target package state

APT resolution depends on installed packages. Capture /var/lib/dpkg/status for each representative target image before building the bundle. Use separate snapshots when host package states differ. Do not use a dirty reference host as a substitute. The following read-only example fetches one snapshot; repeat for each target role using the approved inventory and alias.

```bash
umask 077
read -r -p 'Inventory hosts.yml path: ' INV_FILE
read -r -p 'Target inventory alias: ' TARGET
read -r -p 'New absolute private status file: ' STATUS_FILE
ansible -i "$INV_FILE" "$TARGET" --ask-pass --ask-become-pass -b \
  -m ansible.builtin.fetch -a "src=/var/lib/dpkg/status dest=$STATUS_FILE flat=true"
```

Use a new private destination for each snapshot. Confirm that each fetched path is a regular nonempty file. For multiple heterogeneous targets, prepare bundles separately and validate dependency closure against each exact target image. Keep the snapshots private.

## Download and verify

Copy the example outside Git and edit all placeholders. Set exact Debian versions from apt-cache. Use approved media, exporter and Go hashes. Select an output directory that does not exist.

```bash
source .venv/bin/activate
umask 077
read -r -p 'Private working directory: ' PRIVATE_ROOT
export BUNDLE_CONFIG="$PRIVATE_ROOT/offline-bundle.json"
cp offline-bundle.example.json "$BUNDLE_CONFIG"
chmod 600 "$BUNDLE_CONFIG"
${EDITOR:-vi} "$BUNDLE_CONFIG"
read -r -p 'New absolute bundle directory: ' BUNDLE
sudo -v
python bin/prepare-offline-bundle.py --config "$BUNDLE_CONFIG" --output "$BUNDLE"
(cd "$BUNDLE" && sha256sum -c SHA256SUMS)
```

The script stages files in a sibling directory and retains an incomplete directory on failure. Review the failure, remove only the confirmed incomplete staging directory manually, then retry with a new output path. It refuses to overwrite an existing bundle. Network and proxy settings follow the controller environment. Do not disable TLS verification.

## Transfer and deploy

Transfer the bundle through the approved air-gap channel. Verify the root manifest and independent approved digest/signature at the destination. Local checksums detect corruption and do not authenticate the publisher. Configure deployment paths using the resulting directories. The IBM archive is artifacts/ibm-mq.tar.gz, the exporter is artifacts/mq_prometheus, and package directories are mq-debs, nginx-debs, node-debs, prometheus-debs and grafana-debs. The wheelhouse is wheelhouse.

```bash
(cd "$BUNDLE" && sha256sum -c SHA256SUMS)
python -m pip install --no-index --find-links "$BUNDLE/wheelhouse" -r requirements.txt
python monitoring/verify-bundle.py "$BUNDLE/artifacts" "$MQ_VERSION"
```

Set MQ_VERSION to the approved exact version before verification. Follow [INSTALL-TO-OPERATIONS-EN](INSTALL-TO-OPERATIONS-EN.md), [AIRGAP](AIRGAP.md), [MONITORING](MONITORING.md) and [Grafana](../grafana/README.md) for deployment. Grafana expects a single grafana_*.deb in its bundle. Test installation on a clean offline clone of every target image before production. The bundle downloader does not prove runtime compatibility or deploy services.
