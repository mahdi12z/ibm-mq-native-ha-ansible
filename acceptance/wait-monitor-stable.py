#!/usr/bin/env python3
"""Read-only bounded wait for stable IBM MQ monitor units after recovery."""
import argparse
import json
import re
import subprocess
import sys
import time


def wait(names, timeout, interval, samples, run=subprocess.run,
         clock=time.monotonic, sleep=time.sleep):
    deadline = clock() + timeout
    consecutive = 0
    states = {}
    while clock() < deadline:
        for name in names:
            remaining = deadline - clock()
            if remaining <= 0:
                return False, states
            try:
                result = run(["systemctl", "is-active", "mqmonitor@" + name + ".service"],
                             capture_output=True, text=True, timeout=min(10, remaining))
                states[name] = result.stdout.strip() or "unknown"
                if result.returncode != 0:
                    states[name] = "rc=" + str(result.returncode) + ":" + states[name]
            except (OSError, subprocess.TimeoutExpired):
                states[name] = "unavailable"
        consecutive = consecutive + 1 if all(states.get(n) == "active" for n in names) else 0
        if consecutive >= samples:
            return True, states
        sleep(max(0, min(interval, deadline - clock())))
    return False, states


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--qms", required=True)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--interval", type=int, default=3)
    parser.add_argument("--samples", type=int, default=3)
    args = parser.parse_args()
    try:
        names = json.loads(args.qms)
    except ValueError:
        parser.error("invalid QM JSON")
    if (not isinstance(names, list) or not names or
        any(not isinstance(n, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", n)
            for n in names) or len(set(names)) != len(names)):
        parser.error("expected unique valid QM names")
    if not (1 <= args.timeout <= 3600 and 1 <= args.interval <= 60 and 1 <= args.samples <= 20):
        parser.error("invalid wait bounds")
    ok, states = wait(names, args.timeout, args.interval, args.samples)
    print(json.dumps({"stable": ok, "states": states}, sort_keys=True))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
