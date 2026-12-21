# 01 — Secret Lifecycle & Workload Identity

Scope: generation, distribution, storage policy, rotation, revocation, expiry; replacing static
secrets with workload identity (OIDC federation, SPIFFE/SPIRE, cloud IAM roles, GitHub Actions
OIDC). Read this before creating any new credential.

## 1. Generation

**Use a CSPRNG. Always.** `secrets` (Python), `crypto.randomBytes` (Node), `crypto/rand` (Go),
`SecureRandom` (Java/Ruby), `openssl rand`. Never `random`, `Math.random()`, `rand()`,
timestamps, PIDs, or hashes of any of those — they are predictable and recoverable.

**Entropy floor: 256 bits (32 random bytes) for opaque tokens** (API keys, session secrets,
webhook signing secrets, HMAC keys). 128 bits is the absolute minimum for short-lived,
rate-limited tokens; default to 256 because the cost is zero. Encode with base64url or hex —
length on the wire is irrelevant; entropy before encoding is what counts.

**UUIDv4 is not a secret.** It has 122 bits of randomness but many generators are not
cryptographically seeded, and UUIDs leak into logs/URLs by convention. Use a real random token.

```python
# BAD — predictable, low entropy, leaks intent into the value
api_key = hashlib.md5(f"{user_id}{time.time()}".encode()).hexdigest()
reset_token = str(uuid.uuid4())

# GOOD — 256-bit CSPRNG token, with an identifiable prefix for scanners
api_key = "myapp_sk_" + secrets.token_urlsafe(32)
reset_token = secrets.token_urlsafe(32)
```

**Prefix your own tokens** (`myapp_sk_`, `myapp_pat_`): prefixes enable secret scanners
(gitleaks, GitHub secret scanning partner program) to detect leaks of *your* credentials, and
make audit greps trivial. The prefix carries zero entropy cost.

**Asymmetric keys: choose by how long the key stays trusted** ([`sota-code-security` rules/24](../../sota-code-security/rules/24-post-quantum-migration.md) §1).
Rotated within months: Ed25519, or ECDSA P-256 where Ed25519 is unsupported (JWT: [rules/05](05-credential-types.md) §6).
Trusted for years (CA, release and artifact signing, firmware): ML-DSA where every verifier supports it,
else ECDSA P-384 or RSA ≥3072. Record the retirement date with the key; without one it is long-lived.
Generate keys *where they will live* (HSM, KMS, TPM, target host) so the private key never
transits — `aws kms create-key`, `ssh-keygen` on the client, CSR-based TLS issuance. A private
key that was ever in a chat, email, or ticket is compromised.

**Human passwords are not machine secrets.** Machine-to-machine credentials are never
human-memorable strings. If a human must create a shared secret (rare), generate it with a
password manager at ≥24 random characters.

## 2. Distribution

**Secrets move through exactly one channel: the secret store.** Producer writes to
Vault/cloud secret manager; consumer reads from it with its own identity. Never distribute via
Slack, email, tickets, wikis, READMEs, or "I'll paste it in the PR comment." Any secret that
traversed such a channel is leaked — rotate it.

**Bootstrap (the "secret zero" problem):** the credential that lets a workload reach the secret
store must itself not be a static secret. Solve it with platform identity:

- Cloud VMs/containers: instance metadata → IAM role (no credential at all).
- Kubernetes: projected service account tokens → Vault Kubernetes auth / cloud workload identity.
- Bare metal / multi-cloud: SPIFFE/SPIRE node attestation (TPM, cloud metadata, join token).
- CI: OIDC token from the CI provider (see §5).

If a design document contains the phrase "we'll put the bootstrap token in an env var," send it
back.

**Human access** to production secrets goes through the secret store's UI/CLI with SSO + MFA,
is break-glass only, and is audit-logged. Day-to-day operation should never require a human to
*see* a secret value.

**When a password must reach a person** (a new account, a vendor portal, a device PIN), never
send it in the same message or channel as the username. Prefer a one-time, short-lived
set-password link so no reusable secret travels at all; failing that, deliver the value over a
mutually authenticated channel or a second, separate channel (username by email, password via
a password-manager share or an authenticated messaging app) and force a change on first use
(generation and first-use rules: [sota-code-security rules/02](../../sota-code-security/rules/02-authentication.md) §5). OWASP: Secrets Management
cheat sheet.

## 3. Rotation, revocation, expiry

