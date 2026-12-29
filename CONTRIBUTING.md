# Contributing to SOTA-skills

Thanks for helping improve the library. SOTA-skills is a collection of Markdown
skills that an AI assistant reads to build and audit software using
state-of-the-art practices, plus the hooks, installer and test scripts around them.
Most contributions are edits to Markdown. All of them are held to a few hard invariants.

By contributing you agree your contribution is licensed under
[CC BY 4.0](LICENSE), the same as the rest of the library.

## Ground rules

1. **Keep it generic.** The library must apply to anyone. Do not hard-code one
   person's or company's stack, project names, or infrastructure. Name products
   only as neutral *examples* ("e.g. PostgreSQL"), never as an assumption about
   the reader ("you run PostgreSQL"). Personalization belongs in a local
   `profiles/<you>.md`, which is git-ignored and never committed.
2. **Verify every claim.** Fast-moving facts (versions, specs, advisories,
   regulations) must be checked against a **primary source** — a spec, vendor
   doc, CVE/CWE, or official release — and cited. Prefer "needs verification"
   over a confident guess. The library's value is that its claims hold up.
   Corollary — **no rot-prone version pins**: never write "the current release
   is X.Y"; say "latest stable, verify at the official source". Version
   numbers are for semantic boundaries only ("GA since", "fixed in", CVE fix
   versions, spec editions). Recommend maintained tools; when one goes EOL,
   point at its maintained successor and keep a one-line EOL note. **Invariant 38** enforces
   the pin half: `scripts/lib/check-version-pins.py` flags a claim about what is current or
   latest that carries a number ("iOS 26 current", "Baseline: Java 25 LTS", "(2026 baseline)").
   A dated measurement ("verified 2026-07-09: …") is provenance and passes, but only for the
   claim it sits beside; an event date ("reached EOL 2026-06", "until 2026-07-31") dates the
   event, not a pin next to it.
3. **Stay lean — instruction files only.** Every **skill** file
   (`skills/*/SKILL.md`, `skills/*/rules/*.md`) is **≤ 500 lines** so skills load
   incrementally without blowing the context window. Nothing else in the repo has
   a line cap. If a topic outgrows that, split it into another `rules/NN-topic.md`.
   The cap is load-bearing *only* there: README, CHANGELOG and `docs/` are read
   by humans and agents rather than loaded as skills, so they are deliberately
   **uncapped** (decided 2026-07-15, PR #100) — navigability there comes from a
   table of contents and [docs/README.md](docs/README.md), one line per document (invariant 45).

## Repository layout

```
skills/
  sota/                       # master router — routing + operating principles
  sota-<domain>/
    SKILL.md                  # when-to-use, BUILD/AUDIT workflows,
                              # top-10 non-negotiables, rules index
    rules/
      01-<topic>.md           # ≤500 lines, ends with "## Audit checklist"
      02-<topic>.md
profiles/
  example.md.template         # copy to profiles/<you>.md (git-ignored)
scripts/check-invariants.sh   # the invariants below, enforced
AGENTS.md                     # guidance for AI assistants working on the repo
                              # (CLAUDE.md and GEMINI.md are symlinks to it)
```

## Where this repo's data lives

Before creating, moving or deleting data that git does not hold, place it by this table. The
classes are [`sota-docs-workflow` rules/06](skills/sota-docs-workflow/rules/06-where-project-data-lives.md);
these are this repository's places for them.

| Class | Here | Rule |
|---|---|---|
| 1 Tracked | `skills/`, `commands/`, `scripts/` (with `scripts/probe-fixtures/`), `evals/` cases and committed results, `docs/` | anything a ledger row, CHANGELOG entry or commit message cites lives here, or its regenerate command is written beside it |
| 2 Kept, not committed | field reports and their extracts (`FIELD-REPORT-*.local.md`, `*-EXTRACT.local.md`): `/sota-report` writes them to the machine's inbox, `${SOTA_FIELD_REPORTS:-~/.local/share/sota-skills/field-reports}`, outside every repository, and intake reads them **there** (since 2026-11-24; the reports at the checkout root, where `*.local.md` is ignored, were moved in by earlier intakes and stay); `offline/` (external sources and analysis outputs, often licence-restricted, each folder with its own README); `evals/results/durations.tsv` (the runners' duration ledger, machine-local by design); `profiles/<you>.md`; `.denylist.local`; `.env` (API keys); a maintainer's agent memory if kept in the checkout (`.claude-memory/`, excluded through `.git/info/exclude`, never the tracked `.gitignore`) | never deleted without the operator; a ledger entry records a report's line count and `sha256` because the report itself is not committed |
| 3 Rebuildable | `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.cache/` (the embedding cache of `scripts/semantic-dup-scan.py`) | delete freely; no gate may depend on them |
| 4 Ephemeral | worktrees (`git worktree add ../<dir>`), removed once merged; an agent's scratchpad | never cited; **a worktree carries no class-2 file**, so copy `.denylist.local` into it before pushing, or the local denylist check runs with generic patterns only |
| Machine-bound | the skill links `install.sh` creates, the hooks it registers in the agent's settings, an agent's memory store (one per path spelling of this checkout), `gh` auth | recreate with `scripts/install.sh`, then `scripts/verify-setup.sh` |

## Anatomy of a skill

**`SKILL.md`**

- YAML frontmatter with exactly two fields: `name` and `description`. If the
  description contains a colon, use a block scalar (`>` or `|`) so the YAML stays
  valid. Per the [Agent Skills spec][skills-spec], `name` is ≤ 64 chars
  (lowercase, digits, hyphens) and `description` is **≤ 1024 characters** — a
  loader skips any skill whose description exceeds the cap, so keep it tight
  (trim prose before trigger keywords). Enforced by invariant 4 below.
- A `description` that says *when* to use the skill (BUILD and AUDIT triggers)
  and a list of trigger keywords — Claude Code matches prompts against this.
- Body: a short "when to use", a **BUILD** workflow and an **AUDIT** workflow, a
  **top-10 non-negotiables** list, and a **rules index** table pointing at the
  `rules/` files.

**`rules/NN-topic.md`**

- Roughly 80–350 lines of concrete, current guidance with short examples
  (a target, not a floor — compact rules files are fine; the hard cap is 500).
- Ends with an **`## Audit checklist`** — yes/no questions, ideally with
  grep/lint patterns, so the rule can be used to hunt violations.
- **Every `grep` probe in a checklist must run** — CI's executable-claims job runs each one
  under bash on BSD and GNU grep (`scripts/check-checklist-probes.py`) and fails on an exit 2
  that is not a missing path, because under `2>/dev/null` a probe that never ran reads as a
  clean codebase. Inside a code span a backslash is literal: write `\[`, never `\\[` (two
  probes were dead for four weeks that way). A probe containing a backtick goes in a
  ``` ``double-backtick`` ``` span, or the span ends early. Running is not correctness: also
  run it once on a fixture it should match. **A probe that hands a file list to `xargs` NUL-separates
  it** (`grep --null -rl … | xargs -0 …`): a blank-split path with a space reaches the next grep as
  two words and reads as clean. The same job fails the blank-split shape as `SPLIT`, and the
  fixture keeps its hit under a directory whose name holds a space, so it proves the separation.
  **A `| grep -v` that excludes by line content anchors past the `path:line:` prefix**
  (`grep -vE '^[^:]+:[0-9]+:.*(PAT)'`): unanchored, a hit inside `sanitizers/` or `record/` is dropped
  because its *path* matches, and the item reads clean (ROADMAP 101 anchored 142). Leave it unanchored
  only when the path match is the point (`grep -v test`), and give the fixture a hit under a
  directory the pattern matches.
