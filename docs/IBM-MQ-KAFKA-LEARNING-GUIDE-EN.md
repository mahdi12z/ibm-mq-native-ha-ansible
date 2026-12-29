# IBM MQ and Kafka learning guide

A beginner-friendly guide to the concepts discussed in the IBM MQ Native HA
lessons. Examples use fictional queue managers and addresses unless explicitly
identified as project context. Consult the inventory for real values.

## 1. What IBM MQ does

![MQ architecture diagram 1](mq-lesson-images/diagram-01.svg)

A producer puts a message on a queue. A consumer gets it when ready.
The queue manager owns queues, stores messages and controls access.
Persistent, committed messages can survive supported failures according to
MQ recovery guarantees. A queue is a place for messages; a channel is a
communication link. One queue manager can own many queues.

## 2. A channel is a connection

![MQ architecture diagram 2](mq-lesson-images/diagram-02.svg)

A remote MQ client connects through a server-connection channel. The application
provides the connection details and channel name. Its effective identity needs
permissions on each queue it uses. One client connection can access multiple
queues if authorized. Separate application and Web channels make security
policies easier to manage.

![MQ architecture diagram 3](mq-lesson-images/diagram-03.svg)

MQ Web uses a client connection to administer a remote queue manager. In this
project's intended Web design, Web-to-MQ uses mutual TLS. The browser-to-Web
HTTPS connection is a separate connection.

![MQ architecture diagram 4](mq-lesson-images/diagram-04.svg)

For distributed queuing, a sender and matching receiver channel transfer
messages between queue managers. The receiving queue manager routes messages
to the destination queue. A return path normally needs a channel in the
opposite direction. Cluster sender and receiver channels serve MQ clusters.

| Type | Purpose |
|---|---|
| SVRCONN | Remote application or Web client connection |
| CLNTCONN | Client-side channel definition |
| SDR / RCVR | Sending and receiving ends of a message channel |
| CLUSSDR / CLUSRCVR | MQ cluster communication |
| XMITQ | Transmission queue used for remote delivery |

## 3. Syncpoint, Commit and Backout

![MQ architecture diagram 5](mq-lesson-images/diagram-05.svg)

Think of a payment message. When a consumer gets it under syncpoint, the
removal is pending. Commit makes the MQ get final. Backout undoes the
uncommitted MQ operation and makes the message available again. If the
connection fails before a local MQ transaction is committed, MQ normally backs
it out after detecting the failure. This can take time.

A database write and an MQ commit are separate unless explicitly coordinated.
A crash after the database write and before MQ commit can lead to redelivery.
Use a stable business ID and record the ID and business effect in one database
transaction to prevent duplicate effects. A backout queue needs suitable
application or framework handling for ordinary MQGET consumers. Backout
threshold and queue name alone do not move all poison messages automatically.

## 4. Native HA

![MQ architecture diagram 6](mq-lesson-images/diagram-06.svg)

In the three-node design, each queue manager has one active instance and two
replicas. MQ replicates recovery log data. With quorum and the required
conditions, a replica can take over if the active instance fails. The returning
node can rejoin as a replica. Each queue manager has its own active role.

![MQ architecture diagram 7](mq-lesson-images/diagram-07.svg)

A client can experience a connection interruption. Reconnection depends on
client support and configuration. The CCDT can provide connection definitions
for the available nodes. It does not itself guarantee reconnect or eliminate
ambiguous transaction outcomes. Replication is not a backup against logical
deletion or a site-wide disaster.

## 5. Application and Web security

![MQ architecture diagram 8](mq-lesson-images/diagram-08.svg)

TLS encrypts the connection and normally authenticates the server to the client.
In mutual TLS, the server also validates the client certificate. An application
can use TLS plus user/password authentication when the channel policy permits
it. Web can use a separate mTLS identity. mTLS and user/password checks can
coexist depending on policy.

