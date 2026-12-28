# Existing QM Web CCDT generation

The offline builder generates a candidate CCDT from an explicitly approved
QM name, dedicated Web channel, listener port and three node endpoints.
It does not install the CCDT, configure TLS, register Web or modify MQ.
Use the approved local IBM CCDT schema and the project Python environment
with jsonschema installed. External schema references are rejected.

Example input (replace all values with approved inventory values)

~~~json
{"queue_manager":"EXAMPLE","channel":"EXAMPLE.WEB","port":14123,
 "nodes":{"node1":"node1.example","node2":"node2.example","node3":"node3.example"}}
~~~

~~~bash
umask 077
export CCDT_DIR="$(mktemp -d "$HOME/mq-ccdt-XXXXXXXX")"
read -r -p "Approved input JSON path: " CCDT_INPUT
read -r -p "Local approved CCDT schema path: " CCDT_SCHEMA
python bin/build-existing-web-ccdt.py --config "$CCDT_INPUT" \
  --schema "$CCDT_SCHEMA" --output "$CCDT_DIR/ccdt.json"
python -m unittest discover -s tests -p 'test_build_existing_web_ccdt.py' -v
~~~

Schema validation alone does not verify listener ownership, certificates,
network reachability, authorization or failover. Do not deploy this candidate
until those checks and the existing-QM enrollment workflow are complete.
