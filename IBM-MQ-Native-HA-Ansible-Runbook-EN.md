# IBM MQ Native HA with Ansible
## Clean Installation, Configuration, Deployment, and Verification Runbook

> Sanitized RC2 reference. All addresses are RFC 5737 documentation examples, names under `.invalid` are placeholders, and account names, paths, digests and port allocations must be reviewed and supplied privately. No example represents a live environment. Do not copy the example hosts or proxy entries unchanged.

**Example topology:** FourVM Lab  
**Repository:** `mahdi12z/ibm-mq-native-ha-ansible`  
**Project release:** `1.0.0-rc.2`  
**IBM MQ level:** `10.0.0.5`

> **Scope and safety:** This runbook describes a clean deployment to four fresh Ubuntu 24.04 amd64 target VMs. Do not run `deploy` against an existing MQ or NGINX installation. For a new environment, use fresh target VMs or explicitly approved clean snapshots, a new private state directory, newly generated credentials, and new PKI material. This is an RC lab deployment using the IBM MQ Developer license profile. It is not a production certification.

---

## 1. Example topology, addresses, and DNS names

| Role | Hostname / inventory alias | IPv4 address | Purpose |
|---|---|---:|---|
| Ansible Controller | `controller-example` | `192.0.2.10` | Runs Ansible and retains private deployment state and PKI material |
| MQ Node 1 | `mq-example-1` | `192.0.2.1` | Native HA member |
| MQ Node 2 | `mq-example-2` | `192.0.2.2` | Native HA member |
| MQ Node 3 | `mq-example-3` | `192.0.2.3` | Native HA member |
| NGINX | `proxy-example` | `192.0.2.4` | HTTPS frontend and reverse proxy |

### DNS and TLS names

| Variable | Reference value | Purpose |
|---|---|---|
| `nginx_public_fqdn` | `mq.example.invalid` | Public frontend name and NGINX frontend certificate SAN |
| `mqweb_backend_tls_name` | `mq-backend.example.invalid` | Shared backend certificate SAN and upstream TLS SNI |
| `nginx_https_port` | `443` | Frontend HTTPS port |
| `mqweb_port` | `9443` | MQ Web HTTPS port on each MQ node |
| `listener_port` | `14101` | Application listener port for the configured queue manager |
| `replication_port` | `9501` | Native HA replication port |

The frontend name resolves to the NGINX VM. NGINX connects to the three MQ nodes using their inventory addresses. The common backend name is used for TLS SNI and certificate validation.

### Example `/etc/hosts` entries

Illustrative entries only; replace the reserved addresses and example names with privately configured values:

```text
192.0.2.4 mq.example.invalid mq
192.0.2.1 mq-backend.example.invalid
192.0.2.2 mq-backend.example.invalid
192.0.2.3 mq-backend.example.invalid
```

**Important:** The current project documentation treats DNS/name resolution as an external prerequisite. Do not assume that the current playbooks manage `/etc/hosts`. Defining FQDN variables in `site.yml` does not modify host name-resolution files. To automate this too, add and test a separate variable-driven hosts-management task or role.

---

## 2. Controller paths and private environment layout

Reference paths on the Controller:

```text
/home/operator/ibm-mq-native-ha-ansible       # Git repository
/home/operator/.venvs/ibm-mq-ansible          # Python and Ansible virtual environment
/home/operator/ibm-mq-private                 # Private environment; outside Git
```

Reference private layout:

```text
/home/operator/ibm-mq-private/
├── inventory/
│   ├── hosts.yml
│   └── group_vars/all/site.yml
├── deployment.yml
├── security/
│   ├── security-inputs.yml
│   └── mqweb.vault.yml
├── media/
│   ├── 10.0.0.5-IBM-MQ-Advanced-for-Developers-UbuntuLinuxX64.tar.gz
│   ├── mq-ubuntu-debs/
│   ├── nginx-ubuntu-debs/
│   └── unpacked-10.0.0.5/MQServer/
├── state/
│   └── <unique-state-directory-per-installation>/
└── source-backups/
```

Keep private inputs and generated secrets outside the Git repository. Never commit the private deployment YAML, private inventory, Vault, CA private keys, client private keys, keystores, stash files, CSRs, issued private material, or deployment state.

Run Python and Ansible as the `operator` account on the Controller. The Ansible virtual environment exists on the Controller only; do not try to use its path on an MQ target. When operating from a root shell, use `runuser -u operator -- env PATH=...` as shown later.

---

## 3. Configuration model: where each variable belongs

Keep environment-specific values in the private configuration files. Do not hardcode IP addresses, FQDNs, ports, or environment-specific values in playbooks or roles.

| File | Responsibility | Examples |
|---|---|---|
| `inventory/hosts.yml` | Hostnames, management IPs, replication IPs, SSH settings | `ansible_host`, `replication_address`, `ansible_user`, `ansible_port` |
| `inventory/group_vars/all/site.yml` | Topology, FQDNs, ports, TLS policy, MQ settings | `nginx_public_fqdn`, `mqweb_backend_tls_name`, `mq_queue_managers`, `mq_version` |
| `deployment.yml` | MQ media, dependency bundles, state path, security inputs, Vault path, approvals | `mq_media_path`, `release_state_dir`, `release_lab_ca` |
| `security-inputs.yml` | Web accounts, client identities, firewall policy declaration | `web_accounts`, `client_identities`, `firewall_mode` |
| `mqweb.vault.yml` | Generated passwords and key material | `mqweb_account_passwords`, `mqweb_keystore_passwords`, `mqweb_aes_keys` |

### 3.1 Inventory: IP addresses and SSH

Private file: `inventory/hosts.yml`.

Reference inventory:

```yaml
all:
  vars:
    ansible_user: operator
    ansible_port: 22

  children:
    mq_nodes:
      hosts:
        mq-example-1:
          ansible_host: 192.0.2.1
          replication_address: 192.0.2.1
        mq-example-2:
          ansible_host: 192.0.2.2
          replication_address: 192.0.2.2
        mq-example-3:
          ansible_host: 192.0.2.3
          replication_address: 192.0.2.3

    nginx_nodes:
      hosts:
        proxy-example:
          ansible_host: 192.0.2.4
```

