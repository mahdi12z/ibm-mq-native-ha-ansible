# IBM MQ Native HA Ansible — RC4 end-to-end installation and recovery runbook

For the RC7 offline lab session, multi-QM enrollment and complete helper source, see [RC7 lab installation](docs/RC7-LAB-INSTALLATION-EN.md).

**Release:** 1.0.0-rc.4 (implementation candidate)  
**Baseline:** IBM MQ 10.0.0.5 Developer media, Ubuntu 24.04 LTS amd64 targets, Python 3.12 controller.  
**Scope:** three MQ Linux VMs, one dedicated NGINX VM, separate Ansible controller. No Docker, Kubernetes, additional NGINX, VIP, shared disk or CRR.

This runbook consolidates the installation sequence and lessons from the earlier deployment: target-aware offline dependencies, APT simulation failures, existing MQ packages, primary installation, Vault, interrupted deployment, State reuse and frontend HTTPS. It documents the current RC4 implementation, not a verbatim transcript of the older RC2 commands. No host identities, private network addresses, proxy addresses, actual credentials, private paths or raw deployment logs are included. Every value must come from the operator's private environment. CI success is not a new four-VM acceptance test. Developer media is for the authorized lab only; commercial production use is not certified.

## 1. Architecture and network prerequisites

| Flow | Destination | Example port (inventory-controlled) |
|---|---|---:|
| Controller SSH | All four targets | 22 |
| Browser HTTPS | Dedicated NGINX frontend FQDN | 443 |
| NGINX HTTPS upstream | Each of three MQ nodes | 9443 |
| MQ application client, mTLS | Each of three MQ listener endpoints via CCDT | 14101 |
| Native HA TLS replication | Between three MQ nodes | 9501 |

Queue manager, listener and replication port are per-QM inventory values. Application traffic never goes through NGINX. Each QM has one Active instance and two Replicas. NGINX is a web-only single point of failure. Allocate independent ext4/XFS local storage, sufficient capacity and separate failure domains; the initial free-space gate checks at least 15 GiB per relevant filesystem, not workload sizing. Set each MQ node's inventory `replication_address` to its actual DNS hostname (not an IP). All three MQ nodes must resolve each peer; replication certificates use DNS SANs. Keep `ansible_host` as the management address. Verify DNS and firewall paths externally; this project does not manage firewall or DNS.

Keep the frontend FQDN (DNS SAN and NGINX server_name) separate from the shared backend SNI/SAN identity. The backend name is not a load-balanced DNS endpoint. NGINX connects to the actual inventory addresses and validates backend TLS.

## 2. Obtain source and prepare the controller

Run as an approved unprivileged operator with sudo when needed. Use a connected Ubuntu 24.04 reference machine for downloads; if the physical download host is Ubuntu 22.04, use a matching Ubuntu 24.04 amd64 reference VM or container for package resolution. Never use Jammy package metadata to build Noble bundles.

On a connected Ubuntu 24.04 controller with approved signed APT repositories:

~~~bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  git python3 python3-venv openssh-client sshpass curl openssl \
  dpkg-dev ca-certificates util-linux
python3 --version
dpkg --print-architecture
~~~

For an offline controller, provision the same prerequisites through its approved internal signed APT repository or a separately resolved offline controller OS bundle before continuing. Do not run network package downloads on isolated targets. SSH passwords are optional; omit sshpass if keys are used.

Obtain the approved Git source on the connected machine, or transfer an approved source export to an isolated controller:

~~~bash
umask 077
read -r -p 'Approved Git repository URL: ' REPO_URL
read -r -p 'New absolute source checkout path: ' PROJECT
read -r -p 'Approved branch or tag: ' SOURCE_REF
git clone --branch "$SOURCE_REF" "$REPO_URL" "$PROJECT"
cd "$PROJECT"
git rev-parse HEAD
cat VERSION
~~~

