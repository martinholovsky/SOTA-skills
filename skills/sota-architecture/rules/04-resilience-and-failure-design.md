# 04 — Resilience & Failure Design

Rules for surviving the failures that will happen: slow dependencies, dead
dependencies, overload, and your own retries. Resilience is configuration +
code + tests; any leg missing means it doesn't exist.

## 1. Timeouts: every remote call, no exceptions

**Rule:** Every network call (HTTP, DB, cache, DNS, queue publish) has an
explicit timeout. Library defaults are usually infinite or absurd (e.g., many
HTTP clients default to no timeout) — a missing timeout converts a slow
dependency into thread-pool exhaustion and a full outage. Missing timeout on a
critical path is a Critical finding.

**Rule:** Set timeouts from the callee's measured p99 plus margin (e.g., p99 ×
1.5), not folklore. A 30 s timeout on a 50 ms-p99 service doesn't protect
anything; it queues doomed work for 30 s.

**Rule:** Enforce a deadline budget across hops: the caller's total deadline is
distributed down the chain (propagate remaining-deadline in context/headers).
Inner calls whose timeouts sum to more than the outer deadline do useless work
after the client has already given up.

**Rule:** Never set an inner timeout equal to the outer deadline: which one fires
first is a race, and so is the error the caller is shown (measured 2026-12-14, a
socket timeout equal to a thread-join deadline against a stalling stub: 40 calls
split 2 "timed out" to 38 "transport failure"; inner 0.5 s longer: 40 of 40 "timed
out"). Choose the one that decides: inner shorter by a margin when the inner error
is what callers should see, inner longer when the outer label is load-bearing (a
"timed out" verdict), accepting the overrun as bounded useless work.

```text
Client deadline 1000ms
  → gateway (deadline left: 950) → svc A (timeout 400) → svc B (timeout 300)
BAD: A and B each configured 5000ms while the edge gives up at 1000ms.
```

## 2. Retries: bounded, jittered, idempotent-only

**Rule:** Retry only idempotent operations ([rules/03](03-distributed-systems-and-events.md) §2), only on retryable
errors, with **bounded attempts** (at most 3 in total — 2 retries — by default),
**exponential backoff + full jitter**, and a **retry budget** (e.g., retries ≤ 10%
of requests) so retries can't melt a struggling dependency. This section is the
library's one retry policy; other skills point here and add only what their
platform changes.

**Rule:** Classify before retrying. Retryable: connection errors and timeouts,
`408`, `429`, `502`, `503`, `504`. On `429` and `503` honour `Retry-After` when
present (RFC 6585 Section 4, RFC 9110 Section 15.6.4): wait at least that long, whatever the
computed backoff says. A `429` with no `Retry-After` may be a quota rather than a
burst — one provider documents exactly that for its spend cap, which "keeps
failing until access resumes" — so it gets the budget, never an open loop. Every
other `4xx` is final (`400`, `401`, `403`, `404`, `422`: the request fails the
same way again), and `500` is retryable only where the API documents it as
transient. Providers document their own lists and their SDKs differ from this
default ([`sota-llm-engineering` rules/05](../../sota-llm-engineering/rules/05-production-engineering.md) §2) — follow the provider's
documented list for its API. Webhook *delivery* is a different policy, not an
exception to this one: a sender retries a receiver's `4xx` (except `410`) over
days, because the receiver's state changes while the event waits
([`sota-api-design` rules/06](../../sota-api-design/rules/06-webhooks.md) §4).

```text
delay = random(0, min(cap, base * 2^attempt))   # full jitter
```

**Rationale:** Synchronized un-jittered retries create thundering herds; the
dependency recovers, gets hit by the synchronized wave, dies again.

**Rule:** Retry at ONE layer. Client retries × mesh retries × queue redelivery
multiply: 3 layers of 3 attempts = up to 27 calls per request — a self-inflicted
DDoS. Decide which layer owns retries per edge and disable the rest.

**Rule:** Never retry on the user's synchronous critical path more than once;
prefer failing fast and letting the user/job-queue retry. Latency added by
retries must fit the deadline budget (§1).

## 3. Circuit breakers: stop calling the dead

**Rule:** Wrap dependencies that can fail-slow with a circuit breaker: after a
failure-rate threshold, open the circuit (fail instantly), then half-open with
probe requests before closing. Failing fast preserves your threads and gives the
dependency air to recover.

**Rule:** Breakers are per-dependency (and ideally per-endpoint), never global.
One breaker shared across all dependencies means a dead recommendation service
opens the circuit to your payment provider.

**Rule:** Every breaker open/close event is logged and alerted; breaker state is
a dashboard metric. A breaker that silently opens turns "degraded" into
"mysteriously missing data".

**Rule:** Define what happens when the breaker is open *as part of the design*:
fallback value, cached last-known-good, degraded UX, or explicit error. An open
breaker with no defined fallback is just a faster outage.

## 4. Bulkheads: isolate the blast radius

**Rule:** Partition resources per dependency and per workload class: separate
connection pools, thread pools/semaphores, and queue consumers so one slow
dependency or one greedy tenant can't starve everything else.

```text
BAD:  one 100-conn pool shared by /checkout and /export-report
      → slow report queries consume all 100; checkout dies.
GOOD: checkout pool: 60, reports pool: 10, admin: 5 — reports saturate alone.
```

**Rule:** Apply bulkheads at infra level too: critical and batch workloads on
separate node pools / autoscaling groups; noisy-neighbor isolation for
multi-tenant systems ([rules/05](05-scalability-state-and-data.md) §7).

**Rule:** Write down each backing service's connection ceiling and what happens at it.
For every database, cache, broker and upstream API, the service's docs state the most
connections it can open (pool size × replicas at the autoscaler's maximum, not its
average) next to the server's own limit, and the behaviour once the pool is empty: wait
up to a bounded timeout, shed with 503, fail fast, or fall back (§5). Also write how it
recovers. An unwritten answer is still an answer, usually the client library's default
wait (HikariCP blocks `getConnection()` for `connectionTimeout`, 30 s by default, then
throws). The same number of replicas that got you through a load test can exhaust the
server limit when the autoscaler adds more. (OWASP: ASVS 5.0 V13.1.2)

**Rule:** Where one workload-wide failure (bad deploy, poison request, noisy
tenant) is unaffordable, go cell-based: run N complete, independent copies of the
workload (**cells**) that share no state, and map each partition key (tenant,
customer, resource ID) to one cell. The **cell router** is the only shared layer,
so keep it the thinnest possible: key→cell mapping only, no business logic,
horizontally scalable, and serving the other cells when one is unreachable.
**Cap the cell size** at a load you have tested to breaking point (tenants, TPS,
storage) and grow by adding cells, not enlarging them; build cell migration from
day one. **Deploy cell by cell in waves**, halting and rolling back on the first
unhealthy cell. Where requests can go to any of several workers, **shuffle
sharding** assigns each customer a near-unique combination of workers, so one
customer's poison or flood overlaps any other customer on at most part of its
shard. (AWS Well-Architected, "Reducing the Scope of Impact with Cell-Based
Architecture", 2023-09-20; Amazon Builders' Library, "Workload isolation using
shuffle-sharding".)

## 5. Graceful degradation: rank your features

**Rule:** Classify every dependency of each user flow as *required* or
*optional*. Optional-dependency failure degrades (skip recommendations, show
cached prices with a staleness badge, queue the email) — it never 500s the flow.
This classification is a design artifact, reviewed like code.

**Rule:** Fallbacks must be tested under real failure (chaos, §8) and must be
cheap. A fallback that calls another remote service can fail too; a fallback
that recomputes expensively turns partial failure into overload.

**Rule:** Fail closed for security and money (authz unavailable → deny;
fraud-check down → hold the order or apply strict limits). Fail open only for
genuinely optional features — and record the decision per dependency.

**Rule:** A fail-closed control that calls out to something (sanctions or fraud
screening, a policy engine, a revocation or deny list) needs two more things, because
an attacker can make the dependency fail as a way to get in:
- *Watch the failure rate.* Alert when that dependency's error or timeout rate goes
  above its baseline, and do not only alert on "down". A deliberate flood aimed at the
  checker is an attempt to find a fail-open path. During a long outage, circuit-break
  the protected action itself (stop taking agent-initiated payments, say) instead of
  denying one request at a time.
- *Put a limit on how old the reference data can be.* Set a maximum acceptable age for
  the list or ruleset the check reads. Record the version and as-of time used in each
  decision record, and refuse the action when the data is older than the limit. A clean
  result against a stale list is a pass the control never actually gave.
(OWASP: AML Sanctions AI Agent Payments cheat sheet)

## 6. Load shedding and admission control

**Rule:** Decide what you drop *before* you're overloaded. Under saturation,
reject early (HTTP 429/503 + `Retry-After`) at the edge, cheapest-first:
rejecting a request at admission costs microseconds; timing it out after queuing
costs seconds of capacity.

**Rule:** Shed by priority: health checks and payments last; analytics,
prefetch, and crawlers first. Requires a request-priority signal (header,
route class) plumbed to the shedder.

**Rule:** Bound every in-process queue and use deadline-aware queue draining:
if a request has already exceeded its deadline while queued, drop it without
processing. Serving dead requests is how overload becomes collapse (congestion
collapse / metastable failure).

**Rule:** Protect against retry storms after recovery: combine load shedding
with client retry budgets (§2) and slow-start (gradually re-admit traffic).

**Rule:** For flash sales and other limited drops, put a waiting room (virtual queue) in
front of checkout. Admit people from it **at random** among everyone who joined before
the opening time, not first-come-first-served. With FIFO, a bot that reacts in
milliseconds wins every slot, while random order leaves no edge in speed. Bind each
queue token to the session and the authenticated identity, so a token cannot be passed to
another client or farmed in bulk, and pair the queue with per-account purchase limits and
a cart hold that expires. (OWASP: Bot Management and Anti-Automation cheat sheet)

## 7. Health checks: liveness ≠ readiness ≠ dependency health

**Rule:** Implement both: **liveness** ("process is not wedged" — never checks
dependencies) and **readiness** ("can serve traffic now" — may check critical
local state, warm caches, config loaded). A liveness probe that pings the
database restarts every replica when the DB blips — converting a dependency
outage into a fleet restart. That's a Critical finding.

**Rule:** Readiness should reflect *this instance's* ability to serve, not
shared dependencies' health: if all replicas mark unready when the DB is down,
you remove all capacity and serve connection errors instead of useful 503s with
degradation. Prefer degrading (§5) over going unready for shared-dependency
failure.

**Rule:** Health endpoints are cheap (<10 ms, no fan-out), unauthenticated only
on internal interfaces, and exempt from load shedding.

## 8. Test failure on purpose (chaos engineering)

**Rule:** Resilience claims require evidence. Regularly and deliberately inject:
dependency latency (+500 ms), dependency errors (10% 503s), instance kills, AZ
loss, and full dependency outage — in staging always, in production once SLOs
and rollback are in place. Verify SLOs hold and fallbacks fire. Untested
fallbacks fail when needed; this is the most reliable finding in chaos history.

**Rule:** Start with game days (hypothesis → inject → observe → fix), automate
the validated experiments into a recurring suite (fitness functions, [rules/01](01-architecture-styles-and-decisions.md)
§5). Every incident's failure mode becomes a permanent chaos experiment.

**Rule:** Define SLOs (availability, latency) per critical user journey with
error budgets. Chaos results, degradation policies, and shedding priorities all
derive from SLOs; without SLOs, "resilient" is an opinion.

## 9. Recovery and operability

**Rule:** Design for fast rollback over fast fix: every deploy is reversible in
minutes (previous artifact kept warm), schema changes are expand/contract so
code rollback never requires schema rollback.

**Rule:** Make restarts safe and boring: graceful shutdown (stop accepting,
drain in-flight within deadline, then exit), startup that tolerates dependency
unavailability (retry with backoff, don't crash-loop the fleet), and idempotent
startup migrations guarded by locks.

**Rule:** Avoid synchronized fleet behavior: jitter cron jobs, cache TTLs, and
token refreshes. Thousands of instances doing anything at the same second is a
self-inflicted spike (cache stampede: use TTL jitter + request coalescing /
single-flight).

## 10. Rate limiting: protect yourself and your dependencies

**Rule:** Rate-limit at every trust boundary: per-client at the public edge
(token bucket, keyed by API key/user, with `429 + Retry-After` and documented
limits), per-tenant inside pooled systems ([rules/05](05-scalability-state-and-data.md) §7), and *outbound* toward
third parties whose limits you must respect — a client-side limiter beats
discovering their limit via a ban.

**Rule:** Prefer adaptive concurrency limits (AIMD/gradient on observed latency)
over fixed RPS numbers for internal hops; fixed numbers go stale the week after
the next deploy changes the cost per request.

**Rule:** Burst handling is a policy decision: token bucket (allows bursts) for
user-facing APIs, leaky bucket / shaping for downstream protection. Pick per
edge and write it down.

**Rule:** An outbound limiter that pauses for `Retry-After` (§2) empties its bucket
when the pause starts. Otherwise the tokens it holds go out as one burst the moment
the pause ends, at the server that just asked you to slow down. Its wait must also
make progress: a refill computed as `(now - last) * rate` can leave the bucket just
under one token, and the remaining wait then falls below the clock's float
resolution, so `now + wait == now`. Against an injected clock the loop never
advances; against a real one it spins until the clock moves on (reasoned, not
measured; the injected case measured 2026-12-16, a clock near t = 1000 s: 9,985
of 20,000 random starts stuck). Give the wait a floor (e.g. 1 ms) or accept a
token within a small tolerance, and test the limiter with an injected clock,
where a spin shows as a hang instead of a hot CPU.

## 11. Hedging and tail-latency control

**Rule:** For idempotent reads with bad tail latency, consider hedged requests:
send a second attempt after the p95 mark, take the first response, cancel the
loser. Cap hedging (≤5% extra load) and never hedge writes or non-idempotent
calls.

**Rule:** Attack tail latency at the source before hedging: eliminate
synchronized pauses (GC tuning, connection re-establishment storms), avoid
cross-AZ hops on hot paths, and precompute/coalesce instead of fanning out.
Hedging is a patch over variance, not a substitute for removing it.

## 12. Failure-mode analysis as a design step

**Rule:** For every critical flow, run a lightweight FMEA before launch: list
each dependency hop; for each, ask "what happens if it's slow / erroring /
returning garbage?"; record the designed response (timeout value, retry policy,
breaker, fallback, shed, alert). The output is a table in the design doc;
gaps in the table are gaps in the system.

```text
Checkout flow — failure table (excerpt)
dep          slow                 down                    garbage
payments     timeout 2s, 1 retry  breaker→ hold order,    schema-validate,
             then hold-order      notify user, alert      reject + alert
inventory    timeout 300ms        fallback: optimistic    treat as down
             no retry             reserve, reconcile async
recs         timeout 150ms        skip section            skip section
```

**Rule:** Classify dependencies into tiers (T0: flow fails without it; T1:
degrade; T2: invisible loss) and let the tier dictate the minimum machinery:
T0 = timeout + breaker + tested fallback-or-fail-closed + page; T2 = timeout +
silent skip + ticket-level alert.

## 13. Disaster recovery is resilience at the largest blast radius

**Rule:** Define RTO/RPO per datastore *with the business*, then verify the
architecture delivers it: backup restore is **tested by actually restoring**
on a schedule (an unrestored backup is a hope, not a backup), and cross-region
posture (backup-restore / pilot-light / active-passive / active-active) is an
ADR with cost attached.

**Rule:** Active-active across regions is a Type 1 decision that drags
consistency design with it (conflict resolution, data residency, ID generation).
Don't back into it via "we just added a second region for latency".

## Audit checklist

- [ ] Does every remote call (HTTP, DB, cache, queue) have an explicit timeout? Grep for client construction sites and verify. (§1)
- [ ] Are timeouts derived from measured callee latency, and do nested timeouts fit within the edge deadline, none equal to the deadline around it (the reported error is then a race)? (§1)
- [ ] Are retries bounded, jittered, restricted to idempotent operations and retryable errors, and owned by exactly one layer per edge? Is the user's synchronous critical path retried at most once? (§2)
- [ ] Is there a retry budget or equivalent guard against retry storms? (§2)
- [ ] Are circuit breakers per-dependency, with alerting on state change and a defined fallback per open circuit? (§3)
- [ ] Are connection/thread pools bulkheaded per dependency and per workload class (§4), or is there one shared pool?
- [ ] Where a workload-wide failure is unaffordable: is the system split into cells behind a router with no business logic, is each cell capped at a tested size, and do deploys roll out cell by cell with automatic halt? A single shared stack serving every tenant, or a router that calls business services, is a finding (§4).
- [ ] Is each dependency of each critical flow classified required/optional (§5), with degradation behavior implemented and tested?
- [ ] Do security- and money-touching paths fail closed (§5)?
- [ ] **Fail-closed checkers are watched and time-bounded (§5), High:** each external control dependency (screening, policy engine, deny list) has an error-rate alert, a circuit-break of the protected action for long outages, a maximum reference-data age that is enforced, and a version/as-of field in every decision record. Probe: find the decision records that name neither a version nor an as-of time on the same line with `grep -rnE -i '(screening|sanction|policy|fraud)[a-z_]*(result|decision|record|receipt)[[:space:]]*[=(]' . | grep -viE '^[^:]+:[0-9]+:.*(version|as_?of)'` (a record built across several lines still needs reading). A record with neither cannot show the data was fresh.
- [ ] **Connection ceilings are documented per backing service (§4), Medium:** list the pool settings with `grep -rnE -i '(maximumPoolSize|SetMaxOpenConns|max_?pool_?size|pool_?size|max_?connections)' .` (it lists every pool setting; each hit is read, not a finding) and, for each, find the doc that states pool × max replicas against the server limit and the at-limit behaviour. A pool with no such doc is a finding. It is High if pool × max replicas is already above the server's limit.
- [ ] **Limited drops use randomised, identity-bound admission (§6), Medium:** a waiting room admits at random and its tokens are bound to session and identity. Probe for FIFO ticketing: `grep -rnE -i '(queue|waiting|wait)[_-]?(position|pos|ticket|number)([^=]*=[^=]*(incr|nextval|[+][+])|[[:space:]]*([+]=[[:space:]]*1|[+][+]))' .` Any hit on a scarce-inventory flow is a finding.
- [ ] Is there admission control / load shedding (§6) with priority ordering, bounded queues, and deadline-aware dropping?
- [ ] Do liveness probes avoid dependency checks? Does readiness avoid mass-unready on shared-dependency failure? Are health endpoints cheap (<10 ms, no fan-out), unauthenticated only on internal interfaces, and exempt from load shedding? (§7)
- [ ] Are SLOs defined per user journey, and are chaos experiments (latency, errors, instance/AZ kill) run on a schedule with results tracked? Has each incident's failure mode become a permanent chaos experiment? (§8)
- [ ] Can every service roll back in minutes, shut down gracefully, and start while its dependencies are down? Are schema changes expand/contract so a code rollback never needs a schema rollback, and are startup migrations idempotent and lock-guarded? (§9)
- [ ] Are cache TTLs/crons jittered, and is stampede protection (single-flight) in place for hot keys? (§9)
- [ ] Is rate limiting present at the public edge (per client), per tenant internally, and outbound toward third-party limits? Do internal hops use adaptive concurrency limits rather than fixed RPS, and is the burst policy (token vs leaky bucket) written down per edge? (§10)
- [ ] Does an outbound limiter empty its bucket when a `Retry-After` pause starts, and does its wait have a floor or tolerance, so that a remainder below the clock's resolution cannot spin? Is it tested with an injected clock? (§10)
- [ ] Is hedging, if used, restricted to idempotent reads with a load cap? (§11)
- [ ] Does each critical flow have a failure-mode table (slow/down/garbage per dependency) with designed responses, and are dependencies tiered T0/T1/T2? Does every T0 dependency have at least timeout + breaker + tested fallback-or-fail-closed + page? (§12)
- [ ] Are RTO/RPO defined per datastore, backups restore-tested on a schedule, and the cross-region posture an explicit ADR? Is any active-active multi-region setup backed by its own Type 1 ADR covering conflict resolution, residency and ID generation? (§13)