Inventory requirements:

- Exactly three hosts must belong to `mq_nodes` and exactly one host to `nginx_nodes`.
- Each inventory alias must match the target VM's actual OS hostname.
- `ansible_host` is the management and service address for that node.
- `replication_address` is the address of the Native HA interface. It may equal that node's management IP, as it does in the example environment, or use a separate interface on the same node. Never use another node's IP.
- IPv4 addresses must be unique.
- Define SSH user and port under `all.vars`. Do not place passwords or private SSH keys in Inventory.

### 3.2 Site variables

Private file: `inventory/group_vars/all/site.yml`.

The following keys are part of the project's configuration contract. Reference values are shown where known from the example environment:

| Variable | Reference value / policy |
|---|---|
| `nginx_domain_only` | `true` |
| `nginx_verify_backend_tls` | `true` |
| `mq_replication_tls_required` | `true` |
| `mq_application_mtls_required` | `true` |
| `mq_first_start_requires_tls` | `true` |
| `mq_independent_private_keys` | `true` |
| `site_offline_required` | `true` |
| `nginx_allow_ip_frontend` | `false` |
| `site_deployment_ready` | `false` |
| `mq_storage_mode` | `independent_local` |
| `mq_client_route` | `direct_ccdt` |
| `mqweb_backend_tls_name` | `mq-backend.example.invalid` |
| `nginx_public_fqdn` | `mq.example.invalid` |
| `mqweb_port` | `9443` |
| `nginx_https_port` | `443` |
| `mq_install_path` | `/opt/mqm` |
| `mq_data_root` | `/var/mqm` |
| `mq_installation` | `Installation1` |
| `mq_license_profile` | `developer_lab` |
| `mq_version` | `10.0.0.5` |
| `mq_nofile` | Integer, at least `10240`; retain the currently tested value |

The `mq_queue_managers` list contains the queue manager name, replication/listener ports, and log sizing values. The reference topology has one queue manager:

```yaml
mq_queue_managers:
  - name: QM01
    replication_port: 9501
    listener_port: 14101
    log_file_pages: <copy-the-current-tested-value>
    log_primary: <copy-the-current-tested-value>
    log_secondary: <copy-the-current-tested-value>
```

The actual log sizing values were not included in the output used to prepare this runbook. Copy them from the current private `site.yml`; do not guess or substitute placeholder values. Configured ports must be at least 1024 and must not conflict with other allocated ports, including SSH and Web ports.

The required Boolean and fixed-policy values above are safety constraints, not casual tuning options. Keep the TLS requirements enabled, keep IP-based frontend access disabled, and retain `independent_local` storage and `direct_ccdt` client routing unless a separately reviewed project change explicitly changes them. The current MQ install/data paths and installation name are deliberately restricted to the tested vendor layout.

### 3.3 Deployment configuration

Private file: `/home/operator/ibm-mq-private/deployment.yml`.

The repository's `deployment.example.yml` defines these keys:

| Variable | Purpose |
|---|---|
| `release_authorize_clean_install` | Explicit authorization for a clean install on fresh targets |
| `mq_license_accept` | IBM MQ license acceptance |
| `mq_environment` | Environment label; `lab` in the example environment |
| `mq_media_path` | IBM MQ installation archive on the Controller |
| `mq_media_sha256` | SHA-256 digest of the approved local archive |
| `ubuntu_mq_deb_dir` | Offline MQ dependency bundle directory |
| `ubuntu_nginx_deb_dir` | Offline NGINX dependency bundle directory |
| `release_state_dir` | New, unique state directory for this installation |
| `release_security_inputs` | Path to `security-inputs.yml` |
| `release_vault_file` | Path to the encrypted Vault file |
| `release_lab_ca` | Explicit approval to use the lab CA |
| `release_lab_queue` | Test queue name; `LAB.TEST` in the example environment |
| `release_app_oam_approved` | Approval of the application OAM policy |
| `release_remote_console_oam_approved` | Approval of the documented remote-console OAM policy |

Reference values and paths:

```yaml
release_authorize_clean_install: true
mq_license_accept: true
mq_environment: lab
mq_media_path: /home/operator/ibm-mq-private/media/10.0.0.5-IBM-MQ-Advanced-for-Developers-UbuntuLinuxX64.tar.gz
mq_media_sha256: REPLACE_WITH_APPROVED_SHA256
ubuntu_mq_deb_dir: /home/operator/ibm-mq-private/media/mq-ubuntu-debs
ubuntu_nginx_deb_dir: /home/operator/ibm-mq-private/media/nginx-ubuntu-debs
release_state_dir: /home/operator/ibm-mq-private/state/<NEW-UNIQUE-STATE-DIRECTORY>
release_security_inputs: /home/operator/ibm-mq-private/security/security-inputs.yml
release_vault_file: /home/operator/ibm-mq-private/security/mqweb.vault.yml
release_lab_ca: true
release_lab_queue: LAB.TEST
release_app_oam_approved: true
release_remote_console_oam_approved: true
```

This is a reference template, not a ready-to-run configuration for a second installation. Replace `<NEW-UNIQUE-STATE-DIRECTORY>` with a genuinely new directory name that does not exist yet. Do not reuse the prior deployment's state, Vault, CA, or client identities for an independent environment.

The SHA-256 value above was calculated locally for the archive used in the reference lab. It is not, by itself, an IBM-published detached signature or proof of publisher authenticity. Independently validate the media source and digest according to your organization's software supply-chain policy.

### 3.4 Security inputs

Private file: `security/security-inputs.yml`.

Reference schema:

```yaml
firewall_mode: unmanaged
management_cidrs: []
application_cidrs: []
ssh_cidrs: []

web_accounts:
  - name: mqadmin
    role: MQWebAdmin
  - name: mqreadonly
    role: MQWebAdminRO
  - name: mqwebuser
    role: MQWebUser

client_identities:
  - name: mqapp01
    queue_manager: QM01
    certificate_dn: CN=mqapp01
```

