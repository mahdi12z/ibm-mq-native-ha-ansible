# Source from mutation wrappers; leave FD 8 open for the entire operation.
# Scope: same controller host and UID, same three configured MQ management IPs.
# This is NOT a distributed lock; require one authorized controller/change window.
mq_operation_lock() {
    local lock helper python
    helper="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/operation_lock.py"
    python="$(cd -- "$(dirname -- "$helper")/.." && pwd)/.venv/bin/python"
    [[ -x "$python" ]] || {
        echo "STOP: Project virtualenv Python is missing" >&2
        return 2
    }
    lock="$("$python" "$helper" "${1:?inventory directory}")" || return 2
    # Called by a nested wrapper? Verify FD equality and acquire/check the
    # actual lock on that open-file description, never trust an environment flag.
    if [[ -e /proc/$$/fd/8 && /proc/$$/fd/8 -ef "$lock" ]]; then
        flock -n 8 || { echo 'STOP: cluster operation busy' >&2; return 2; }
        return 0
    fi
    exec 8>>"$lock" || return 2
    flock -n 8 || { echo 'STOP: another operation is using this MQ cluster' >&2; return 2; }
}
