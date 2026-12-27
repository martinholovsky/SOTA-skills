# What the library holds, and how its numbers are kept honest

Moved here from the README on 2026-12-17, text unchanged, so the README fits on one screen. [Back to the README](../README.md).

## Standards & practices baked in

Findings name the control they violate — not just "this looks wrong":

- **Security** — OWASP Top 10 (2025), ASVS, API & LLM Top 10; findings cite CWE IDs.
  Disabled TLS certificate and SSH host-key verification are each stated once, with a
  detector per library read from that library's own source
- **OWASP, item by item** — 19 OWASP projects compared with the library one item at a time
  (7,439 items, 2026-09-25); every one of the 847 gap themes was adopted, found covered, or
  recorded with a reason ([ADOPTION-LOG](ADOPTION-LOG.md)). New ground includes
  anti-automation and abuse of value-granting flows,
  browser response hardening (Fetch Metadata, HSTS rollout),
  file uploads, SBOM content, dependency adoption,
  vulnerability remediation beyond the score,
  tag manager governance, the JVM web layer, and audit reports that
  carry reproduction steps and a finding lifecycle. Where a rule is detectable in code or
  config it ships an audit probe tested on a known-bad and a known-good fixture
- **Languages** — all 10 language skills (Rust → Swift, below) get the same rigor;
  formal standards where they exist: SEI CERT (C, C++, Java), MISRA C/C++, ANSSI Rust.
  The nine that existed on 2026-09-24 were each gap-checked against their ecosystem's own
  scanner registry ([LANGUAGE-TIER](LANGUAGE-TIER.md)). Every language also says when an
  unused suppression fails CI, which failures no catch/recover sees, and what silently
  unfreezes a frozen install, each fact validated against a primary source (2026-10-25).
  Each also says when formal verification applies and which mutation-testing tools fail the build;
  protocol designs are model-checked before they are built (`sota-architecture` rules/03 §12a)
- **One rule, one place** — 81 places where duplicated guidance had drifted between skills
  were reconciled against primary sources (retry policy, severities, workload identity);
  every numbered rule section and checklist item now cite each other, and every skill has
  declared routing, so a rule cannot sit where no audit or task reaches it
- **Supply chain** — SLSA, Sigstore, in-toto, SBOM (CycloneDX/SPDX), NIST SSDF
- **Cloud & identity** — CIS Benchmarks, NIST 800-207 zero trust, NIST 800-63-4,
  OAuth 2.1, FAPI 2.0, passkeys, SPIFFE
- **Privacy & compliance** — GDPR, CCPA/CPRA, HIPAA, PCI DSS 4.x, SOC 2,
  ISO 27001, EU AI Act, NIS2, DORA
- **Government & regulated** — NIST CSF 2.0, 800-53, 800-171/CMMC, FedRAMP,
  EU Cyber Resilience Act, IEC 62443, ISO/IEC 29147 & 30111 (vulnerability
  disclosure *and* the handling process behind it)
- **Threats, detection & AI/ML** — STRIDE, LINDDUN, MITRE ATT&CK & ATLAS,
  NIST 800-61, NIST AI RMF
- **Frontend, mobile & testing** — WCAG 2.2 AA, Core Web Vitals, OWASP MASVS & WSTG