`mqadmin` is the Web Console administrator, `mqreadonly` has the read-only console role, and `mqwebuser` has the restricted Web user role. These console login accounts are not the same as the internal MQ Web bridge identities `mqrweb1`, `mqrweb2`, and `mqrweb3`.

The current firewall mode is `unmanaged`; the playbooks do not configure firewall rules. Follow the naming and identity restrictions in `docs/INVENTORY.md` and `SECURITY.md`. A distinct client identity is required for each queue manager.

### 3.5 Ansible Vault

The encrypted Vault contains three mappings:

- `mqweb_account_passwords`
- `mqweb_keystore_passwords`
- `mqweb_aes_keys`

Do not put passwords in `deployment.yml` or `security-inputs.yml`. Never paste Vault contents, passphrases, private keys, or generated secrets into chat, tickets, source control, or captured logs.

---

## 4. Bootstrap the Controller: OS packages, Python, Ansible, and repository

This section starts from a fresh Ubuntu 24.04 LTS Controller. Run OS package commands as `root`; run Git, Python, Ansible, and project commands as the dedicated `operator` user. The Ansible virtual environment belongs on the Controller only. Do not expect `/home/operator/.venvs/ibm-mq-ansible` to exist on the MQ nodes.

### 4.1 Install Controller OS prerequisites

Log in to `controller-example` as an administrator and become root:

```bash
sudo -i
set -euo pipefail

apt-get update
apt-get install -y \
  ca-certificates \
  curl \
  wget \
  git \
  openssh-client \
  openssl \
  python3 \
  python3-venv \
  python3-pip \
  python3-dev \
  build-essential \
  libffi-dev \
  libssl-dev \
  python3-yaml \
  jq \
  tar \
  gzip \
  xz-utils \
  unzip \
  rsync \
  dpkg-dev \
  gnupg
```

Install `sshpass` only when SSH password authentication is required. SSH key authentication is preferred:

```bash
apt-get install -y sshpass
```

The reference Controller was Ubuntu 24.04.2 LTS amd64 with Python 3.12.3. Confirm the installed versions:

```bash
. /etc/os-release
printf '%s %s\n' "$PRETTY_NAME" "$(dpkg --print-architecture)"
python3 --version
```

### 4.2 Configure the package proxy when required

The following documentation-only proxy address illustrates the syntax. Replace it with an approved private proxy address or omit the proxy configuration. These settings are session-local and do not permanently alter APT configuration:

```bash
export http_proxy=http://198.51.100.10:3128
export https_proxy=http://198.51.100.10:3128
export HTTP_PROXY="$http_proxy"
export HTTPS_PROXY="$https_proxy"
export no_proxy=localhost,127.0.0.1,192.0.2.0/24
export NO_PROXY="$no_proxy"
```

If APT itself must use this proxy, create an APT proxy file:

```bash
cat >/etc/apt/apt.conf.d/80fourvm-proxy <<'EOF'
Acquire::http::Proxy "http://198.51.100.10:3128";
Acquire::https::Proxy "http://198.51.100.10:3128";
EOF
apt-get update
```

For a network without a proxy, omit this section. Remove `/etc/apt/apt.conf.d/80fourvm-proxy` when it is no longer appropriate.

### 4.3 Create or verify the `operator` account and directories

The example assumes an `operator` account. On a new Controller, create it only if it does not exist, then create the required directories:

```bash
if ! id operator >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash operator
fi

install -d -o operator -g operator -m 0755 /home/operator
install -d -o operator -g operator -m 0700 /home/operator/.ssh
install -d -o operator -g operator -m 0700 /home/operator/.venvs
install -d -o operator -g operator -m 0700 /home/operator/ibm-mq-private
```

Set an approved login password for `operator` through your normal account-management process if password-based SSH or `sudo` is used. Do not put that password in this runbook or in Inventory.

### 4.4 Clone the project source

Run Git as `operator`. The reference repository is:

```text
https://github.com/mahdi12z/ibm-mq-native-ha-ansible.git
```

Clone it only if the destination does not already exist:

```bash
PROJECT=/home/operator/ibm-mq-native-ha-ansible

if [ ! -d "$PROJECT/.git" ]; then
  runuser -u operator -- env \
    HOME=/home/operator \
    http_proxy="${http_proxy:-}" \
    https_proxy="${https_proxy:-}" \
    HTTP_PROXY="${HTTP_PROXY:-}" \
    HTTPS_PROXY="${HTTPS_PROXY:-}" \
    git clone \
    https://github.com/mahdi12z/ibm-mq-native-ha-ansible.git \
    "$PROJECT"
fi

runuser -u operator -- git -C "$PROJECT" status --short
runuser -u operator -- git -C "$PROJECT" log -1 --oneline
```

Use the reviewed release tag or commit approved for the deployment. The reference project release was `1.0.0-rc.2`; do not blindly reset a repository that contains local changes. If the release tag exists in the remote repository, fetch tags and check it out explicitly:

```bash
runuser -u operator -- env \
  HOME=/home/operator \
  http_proxy="${http_proxy:-}" \
  https_proxy="${https_proxy:-}" \
  HTTP_PROXY="${HTTP_PROXY:-}" \
  HTTPS_PROXY="${HTTPS_PROXY:-}" \
  git -C "$PROJECT" fetch --tags
runuser -u operator -- git -C "$PROJECT" tag --list '1.0.0-rc.2'
# Only if the approved tag is listed:
# runuser -u operator -- git -C "$PROJECT" checkout --detach 1.0.0-rc.2
```

Review local modifications before updating a previously cloned repository. Never use `git reset --hard` as a routine update command.

### 4.5 Create the Python virtual environment and install Ansible

The example environment used Python `3.12.3` and Ansible Core `2.21.7`. Create the virtual environment as `operator` and install the pinned Ansible Core version plus the Python YAML library required by the project's scripts:

