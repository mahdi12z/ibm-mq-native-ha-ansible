# IBM MQ and Kafka learning guide

A beginner-friendly guide to the concepts discussed in the IBM MQ Native HA
lessons. Examples use fictional queue managers and addresses unless explicitly
identified as project context. Consult the inventory for real values.

## 1. What IBM MQ does

```mermaid
flowchart LR
    A[Payment app] --> B[IBM MQ]
    B --> C[Accounting app]
```

A producer puts a message on a queue. A consumer gets it when ready.
The queue manager owns queues, stores messages and controls access.
Persistent, committed messages can survive supported failures according to
MQ recovery guarantees. A queue is a place for messages; a channel is a
communication link. One queue manager can own many queues.

## 2. A channel is a connection

```mermaid
flowchart LR
    A[Application] --> B[SVRCONN]
    B --> C[Queue manager]
    C --> D[Queue]
```

A remote MQ client connects through a server-connection channel. The application
provides the connection details and channel name. Its effective identity needs
permissions on each queue it uses. One client connection can access multiple
queues if authorized. Separate application and Web channels make security
policies easier to manage.

```mermaid
flowchart LR
    A[MQ Web] --> B[Web SVRCONN]
    B --> C[Queue manager]
    D[Application] --> E[App SVRCONN]
    E --> C
```

MQ Web uses a client connection to administer a remote queue manager. In this
project's intended Web design, Web-to-MQ uses mutual TLS. The browser-to-Web
HTTPS connection is a separate connection.

```mermaid
flowchart LR
    A[QM A] --> B[Transmission queue]
    B --> C[Sender]
    C --> D[Receiver]
    D --> E[QM B]
```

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

```mermaid
flowchart TB
    A[Message in queue] --> B[Get under syncpoint]
    B --> C{Processing succeeded?}
    C -->|Yes| D[Commit]
    C -->|No| E[Backout]
    E --> A
```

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

```mermaid
flowchart TB
    A[Active] --> B[Replica 1]
    A --> C[Replica 2]
```

In the three-node design, each queue manager has one active instance and two
replicas. MQ replicates recovery log data. With quorum and the required
conditions, a replica can take over if the active instance fails. The returning
node can rejoin as a replica. Each queue manager has its own active role.

```mermaid
flowchart LR
    A[Node 1 fails] --> B[Node 2 becomes active]
    B --> C[Client reconnects]
```

A client can experience a connection interruption. Reconnection depends on
client support and configuration. The CCDT can provide connection definitions
for the available nodes. It does not itself guarantee reconnect or eliminate
ambiguous transaction outcomes. Replication is not a backup against logical
deletion or a site-wide disaster.

## 5. Application and Web security

```mermaid
flowchart LR
    A[Application] --> B[TLS]
    B --> C[MQ security]
    C --> D[Queue access]
```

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

```mermaid
flowchart LR
    A[Client] --> B[TLS and MQ security]
    B --> C[Effective identity]
    C --> D[OAM permissions]
```

Examples of permissions include connect on the queue manager, put for sending,
get for receiving, browse for viewing without removing, and inq for inquiry.
Use dedicated non-administrative identities and least privilege. The exact
interaction of CHLAUTH and CONNAUTH depends on the MQ configuration.

CMS keystores commonly use .kdb and .sth files in this Linux project. Web
may use client.jks and trust.jks. Protect private keys and stash files.
A CSR is a certificate signing request. Validate certificate chain, validity,
names and cipher compatibility when troubleshooting.

## 6. Web, NGINX and CCDT

```mermaid
flowchart LR
    A[Browser] --> B[NGINX]
    B --> C[MQ Web]
    C --> D[Active QM]
```

NGINX proxies browser HTTPS to Web backends. MQ Web connects separately to
the queue manager. Seeing the registered name in the UI does not prove
that the backend can authenticate or manage the queue manager. Verify the
CCDT, listener, TLS, CHLAUTH and OAM as well as the actual UI.

```mermaid
flowchart TB
    A[Client] --> B[CCDT]
    B --> C[Node 1]
    B --> D[Node 2]
    B --> E[Node 3]
```

CCDT means client channel definition table. Its definitions provide client
connection information. Project Web and compatible clients can use CCDT
definitions for multiple node endpoints. Applications must support the
appropriate reconnect behavior.

## 7. Monitoring

```mermaid
flowchart LR
    A[IBM MQ] --> B[Exporter]
    B --> C[Prometheus]
    C --> D[Grafana]
```

Monitor queue depth, message rates where available, channel health, Native HA
roles and synchronization, disk capacity, and exporter scrape health. Use real
exporter metric names for alerts. A running service alone does not prove
Prometheus is scraping successfully. Inspect queue growth together with
producer and consumer rates.

## 8. IBM MQ and Kafka

```mermaid
flowchart LR
    A[Business app] --> B[IBM MQ]
    B --> C[Worker]
    C --> D[Kafka]
    D --> E[Analytics]
```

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

```mermaid
flowchart LR
    A[Client] --> B[TCP port]
    B --> C[Listener]
    C --> D[SVRCONN]
    D --> E[Queue manager]
```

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

```mermaid
flowchart TB
    A[Host 1] --> B[QM A port 14101]
    A --> C[QM B port 14102]
    D[Host 2] --> E[QM A port 14101]
```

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