Use approved Git authentication without embedding tokens in URLs. Record the reviewed commit ID privately. Do not clone or overwrite an existing deployment directory. Use the same reviewed source revision on both reference and controller. A source-only archive may be transferred when Git is unavailable offline.

Connected reference/controller:

~~~bash
read -r -p 'Absolute virtual environment path: ' VENV
python3 -m venv "$VENV"
source "$VENV/bin/activate"
python -m pip install -r requirements.txt
ansible-playbook --version
~~~

For an isolated controller, first download wheels on the matching connected reference:

~~~bash
read -r -p 'New absolute wheelhouse path: ' WHEELHOUSE
test ! -e "$WHEELHOUSE"
install -d -m 0700 "$WHEELHOUSE"
python -m pip download --only-binary=:all: -r requirements.txt -d "$WHEELHOUSE"
(cd "$WHEELHOUSE" && sha256sum -- *.whl > SHA256SUMS)
~~~

Transfer the wheelhouse through the approved boundary; independently verify its provenance and digest manifest. On the offline controller:

~~~bash
(cd "$WHEELHOUSE" && sha256sum -c SHA256SUMS)
python3 -m venv "$VENV"
source "$VENV/bin/activate"
cd "$PROJECT"
python -m pip install --no-index --find-links "$WHEELHOUSE" -r requirements.txt
ansible-playbook --version
~~~

The project uses pinned Python dependencies and built-in Ansible modules. The empty Galaxy requirements file needs no collection download. See [AIRGAP](docs/AIRGAP.md) for wheelhouse qualification.

## 3. Create a private environment

On the controller with the venv active:

~~~bash
umask 077
read -r -p 'New absolute private environment path outside source: ' ENV_DIR
test "$ENV_DIR" != "$PROJECT"
test ! -e "$ENV_DIR"
install -d -m 0700 "$ENV_DIR"
cp -a inventories/example "$ENV_DIR/inventory"
chmod -R go-rwx "$ENV_DIR/inventory"
install -m 0600 deployment.example.yml "$ENV_DIR/deployment.yml"
install -m 0600 security.example.yml "$ENV_DIR/security-inputs.yml"
export INV="$ENV_DIR/inventory"
export CFG="$ENV_DIR/deployment.yml"
export ANSIBLE_CONFIG="$PROJECT/ansible.cfg"
export ANSIBLE_HOST_KEY_CHECKING=True
~~~

Use absolute paths outside the source tree. An existing environment must instead reuse its original inventory, config, Vault and State; do not repeat the initialization commands.

Edit the private inventory and site parameters first:

~~~bash
"${EDITOR:-vi}" "$INV/hosts.yml"
"${EDITOR:-vi}" "$INV/group_vars/all/site.yml"
"${EDITOR:-vi}" "$ENV_DIR/security-inputs.yml"
~~~

The example inventory uses documentation-only addresses and names; the installer rejects them for deployment. Supply the actual three MQ aliases, one NGINX alias, management addresses, replication addresses, SSH user and port. Each alias must equal its target OS hostname. Supply actual frontend/backend DNS identities, desired QM names and ports, approved MQ version and log sizing. Keep required TLS, mTLS, independent storage and direct CCDT policies unchanged. See [Inventory](docs/INVENTORY.md) for every key.

Optionally persist only the local shell paths (no credentials) in a private environment script:

~~~bash
{
  printf 'export PROJECT=%q\n' "$PROJECT"
  printf 'export VENV=%q\n' "$VENV"
  printf 'export ENV_DIR=%q\n' "$ENV_DIR"
  printf 'export INV=%q\n' "$INV"
  printf 'export CFG=%q\n' "$CFG"
  printf 'export ANSIBLE_CONFIG=%q\n' "$PROJECT/ansible.cfg"
  printf 'export ANSIBLE_HOST_KEY_CHECKING=True\n'
  printf 'source "$VENV/bin/activate"\ncd "$PROJECT"\n'
} > "$ENV_DIR/controller-env.sh"
chmod 0600 "$ENV_DIR/controller-env.sh"
~~~

