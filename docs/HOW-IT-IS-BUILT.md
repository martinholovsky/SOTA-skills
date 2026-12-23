# How the library is built, and contributing to it

Moved here from the README on 2026-12-17, text unchanged, so the README fits on one screen. [Back to the README](../README.md).

## Structure

```
skills/
  sota/                          # master router — start here
    SKILL.md                     # routing, operating principles, workflows
    rules/
      01-audit-methodology.md    # how to run an audit: scoping, tooling, triage
      02-build-workflow.md       # the four BUILD steps and where they are mirrored
      03-audit-findings.md       # severity, evidence, refutation, reporting
      04-library-map.md          # the library map — which rules/NN holds what.
                                 # Offloaded out of the router 2026-09-02:
                                 # 16,997 -> 13,415 tokens per load, measured
  sota-<domain>/
    SKILL.md                     # when to use, BUILD/AUDIT workflows,
                                 # severity conventions, rules index, top-10
    rules/
      NN-<topic>.md              # ≤ 500 lines each (the cap), ends with an Audit checklist
      ...
profiles/
  <user>.md                      # personal stack defaults consulted by router
```

Every skill works in two modes:

- **BUILD** — apply the rules while designing/writing code.
- **AUDIT** — review existing code; findings are emitted as
  `file:line | rule violated | severity (Critical/High/Medium/Low/Info) |
  effort (trivial/small/medium/large) | fix`.

Three cross-cutting pieces live outside the domain skills:

- `skills/sota/rules/01-audit-methodology.md` — how to run an audit: scoping,
  a verified static-analysis tool matrix, triage discipline, and audit hygiene.
- `skills/sota/rules/03-audit-findings.md` — what happens to what it finds: the
  severity model (a Critical/High must name its exploit chain leg by leg), the
  evidence standard, the decision-ledger pass, adversarial refutation, and the
  report template (executive summary → findings → roadmap by
  risk-reduction-per-effort).
- `profiles/` — per-user stack profiles: the default in BUILD mode, the
  expected baseline in AUDIT mode — keeping the library generic and shareable.

## How it works

Claude Code matches your prompt against each skill's frontmatter description
and loads what's relevant automatically — you don't have to name a skill.
Naming one (or the `sota` router) just makes the routing explicit. From there:

1. The skill's `SKILL.md` loads first (workflows, severity conventions, an
   index of its `rules/` files). Only the rules files matching your task are
   read — never the whole library.
2. **BUILD mode** applies the rules while writing code and self-checks the
   diff against each loaded rules file's Audit checklist before presenting it.
3. **AUDIT mode** hunts violations and reports findings as
   `file:line | rule | severity | effort | fix`. A full audit runs seven passes:
   recon → threat model → per-domain passes → **silent-control pass** (does each
   control confirmed to exist actually *do* anything?) → **decision-ledger review**
   → findings → **refute before reporting**. Scoping, evidence standard, severity
   model and report structure come from `sota/rules/03-audit-findings.md` (scoping
   and tooling from `rules/01`); the report ends in a roadmap sequenced by
   risk-reduction-per-effort. A verdict carried over from an earlier audit is bound to
   the commit it was made at and expires when that code changes, so a "fixed" finding
   that reappears stays open as a **possible regression**, never a duplicate
   (`sota/rules/05` §4); the threat-model pass also mines version control for
   **past security fixes** and hunts each fixed class across the rest of the code
   (`sota-threat-modeling` rules/06).
4. If `profiles/<you>.md` exists, its stack choices are BUILD defaults and the
   AUDIT baseline (deviations get flagged).

**It scales the rigour to the stakes, and names the level it chose.** A spike, a
one-off script or a local experiment gets built and *labelled* as a prototype, with
one line on what was left out — the full treatment is not applied to throwaway code.
But anything reachable by an untrusted caller, or touching money, credentials or
another tenant's data, gets it *whether or not the request said "quick"*. The
load-bearing half is the labelling: **an unnamed shortcut is not a prototype**, so
proportionality is something the library grants out loud rather than something it
does silently (operating principle 9).

## Conventions

- Every rules file ends with an **Audit checklist** (yes/no questions, often
  with grep/lint patterns to hunt violations).
- Severity scale everywhere: **Critical** (exploitable/data loss) · **High**
  (fix this sprint) · **Medium** (bounded impact) · **Low** (hygiene) ·
  **Info** (observations, no direct risk). Each finding also carries an
  **effort** estimate (trivial/small/medium/large) so remediation can be
  sequenced by risk-reduction-per-effort.
- Each SKILL.md carries a **top-10 non-negotiables** list — apply these
  unconditionally; load detailed rules files only as the task demands.
