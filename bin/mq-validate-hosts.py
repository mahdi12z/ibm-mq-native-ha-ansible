#!/usr/bin/env python3
"""Validate proposed mappings against unmanaged hosts entries."""
import ipaddress
import json
import re
import sys

BEGIN = "# BEGIN ANSIBLE IBM MQ NATIVE HA"
END = "# END ANSIBLE IBM MQ NATIVE HA"
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")


def validate(data):
    mappings = {}
    for entry in data["entries"]:
        address = str(ipaddress.IPv4Address(entry["address"]))
        name = entry["name"].lower()
        if len(name) > 253 or not all(LABEL.fullmatch(p) for p in name.split(".")):
            raise ValueError("Invalid hostname")
        if name in mappings and mappings[name] != address:
            raise ValueError("Conflicting requested address for " + name)
        mappings[name] = address
    if not mappings:
        raise ValueError("No requested mappings")
    inside = False
    seen = False
    for line in data["existing"].splitlines():
        if line.strip() == BEGIN:
            if inside or seen:
                raise ValueError("Duplicate managed block")
            inside = True
            seen = True
        elif line.strip() == END:
            if not inside:
                raise ValueError("Unmatched managed block")
            inside = False
        elif not inside:
            fields = line.split("#", 1)[0].split()
            if len(fields) >= 2:
                for name in fields[1:]:
                    if name.lower() in mappings and fields[0] != mappings[name.lower()]:
                        raise ValueError("Unmanaged hosts conflict for " + name)
    if inside:
        raise ValueError("Unterminated managed block")
    return mappings


if __name__ == "__main__":
    try:
        print(json.dumps(validate(json.load(sys.stdin)), sort_keys=True))
    except (ValueError, KeyError, TypeError) as exc:
        sys.exit("STOP: " + str(exc))
