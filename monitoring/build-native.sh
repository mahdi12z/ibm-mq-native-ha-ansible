#!/usr/bin/env bash
# Run as unprivileged user on online Noble amd64 with MQ SDK and approved Go already installed.
set -Eeuo pipefail
umask 077
: "${1:?Usage: bash monitoring/build-native.sh /absolute/output-directory /opt/mqm 10.0.0.5}"
out="$1"
mq="${2:?MQ installation path}"
version="${3:?Exact MQ version}"
[[ "$out" == /* && "$mq" == /* && ! -e "$out" ]]
[[ "$(uname -m)" == x86_64 ]]
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 ]]
command -v go gcc git python3
test -r "$mq/inc/cmqc.h"
test -r "$mq/lib64/libmqm_r.so"
actual_version="$("$mq/bin/dspmqver" -b -f 2)"
if [[ "$actual_version" != "$version" ]]; then
    printf 'MQ version mismatch: expected %s, got %s\n' "$version" "$actual_version" >&2
    exit 1
fi
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
git clone --branch v6.0.0 --depth 1 https://github.com/ibm-messaging/mq-metric-samples.git "$work/src"
cd "$work/src"
commit="$(git rev-parse HEAD)"
[[ "$(git describe --tags --exact-match)" == v6.0.0 ]]
export CGO_ENABLED=1 GOTOOLCHAIN=local
export MQ_INSTALLATION_PATH="$mq"
export CGO_CFLAGS="-I$mq/inc"
export CGO_LDFLAGS="-L$mq/lib64 -Wl,-rpath,$mq/lib64"
export CGO_LDFLAGS_ALLOW='-Wl,-rpath.*'
if [[ ! -d vendor ]]; then
    go mod download
    go mod verify
    go mod vendor
fi
go build -mod=vendor -trimpath -o "$work/mq_prometheus" ./cmd/mq_prometheus/
ldd "$work/mq_prometheus" | tee "$work/ldd.txt"
! grep -q 'not found' "$work/ldd.txt"
mkdir -m 0700 "$out"
install -m 0755 "$work/mq_prometheus" "$out/mq_prometheus"
python3 - "$out/build.json" "$version" "$commit" "$(go version)" <<'PY'
import json,sys
from pathlib import Path
p, version, commit, go = sys.argv[1:]
Path(p).write_text(json.dumps(dict(mq_version=version,source_commit=commit,go_version=go,
    exporter_tag="v6.0.0",architecture="x86_64"),indent=2)+"\n")
PY
cd "$out"
sha256sum mq_prometheus build.json > SHA256SUMS
sha256sum -c SHA256SUMS