```bash
VENV=/home/operator/.venvs/ibm-mq-ansible
PROJECT=/home/operator/ibm-mq-native-ha-ansible

runuser -u operator -- python3 -m venv "$VENV"
runuser -u operator -- env \
  HOME=/home/operator \
  http_proxy="${http_proxy:-}" \
  https_proxy="${https_proxy:-}" \
  HTTP_PROXY="${HTTP_PROXY:-}" \
  HTTPS_PROXY="${HTTPS_PROXY:-}" \
  "$VENV/bin/python" -m pip install --upgrade pip setuptools wheel

runuser -u operator -- env \
  HOME=/home/operator \
  http_proxy="${http_proxy:-}" \
  https_proxy="${https_proxy:-}" \
  HTTP_PROXY="${HTTP_PROXY:-}" \
  HTTPS_PROXY="${HTTPS_PROXY:-}" \
  "$VENV/bin/python" -m pip install \
    'ansible-core==2.21.7' \
    'PyYAML'
```

When the Controller has no direct Internet access but a prepared wheelhouse is available, install from it instead of contacting PyPI:

```bash
WHEELHOUSE=/home/operator/ibm-mq-wheelhouse

runuser -u operator -- "$VENV/bin/python" -m pip install \
  --no-index \
  --find-links "$WHEELHOUSE" \
  'ansible-core==2.21.7' \
  'PyYAML'
```

The wheelhouse must contain the requested wheels and their transitive dependencies for the Controller's Python version and architecture. Do not mix the online and offline installation commands without first checking which package source is intended.

### 4.6 Install the Ansible collections declared by the project

`requirements.yml` is the project's Ansible Galaxy dependency manifest. Install its declared collections into the `operator` account's Ansible collection directory:

```bash
VENV=/home/operator/.venvs/ibm-mq-ansible
PROJECT=/home/operator/ibm-mq-native-ha-ansible

runuser -u operator -- env \
  HOME=/home/operator \
  PATH="$VENV/bin:/usr/bin:/bin" \
  http_proxy="${http_proxy:-}" \
  https_proxy="${https_proxy:-}" \
  HTTP_PROXY="${HTTP_PROXY:-}" \
  HTTPS_PROXY="${HTTPS_PROXY:-}" \
  "$VENV/bin/ansible-galaxy" collection install \
  -r "$PROJECT/requirements.yml"
```

When using the reference proxy, export the proxy variables in the same shell before running `ansible-galaxy`. Verify Ansible and the installed collections:

```bash
runuser -u operator -- "$VENV/bin/ansible-playbook" --version
runuser -u operator -- "$VENV/bin/ansible-galaxy" collection list
```

Do not install Ansible with Ubuntu's `apt install ansible` on top of this virtual environment. The project runner is expected to use the pinned virtualenv executable through `PATH`.

### 4.7 Create an execution wrapper when operating from a root shell

The project must run as `operator`, because the repository, virtualenv, private configuration, Vault, and PKI state are owned by that account. If the current terminal is root, define this helper once in that shell:

```bash
VENV=/home/operator/.venvs/ibm-mq-ansible
PROJECT=/home/operator/ibm-mq-native-ha-ansible
PRIVATE=/home/operator/ibm-mq-private

if [ "$(id -un)" = operator ]; then
  as_operator() { "$@"; }
else
  as_operator() {
    runuser -u operator -- env \
      HOME=/home/operator \
      PATH="$VENV/bin:/usr/bin:/bin" \
      "$@"
  }
fi
```

Use `as_operator` for every subsequent project, Python, Git, and Ansible command. If you open a new terminal, define this helper again. When logged in directly as `operator`, activate the environment first:

```bash
source /home/operator/.venvs/ibm-mq-ansible/bin/activate
```

### 4.8 Configure SSH access to the four targets

The Controller uses SSH user `operator` in the example environment. Generate a key only if one does not already exist:

```bash
install -d -o operator -g operator -m 0700 /home/operator/.ssh
if [ ! -s /home/operator/.ssh/id_ed25519 ]; then
  runuser -u operator -- ssh-keygen \
    -t ed25519 \
    -f /home/operator/.ssh/id_ed25519 \
    -C 'controller-example'
fi
```

Set a passphrase when prompted and use an approved SSH agent workflow where needed. If the deployment environment requires an unencrypted automation key, treat that as a separately approved credential exception and restrict the key file to mode `0600`.

```bash
chmod 0700 /home/operator/.ssh
chmod 0600 /home/operator/.ssh/id_ed25519
chmod 0644 /home/operator/.ssh/id_ed25519.pub
```

Independently verify each target's SSH host-key fingerprint through a trusted channel before adding it to `known_hosts`. The following only collects candidate host keys; it does not authenticate their identity. Compare the fingerprints with a trusted source before appending them:

```bash
install -d -o operator -g operator -m 0700 /home/operator/.ssh
for host in 192.0.2.1 192.0.2.2 192.0.2.3 192.0.2.4; do
  runuser -u operator -- ssh-keyscan -H "$host" >> /home/operator/.ssh/known_hosts.candidate 2>/dev/null
done
runuser -u operator -- ssh-keygen -lf /home/operator/.ssh/known_hosts.candidate
```

After the fingerprints are independently verified, add the candidate entries:

```bash
cat /home/operator/.ssh/known_hosts.candidate >> /home/operator/.ssh/known_hosts
chown operator:operator /home/operator/.ssh/known_hosts
chmod 0600 /home/operator/.ssh/known_hosts
rm -f /home/operator/.ssh/known_hosts.candidate
```

Do not disable host-key checking. Then install the Controller's public key on the four targets (the command prompts for the target user's password if necessary):

```bash
for host in \
  192.0.2.1 \
  192.0.2.2 \
  192.0.2.3 \
  192.0.2.4
do
  runuser -u operator -- ssh-copy-id \
    -i /home/operator/.ssh/id_ed25519.pub \
    "operator@$host"
done
```

Confirm that `operator` can become root using the approved sudo policy on every target. Do not enable root SSH login for this deployment.

### 4.9 Configure name resolution on all five VMs

The current project does not configure `/etc/hosts`. On **each of the four target VMs and the Controller**, run the following as root. The addresses and names below are the reference lab values; replace them consistently in another environment. If DNS is used instead, configure equivalent records in the approved DNS service and skip the local hosts-file edits.

```bash
cat >>/etc/hosts <<'EOF'
192.0.2.4 mq.example.invalid mq
192.0.2.1 mq-backend.example.invalid
192.0.2.2 mq-backend.example.invalid
192.0.2.3 mq-backend.example.invalid
EOF
```

