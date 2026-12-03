# 08 — NATS JetStream

Scope: building on or auditing NATS JetStream as a primary message bus (Go
services). The general distributed-messaging doctrine of **[rules/03](03-distributed-systems-and-events.md)** —
exactly-once is a myth, ack after durable commit, outbox/never-dual-write, DLQs,
ordering, schema evolution, claim-check, idempotent consumers — applies in full
and is **not repeated here**. This file maps that doctrine onto JetStream's
concrete mechanisms and flags JetStream-specific failure modes. Consumer-loop
and backpressure mechanics live in **[sota-async-concurrency](../../sota-async-concurrency/SKILL.md)**; TLS/mesh/leafnode
transport security in **[sota-network-security](../../sota-network-security/SKILL.md)**; NKEY/JWT/account auth in
**[sota-identity-access](../../sota-identity-access/SKILL.md)** and **[sota-secrets-management](../../sota-secrets-management/SKILL.md)**.

## 0. Provenance and upgrade notes

Provenance: first written against NATS Server 2.11/2.12; upgrade notes
re-checked against the 2.14/2.15 release notes on 2026-09-26. Run the latest
stable release (verify at https://github.com/nats-io/nats-server/releases at
time of use). KV and Object stores are GA and JetStream-backed. The `jetstream`
Go package is the current API; the older `nc.JetStream()` JetStreamContext is
legacy. Pin and track your server line — per-message TTL, KV limit markers, and
the 2.12+ additions (atomic batch publish, distributed counters, message
scheduling — recurring/cron schedules from 2.14) are gated on server API level.
Upgrade notes: the v2 (domain-aware) ack/flow-control subject format is opt-in
from 2.14 (`js_ack_fc_v2` feature flag) and becomes the default in 2.16 —
accounts with granular `$JS.ACK.<stream>.>`/`$JS.FC.<stream>.>` permissions or
imports/exports must update their ACLs before upgrading to 2.16 (a catch-all
`$JS.ACK.>` needs no change). From 2.15, streams default to a **1000-consumer
limit** unless `max_consumers` is set in the stream config or account limits
(server-wide override: `default_max_consumers` in the JetStream limits, `-1`
disables it); existing consumers are kept, but creating new ones fails past the
limit — a design that creates per-tenant or per-session consumers must set it
explicitly before upgrading.

## 1. Core NATS vs JetStream: choose per subject, not per cluster

### Rule: Use core NATS for fire-and-forget; reach for JetStream only when you need persistence, replay, or dedup.
- **Core NATS** (plain `nc.Publish`/`Subscribe`, request-reply, queue groups) is
  at-most-once: no subscriber online means the message is gone. Correct for RPC,
  health pings, cache invalidations, ephemeral fan-out — anything where loss is
  acceptable and latency is king.
- **JetStream** adds a persistent log with acks, replay, and publish-dedup. Use
  it when a missed message is a bug: orders, state changes, work queues, audit.
- Request-reply (`nc.Request`) and **queue groups** (load-balanced delivery to a
  named group of subscribers) are core-NATS primitives — you do not need
  JetStream for competing consumers on transient work. Putting RPC traffic
  through a stream is a common over-reach: it pays the storage/ack cost for
  no benefit.
- "Exactly-once" on JetStream is **dedup-on-publish + idempotent consumption**,
  not a delivery guarantee ([rules/03](03-distributed-systems-and-events.md) §3). Do not design as if it were one.

## 2. Subject design: the schema of your whole bus

### Rule: Design the subject hierarchy deliberately; tokens are your routing and authz surface.
- Dot-separated tokens, hierarchy from general to specific:
  `orders.eu.created`, `orders.eu.shipped`. Tokens are the unit of wildcard
  matching and of account permissions — design them so a single subject pattern
  grants exactly the access a service needs.
- Wildcards: `*` matches one token, `>` matches one-or-more trailing tokens.
  `orders.*.created` = any region's created events; `orders.>` = everything
  under orders. A consumer filtering on `>` at the top of a busy stream is a
  firehose — filter as specifically as the work requires.