| Component | Role |
|---|---|
| CA | Issues or signs certificates |
| Keystore | Holds local identity and private key |
| Truststore | Holds trusted certificate authorities |
| CHLAUTH | Applies channel authentication and identity mapping rules |
| CONNAUTH | Controls connection authentication |
| OAM | Checks effective identity permissions on MQ objects |

![MQ architecture diagram 9](mq-lesson-images/diagram-09.svg)

Examples of permissions include connect on the queue manager, put for sending,
get for receiving, browse for viewing without removing, and inq for inquiry.
Use dedicated non-administrative identities and least privilege. The exact
interaction of CHLAUTH and CONNAUTH depends on the MQ configuration.

CMS keystores commonly use .kdb and .sth files in this Linux project. Web
may use client.jks and trust.jks. Protect private keys and stash files.
A CSR is a certificate signing request. Validate certificate chain, validity,
names and cipher compatibility when troubleshooting.

## 6. Web, NGINX and CCDT

![MQ architecture diagram 10](mq-lesson-images/diagram-10.svg)

NGINX proxies browser HTTPS to Web backends. MQ Web connects separately to
the queue manager. Seeing the registered name in the UI does not prove
that the backend can authenticate or manage the queue manager. Verify the
CCDT, listener, TLS, CHLAUTH and OAM as well as the actual UI.

![MQ architecture diagram 11](mq-lesson-images/diagram-11.svg)

CCDT means client channel definition table. Its definitions provide client
connection information. Project Web and compatible clients can use CCDT
definitions for multiple node endpoints. Applications must support the
appropriate reconnect behavior.

## 7. Monitoring

![MQ architecture diagram 12](mq-lesson-images/diagram-12.svg)

Monitor queue depth, message rates where available, channel health, Native HA
roles and synchronization, disk capacity, and exporter scrape health. Use real
exporter metric names for alerts. A running service alone does not prove
Prometheus is scraping successfully. Inspect queue growth together with
producer and consumer rates.

## 8. IBM MQ and Kafka

![MQ architecture diagram 13](mq-lesson-images/diagram-13.svg)

IBM MQ is often chosen for reliable business messaging, transactional gets
and puts, and integration with enterprise systems. A committed get normally
removes a message from an ordinary queue. Kafka retains records according to
topic retention policies, and independent consumer groups can read them using
offsets. Kafka is commonly used for event streams, analytics and replay.
Ordering is per partition. Both systems can support reliable workflows and
have overlapping use cases. Choose based on delivery, retention, replay,
ordering, operational and integration requirements.

A bridge can consume from MQ and publish to Kafka. A failure between publish
and MQ commit can cause duplicates. Use stable event IDs and an explicit
recovery and deduplication strategy.

## 9. Listener, port and channel

![MQ architecture diagram 14](mq-lesson-images/diagram-14.svg)

A listener accepts network connections on an address and port. A port is a
network endpoint number. A channel defines the MQ communication settings.
Multiple channels can use one listener. A successful TCP connection alone
does not prove TLS, channel authentication or queue permissions work.

## 10. Read-only checks

On an authorized MQ host, load the installed MQ environment and select the
actual queue manager name. These commands display state only.

```bash
dspmq
read -r -p 'Queue manager name: ' QM
dspmq -m "$QM" -o nativeha -x
printf 'DISPLAY QMGR SSLKEYR CERTLABL CHLAUTH CONNAUTH\n' | runmqsc "$QM"
printf 'DISPLAY LISTENER(*) ALL\n' | runmqsc "$QM"
printf 'DISPLAY CHANNEL(*) CHLTYPE\n' | runmqsc "$QM"
printf 'DISPLAY QLOCAL(*) CURDEPTH MAXDEPTH\n' | runmqsc "$QM"
```

Use the appropriate MQ account and installation path. Do not stop a production
queue manager to practice. Review output securely before sharing it.

## 11. Practice and operations