- **The two halves must correspond, in both directions.** Invariant 2 checks the
  checklist *exists*; nothing checks that it matches the guidance above it, and the
  mismatch is silent either way:
  - **A checklist item with no build rule** tells an auditor to flag something the
    build half never told anyone to do. That is the direction that wastes other
    people's time — a team follows the library, ships, and is then marked down by the
    same library. If an item has no counterpart above it, either add the build rule or
    move the item to the file that owns it.
  - **A build rule with no checklist item** is the more common direction (it is the
    library's most frequently rediscovered gap — see `docs/ADOPTION-LOG.md`): the rule
    is stated, often more than once, and no one wrote down how an auditor would detect
    the violation. When adding a build rule, ask separately *how would I find this in
    someone else's codebase* — and if the honest answer is "you would not", say so in
    the rule rather than leaving a silent hole.
  - **The exception, stated so it is not treated as a defect:** advisory sections
    ("prefer X where it fits") and sections whose check genuinely lives in a sibling
    skill do not need a local item. Cross-reference the owner instead, and say so under the
    heading — `*(advisory)*` or `*(audited in [`sota-x` rules/NN](…) §M)*` — which is what
    invariant 43 reads. Every other new section is cited `(§N)` by an item in its own checklist.
  This is a **judgement** convention and is deliberately not gated — see
  [docs/CONVENTIONS-LEDGER.md](docs/CONVENTIONS-LEDGER.md) for the measurement that
  showed why a mechanical version does not work.
- Fast-moving claims must be verified against primary sources when written.
  Library-wide re-verification is tracked by the root **`LAST-VERIFIED`** file
  (YYYY-MM-DD of the last full-library sweep: per-skill research against
  primary sources, findings adversarially verified, fixes applied). Update it
  only after such a sweep — not on ordinary edits. A monthly CI job
  (`scripts/check-freshness.sh`) goes red when the stamp exceeds the
  re-verify window (**6 months**). Do not add per-file `<!-- last-verified -->`
  line-1 markers (retired convention; the script warns about strays). The
  step-by-step sweep runbook is [docs/MAINTENANCE.md](docs/MAINTENANCE.md).

**Findings format** (AUDIT mode, used throughout):

```
file:line | rule violated | severity | effort | fix
```

- Severity: **Critical** · **High** · **Medium** · **Low** · **Info**
- Effort: **trivial** · **small** · **medium** · **large**

Borderline severities should state the deciding assumption; unconfirmed findings
are marked "needs verification", never asserted.

## Every intaken claim records how it was verified — and ships the check if it can

A rule that rests on a measurement is only as good as the measurement, and a measurement
nobody re-runs rots silently. So:

**1. Record how you verified it.** In the `docs/ADOPTION-LOG.md` entry, per claim: the
command or source, and the result. *"Reproduced in a container: `kernel-headers-4.18.0-553…`
declares `BPF_MAP_TYPE_RINGBUF`"* is a record. *"Verified"* is not.

**This covers the sentences you write, not only the ones you take in.** Any sentence your change
adds that states a tool behaviour or a mechanism either has the command that measured it in the
ledger row, or is worded as an observation ("in the field case …"). It is a review step, not a
gate: no script can tell a measured sentence from a guessed one. Field-reported 2026-10-22: one
intake session wrote four unmeasured mechanisms into rule text in a single afternoon, with router
principle 0 in context. All four were caught only because the author re-read each edit before
staging.

**2. If the claim is executable and deterministic, ship the check** in
[`scripts/check-claims.sh`](scripts/check-claims.sh), naming the rule it backs. It runs on
**Linux and macOS** in CI, because several of these claims are *platform splits* and a single
runner can only confirm its own half. Add the new claim's ID to `ALL_IDS` and to the share of a
host that has its tool (`CI_MUST_LINUX` or `CI_MUST_MACOS`): under `--ci-host` each CI job fails
if it skips a claim in its share, and both fail on an ID that is in no share.

**3. If it is not executable, say so in the rule** — and be precise about which part is
unmeasured. This is the rule that has actually bitten: `rules/05` §3b shipped with GNU `sed`
marked *not verified* because it was absent locally, and **the unverified cell was carrying
the recommendation**. Measuring it inverted the advice. So:

> **When an unverified value would change the recommendation, it is a blocker, not a
> caveat.** Measure it, or give no recommendation.

It bit again on 2026-10-28: `sota-rust` rules/07 §4a said "other config surfaces were not
measured" beside a runnable read-only `cargo metadata` recipe, and measuring them showed the
recipe ran checkout-chosen code. A recipe next to an unmeasured caveat is the same blocker.

A container usually settles it in two minutes — distro behaviour, package contents, a tool's
exit code on an edge case. Check for a runtime (`podman machine list`, `docker info`) before
writing "not verified".

**What is deliberately NOT tested**, and why the gate is scoped rather than universal: 218
claims across 92 skill files say "measured", and most are not executable — network reads of
third-party sites, runs costing live API calls, facts about a kernel. Asserting a value that
**changes by design** (the `endoflife.date` rows behind `sota-devsecops` rules/03 §3.9) would
make CI red on a correct world, and a flaky gate gets disabled, leaving you worse off than
the prose ([docs/CONVENTIONS-LEDGER.md](docs/CONVENTIONS-LEDGER.md)). The harness therefore
covers deterministic and platform-split claims only, **skips loudly** when a binary is
absent, and **fails when zero claims execute**.

## When a rule keeps being broken, change the construct — not the warning

A rule that readers break *after reading it* does not need stronger wording. Adding a second
warning is the intervention the evidence says does not work, and this repository has the
evidence:

- The `rg -r` / `--replace` confusion recurred **three times in one session**, the third time
  with the note about it in context. `sota-code-security` rules/15 §2.1 records the
  conclusion — *the reflex comes from muscle memory that a note does not reach.*
- The `cmd; echo "EXIT=$?"` trap (the trailing `echo` makes the shell's status 0 whatever
  `cmd` did) was broken by two different people on the same day, both of whom had the rule in
  front of them. What fixed it was not a reminder but a **different construct**:
  `cmd > log 2>&1; st=$?; tail log; exit "$st"` — one edit, and the next genuine failure was
  reported as a failure.

So, when writing guidance here:

- **Lead with the safe construct and mention the trap second.** A reader copies the first
  code block. If the safe form is the one they copy, the warning becomes a explanation rather
  than a defence.
- **Prefer a rule that changes what you type over one that asks you to remember.** "Redirect
  to a file and check `$?`" beats "be careful with pipelines"; "enumerate mode `100644`"
  beats "watch out for symlinks".
- **Where neither is possible, budget for *noticing* rather than remembering** — name the
  tell (an implausible result, a suspiciously round number, output that contradicts the file
  you are about to open) instead of restating the rule.
- **Count the recurrences before adding words.** A third statement of a rule that has already
  failed twice is evidence the format is wrong, not that the reader was careless.

## Before a new hook may refuse a command

Replay it over recorded sessions first (`scripts/action-rules-hook.py --replay` shows how), read
every call it would have refused, and write in the change how many calls you replayed and how
many of the refused ones were good commands. A hook that stops good work gets switched off, and
its useful checks go with it. This is a habit, not a gate (decided 2026-12-27).

## The invariants (enforced)

`scripts/check-invariants.sh` runs in pre-commit and CI and fails the build on the list
below. The **one-line-each table**, with the real incident behind every check, is
[docs/INVARIANTS.md](docs/INVARIANTS.md) — offloaded out of `AGENTS.md` on 2026-09-13 so
that adding an invariant stops costing a line of the always-loaded budget. This section is
the "what it means for your PR" version; that table is the index.

1. any **skill** Markdown (`skills/*/SKILL.md` or `skills/*/rules/*.md`) over
   **500 lines** — **only instruction files are capped**: a file is capped iff an
   agent loads it *as instructions*. Everything else in the repo (README,
   CHANGELOG, `docs/`, `evals/`, scripts) is uncapped prose or code, decided
   2026-07-15;
2. any `skills/*/rules/*.md` that doesn't **end** with an
   **`## Audit checklist`** (it must be the file's last `## ` heading), or that
   carries **more than one** — appending a section's bullets under a fresh
   heading rather than into the existing checklist passes the last-heading test
   and strands them where a reader has already stopped. Five files shipped that
   way, six bullets in total, all fixed 2026-09-09;
3. any **internal/private reference** leaking into tracked files (the private
   pattern list is intentionally not in the repo; PRs from forks run the
   generic checks and the maintainer's CI runs the full list);

   The list lives in **two places that cannot see each other**: `.denylist.local`
   (git-ignored) for the pre-commit hook, and the `SOTA_DENYLIST` repository
   secret for CI. The secret is **write-only** — nothing can read it back to diff
   it — so a pattern added to one place and not the other leaves a gate that is
   green in one lane and blocking in the other. Add a new name to **both**, in
   the same sitting.

   **A green check 3 means "no match", which is not the same as "clean".** On
   2026-08-11 a sweep found a project name in two tracked docs that the check had
   passed over for a month, because the name was simply not in the list — the
   guard's predicate did not cover its own target (`sota-code-security/rules/15`
   §3, in our own machinery). When your set of private names changes, the list is
   what has to change; the check will not discover the gap for you.

   **To prove the secret is live, use the canary — never a real name.** Both
   copies of the list carry one synthetic pattern that matches nothing real
   (see the comment in `.denylist.local`). Push a branch with a file containing
   it and check 3 must fail; that demonstrates the secret is loaded, parsed and
   blocking, while the only string reaching the **public** CI log is an invented
   one. Probing with a real internal name would publish exactly what the control
   exists to suppress. The canary literal must never appear in a tracked file
   either — it is on the list, so it would fail the build permanently.
4. any `skills/*/SKILL.md` `description` over **1024 characters** (the Agent
   Skills cap) or written as an unquoted inline scalar containing `: ` —
   invalid YAML that makes loaders skip the skill; use `description: >-`.
   Also rejected: an **XML tag** in `name` or `description`, and a reserved
   word (`anthropic`, `claude`) in `name` — both stated in Anthropic's Agent
   Skills reference. `sota-dotnet` carried `Span<T>/Memory<T>`, a well-formed
   XML start tag, until 2026-08-02.
   (Check 4 needs `python3`, and is skipped with a warning if it is absent
   locally — CI always enforces it.)
5. **version drift**: `VERSION`, `plugin.json`, and the CHANGELOG top entry
   must agree; the newest `v*` tag must never be ahead of `VERSION`;
6. **count drift**: the exact-count surfaces (README badge/hero, router body,
   plugin/marketplace descriptions) must match a recount of the `skills/`
   tree — adding or removing a skills file means updating them in the same
   PR. The social-preview pill and README alt carry an **"N+" floor** instead
   (checked only against dropping below it), so the image needs no per-release
   re-render.
7. **router drift**: every domain skill must appear in the router's routing
   table (`skills/sota/SKILL.md`) AND its library map (`skills/sota/rules/04-library-map.md`) — adding a skill
   means updating both.
8. **link rot**: every relative Markdown link to a `*.md` target (in any
   tracked `*.md`) must resolve — a moved or renamed file can't leave a dead
   link behind. Scoped to `*.md` targets to avoid false-positives on
   `[text](x)`-shaped prose/code; needs `python3` (skipped-with-warning if
   absent locally, enforced in CI). Adopted from the training-knowledge-vault
   vault-doctor (see [docs/ADOPTION-LOG.md](docs/ADOPTION-LOG.md)).
9. **duplicate `[Unreleased]`**: `CHANGELOG.md` may carry at most one
   `## [Unreleased]` heading, and it must be the topmost entry; the archive
   files carry none. Practical effect for contributors: if `[Unreleased]`
   already exists, **add to it** — don't open a second one. Invariant 5 only
   inspects the first `## [` heading, so duplicates below it used to pass CI
   (two PRs did exactly that on 2026-07-28).
10. **unindexed rules file**: every `skills/*/rules/*.md` must be referenced by
    its own `SKILL.md`. Practical effect: when you add a rules file, add a row
    for it to that skill's rules index in the same PR — otherwise the model
    never loads it, because it reads only the files the index names. Invariant 8
    does not catch this: **30 of 41** `SKILL.md` files list rules as plain
    backticked text rather than links, so a rename leaves no link to resolve.

11. **`LAST-VERIFIED` moves only with a sweep**: the stamp is the date of the last
    *full* re-verification pass, not a recency marker. Practical effect: don't touch
    it on an ordinary edit, even one that verified its own facts. If you really did
    complete a pass, either the diff is sweep-shaped (≥ 20 skill files) or a CHANGELOG
    line names **both** `LAST-VERIFIED` and the stamp's new date — writing the token
    alone is a mention, not a declaration, and stopped excusing a move on 2026-09-14.
12. **rendered assets are current**: every `assets/*.png` must be committed no
    earlier than the `assets/*.html` it renders. Practical effect: edit the HTML,
    re-render the PNG, commit **both together** (see
    [Rendered assets](#rendered-assets)). If the edit genuinely cannot change the
    output, put `[no-render]` in the commit subject. Added the day it failed —
    #173's whole point was fixing a claim in `how-it-works.html`, the PNG was not
    re-rendered, and the README kept showing the old text.
13. **every scoreboard row declares its sample size**: each row of the results
    table in `evals/results/RESULTS.md` must fill its `Samples` cell. Practical
    effect: adding a row means stating its `n` (`3×, temp 0.7`, `1×`) — a number
    without one reads exactly like a number with one. A regression guard: it passes
    today and exists to keep it that way.
14. **a release declares its front-door terms**: only fires when `VERSION`
    changes, so an ordinary PR is unaffected. Practical effect: a release PR adds
    `**Front door checked:** term · term` to its CHANGELOG section, and each term
    must appear in `README.md`, `docs/README.md` or `docs/PRACTICES.md` **and** in that release's own
    entry. See [RELEASING.md](RELEASING.md) §2b for why.
15. **the router's library map lists every rules file**, both directions: a
    `skills/<skill>/rules/NN-*.md` that the map in `skills/sota/SKILL.md` does not
    enumerate, or a number the map enumerates with no such file. Practical effect:
    adding a `rules/NN` means editing that map too — and `skills/sota/SKILL.md` sits
    close to the 500-line cap (invariant 1), so reflow an existing line rather than
    adding one. **Re-count it, never trust a number in prose**
    (`grep -c '' skills/sota/SKILL.md` — 494 on 2026-08-19; this sentence has read
    "exactly 500" and "491" at other times, both wrong when written). Invariant 7 checks the map lists every *skill* and invariant 10
    checks a rules file is indexed by its *own* `SKILL.md`; neither reads the map's
    contents, which is how `sota-code-security/rules/11` went unlisted from v1.19.8
    to v1.21.0 with every check green.
16. **the hook `docs/INSTALL.md` documents matches the one `install.sh` writes**
    (`HOOK_CMD`; the block lived in `README.md` until the README split of 2026-12-17). Practical effect: change the re-injection hook's wording in one
    place and you must change it in the other. On 2026-08-05 three texts existed at
    once — the README block, `HOOK_CMD`, and what was in a real `settings.json` —
    and the README's is the one a reader copies by hand, so the stale one is the
    one that spreads. The check parses the fenced JSON rather than regexing the
    string, so reformatting the block is not a false positive.
18. **a `§` section reference resolves nowhere**: invariant 8 resolves
    `[text](file.md)` links; a `§` reference is **prose**, so the ~1,300 of them
    across `skills/` were checked by nothing and broke silently whenever a section
    was renumbered or a rules file split. Practical effect: if you renumber a
    section, move one between files, or add a cross-skill pointer, name the skill
    (`` `sota-golang` rules/05 §3 ``) — a bare `rules/NN` resolves against **your
    own** skill. **And write it as a relative link** (since 2026-10-12, ROADMAP 73 (n)):
    keep the visible text, `` `sota-golang` rules/05 ``, link it to
    `../../sota-golang/rules/05-security.md`, and leave `§3` after the link. No reader then
    has to guess a filename, and invariant 8 checks the path resolves.
    `python3 scripts/linkify-pointers.py .` links any pointer written as plain text and changes
    nothing on a linked tree. Read its header first: it guesses which skill a bare `rules/NN`
    belongs to, and a wrong guess is still a valid path.
    Added 2026-08-20, immediately before splitting `rules/10` and
    `rules/11`, and it found **six** live defects on its first run over the
    unmodified tree. Two conventions it had to learn, both found by *reading* the
    findings rather than trusting the count: a heading may number itself `## 3.`
    **or** `## §3 ` (missing the second form hid 102 valid references), and `§N.M`
    means a `### N.M` heading in some files and **item M of the ordered list in
    §N** in others — both legitimate. It is deliberately **fail-open on ambiguity**
    (a bare `rules/NN` is tried against every skill named on the line and your own,
    and any hit passes), because a gate that flags correct prose gets disabled.
    **What it does not check**: plain `rules/NN` mentions with no `§` beside them,
    and it cannot tell a *wrong-but-existing* section from a right one.
19. **a check has no known-bad, or the exempt set grew**: every check in
    `check-invariants.sh` must be either probed by `check-negative-controls.sh` or
    listed in that script's own *NOT COVERED* block — and that exempt set is
    **pinned** in `EXPECTED_UNPROBED`, because otherwise the cheapest way to satisfy
    this check is to add your new check number to the exempt list. Growing it is a
    deliberate edit a reviewer sees. Runs on **every** invocation (~50 ms), not behind
    `--self-test`: a check you have to remember to run is a convention, not a
    property. Added 2026-08-20 after invariant 18 shipped **probe-less in the very
    commit that introduced it**; 19 caught *itself* the same way on introduction,
    which is the shortest possible demonstration that it works. `--self-test` still
    exists and now means "run the suite, then run the harness that watches each check
    fail". **What it does not check**: the probe *count* (a static count of call sites
    reads 13 against an actual 25), or whether a probe's assertion is meaningful —
    only that one exists.
20. **the router's `§AUDIT` changes without its pin being re-read**: `§BUILD` has
    been hash-pinned since v1.15.0 (`ROUTER_BUILD_SHA` in `run-completeness.py`) and has
    caught real drift twice; `§AUDIT` had no equivalent, and `sota/rules/01` §5 said so
    outright — *"nothing catches this automatically"*. The item was parked on "no eval
    consumes §AUDIT", which was **false when re-read**: `run-repo-audit.py` pastes the
    whole router, §AUDIT included. The pin lives in `check-invariants.sh` rather than a
    runner because the drift that matters is not eval-vs-router (that runner pastes
    verbatim and cannot drift) but **router-vs-rules**: §AUDIT states seven passes whose
    procedure lives in `sota/rules/01` and `rules/03`, and a pass that contradicts the
    file it points at is worse than no pass, because the reader follows whichever they
    loaded. To change §AUDIT: make the edit, re-read `rules/01` §5 and `rules/03`, then
    set the new `ROUTER_AUDIT_SHA` in the same commit. Added 2026-09-01 (ROADMAP 26).

21. **a CHANGELOG version below the top entry has no git tag**: invariant 5 checks that a
    tag is never *ahead* of `VERSION`. Nothing checked the other direction, and it failed
    twice before anyone asked — **v1.30.0** and **v1.31.2** each had a CHANGELOG section, a
    `VERSION` bump and a merge to `main`, with no tag and no release. A version that ships
    in the CHANGELOG and never gets tagged is unreachable: `git tag -l` skips it and the
    notes live only in a file nobody clones for that. **The top entry is exempt** — the tag
    is pushed *after* the rebase-merge ([RELEASING.md](RELEASING.md) §4 forbids chaining
    them), so on a release PR the current version legitimately has no tag yet. The check
    **skips with a note** when the checkout has no tags at all (shallow CI clones do not
    fetch them) rather than failing every version at once.

22. **a `- [ ]` checklist bullet is stranded inside a code fence** (skill files only):
    it renders as part of a code sample, so the item never reaches the auditor who
    reads the `## Audit checklist`. Two of them landed in `sota-code-security`
    rules/11 §2.2 in PR #226 and rendered as example gate output for three weeks.
    Nothing was close enough to catch it: invariant 2 tracks fence state, but only to
    stop a fenced *heading* satisfying "ends with an Audit checklist"; invariant 10
    checks a rules file is indexed, not that its contents reached anyone; and the line
    count did not move. Prose files (README, `docs/`) are out of scope — they show
    checklist syntax in samples legitimately.

23. **a CHANGELOG version heading has no link reference**, an **orphan ref** whose
    heading lives in another file, or a ref pointing at the wrong tag. Sibling of
    invariant 21 — that one asks whether a shipped version has a git *tag*, this asks
    whether it has a *ref*, and the two fail independently. Four consecutive releases
    (1.31.2 → 1.32.2) shipped with no ref, found by hand at the v1.32.3 cut. A
    `## [1.32.0]` heading with no `[1.32.0]:` ref is **not a broken link** — Markdown
    renders it as literal text, so invariant 8 (which resolves `[text](file.md)` inline
    links) never sees it. It compares **sets per file**, never counts: when it was
    written all three files' heading and ref counts matched exactly, and a count check
    would have been just as green with two versions swapped. Per file because
    [RELEASING.md](RELEASING.md) §1 requires a heading and its ref to move together
    when a release is archived.

24. **`AGENTS.md` reaches 200 lines, or `CLAUDE.md`/`GEMINI.md` stop being symlinks to
    it.** That file loads into *every* session in this repo — the platform's guidance is
    "target under 200 lines", and long always-loaded files reduce adherence. It is a
    **cap, not a target** (settled 2026-09-06, because gating a "target" is a category
    error): the file already states it as an imperative with a named escape — move detail
    to this file behind a pointer — which is the same shape invariant 1 has. It had
    already been breached twice, at 201 and 202, each time by adding an invariant's own
    table row, and each time found only because someone ran `awk` by hand. The symlinks
    are checked too, because the cap only *means* anything while they point here: a cap
    enforced on a file nobody loads passes forever while the constraint it stands for has
    quietly stopped applying.

25. **The number of eval CLI flags undocumented in `evals/README.md` rises.** A
    **ratchet**, not a rule. `--no-gate-arm` shipped in v1.33.0 documented in the root
    README's index and in the runner's `--help`, but not in the harness's own front door.
    A strict "every flag is documented" rule was measured first and rejected: it opens red
    on **27** pre-existing generic flags (`--json`, `--report`, `--build-model`), and a
    gate that opens red on things it does not care about is one someone disables — which
    [docs/CONVENTIONS-LEDGER.md](docs/CONVENTIONS-LEDGER.md) calls strictly worse than no
    gate. So the count may not *rise*: a documented flag is free, an undocumented one
    fails, and lowering the pin is a deliberate visible edit. It **fails closed if the
    scan finds no flags at all** — otherwise a drifted regex would make it pass on every
    possible input, which is the defect `sota-code-security` rules/11 §2.2a describes.

26. **The roadmap's open set disagrees with itself.** `docs/ROADMAP.md` carries an item
    ledger and, above it, a priorities table. Status was written in three places — the
    `**OPEN` marker on each ledger row, a hand-kept open list in the header, and the
    priorities table's *presence* — and only the first is a fact. The other two are
    restatements, and restatements drift: **three times in one session** (2026-09-07/08)
    the table pointed at work its own ledger had closed, and a fourth was live when this
    check was written (the header said 8 open where 5 rows carried the marker). So the
    **ledger row is the single source of truth** and this asserts the derivation: the
    stated count equals the listed numbers, the listed numbers equal the rows marked
    `**OPEN`, and every `**Item N**` cited in the priorities table is one of them. The
    table keeps what a machine cannot check — ordering, what to do first, cost — and may
    **cite** an item without ever restating whether it is open. Fails closed on an empty
    open set, since "0 items agree with each other" is the signature of a check that
    verifies nothing.

27. **An `ADOPTION-LOG` deferral names no revisit trigger.** The log's own rule already
    said a deferral carries the condition to revisit — in prose, and prose drifted: on
    2026-09-09 the roadmap said *"the deferred row"*, singular, while three existed and one
    had been resolved the day before **in a different entry**, so the log stated two
    statuses for one item. A deferral now carries `**DEFERRED —` plus its condition, and
    this asserts the condition is there. It reads the marker's **own cell**, not the row: a
    first draft checked the whole line and passed a table row because "revisit" appeared in
    an unrelated cell — a catch for the wrong reason, which is a false pass. **The converse is
    checked too** (2026-10-23): a row that names a revisit trigger must carry the marker or say
    it was resolved ("implemented", "trigger fired", …). Five live deferrals written as
    `**deferred**`, `**DEFERRED, with a correction**` or a trailing clause had gone unseen by
    this check and by `/sota-resume`.

28. **An `evals/cases/*.jsonl` declares no `SELECTION RULE`.** Building a case set out of
    the cases a model got wrong measures the selection, not the system
    (`sota-llm-engineering` rules/01 §8). The convention was established deliberately and
    held at 20 sets; two were added afterwards and one skipped it —
    `prompt-independence.jsonl`, whose rule existed in its results doc but not in the case
    file, which is where the convention puts it and where a reader opening the set looks.
    That set backs the **+0.509** prompt-independence headline.

29. **A release changes a skill `description` and declares no routing check.** A
    description is the entire auto-load classifier, so adding or editing one competes for
    every neighbouring skill's traffic — a change to a shared surface dressed as an
    addition to a private one. `sota-skill-security` shipped in v1.35.0 carrying
    *"instruction file"* twice and neither *"token"* nor *"budget"*, and took the
    `r1_token_count` regression case from `sota-llm-engineering` 3/3 to 0/3. It was live
    for a day; invariants 4, 7 and 15 were all green throughout. This fires **only on a
    release** whose extracted `(name, description)` map differs from the **previous release's**
    (the newest `vX.Y.Z` tag reachable from the merge base; until 2026-11-01 it compared against
    the merge base, which already holds every description edit merged before the release) —
    never on an ordinary PR, because routing costs live API calls. The escape is a
    `**Routing checked:**` line in that release's CHANGELOG section naming an artifact
    that must exist **and** mention `desc-routing-regressions`, so a declaration
    resolving to an unrelated file fails. Run it with:

    ```sh
    python3 evals/run-desc-routing.py --samples 3 \
        --cases evals/cases/desc-routing-regressions.jsonl
    ```

30. **A count stated in prose disagrees with the list it counts.** Found at the v1.41.2
    cut: `README.md` opened its audit section with *"Eleven classes of defect"* above a
    list of **26**. It was correct when written (2026-08-27, confirmed by counting the
    list at that commit) and fifteen behind seventeen days later — and every neighbouring
    gate had the wrong predicate for it: invariant 6 counts the `skills/` tree, 17 counts
    claims about the *scripts*, 26 counts the roadmap's open set. A count whose
    denominator is a **list in the same document** had nothing.

    It is **opt-in, and that was a measurement rather than a preference**: a sweep for
    `<number-word> <plural-noun>` over the front-door docs returns ~200 hits, nearly all
    historical prose in CHANGELOG and ADOPTION-LOG entries that must never change. A
    strict auto-detecting rule would open red and be disabled, which is worse than none
    ([docs/CONVENTIONS-LEDGER.md](docs/CONVENTIONS-LEDGER.md)). So declare the pairing
    next to the claim, where it travels with the prose:

    ```markdown
    <!-- count-check: ^- \*\* -->
    Twenty-nine classes of defect survive every linter, ...
    ```

    The marker names the pattern; the claim is the next non-empty line; the scope runs
    from the marker to the next Markdown heading. Digits and number-words both parse. The
    stated number is never trusted — only compared. **Recount, then restate:** the first
    correction written for the README defect was itself stale within the hour, because the
    same change added three more classes. Fails closed if the scan finds no markers.

31. **A new rule section ships with no entry in the intake ledger.** Diff-based, and it
    closes a gap found by auditing this repository's own gates: all thirty other checks
    assert structure, consistency or a declaration, and **none of them looks at whether a
    rule is true**. That is not fixable in general — "is this claim correct" is semantic,
    and a fuzzy gate gets disabled, leaving you worse off than the prose it replaced
    ([docs/CONVENTIONS-LEDGER.md](docs/CONVENTIONS-LEDGER.md)).

    So it gates what *is* mechanical: whether the rule went through review at all.
    `docs/ADOPTION-LOG.md` is where an idea's verdict and reasoning are recorded. An
    **external** proposal always lands there; a rule its author both *found and adopted*
    never does, and that is precisely the path that skips scrutiny.
    `sota-code-security/rules/12` §1d was authored and adopted in one session, shipped on
    30 green checks, and an adversarial read then returned **eleven** defects — including
    a `§` reference that resolved cleanly (invariant 18 green) while its target grounded
    the opposite prior.

    **A moved heading is not a new rule.** This repo splits rules files regularly and a
    split re-adds every heading it carries, so a heading that existed in *any*
    `skills/*/rules/*.md` at the merge base is exempt. Without that the check would fire
    on every split, open red, and be disabled. There is deliberately **no manual escape
    hatch** — the exemption removes the only large false-positive class, and an escape
    nobody can trip is a checkbox.

    Write the verdict, what you checked, and what you could not. It is the record, not the
    judgement, that is gated — the same shape as invariants 14 and 29.

    **What to do before you write that entry:** run the pass in
    [`skills/sota/rules/03-audit-findings.md`](skills/sota/rules/03-audit-findings.md) §4 on
    your own rule — state it as a falsifiable claim and try to **refute** it, from the files
    rather than from your draft. That procedure exists for audit findings, and nothing
    pointed it at rule text, which is why this line is here: writing a rule does not *feel*
    like producing a finding, so the habit does not transfer on its own. It is what found
    eleven defects in `sota-code-security/rules/12` §1d — an over-generalisation refuted by
    four probes in the harness the rule itself cited, an unmeasured comparative claim, and a
    `§` reference that **resolved cleanly while its target grounded the opposite prior**.
    Invariant 18 proves a reference points somewhere real; it can never prove the target
    supports the sentence citing it. Nothing here can. Neither can invariant 31 — it forces
    this entry to exist, not to be honest.

17. **a document that describes the checks disagrees with them**: any stated count
    of invariants/checks that isn't the number `check-invariants.sh` prints, or a
    restatement of the negative-control coverage lists that isn't what
    `check-negative-controls.sh` prints. Practical effect: if you add a check,
    the count in `AGENTS.md`, `CONTRIBUTING.md`, `README.md`,
    `docs/CONVENTIONS-LEDGER.md` and `docs/MAINTENANCE.md` must move with it —
    **and a count spelled out in words counts**. `README.md` joined that list on
    2026-09-10, when it turned out to be the one document describing the gates
    that nothing validated: it read *"Twenty-five invariants"* against a script
    with 29, across at least four releases, and neither the file nor the word
    form was in scope. Added 2026-08-19 after this file
    understated part A's coverage by six invariants and the ledger headed its
    enforced section "(14)" while 16 were gated. A number inside `"quotes"` is
    treated as a quotation of old wording, not as a claim — that is how a
    correction note can record what a document *used* to say. It also requires
    `AGENTS.md`'s table and this list to enumerate **1..N** with no gaps, since
    the stated count and the actual list can drift apart independently. **What it
    does not check**: that row 12 and item 12 *describe the same invariant* — only
    that both enumerate all of them. Matching prose across two deliberately
    different granularities is not mechanically checkable, and a flaky gate gets
    disabled ([CONVENTIONS-LEDGER](docs/CONVENTIONS-LEDGER.md)).

**Proving our gates can still fail.** `check-invariants.sh` passing means the tree is
clean — it does not mean the checks still work, and those two states print identically.
The same is true of `verify-setup.sh`. `scripts/check-negative-controls.sh` (CI job
*Negative controls*) covers **both**: it injects a known-bad and requires **the intended
check** to be the one that complains; a non-zero exit for any other reason is reported
as a FALSE PASS, because a harness that accepts any failure reports full coverage while
testing nothing.

Part A mutates a good tree inside a disposable git worktree (invariants 1, 2, 3, 4, 6,
7, 8, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45 — 42 of 45; the harness prints the list and why the rest are
not covered, so read its output rather than this sentence). A **diff-based** check is not
unprobeable: 11, 14 and 29 read a merge base, and the probe for them *commits* its
mutation on the worktree's detached HEAD, then rewinds to the sha it captured first. Part B is the inverse: `verify-setup.sh` audits a *machine*, so the fixture is a
fully-configured fake one — `CLAUDE_CONFIG_DIR` pointed at a temp home, a throwaway git
repo, and a stub `gh` on `PATH` so run history is decidable — and each probe removes one
thing (checks 1, 1b, 1c, 1d, 1e, 1f, 1g, 1h, 1i, 1j, 2, 2b, 2c, 2d, 2e, 2f, 2g, 2h, 3, 4, 6a, 6b, 7, 8, 9, 9a, 10a, 13). What is *not* covered is printed rather
than implied. Not in pre-commit: it runs a whole gate per mutation.

**Adding a check? Run `./scripts/check-invariants.sh --self-test`.** Its structural pass
takes a second and fails if your new check has neither a known-bad in
`check-negative-controls.sh` nor an entry in that script's *NOT COVERED* block saying
why it cannot have one — so "I'll add the probe later" stops being possible rather than
being discouraged. (It then runs the full harness, which is the slow part.) This exists
because the instruction it replaces — *add its known-bad there too* — was prose, and
prose did not stop invariant 18 shipping probe-less in its own commit. It is the rule
from `sota-code-security` rules/12 §1b applied to us.

Secrets are scanned separately by **gitleaks** (config in `.gitleaks.toml`);
CI scans the full git history, the pre-commit hook scans each commit.

[skills-spec]: https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview

32. **An absence reported through a stderr-suppressed `|| echo`.** `cmd … 2>/dev/null ||
    echo "missing X"` reads as *"the pattern was absent"*. It fires on **every** non-zero
    exit, and the `2>/dev/null` has already destroyed the evidence of which one: `grep`
    exits `1` for no-match and `2` for an unreadable or missing path. With one missing
    path in the list, the line prints the match it just found **and** the verdict that
    contradicts it.

    The failure is **directional** — it manufactures findings about *other people's*
    code rather than hiding them, so an auditor sees plausible output and files it. This
    shipped in the audit checklists of **nine skills** (13 sites) and was found by a field
    report, not by any gate.

    **Scope is prescriptive fences only** (```` ```sh ````/```` ```bash ````) in
    `skills/**` and `commands/**`. A ```` ```console ```` transcript is *documentation* —
    `sota-shell-scripting` rules/06 §2d demonstrates the broken form inside one, and a gate
    that fired on that would make the section unwritable (the same distinction checks 22
    and 31 draw). `|| true` is excluded: a best-effort write to a read-only path is the
    documented correct use.

    **Why not shellcheck**, measured before building it: `shellcheck -S style` exits **0**
    on the exact broken line — it is a semantic defect, not a syntax or quoting one. And
    extracting all 161 fenced `sh`/`bash` blocks and running `shellcheck -S error` yields
    **19** complaints, nearly all artifacts of a *fragment* (`local` outside a function,
    half a loop shown for illustration). A gate that opens red gets disabled, so this one
    is deliberately narrow.

33. **A top-level area is tracked but absent from the coverage table.** Enforcement
    density is uneven across this tree, and unevenness is **invisible**: an area with no
    gates looks exactly like a covered one from the outside. Measured 2026-09-16 —
    `skills/**` (70,200 lines) carries roughly twenty of the checks above, while
    `commands/**`, then 494 lines of instructions an agent executes on invocation, in any project on the machine, carried
    **two**. Nobody had decided that; the directory was added on 2026-09-14 and nothing
    asked the question.

    **It is a declaration, not a ratio, on purpose.** An invariants-per-KLOC floor is
    arbitrary — the right number for a two-file asset directory is not the right number
    for 70k lines of instructions — and a threshold nobody can defend gets tuned until it
    passes. So the gate requires every top-level area to appear in the **Coverage by area**
    table in [docs/CONVENTIONS-LEDGER.md](docs/CONVENTIONS-LEDGER.md) with the gates that
    cover it, **or a stated reason it is thin**. Same shape as 19, 27 and 28: it forces a
    decision when an area is added and does not pretend to know the right amount of
    coverage.

    Checked in **both directions**, like 15: an undeclared area fails, and so does a row
    for an area that no longer exists — which is how a table rots into decoration after a
    rename. Adding an area? Add its row in the same PR and say what gates it.

34. **A version this repo claims for itself does not exist.** A rules-file header says
    which release a section moved in — and that line is written *when the file is edited*,
    which is **before the cut decides whether the release is a minor or a patch**. Guess
    minor, ship patch, and the prose points at a release that never existed.

    It happened **four times, twice in one session**: `v1.43.0` (really v1.42.2, across five
    sites), `v1.36.4` (really v1.37.0), `v1.41.3` (really v1.42.0), and `v1.42.3` (still
    unreleased). The fourth was written **three hours after the third was fixed**, by the same
    author, in a commit whose own message named the mechanism. That is the argument for a gate
    rather than another paragraph.

    **The scope was measured before the check was written.** *Every* `vX.Y.Z` must be a tag is
    unshippable — 35 distinct unresolved strings, nearly all legitimate third-party versions
    (`actions/checkout` v7.0.1, Harbor v2.5.1) — and it would open red and be disabled.
    Narrowing to our own `v1.*` namespace still catches placeholder image tags and module
    specs, and rewriting six unrelated rules files to suit a gate is letting the gate drive
    the content. What separates them is **grammar**: our own claims read *at* / *in* / *since*
    / *until* / the ledger's *·* before the version; `app:v1.2.3` and `require foo v1.2.3`
    never do.

    `CHANGELOG.md` and `docs/ADOPTION-LOG.md` are **exempt** — a record quotes the wrong
    version *while correcting it*, and gating them would make the correction unwritable.

    **When it fires, do not invent a number.** Write `· unreleased` and let the release cut
    fill it in; `RELEASING.md` step 1 already sweeps for that marker.

35. **The template's universal-concept list differs from the pinned floor.**
    `docs/SKILL-TEMPLATE.md` is what the next language skill is written from, and it listed
    12 concepts while `UNIVERSAL_FLOOR` pinned 25 (found 2026-09-25; `docs/INDEX.md` repeated
    the 12). Existing skills were unharmed, because `--assert-universal` checks them on every
    edit. The next skill written from the template would have shipped 13 concepts short.
    Set equality, both directions. **When it fires:** a concept joined or left the floor, so
    add or remove its bullet in the template in the same change.

36. **A language skill is not registered in `LANGS`.** The floor check and the skill map
    only look at the languages in `LANGS` (`scripts/gen-skill-map.py`). A new language skill
    added to the router but not to that list would never be checked against the floor, with
    no error. The router's own wording is the independent source: every language row reads
    "Any … code —". Added on operator instruction **before any instance**, the one check here
    that has not yet failed in the wild. It is cheap, and its failure is loud.
37. **A grep probe filters out the file it names.** `--include` filters files named on the
    command line too, on BSD grep, ugrep and GNU grep, so a probe that pairs
    `--include='*.rb'` with `config.ru` exits 1 exactly like a clean codebase. Three shipped
    probes had it (a Sinatra CSRF check, a Rack session-cookie check, a .NET secrets sweep).
    A named file needs no filter; if you need both, add an `--include` that matches the
    named file. `# BAD` on the same line exempts a deliberate bad example. It also fails on a
    brace glob inside `--include` (`'*.{py,js}'`), which grep never expands, so it matches no
    file; write one `--include` per extension (`sota-shell-scripting` rules/09 §5b).
38. **A claim about what is current carries a version.** "The current release is 3.x",
    "Baseline: Java 25 LTS" and "iOS 26 current" go stale the day the next release ships,
    and the Go skill's baseline sat on an out-of-support release until a sweep found it.
    Write "latest stable (verify at <source>)", or a boundary ("since 1.24", "fixed in
    1.81.0"). The detector, `scripts/lib/check-version-pins.py`, carries a labelled corpus
    and runs `--self-test` first, so a detector regression fails the gate instead of reading
    as a clean tree. Found a new pin shape it misses? Add the line to its corpus, then fix
    the model.
39. **A branch fires a deferral's edit trigger and leaves the row alone.** An ADOPTION-LOG
    deferral whose trigger is "the next rules/NN edit" (or "the next email-law edit" on a
    row naming `sota-copywriting` rules/04) is waiting on that file. Edit it and either do
    the item — flip the row to RESOLVED — or annotate the row *"trigger fired <date>: <PR>
    edited <file>, still due"*. The check names the row and line. The detector,
    `scripts/lib/check-deferral-triggers.py`, runs its labelled `--self-test` first; a
    trigger it cannot resolve to one file is printed `UNRESOLVED` and not enforced, so
    naming the skill and `rules/NN` in a new deferral is what puts it under the gate.
40. **A command cites a skill's rules file and never says to load it.** A citation in
    `commands/*.md` is a pointer, not a load: an agent following the command works from the
    inline paraphrase and never opens the file. Either route and walk (map surfaces through
    the router's routing table, then each rules file, as `/sota-audit` does) or name each
    cited skill in an explicit instruction — "invoke the `sota-shell-scripting` skill and
    read its `rules/06`". A citation that is only provenance for one fact goes in the
    check's pinned `EXEMPT` list, with its reason.
41. **The router's §BUILD moves and the eval's mirror of it does not.** `ROUTER_BUILD_SHA` in
    `evals/run-completeness.py` pins §BUILD, but the eval only checks it when it runs, so a
    §BUILD edit could land with a stale `BUILD_WORKFLOW` for as long as no one paid for a run.
    Bump the pin the way `sota` router `rules/02` §5 says: re-read the mirror clause by clause,
    re-sync it if an imperative changed, then set the hash in the same commit.
42. **A rules file only its index row reaches, or an AUDIT section that skips files.**
    `scripts/reachability-graph.py` builds the rules-file reference graph and fails on a file
    with no path but its own index row (add a pointer from the BUILD step, rules file or skill
    where the task starts), on a domain AUDIT section that neither names every rules file nor
    carries the canonical coverage line, and on a `rules/NN` or "Load NN" naming a file that
    does not exist. `--explain <file>` lists what points at a file. It cannot tell whether a
    trigger fires for the right task: ask that in review (`docs/SKILL-TEMPLATE.md`). **Every domain
    skill has a manifest** in `scripts/skill-manifests/` (since 2026-10-26) and is checked further
    (C4): each file's declared tags must appear in its index row or the BUILD list items that name it,
    each `via` hop must be a real link, and each labelled case must reach its files. **A rules-index
    row is written in the manifest, not in SKILL.md** (C5): edit `files.<NN>.index_row`, then run
    `python3 scripts/reachability-graph.py --write-index`, which renders it into SKILL.md; a row
    edited in SKILL.md alone fails C5. Update the manifest's tags in the same change. **A
    cross-cutting skill and the language skills point at each other** (C6): a manifest's
    `per_language` names the one file per language skill that carries its language half; the
    cross-cutting SKILL.md's "Per-language detail" table links each, and each links back to the
    cross-cutting skill. Declared for `sota-performance`, `sota-async-concurrency` and
    `sota-testing`; adding a language skill means a row in each of their tables.
43. **A numbered section with no checklist item citing it, or a checklist item citing no section.**
    A ratchet over `scripts/section-sync-baseline.json` (1,246 uncited sections and 3,124 uncited
    items on 2026-10-24). A new `## N.` section is cited `(§N)` by an item in its own checklist, or
    marked `*(advisory)*` / `*(audited in …)*` in its first lines; a new item cites the section it
    checks; a new rules file numbers its sections. **Put the item's own `(§N)` on its first line,
    before any link:** a `§` with `](`, `rules/NN`, `sota-x` or `SKILL.md` in the 60 characters
    before it, or right after a bare two-digit or `RFC nnnn` number, is read as *that* file's section,
    so the item silently stops counting (broken four times by 2026-10-26, caught by S1/S2 each time). Fixing an old entry makes it stale: run
    `python3 scripts/reachability-graph.py --sync-tighten` (it only removes) and commit the smaller
    baseline. The baseline may not grow against the merge base, except by **conversion**: numbering
    a file the baseline lists as unnumbered surfaces its sections, and
    `python3 scripts/reachability-graph.py --sync-convert` moves its debt to section level (dotted
    `## N.M` headings count since 2026-10-25).
44. **A checklist probe nobody proved detects anything.** Every runnable `grep` probe in an Audit
    checklist has a known-bad and a known-good tree in `scripts/probe-fixtures/<skill>/<file>/<hash>/`
    (`bad/` must make it print, `good/` must not; an optional `.expect` holds an exact stdout), or
    sits in `scripts/probe-fixture-baseline.json`, which may only shrink. The id hashes the probe
    text, so editing a probe orphans its fixture and the edit must be re-proven. `--list SKILL` prints
    the unproven probes and the directory each needs; `--tighten` shrinks the baseline. The invariant
    checks the structure; CI executes the fixtures on BSD and GNU grep. The probe runs in a copy of
    the case without `.expect`/`.keep`, with `HOME` set to that copy, so a fixture may hold `~/…`
    files; an `.expect` is compared as a set of lines, because `grep -r` order differs by platform. A
    quoted `<Tag>` in a probe is pattern text and runs as written; only an unquoted `<name>` operand
    is replaced with a file called `empty`. Git keeps no empty directory: give a case with no files a
    `.keep`. The baseline has been empty since 2026-10-27, so a new probe ships with fixtures.
    If the probe is listed in `scripts/cwe/probe-map.json`, its new id must be mapped again after reading
    both trees: the bad one holds that CWE, the good one does not (`gen-cwe-crosswalk.py`, ROADMAP 103).
    The checklist item holding a mapped probe must also name the CWE id, outside the probe, e.g.
    `(§5; CWE-89)`; the same script fails when it does not. That text is not part of the probe's id.
    A **known limitation** is recorded as a case too, never as prose: `todo-bad/` is a defect the
    probe misses today (it must still print nothing) and `todo-ok/` a correct tree it flags today
    (it must still print). Neither fails while the limitation holds; the day one stops holding,
    CI's full run fails with **F6** until the case moves to `bad/` or `good/` (since 2026-11-22,
    after Semgrep's `todoruleid`/`todook`). The structural half (`--structure`) does not run cases.
    A probe that cannot tell a defect from the correct form is a **declared locator**: its item
    says it lists every site and each hit is read, not a finding, and its fixtures prove it finds
    the construct (bad/ has it, good/ does not). History: `docs/probe-defects-2026-10-26.json`.
    A fixture that pins a vulnerable version on purpose raises a Dependabot alert, and Dependabot
    opens a PR that would make the bad tree good: close the PR, and dismiss the alert as
    `not_used` with a comment naming the fixture (399 were dismissed so on 2026-10-27). A package
    that is only filler in a fixture must have no advisories, so it never raises one: check it at
    `gh api '/advisories?ecosystem=rubygems&affects=<name>'` first (32 alerts came from a filler gem
    on 2026-12-22, and changing the gem was the fix, not dismissing them).
45. **A document in `docs/` missing from [docs/README.md](docs/README.md).** Practical effect: a new
    Markdown file directly under `docs/` ships with a one-line link in the index, and a new folder is
    named there once, as `folder/`. Data files and git-ignored files are out of scope.

## Toolchain

What a working copy of this repository needs, checked by
`python3 scripts/toolchain-check.py --file CONTRIBUTING.md` (format and rules: `sota-devsecops`
rules/17). CI runs it with `--no-run`, so the dates and pins are checked on every PR; run it without
that flag locally to check the tools themselves. Each EOL was looked up on the date below, never recalled.

Verified: 2026-12-12

| Tool | Kind | Check | Expect | EOL | Pinned in | Needed by |
|---|---|---|---|---|---|---|
| Python | runtime | `python3 --version` | >=3.9 | 2025-10-31 for the 3.9 floor (endoflife.date/python), accepted until 2027-06-30: stock macOS `/usr/bin/python3` is 3.9.6 and the installer's `PY_MIN` keeps scripts users run working there | — | every script and hook |
| bash on PATH | runtime | `bash --version` | >=4 | none published (no endoflife.date entry, 2026-12-12) | — | gate scripts (`#!/usr/bin/env bash`); `install.sh` itself must keep running on stock 3.2 |
| git | tool | `git --version` | any | none published (endoflife.date/git lists no EOL dates, 2026-12-12) | — | everything |
| pre-commit | tool | `pre-commit --version` | any | n/a | — | both hook stages |
| gitleaks | tool | — | 8.30 | n/a | .pre-commit-config.yaml | pre-commit secret scan (pre-commit installs the pinned rev) |
| zizmor | tool | — | 1.33 | n/a | .pre-commit-config.yaml | workflow lint (pre-commit and CI install the pinned rev) |
| ruff | tool | — | 0.17 | n/a | scripts/ci/ruff-requirements.txt | Python lint (CI installs the pinned release; locally `ruff check .` with any recent one) |
| podman | tool | `podman --version` | any | n/a | — | `scripts/local-ci.py`, which runs every required check before a merge (docs/LOCAL-CI.md) |
| shellcheck | tool | `shellcheck --version` | any | n/a | — | pre-push CI mirror (a local shellcheck can be older than CI's) |
| gh | tool | `gh --version` | any | n/a | — | opening PRs, `scripts/local-ci.py` |
| Node.js | runtime | `node --version` | >=22.13 | 2029-04-30 for the 26 line, 2027-04-30 for 22 (endoflife.date/nodejs, looked up 2026-12-17) | — | mermaid-cli only; nothing else in this repository runs on Node. The `node` scripts see is the one on PATH, not a shell's nvm function: on 2026-12-17 a shell's `node` was 22.22.1 while scripts got 26.13.1 |
| mermaid-cli (`mmdc`) | tool | `mmdc --version` | >=12.2 | n/a | — | the `mermaid` pre-commit hook (`scripts/check-mermaid.py`), and rendering a Mermaid diagram to look at before committing it (ROADMAP 107): a source that parses and an image that renders each miss what the other catches. `npm install -g --allow-scripts=puppeteer @mermaid-js/mermaid-cli` with the PATH Node's npm (npm 11 skips puppeteer's browser download without the flag); 12.2.0 requires Node >=22.13.0 (its `engines`) |

## Local setup

```sh
pipx install pre-commit     # or: brew install pre-commit
pre-commit install          # installs BOTH stages (see .pre-commit-config.yaml)
```

The gate scripts need **bash ≥ 4** on PATH: `scripts/check-invariants.sh` runs as
`#!/usr/bin/env bash` and stops with a message naming the fix if it finds an older one. On
macOS `/bin/bash` is 3.2, so install a current bash (`brew install bash`) and make sure it is
**linked** (`brew link bash`; check with `env bash --version`): a Homebrew bash that is
installed but unlinked leaves `env` on 3.2, and that is how a pre-push failed on 2026-12-09.
Do not point the scripts users run at it: `install.sh` must keep working under stock 3.2, and
the pre-push mirror runs it there to prove it.

(`scripts/install.sh` also checks for the hook when run from a checkout and
offers to install it, or prints this tip if the `pre-commit` tool is missing.)

Run the invariant checks any time:

```sh
./scripts/check-invariants.sh
```

### Changing the router's BUILD or AUDIT workflow

The router (`skills/sota/SKILL.md`) is capped at **500 lines** and is read on every task,
so both workflow sections hold **imperatives only**; the procedure and reasoning live in
`skills/sota/rules/`. That split means a change usually lands in more than one file.

**BUILD is mirrored in four places** and three of them fail silently — the table is in
[`skills/sota/rules/02-build-workflow.md`](skills/sota/rules/02-build-workflow.md) §5.
The one loud surface is `ROUTER_BUILD_SHA` in `evals/run-completeness.py`: it pins a hash
over the router's §BUILD, so editing that section **aborts the completeness eval** until
you deal with it. Never bump the hash without first re-reading `BUILD_WORKFLOW` against
the new §BUILD clause by clause, then say in the commit which case it was — *an imperative
changed* (re-sync the mirror first) or *only prose moved* (hash alone is correct).

**AUDIT is mirrored in three** — the router's §AUDIT,
[`rules/01-audit-methodology.md`](skills/sota/rules/01-audit-methodology.md) §5 (which owns
running the audit) and [`rules/03-audit-findings.md`](skills/sota/rules/03-audit-findings.md)
(severity, evidence, refutation, reporting). Invariant 20 pins §AUDIT by hash (`ROUTER_AUDIT_SHA`), so
an edit there fails until the other two are re-read; it cannot tell whether they still agree. A new pass needs a line in the router *and* a section in
whichever rules file owns it.

Adding a `skills/sota/rules/NN` file also touches the **library map** in `skills/sota/rules/04` (invariant
15) and the README's file count (invariant 6) — and both gates read `git ls-files`, so
`git add` the new file before believing either of them.

### Dependency updates

`.github/dependabot.yml` watches two surfaces. **`github-actions`** covers every `uses:`
pin. **`pip` in `/scripts/ci`** covers the two CI tools installed from PyPI, hash-pinned:
zizmor in `scripts/ci/zizmor-requirements.txt` (since 2026-11-22) and ruff in
`scripts/ci/ruff-requirements.txt` (since 2026-12-23). There is no other
pip or npm manifest: the library is Markdown and every script is stdlib-only Python or
POSIX shell. Both entries carry a 7-day `cooldown`, the floor zizmor's
`dependabot-cooldown` audit accepts (`sota-devsecops` rules/03 §3.7).

Actions are pinned to **commit SHAs, not tags**, because a tag is mutable and a
compromised upstream can move it (`sota-devsecops` rules/01). Dependabot handles SHA
pins: it bumps the SHA and rewrites the trailing `# vX.Y.Z` comment. Keep that comment
on every pin — it is the only thing that makes the SHA readable to a human.

Minor and patch bumps are **grouped into one weekly PR** so the required checks
run once per batch rather than once per action.

**Dependabot PRs need `SOTA_DENYLIST` in the *Dependabot* secret store, not just the
repository one.** They run on same-repo branches, so CI's *"Require denylist secret on
trusted runs"* step applies to them — but Dependabot's token is denied repository secrets,
so the secret reads empty and `Repository invariants` fails. That gate is **correct**: on
such a run invariant 3's authoritative denylist scan genuinely is not running. The fix is
to give Dependabot its own copy, never to exempt `dependabot[bot]`:

```sh
grep -vE '^[[:space:]]*(#|$)' .denylist.local | paste -sd'|' - \
  | gh secret set SOTA_DENYLIST --app dependabot
```

Note the value is the **pipe-joined ERE**, matching how `check-invariants.sh` consumes the
env var — `.denylist.local` is one pattern per line and the script joins it at read time.
A Dependabot PR opened before a release will also fail invariant 5 (`tag ahead of
VERSION`); `gh pr update-branch <n>` fixes that.

### Rendered assets

`assets/*.png` are **build outputs** of the `assets/*.html` next to them, and
both are committed. Nothing regenerates them — so editing the HTML without
re-rendering leaves the README showing the *old* claim while the diff looks
fixed. Re-render over localhost (`file://` is typically blocked by the
browser's local-file policy) at the size the existing PNG already is:

```sh
cd assets && python3 -m http.server 8731     # then screenshot headless:
# how-it-works.html  -> how-it-works.png   at 1400x672
# social-preview.html -> social-preview.png at 1280x640
```

Confirm the result with `sips -g pixelWidth -g pixelHeight assets/<name>.png`
before committing — a wrong-sized re-render is a silent regression in the
README's layout. `social-preview.png` additionally needs a manual re-upload at
GitHub **Settings → Social preview**; the repo file does not refresh it.

**The three charts are different** — they are generated from a `.py` beside them,
not screenshotted, and each writes both themes as SVG plus a 2× PNG (needs
`rsvg-convert`; without it the SVGs still write and the script says so):

```sh
python3 assets/gen-benchmark-chart.py   # benchmark-{light,dark}.{svg,png}
python3 assets/gen-breadth-chart.py     # breadth-{light,dark}.{svg,png}
python3 assets/gen-lift-chart.py        # lift-{light,dark}.{svg,png}
```

The numbers are **hardcoded in each script**, mirrored by hand from
`evals/results/RESULTS.md` — so a re-measured result means editing the `ROWS`/
`GROUPS` table and re-running, in the same commit that updates the prose.
Invariant 12 does **not** cover these (it pairs `*.html` with `*.png`), so nothing
will catch a chart left stale — check them when you change a published number.

## Submitting a change

1. Fork and branch (`git checkout -b improve-sota-databases-indexing`).
2. Make the edit; keep diffs focused (one skill / one concern per PR).
3. Run `pre-commit run --all-files` (or at least `./scripts/check-invariants.sh`).
4. Open a PR describing **what** changed, **why**, and **how the claims were
   verified** (cite sources for any new version/spec/advisory claim).
5. **CI runs on the maintainer's machine**, not on GitHub (since 2026-12-09; [docs/LOCAL-CI.md](docs/LOCAL-CI.md)).
   `scripts/local-ci.py` refuses a pull request from a fork, because it would run that code
   there; a maintainer reads the change first and pushes it to a branch of this repository.
   Until then the required checks stay pending: that is expected, not a failure of your PR.

### PR checklist

- [ ] Stays generic — no personal/company stack, project names, or "you run X".
- [ ] New fast-moving claims cite a primary source.
- [ ] Every touched `rules/*.md` still ends with `## Audit checklist`.
- [ ] Any **new** `rules/*.md` has a row in its skill's rules index (invariant 10), written as the
      manifest's `index_row` and rendered with `--write-index` (invariant 42 C5).
- [ ] All touched **skill** files (`skills/**`) are ≤ 500 lines (README/CHANGELOG/`docs/` are uncapped).
- [ ] No secrets in examples (masked/placeholder only).
- [ ] Touched an `assets/*.html`? **Re-render its `.png` in the same commit.**
      The README embeds the *image*, never the source, so an un-rendered fix is
      invisible to every reader while looking done in the diff — which is
      exactly what happened to `how-it-works` in #173 (see
      [rendered assets](#rendered-assets) for the render command).
- [ ] **Changed what a rule tells the model to *do*?** (an imperative, an exception, a
      severity, a threshold, a new non-negotiable, the router's workflow) — add a treated
      case and run the pre-vs-post ablation, then put the delta in the PR body. Every gate
      here is structural: an external audit found **19 wrong statements with all 33
      invariants green**. See [when a prose change warrants a run](#measuring-a-prose-change-against-the-previous-version).
- [ ] `pre-commit` / `scripts/check-invariants.sh` passes.

## Measuring a prose change against the previous version

**The invariants cannot tell you whether a rule is *true* or whether your edit made it
worse.** They check structure — caps, references, counts. On 2026-09-15 an external audit
found nineteen wrong statements in a released version and every check then in force was
green. That is by design: "is this claim correct" is semantic, and a fuzzy gate gets disabled
([CONVENTIONS-LEDGER](docs/CONVENTIONS-LEDGER.md)).

What is measurable is **behaviour against the same library before your change**.
`evals/run-prompt-independence.py` builds a `pre` arm by reading your rules files at
`--ablate-ref` (default `main`) with `git show <ref>:<path>` — the real prior text, not a
mirror that drifts — and a `post` arm from your working tree, then renders each case at three
pressure levels including one that argues *against* the rule.

**It is per-change by design.** Its treated cases are one per rules file the originating
branch changed, so it is not a standing net: if no case loads a file your branch touched, it
**exits `FAIL`** rather than reporting a number. That message means you forgot to add a case,
not that the change is safe.

**This is a convention, not a gate**, and deliberately so: it needs an API key and costs
about a hundred model calls, and a gate that cannot run in CI is one people disable. The
judgement of when it is worth it — and the cases it does *not* cover, such as a correction
that makes a false statement true, which you verify against the primary source instead — is
in **[docs/PROSE-REGRESSION.md](docs/PROSE-REGRESSION.md)**. Read it before deciding to skip
the run; deciding not to measure is a fine answer, and it should be a decision rather than an
omission.

## Adding a whole new skill

Same structure: a `skills/sota-<domain>/` folder with a `SKILL.md` (two-field
frontmatter, BUILD/AUDIT workflows, top-10, rules index) and `rules/NN-*.md`
files each ending in an audit checklist. Add the skill to the router
(`skills/sota/SKILL.md`) routing table and to the table in `README.md`. Open an
issue first if you want to discuss scope.

**Start from [docs/SKILL-TEMPLATE.md](docs/SKILL-TEMPLATE.md).** For a **language** skill it is
binding, not advisory: register the language in `LANGS` (`scripts/gen-skill-map.py`, which
invariant 36 checks against the router's "Any … code" rows) and cover every universal
concept (`gen-concept-matrix.py --assert-universal`). And when you add a rule to **one**
language skill, the template's cross-language rule applies: every language skill plus the floor, some
plus a `conditional:` concept, or a recorded reason in `LANGUAGE-TIER.md`.

## Questions

Open an issue. For anything security-sensitive (bad security guidance, or a real
secret accidentally committed), follow [SECURITY.md](SECURITY.md) instead.