- One stream binds a set of subjects; a subject belongs to **one stream** (two
  streams capturing the same subject double-store and confuse consumers). Map
  subjects→streams on paper before creating either.
- **Subject transforms** (`SubjectTransform`, and per-source transforms) rewrite
  subjects on ingest or when sourcing — use for namespacing aggregated streams
  (`orders.>` → `agg.orders.>`), not as a substitute for getting the producer's
  subjects right.

## 3. Streams: an unbounded stream is a latent outage

### Rule: Every stream has explicit limits. No max-bytes and no max-age = a disk-fill incident waiting to happen.
- Set `MaxBytes` and `MaxAge` on every stream, sized to retention need and disk.
  `MaxMsgs`, `MaxMsgsPerSubject`, and `MaxMsgSize` as the workload requires.
  A stream with all limits unset grows until the file store fills and the node —
  and its RAFT peers — degrade. This is the JetStream form of [rules/03](03-distributed-systems-and-events.md)'s
  "bounded queues everywhere"; treat unbounded as **High**.
- **Storage**: `FileStorage` (default, durable, survives restart) for anything
  that matters; `MemoryStorage` only for fast, loss-tolerant, regenerable data.
- **Retention policy** — pick by consumption shape:
  - `LimitsPolicy` (default): messages kept until a limit evicts them;
    many independent consumers replay the same log. Use for event streams.
  - `WorkQueuePolicy`: each message consumable exactly once, removed on ack;
    a true job queue. Requires non-overlapping consumer filter subjects.
  - `InterestPolicy`: message retained only while a bound consumer hasn't acked
    it; storage tracks consumer interest. Use when you want event semantics but
    automatic cleanup once all known consumers have processed.
- **Discard policy**: `DiscardOld` (default — evict oldest to make room) for
  logs where newest matters; `DiscardNew` (reject the publish) when losing old
  data is unacceptable and you want the producer to feel backpressure. Pair
  `DiscardNew` with `DiscardNewPerSubject` + `MaxMsgsPerSubject` to bound each
  subject independently.

```text
GOOD (bounded, durable, work queue):
  nats stream add ORDERS \
    --subjects 'orders.>' --storage file --retention work \
    --discard new --max-bytes 10GB --max-age 720h \
    --max-msgs-per-subject 1000 --replicas 3 --dupe-window 2m

BAD: nats stream add ORDERS --subjects 'orders.>' --storage file
     # no max-bytes, no max-age, no replicas, R1 → unbounded + no HA
```

### Rule: R3 for anything you can't afford to lose; R1 is dev-only. Mirrors/sources for aggregation, not HA.
- `Replicas: 3` (R3) gives a per-stream RAFT group that survives one node loss.
  R1 has no redundancy — a single disk failure loses the stream. Production
  durable streams are R3 (or R5 across failure zones); `--replicas 1` in prod is
  **High**. Use `Placement` (cluster + tags) to pin streams to the right
  hardware/zone.
- **Mirrors** (`Mirror`) are a read-only 1:1 copy of one origin stream — for
  fan-out reads, backup, or cross-region read replicas. **Sources** (`Sources`)
  aggregate many streams into one (fan-in, cross-region roll-up), with optional
  per-source subject transforms and filters. Neither is a substitute for R3:
  they copy asynchronously and lag; HA is replicas, aggregation is mirrors/sources.
- **Mirror promotion** (2.12+) converts a mirror into a writable stream for DR
  failover — a recovery lever, not HA: the mirror is async and may lag behind
  the origin at promotion time, so reconcile for the tail you may have lost.

## 4. Publish & idempotent dedup: the duplicate window

### Rule: Publishers set `Nats-Msg-Id`; the stream's duplicate window dedups. This is the publish half of effectively-once.
- JetStream publish is at-least-once: a publish ack can be lost and the client
  retries, producing a duplicate. Set the **`Nats-Msg-Id`** header to a stable
  business id; the stream rejects a second message with the same id seen within
  its **duplicate window** (`Duplicates`/`--dupe-window`, default 2 minutes).