After reconnecting to the controller, source that private script using its actual location. This restores variables without changing deployment state.

## 4. SSH, target facts and target package inventory

Enroll each target SSH host key only after independent fingerprint verification. Do not disable SSH host-key checking. Validate network reachability, actual hostnames and sudo:

~~~bash
cd "$PROJECT"
python bin/check_contract.py "$INV"
ansible all -i "$INV/hosts.yml" -m ping --ask-pass
ansible all -i "$INV/hosts.yml" -b -m command \
  -a 'id -u' --ask-pass --ask-become-pass
ansible all -i "$INV/hosts.yml" -m setup \
  -a 'filter=ansible_distribution*' --ask-pass
ansible all -i "$INV/hosts.yml" -m command \
  -a 'dpkg --print-architecture' --ask-pass
~~~

All four must be reachable and Ubuntu 24.04 amd64. Use SSH key authentication when available. Run the initial audit to inspect existing packages, listeners and storage; this is read-only and its exit code alone is not proof of clean state.

~~~bash
bin/run audit "$INV" --ask-pass --ask-become-pass
~~~

Collect each target's package database privately, before package installation or OS changes. Default fetch layout creates one directory per inventory alias.

~~~bash
export STATUS_ROOT="$ENV_DIR/target-package-status"
install -d -m 0700 "$STATUS_ROOT"
ansible all -i "$INV/hosts.yml" -b -m fetch \
  -a "src=/var/lib/dpkg/status dest=$STATUS_ROOT/ flat=false" \
  --ask-pass --ask-become-pass
find "$STATUS_ROOT" -type f -name status -exec chmod 0600 {} +
~~~

These snapshots expose target package inventories and hostnames through their directory names. Never commit them. Transfer them to the approved connected Noble resolver only if policy permits. If transfer is prohibited, use an approved identical reference image and verify dependency closure on disposable offline clones.

## 5. Prepare IBM MQ and offline DEB dependencies

Run this section on the connected Noble reference machine, not on production targets. Use approved signed Ubuntu Noble package indices, plus authorized IBM media obtained through IBM's official distribution. No IBM binary is included in Git.

~~~bash
cd "$PROJECT"
read -r -p 'Absolute approved IBM MQ archive path: ' MQ_ARCHIVE
read -r -p 'Approved exact MQ version: ' MQ_VERSION
read -r -p 'Independently approved SHA256 digest: ' MQ_SHA256
test -s "$MQ_ARCHIVE"
[[ "$MQ_SHA256" =~ ^[0-9a-f]{64}$ ]]
printf '%s  %s\n' "$MQ_SHA256" "$MQ_ARCHIVE" | sha256sum -c -
python roles/mq_install/files/check-media.py "$MQ_ARCHIVE"
read -r -p 'New absolute private build directory: ' BUILD
test ! -e "$BUILD"
install -d -m 0700 "$BUILD"
python roles/mq_install/files/check-media.py "$MQ_ARCHIVE" \
  --extract "$BUILD/unpacked"
selected="$(python roles/mq_install/files/select-debs.py \
  "$BUILD/unpacked/MQServer" "$MQ_VERSION")"
mapfile -t SELECTED < <(printf '%s' "$selected" | python -c \
  'import json,sys; print("\n".join(json.load(sys.stdin)))')
test "${#SELECTED[@]}" -eq 9
sudo apt-get update
~~~

The selected IBM packages are runtime, server, java, jre, gskit, web, sdk, client and samples. MQ Explorer is a separate standalone product and is not included in this DEB install.

Read the target aliases from the private inventory or obtain them from the operator. In the following interactive step, enter only the names used in the fetched status directories. The resolver must use target snapshots, not the package state of a different distribution.