**Every secret has, at creation time:** an owner (team), a maximum lifetime or rotation
interval, a documented zero-downtime rotation procedure, and a revocation path. Record these in
the secret's metadata/tags. A secret missing any of the four is an audit finding (Medium).
Those four are the floor; the full record also carries the secret **type** and **purpose**,
its **consumers** and who may read it, **dependencies that break on rotation**, an
**incident contact**, the **exposure impact** and **data classification** that set its
handling, and lifecycle timestamps **with the actor** for creation, first use, each rotation
and deletion (most stores record the timestamps in their audit log; the metadata points to
them rather than duplicating them). OWASP: Secrets Management cheat sheet.

**Rotation intervals (defaults, tighten for higher-value targets):**

| Credential | Max lifetime / rotation |
|---|---|
| Cloud STS / OIDC-issued tokens | 15 min – 1 h (automatic) |
| Vault dynamic DB creds | TTL ≤ 24 h (automatic) |
| Service-to-SaaS API keys | 90 days |
| Webhook/HMAC signing secrets | 180 days, dual-secret overlap |
| JWT signing keys | 90 days via `kid` rotation (see [rules/05](05-credential-types.md)) |
| TLS leaf certs | ≤ 90 days (ACME automation) |
| Long-lived static keys (last resort) | 90 days, with a ticket explaining why they exist |

**Event triggers rotate now, whatever the calendar says.** Two apply to every class: suspected
compromise, and **a person who could read the value leaving the organisation or changing role**.
Revoking their account does not revoke what they may have copied — a shared database password,
a team API key, an encryption key they once exported. So the offboarding checklist names every
shared credential the person could reach and rotates each (for an encryption key: new key
version, then re-wrap/re-encrypt, [rules/05](05-credential-types.md) §7). The cheaper fix is structural: per-identity or
dynamic credentials (§4–6) leave nothing shared to rotate — disabling the identity is enough.
OWASP: Cryptographic Storage cheat sheet; Database Security cheat sheet.

**Zero-downtime rotation = overlap, not swap.** The universal pattern:

1. Issue new secret (version N+1) alongside old (N) — both valid. Stage it as *pending*,
   not current.
2. **Prove N+1 works before promoting it**: set it on the target system, then authenticate
   with it. Only a passing test moves the "current" label; a failing one leaves N current and
   alerts. AWS Secrets Manager's rotation functions encode this as createSecret → setSecret →
   testSecret → finishSecret, with the new value held under `AWSPENDING` until finishSecret
   moves `AWSCURRENT`; a custom rotation function whose test step is empty skips the only
   check that the new credential is usable.
3. Roll out consumers to N+1 (redeploy or let TTL-based cache refresh pick it up).
4. Verify no traffic uses N (audit logs, metrics) — this proves N is unused, not that N+1
   works; that was step 2.
5. Revoke N.

Verifiers (webhook receivers, JWT validators) must accept *both* during the window; issuers
switch to N+1 immediately. If your system can only hold one value at a time, fix that before
setting a rotation schedule — otherwise rotation means an outage and will therefore never happen.

**Revocation must be possible in minutes, not days.** Test it: for each credential class, know
the exact command/console action that kills it (`aws iam update-access-key --status Inactive`,
Vault lease revoke, CRL/OCSP or short-lived certs, API key delete endpoint). If revocation
requires "contact the vendor," shorten the lifetime to compensate.

**Expiry beats rotation.** A credential that dies on its own at T+1h needs no rotation calendar,
no cleanup job, and limits blast radius automatically. This is the core argument for §4–5.

```yaml
# BAD — static key created once, lives forever, rotation is a wiki page nobody reads
aws_access_key_id: AKIA****************   # created 2022, owner unknown

# GOOD — secret metadata makes lifecycle enforceable
metadata:
  owner: payments-team
  type: vendor-api-key
  purpose: card capture in checkout
  consumers: [checkout-api, refunds-worker]
  readers: [role/checkout-api-prod, role/refunds-prod]
  breaks_on_rotation: [refunds-worker webhook verifier]
  incident_contact: payments-oncall
  classification: restricted          # drives handling and exposure impact
  exposure_impact: live charges, card-network fines
  rotation_interval: 90d
  rotation_runbook: runbooks/rotate-stripe-key.md
  expires: 2026-09-01
  # created/rotated/deleted timestamps + actor: from the store's audit log, not hand-kept
```