- Size the window to your **maximum publish-retry horizon**, not larger — the
  window is held in memory; large windows cost RAM. If a retry can arrive 10
  minutes later, a 2-minute window won't dedup it; if retries resolve in seconds,
  don't set hours.
- **Always check the publish ack.** Use `js.Publish` (sync — blocks for the ack)
  or `js.PublishAsync` with a **bounded** in-flight window (`PublishAsyncMaxPending`)
  and drain/await before considering messages durable. Ignoring the ack is silent
  message loss — the [rules/03](03-distributed-systems-and-events.md) "no dual-write / confirm the write" rule applied to
  the publish path; treat fire-and-forget JetStream publishing as **High**.
- This is only half of effectively-once. The other half is **idempotent /
  de-duplicated consumption** ([rules/03](03-distributed-systems-and-events.md) §2) — the duplicate window does nothing
  for duplicates a consumer sees from redelivery.
- **Atomic batch publish** (2.12+) writes a multi-message batch to one stream
  all-or-nothing — use it where multi-message atomicity previously forced an
  outbox-style workaround; 2.14 adds a fast flow-controlled variant
  (`AllowBatchPublish`). It does **not** replace the outbox for DB-write +
  publish dual-writes ([rules/03](03-distributed-systems-and-events.md)) — that atomicity spans two systems.

```go
js, _ := jetstream.New(nc)
ack, err := js.Publish(ctx, "orders.eu.created", payload,
    jetstream.WithMsgID(order.ID)) // dedup key; checked vs the stream's window
if err != nil { return err }       // NOT durable until ack returns without error
_ = ack.Sequence
```

## 5. Consumers: pull is the modern default; explicit ack after processing

### Rule: Use durable pull consumers via the `jetstream` package. Push and JetStreamContext are legacy.
- The `github.com/nats-io/nats.go/jetstream` package is the current API. Create a
  consumer, then pull with `Consume` (callback, continuous), `Messages`
  (iterator), or `Fetch` (explicit batch). The older `nc.JetStream()`
  JetStreamContext + `Subscribe` is legacy — don't write new code against it.
- **Durable** (named, `Durable`/explicit name) for work that must resume where it
  left off after restart; **ephemeral** for throwaway tail-follows. An ephemeral
  consumer for durable work loses its position on disconnect — **High** for any
  at-least-once job ([rules/03](03-distributed-systems-and-events.md) anti-pattern).
- **`AckExplicit`** (default and correct): ack **after** the state change is
  durably committed ([rules/03](03-distributed-systems-and-events.md) §3). `AckNone` and `AckAll` discard the
  per-message safety net; ack-on-receipt before processing loses messages on
  crash — never do it.
- For stronger guarantees use **double-ack** (`msg.DoubleAck(ctx)`/`AckSync`):
  the client waits for the server to confirm the ack landed, closing the window
  where a lost ack causes redelivery of an already-processed message.

### Rule: `MaxAckPending` is your primary backpressure knob; `MaxDeliver` bounds poison redelivery.
- **`MaxAckPending`**: the cap on un-acked in-flight messages per consumer — the
  JetStream analogue of AMQP prefetch ([rules/03](03-distributed-systems-and-events.md) §7b). Unbounded (`-1`) lets a
  slow consumer pull more than it can process; set it explicitly, sized to
  handler throughput ([sota-async-concurrency rules/06](../../sota-async-concurrency/rules/06-backpressure-flow-control.md)). Unbounded `MaxAckPending`
  on a real consumer is **High**.
- **`AckWait`**: how long the server waits for an ack before redelivering. Size
  it above your worst-case processing time, or in-flight work gets redelivered
  while still running. Send `msg.InProgress()` to extend it for long handlers.