~~~bash
read -r -p 'Absolute transferred target status root: ' STATUS_ROOT
read -r -p 'Three MQ inventory aliases, space separated: ' -a MQ_HOSTS
read -r -p 'NGINX inventory alias: ' NGINX_HOST
test "${#MQ_HOSTS[@]}" -eq 3
for host in "${MQ_HOSTS[@]}"; do
  [[ "$host" =~ ^[A-Za-z0-9][A-Za-z0-9-]*$ ]] || exit 1
  sudo bin/collect-ubuntu-debs mq "$BUILD/mq-$host" \
    --status-file "$STATUS_ROOT/$host/var/lib/dpkg/status" \
    "${SELECTED[@]}"
done
[[ "$NGINX_HOST" =~ ^[A-Za-z0-9][A-Za-z0-9-]*$ ]] || exit 1
sudo bin/collect-ubuntu-debs nginx "$BUILD/nginx-ubuntu-debs" \
  --status-file "$STATUS_ROOT/$NGINX_HOST/var/lib/dpkg/status"
~~~

The collector performs APT simulation and download-only resolution. It does not install MQ or NGINX on the reference. Merge MQ dependency bundles only when duplicate filenames contain identical bytes. Keep all versioned archives needed by different targets; do not indiscriminately install the union.

~~~bash
sudo python3 - "$BUILD/mq-ubuntu-debs" "$BUILD" "${MQ_HOSTS[@]}" <<'PY'
from pathlib import Path
import hashlib, shutil, sys, subprocess
out, root = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(mode=0o700)
def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()
for host in sys.argv[3:]:
    source = root / ('mq-' + host)
    subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=source,check=True)
    for archive in source.glob('*.deb'):
        target = out / archive.name
        if target.exists():
            if digest(target) != digest(archive):
                raise SystemExit('STOP: same-name DEB content differs')
        else:
            shutil.copyfile(archive,target)
            target.chmod(0o600)
archives = sorted(out.glob('*.deb'))
if not archives:
    raise SystemExit('STOP: empty MQ dependency bundle')
(out/'SHA256SUMS').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in archives))
(out/'SHA256SUMS').chmod(0o600)
PY
sudo chown -R "$(id -u):$(id -g)" \
  "$BUILD/mq-ubuntu-debs" "$BUILD/nginx-ubuntu-debs"
(cd "$BUILD/mq-ubuntu-debs" && sha256sum -c SHA256SUMS)
(cd "$BUILD/nginx-ubuntu-debs" && sha256sum -c SHA256SUMS)
~~~

If APT simulation fails, rebuild against the correct Noble repositories and the actual target state. A package that is installed on the download host is not necessarily installed on the targets. Do not use blanket force-depends, allow-removal, allow-downgrades or network fallback. Simulate on disposable matching offline target images before approving the bundles.

## 6. Transfer approved artifacts to the controller

Transfer only the IBM archive, the two verified dependency directories and any required source/wheelhouse artifacts through an approved offline boundary. Do not transfer target snapshots to Git or copy an entire private environment. For an authorized SSH transfer into an already-created, access-controlled directory on the controller:

~~~bash
read -r -p 'Approved transfer destination (SSH user@host:absolute-directory): ' TRANSFER_DEST
scp -r "$MQ_ARCHIVE" "$BUILD/mq-ubuntu-debs" \
  "$BUILD/nginx-ubuntu-debs" "$TRANSFER_DEST"
~~~

If no network path crosses the boundary, use approved removable media or the organization's transfer process. The four targets do not need internet or registry access. On the controller verify again:

~~~bash
read -r -p 'Absolute transferred IBM archive: ' MQ_ARCHIVE
read -r -p 'Absolute MQ dependency bundle: ' MQ_DEBS
read -r -p 'Absolute NGINX dependency bundle: ' NGINX_DEBS
read -r -p 'Independently approved IBM archive digest: ' MQ_SHA256
[[ "$MQ_SHA256" =~ ^[0-9a-f]{64}$ ]]
printf '%s  %s\n' "$MQ_SHA256" "$MQ_ARCHIVE" | sha256sum -c -
(cd "$MQ_DEBS" && sha256sum -c SHA256SUMS)
(cd "$NGINX_DEBS" && sha256sum -c SHA256SUMS)
~~~