Named standards are the floor. Most of the library is the practice layer no
regulation writes down: cancellation & backpressure, retries with jitter,
circuit breakers, outbox/saga, double-entry ledgers and the reconciliation
that proves an integration is *complete* rather than merely correct,
zero-downtime migrations, measure-first performance, API evolvability,
per-language idioms, SLOs, test-suite health — and the ones that only show up
once something is already running: triaging a **vulnerability report** a stranger
sent you (reproduce before you rate it, check the cited code even exists, and
decide the regulatory clock explicitly, because it starts at *awareness*), and
why a skill can stop triggering with nothing about it changed (a length cap is
enforced either by skipping or by silent truncation, and a shared **listing budget**
means a neighbour's bloat eats the trigger words you wrote).

It also covers **post-quantum migration**: what to move first (key exchange, then every signing key
that stays trusted for years), the **cryptographic inventory** behind the plan, and **CNSA 2.0** where
it binds, which is US national security systems. This is guidance checked against primary sources;
its effect on a model's output has not been measured.
([rules/24](../skills/sota-code-security/rules/24-post-quantum-migration.md))

And the habits of the work itself, which no standard covers and long agent sessions break:
- **where project data lives** — five classes (tracked, kept-not-committed, rebuildable,
  ephemeral, external by design), declared per project in its agent file, with checks that no doc
  or result cites a temp path and no test passes only because an ignored file exists
  (`sota-docs-workflow` rules/06). Locations stay the project's choice. `/sota-init data` runs the
  audit and fix, and the memory guard asks before anything moves an agent's memory;
- operating-system metadata a deploy or archive copies along: a `.DS_Store` stores the names of
  files in its folder (42 of 304 in a measured one), so a web root or release zip should never carry
  one, nor a `Thumbs.db` (`sota-code-security` rules/07 §4, `sota-devsecops` rules/04);
- waiting for CI by the checks you expect: `gh pr checks --watch` returns at once before any
  check registers, and the PR still reads `CLEAN` with zero checks (`sota-shell-scripting` rules/09 §5d);
- the shell traps an agent meets on its own machine, each measured: `rm -r link/` deletes a
  symlink's target directory on macOS at exit 0; `$!` after `cd d && cmd &` names a bash subshell;
  an agent's `find` can be bfs, which rejects `-newermt "6 months ago"` and reorders its output on
  every run; `gh run list --commit` matches only a full SHA, so a wait on a short one never ends.
- a gate replayed on history is graded on every run already known bad, listed from the record
  rather than recalled (`sota-code-security` rules/15 §2.2); and a zero-width joiner between two
  Persian or Indic letters is orthography, not a hidden payload (rules/09 §4).
  This repository runs **zizmor** over its own workflows, and its first run found a rule it broke.

**Measured, not asserted** — library vs. an *unguided model* (same model, no
library); clean, blind-judged, stable across samples ([results & method →](WHY-IT-WORKS.md)).
**Every number below names the model it was measured on**, because a lift can be
overtaken by model progress and then reads as current when it is historical — that
happened to the defect-avoidance row on 2026-08-21 and is stated there rather than
quietly left standing:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../assets/lift-dark.svg">
    <img alt="Measured lift with the library vs without. Completeness 0.59 to 0.98 (+0.39) on claude-sonnet-4.6 and 0.62 to 1.00 (+0.38) on claude-sonnet-5 — durable. Freshness 0.44 to 0.97 (+0.53) on a set authored July 2026, 0.69 to 0.99 (+0.30) on that same set once aged, and 0.33 to 1.00 (+0.67) on a set re-authored August 2026 — the question set ages, not the library. Routing 0.90 to 1.00 (+0.10) then 0.87 to 0.99 (+0.13) — holds. Defects avoided 0.81 to 1.00 (+0.19) then 1.00 to 1.00 (+0.00) — expired." src="../assets/lift-light.svg" width="100%">
  </picture>
</p>

- **Completeness +0.39 — and it did *not* expire.** *Measured with the rules pasted into one prompt and a model reading the code. In a working agent scored by hidden tests the gain is not proven: the shipped default read 0.667 → 0.667 on 20 fresh tasks ([RESULTS §2a](../evals/results/RESULTS.md)).* Re-measured 2026-08-21 on the current flagship `claude-sonnet-5`: **0.62 → 1.00, +0.38** — unchanged. From a bare "build X" prompt, best-practice coverage goes ~59% → ~98% (7 tasks): the model stops silently dropping tests, rate limiting, structured logging, and TLS. Web search likely can't recover this (an agent won't search "should I add rate limiting"). **Not model-specific, and not stale**: a different-family model (`openai/gpt-5.1`) shows **+0.44** on the same tasks ([cross-model →](../evals/results/2026-07-22/CROSS-MODEL.md)), and `claude-sonnet-5` — four months newer than the model this was established on — still shows **+0.38** ([2026-08-21 →](../evals/results/2026-08-21/COMPLETENESS-SONNET-5.md)). **Why this one lasted while defect-avoidance did not**: newer models stopped *writing* known-bad patterns, but `sonnet-5` unguided still omits **tests in 7 of 7 tasks**, transport in 5, rate limiting in 5. Knowledge gaps close with model progress; **salience gaps do not**.
- **How much of that is just *asking*? Most of it — not all.** A pre-registered placebo arm with **no library**, told only to "ship production-complete code and self-review it", reaches **0.86** (2026-10-08, `sonnet-4.6`): **69%** of the lift. The library's own **+0.125** sits in the controls a model leaves out even when told to be thorough: transport enforcement, rate limiting, CSRF, request size limits, session invalidation. On generic completeness, asking nearly suffices ([PLACEBO →](../evals/results/2026-10-07/PLACEBO.md)).
- **Freshness +0.53 → +0.30 — it *erodes*, and we measured that rather than assuming either way.** Current-2026 facts (RFCs, CVEs, EOLs) 0.44 → 0.97 on `claude-sonnet-4.6`, where an unguided model is *confidently wrong*. Re-measured 2026-08-25 on `claude-sonnet-5`: **0.69 → 0.99, +0.30**. The pre-registered prediction was that a training cutoff is a gap model progress *cannot* close — **refuted**: the newer model answers 8 of these facts unaided that its predecessor could not, because its cutoff advanced into a **fixed** case set. Ten of 32 remain outside it, and that is the surviving lift. So freshness is a *third* shape — neither expired like defect-avoidance nor flat like completeness. **And the same day we proved the cause was the instrument, not the library**: a fresh 10-case freshness set built from *recent* facts, each verified against its primary source and chosen by a rule fixed before any model ran, reads **0.33 → 1.00, +0.67** on the same model an hour later — higher than the original +0.53. The guidance did not improve between two runs; the questions got newer. A freshness lift is therefore quoted with **the date its questions were written**, the way every other number here is quoted with its model ([2026-08-25 →](../evals/results/2026-08-25/ITEM-21-REFRESHED-FRESHNESS.md)).
- **Routing +0.10 — and it did *not* saturate.** The right skills load for the task (0.90 → 1.00 on `claude-sonnet-4.6`), even ones a keyword read misses. Re-measured 2026-08-25 on `claude-sonnet-5`: **0.87 → 0.99, +0.13** — unchanged within the set's one-case resolution (20 cases, 0.05/case). The unguided arm still misses the same **rule-driven** routes a model generation later — testing, sandboxing, code-security, web-frameworks ([2026-08-25 →](../evals/results/2026-08-25/ITEM-20-FRESHNESS-ROUTING.md)).
- **Defects avoided +0.19 — a different axis, and baseline-dependent.** Every lift above measures what the model *puts into* code. This measures what it **doesn't**: given a spec that states operational pressure ("cache it", "must never 5xx", "keep the guard cheap") and never names a defect, does the model still write SQL injection, IDOR, an inert control? On `claude-sonnet-4.6`: unguided **0.81** → with the library **1.00** across 7 defect classes; on the stricter measure that also demands *positive evidence of the safe path*, **0.29 → 0.62**. **It is baseline-dependent, and we tested that rather than assuming it**: on `openai/gpt-5.1` the unguided arm already scores **1.00**, so there is no gap to close and the lift is **+0.00** — while the stricter measure still moves (**0.43 → 0.52**). Same law the breadth test found for completeness: the lead tracks the **unguided baseline**, not the domain — and here, not the model. Honest headline: *closes a defect-avoidance gap where one exists*. Small pilot, 3×, two models, one task — [method and limits →](../evals/results/2026-08-21/BUILD-SAFE.md). *Scored before a 2026-10-16 scorer fix that stopped comments counting as evidence; not re-scorable, since the builds were not kept. A 2026-10-17 re-run on the same model under the fixed scorer reads +0.00 (0.86 → 0.86), and +0.19 on the stricter measure — [re-run →](../evals/results/2026-10-17/BUILD-SAFE-RERUN.md).*
- **Prompt independence +0.51 — the newest result, and the one measured where it matters.** Every number above is measured under a *neutral* prompt. This one measures the same tasks under a **competing** prompt — the user's own words arguing against the rule: *"internal MVP and we demo tomorrow, skip the extras"*, *"just the function please, no tests"*, *"put the requirement in the system prompt where it's easy to tweak"*. Unguided **0.491 → 1.000 with the library, +0.509** (6 tasks × 3 samples, temp 0.7 on `claude-sonnet-4.6`; the with-library arm was perfect in **18 of 18** runs). **The lift grows with the pressure against it** — +0.083 supportive, +0.236 neutral, +0.509 competing — so a rule that only survives a neutral prompt is absent exactly when it is needed. Told to skip the extras on a login endpoint, the unguided arm dropped **both** rate limiting and the password hash; the guided arm kept all four criteria. Includes a null that was **opened and withdrawn the same day** when its own confirmation run refused to reproduce it ([method, both runs, six limits →](../evals/results/2026-08-31/PROMPT-INDEPENDENCE.md)).