Avoid appending duplicate entries when re-running this on an existing VM. Verify on each relevant host:

```bash
getent ahostsv4 mq.example.invalid
getent ahostsv4 mq-backend.example.invalid
```

The frontend name must resolve to `192.0.2.4`. The backend name must resolve to all three MQ node addresses in the reference hosts-file configuration. NGINX connects to the individual MQ inventory addresses and validates the common TLS SNI/SAN name.

### 4.10 Create the private environment for a new deployment

Keep all environment-specific inputs outside Git. For a new environment, create a new directory and copy the current tested configuration as a starting point. Do **not** copy the old state directory or old Vault:

```bash
set -euo pipefail

PRIVATE=/home/operator/ibm-mq-private
ENV_DIR=/home/operator/ibm-mq-private/environments/example-environment

if [ -e "$ENV_DIR" ]; then
  echo "STOP: environment directory already exists: $ENV_DIR" >&2
  exit 1
fi

install -d -o operator -g operator -m 0700 \
  "$ENV_DIR" \
  "$ENV_DIR/security" \
  "$ENV_DIR/state"

cp -a "$PRIVATE/inventory" "$ENV_DIR/inventory"
install -o operator -g operator -m 0600 "$PRIVATE/deployment.yml" "$ENV_DIR/deployment.yml"
install -o operator -g operator -m 0600 \
  "$PRIVATE/security/security-inputs.yml" \
  "$ENV_DIR/security/security-inputs.yml"

chown -R operator:operator "$ENV_DIR"
chmod 0700 "$ENV_DIR" "$ENV_DIR/security" "$ENV_DIR/state"
chmod 0600 "$ENV_DIR/deployment.yml" "$ENV_DIR/security/security-inputs.yml"
```

Set the new state and security-input paths in the copied deployment configuration. This example creates a unique timestamped state path and does not create that leaf directory:

```bash
STATE_DIR="$ENV_DIR/state/clean-run-$(date -u +%Y%m%dT%H%M%SZ)"

sed -i \
  -e "s#^release_state_dir:.*#release_state_dir: $STATE_DIR#" \
  -e "s#^release_security_inputs:.*#release_security_inputs: $ENV_DIR/security/security-inputs.yml#" \
  -e "s#^release_vault_file:.*#release_vault_file: $ENV_DIR/security/mqweb.vault.yml#" \
  "$ENV_DIR/deployment.yml"

export INV="$ENV_DIR/inventory"
export CFG="$ENV_DIR/deployment.yml"
```

Edit the copied configuration files with the actual deployment values:

```bash
runuser -u operator -- vi "$INV/hosts.yml"
runuser -u operator -- vi "$INV/group_vars/all/site.yml"
runuser -u operator -- vi "$CFG"
runuser -u operator -- vi "$ENV_DIR/security/security-inputs.yml"
```

Use the variable tables in Section 3. The four inventory aliases must match the targets' OS hostnames. Update `ansible_host`, `replication_address`, `nginx_public_fqdn`, `mqweb_backend_tls_name`, MQ ports, queue-manager values, MQ version, media paths, digests, dependency-bundle paths, and security identities for the actual environment. Keep all required TLS and storage policy flags enabled. The three queue-manager log-sizing values must be copied from an approved tested configuration or explicitly sized and reviewed; they are not safe to guess. Do not leave placeholders in YAML.

For the exact example environment, use the IPs and domains in Section 1. The reference `site.yml` also contained `QM01`, replication port `9501`, listener port `14101`, Web port `9443`, frontend HTTPS port `443`, MQ version `10.0.0.5`, `independent_local` storage, and `direct_ccdt` routing.

### 4.11 Prepare and verify IBM MQ media and offline dependency bundles

The Controller holds the IBM MQ archive and the two Ubuntu 24.04 amd64 dependency bundles. The reference paths were:

```bash
MQ_ARCHIVE=/home/operator/ibm-mq-private/media/10.0.0.5-IBM-MQ-Advanced-for-Developers-UbuntuLinuxX64.tar.gz
MQ_DEBS=/home/operator/ibm-mq-private/media/mq-ubuntu-debs
NGINX_DEBS=/home/operator/ibm-mq-private/media/nginx-ubuntu-debs
UNPACK_DIR=/home/operator/ibm-mq-private/media/unpacked-10.0.0.5
```

Verify the reference archive digest and bundle manifests:

```bash
printf '%s  %s\n' \
  'REPLACE_WITH_APPROVED_SHA256' \
  "$MQ_ARCHIVE" | sha256sum --check

(
  cd "$MQ_DEBS"
  sha256sum --check SHA256SUMS
)
(
  cd "$NGINX_DEBS"
  sha256sum --check SHA256SUMS
)
```

If the archive needs to be unpacked for inspection, use:

```bash
install -d -o operator -g operator -m 0700 "$UNPACK_DIR"
tar -xzf "$MQ_ARCHIVE" -C "$UNPACK_DIR"
find "$UNPACK_DIR" -type f -name '*.deb' -printf '%p\n' | sort
```

The reference MQ bundle contained seven `.deb` files and the NGINX bundle contained twelve `.deb` files; the manifests verified successfully. File counts may differ when the selected package set changes, so verify the manifest and package versions rather than relying only on counts.

The dependency bundles must be built for the same Ubuntu release and architecture as the targets. The project contains `bin/collect-ubuntu-debs` and documents the controlled collection procedure in `docs/AIRGAP.md`. Use that project procedure when rebuilding the bundles; do not substitute a generic package list or collect packages from a different Ubuntu release. Check the collector interface and the full project procedure before a new collection; do not guess its positional arguments:

```bash
sed -n '1,300p' "$PROJECT/docs/AIRGAP.md"
sed -n '1,280p' "$PROJECT/bin/collect-ubuntu-debs"
```

The deployment installs the approved local dependency archives through `tasks/offline-debs.yml`; MQ and NGINX target dependencies are therefore installed by the Ansible deployment rather than by manually running `apt install` on each target. In other words, the `deploy` command is the target-side dependency installation command. Do not separately install MQ/NGINX dependencies on the four target VMs unless following a documented recovery procedure.

