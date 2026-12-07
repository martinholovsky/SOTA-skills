# 08 — SurrealDB & Multi-Model

Scope: building on or auditing SurrealDB (document + graph + record-link
multi-model). Engine-choice discipline from file 01 still applies: SurrealDB
as primary store is a documented decision, not a default. The security
baseline of file 06 (least privilege, TLS, credentials, PII, retention)
applies in full; this file maps it onto SurrealDB's mechanisms.

## 1. Version & auth model

### Rule: Know which version line you run; the auth model changed at 2.0.
- Run the latest stable release (verify at
  https://github.com/surrealdb/surrealdb/releases when you pin). Pin and track
  your major line — auth and index syntax differ across major versions.
- Since v2.0.0, authentication is defined with **`DEFINE ACCESS`**, which
  replaced the older `DEFINE SCOPE`. Any code, docs, or AI-generated snippets
  using `DEFINE SCOPE`/`scope auth` are pre-2.0 and must not be cargo-culted
  into a 2.x/3.x deployment.
- `DEFINE ACCESS @name ON [ROOT | NAMESPACE | DATABASE] TYPE [JWT | RECORD |
  BEARER]` — `RECORD` access is the end-user path (custom `SIGNUP`/`SIGNIN`
  logic, record users subject to `PERMISSIONS`); `JWT` trusts tokens from an
  external issuer; `BEARER` issues grants for system/record users.

### Rule: Token and session lifetimes are explicit, short, and validated.
- Set `DURATION FOR TOKEN` (short — minutes) and `DURATION FOR SESSION`
  (bounded — hours, not "none") on every access method. Unbounded sessions
  on a record access method: HIGH.
- Use the `AUTHENTICATE` clause for extra checks at auth time (e.g. account
  not disabled, email verified) — `THROW` on failure. Signin logic that only
  checks password equality and never re-checks account state leaves revoked
  users live until token expiry.
- `TYPE JWT` access: pin the algorithm and verification key/issuer per the
  current docs; never accept unsigned or `alg`-confusable tokens. Inside
  permissions, `$token` exposes claims and `$auth` the authenticated record
  user — authorize on `$auth`/record state, not on client-controllable claims
  you don't verify.

## 2. Least-privilege system users

### Rule: The application never connects as root or OWNER — one scoped system user per service.
SurrealDB system users (`DEFINE USER ... ON [ROOT | NAMESPACE | DATABASE]
ROLES OWNER | EDITOR | VIEWER`) are the analogue of file 06's roles:
- The root user from `surreal start --user/--pass` is for bootstrap and
  break-glass only. An app holding root credentials: CRITICAL — root bypasses
  all namespace/database boundaries and table `PERMISSIONS`.
- System users at ROOT/NAMESPACE/DATABASE level **bypass record-level
  `PERMISSIONS`** at their level and below — so services that should be
  subject to per-record authz must authenticate as record users (via
  `DEFINE ACCESS ... TYPE RECORD`), not system users.
- Where a service does need a system user (migrations, admin jobs): scope it
  `ON DATABASE`, lowest sufficient role (`VIEWER` for read-only consumers,
  `EDITOR` for data without IAM rights; `OWNER` only for the migration/
  bootstrap path — it can edit users and access methods). One user per
  service, credentials from the secret manager (see **[sota-secrets-management](../../sota-secrets-management/SKILL.md)**),
  rotated without redeploy.

## 3. Parameterized SurrealQL

### Rule: All SurrealQL goes through bound $parameters — never string-built queries, except an allow-listed `count()` on 3.x (below).
```js
// Correct: value bound server-side
db.query("SELECT * FROM article WHERE status INSIDE $status AND author = $auth.id",
         { status: ["live"] });
// WRONG (SurrealQL injection): "SELECT * FROM article WHERE title = '" + input + "'"
```
- Every SDK supports named `$param` bindings; string interpolation into a
  query is injection, same severity as SQL injection (file 06) — and worse if
  the connection is a system user (full DDL like `REMOVE TABLE` is in-band).
- Protected parameters `$auth`, `$token`, `$session`, `$access` are set by
  the server and cannot be overwritten — build permissions on them.
- Record IDs from user input: bind them too (`type::record($table, $id)` on 3.x —
  renamed from 2.x's `type::thing`, a parse error since 3.0.0 — or an id bound as a
  record value, not a string: next bullet), and whitelist table names — identifiers can't be bound,
  same rule as dynamic SQL identifiers in file 06.
- **Bind the id in the form that keeps the index.** JSON has no record type, so over
  a JSON transport (HTTP `/rpc`, `/sql`) a bound id arrives as a **string**. Compared
  with an indexed record field, `out = $p`, `out = <record> $p`, `out =
  type::record($p)` and even `WITH INDEX … WHERE out = $p` all plan a **`TableScan`**,
  while `out = type::record($table, $id)` (both parts bound) plans **`IndexScan`**,
  as do a literal and a `LET $p = table:id` record. Plans measured 2026-11-15 on
  3.2.6, 3.3.5 and 4.0.1, 60,000 edges; scans took 68–85 ms on 3.x and 77–119 ms on
  4.0.1, the two-argument form 4.2–7.6 ms. The rows match either
  way, so only `EXPLAIN` shows it (§8). For a **lookup**, do not "fix" it by inlining
  the id: use the two-argument form. Whether a typed record id from an SDK's CBOR
  transport keeps the index was **not measured** here: EXPLAIN it before relying on it.
- **A bound string that parses as a UUID arrives as a `uuid`.** Over JSON `/rpc`,
  `type::of($v)` on a plain string such as `"639f1c2e-…"` returns `uuid` on 3.2.6, 3.3.5 and
  4.0.1 alike (measured 2026-11-18). So writing it into a `TYPE string` field errors
  (*"Expected `string` but found `u'…'`"*), and `value = $v` against the stored string plans
  an `IndexScan` on a uuid key and **returns no rows**, silently. Write `<string> $v`; for an
  indexed lookup cast once, `LET $s = <string> $v; … WHERE value = $s`, which keeps the
  `IndexScan` (the inline `= <string> $v` planned a `TableScan` on 3.x; 4.0.1 kept the index).
  Likewise `<array<string>> $v` errors on `NULL` (a Go nil slice) on all three: write
  `<array<string>> ($v ?? [])`. Field-reported as a 3.2→3.3 upgrade break; all three behaviours
  were identical on 3.2.6 and 3.3.5, so that break had another trigger (not reproduced).
- **A bound string shaped like a record id arrives as a record, and on 3.x the rest of it is
  dropped.** Over JSON `/rpc` on 3.2.6 and 3.3.5, `"Targeting: Focused on SAP"` arrives as the
  record `Targeting:Focused` and `"foo:bar baz"` as `foo:bar`, at any depth inside a bound
  object or array. 4.0.1 keeps those intact, but on all three a string that is *wholly*
  `ident:key` still becomes a record, and loses characters where the key normalises:
  `"T1059:001"` arrives as `T1059:1`, `"a: b"` as `a:b` (measured 2026-12-07). An ISO-8601 timestamp string arrives as a `datetime` on 3.3.5 and
  4.0.1. Nothing errors on a schemaless field, which stores the record; a `TYPE string` field
  and the `string::*` functions do error (*"Expected `string` but found `a:b`"*), and on 3.x
  `title = $v` against the stored string plans an `IndexScan` on the record and **returns no
  rows**. `<string> $v` does not bring the dropped text back. URLs, `C:\` paths, `1:2`,
  `a-b:c` and `ns::fn` stayed strings, and vars sent to `/sql` as query parameters were not
  converted. Field-reported on a 3.3.5 production store: hundreds of extracted quotes, titles
  and subjects truncated with no write-time error. **Bind free text base64-encoded and decode
  it in SQL** — `<string> encoding::base64::decode($v_b64)` — and an object as
  `encoding::json::decode(<string> encoding::base64::decode($v_b64))`, which round-tripped
  nested strings, `null` and 2^53+1 on all three. For an indexed comparand decode in a `LET`
  first: on 3.x the inline decode planned a `TableScan` for both `=` and FULLTEXT `@@`, while
  the `LET` kept `IndexScan` / `FullTextScan` (4.0.1 kept both). Binding is still mandatory,
  for injection; the encoding is what keeps the value a string. Whether an SDK's CBOR
  transport converts was **not measured**.
- **A count is the exception on 3.x: no bound form keeps `IndexCountScan`.** `SELECT
  count() … WHERE f = <literal> GROUP ALL` plans `IndexCountScan`, which counts index
  keys. On 3.2.6 and 3.3.5 every bound form plans `Aggregate > IndexScan` or `> TableScan`,
  which **fetches every matching row** to count it: `$v`, the two-argument
  `type::record($table, $id)` above, `<string> $v`, a `LET` copy, and a bound **integer**
  too, so this is not the JSON string problem. A range keeps it (`n > 39990`), but
  adding `n != NONE AND` loses it. 4.0.1 keeps `IndexCountScan` for all of these.
  Measured 2026-11-16 over `/rpc`; the counts agreed in every form whose value was read. Field-reported on a
  production 3.2.6: the bound count took 8.09 s against 2.76 s, and it planned through a
  different index that returned 139,863 rows against 189,042 (not reproduced here). On
  3.x, either upgrade or inline the value through an **allow-list builder**: a fixed enum
  or a strict charset (`^[A-Za-z0-9_.:-]{1,64}$` inside quotes for a string;
  alphanumeric only for an unquoted record key, where `-` would parse as minus). Bind
  anything that fails it, and never take an identifier from input. That is the one sanctioned string-built query, and it needs tests
  with hostile values. EXPLAIN every count over a large table.

## 4. Schema enforcement

### Rule: SCHEMAFULL + typed fields + ASSERT for anything integrity-critical.
`SCHEMALESS` is acceptable for genuinely open-shaped data (ingest buffers,
flexible metadata) — never for money, auth, tenancy, or anything another rule
depends on.
```surql
DEFINE TABLE order SCHEMAFULL
  PERMISSIONS
    FOR select, update WHERE customer = $auth.id
    FOR create WHERE customer = $auth.id
    FOR delete NONE;
DEFINE FIELD customer  ON order TYPE record<customer>;
DEFINE FIELD total     ON order TYPE decimal ASSERT $value >= 0dec;
DEFINE FIELD status    ON order TYPE string
  ASSERT $value INSIDE ["pending", "paid", "shipped", "cancelled"];
DEFINE FIELD created_at ON order TYPE datetime DEFAULT time::now() READONLY;
```
- `SCHEMAFULL` rejects undefined fields; on `SCHEMALESS` tables, defined
  fields still enforce their `TYPE`/`ASSERT` — so at minimum define and
  constrain the critical fields even on schemaless tables.
- `TYPE record<other_table>` is your referential typing; SurrealDB does not
  enforce cross-record existence like a SQL FK by default — add `ASSERT` /
  application checks or events where orphan links would corrupt logic, and
  audit for dangling record links in reconciliation jobs.
- `READONLY` for immutable fields (created_at, ledger amounts);
  `VALUE`/`DEFAULT` for server-computed fields so clients can't supply them.

## 5. Record-level permissions

### Rule: Deny-by-default is the platform default — keep it that way and write explicit FOR clauses.
- Tables without a `PERMISSIONS` clause default to `PERMISSIONS NONE` for
  record users. Audit for blanket `PERMISSIONS FULL` — it's the SurrealDB
  equivalent of disabling RLS (file 06): HIGH on any table holding user data.
- Write all four verbs deliberately: `FOR select / create / update / delete`,
  each `WHERE`-scoped to `$auth` (ownership/tenancy). A `select` rule without
  matching `create`/`update` rules is the `USING`-without-`WITH CHECK`
  mistake from file 06 — users may write rows they couldn't read.
- Field-level `PERMISSIONS` on `DEFINE FIELD` for column-grade secrets
  (e.g. internal flags, PII fields readable only by the owner).
- Remember the bypass: permissions bind **record users only**; system users
  and root skip them. The cross-tenant leak test from file 01/06 applies —
  authenticate as two record users in CI and prove isolation, exercising the
  shapes that have actually bypassed permissions: graph-edge and reference
  traversals, indexed `ORDER BY` on restricted fields, and `LIVE SELECT`
  results — not just direct `SELECT`s.
- Permission enforcement has a **patch floor** — bypasses recur, so track the
  advisory feed for your line. Known floors: **CVE-2025-11060** (LIVE query
  results exposed unpermitted data; fixed in 2.1.9 / 2.2.8 / 2.3.8 /
  3.0.0-alpha.8); the **3.1.5 batch (June 2026)** — field-level SELECT
  permissions bypassed via graph/reference traversals, indexed-ORDER-BY
  ordering leak on restricted fields, deep-operator-chain DoS, and a High
  arbitrary file read via `DEFINE ANALYZER mapper()` (GHSA-cc8f-fcx3-gpjr);
  the **3.2.0 batch (July 2026)** — High custom-API namespace/database scope
  override (GHSA-848m-r628-vrxw), writes inside a `PERMISSIONS` clause
  bypassing table permissions (GHSA-66r2-5gwj-gxm2), and SSRF via a JWKS
  host resolving to a private IP (GHSA-5x4x-2946-qr67). On 3.x, run ≥ 3.2.0
  on **every** deployment — the PERMISSIONS and JWKS fixes apply whether or
  not custom API routes exist. Feed:
  `gh api --paginate 'repos/surrealdb/surrealdb/security-advisories?per_page=100'`
  (the unpaginated default returns one page of 30).
- **2.x floor: ≥ 2.6.1** — a High confused-deputy privilege escalation via
  future fields and functions (GHSA-3v2x-9xcv-2v2v, fixed in 2.5.0) and a
  scripting-memory DoS (GHSA-xx7m-69ff-9crp, fixed in 2.6.1); older lines
  also miss the critical server takeover via SurrealQL injection on backup
  import (GHSA-ccj3-5p93-8p42, fixed in 2.0.5 / 2.1.5 / 2.2.2). Prefer the
  newest 2.6.x — but treat 2.x as **no longer receiving fixes**: as of
  2026-09-26 its last release is 2.6.5 (2026-03-24), and the 3.1.0 Highs
  (GHSA-5qfp-32cf-69jh, GHSA-4vgr-h27g-cf9p, GHSA-wjjj-24cx-f28g) and the
  3.2.0 batch have ranges (`< 3.1.0`, `< 3.2.0`) that include all of 2.x and
  name no 2.x patch.
  Plan the 3.x move — `type::thing` became `type::record`, among other
  breaking changes.

## 6. Capabilities hardening

### Rule: Run the server deny-by-default; allow-list only the capabilities you use.
SurrealDB has runtime capability flags; most are denied by default but
**functions are allowed by default**, and denies beat allows at equal
specificity:
```sh
surreal start --deny-all \
  --allow-funcs "array,string,time,math,type,crypto::argon2" \
  --deny-guests          # no unauthenticated queries
# scripting stays denied: embedded JS (--allow-scripting) is an RCE-adjacent
# surface — enable only with a written reason.
# outbound network from queries (--allow-net) stays denied, or allow-list
# exact hosts: --allow-net api.internal:443
```
- `--allow-all` in production: HIGH. `--allow-guests` on a database with any
  non-public data: CRITICAL. `--allow-scripting` without a documented need:
  HIGH.
- `--allow-net` is SSRF-from-the-database; if queries must call out, pin
  exact targets. Flag names and defaults evolve — verify the current
  capabilities page for your version when auditing.
- Query file access is deny-by-default since 3.1.5: with no
  `SURREAL_FILE_ALLOWLIST` configured, every path is denied. Pre-3.1.5 an
  empty allowlist meant *no* restriction — the arbitrary-file-read vector of
  GHSA-cc8f-fcx3-gpjr. Leave the allowlist unset unless queries genuinely
  need files, then pin exact directories.

## 7. Network exposure & TLS

### Rule: Never publicly reachable; TLS everywhere; credentials from the secret manager.
- Bind to private interfaces only; reachable solely from app networks. A
  publicly listening SurrealDB — even with auth — is HIGH (same stance as
  Postgres/Redis in file 06).
- TLS for all client traffic: terminate at the server (verify current cert
  flags in the docs for your version) or front with a TLS proxy on a private
  network; never send root/system credentials or tokens over cleartext.
- Root/system/user credentials, JWT signing keys: secret manager, per-service,
  rotatable — full doctrine in **[sota-secrets-management](../../sota-secrets-management/SKILL.md)**. No `--pass` values
  in compose files, shell history, or CI logs.

## 8. Indexes & query planner

### Rule: Same discipline as file 03 — every production query has a known index; EXPLAIN it.
- `DEFINE INDEX` types: standard, `UNIQUE` (uniqueness is a constraint here,
  same as file 01 — enforce in the DB, not the app), composite, count
  indexes, `FULLTEXT ANALYZER` (3.x name; `SEARCH ANALYZER` pre-3.0) with
  BM25, and vector indexes (`HNSW` with `M`/`EFC` tuning; `DISKANN` from
  3.1 for larger-than-RAM sets; brute force for small/exact). Vector rules
  from file 07 (recall measurement, model versioning) apply unchanged.
- Build indexes on live tables with `CONCURRENTLY`; monitor via
  `INFO FOR INDEX`. **On a large table under heavy write load, plan a drained window or
  build on a new table instead:** field-reported on a 3.2.x TiKV deployment, a `CONCURRENTLY`
  build wedged writes to the indexed field (25 s, against 25 ms for another field) and could
  not be recovered in place; from 3.2.0 a node resumes a stranded build every
  `--index-build-resume-interval` (default `30s`, `0` disables; read from `surreal start
  --help` on 3.2.0–4.0.1, absent on 3.1.0), which in that report looped OOM kills across
  replicas, and `REMOVE INDEX` of the unfinished build deleted its queue in one transaction
  and itself ran out of memory. **Not reproduced here:** on the in-memory engine, 3.3.5,
  300k rows, writes to the indexed field during the build took 29–71 ms against a
  31 ms baseline (2026-12-07). Treat it as a storage-engine-dependent risk to rehearse
  on a copy, not a measured fact.
- Verify usage with `EXPLAIN` / `EXPLAIN FULL` on hot paths. **The plan vocabulary
  depends on the statement and the version.** On 3.2.6 and 3.3.5 a `SELECT` reports
  `IndexScan` / `TableScan`, while an `UPDATE` reports `Iterate Index` / `Iterate
  Table`; on 4.0.1 both report `IndexScan` (measured 2026-11-15). A check that greps
  for one word reads the other as "no index". EXPLAIN the statement with the
  transport and bind form the application uses (§3).
- **3.x `UPDATE` scans where the same `SELECT` does not.** `UPDATE t SET … WHERE key
  = 'k' AND (a != 1 OR b != 2)` iterates the whole table on 3.2.6 and 3.3.5, with
  every value literal, while `key = 'k' AND a != 1` and the equivalent `SELECT`
  use the index. `UPDATE (SELECT VALUE id FROM t WHERE key = $k LIMIT 1) SET …
  WHERE …` does not scan. 4.0.1 indexes both forms (measured 2026-11-15, 60,000 rows).

## 9. Multi-model modeling

### Rule: Embed what's read together; reference what's shared; use edges for relationships you query both ways.
- **Embed** (nested objects/arrays on the record) data owned by and read with
  the parent: order line items, address snapshots. One read, no joins,
  schema-enforceable via nested `DEFINE FIELD`.
- **Reference** (`TYPE record<t>` links) shared or independently mutated
  data: customer ← orders, product catalogs. Record links traverse without
  explicit joins (`order.customer.name`) — fetch depth deliberately, not `*`
  expansion everywhere.
- **Graph edges** (`RELATE user->purchased->product`, edge tables with their
  own fields/permissions) when the relationship itself carries data or you
  traverse both directions. Edge tables get the same SCHEMAFULL/PERMISSIONS
  treatment as ordinary tables — they're rows, and they leak like rows.
- Don't model everything as a graph because the engine can: the file 01
  modeling questions (access patterns first) still decide the shape.

## 10. Backups

### Rule: A SurrealDB you can't restore is file 05's "backup that isn't" — rehearse both layers.
- Logical: `surreal export` produces a `.surql` script (scope what's included:
  records, accesses, users, functions). Note the emitted `OPTION IMPORT`
  line — it disables events and table views on import (required by
  `surreal import` since SurrealDB 3.0.4); that's correct for restores, but
  means imports don't re-fire events.
- Storage-engine level: snapshot/back up the underlying datastore per your
  deployment (embedded RocksDB file copies only when consistent, or the
  backing TiKV/FoundationDB cluster's native backup) — verify the supported
  procedure for your storage engine in the current docs.
- Schedule both, encrypt them, store keys separately, and rehearse restores
  with RPO/RTO stated (file 05 discipline). Exports contain your data AND
  your access definitions — treat the files as secrets.

## Audit checklist

- [ ] Version line known and pinned; no pre-2.0 `DEFINE SCOPE` syntax in
      migrations/docs; version meets the advisory patch floor re-read from
      the feed — 3.x: ≥ 3.2.0 on every deployment; 2.x: ≥ 2.6.1 AND flagged
      as no longer receiving fixes, with a dated plan to move to 3.x (§1, §5).
- [ ] Auth via `DEFINE ACCESS` (RECORD for end users); `DURATION FOR TOKEN`
      and `FOR SESSION` short and explicit; `AUTHENTICATE` re-checks account
      state; JWT access methods pin algorithm/keys; permissions authorize on
      `$auth`/record state, not unverified `$token` claims (§1).
- [ ] App never connects as root/OWNER; per-service system users scoped
      `ON DATABASE` with lowest role; services needing record-level authz use
      record users; credentials from secret manager, rotatable (§2).
- [ ] All queries use bound `$params`; no string-built SurrealQL anywhere
      (grep SDK call sites for interpolation); record IDs from input bound
      (`type::record($table, $id)`, not a string `$id` compared with a record
      field, which scans); dynamic identifiers whitelisted (§3). The one
      exception is a `count() … GROUP ALL` on 3.x: it EXPLAINs as
      `IndexCountScan`, and any inlined value passes an allow-list builder
      that has hostile-value tests (§3).
- [ ] Values that can look like a UUID are cast before a string field sees them
      (`<string> $v`; a `LET` copy for an indexed lookup), and array casts of a
      nullable parameter default it: `grep -rnE '<array<[a-z]+>>[[:space:]]*\$[A-Za-z_]' --include='*.go' --include='*.ts' --include='*.py' .` (§3).
- [ ] Free text, string arrays and objects bound over JSON `/rpc` travel base64-encoded and
      are decoded in SQL (a `LET` copy for an indexed comparand); a test binds `"a: b"` and
      `"x: y z"` and asserts `type::of` is `string` and the text round-trips (§3).
- [ ] Integrity-critical tables SCHEMAFULL with TYPE/ASSERT/READONLY fields;
      record links checked for orphans where it matters; no untyped critical
      fields on SCHEMALESS tables; server-computed fields use `VALUE`/`DEFAULT`
      so clients cannot supply them (§4).
- [ ] No `PERMISSIONS FULL` on user-data tables; all four verbs scoped to
      `$auth`; field-level permissions on sensitive fields; cross-tenant leak
      test in CI covers LIVE queries, graph/reference traversals, and indexed
      ORDER BY on restricted fields (§5).
- [ ] Server runs deny-by-default capabilities: no `--allow-all`, no
      `--allow-guests`, scripting denied, functions and outbound net
      allow-listed; `SURREAL_FILE_ALLOWLIST` unset or pinned to exact
      directories; flags re-verified against current docs (§6).
- [ ] Not publicly reachable; TLS on all client connections; no credentials
      in compose files/CI logs; system credentials and JWT signing keys from
      the secret manager, per service and rotatable (§7).
- [ ] Hot-path queries EXPLAIN-verified in the application's own bind form
      (`IndexScan`, or `Iterate Index` for a 3.x `UPDATE`); 3.x `UPDATE`s whose
      `WHERE` adds an `OR` group drive from an indexed subselect; uniqueness via
      UNIQUE indexes; index builds on live tables use CONCURRENTLY, and on a large
      hot table are rehearsed on a copy first (resume interval known); vector
      indexes follow file 07 rules (§8).
- [ ] Modeling: embed/reference/edge choices match access patterns; edge
      tables have schema + permissions; record-link fetch depth deliberate, not
      `*` expansion everywhere (§9).
- [ ] Both `surreal export` and storage-engine backups scheduled, encrypted,
      restore-rehearsed with RPO/RTO stated; keys stored apart from the backups;
      export files handled as secrets (§10).