Start with a non-production queue and a test application. Check connectivity,
TLS, identity mapping and queue permissions separately. Test redelivery and
duplicate handling using a test message. Plan a controlled failover only in an
approved window and verify application reconnect, Web access and monitoring.
Back up configuration and recovery data using the site's tested procedures.

## References

- [IBM MQ fundamentals](https://developer.ibm.com/learningpaths/ibm-mq-badge/mq-fundamentals/)
- [IBM MQ channels](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=types-channels)
- [IBM MQ high availability](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=configuring-high-availability-disaster-recovery)
- [CHLAUTH and CONNAUTH](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=records-interaction-chlauth-connauth)
- [Apache Kafka introduction](https://kafka.apache.org/0101/getting-started/introduction/)
- [Project architecture](ARCHITECTURE.md)
- [Project Web and monitoring runbook](EXISTING-QM-WEB-MONITORING-RUNBOOK.md)


## 12. Do different queue managers need different ports?

![MQ architecture diagram 15](mq-lesson-images/diagram-15.svg)

On one host, listeners for different queue managers normally need distinct
TCP listening endpoints. Two listeners cannot normally bind the same
IP address and TCP port at the same time. Different dedicated IP addresses
can use the same port number if configured to bind separately. Different
hosts can reuse the same port freely. A Native HA queue manager can use the
same client listener port on each of its three nodes, so clients can try the
same port at each node. The active instance accepts application connections.

| Example | Result |
|---|---|
| Host 1, same IP, QM A 14101 and QM B 14102 | Separate endpoints |
| Host 1, same IP and port for two active listeners | Bind conflict |
| Host 1 and Host 2, each port 14101 | Separate hosts |
| Same QM, one listener, two SVRCONN channels | Supported |

These are example client ports. Native HA replication ports are separate
from client listener ports. Allocate and validate both against the site's
existing services. Do not change a working listener just to match an example.

## 13. Listener, port and channel in practice

![MQ architecture diagram 16](mq-lesson-images/diagram-16.svg)

The host identifies the machine. The port identifies the TCP endpoint.
The listener accepts network connections. The client supplies the channel
name and the queue manager checks the channel and security configuration.
Several application or Web channels can share the listener for one QM.

A successful network connection does not prove that TLS, channel
authentication or queue permissions are correct.

![MQ architecture diagram 17](mq-lesson-images/diagram-17.svg)

Use read-only MQSC commands on the active queue manager with an authorized
MQ account and the correct installation environment.

```bash
read -r -p 'Queue manager: ' QM
dspmq -m "$QM"
printf 'DISPLAY LISTENER(*) ALL\n' | runmqsc "$QM"
printf 'DISPLAY LSSTATUS(*) ALL\n' | runmqsc "$QM"
printf 'DISPLAY CHANNEL(*) CHLTYPE\n' | runmqsc "$QM"
printf 'DISPLAY CHSTATUS(*) ALL\n' | runmqsc "$QM"
```

LISTENER displays definitions, LSSTATUS shows running listener status,
CHANNEL displays definitions and CHSTATUS shows current channel instances.
An empty status result can mean there is no active connection.

## 14. TLS and mutual TLS

![MQ architecture diagram 18](mq-lesson-images/diagram-18.svg)

With TLS the client verifies the server certificate against trusted CA
material and expected identity. The connection is encrypted. With password
authentication the client also supplies credentials, and the MQ security
policy must require and validate them. Client certificates are optional only
when the configured channel policy allows this.

![MQ architecture diagram 19](mq-lesson-images/diagram-19.svg)

With mTLS both endpoints present certificates and verify trust. MQ can map
the client certificate identity through CHLAUTH and check its effective
permissions through OAM. CONNAUTH may still require credentials depending
on configuration. Never share private keys or disable verification to
work around a failed handshake.

## Additional references

- [IBM MQ client listener configuration](https://www.ibm.com/docs/en/ibm-mq/9.4.x?topic=pismcja-configuring-your-queue-manager-so-that-mq-classes-jms-applications-can-connect-in-client-mode)
- [IBM MQ listener port checks](https://www.ibm.com/docs/en/ibm-mq/9.4.x?topic=problems-mq-supplied-tests)
- [IBM Native HA creation](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=ha-creating-native-queue-manager)


## 15. Queue versus queue manager ports

![MQ architecture diagram 20](mq-lesson-images/diagram-20.svg)

A local queue is an object inside a queue manager. It does not listen on a
TCP port. After connecting to a queue manager, the application selects a
queue by name and must have permission to use it. One listener can serve
many queues and channels.

![MQ architecture diagram 21](mq-lesson-images/diagram-21.svg)

Different queue managers on the same host and IP normally use separate
listener ports to avoid a TCP bind conflict. A queue manager may also have
more than one listener. On different hosts or separately bound IP addresses,
the same port number can be reused. In a three-node Native HA deployment,
the same QM can use the same client port on all three hosts. Allocate
replication ports separately and check for conflicts with other services.

| Object | Separate client port required? |
|---|---|
| Queue | No |
| Channel | No |
| Application | No |
| Queue manager on the same IP | Normally yes |
| Same HA queue manager on separate hosts | Same port number can be reused |

## 16. TLS and mTLS in plain language

![MQ architecture diagram 22](mq-lesson-images/diagram-22.svg)

TLS protects data in transit. The client checks that the server certificate
is trusted and appropriate for the server identity. With password-based
application authentication, MQ also validates the user credentials according
to its connection policy. A client certificate is not required when the
channel permits a client without one.

![MQ architecture diagram 23](mq-lesson-images/diagram-23.svg)

With mTLS both endpoints authenticate using certificates. The client presents
its certificate and proves possession of the corresponding private key.
MQ can use certificate attributes in channel authentication rules to map
the connection to a restricted identity. Other authentication requirements
can still apply.

![MQ architecture diagram 24](mq-lesson-images/diagram-24.svg)

A CA signs certificates. The trust stores contain trusted CA certificates.
A key store holds the local identity and private key. The two sides can
trust different issuing CAs. Protect private keys, validate certificate
expiration and names, and never disable verification to resolve an error.

| Check | Simple question |
|---|---|
| TLS | Is the connection encrypted and the server trusted? |
| mTLS | Does the server also trust the client's certificate? |
| CONNAUTH | How are connection credentials checked? |
| CHLAUTH | Which channel rules apply to this identity? |
| OAM | What may the effective identity do on this object? |

## 17. Troubleshoot one layer at a time

![MQ architecture diagram 25](mq-lesson-images/diagram-25.svg)

Check the destination hostname and port, the listener status, TLS trust,
channel rules, connection authentication and object permissions. This is
a diagnostic checklist, not a claim about the exact MQ security evaluation
order. TCP success alone cannot verify a queue operation.

```bash
read -r -p 'Queue manager: ' QM
printf 'DISPLAY LISTENER(*) ALL\n' | runmqsc "$QM"
printf 'DISPLAY LSSTATUS(*) ALL\n' | runmqsc "$QM"
printf 'DISPLAY CHANNEL(*) CHLTYPE SSLCIPH SSLCAUTH\n' | runmqsc "$QM"
printf 'DISPLAY QMGR CHLAUTH CONNAUTH SSLKEYR CERTLABL\n' | runmqsc "$QM"
```

Run these read-only commands with the authorized MQ account on the active
instance. Keep operational output private. Never paste passwords, private
keys or stash files into a support conversation.


## 18. Choosing a queue, channel, listener or queue manager

![MQ architecture diagram 26](mq-lesson-images/diagram-26.svg)

Start with the requirement for a new application. A new message destination
usually needs a queue on an existing queue manager. Grant only the required
object permissions. A different application name or message type alone is
not a reason to create a queue manager.

![MQ architecture diagram 27](mq-lesson-images/diagram-27.svg)

Use a separate SVRCONN channel when connection policies, TLS requirements,
identity mapping or channel limits need to differ. One channel can support
multiple clients when policy permits. Channels do not require separate
TCP ports. Restrict identities with CHLAUTH, CONNAUTH and object authorities
as appropriate. Channel separation alone does not grant queue access.

![MQ architecture diagram 28](mq-lesson-images/diagram-28.svg)

One listener is often sufficient for a queue manager. Consider another
listener when a separate IP address or port is needed for an approved
network path. Apply firewall and channel controls as well. A second listener
does not create another queue manager or a separate security boundary.

![MQ architecture diagram 29](mq-lesson-images/diagram-29.svg)

Consider a separate QM for independent administration, maintenance,
recovery, security policy or measured capacity isolation. Production and
test frequently need separate operational boundaries. A QM on the same
host still shares host resources and failure risk. Strong isolation may
require separate hosts, storage, network and administrative controls.

| Requirement | First option to evaluate |
|---|---|
| Another message destination | Queue |
| Different connection policy | Channel and identity permissions |
| Another approved network endpoint | Listener |
| Independent QM maintenance or recovery | Separate QM |
| Survive a node failure | Native HA for the QM |
| Heavy workload affecting other applications | Measure, then evaluate capacity and isolation |

These choices can be combined. A new application may need both a queue
and a channel. Do not create a QM for every application by default.

## 19. Example capacity and port planning

![MQ architecture diagram 30](mq-lesson-images/diagram-30.svg)

On the same host and IP, two listeners normally cannot bind the same
TCP port. Separate IPs or separate hosts can reuse a port number.
The numbers here are examples. In Native HA, the same QM can use the
same client port on each of its three hosts. The active instance handles
client connections. Plan replication ports separately.

![MQ architecture diagram 31](mq-lesson-images/diagram-31.svg)

Three instances of one Native HA QM form one logical queue manager.
Adding ten independent QMs in this design means thirty instances.
Review CPU, RAM, disk I/O, recovery logs, replication traffic, connection
limits, licensing and monitoring before adding more. Test capacity when
one node is unavailable, since surviving nodes may carry more active QMs.

## 20. A repeatable design review

1. Identify the producer, consumer and message destination.
2. Check whether an existing QM has compatible security and sufficient capacity.
3. Define the queue and grant only needed put, get, browse or inquiry rights.
4. Decide whether a dedicated channel and identity are needed.
5. Reuse the listener unless a separate network endpoint is required.
6. If a separate QM is justified, allocate ports, storage and HA capacity.
7. Review Web access, monitoring, backups, reconnect behavior and recovery.
8. Validate in a test environment before approved production changes.

## 21. Security and connection exercises

![MQ architecture diagram 32](mq-lesson-images/diagram-32.svg)

TLS protects traffic and authenticates the server when correctly configured.
Mutual TLS also authenticates the client certificate. Password-based
authentication can be used over TLS when MQ is configured to validate it.
CHLAUTH applies channel rules and identity mapping. CONNAUTH controls
connection authentication. Their interaction depends on configuration.
OAM checks the effective identity's permissions on MQ objects.

If TCP connects but TLS fails, inspect trust, certificate identity, expiry
and compatible cipher settings. If authentication fails, inspect the
configured identity and channel rules without sharing passwords. If
connection succeeds but MQPUT fails, check the effective identity's
permissions on the destination queue. Check the actual MQ error and logs
before drawing conclusions.

## 22. Read-only practice

Use the installed MQ environment and an authorized account on the active
instance. These commands do not alter definitions.

```bash
dspmq
read -r -p 'Queue manager: ' QM
dspmq -m "$QM" -o nativeha -x
printf 'DISPLAY QLOCAL(*) CURDEPTH MAXDEPTH\n' | runmqsc "$QM"
printf 'DISPLAY LISTENER(*) ALL\n' | runmqsc "$QM"
printf 'DISPLAY LSSTATUS(*) ALL\n' | runmqsc "$QM"
printf 'DISPLAY CHANNEL(*) CHLTYPE\n' | runmqsc "$QM"
```

Compare the number of queues, channels and listeners. They do not need
to match. Keep output private. Never stop a production QM to practice.


## 23. Does a different data type require a new queue manager?

![MQ architecture diagram 33](mq-lesson-images/diagram-33.svg)

Imagine payments and orders use the same MQ server. Usually you create
two queues so each consumer reads its own messages. JSON and XML can
also use separate queues when their consumers or processing policies differ.
MQ does not automatically choose a queue by inspecting the message format.
The application selects the destination.

| What changed? | What to consider |
|---|---|
| Payment versus order | Separate queues |
| JSON versus XML | Separate queues if consumers or policies differ |
| Password app versus certificate client | Separate channels and security rules |
| Separate network entry point | Another listener if required |
| Independent maintenance or recovery | Separate queue manager |
| Heavy traffic | Measure capacity and isolation needs first |

A queue manager owns its queues and manages their operations. Many queues
can share it. A listener accepts TCP connections for the QM, and multiple
channels can use that listener. Each channel can have its own security
settings. Queue permissions still need to be granted to the effective
identity.

For example, if a reporting consumer stops, its queue can grow while the
payment consumer continues. Set queue depth limits and alerts. Shared QM
resources can still affect both workloads. If payment must remain independent
of reporting during QM maintenance or recovery, evaluate a separate QM and
the underlying host and storage isolation.

**Practice:** A new inventory app sends JSON and a billing app sends XML.
Both have similar availability requirements and sufficient shared capacity.
Start by evaluating separate queues and permissions on the existing QM.
If billing needs an independent recovery window, evaluate a separate QM.


## 24. Persistent and nonpersistent messages

![Persistence and recovery](mq-lesson-images/persistence.svg)

A persistent message is logged for recovery. If it remains on a recoverable
queue and the queue manager recovers normally, MQ can recover it after a
restart. This does not protect against every disaster, expiry or application
error. Check the queue type, logging, backup and recovery design.

Nonpersistent messages can be lost on failure. In Native HA, a leader change
discards nonpersistent messages regardless of NPMCLASS. Use nonpersistent
messages only when the business accepts possible loss.

A payment normally needs persistence. A frequently refreshed sensor reading
might tolerate loss. Review performance and durability requirements together.

Persistence does not guarantee exactly-once business processing. If a consumer
updates a database and crashes before committing its MQ get under syncpoint,
the message can be delivered again. Use a transaction design and idempotency
keys to handle duplicates safely.

## 25. Dead-letter queue and backout queue

![Backout and retry flow](mq-lesson-images/backout.svg)

A dead-letter queue (DLQ) holds messages that cannot be delivered to their
intended destination in certain routing failures. Inspect the MQDLH reason
and destination before deciding how to handle them. A DLQ must be configured;
not every failed MQPUT sends a message there. Some errors are returned to
the caller.

A backout queue isolates messages that a consumer repeatedly cannot process.
For example, a payment message with a missing required field may fail every
time. A consumer using syncpoint can back out the get, which returns the
message to the input queue and increments its backout count.

BOTHRESH and BOQNAME on the input queue provide a threshold and backout queue
name. IBM MQ classes for JMS can use these attributes to move poison messages.
A plain MQI application must implement its own handling. Check the client
library behavior and permissions before relying on automatic movement.

| Situation | First investigation |
|---|---|
| Destination cannot be reached or resolved | Routing, channel and DLQ reason |
| Consumer repeatedly rejects one message | Backout count and consumer logs |
| Database temporarily unavailable | Controlled retry with backoff |
| Invalid message format | Quarantine and investigate |

Avoid endless retries. Alert on DLQ and backout queue depth and age. Protect
message contents and require an approved replay process that checks for
duplicates. Do not clear queues to silence alerts.

### Read-only checks

Run with an authorized account in the correct MQ environment. Replace the
queue name with an existing local queue. These commands do not change objects.

```bash
read -r -p 'Queue manager: ' QM
read -r -p 'Local queue: ' QUEUE
printf 'DISPLAY QMGR DEADQ\n' | runmqsc "$QM"
printf 'DISPLAY QLOCAL(%s) BOTHRESH BOQNAME CURDEPTH MAXDEPTH\n' "$QUEUE" | runmqsc "$QM"
```

### References

- [IBM MQ message persistence and queue attributes](https://www.ibm.com/docs/en/ibm-mq/9.4.x?topic=reference-define-queues)
- [IBM MQ classes for JMS poison messages](https://www.ibm.com/docs/en/ibm-mq/9.3.x?topic=applications-handling-poison-messages-in-mq-classes-jms)
- [IBM MQ dead-letter queue considerations](https://www.ibm.com/docs/en/ibm-mq/9.4.x?topic=troubleshooting-dead-letter-queue-considerations)
- [IBM MQ queue attributes](https://www.ibm.com/docs/en/ibm-mq/10.0.x?topic=properties-mq-queue)


### Worked example — one invalid payment

Suppose a consumer reads five payments under syncpoint. Payment 3 has an
invalid account number. If processing fails and the consumer backs out the
get, the message becomes available again. Repeated backouts can create a loop.

With an appropriate JMS configuration, a threshold such as `BOTHRESH(3)`
and a defined `BOQNAME(PAYMENT.BACKOUT.Q)` let the provider move the
repeatedly backed-out message to the backout queue. Verify the exact client
behavior, threshold and authorities in your environment. A plain MQI
consumer must implement its own retry and quarantine logic.

The other payments can then continue. Investigate the invalid payment before
an approved replay. A DLQ serves a different purpose, such as handling certain
undeliverable messages during routing. Check its reason code first.


## 26. Message expiry, priority and identifiers

![Message metadata](mq-lesson-images/message-fields.svg)

### Expiry

A verification code might be useful for only two minutes. MQ message
expiry is expressed in tenths of a second in MQMD. An expiry of `1200`
means 120 seconds. `MQEI_UNLIMITED` means no expiry. An expired message
becomes eligible for discard. The application must still enforce business
validity, especially after delivery.

### Priority

MQ priorities range from 0 to 9. If a queue uses priority delivery, a
higher-priority eligible message is normally selected before a lower-priority
one, with FIFO ordering within a priority. A FIFO queue does not reorder
messages by priority. Selection criteria and concurrent consumers can affect
observed processing order.

### Message and correlation identifiers

`MsgId` identifies a message. MQ can generate it on put. `CorrelId` can
link a reply to its request. A common request/reply convention copies the
request's MsgId into the reply's CorrelId. Both fields are 24 bytes in MQMD.
Use a separate business idempotency key when duplicate business processing
must be prevented.

| Field | Question |
|---|---|
| Expiry | How long can this message remain eligible? |
| Priority | Which eligible message should be selected first? |
| MsgId | Which message is this? |
| CorrelId | Which request does this reply relate to? |

**Practice:** A request has MsgId A. A reply uses CorrelId A. The requester
can match the reply to its outstanding request. A financial transaction
should have an explicit business policy for expiry and duplicate handling.

### References

- [IBM MQ message descriptor fields](https://www.ibm.com/docs/en/ibm-mq/9.4.x?topic=descriptor-field-details-mqmd)
- [IBM MQ message priorities](https://www.ibm.com/docs/en/ibm-mq/9.4.x?topic=messages-message-priorities)