- **`MaxDeliver`**: cap redelivery attempts. **Unset (infinite) means a poison
  message redelivers forever**, burning a consumer slot and CPU — [rules/03](03-distributed-systems-and-events.md)'s
  poison-vs-transient rule, and **High** here. Set `MaxDeliver` and a `BackOff`
  array (per-attempt delays) so transient failures retry with growing spacing.
- **`FilterSubjects`** (multi-filter supported) narrows a consumer to the
  subjects it handles — essential for `WorkQueuePolicy` streams, where consumer
  filters must not overlap.
- **On a work-queue stream, a subject that no consumer filter matches is stored and never
  delivered.** The publish succeeds (`nats pub --jetstream` printed "Stored in Stream"), nothing reads it, and
  consumer lag cannot show it, because `num_pending` counts only what that consumer's filter
  matches. Reproduced 2026-11-29 on nats-server v2.15.3: a work-queue stream on `tasks.>` with one
  consumer filtered to `tasks.import.known` held 4 messages while the consumer showed `num_pending`
  1, and only `nats stream subjects` showed the 3 on `tasks.import.new`. Field-reported the same day:
  five scheduled import tasks were added with a dispatch case but no filter entry, and never ran for
  one to two days, under a code comment saying wildcards routed new subjects automatically. Where
  consumers use explicit filter lists, test that every subject a publisher emits matches some
  consumer's filter under NATS wildcard rules. Read both sets from the source or config, with a
  positive control on each (a known subject present, a minimum count), so a parser that misses a
  publisher form cannot pass by finding nothing.
- **`DeliverPolicy`**: `DeliverAll` (replay from start), `DeliverNew` (only new),
  `DeliverByStartSequence`/`DeliverByStartTime` (replay from a point),
  `DeliverLastPerSubject` (latest per subject — current-state bootstrap).
  **`ReplayPolicy`**: `ReplayInstant` (default) or `ReplayOriginal` (reproduce
  original inter-message timing).
- **Ordered consumers** (`OrderedConsumer`) give a single client an in-order,
  gap-detecting replay that auto-recreates on error — use for single-consumer
  projections/replay, not for scaled competing-consumer work.

```go
cons, _ := stream.CreateOrUpdateConsumer(ctx, jetstream.ConsumerConfig{
    Durable:       "orders-projector",
    AckPolicy:     jetstream.AckExplicitPolicy,
    AckWait:       30 * time.Second,
    MaxDeliver:    5,
    MaxAckPending: 256,                       // backpressure
    FilterSubjects: []string{"orders.eu.>"},
    BackOff:       []time.Duration{1*time.Second, 5*time.Second, 30*time.Second},
})
cc, _ := cons.Consume(func(msg jetstream.Msg) {
    if err := process(ctx, msg); err != nil { // do the work first
        _ = msg.NakWithDelay(5 * time.Second) // transient: retry later
        return
    }
    _ = msg.DoubleAck(ctx)                     // commit only after success
})
defer cc.Stop()
// BAD: msg.Ack() before process()  → crash = silent loss (rules/03 §3)
```

## 6. Error handling: ack/nak/term/inprogress, and the DLQ you must build

### Rule: JetStream has no built-in DLQ. Route poison messages out yourself after `MaxDeliver`.
- The four dispositions:
  - **Ack** — processed successfully and committed; remove from redelivery.
  - **Nak** (`Nak`/`NakWithDelay`) — transient failure; redeliver (with delay).
  - **Term** (`Term`) — permanently unprocessable (poison); stop redelivery
    immediately, do **not** wait out `MaxDeliver`. Use it the moment you know a
    message will never succeed (schema-invalid, references a deleted entity).
  - **InProgress** — still working; reset the `AckWait` timer.
- Distinguish transient from poison ([rules/03](03-distributed-systems-and-events.md) §7): `Nak` transient, `Term`
  poison. Don't `Nak` a poison message `MaxDeliver` times — that's the redelivery
  storm rule.