## 4. Short-lived beats long-lived — the workload identity ladder

A static secret is a liability with a half-life; an identity-issued credential is a claim that
expires. Whenever both ends of a connection can speak to a common trust authority, **eliminate
the static secret entirely**:

| Connection | Replace static secret with |
|---|---|
| App on AWS → AWS service | IAM role (instance profile / IRSA / EKS Pod Identity / ECS task role) |
| App on GCP → GCP service | Attached service account (metadata server), Workload Identity on GKE |
| App on Azure → Azure service | Managed Identity (system- or user-assigned) |
| CI job → cloud account | CI OIDC federation (GitHub Actions, GitLab, CircleCI, Buildkite → AWS/GCP/Azure) |
| CI job → package registry | Trusted publishing: per-job CI OIDC exchanged for a short-lived publish grant (npm, PyPI, RubyGems, crates.io) — no stored publish token |
| Cross-cloud (GCP app → AWS) | Workload identity federation: exchange GCP-issued OIDC token for AWS STS creds |
| Pod → Vault/OpenBao | Kubernetes auth (projected SA token) or JWT/OIDC auth |
| Service → service (mTLS) | SPIFFE/SPIRE-issued X.509 SVIDs, auto-rotated |
| App → database | Vault dynamic creds, or cloud IAM DB auth (RDS IAM, Cloud SQL IAM, Azure AD auth) |

**Detection rule (AUDIT):** a long-lived cloud access key (`AKIA…`, GCP service account JSON
key file, Azure client secret) used *from inside that same cloud or from a major CI provider*
is a Medium finding minimum — the federation path exists and isn't used. The same key in VCS is
Critical.

**SPIFFE/SPIRE** for platform-agnostic identity: SPIRE attests nodes (cloud metadata, TPM,
join token) and workloads (k8s SA, unix attestor, binary hash), then issues short-lived X.509
or JWT SVIDs with SPIFFE IDs (`spiffe://trust-domain/ns/prod/sa/payments`). Use it when you
need mTLS service identity across heterogeneous infrastructure without a cloud IAM common
denominator. SVIDs rotate automatically (default ~1h) — workloads consume them via the Workload
API socket, never from disk-managed certs.

## 5. GitHub Actions OIDC (and CI federation generally)

**Never store cloud keys in CI secret variables when the provider supports OIDC.** GitHub
Actions, GitLab CI, CircleCI, Bitbucket, and Buildkite all issue per-job OIDC tokens; AWS, GCP,
and Azure all accept them. The same applies to package publishing: npm, PyPI, RubyGems, and
crates.io accept per-job CI OIDC ("trusted publishing") — a stored long-lived publish token in
CI where the registry supports trusted publishing is a Medium finding (see [rules/05](05-credential-types.md) §8).

```yaml
# BAD — long-lived key stored in repo/org secrets; any workflow (or exfiltrating
# dependency in any workflow) can use it forever
- uses: aws-actions/configure-aws-credentials@v6
  with:
    aws-access-key-id: ${{ secrets.AWS_ACCESS_KEY_ID }}
    aws-secret-access-key: ${{ secrets.AWS_SECRET_ACCESS_KEY }}

# GOOD — per-job 1h credential, no stored secret, scoped by trust policy
permissions:
  id-token: write
  contents: read
steps:
  - uses: aws-actions/configure-aws-credentials@v6  # v6+: needs node24-capable runners
    with:
      role-to-assume: arn:aws:iam::123456789012:role/deploy-myapp
      aws-region: eu-central-1
```

**Lock the trust policy down** — this is where OIDC deployments go wrong:

- Condition on `aud` (`sts.amazonaws.com`) **and** `sub`. Pin `sub` to repo + ref or
  environment: `repo:my-org/my-app:ref:refs/heads/main` or
  `repo:my-org/my-app:environment:prod`. A trust policy matching `repo:my-org/*:*` lets any
  repo in the org assume the deploy role — High finding.
- **Immutable subject claims:** repos created, renamed or transferred after 2026-07-15 get a
  `sub` carrying numeric IDs (`repo:my-org@123456/my-app@456789:ref:refs/heads/main`); older
  repos keep the name-only form unless the owner opts in. A condition in the old form stops
  matching after the switch (the role is denied, not widened), and a name-only condition trusts
  whoever holds that name later. Pin the `@id` form, or `repository_id`/`repository_owner_id`
  where the cloud can condition on them (source: docs.github.com OIDC reference).