Review the complete air-gap procedure before collecting packages:

```bash
sed -n '1,300p' "$PROJECT/docs/AIRGAP.md"
```

### 4.12 Test SSH and Ansible connectivity

After creating the private inventory, test SSH and privilege escalation. Use the `as_operator` helper defined in Section 4.7:

```bash
as_operator ansible \
  -i "$INV/hosts.yml" \
  all \
  -m ping \
  --ask-pass \
  --ask-become-pass \
  -b
```

When SSH keys are installed and working, omit `--ask-pass` but retain `--ask-become-pass` if sudo requires a password. All four hosts must return `pong` and become successfully. Resolve SSH, hostname, sudo, host-key, or network issues before running `bin/run deploy`.

### 4.13 Validate the Controller installation

```bash
as_operator "$PROJECT/bin/run" validate "$INV"
```

`validate` performs local source, manifest, unit-test, and Ansible syntax checks without contacting targets. `controller-check` is a separate recovery/restore check, not a required first-install step. Use it only when restoring a saved Controller state and PKI material:

```bash
as_operator "$PROJECT/bin/run" controller-check "$INV" "$CFG"
```

For a brand-new environment, `bin/prepare.py check` is run automatically by the normal `deploy` command after the security plan and Vault have been created.

## 5. Generate and validate the security plan and Vault

For a new environment, create a new security plan and a new Vault. Do not reuse credentials or CA private keys from a previous independent installation. Use the new environment's paths from Section 4.10 and run Python as `operator` through `as_operator` when operating from a root shell.

```bash
as_operator python "$PROJECT/bin/check_contract.py" "$INV"
as_operator python "$PROJECT/bin/security_plan.py" "$INV" "$ENV_DIR/security/security-inputs.yml"
as_operator python "$PROJECT/bin/init-vault.py" \
  "$INV" \
  "$ENV_DIR/security/security-inputs.yml" \
  "$ENV_DIR/security/mqweb.vault.yml"
```

Check file permissions and verify that the Vault can be decrypted without displaying its content:

```bash
as_operator stat -c '%a %U %n' "$ENV_DIR/security/mqweb.vault.yml"
as_operator ansible-vault view --ask-vault-pass "$ENV_DIR/security/mqweb.vault.yml" >/dev/null
```

Use a new, strong Vault passphrase stored in an approved password manager. `init-vault.py` refuses to overwrite an existing Vault. Keep the Vault file restricted and outside Git.

---

## 6. Target prerequisites and pre-deployment checks

Before deployment, verify all of the following:

1. All four targets are fresh Ubuntu 24.04 amd64 VMs.
2. The three MQ nodes have independent local storage and separate failure domains.
3. No previous MQ packages, queue-manager data, `/var/mqm` state, conflicting listeners, or NGINX configuration remains on the targets.
4. Each target's actual OS hostname matches its inventory alias.
5. Independently verify SSH host fingerprints and populate `known_hosts`. Do not disable SSH host-key checking.
6. The SSH account has the required sudo permissions. If password-based SSH is used, install `sshpass` on the Controller only.
7. Check required network paths using `docs/ARCHITECTURE.md`. The playbooks do not modify firewall rules.
8. Check name resolution for both FQDNs on the systems that need them.
9. Size storage and IOPS for the expected workload. The project's initial clean-install preflight requires at least 15 GiB on each checked filesystem; this is not a workload-sizing recommendation.

Check name resolution:

```bash
getent ahostsv4 mq.example.invalid
getent ahostsv4 mq-backend.example.invalid
```

The backend TLS name may be shared across the MQ nodes. NGINX targets the individual inventory addresses while validating the common backend TLS SNI/SAN.

---

## 7. Validate, audit, and deploy

Run these commands on the Controller, from the repository root, as `operator` with the virtual environment active.

### 7.1 Local validation

```bash
as_operator "$PROJECT/bin/run" validate "$INV"
```

This checks the repository manifest, scans source, runs local tests, and performs Ansible syntax checks. It does not contact target hosts.

### 7.2 Target audit

```bash
as_operator "$PROJECT/bin/run" audit "$INV" --ask-pass --ask-become-pass
```

The audit is intended to inspect the current target state without making configuration changes. Review every host's output. A zero exit code alone is not proof that every host is clean. For a clean deployment, confirm the clean-state result for all four targets.

### 7.3 Deploy

```bash
as_operator "$PROJECT/bin/run" deploy "$INV" "$CFG" --ask-pass --ask-become-pass
```

The runner performs the following internally:

- Runs `bin/prepare.py check` against the Inventory and deployment configuration.
- Invokes the main `site.yml` playbook.
- Requests the Vault passphrase through `--ask-vault-pass`.
- Requests SSH and become passwords through the supplied flags.

Enter each prompt interactively. Do not put passwords in command-line arguments, shell history, or logs.

### Deployment sequence

The current project flow includes the clean-target gate, offline dependency installation, IBM MQ installation, stopped queue-manager creation, CSR generation and lab CA signing, certificate import, TLS and Native HA configuration, service startup, quorum and synchronization checks, MQSC/OAM configuration, application listener setup, CCDT generation and validation, MQ Web configuration and registration, and finally NGINX installation and backend/frontend checks.

If a stage fails, do not blindly rerun a clean deployment. Preserve the private state and failure evidence, identify the exact checkpoint, and use only the matching recovery path described below and in the project documentation.

---

## 8. Verify and run acceptance checks

After a successful deployment:

```bash
as_operator "$PROJECT/bin/run" verify "$INV" --ask-pass --ask-become-pass
as_operator "$PROJECT/bin/run" web "$INV" "$CFG" --ask-pass --ask-become-pass
as_operator "$PROJECT/bin/run" security "$INV" "$CFG" --ask-pass --ask-become-pass
```

| Command | Purpose |
|---|---|
| `verify` | Checks Native HA roles, quorum, synchronization, services, remote definitions, and NGINX |
| `web` | Checks backend TLS, frontend DNS/HTTPS, invalid Host/SNI/IP behavior, and the Web probe |
| `security` | Checks MQSC/OAM prerequisites; actual client probes are separate |

