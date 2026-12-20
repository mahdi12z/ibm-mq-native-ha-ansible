#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
python3 -m unittest discover -s tests -p 'test_monitoring*.py' -v
python3 -m unittest discover -s tests -p test_discovery.py -v
python3 -m py_compile monitoring/*.py
bash -n monitoring/build-native.sh
python3 bin/scan-source.py
ansible-playbook -i inventories/example monitoring.yml --syntax-check
ansible-playbook -i inventories/example monitoring-node.yml --syntax-check
ansible-playbook -i inventories/example monitoring/verify.yml --syntax-check