Keep every artifact outside Git. RC4 removes the mandatory **source** SHA256 manifest gate only; media and dependency integrity checks are still required.

## 7. Configure deployment and create Vault

Edit the private config:

~~~bash
"${EDITOR:-vi}" "$CFG"
~~~

Set mq_media_path, mq_media_sha256, ubuntu_mq_deb_dir, ubuntu_nginx_deb_dir, release_security_inputs, release_vault_file and release_state_dir using actual absolute paths. For new deployment, State must not exist. For a retry, preserve its original path and contents. Do not put shell variable syntax into YAML. Set the test queue name and the five explicit approvals only after reviewing license, lab CA and OAM:

- release_authorize_clean_install
- mq_license_accept
- release_lab_ca
- release_app_oam_approved
- release_remote_console_oam_approved

The current release requires mq_environment=lab and developer_lab license profile. Use the actual authorized MQ media. Do not weaken the certificate or access policies.

For a new environment only:

~~~bash
python bin/security_plan.py "$INV" "$ENV_DIR/security-inputs.yml"
python bin/init-vault.py "$INV" "$ENV_DIR/security-inputs.yml" \
  "$ENV_DIR/mqweb.vault.yml"
stat -c '%a %U' "$ENV_DIR/mqweb.vault.yml"
ansible-vault view "$ENV_DIR/mqweb.vault.yml" >/dev/null
~~~

The Vault contains randomly generated web credentials, per-node JKS passwords and AES keys. Use a strong passphrase held in the approved password manager. Ensure its path matches release_vault_file. Do not print or commit Vault data, credentials, private keys or certificate stores. Never rerun init-vault against an existing deployment.

## 8. Validate and deploy

On the controller, with the original venv and private variables loaded:

~~~bash
cd "$PROJECT"
bash bin/run validate "$INV"
bash bin/run audit "$INV" --ask-pass --ask-become-pass
bash bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
~~~

Enter SSH, sudo and Vault passphrases interactively when prompted. Inspect audit results and preserve evidence outside Git. The deploy workflow validates controller inputs, checks the target identities and admission gate, resolves offline OS/MQ dependencies, confirms exact installed MQ version and primary status, prepares stopped QMs, generates independent CSRs, signs and validates certificates, configures replication TLS, starts Native HA, configures channels/OAM on the Active instance, generates separate CCDTs, configures remote console registration and validates NGINX HTTPS. A valid package-only existing installation can be admitted; unrelated installations, existing unknown QM data or conflicting services are not automatically adopted.

Do not run an old manual patch, edit audit gates, delete State, purge MQ, disable certificate validation or recreate a Vault merely to continue a failed step.

## 9. Verify the cluster

~~~bash
bash bin/run verify "$INV" --ask-pass --ask-become-pass
~~~

The expected healthy result is exactly one Active and two Replica instances per QM, QUORUM(3/3), INSYNC(yes), BACKLOG(0), HASTATUS(Normal), mqweb and monitor services active/enabled, remote definition readback and active NGINX with valid syntax. Successful read-only verification should have no target changes.

On each MQ VM, for local diagnostics only:

~~~bash
read -r -p 'Queue manager name from private inventory: ' QM
sudo -u mqm /opt/mqm/bin/dspmqver
sudo -u mqm /opt/mqm/bin/dspmq -m "$QM" -o nativeha -x
sudo -u mqm /opt/mqm/bin/dspmqweb status
systemctl status "mqmonitor@$QM.service" mqweb.service --no-pager
sudo ss -lntp
~~~

