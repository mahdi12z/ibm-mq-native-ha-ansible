#!/usr/bin/env python3
"""Read-only review plan for observed Native HA queue managers."""
import argparse
import json
from pathlib import Path


def plan(report, policies):
    if report.get("read_only") is not True or not report.get("registries_complete"):
        raise ValueError("Incomplete audit; repeat discovery")
    qms = report["queue_managers"]
    if not isinstance(policies, dict) or set(policies) - set(qms):
        raise ValueError("Policies must refer to observed QMs")
    result = {}
    for name, qm in sorted(qms.items()):
        policy = policies.get(name, {})
        if not isinstance(policy, dict) or set(policy) - {"application_auth", "web"}:
            raise ValueError("Invalid policy")
        auth = policy.get("application_auth", "preserve")
        web = policy.get("web", "preserve")
        if auth not in ("preserve", "os_password", "mtls") or web not in ("preserve", "enroll_mtls"):
            raise ValueError("Invalid authentication or Web policy")
        blockers = []
        if qm.get("ha") != "healthy" or len(qm.get("active_nodes", [])) != 1:
            blockers.append("review_native_ha")
        states = list(qm.get("web_registration", {}).values())
        if not states or any(s not in ("present", "missing") for s in states):
            blockers.append("review_web_metadata")
        elif len(set(states)) > 1:
            blockers.append("review_partial_web_registration")
        obs = qm.get("active_observation") or {}
        if obs.get("channels") is None or obs.get("rules") is None or not obs.get("auth"):
            blockers.append("review_mq_security_readback")
        actions = ["preserve_existing_application_configuration"] if auth == "preserve" else ["review_application_policy_change"]
        if web == "enroll_mtls":
            actions.append("verify_existing_web_ca_and_identity" if states and all(s == "present" for s in states)
                           else "prepare_web_enrollment_review")
        else:
            actions.append("preserve_web_configuration")
        result[name] = {"application_auth": auth, "web": web, "blockers": blockers,
                        "review_actions": actions, "deployment_authorized": False}
    return {"read_only": True, "queue_managers": result}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--policies", type=Path, required=True, help="JSON policy mapping")
    args = p.parse_args()
    try:
        print(json.dumps(plan(json.loads(args.report.read_text()),
                              json.loads(args.policies.read_text())), indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        p.exit(1, f"STOP: {exc}\n")


if __name__ == "__main__":
    main()