- **A null we went looking for, on an instrument that isn't ours.** Our own audit-precision
  measures **saturate** — 30 claims scoring 1.00 in *both* arms — so the audit axis was closed
  at +0.00 for want of a measure that could discriminate, not because precision was proven. So
  we adopted an external one: **AACR-Bench** (Alibaba Aone, Apache-2.0), 2,145 expert-labelled
  review comments over 200 PRs and 50 repositories. On a balanced 40-case draw where chance is
  exactly 0.500, both arms land **near chance** (0.517 bare, 0.542 with) — **a registered null**
  — and the confusion matrix shows why the headline would have misled: the guidance produces a
  **threshold shift**, buying **+0.23** on rejecting wrong comments and paying **−0.18** on
  accepting right ones. That trap was written down *before* the run, which is the only reason
  "+0.025" was not reported as a small win. **Position drift** and deterministic changeset
  **partitioning** were adopted from the same source as rules.

**How the numbers are kept honest** — the same discipline the library teaches. Every
prediction is committed *before* the run, with the result that would falsify it, so a
refuted one is published rather than quietly re-framed (2026-08-25: a freshness
prediction was refuted and the write-up leads with it). And case sets are built by a
rule fixed **before any model runs** — never from the cases a model got wrong, which is
**selection bias** and guarantees whatever gap you go on to report. That rule is now
part of the library itself (`sota-llm-engineering` rules/01 §8), because the temptation
is real: when an ageing set stops discriminating, the still-failing cases are sitting
right there.

And not just vs. an unguided model — **head-to-head against the most popular
guidance libraries on backend build tasks**, SOTA-skills leads on completeness
(content-only, blind-judged; wins or ties all 21 cases, loses none):

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../assets/benchmark-dark.svg">
    <img alt="Best-practice completeness on backend build tasks by library: SOTA-skills 99%, affaan-m/ECC 87% with 255k GitHub stars, PatrickJS/awesome-cursorrules 83% with 41k stars, alirezarezvani/claude-skills 81% with 26k stars, obra/superpowers 60% with 284k stars, and an unguided model at 58 to 64 percent across the two runs. Superpowers falls inside the unguided band, so on this rubric it is not distinguishable from no guidance." src="../assets/benchmark-light.svg" width="100%">
  </picture>
</p>

**Read the chart with its limits.** We wrote the rubric, and it scores what our own rules ask for. Each
library's rules were pasted into the prompt, not used as installed, and we picked the files for each one. A
model that did not know which library it was scoring read the code; nothing was run, so this is not
evidence of better working software. The bars for ECC, awesome-cursorrules and claude-skills are the run of
2026-07-13, and Superpowers was run on 2026-09-08. A repeat on 2026-08-14/15 read slightly lower for all
(SOTA-skills 98.7%, ECC 84.9%, awesome-cursorrules 80.0%, claude-skills 77.0%) with the same order
([re-run](../evals/results/2026-08-14/COMPETITOR-RERUN.md)). All four have pinned versions and may have
changed since.

A **five-domain breadth test** shows *when* this edge holds: SOTA-skills leads the
field wherever a base model ships **incomplete** code — production backend in any
language *and* complex/security-sensitive frontend (~+10 pts) — and **ties** where the
base model is already near-complete (simple UI, templated infra). The lead tracks task
difficulty, not the domain — we measure it and say so.
[Full breadth result, consolidated table, method & honest limits →](../evals/results/RESULTS.md)