- One role per repo/purpose, least-privilege policy (deploy role ≠ admin).
- Use GitHub *environments* with required reviewers for prod-deploy roles so the OIDC `sub`
  claim can't be minted from an unreviewed branch.
- **Keep the human behind the job attributable.** A CI call to the store or cloud should be
  traceable to the person who triggered or defined the run, not only to the deploy role.
  GitHub's OIDC token carries `actor`, `actor_id` and `run_id` claims; map them into what the
  target records (a GCP WIF attribute mapping may use any token claim). On AWS,
  `configure-aws-credentials` names every session `GitHubActions` by default and applies no
  session tags on the OIDC path, so set `role-session-name` to include the run id — it is
  workflow-chosen, so join it to the CI provider's own run log for the actor rather than
  trusting it alone.
- **Re-verify the federation config on a schedule** (quarterly, and after any org/repo rename
  or transfer): read every trust policy / attribute condition back and confirm `sub` pinning
  and the role-per-repo mapping still hold — they drift silently. OWASP: Secrets Management
  cheat sheet.

The same pattern applies to GCP Workload Identity Federation (attribute conditions on
`assertion.repository`) and Azure federated credentials (subject identifier pinning):

```hcl
# GCP WIF — GOOD: provider restricted to one repo, mapped to a dedicated SA
resource "google_iam_workload_identity_pool_provider" "github" {
  attribute_condition = "assertion.repository == 'my-org/my-app'"
  attribute_mapping   = { "google.subject" = "assertion.sub" }
  oidc { issuer_uri = "https://token.actions.githubusercontent.com" }
}
# BAD: no attribute_condition -> any GitHub repo on earth can attempt the exchange,
# gated only by IAM bindings you must get perfect everywhere
```