```mermaid
flowchart LR
    A[Application] --> B[Host and TCP port]
    B --> C[Listener]
    C --> D[SVRCONN]
    D --> E[Queue manager]
```

The host identifies the machine. The port identifies the TCP endpoint.
The listener accepts network connections. The client supplies the channel
name and the queue manager checks the channel and security configuration.
Several application or Web channels can share the listener for one QM.

A successful network connection does not prove that TLS, channel
authentication or queue permissions are correct.

```mermaid
flowchart LR
    A[App] --> L[Listener]
    B[Web] --> L
    L --> C[App channel]
    L --> D[Web channel]
```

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

```mermaid
flowchart LR
    A[Application] <-->|TLS| B[MQ server]
```

With TLS the client verifies the server certificate against trusted CA
material and expected identity. The connection is encrypted. With password
authentication the client also supplies credentials, and the MQ security
policy must require and validate them. Client certificates are optional only
when the configured channel policy allows this.

```mermaid
flowchart LR
    A[MQ Web] <-->|Mutual TLS| B[MQ server]
```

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

```mermaid
flowchart LR
    A[Application] --> B[Listener port]
    B --> C[Queue manager A]
    C --> D[Queue 1]
    C --> E[Queue 2]
    C --> F[Queue 3]
```

A local queue is an object inside a queue manager. It does not listen on a
TCP port. After connecting to a queue manager, the application selects a
queue by name and must have permission to use it. One listener can serve
many queues and channels.

```mermaid
flowchart TB
    A[Host IP] --> B[Port 14101]
    A --> C[Port 14102]
    B --> D[QM A]
    C --> E[QM B]
    D --> F[Queue 1]
    D --> G[Queue 2]
    E --> H[Queue 3]
```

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

```mermaid
flowchart LR
    A[Application] <-->|TLS| B[MQ]
```

TLS protects data in transit. The client checks that the server certificate
is trusted and appropriate for the server identity. With password-based
application authentication, MQ also validates the user credentials according
to its connection policy. A client certificate is not required when the
channel permits a client without one.

```mermaid
flowchart LR
    A[Web client] <-->|Mutual TLS| B[MQ]
```

With mTLS both endpoints authenticate using certificates. The client presents
its certificate and proves possession of the corresponding private key.
MQ can use certificate attributes in channel authentication rules to map
the connection to a restricted identity. Other authentication requirements
can still apply.

```mermaid
flowchart TB
    A[Trusted CA] --> B[Server certificate]
    A --> C[Client certificate]
```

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

```mermaid
flowchart LR
    A[DNS] --> B[TCP port]
    B --> C[Listener]
    C --> D[TLS]
    D --> E[MQ security]
    E --> F[Queue permission]
```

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

```mermaid
flowchart LR
    A[Payment app] --> Q1[Payment queue]
    B[Reporting app] --> Q2[Report queue]
    subgraph QM[Shared queue manager]
        Q1
        Q2
    end
```

Start with the requirement for a new application. A new message destination
usually needs a queue on an existing queue manager. Grant only the required
object permissions. A different application name or message type alone is
not a reason to create a queue manager.

```mermaid
flowchart LR
    A[Password app] --> B[App channel]
    C[Certificate client] --> D[Web channel]
    B --> E[Shared queue manager]
    D --> E
```

Use a separate SVRCONN channel when connection policies, TLS requirements,
identity mapping or channel limits need to differ. One channel can support
multiple clients when policy permits. Channels do not require separate
TCP ports. Restrict identities with CHLAUTH, CONNAUTH and object authorities
as appropriate. Channel separation alone does not grant queue access.

```mermaid
flowchart LR
    A[Client] --> B[Listener 1]
    C[Other network] --> D[Listener 2]
    B --> E[Same queue manager]
    D --> E
```

One listener is often sufficient for a queue manager. Consider another
listener when a separate IP address or port is needed for an approved
network path. Apply firewall and channel controls as well. A second listener
does not create another queue manager or a separate security boundary.

```mermaid
flowchart TB
    A[Production app] --> B[Production QM]
    C[Test app] --> D[Test QM]
```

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

```mermaid
flowchart TB
    A[Host IP] --> B[14101]
    A --> C[14102]
    B --> D[QM A]
    C --> E[QM B]
```

On the same host and IP, two listeners normally cannot bind the same
TCP port. Separate IPs or separate hosts can reuse a port number.
The numbers here are examples. In Native HA, the same QM can use the
same client port on each of its three hosts. The active instance handles
client connections. Plan replication ports separately.

```mermaid
flowchart TB
    A[Node 1] --> B[QM A active]
    A --> C[QM B replica]
    D[Node 2] --> E[QM A replica]
    D --> F[QM B active]
    G[Node 3] --> H[QM A replica]
    G --> I[QM B replica]
```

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

```mermaid
flowchart LR
    A[Client] --> B[TLS]
    B --> C[MQ identity checks]
    C --> D[Object permissions]
    D --> E[Queue]
```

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

```mermaid
flowchart LR
    A[Payment app] --> Q
    B[Order app] --> Q
    subgraph Q[One queue manager]
        P[Payment queue]
        O[Order queue]
    end
```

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