- Because there's no native dead-letter, build one: subscribe to the advisory
  **`$JS.EVENT.ADVISORY.CONSUMER.MAX_DELIVERIES.>`** and republish the exhausted
  message to a dedicated **DLQ stream**, or have the handler republish on its
  final attempt. Then apply [rules/03](03-distributed-systems-and-events.md) §7 in full: alert on DLQ depth > 0, and have
  a tested redrive runbook. A DLQ nobody drains is a data-loss buffer.
- Consumers must be **idempotent** regardless ([rules/03](03-distributed-systems-and-events.md) §2): redelivery after a
  lost ack, double-ack timeout, or `AckWait` expiry will hand you the same
  message again.

## 7. KV & Object stores: config, coordination, and the claim-check

### Rule: Use JetStream KV for config/locks/dedup-state; Object store for large blobs (claim-check).
- **KV** is a JetStream-backed bucket (GA). Each key is versioned with a
  monotonic **revision**; do optimistic concurrency with **compare-and-set**
  (`Update` against an expected revision — rejects if the key moved under you),
  the [rules/03](03-distributed-systems-and-events.md) §12 "let the store arbitrate" pattern without a separate lock
  service. **Watchers** stream changes (config hot-reload, coordination);
  **history** keeps N prior revisions (bucket `History`, default 1).
- NATS KV is a good fit for **token revocation** lists and similar hot lookups:
  fast reads, watch-driven propagation, CAS for safe updates.
- KV TTL: bucket-level TTL is long-standing; **per-key TTL** is newer (NATS 2.11+,
  via per-message TTL / `Nats-TTL` and KV limit markers) — verify your server
  supports it before relying on it, and note the stream's `MaxAge` still removes
  a message whose TTL is longer than `MaxAge` — only `Nats-TTL: never` is exempt
  from `MaxAge` (ADR-43). Don't assume per-key expiry on an older server.
- **Object store** holds large payloads. Apply [rules/03](03-distributed-systems-and-events.md)'s **claim-check**: keep
  big blobs and secrets out of messages; publish a reference (object id/bucket),
  let the consumer fetch from the object store. The bus is a shared failure
  domain, not a file server — fat messages saturate streams and replication.

## 8. Clustering, HA & multi-tenancy: accounts are the isolation boundary

### Rule: Accounts isolate tenants; domains/leafnodes bridge edge↔hub; per-account quotas bound blast radius.
- JetStream runs a cluster-wide **meta RAFT** group plus a per-stream/per-consumer
  RAFT group; leaders are elected per group. R3 streams tolerate one node loss.
- **Accounts** are the hard multi-tenant boundary: separate subject space, separate
  JetStream assets, no cross-account visibility except via explicit subject
  exports/imports. Multi-tenant systems isolate tenants by **account**, not by
  subject-prefix convention within one account ([rules/05](05-scalability-state-and-data.md) tenancy discipline) —
  subject-prefix-only "isolation" is a cross-tenant leak risk: **High**.
- Set **per-account JetStream limits/quotas** (max memory, max file store, max
  streams/consumers) so one tenant can't exhaust the cluster — the [rules/04](04-resilience-and-failure-design.md)
  bulkhead applied to storage.
- **Leafnodes** extend a cluster to the edge; **gateways/superclusters** connect
  clusters across regions; **JetStream domains** name an isolated JetStream
  instance (e.g. an edge leafnode hub) so edge and hub streams don't collide and
  can be addressed/mirrored explicitly. Use domains for edge↔hub topologies.