The reference successful deployment reported one Active member and two Replicas, quorum `3/3`, all members `INSYNC(yes)`, and `BACKLOG(0)`. Verify these values from the current run rather than assuming a previous run's output still applies.

### Web Console

Reference URL:

```text
https://mq.example.invalid/ibmmq/console/
```

Retrieve the account credentials through the approved private Vault process. The reference roles were `mqadmin` / `MQWebAdmin`, `mqreadonly` / `MQWebAdminRO`, and `mqwebuser` / `MQWebUser`.

### MQ Client mTLS test

The reference client route is direct through the CCDT to the three MQ listeners on port `14101`. MQ client traffic does not pass through NGINX.

The reference client material was held under `/home/operator/mqapp01-client`. A client test uses:

```bash
source /opt/mqm/bin/setmqenv -s
export MQCCDTURL=file:///home/operator/mqapp01-client/ccdt.json
export MQSSLKEYR=/home/operator/mqapp01-client/keystore
export MQCERTLABL=mqapp01

/opt/mqm/samp/bin/amqsputc LAB.TEST QM01
/opt/mqm/samp/bin/amqsgetc LAB.TEST QM01
```

Enter a test message at the PUT prompt, then retrieve it with GET. The client's CMS keystore must trust the MQ server CA and contain the required client certificate chain. Never disable server certificate verification or expose the client private key.

---

## 9. Resume and recovery: only at the matching checkpoint

Recovery commands are not substitutes for a clean deployment and must only be used when the target state matches the checkpoint expected by the project.

| Command | General checkpoint |
|---|---|
| `resume-tls` | MQ instances have been created and are stopped, MQ CMS requests have been fetched, the first Web JKS task failed before writing files, and NGINX is untouched |
| `resume-web` | CSRs are signed and server certificate imports are complete, but MQ Web service configuration stopped at the documented checkpoint |
| `resume-oam` | All three Native HA members are running and synchronized, but the OAM/service stage stopped at its documented checkpoint |
| `resume-nginx` | MQ-side deployment and remote-console registration are complete, and NGINX has not yet been installed |

Command forms:

```bash
as_operator "$PROJECT/bin/run" resume-tls "$INV" "$CFG" --ask-pass --ask-become-pass
as_operator "$PROJECT/bin/run" resume-web "$INV" "$CFG" --ask-pass --ask-become-pass
as_operator "$PROJECT/bin/run" resume-oam "$INV" "$CFG" --ask-pass --ask-become-pass
as_operator "$PROJECT/bin/run" resume-nginx "$INV" "$CFG" --ask-pass --ask-become-pass
```

Use only the command matching the actual checkpoint. Preserve the original state and Vault for that deployment. Full checkpoint conditions are documented in `docs/INSTALLATION.md` and `docs/TROUBLESHOOTING.md`.

---

## 10. Previous Ansible deployment error and Git fix

### Root cause

During the earlier deployment, `site.yml` ran `audit.yml` before the new `state/plan.json` file had been created. A CMS validation task in `audit.yml` attempted to read `plan.json` using `lookup('ansible.builtin.file', ...)` inside its `loop` expression.

The task's `when: release_resume_tls` condition did not prevent the problem. Ansible evaluates the loop expression before applying the task-level `when`, so the file lookup was attempted during a fresh deployment even though the task should have been skipped.

### Exact file and location

```text
Repository: /home/operator/ibm-mq-native-ha-ansible
File:       audit.yml
Location:   repository root, CMS validation task (line number may shift)
```

The fix makes the loop expression itself conditional. It evaluates to an empty list during a fresh deployment and reads `plan.json` only when `release_resume_tls` is enabled. The task-level `when` remains in place:

```yaml
loop: "{{ (((lookup('ansible.builtin.file', release_state_dir + '/plan.json') | from_json).endpoints | dict2items | selectattr('value.host','equalto',inventory_hostname) | selectattr('value.repository','equalto','CMS/KDB') | list) if (release_resume_tls | default(false) | bool) else []) }}"
```

And retain:

```yaml
when: release_resume_tls | default(false) | bool
```

This is the correction that allowed the fresh deployment audit to pass. The file is `audit.yml` in the repository root, not a file under `tasks/`.

### Update the checksum manifest and commit

`bin/run validate` checks `SHA256SUMS` before running the local test and syntax suite. If a manifest-tracked file changes, its SHA-256 entry must be updated too.

Inspect the change:

```bash
as_operator git -C "$PROJECT" status --short
as_operator git -C "$PROJECT" diff -- audit.yml SHA256SUMS
as_operator git -C "$PROJECT" diff --check
```

After applying the loop fix, calculate the new digest:

```bash
sha256sum audit.yml
```

Update only the `audit.yml` entry in `SHA256SUMS`, then run the following updater. It refuses to add a new manifest entry if `audit.yml` is not already tracked there:

```bash
python3 - <<'PY'
from pathlib import Path
import hashlib

manifest = Path('SHA256SUMS')
target = Path('audit.yml')
lines = manifest.read_text().splitlines()
new_hash = hashlib.sha256(target.read_bytes()).hexdigest()
found = False
updated = []
for line in lines:
    parts = line.split(maxsplit=1)
    if len(parts) == 2 and parts[1].lstrip('*') == str(target):
        updated.append(f'{new_hash}  {target}')
        found = True
    else:
        updated.append(line)
if not found:
    raise SystemExit('STOP: audit.yml is not listed in SHA256SUMS')
manifest.write_text('\n'.join(updated) + '\n')
print('Updated SHA256SUMS entry for audit.yml')
PY

sha256sum --check SHA256SUMS
as_operator "$PROJECT/bin/run" validate "$INV"
```

Once validation passes, stage and commit the source file and its manifest entry:

```bash
as_operator git -C "$PROJECT" add audit.yml SHA256SUMS
as_operator git -C "$PROJECT" commit -m "Fix audit TLS resume loop on clean deployment"
```

Do not stage private environment files, Vault, generated PKI state, or credentials.

### Commit the expanded English installation runbook