**Residual CI secrets** (the SaaS API keys OIDC can't replace): store in the CI provider's
secret store scoped to the narrowest level (environment > repo > org), mark masked/protected,
and remember CI secrets are exposed to *every step* of jobs that receive them — including
third-party actions/orbs. Pin third-party actions by commit SHA, not tag; a retagged action is
a secret-exfiltration vector with your token in hand.

## 6. Dynamic secrets in practice

The pattern that operationalizes "short-lived beats long-lived" for things OIDC doesn't cover:

```hcl
# Vault database engine — each app instance gets its own 1h DB user
resource "vault_database_secret_backend_role" "payments" {
  backend             = "database"
  name                = "payments-prod"
  db_name             = "payments-pg"
  creation_statements = [
    "CREATE ROLE \"{{name}}\" WITH LOGIN PASSWORD '{{password}}' VALID UNTIL '{{expiration}}';",
    "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA app TO \"{{name}}\";"
  ]
  default_ttl = 3600
  max_ttl     = 14400
}
```

Operational rules for dynamic/leased credentials:

- **Renew before expiry, re-fetch on revocation.** Use the agent/SDK renewal loop (Vault Agent,
  AWS SDK credential providers do this natively); hand-rolled consumers must renew at ~2/3 of
  TTL and treat renewal failure as "fetch a new lease," not "crash."
- **Size `max_ttl` to your deploy cadence** — if leases outlive deployments, every deploy
  naturally rotates creds and `max_ttl` is a backstop, not a disruption.
- **Revocation drills:** revoke a live lease in staging quarterly and confirm the app recovers
  via re-fetch ([rules/03](03-application-patterns.md) §4 retry-on-auth-failure). A dynamic-secrets setup that's never been
  revoked in anger usually breaks the first real time.
- **Watch lease floods:** a crash-looping pod minting a new DB user per restart can exhaust
  connection/user limits — alert on lease-creation rate per role.

## 7. Storage policy summary

(Backends in detail: [rules/02](02-storage-backends.md).) Lifecycle rules that apply regardless of backend:

- **One source of truth per secret.** Copies in two stores will diverge and one will rot
  unrotated. Replicate via the store's own mechanism (e.g., external-secrets sync), never by
  hand.
- **Version every secret** and keep N-1 readable during rotation windows only.
- **Tag with owner + rotation metadata** (§3) so expiring-secret reports are automatable.
- **Audit log every read** in production; alert on reads from unexpected principals. The
  minimum field set and per-stage detections are [rules/03](03-application-patterns.md) §8.
- **Maintain a secret inventory.** You cannot rotate what you don't know exists. The secret
  store's listing *is* the inventory only if everything lives there — which is the point.
  Quarterly: export all secrets with age + owner + last-accessed; flag anything unowned,
  unread in 90 days (delete candidates — unused secrets are pure liability), or older than its
  rotation interval (overdue).
- **Decommissioning:** when a service dies, its secrets are revoked the same week — not left
  "in case we roll back." Tie secret deletion into service-retirement checklists.

```text
# Quarterly inventory review — the three queries that matter
1. Secrets with no owner tag            -> assign or delete
2. Secrets not read in 90d (audit logs) -> delete (after a deprecation notice)
3. Secrets older than rotation_interval -> rotate now, fix the automation that missed them
```

## Audit checklist

- [ ] All token/key generation uses a CSPRNG with ≥256-bit entropy (§1); no UUIDs, timestamps, or
      hashes-of-predictables used as secrets.
- [ ] Internally minted tokens carry a scannable prefix (§1).
- [ ] Asymmetric keys (§1) match their trust lifetime — rotated: Ed25519/P-256; trusted for years: ML-DSA,
      else P-384 or RSA ≥3072 — each with a retirement date, and are generated where they live; no private key ever moved through chat/email/tickets.
- [ ] No secret distributed outside the secret store (§2); bootstrap uses platform identity, not a
      static "secret zero."
- [ ] Every secret has owner, rotation interval, zero-downtime rotation runbook, and a tested
      revocation path; intervals meet the table in §3.
- [ ] Rotation uses overlap (dual-secret / versioned), not in-place swap (§3).
- [ ] **Rotation tests the pending credential before promoting it (§3)** — High for a rotation
      function that promotes without a test step. Handlers with a finish step but no test step:
      `grep --null -rlE 'finish_?[Ss]ecret' . | xargs -0 -r grep -LE 'test_?[Ss]ecret'`
      (an empty test body passes this probe — read the hits and the non-hits' test step).
- [ ] Secret metadata carries type, purpose, consumers, readers, rotation dependencies,
      incident contact, classification/exposure impact, with lifecycle timestamps and actors
      traceable in the store's audit log (§3) — Low per missing field class.
- [ ] **Initial human passwords never travel with the username (§2)** — Medium for a
      notification template that renders a password value:
      `grep -rniE '\{\{[[:space:]]*[a-z_.]*(password|passwd|pwd)[a-z_]*[[:space:]]*\}\}' templates/ | grep -viE '^[^:]+:[0-9]+:.*((url|link)[[:space:]]*\}\})'`
- [ ] **CI access to the store/cloud is attributable to the triggering person (§5)** and the
      federation config is re-read on a schedule — Low for AWS OIDC jobs left on the constant
      default session name: `grep --null -rlE 'configure-aws-credentials' .github/workflows | xargs -0 -r grep -L 'role-session-name'`
- [ ] Rotation runbooks and the offboarding checklist trigger rotation of every shared secret a
      leaver or role-changer could read, not only on a schedule or confirmed compromise (§3) —
      Medium. Runbooks that never mention it:
      `grep -rLiE 'offboard|leaver|leaves|departure' runbooks/`
- [ ] No long-lived cloud keys (§4) where IAM roles / managed identity / workload identity
      federation are available (in-cloud workloads, CI jobs, cross-cloud calls).
- [ ] CI→cloud auth uses OIDC with `aud` + pinned `sub` trust conditions (§5); one least-privilege
      role per repo/purpose; prod roles gated by reviewed environments.
- [ ] Package publishing from CI uses trusted publishing (§5) (registry OIDC) where the registry
      supports it; no long-lived publish tokens stored in CI.
- [ ] Database access uses dynamic creds or IAM DB auth where the engine supports it; (§6) an alert on lease-creation rate per role exists; leased
      credentials renew at ~2/3 TTL and recover from revocation; revocation drills performed.
- [ ] Third-party CI actions/orbs pinned by SHA in secret-bearing jobs (§5); CI secrets scoped to
      environment level, masked, and absent from fork-triggered workflows.
- [ ] Secret reads are audit-logged in production with alerting on anomalous principals (§7).
- [ ] A secret inventory exists (store listing + owner/age/last-read), reviewed quarterly (§7); each secret lives in one store (replicated by the store's own sync, never copied by hand) and is versioned;
      unused and orphaned secrets deleted; retired services' secrets revoked promptly.