On the currently Active instance only, inspect (do not alter) the listener and channels:

~~~bash
sudo -u mqm /opt/mqm/bin/runmqsc "$QM" <<'MQSC'
DISPLAY LISTENER(*) ALL
DISPLAY LSSTATUS(*) ALL
DISPLAY CHANNEL('FOURVM.APP.SVRCONN') SSLCAUTH SSLCIPH
DISPLAY CHANNEL('FOURVM.WEB.SVRCONN') SSLCAUTH SSLCIPH
MQSC
~~~

Do not publish raw MQSC output, network details or logs.

## 10. Verify frontend DNS and HTTPS

The actual frontend domain resolves to NGINX, not to an MQ node. Obtain its address and configured port from the private inventory. No IP-based browser fallback is supported.

~~~bash
bash bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
~~~

This is strict acceptance. The forced-address probe isolates DNS from connectivity and certificate validation. Actual DNS must also match and succeed. For direct troubleshooting on the controller:

~~~bash
export STATE_DIR="$(python -c \
  'import yaml,sys; print(yaml.safe_load(open(sys.argv[1]))["release_state_dir"])' "$CFG")"
read -r -p 'Frontend FQDN from inventory: ' WEB_FQDN
read -r -p 'NGINX inventory IPv4 address: ' NGINX_IP
read -r -p 'Frontend HTTPS port: ' HTTPS_PORT
FRONTEND_CA="$STATE_DIR/bundle/ca/web-frontend.crt"
getent ahostsv4 "$WEB_FQDN"
curl --noproxy '*' --cacert "$FRONTEND_CA" \
  --connect-timeout 5 --max-time 20 \
  --resolve "$WEB_FQDN:$HTTPS_PORT:$NGINX_IP" \
  -sS -o /dev/null -w 'HTTP %{http_code}\n' \
  "https://$WEB_FQDN:$HTTPS_PORT/ibmmq/console/"
curl --noproxy '*' --cacert "$FRONTEND_CA" \
  --connect-timeout 5 --max-time 20 \
  -sS -o /dev/null -w 'HTTP %{http_code}\n' \
  "https://$WEB_FQDN:$HTTPS_PORT/ibmmq/console/"
~~~

If the first works but the second fails, review DNS and routing. If both fail, inspect NGINX service, port binding, public CA/SAN and the backend TLS path. On NGINX:

~~~bash
sudo nginx -t
sudo systemctl status nginx --no-pager
sudo ss -lntp
sudo journalctl -u nginx --since '-30 minutes' --no-pager
sudo tail -n 50 /var/log/nginx/ibmmq-error.log
~~~

Share sanitized error classifications only. Do not use curl --insecure or disable proxy_ssl_verify as a fix. Browser clients must trust the verified frontend public CA; use the actual FQDN with /ibmmq/console/. If approved DNS is not yet available, a temporary local hosts mapping must be made outside Git and managed by the operator. See [Web Console](docs/WEB-CONSOLE.md) for authorization tests. HTTP reachability does not establish successful UI login.

## 11. Application and MQ Explorer handover

Application client connects to the three MQ listener addresses from the generated application CCDT, with mTLS. Read actual values from the private inventory and state locally; never send the remote-console CCDT or CA private keys to an application developer.

~~~bash
read -r -p 'QM name from private inventory: ' QM
read -r -p 'Dedicated test queue from deployment config: ' QUEUE
test -f "$STATE_DIR/$QM.ccdt.json"
test -f "$STATE_DIR/bundle/ca/application-server-$QM.crt"
~~~

Handover items: QM name, queue name, application channel FOURVM.APP.SVRCONN, listener port per QM, application CCDT, server public CA, authorized client certificate and securely enrolled client private key. Use ANY_TLS12 as configured. Do not give application identities administrative rights. Automatic reconnect depends on the client library/options and must be tested separately.

