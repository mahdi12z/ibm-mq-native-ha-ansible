#!/usr/bin/env python3
"""Classify audited existing QMs without changing MQ or authorizing deployment."""
import argparse
import json
from pathlib import Path


def classify(report, names):
    if report.get('read_only') is not True or report.get('registries_complete') is not True:
        raise ValueError('Complete read-only audit required')
    qms = report.get('queue_managers', {})
    if not names or len(names) != len(set(names)) or any(n not in qms for n in names):
        raise ValueError('Select unique audited queue managers')
    result = {}
    for name in names:
        q = qms[name]
        app = q.get('application_policy') or {}
        valid = {'os_password_rule_observed', 'client_certificate_required_observed'}
        if q.get('ha') != 'healthy' or not app or not all(v in valid for v in app.values()):
            action = 'review_ha_or_application'
        else:
            web = q.get('web_registration') or {}
            channels = q.get('web_channels') or {}
            if len(web) != 3 or not channels:
                action = 'review_web_evidence'
            elif all(v == 'missing' for v in web.values()) and all(v == 'missing' for v in channels.values()):
                action = 'review_web_only_enrollment'
            elif q.get('next_review') == 'verify_live_web_and_application':
                action = 'verify_existing_web'
            else:
                action = 'review_partial_web'
        result[name] = {'application': 'preserve', 'web_review': action,
                        'monitoring': q.get('monitoring') or {}, 'deployment_authorized': False}
    return {'read_only': True, 'queue_managers': result}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report', type=Path, required=True)
    p.add_argument('--qm', action='append', required=True)
    args = p.parse_args()
    try:
        print(json.dumps(classify(json.loads(args.report.read_text()), args.qm), indent=2))
    except (OSError, ValueError, TypeError, AttributeError):
        p.exit(2, 'STOP: invalid or incomplete audit report or selection\n')


if __name__ == '__main__':
    main()