- Auth and transport are out of scope here: NKEY/JWT and account design live in
  **[sota-identity-access](../../sota-identity-access/SKILL.md)**/**[sota-secrets-management](../../sota-secrets-management/SKILL.md)**; TLS, leafnode/gateway
  transport security, and mesh in **[sota-network-security](../../sota-network-security/SKILL.md)**. JetStream over a
  cluster with no TLS and a shared account is not production-ready.

## 9. Operations: monitor lag, snapshot, drain

### Rule: Watch consumer lag and ack-pending; back up streams; drain on shutdown.
- Monitor per consumer: **`num_pending`** (unprocessed backlog),
  **`num_ack_pending`** (in-flight un-acked), **`redelivered`** count, and stream
  bytes vs `MaxBytes`. `num_pending` climbing monotonically = under-provisioned
  consumer or a poison loop ([rules/03](03-distributed-systems-and-events.md) §7). Alert on it.
- **Lag is blind to a subject no consumer matches** (§5). On a work-queue stream, also compare the
  stream's message count with the sum of its consumers' `num_pending` and `num_ack_pending`: they
  should agree, and the difference is messages nobody will read. `nats stream subjects <s>` shows
  which subjects hold them.
- `nats stream report` and `nats consumer report` are the first-line operability
  tools; advisories on `$JS.EVENT.ADVISORY.>` surface max-deliveries, terminated
  messages, and leader elections. Export metrics vendor-neutrally (the server's
  monitoring endpoints / `nats-surveyor`) into whatever scrapes them — keep the
  collection stack out of the design.
- **Snapshot/restore**: streams support snapshot/backup and restore — schedule
  them, store off-cluster, and rehearse restore ([rules/03](03-distributed-systems-and-events.md) / [sota-databases](../../sota-databases/SKILL.md)
  backup discipline). Replicas are HA, not backup.
- **Graceful drain**: on shutdown call `Stop`/`Drain` on consume contexts and
  `nc.Drain()` so in-flight messages finish and acks flush rather than being cut
  mid-process and redelivered ([sota-async-concurrency](../../sota-async-concurrency/SKILL.md) graceful-shutdown).
- Don't block the consume callback: offload slow work and let `MaxAckPending`
  bound concurrency ([sota-async-concurrency rules/06](../../sota-async-concurrency/rules/06-backpressure-flow-control.md)). A blocking callback stalls
  delivery and inflates ack-pending.

## 10. Anti-patterns (JetStream-specific)

*(advisory)* — a recap: each entry restates a rule from §2–§9, and that section's checklist item probes it.

- **Unbounded stream** — no `MaxBytes`/`MaxAge`: disk fills, RAFT peers degrade.
- **No `MaxDeliver`** — a poison message redelivers forever ([rules/03](03-distributed-systems-and-events.md) §7).
- **Ack before processing** / `AckNone` on durable work — silent loss on crash.
- **One giant catch-all stream** (`>` over everything) — couples unrelated
  workloads, breaks per-subject limits and per-consumer reasoning; the [rules/07](07-anti-patterns-catalog.md)
  "god service" smell in stream form.
- **At-least-once publisher with no dedup** — no `Nats-Msg-Id`/duplicate window,
  so publish retries duplicate silently.
- **Ephemeral consumer for durable work** — loses position on disconnect.
- **Unbounded `MaxAckPending`** — no consumer backpressure; slow consumer OOMs.
- **Ignored publish acks** — fire-and-forget JetStream publish = silent loss.
- **Subject-prefix "tenancy"** in one account instead of per-account isolation.
- **Blocking the consume callback** — stalls delivery ([sota-async-concurrency](../../sota-async-concurrency/SKILL.md)).

## Audit checklist

- [ ] Is core NATS used for fire-and-forget/RPC and JetStream reserved for
      persistence/replay/dedup, rather than RPC pushed through streams?
      (`nats stream ls`; look for streams capturing request-reply subjects.) (§1)
- [ ] **Subjects map to streams on paper (§2), Medium:** does any subject belong to more than one stream, is there one catch-all stream over `>`, and does any consumer filter on bare `>` at the top of a busy stream? (`nats stream info <s>` → Subjects for every stream in `nats stream ls`; `nats consumer info` → Filter Subject.) Are subject transforms used only to namespace aggregated streams, not to repair producers' subjects?
- [ ] Does **every** stream set `MaxBytes` and `MaxAge` (and per-subject limits
      where relevant)? (`nats stream info <s>` → Limits; grep IaC/config for
      stream definitions missing `max_bytes`/`max_age`.) (§3)
- [ ] Are durable production streams **R3+**? Any `--replicas 1` / `Replicas: 1`
      outside dev? (`nats stream report` shows replica counts.) (§3)
- [ ] Is retention policy correct for the access pattern (work queue vs limits vs
      interest), and `DiscardNew` used where old-data loss is unacceptable? Is `MemoryStorage`
      used only for loss-tolerant, regenerable data? (§3)
- [ ] Do publishers set **`Nats-Msg-Id`** and is the **duplicate window** sized to
      the retry horizon? (grep for `WithMsgID`/`Nats-Msg-Id`; `nats stream info`
      → Duplicate Window.) (§4)
- [ ] Are publish acks checked — `js.Publish` sync, or `PublishAsync` with bounded
      pending and a drain/await? Any fire-and-forget publishes? (grep `PublishAsync`
      without `PublishAsyncMaxPending`/await.) (§4)
- [ ] Are consumers **durable pull** via the `jetstream` package, not ephemeral
      and not legacy `JetStreamContext`/`Subscribe` for durable work? (grep
      `nc.JetStream(`, `.Subscribe(` in JS paths.) (§5)
- [ ] Is `AckPolicy` **explicit**, with ack/DoubleAck **after** the commit, never
      before processing and never `AckNone` on durable work? (read the consume
      callback; ack should be the last successful step.) (§5)
- [ ] Is `MaxAckPending` set (not `-1`) and sized to handler throughput?
      (`nats consumer info` → Max Ack Pending.) Is `AckWait` above worst-case processing time,
      or does the handler send `InProgress()`? (§5)
- [ ] On a work-queue stream with explicit consumer filters, does a test check that every
      subject a publisher emits matches some consumer's filter, and does monitoring compare the
      stream's message count with its consumers' `num_pending` + `num_ack_pending`?
      (`nats stream subjects <s>`.) (§5, §9)
- [ ] Is `MaxDeliver` bounded with a `BackOff`, and poison `Term`ed (not `Nak`ed
      to exhaustion)? (grep `MaxDeliver`; consumer config; advisory consumers.) (§5, §6)
- [ ] Is there a **DLQ stream** fed by `MAX_DELIVERIES` advisories or a final-attempt
      republish, with depth alerting and a redrive runbook? (`nats stream ls` for a
      DLQ/dead-letter stream; subscriber on `$JS.EVENT.ADVISORY.CONSUMER.MAX_DELIVERIES.>`.) (§6)
- [ ] Are consumers idempotent under redelivery (§6) ([rules/03](03-distributed-systems-and-events.md) §2)?
- [ ] KV: optimistic concurrency via revision CAS (`Update`), not blind `Put`,
      for contended keys (token revocation, locks)? Per-key TTL only relied on if
      the server supports it? (`nats kv ls`; grep `kv.Update` vs `kv.Put`.) (§7)
- [ ] Large payloads via Object store claim-check, not inline in messages?
      (`nats object ls`; check message sizes / `MaxMsgSize`.) (§7)
- [ ] Multi-tenant isolation by **account** (with per-account JetStream quotas),
      not subject-prefix convention in a shared account? (server/account config.) (§8)
- [ ] Designs that create many consumers per stream (per tenant/session) set (§0)
      `max_consumers` explicitly, so the 2.15+ default of 1000 does not start
      rejecting new consumers? (`nats stream info` → limits; stream config.)
- [ ] Edge↔hub topologies use leafnodes + **JetStream domains**; TLS and
      NKEY/JWT auth in place (defer to network-security / identity-access)? (§8)
- [ ] Monitoring on `num_pending`/`num_ack_pending`/`redelivered` with lag
      alerts; stream snapshots scheduled and restore-rehearsed; graceful
      `Drain` on shutdown? (`nats consumer report`; check shutdown path.) Does any consume callback block on slow work instead of offloading it? (§9)