Follow [Client connection](docs/CLIENT-CONNECTION.md) for client-side CMS/JKS enrollment, MQCERTLABL, MQCCDTURL, MQSSLKEYR, amqsputc/amqsgetc and negative mTLS/OAM probes. Use only a dedicated empty lab queue; never consume business messages. Run:

~~~bash
bash bin/run security "$INV" "$CFG" --ask-pass --ask-become-pass
~~~

MQ Explorer is a separate standalone download obtained through IBM's authorized distribution (not a current MQ server DEB). Prefer a separate management workstation. Its administrative connection requires a separately approved administrative channel/identity and authorities; an application credential does not automatically grant Explorer access. Do not use NGINX as the MQ listener.

## 12. Recovery and repeat deployment

Use the original inventory, config, State and Vault for a retry. The RC4 deploy command selects a recognized checkpoint. Only retry after reviewing the failure and the supported checkpoint conditions.

~~~bash
python bin/prepare.py recover-mode "$INV" "$CFG"
bash bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
~~~

| Observed checkpoint | Intended behavior |
|---|---|
| Fresh | Clean admission or exact package-only MQ adoption |
| Initial | Reuse original controller client identities |
| Pre-JKS | Reuse validated existing CMS requests and stopped QMs |
| Signed | Read-only resume-web/resume-oam gates select supported continuation |
| Late | Validate original certs, ownership, healthy HA and Vault; continue CCDT, mqweb and NGINX |
| Unknown or inconsistent | Stop; preserve evidence and review manually |

Specialized resume-tls, resume-web, resume-oam and resume-nginx commands remain available. See [Recovery](docs/RECOVERY.md) for exact prerequisites. Never run two deployment processes concurrently. Unchanged late recovery is intended to avoid Native HA restart and unnecessary mqweb restart/NGINX reload. This is not general convergent repair of arbitrary partial states. Broken quorum, partially imported certificates, foreign service configuration, half-configured dpkg or a changed inventory require manual review.

## 13. Lessons and troubleshooting

| Previous problem | RC4 action / safe diagnosis |
|---|---|
| Dependency download from wrong OS | Noble amd64 resolver with target dpkg status |
| APT Exit 100 / incompatible dependencies | Review simulation, rebuild bundle, no forced install |
| All DEBs installed as mandatory roots | Private offline APT index; resolve only requested roots |
| Source manifest mismatch | No mandatory source SHA256 gate; preserve artifact checks |
| Vault load failed | Verify original path, file mode and passphrase using ansible-vault view redirected to /dev/null |
| MQ already installed | Exact package-only admission; no unknown queue-manager adoption |
| Repeated deploy rejected | Recognized checkpoint recovery; unknown state remains fail-closed |
| Existing State directory | Preserve original keys, CA and Vault; validate state |
| Primary Installation: No | Reconcile primary only after exact installation validation |
| Manual adoption patch rerun | Integrated admission and primary checks; no patch required |
| Frontend curl failure | Distinguish DNS, TLS, NGINX and backend reachability |

For package problems, use read-only inspection on the affected node:

~~~bash
sudo dpkg --audit
sudo apt-get -s --no-remove check
dpkg-query -W -f='${Package}\t${db:Status-Status}\t${Version}\n' 'ibmmq-*'
~~~

If dpkg reports unfinished transactions, stop and arrange approved package repair. Do not blindly run apt --fix-broken against isolated nodes or delete installed packages. If certificate/state validation fails, do not rotate or regenerate credentials to bypass it.

## 14. Acceptance checklist and backups

- [ ] Source scan, fixtures, Ansible syntax and reviewed commit.
- [ ] Verified offline artifacts and target dependency closure.
- [ ] Fresh four-VM deployment, no manual patch required.
- [ ] Native HA health, monitor and listener validation.
- [ ] Verified HTTPS, actual DNS, UI login and authorization.
- [ ] Positive and negative mTLS/OAM tests, dedicated test queue put/get.
- [ ] Repeat deployment and interruption at supported checkpoints without unintended changes.
- [ ] Controlled Native HA failover and client reconnect, persistent message survives.
- [ ] Controlled web outage and single-node reboot.
- [ ] Approved license and operational handover.