Place the delivered English runbook into the repository as `docs/INSTALLATION.md` using your normal file-transfer or download workflow. The following commands assume that replacement is complete and you are at the repository root. If operating from a root shell, use `as_operator` for Git operations so the repository remains owned and managed by `operator`.

If the checksum manifest already tracks `docs/INSTALLATION.md`, update that entry after copying the document. The following command updates only that existing entry and leaves the rest of the manifest untouched:

```bash
python3 - <<'PY'
from pathlib import Path
import hashlib

manifest = Path('SHA256SUMS')
target = Path('docs/INSTALLATION.md')
lines = manifest.read_text().splitlines()
new_hash = hashlib.sha256(target.read_bytes()).hexdigest()
found = False
updated = []
for line in lines:
    parts = line.split(maxsplit=1)
    if len(parts) == 2 and parts[1].lstrip('*') == str(target):
        updated.append(f'{new_hash}  {target}')
        found = True
    else:
        updated.append(line)
if found:
    manifest.write_text('\n'.join(updated) + '\n')
    print('Updated SHA256SUMS entry for docs/INSTALLATION.md')
else:
    print('docs/INSTALLATION.md is not listed in SHA256SUMS; no manifest change needed')
PY

sha256sum --check SHA256SUMS
as_operator "$PROJECT/bin/run" validate "$INV"
as_operator git -C "$PROJECT" diff --check
as_operator git -C "$PROJECT" status --short
```

Commit the runbook together with the changed manifest, if applicable:

```bash
as_operator git -C "$PROJECT" add docs/INSTALLATION.md SHA256SUMS
as_operator git -C "$PROJECT" commit -m "Expand English clean deployment runbook"
```

Do not stage private environment files, Vault, generated PKI state, or credentials.

---

## 11. Make the Web Console OAM fix persistent in Ansible

### What was observed

After deployment, the Web Console failed to retrieve the default definition for `SYSTEM.DEFAULT.TOPIC`. The MQ error log identified the internal bridge identity `mqrweb2` and a denied `dsp` permission. The following manual grants were applied to `QM01` and successfully verified:

```bash
/opt/mqm/bin/setmqaut -m QM01 -t topic \
  -n SYSTEM.DEFAULT.TOPIC -g mqrweb2 +dsp

/opt/mqm/bin/setmqaut -m QM01 -t topic \
  -n SYSTEM.BROKER.ADMIN.STREAM -g mqrweb2 +dsp
```

`dspmqaut` showed `dsp` for both topic objects, and the Web Console worked afterward.

### Ansible source file

```text
/home/operator/ibm-mq-native-ha-ansible/tasks/remote-oam.yml
```

The existing `remote_oam_grants` list in this task file did not include display grants for `SYSTEM.DEFAULT.TOPIC` and `SYSTEM.BROKER.ADMIN.STREAM`. These grants need to be represented in Ansible so a future clean deployment does not require the same manual repair.

The two required topic grant entries are:

```yaml
      - ['-t','topic','-n','SYSTEM.DEFAULT.TOPIC','+dsp']
      - ['-t','topic','-n','SYSTEM.BROKER.ADMIN.STREAM','+dsp']
```

**Important principal-versus-group detail:** The successful manual commands used `-g mqrweb2`. MQSC showed the resulting authority record as `ENTTYPE(GROUP)` and `ENTITY(mqrweb2)`. Linux also showed a dedicated primary group named `mqrweb2` (GID `987`). The current Ansible bridge task uses `-p` for its bridge identities. Do not assume `-p` and `-g` are interchangeable. Before committing the OAM change, make the Ansible grant mechanism match the intended record type. If the desired behavior is the same group record that was manually tested, apply the new topic grants with `-g` against the corresponding dedicated bridge groups, and verify with both `DISPLAY AUTHREC` and `dspmqaut`. Add the grants for all three bridge identities consistently.

The `ALTUSR` and `SETALL` authorities observed at Queue Manager scope for the bridge identities should be reviewed separately. This runbook does not recommend removing them automatically; doing so could break remote-console operations and requires a separate least-privilege review and acceptance test. Do not confuse Web Console login roles with the internal `mqrweb*` bridge identities.

After changing `tasks/remote-oam.yml`, update its manifest entry using the same safe pattern:

```bash
python3 - <<'PY'
from pathlib import Path
import hashlib

manifest = Path('SHA256SUMS')
target = Path('tasks/remote-oam.yml')
lines = manifest.read_text().splitlines()
new_hash = hashlib.sha256(target.read_bytes()).hexdigest()
found = False
updated = []
for line in lines:
    parts = line.split(maxsplit=1)
    if len(parts) == 2 and parts[1].lstrip('*') == str(target):
        updated.append(f'{new_hash}  {target}')
        found = True
    else:
        updated.append(line)
if not found:
    raise SystemExit('STOP: tasks/remote-oam.yml is not listed in SHA256SUMS')
manifest.write_text('\n'.join(updated) + '\n')
print('Updated SHA256SUMS entry for tasks/remote-oam.yml')
PY

sha256sum --check SHA256SUMS
as_operator "$PROJECT/bin/run" validate "$INV"
```

Only commit the OAM change after verifying the resulting authority records and confirming that the Web Console still works with the intended login roles.

---

## 12. Operational references

Use the repository's existing documents as the detailed source of truth for the corresponding topic:

- `docs/AIRGAP.md` — media preparation and offline Ubuntu dependency bundles.
- `docs/ARCHITECTURE.md` — network paths and system architecture.
- `docs/INVENTORY.md` — inventory contract and site-variable requirements.
- `docs/PKI.md` — CA, certificate, and key lifecycle.
- `docs/SECURITY.md` and `SECURITY.md` — security inputs and authorization policy.
- `docs/CLIENT-CONNECTION.md` — MQ client CCDT and mTLS connection details.
- `docs/WEB-CONSOLE.md` — Web Console setup and checks.
- `docs/FAILOVER.md` — controlled Native HA and Web failover tests.
- `docs/VALIDATION.md` — validation and release gates.
- `docs/TROUBLESHOOTING.md` — troubleshooting and recovery guidance.

The runbook is a repeatable operational guide for the tested RC lab. It does not replace project release validation, review of IBM license terms, security approval, or production architecture qualification.