- Borderline severities state the deciding assumption; unconfirmed findings
  are marked "needs verification", never asserted.
- **A negative claim needs more proof than a positive one.** "No instances of X"
  and "I only looked one way" are indistinguishable from the outside, so an
  absence claim requires a widened search plus a **second independent method**,
  and the search actually run is stated.
- **A positive observation must show effect, not existence** — the request it
  rejected, the log line it emitted, the test that fails when it's disabled.
  An inert control praised as a strength is the worst reporting error available.
- **Publishing under someone else's name raises the evidence bar.** A finding for
  the person who asked is cheap to retract; the same claim posted as them — a
  **pull request** review comment, an issue, a commit message upstream — is public,
  attributed and permanent. Verify by execution rather than inference, say what you
  did not test, and never publish on someone's behalf without their approval of the
  final text.

## Contributing in detail

See [CONTRIBUTING.md](../CONTRIBUTING.md). The short version: keep skills generic,
verify fast-moving claims against primary sources, keep **skill** files
(`skills/**`) ≤ 500 lines — that cap keeps incremental rule loading working and
does not apply to README/CHANGELOG/`docs/`, which are read by humans — and end
each rules file with an audit checklist — **exactly one**, since appending a
section's bullets under a fresh heading strands them where a reader has already
stopped. **45 invariants** enforce this in `scripts/check-invariants.sh`
(pre-commit + CI — the one-line-each table with the incident behind each one is
[docs/INVARIANTS.md](INVARIANTS.md)), covering line caps, checklist placement *and uniqueness*,
description limits, version and count drift, router completeness,
internal link resolution, every rules file being reachable from its skill's index,
a single `[Unreleased]` CHANGELOG entry, the `LAST-VERIFIED` stamp moving only
with a sweep, a rendered `assets/*.png` never being older than the `*.html` it
comes from, every scoreboard row declaring its sample size, a release
declaring the **front door** terms its new capabilities landed on, **a release
that edits a skill `description` declaring a routing check** — a description is
the whole auto-load classifier, so changing one competes for every neighbour's
traffic — every `§` reference resolving, every check having a known-bad, every
shipped CHANGELOG version carrying a git tag and its own link reference, every
eval runner being named in the harness's own README, the roadmap's open set
agreeing with itself, every eval case set declaring how its cases were chosen,
no audit-checklist bullet being stranded inside a code fence, **no absence reported
through a stderr-suppressed `|| echo`** — `cmd 2>/dev/null || echo "missing X"` fires on
*every* non-zero exit, so it **manufactures findings about other people's code**, and it
shipped in nine of these skills until a field report caught it — no grep probe whose
`--include` filters out the very file it names, **no version pin on a claim about what is
current** (a "latest release is X.Y" rots silently; the rules say "latest stable" and keep
version numbers for boundaries such as "fixed in"), and **every top-level area
declaring which gates cover it**, because enforcement density is uneven and an ungated area
looks exactly like a covered one (the *Coverage by area* table in
[docs/CONVENTIONS-LEDGER.md](CONVENTIONS-LEDGER.md)) — plus gitleaks
(full-history scan in CI; per-commit via the pre-commit hook) and zizmor (workflows,
`dependabot.yml` and `.pre-commit-config.yaml`, offline, in CI and as a pre-commit hook;
`sota-devsecops` rules/05 §5.9).

**What the invariants deliberately do not check is whether a rule is *true*.** They are
structural; an external audit found 19 wrong statements with all of them green. The
measurable slice is behaviour against the library *before* your change —
`evals/run-prompt-independence.py` builds its comparison arm from `git show <ref>:<path>`, so
it reads the real prior text rather than a mirror that drifts. When a prose edit is worth that
run, and the four shapes that are not:
[docs/PROSE-REGRESSION.md](PROSE-REGRESSION.md).

Separately, [`scripts/check-claims.sh`](../scripts/check-claims.sh) re-runs the library's
**executable claims** — the ones a rule's advice actually rests on — on **both Linux and
macOS** every CI run, because several are *platform splits* and one runner can only confirm
its own half. A measurement nobody re-runs rots silently, and it rots in the direction of the
recommendation: `sota-shell-scripting` rules/05 §3b shipped with GNU `sed` marked *not
verified* because the binary was absent locally, and measuring it **inverted the advice**.
The harness refuted one of its own on its first run. Ideas taken from outside the repo are recorded with a
verdict and reason in [docs/ADOPTION-LOG.md](ADOPTION-LOG.md), so a
rejection isn't re-litigated. Security issues and conduct:
[SECURITY.md](../SECURITY.md), [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md).