Failover and reboot commands are disruptive; run only on a disposable/authorized lab after healthy quorum and approved change window. Use [Failover](docs/FAILOVER.md) and [Backup/restore](docs/BACKUP-RESTORE.md). Retain encrypted backup of private State, inventory, Vault and authorized credentials outside Git. Keep CA/private keys access-controlled. Do not claim RC4 runtime qualification solely from earlier deployment results or GitHub Actions.

## 15. Repository hygiene

Before publication, run:

~~~bash
python bin/scan-source.py
bash bin/run validate inventories/example
git status --short
git diff --cached --stat
~~~

Review the staged diff in a private terminal. Do not commit actual inventory, proxy/DNS settings, package status snapshots, deployment state, media, SSH keys, Vault, certificate/key stores, logs or credentials. Examples may use RFC 5737 documentation addresses and reserved example DNS names only; vendor versions and default service ports are not server identities.

Sanitizing current files does not remove previously committed data from Git history, other refs, forks or caches. History remediation is a separate approved operation; avoid force-pushing or rewriting history without authorization. If credentials are ever exposed, rotate/revoke them through the approved procedure.


## Monitoring installation after base deployment

The central Prometheus/Grafana/Alertmanager stack is external. NGINX status and its exporter are installed by the base NGINX play; MQ and Node Exporter require explicit post-deployment stages. Prepare the Node Exporter DEBs with the `node` collector and the MQ exporter build bundle using [the monitoring reference](docs/MONITORING.md) (from the repository root). Use approved Noble amd64 dependencies for each target's package state; the NGINX bundle must contain prometheus-nginx-exporter.

~~~bash
install -m 0600 monitoring-node.example.yml "$ENV_DIR/monitoring-node.yml"
install -m 0600 monitoring.example.yml "$ENV_DIR/monitoring.yml"
export NODE_MON="$ENV_DIR/monitoring-node.yml" MQ_MON="$ENV_DIR/monitoring.yml"
${EDITOR:-vi} "$NODE_MON"
${EDITOR:-vi} "$MQ_MON"
bin/run monitoring-node "$INV" "$NODE_MON" --ask-pass --ask-become-pass
bin/run monitoring "$INV" "$MQ_MON" --ask-pass --ask-become-pass
ansible-playbook -i "$INV/hosts.yml" monitoring/verify.yml -e "@$MQ_MON" --ask-pass --ask-become-pass
~~~

Set bundle paths, the cluster label, explicit unique exporter ports for multiple inventory QMs, bind addresses and the trusted Prometheus source CIDRs in private files before running. Permit remote HTTP only on protected monitoring networks with an external firewall. Discovery runs on all three MQ nodes; only an inventory-defined local Active, synchronized QM with majority quorum is advertised. This is role-aware discovery, not automatic provisioning of arbitrary new QMs. Configure DNS-based HTTP-SD URLs for all three nodes in the external Prometheus, set the actual ports and cluster labels, and include static Node Exporter and NGINX exporter targets. Validate the full central configuration with `promtool check config` and `promtool check rules` before reload. Confirm target health, one active exporter per QM, discovery health, host metrics and NGINX metrics. Run the authorized failover procedure separately and measure discovery/scrape gaps. Do not scrape NGINX stub_status directly from Prometheus.

For existing manual deployments, do not run the clean installation path. Verify healthy quorum and ownership of existing service units first; enable legacy monitoring migration only after reviewing the affected units. The monitoring add-on does not resolve MQ Web Console registration or authentication issues.

See [Architecture](docs/ARCHITECTURE.md) for the monitoring diagram, external HAProxy boundary, supported names and known unresolved items.