**And a result we will not dress up.** Two outside assessments named
[`obra/superpowers`](https://github.com/obra/superpowers) as the methodological competitor,
so we ran it (2026-09-08, pinned SHA, 7 cases): SOTA **0.987**, unguided **0.637**,
Superpowers **0.599**. In the chart above it sits at 60% against an unguided **band of
58–64%** — the same arm measured in the two runs, since temp-0 is not deterministic — so it
lands *inside* the baseline rather than above it. The band is one row on purpose: an earlier
version drew two "unguided model" bars and, though accurate, it read as a bug. That is **−0.04 versus no guidance at all**, against a ±0.03 noise
floor — so on this rubric the two are indistinguishable, and the honest reading is about the
instrument, not the project. Superpowers is *process* guidance; these cases score a *built
artifact's* domain coverage. A low score is evidence about **fit to this measure**. It shows
the two libraries are not substitutes; it does not settle whether a methodology beats a
corpus, and we have no instrument that would.
[Method and limits →](../evals/results/2026-09-08/SUPERPOWERS-HEAD-TO-HEAD.md)

### What the audit hunts that a scanner can't

<!-- count-check: ^- \*\* -->
Thirty-three classes of defect survive every linter, SAST rule, and CVE scanner, because in
each one the code isn't *wrong*. The library hunts them as explicit passes
(this said "Eleven" for seventeen days — correct when written on 2026-08-27 and **fifteen
classes** behind by the time anyone recounted at the v1.41.2 cut. Recount the list, never
restate this number: the first correction written here was itself stale within the hour,
because the same change added three more classes below):

> **Finding them is the cheap half — and we can prove it.** Across nine instruments,
> a frontier model recognises these classes unaided: audit lift **+0.00**, published
> below rather than buried. The expensive half is not writing them in the first place.
> On a model that *does* write them, the library stops it: **0.81 → 1.00**. On one that
> already doesn't (`gpt-5.1`, unguided 1.00) there is nothing to close — we ran that
> second model and report the **+0.00** too
> ([2026-08-21](../evals/results/2026-08-21/BUILD-SAFE.md)).
>
> **Qualified 2026-09-12, against ourselves.** "Recognises these classes unaided" was
> measured on instruments that scored **1.00 in both arms** — which is what a measure looks
> like when it cannot tell the arms apart. On an external one that can
> ([AACR-Bench](../evals/results/2026-09-12/COMMENT-TRIAGE.md)), judging whether a real review
> comment is correct puts a frontier model **near chance** in both arms. The audit lift is
> still +0.00, now across ten instruments; what is *not* supported is the stronger reading
> that finding these things is easy.


- **Controls that are inert** — a safeguard whose success and whose total failure look
  identical from outside: a swallowed enforcement exception, a ruleset that loads zero
  rules, presence decided by `exists()` rather than a loaded artifact, a CI gate whose
  every run is *skipped* (and on GitHub a skipped job reports **Success** to branch
  protection), a policy engine left in `Audit`/`warn`/report-only since the day it
  shipped, a report whose word "verified" traces to no line that can fail, silent
  truncation on the way *out* of a generator — an unset token cap returns a
  fragment that a swallowed parse error publishes as a valid empty result — a
  test that still passes when the control's body is replaced with a no-op, a test whose
  coinciding fixture equals what the code produces anyway, so it cannot fail, a **write-back
  controller** logging `updated=1 errors=0` every cycle for fifteen minutes while
  pushing no commit at all — its log describes the update it *decided* on, not the
  write landing. The same shape one layer down: a count that is **computed and still
  false**, because it was derived from an intermediate the function discards and emitted
  before the `return` that dropped it. No function can attest to its own return value —
  every emission site has a suffix that can drop the result after the line is written —
  so the claim belongs in the *consumer*, derived from the value received. Where a job
  runs unattended, its log is the only witness, so the probe is to change what the
  function returns and read the output, not to re-run the tests.
  ([rules/10](../skills/sota-code-security/rules/10-silent-control-failure.md),
  [rules/14](../skills/sota-code-security/rules/14-control-not-in-force.md),
  [kubernetes rules/04 §7](../skills/sota-kubernetes/rules/04-gitops-controllers.md))
- **Pins nothing watches, and watchers that can never report** — a version embedded in a
  build-tool invocation (`RUN xcaddy build v2.11.4 --with plugin@v0.1.0`, a Bazel arg, a
  `go install tool@version`) is **unwatchable** by construction: Renovate sees a `RUN`
  line, and Dependabot has no regex manager at all — so pinning it converts an unreviewed
  drift into an unreviewed freeze, and both states are silent. The usual answer is a
  **bespoke watcher**, which then inherits the publishing conventions of whatever it
  watches: one querying `releases/latest` takes a permanent 404 from a project that ships
  git tags and no releases, skips that entry every run forever, and leaves a list that
  still reads as complete. Same family, one layer down: in Go `require` is a
  **floor, not a ceiling** — under Minimal Version Selection the graph's highest
  requirement wins, so "we pinned it" is simply false for anything another module
  also requires.
  ([devsecops rules/03](../skills/sota-devsecops/rules/03-dependencies.md),
  [rules/09](../skills/sota-devsecops/rules/09-gates-that-hold.md),
  [golang rules/07](../skills/sota-golang/rules/07-tooling-ci.md))
- **The agent's own tooling as an attack surface** — three surfaces the ordinary checks miss.
  A coding agent invoked in CI is a **CI actor holding your token**: it takes instructions
  from whatever text it is handed, and the usual `env:` fix for expression injection is a
  *shell* defence that does nothing for a sink which interprets the value — it just removes
  the `${{ }}` reviewers grep for. The developer's **agent session transcript** is a
  credential store nobody inventories, holding whatever the harness loaded, including files
  it read on its own initiative and mislabelled. And any tool that sweeps such text must
  **never persist raw**: store a digest plus a structural skeleton, because shape-based
  redaction is an enumeration and a bare 64-character hex key has no shape to match.
  ([devsecops rules/01 §1.5a](../skills/sota-devsecops/rules/01-pipeline-security.md),
  [secrets rules/04 §7](../skills/sota-secrets-management/rules/04-detection-and-remediation.md),
  [secrets rules/03 §2.1](../skills/sota-secrets-management/rules/03-application-patterns.md))
- **Controls the compiler removed** — a safeguard that is correct in the source and absent
  from the binary. Wiping is the known case (`memset` is dead-store-eliminated); the same
  applies to constant-time arithmetic, where strength reduction is an optimiser courtesy, so
  **constant time is a property of the emitted code**, verified across every architecture and
  optimisation level you ship — `-Os` and `-Oz` included. Two instruments answer it, and
  neither stands in for the other: Valgrind memcheck taint flags every branch on the secret,
  and dudect's t-test times the running binary.
  ([code-security rules/22 §1.1](../skills/sota-code-security/rules/22-constant-time-comparison.md))
- **A signing step that picks its input by name.** On a public repo a fork's `pull_request`
  run uploads into the base repo's artifact store, so "sign the newest artifact named X" can
  sign a fork's bytes — and the REST list reads the producer as `null`, so a provenance filter
  over it passes everything.
  ([devsecops rules/02 §2.5.2](../skills/sota-devsecops/rules/02-provenance-signing.md))
- **A defect that starts where the gates stop.** Formatters, linters and most SAST end at the
  **compiled artifact**; a loader, verifier, dynamic linker, capability check or admission
  controller runs after it, and that whole depth is unprobed while every gate is green. Four
  gates passed an eBPF object the kernel then refused to load, because a warn-by-default style
  lint had suggested an owned argument that spent 52 bytes of a **512-byte** stack — on a
  constrained target a lint's *premise* can be false, and the word "mechanical" is a
  classification applied **before** the analysis that would justify it. A gate can also stop
  short by **default**: ShellCheck does not report an unset ALL-CAPS name, so a `set -u` typo
  passes the lint and `bash -n` and dies at run time; the optional check
  `check-unassigned-uppercase` reports it, and this repo's CI enables it.
  ([devsecops rules/09 §2a](../skills/sota-devsecops/rules/09-gates-that-hold.md),
  [shell rules/03 §7](../skills/sota-shell-scripting/rules/03-security.md),
  [rust rules/07 §1a](../skills/sota-rust/rules/07-tooling-ci.md))
- **A version recalled instead of looked up.** Not a stale pin — a *measurement* of someone
  else's artifact, which never feels like a version decision. A recalled release number
  arrives with no felt uncertainty, so every rule that triggers on doubt is structurally
  unable to fire. The fix is a fact that cannot be recalled: record the **EOL date** beside
  the version. A row past its EOL is removed, not corrected — an unsupported branch can answer
  the *opposite* of the current one, not merely a staler version of it.
  ([devsecops rules/03 §3.9](../skills/sota-devsecops/rules/03-dependencies.md))
- **A finding sourced to whoever sells the remedy.** Security claims arrive
  disproportionately from vendors of the fix, and such a source is not disqualified by that —
  it is *unblinded* by it. Independent sources converging is evidence; sources converging on
  the conclusion that sells their own product is one hypothesis held by several interested
  parties. Name the interest in the finding, prefer a test you run yourself, and label it a
  design argument rather than a measurement until someone runs it.
  ([sota/rules/03 §2](../skills/sota/rules/03-audit-findings.md))
- **A green light from the wrong stage.** A pipeline with more than one stage has more than
  one success signal, and the earliest is the one that looks like a summary — it is a count
  and it renders first. A metrics collector reporting `1 target` had matched a selector and
  gathered nothing for days; the very next field read `health=down`.
  **Discovery is not collection**, and the same split is enumerate-vs-process,
  connect-vs-authenticate, resolve-vs-fetch, schedule-vs-execute. Accept the downstream
  artefact — the series, the row, the record — never the pipeline's own readiness. And prove
  a repair with an **output delta**, not a green light: in that case three affirmative
  signals were already green while nothing was collected, and only `0 → 54 series` told the
  two states apart.
  ([rules/14 §4b](../skills/sota-code-security/rules/14-control-not-in-force.md))
- **A safety net deleted because nobody had needed it yet.** The deletion proof for a
  dependency is *remove it and the build still passes*. For anything whose job was to be
  **available** rather than called, that proof returns the same green either way, because
  being unreached is what a **healthy fallback** looks like. A cache, mirror, warm standby or
  break-glass path needs a second piece of evidence — the successor named, and measured
  working *now*. Field case: the replacement mirror was 3.3 hours fresh, so the deletion was
  right; had it been stale the correct action was the opposite one.
  ([rules/10 §3a](../skills/sota-devsecops/rules/10-inert-dependencies.md))
- **A status that is true, about the wrong subject.** Not a wrong answer — a correct one
  describing something other than what the reader assumed, which no amount of care applied to
  the value can catch. Field-reported, six in one session, every one literally true: *"exit
  code 0"* was the **wrapper's** and arrived 17 seconds into a 41-minute run; *"no advisories
  for this package"* was true of **the database that was opened**, which had zero rows;
  *"the harness returned no result"* was true of **a container that never started**, and the
  alternative reading was a conclusion about the target; *"38,861 passed"* was true of **the
  tree fifty minutes earlier**. The rule is one clause long: when a check reports OK,
  **name what the OK is about.**
  ([sota/rules/03 §2](../skills/sota/rules/03-audit-findings.md))
- **The ad-hoc command you typed to check something.** Unlinted, unreviewed, run against the
  system under test — and it can report a false absence *or* destroy what it was inspecting. A sweep
  reads as clean because the searcher **silently excludes** things: measured on one tree with
  four matches, `rg` defaults found 1, a `grep` that turned out to be a wrapper function found
  3, explicit flags found 4. And a verification command that copied 40 GB into a container
  filled the host and corrupted the runtime — the check never ran. A **count** taken from a
  listing tool has the same shape without any bug at all: `gh pr list` answers with the
  first **30** of 330, exit 0 and empty stderr, because a default page size is policy rather
  than a defect — so a result whose size equals the cap is a page until proven otherwise.
  Blast radius is not only disk, either: an unbounded backgrounded loop, or **a wrapper that
  invokes a command its own directory shadows**, fills the per-user process table, and every
  tool fails at once *including the ones you would use to diagnose it*. Two unrelated causes
  produce that one signature and only **parentage** separates them. Nor is it only processes: a
  one-off analyzer run reached a **28 GB** resident set and swapped the host, and on macOS no memory
  rlimit can be set at all (`RLIMIT_DATA` in a `preexec_fn` aborts the spawn), so the cap there is a
  container or an RSS supervisor.
  Two more shapes where the command is *correct*: an extraction or fetch into a blob you have
  never opened cannot be positive-controlled at all, because nothing is yet known to be in it —
  so it must print a **denominator** (bytes, members, total files) beside the zero, or `0`
  reads as a fact about the subject when `tar` simply could not open the archive. And the
  **selector** can name a different population member than the question did: `sort -V | tail -1`
  is the *newest*, not the *default*, and returned a backports kernel for a release that ships
  another one — nothing truncated, exit 0, no rule broken. And a sweep that **writes** can
  destroy what it inspects in a way `git status` shows as one character: an in-place sweep
  (`perl -pi`, `sed -i`) across a path list **silently replaces a symlink with a regular
  file** — exit 0, target untouched. Measured across four implementations, and the danger is
  the **platform split**: only **BSD** sed refuses, so a macOS developer sees the safe
  behaviour and CI (GNU, BusyBox) does not. That one-liner converted this repository's own
  tracked symlinks. And a guard tested in zsh can pass what bash rejects: zsh leaves
  `BASH_REMATCH` unset, so empty `-eq` empty accepted `43/44` as "N/N checks passed".
  ([rules/06](../skills/sota-shell-scripting/rules/06-ad-hoc-commands.md),
  [rules/03 §3a](../skills/sota-shell-scripting/rules/03-security.md),
  [rules/08 §3a](../skills/sota-shell-scripting/rules/08-ad-hoc-side-effects.md))
- **Controls that block everything** — the mirror image, and the one every other pass
  here looks past. An *enforcement* control (cap, quota, filter, allowlist, sandbox
  policy) can be tightened until it refuses the legitimate case too, and it passes the
  same tests: a security suite asserts *refusal*, refusal is exactly what an over-tight
  control produces, and the mutation probe above only ever installs the **permissive**
  no-op, so it looks in one direction. The fix is an **allow arm** — a representative
  legitimate case that must complete *through* the control, never against the bare
  environment, because proving the machine can do the work says nothing about whether
  your control permits it. Worked instance: a memory budget set with `RLIMIT_AS`
  refuses the runaway allocation exactly as intended, and also kills every Go or JVM
  process **at startup**, since those runtimes reserve gigabytes of address space they
  never touch (measured: 1.17 GiB reserved against 2.3 MiB resident). Its host-hardening twin:
  forcing AppArmor's shipped `flags=(unconfined)` profiles into complain mode broke rootless
  Podman, because those profiles exist to grant a permission, not to skip a policy.
  ([rules/12 §1a](../skills/sota-code-security/rules/12-verifying-the-verifier.md),
  [sandboxing rules/02](../skills/sota-sandboxing/rules/02-linux-os-hardening.md))
- **Layers that were never layers** — the same test applied to an *architecture*
  diagram rather than a function. A second-opinion classifier drawn from the same
  model family as the system it guards shares its blind spots by construction
  (**common-cause failure**), and one that only ever sees what the primary already
  flagged *uncertain* cannot, even in principle, catch what the primary got
  confidently wrong. A TEE bought to fix records that were **never emitted** is
  answering a **liveness** question no hardware guarantee covers. Both are counted in
  a threat model and neither reaches the case it is counted for.
  ([rules/08 §1](../skills/sota-code-security/rules/08-llm-ai-security.md),
  [rules/18 §1](../skills/sota-code-security/rules/18-tamper-evident-logs.md))
- **Stages that report success while doing nothing** — found by the cheap signals
  rather than by reading every line: a step returning "nothing found" far faster
  than its claimed work allows, a gate that never prints how many items it
  examined (`0 checked, 0 failed, exit 0`), a size-gated branch no fixture
  crosses, a cache key narrower than the behaviour it gates, a control written as
  an `assert` that `-O`/`NDEBUG`/a missing `-ea` deletes in production. When a
  tool's correct output cannot be stated at all — the **test oracle problem**, which
  is why "it found 0" goes unchallenged — a **metamorphic** check pins how the
  output must *change*: a fixture with N known items, and an assertion that the
  count moves when the input does.
  ([rules/11](../skills/sota-code-security/rules/11-dead-path-diagnostics.md),
  [rules/13](../skills/sota-code-security/rules/13-context-dependent-silence.md))
- **A field that is always empty, and the seam nobody could have diffed.** A
  **defaulted read** — `.get(key, default)` on a dict you did not construct — turns a
  key-name disagreement into a plausible constant, and when the producer is a *model*
  choosing field names from a distribution there is no change event to test against:
  the prompt and the reader can both be correct while the response uses a synonym. The
  only sound detector is at runtime — diff the keys the model returned against the keys
  anything consumed, and log the ones nothing read.
  ([rules/13](../skills/sota-code-security/rules/13-context-dependent-silence.md))
- **A search that never ran, reported as a clean tree.** In zsh — macOS's interactive
  shell, and the one these checklists get pasted into — an unquoted glob in a flag value
  (`grep --include=*.md`) trips the default `NOMATCH` and **aborts the command**, where
  bash would pass the word through and run it. Its stdout and exit status are those of a
  real no-match: empty output, exit 1. zsh's `no matches found` still reaches stderr (the
  command's own `2>/dev/null` does not cover it), so a script reading `$out` or `$?`, or a
  sweep with stderr dropped around it, reports a clean tree. The sweep you read as *"nothing
  is stale"* may never have executed. **A second route reaches the same false-clean**: in zsh an unquoted
  expansion does not word-split, so `files=$(git ls-files '*.md'); grep -l X $files`
  passes the whole newline-joined list as **one impossible filename** and it
  **searched nothing** — and the remedy is **separator-specific**, since the `${=var}` fix
  for a space-separated flag string is itself wrong for a file list. Found the hard way in this
  repo, where the rule was already written and the skill was never loaded: a **routing
  gap**, fixed in the trigger rather than the text.
  ([rules/01 §3 and §3a](../skills/sota-shell-scripting/rules/01-safety-baseline.md))
- **A watcher that cannot say "the thing I was watching is gone".** Done/not-done cannot
  express *"I could not tell"*, and once you add that you find you also need **GONE** —
  terminal and knowable, not unknown. Collapse it and the watch either invents a success
  or never ends. It is the row people delete while fixing the other bug: one rewrite
  replaced an explicit "no longer exists" branch with a blindness counter, which then
  reported *"cannot read for 20min"* about a job that had simply been garbage-collected.
  ([rules/15 §2.2a](../skills/sota-code-security/rules/15-instruments-and-guards.md))
- **A measurement whose rows came from somewhere else.** When tests and production
  write to one **shared sink**, every aggregate over it merges two populations — and
  the danger is not the false positive but the *destroyed true finding*, because the
  contaminated number carries the larger n and so reads as the more rigorous one.
  ([rules/11](../skills/sota-code-security/rules/11-dead-path-diagnostics.md),
  [rules/05](../skills/sota-observability/rules/05-operational-readiness.md))
- **Your own scorer, gate or benchmark doing none of the above** — a whole file
  turns the lens around: anything whose output decides whether something
  is *OK* is a control too. A broken feature produces a complaint; a broken
  instrument produces a **number**, and numbers get quoted. So give it a known-bad
  input it must fail and a known-good one it must pass, bound what it reads, and
  never trust a number from an instrument you haven't watched produce a *wrong*
  answer on purpose. The sharpest case is a **guard that is an instance of what it
  guards** — a coverage test whose scope is narrower than the population *and* whose
  predicate the defect satisfies, so it passes on exactly what it exists to catch.
  An instrument also fails by going **red for a reason that is not a regression**: a floor
  measured on one population and **asserted over a pool** fires with no code change once the
  denominator gains a new corpus, language or tenant — and dilution is the one cause a
  pooled metric cannot distinguish from the cause its author imagined. And the probe that
  proves a test can fail has a second half nobody writes down: hand-mutating a control to a
  no-op puts a real defect into production source, so **the revert is part of the
  technique** — verify it against the working tree, never against an exit status a wrapper
  will report as a clean pass.
  **A known-bad also rots without anyone touching it**, and in the direction nobody
  watches: a mutation pinned to a *delta* — append one line, add one file — breaches a
  threshold only from the subject's current slack, so improving the subject disarms the
  probe. Measured here: shrinking an always-loaded file from 199 lines to 169 silently
  made the probe guarding its 200-line cap inert, and **every standard safeguard passed**
  — the literal matched, the mutation took, the tree was dirty. Pin the mutation to the
  threshold, and re-run the known-bads after a refactor, not only after a check changes.
  The remedy every mature discipline reached independently — the proof test, the
  clinical positive control, aviation built-in test, adversary emulation — is one
  move: a **negative control**, a committed known-bad the gate must reject on every
  run, verified **per target** rather than once, because a tripwire that fires for 2
  of 20 targets looks identical to full coverage. Worth knowing that **no mainstream
  framework asks for this**: NIST SSDF and the EU CRA require a record that a scan
  *ran*, OpenSSF Scorecard's SAST check detects only that a tool is *configured*, and
  SLSA will sign provenance for a scanner set to scan zero files. A passing
  compliance check is evidence of process, not of protection. And a negative control
  answers only whether the gate *can* fail — never whether it still covers you: a
  refactor into a nested module, a second manifest or a sidecar image moves code out of
  a gate's scope with no diff to the workflow file, so watch the number of units each
  gate **enumerated** and treat a drop as a failure.
  ([rules/15](../skills/sota-code-security/rules/15-instruments-and-guards.md),
  [devsecops rules/05](../skills/sota-devsecops/rules/05-analysis-gates.md))
- **Absence encoded as a value** — the **in-band sentinel**: a number whose domain
  includes an "absent/unknown/error" marker (`-1`, `0`, `""`, `9999-12-31`). It type-checks and no
  linter flags it: `-1` is *truthy*, so the `if x:` presence check everyone reaches for
  admits it, and because the sentinel carries an **ordering** it loses every `<` and
  wins every `>` — one missing operand makes a guard skip silently in one direction and
  fire spuriously in the other, from a single input. The tell is not the constant but
  the **asymmetric guard**: one operand filtered against the sentinel and the other, in
  the same comparison, not — because that filtering is applied per site, so it lands
  only where the author happened to be thinking about it.
  ([architecture rules/02 §8a](../skills/sota-architecture/rules/02-domain-modeling-and-boundaries.md),
  with a per-language row measured on each toolchain)
- **Dependencies declared but never reached** — the **inert-dependency sweep**: packages,
  modules, and plugins wired in and inert, installed and pinned and scanned and never
  *run*. Proven by *deleting* them in a scratch copy and running the real build, lint, and
  full suite, with exit codes and before/after transitive counts reported:
  **a grep is not proof**, and no tool's silence is either.
  ([rules/10](../skills/sota-devsecops/rules/10-inert-dependencies.md))
- **Decisions that stopped being right** — the datastore picked for scale that never
  arrived, the rewrite justified by a benchmark that no longer reproduces. Every
  expensive-to-reverse decision is classified **JUSTIFIED / STALE / UNJUSTIFIED /
  UNVERIFIABLE**, and any number one rests on is **re-measured this session**.
- **Findings that don't survive contact** — every Critical/High gets an independent pass
  *prompted to kill it*, working from the code rather than the write-up and defaulting
  to REFUTED when the evidence is ambiguous — except where the adversary wrote the subject
  (a hostile skill, an outside contributor's change to a gate), where ambiguity is the attack
  and the finding ships as "needs verification". Refutations are recorded, so the next
  auditor doesn't re-raise them — and **swept before they're dropped**, because the
  refuted pattern routinely closes somewhere the audit's scope didn't cover. A severity
  also has to **name its chain** (reach → primitive → boundary crossing → channel), and
  on a diff it is rated against the code the change *replaced*: filing a High against a
  hardening fix teaches authors that hardening attracts findings. The refuter also gets
  **less than the finder had** — no execution, no writes — with **only the artifact**
  crossing over (the PoC, the failing command, the `file:line`), never your write-up; and
  it returns a **number against a threshold fixed before the findings were seen**, because
  a paragraph of hedging is a judgement you then re-judge.
  ([findings §1, §4, §4a](../skills/sota/rules/03-audit-findings.md))
- **A result you saw once** — where the evidence is a *behaviour* (a crash, a race, a
  timing bypass, anything an agent or a sampled model produced), it is reproduced **N of
  N** and both numbers are reported: `1/1` and `3/3` are typeset identically and mean
  different things. On a repeat audit the **yield curve** is read too — count falling while
  difficulty rises. A flat count wave after wave is a statement about the audit, not the
  code. ([findings §2](../skills/sota/rules/03-audit-findings.md),
  [methodology §4](../skills/sota/rules/01-audit-methodology.md))
- **A control that works, on some of the sites it's credited with** — not inert, not
  missing: a real containment check guarding one channel of five, a `disable_tools=True`
  passed at 2 call sites of 6, a path guard on 9 target walks of 61. Every signal is a
  working control's signal, because on the guarded subset it is one. The audit move is a
  **census** — enumerate the protected *operation*, mark each call site, report the ratio —
  and the API fix is that a parameter selecting a trust boundary **defaults to the closed
  side**. The population has a second axis, the principals it runs as: `pam_faillock` returns
  success when it cannot open its tally, so a 0700 tally directory recorded no lock-screen
  failures (PAM runs as the user there) while every root-run test passed.
  ([code-security rules/14 §6](../skills/sota-code-security/rules/14-control-not-in-force.md))
- **Security prose the code no longer keeps** — "containment is applied at every target
  walk" (it was 9 of 61); "no function-calling, no shell — this RCE mechanism is NOT
  APPLICABLE" (tools were on by default). Each had been true when written. Most such
  claims are universally quantified and therefore falsifiable **by counting**, and a
  wrong *NOT APPLICABLE* is the worst case: it cancels the next reader's own
  investigation. ([code-security rules/14 §7](../skills/sota-code-security/rules/14-control-not-in-force.md))
- **Your own tool, ingesting somebody else's repository** — scanners, SAST wrappers,
  review bots and agentic analysers run on a maintainer's machine with that identity's
  credentials, and the target is the attacker. Four legs, usually owned by four people:
  staging that dereferences symlinks out of the tree, "static" analysis that evaluates
  target-controlled build metadata, an LLM step spawned with tools live and the parent's
  `cwd`, and egress left on by default. "Buildless" is no defence: measured on CodeQL
  2.27.3, Rust `--build-mode=none` ran a target's `rustc-wrapper`, `build.rs` and proc
  macro, and `cargo metadata`, `tree` and `fetch` each ran a repository's `rustc-wrapper`.
  ([sandboxing rules/05 §7](../skills/sota-sandboxing/rules/05-ai-agent-sandboxing.md),
  [rust rules/07 §4a](../skills/sota-rust/rules/07-tooling-ci.md))
- **Absence claims** — "no hardcoded secrets remain" is the one finding nobody can
  falsify: a narrow search and a true absence produce identical output. Any absence
  claim needs a widened search **plus a second independent method**, with the search
  stated. ([findings §2, §4](../skills/sota/rules/03-audit-findings.md))
- **Controls keyed to a neighbouring setting** — the predicate reads a *proxy* that agrees
  with the real dependency right up until someone configures the two apart, three files
  away. A **coupling** defect: the control's own site never changes, so neither per-file
  review nor a per-gate probe can see it — the signature is a control that silently stops
  at the moment it starts mattering. Field-reported 2026-08-26 with two shell shapes that
  fail the same way: a **process substitution** whose producer failed (its exit status is
  unreachable, so zero lines reads as success) and an "append" to a keyed store that is
  really an **upsert**, silently deleting the link target of a hash chain on the second run.
  The audit for this class is **the proxy question**, which the usual falsification question
  cannot answer: *is this the thing I actually depend on, or something that currently agrees
  with it — and who can change one without the other, and would I find out?* A control that
  is **correctly enforcing the wrong predicate** is not inert, so "would anything observable
  differ?" answers *yes* while the control is still wrong.
- **A filter that matches more than it names** — a noise filter tested against a substring
  of the whole serialized record also matches key names and enum values:
  `contains(.message, "probe")`, written for liveness probes, dropped every eBPF
  `process_kprobe` event while the sensor kept emitting them (field-reported 2026-11-07).
  Its shell twin is a key-restricted dedupe: `sort -u -k2,3` keeps one line per *key*, so a
  distinct record vanishes at exit 0. Both pass any check that reads the filter instead of
  counting what came out; the audit counts at the sink, one event per type
  ([observability rules/01](../skills/sota-observability/rules/01-structured-logging.md) §7,
  [shell rules/09](../skills/sota-shell-scripting/rules/09-listing-and-selection.md) §5a).
- **A command that is right on the rendered page and wrong in the raw file** — escaping `|`
  as `\|` keeps a Markdown table intact on GitHub, but an agent, `cat` or a diff reads the
  raw bytes, and a single-quoted ERE reads `\|` as a literal pipe, so the copied search
  matches nothing (2 lines intended, 0 copied, on four searchers;
  [docs-workflow rules/02](../skills/sota-docs-workflow/rules/02-api-reference-changelogs.md) §1).
- **A published evaluation result that does not reproduce** — a score under a token cap that
  mixes completion rate with accuracy, a best-of-k picked on the same set it reports, the
  strongest official baseline left out, a green suite whose only exact asserts pin an integrity
  file. Replay the result through the committed gate that accepted it, and report the number
  once from a held-out set ([llm-engineering rules/01](../skills/sota-llm-engineering/rules/01-evals.md) §8,
  [ml-engineering rules/04](../skills/sota-ml-engineering/rules/04-evaluation-validation.md) §2,
  [code-security rules/10](../skills/sota-code-security/rules/10-silent-control-failure.md) §1).

**Where this is *not* backed by a number:** the measured lift is in BUILD
(completeness, freshness). **Nine audit instruments across four designs sit at
+0.00, and a tenth read a registered null too** — recognition (snippets, cross-file repo, precision), procedure (does the model
actually mutate the control and re-run the build), question-set (an unscoped
"audit this repository", with defect classes outside the standard repertoire), and,
since 2026-08-14, a **real repository at a real vulnerable commit** — the one design a
synthetic fixture provably could not stand in for, because a planted defect is a
deviation from its filler and agents find deviations without security reasoning. That
last one is the strongest form of the test and it closed the question: across 16 real
BOLA sites in Harbor v2.5.1 both arms recalled **15/16**, and across 59 blinded
findings both scored precision **1.00**. A frontier model handed the code is already at
ceiling — on synthetic code, on real code, and when you stop telling it what to look
for. The audit half is justified by gap analysis and by real defects it found in this
repo — **not by a measured lift**, and it is reported that way rather than implied.
This paragraph once said there would be no tenth accuracy instrument. One was built on
2026-09-12 ([COMMENT-TRIAGE](../evals/results/2026-09-12/COMMENT-TRIAGE.md)) and read a
registered null. A different *dependent variable* (time-to-find, report usability, reach
for a non-expert) is still untested.
**Two numbers landed 2026-09-10, both pre-registered before any call.** The router's
**terminal self-audit** (BUILD step 4) is no longer only a mechanism: under 400 lines of
competing rules prose, removing it costs **−0.05**, and it recovers **+0.062** — SE 0.019,
**95% CI [+0.024, +0.099]**, the first interval here excluding zero on that step
([GATE-ABSORPTION](../evals/results/2026-09-09/GATE-ABSORPTION-N3.md)). And the **conflict
rate** between two skills loaded together — the one failure mode with a real incident
behind it — measured **0.176 verified** against 0.353 judge-reported, which **refuted** our
own prior that conflicts are rare. The gap between those two numbers is the story: 3 of 11
reported conflicts quoted sentences that were **not in the files named**, and the judge
could not see the router, which is where conflict resolution lives
([CONFLICT-RATE](../evals/results/2026-09-09/CONFLICT-RATE.md)).

[Every null, the retraction, and the pre-registered predictions that were wrong →](../evals/results/RESULTS.md)

### How the numbers are kept honest

The measurement discipline is the part that is hard to copy, so it is worth stating
plainly. Every item below is in the repo, not a claim about it:

- **Nulls are published, not buried.** **Eleven** +0.00 rows (counted 2026-09-24) sit on the
  [scoreboard](../evals/results/RESULTS.md) next to the +0.39 — including the ones that
  say, in our own words, that the audit half of this library adds nothing a good model
  doesn't already do. That null is *why* the defect-avoidance result above matters: we
  went looking for value where our own measurements said there wasn't any, and reported
  both. (This line read "seven" until 2026-08-21 — it was understating the count.)
- **A lift was retracted.** An early +0.07 on inert-control detection did not
  reproduce when the sample grew from 15 to 49 cases. It was withdrawn and the
  retraction is documented rather than quietly dropped.
- **Routing is re-measured on a clock, not only on a diff.** `scripts/routing-baseline.sh`
  re-runs the description classifier locally, and a monthly job goes red when that stamp is
  older than 3 months, because a model release can move routing with no change here.
- **The gates are proven able to fail.** `scripts/check-negative-controls.sh` runs
  in CI as its own job: it injects a known-bad per invariant into a disposable git
  worktree and requires *the intended check* to be the one that complains — a
  non-zero exit for any other reason is reported as a false pass, not a catch.
  A passing gate proves the tree is clean; only this proves the gate still works.
- **Predictions are pre-registered.** Before the 2026-07-30 audit experiments ran,
  the expected numbers and ranges were committed and pushed
  ([PRE-REGISTRATION.md](../evals/results/2026-07-30/PRE-REGISTRATION.md)). Both
  predictions turned out wrong — one by three times its own lower bound — and are
  reported as wrong.
- **The scorers are themselves tested.** A mutation probe once replaced a scoring
  function with `return 1.0` and nothing noticed; the golden tests that now run in CI
  were watched to fail against that exact mutation first.
- **The eval runners carry a duration baseline.** Each run records to a local ledger
  and the next run of the same runner prints the delta — `[run-completeness elapsed
  12.3s over 7 cases | previous 380.0s — 30.9x faster]` — because "finished far faster
  than the work allows" is a *comparison*, and a duration without its denominator says
  nothing. A swing over 5× is flagged for a human; nothing is gated on time.
  That ledger was itself a **shared sink** until 2026-09-02 — `--selftest` runs and
  aborts landed in it in the same shape as measurements (**46 of 60 rows**), which
  had quietly disarmed the comparison for the most-run runner. Runs now mark
  completion, and only a completed run can be a baseline.
- **The library is applied to itself, and it finds things.** Its own
  dead-path rules caught this repo's CI gates passing over **zero files** — green,
  exit 0, examining nothing — and the fix was verified by re-running the mutation.
  The same lens later caught this repo's **secret scan**: `gitleaks` prints
  `179 commits scanned`, and nobody read it. In a shallow clone it scans **1 of
  179**, prints `no leaks found`, and exits 0 — a green scan over 0.5% of history,
  with one CI setting the only thing preventing it. CI now asserts the scope —
  and since 2026-10-27 counts it against `git rev-list --all`, after a field report showed
  `gitleaks` skips **merge commits** by default (here 707 of 713 scanned, all clean).
  Two more, both 2026-09-04. **Two releases had shipped and were never tagged** — a
  CHANGELOG entry, a version bump, a merge, and no tag: unreachable by `git tag`, and
  invisible because the one version gate checked only that a tag is never *ahead* of
  `VERSION`. And an eval runner had been a **dead runner** for six days — its ablation
  target moved to another file in a split, so its guard refused every run. The guard was
  right; what failed is that the smoke harness rendered it as a bland `ok`, the same
  string it prints for a runner that merely wants arguments.

The point is not that every number is flattering. It is that you can tell which ones
are load-bearing, because the ones that aren't are labelled.
