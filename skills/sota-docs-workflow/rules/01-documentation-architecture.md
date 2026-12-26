# 01 — Documentation Architecture

Structure, placement, and lifecycle of documentation. Covers Diátaxis, docs-as-code,
READMEs, decay control, runbooks, onboarding, and AI-readable docs.

## §1 Diátaxis: four modes, never mixed

Classify every document as exactly one of four types (diataxis.fr). Each serves a
different user need and is written differently; mixing modes is the single most
common structural defect in documentation.

| Mode | User need | Form | Cardinal sin |
|---|---|---|---|
| **Tutorial** | Learning (a lesson) | Guided, guaranteed-success path for a beginner | Offering choices, explaining theory mid-lesson |
| **How-to guide** | Doing (a task) | Steps for a competent user with a real goal | Teaching basics, exhaustive option coverage |
| **Reference** | Information (facts) | Complete, accurate, neutral description | Instructions, opinions, persuasion |
| **Explanation** | Understanding (context) | Discussion of why, trade-offs, history | Step-by-step instructions |

- **Name documents by mode**: "Tutorial: your first deployment", "How to rotate
  credentials", "CLI reference", "Why we shard by tenant". Users self-select
  correctly when the title declares the contract.
- **Tutorials must be reliably repeatable.** Test them end-to-end on a clean
  environment; a tutorial that fails at step 4 burns more goodwill than no
  tutorial. Pin versions inside tutorials.
- **How-to guides assume competence.** Don't re-explain what an environment
  variable is. Link to the tutorial for beginners instead of inlining basics.
- **Reference is generated or mechanically maintained wherever possible** (see
  [rules/02](02-api-reference-changelogs.md)). Hand-written reference drifts.
- **Explanation is where opinions live** — design rationale, trade-offs,
  "why not X". For architecture decisions specifically, use ADRs — see
  [`sota-architecture`](../../sota-architecture/SKILL.md) (do not duplicate ADR guidance here).
- You don't need all four for every project. A small library needs README +
  reference. Apply the taxonomy when a doc set grows past one page, not before.

**Bad** (mode soup, common in wikis):

```markdown
## Deploying the service
Deployment uses Kubernetes, which is a container orchestrator that...   ← explanation
First, let's learn about our Helm chart structure...                     ← tutorial
To deploy: `helm upgrade --install svc ./chart`                          ← how-to
Supported values: replicas (int, default 3), image.tag (string)...       ← reference
```

**Good**: four short linked pages, each one mode, each titled by mode.

## §2 Docs-as-code

- **Docs live in the repo, versioned with the code they describe.** A doc that
  can't be updated in the same PR as the code change will not be updated.
- **Docs changes go through PR review** with the same rigor as code: a wrong doc
  merged is a bug shipped.
- **CI gates on docs**: markdown lint, broken-link checking (lychee is the
  current standard — fast, Rust, checks `#anchors` only with `--include-fragments`, runs as `lycheeverse/lychee-action`
  in GitHub Actions), spell check on prose, and doc tests ([rules/02](02-api-reference-changelogs.md) §3). Internal
  links checked on every PR; external links on a schedule (they break without
  your involvement — don't fail PRs on the internet's health).
- **Code examples in docs are executed in CI** or extracted from tested code.
  Untested examples are reference-grade claims with tutorial-grade trust.
- **Definition of done includes docs.** A feature PR that changes behavior and
  touches zero docs files should trigger a reviewer question, and ideally a CI
  nudge (e.g., a check that flags `src/` changes with no `docs/` or README diff —
  advisory, not blocking).
- Prefer plain Markdown in-repo over wiki/Confluence for anything tied to code.
  Wikis are where docs go to decay: no review, no versioning, no proximity.

## §3 README as front door

The README answers, in order, within one screen: **what is this, why would I use
it, how do I try it in 5 minutes, what state is it in.**

Required sections for a project README:

1. **One-sentence what + one-paragraph why** (the problem it solves, not the
   implementation).
2. **Quickstart** — copy-pasteable, from clean checkout to observable result in
   ≤5 minutes. If your quickstart can't fit that, that's a product defect worth
   knowing; don't paper over it with prose.
3. **Status honesty** — badges that mean something (CI on default branch,
   coverage, latest release). Delete badges that are red, stale, or vanity
   (e.g., "downloads" on an internal repo). A green badge pointing at a
   skipped pipeline is worse than no badge.
4. **Pointers, not content** — link to docs site/dirs for everything beyond
   quickstart. READMEs that try to be the whole manual go stale fastest.
5. **Support/ownership** — who owns this, where to file issues/ask questions.

**Bad**: README opens with badges wall, install section assumes three
undocumented prerequisites, "Documentation coming soon", architecture essay
before anyone knows what the project does.

**Good** opening:

````markdown
# payout-svc
Computes and schedules creator payouts from settled transactions.
Replaces the legacy cron in `billing/jobs/payouts.py` (removed 2025-11).

## Quickstart
```sh
docker compose up -d   # postgres + localstack
make seed run          # service on :8080
curl localhost:8080/v1/payouts/preview?creator=demo
```
Expected: JSON payout preview. Full docs: ./docs. Owner: #team-payments.
````

## §4 The decay problem

Wrong documentation is worse than no documentation: it asserts authority while
lying. Engineer for decay from day one.

- **Proximity**: put docs as close to the code as possible — docstrings >
  package README > repo /docs > separate docs repo > wiki. Each step away
  halves update probability.
- **Ownership**: every doc/dir has an owner (CODEOWNERS on `docs/` works; with
  one maintainer that is them, no file needed). Unowned docs are pre-decayed.
- **Freshness signals**: last-reviewed date (or rely on git metadata surfaced in
  the docs site) on operational docs; a periodic (quarterly) review sweep for
  high-traffic pages. "Reviewed: 2026-05" tells the reader how much to trust it.
- **Delete stale pages; keep dated records.** Ask what the page claims. *How things are now*: once false, delete it (git
  history is the archive, not an "old-docs" folder that search keeps surfacing) and leave a redirect or one-line tombstone
  where links pointed. *What was decided, measured, found or released on a date*: that stays true after its subject is replaced
  or retired, so keep it (ADRs, changelogs, postmortems, audits, measurements) and add one line saying what replaced the subject.
- **Don't document what the code/tooling can assert**: link to the schema, the
  config struct, the generated reference instead of restating values that will
  drift. Docs should carry intent and context; machines carry facts.
- **Duplicate nothing.** Every fact has one home; everything else links to it.
  The second copy is the one that will be wrong. When a change relaxes a guarantee, search its wording, not only the flag's name: prose states a guarantee without naming what enforces it.

## §5 Runbooks

Runbooks are read at 3 a.m. by someone with elevated cortisol and possibly no
context. Optimize for that reader.

- **Alert-linked**: every page-able alert links directly to its runbook; every
  runbook states which alert(s) fire it. An alert without a runbook link is an
  audit finding (also see [`sota-observability`](../../sota-observability/SKILL.md) if present in this library).
- **Command-exact**: real commands with real flags, environment names, and
  expected output — not "check the logs" but the exact query. Placeholders
  clearly marked (`<pod-name>` with the command to find it).
- **Structure**: (1) symptom + alert, (2) impact/severity guidance, (3) triage
  steps in decision-tree order — most likely/cheapest checks first, (4)
  mitigation actions with their blast radius stated, (5) escalation path with
  names/rotations, (6) links to dashboards and recent incidents.
- **Tested**: exercised in game days/incident drills, and updated in the
  incident-review PR when they were wrong during a real incident. A runbook
  that failed during an incident and wasn't fixed is a repeat incident scheduled.
- **State the dangerous steps**: anything destructive (failover, cache flush,
  restart) carries an explicit "this will cause X" warning and rollback note.

**Bad fragment**: "If the queue is backed up, restart the consumers."
**Good fragment**:

```markdown
### Queue depth > 100k (alert: payouts-queue-depth-critical)
Impact: payouts delayed; no data loss (queue is durable).
1. Check consumer lag: `kubectl -n payments logs deploy/payout-consumer --all-pods --tail=50`
   (every replica, each line prefixed with its pod) — look for `DeserializationError` (known issue, see INC-2041).
2. If deserialization errors: bad message poisoning the partition.
   Skip it: `make skip-poison-msg ENV=prod` (safe: dead-letters the message).
3. If consumers healthy but slow: scale `kubectl scale deploy/payout-consumer --replicas=8`
   (max 12 — DB connection limit, see docs/capacity.md).
4. Not resolved in 15 min → escalate: #team-payments-oncall (secondary: @payments-lead).
```

## §6 Onboarding docs and discoverability

- **Onboarding docs are tested by every new joiner**: their first-week task
  includes following the setup guide and submitting a PR fixing everything that
  was wrong or unclear. This is the cheapest doc-testing loop that exists; if
  the guide survived three joiners unchanged, either it's excellent or they
  weren't told to fix it.
- **Day-one doc** answers: how to get the code running locally, how to run
  tests, where the architecture overview is, who to ask what, what the team's
  workflow is (PR/review norms — [rules/03](03-code-review-pr-workflow.md)). Target: first PR merged in week one.
- **Discoverability beats organization.** People find docs via search and via
  links from where they already are (code, alerts, error messages, PR
  templates). Invest in: one search surface over all internal docs, links from
  error messages to docs, links from code to design docs — more than in perfect
  taxonomy. A perfectly organized doc tree nobody can search loses to a flat
  searched pile.
- Keep an entry-point index per repo/team (`docs/README.md`): what docs exist,
  one line each, by Diátaxis mode. Indexes decay too — keep them short.

**Where the canonical dev loop doesn't run everywhere, ship a capability
report.** Plenty of repos have one documented path — a container, a specific
OS, a licensed toolchain — and a reality where a given machine runs only part of
it. Prose ("requires Docker") doesn't help someone who *has* a runtime that
isn't the named one, or who can't tell which of twenty `make` targets are
reachable. A small executable report does: it probes the host and prints, per
target, **works here / doesn't, and what each gap blocks**.

- **Probe capabilities, not one implementation's name.** A check for `docker`
  reports "no container runtime" on a machine running podman; a check for
  `LICENSE` misses `LICENSE-MPL`. A single-name probe returns a false absence
  that then gets acted on — the audit-side statement of the same rule is
  [`sota/rules/03-audit-findings.md`](../../sota/rules/03-audit-findings.md) ("a narrow search and a true absence
  produce identical output").
- **Every "unavailable" line names what it blocks**, so the reader learns the
  consequence without discovering it through a ten-minute failed build.
- **Report, never gate.** It exits 0 by design; it describes the host, it
  doesn't judge it. Keep the gate a separate command.
- Its audience is now agents as much as humans: without one, an agent proposes
  the documented command, fails, and retries it — the failure mode this artifact
  exists to prevent.

## §7 AI-era documentation

Docs are now read by agents as well as humans. Same content, two consumers.

- **AGENTS.md** is the open, Markdown-only convention for repo-level agent
  instructions (agents.md; 60k+ open-source projects; stewarded by the Agentic
  AI Foundation under the Linux Foundation; read by Codex CLI, Cursor, Copilot,
  **Antigravity CLI**, and 20+ other tools as of late 2026 — Antigravity, which
  **replaces Gemini CLI** (retired for individuals 2026-06-18), discovers
  `GEMINI.md`/`AGENTS.md` per directory, so `AGENTS.md` alone is enough for it).
  **CLAUDE.md** is Claude Code's native file; it reads `AGENTS.md` itself since
  **v2.1.277**, but by default (`claude-md-or-agents-md`) **only if no `CLAUDE.md`,
  `.claude/CLAUDE.md` or `CLAUDE.local.md` exists in cwd or above** — so one personal
  `CLAUDE.local.md` silently stops `AGENTS.md` loading. Fix: **Project instructions**
  = `claude-md-and-agents-md` (`/config`, or user/managed settings — not project), or
  keep an `@AGENTS.md` import in `CLAUDE.md`, which older versions and, before
  v2.1.281, some sessions (e.g. Bedrock) also need (code.claude.com/docs/en/memory,
  checked 2026-09-26). One canonical file; symlink or include, never fork it.
- **Keep agent docs minimal and high-signal.** Gloaguen et al. (arXiv 2602.11988): context
  files did not significantly change task success (generated ones slightly lower, hand-written
  slightly higher) but raised inference cost 20%+ — only non-obvious repo knowledge pays for it.
  Content that earns its place: exact build/test commands with flags, deviations
  from language defaults, files/dirs the agent must not touch, commit/PR
  conventions, known traps. Content that doesn't: anything the agent can read
  from code, generic best practices, restated style guides.
- **The minimal shape.** Four blocks is enough for most repos; anything past
  them has to earn its line against the test above.

  ```text
  # <repo> — one line: what it is, who runs it
  ## Tech stack     table, only where a wrong guess sends the agent down a wrong path
  ## Dev commands   the exact build / test / lint / run lines, with the flags you use
  ## Conventions    2–5 repo rules that cannot be inferred from the code
  ## Traps          the things that look fine and aren't
  ```

  A stack table an agent could rebuild by opening `package.json` is padding. The
  row that earns its place is the one **contradicting** the default: the test
  runner that isn't the framework's, the port that isn't the documented one.
- **Status lives on one page, and the agent file points at it**: one line, `Current status: <path>`, never the status itself, which would load into every session after it stopped being true. That page carries `Status checked: <date> at <default-branch commit>` under the heading it vouches for; the library's `scripts/project-status-check.py` lists later commits that touch what the page names.
- **Agent docs decay like all docs** — review them when commands change; a wrong
  test command in AGENTS.md silently corrupts every agent run. **Shrinking one demotes explanation, never a trap**: when content moves to on-demand topic files, every trap ("X looks fine and breaks Y") keeps a one-line imperative in the always-loaded file, because the task that needs a trap rarely gives the cue to open the file that holds it. Check it mechanically: list the moved blocks that hold an imperative (`never`, `must`, `don't`, `kill`) and confirm each still has a line in the index (field-reported 2026-11-01: a verbatim split kept 3 of 4 traps in a topic's pointer line, and the dropped one, killing a server by PID orphans its GPU workers, is the one a script hit hours later: an out-of-memory failure, causation plausible rather than proven).
- **Check the file's *claims*, not just that its commands exist.** The two rot
  at different rates and only the first is ever noticed. A verification that
  confirms every named target resolves passes happily while the file asserts a
  pinned toolchain seven months stale, an image tag long superseded, or that a
  given target runs a check it doesn't. Observed exactly that on a 4300-commit
  project: all seven `make` targets existed; the stated toolchain and the stated
  contents of `make check` were both wrong. So verify in two passes — every
  command resolves to a real target, **and** every factual assertion still
  matches the file it describes. Better still, delete the assertion and link the
  source of truth: a sentence naming the pin will drift, a pointer to
  `rust-toolchain.toml` cannot.
- **Automation that fires on an agent's edits must check, not rewrite.** A
  format-on-write hook is fine for a human editor and wrong for an agent: it
  changes the file *after* the agent wrote it, so the agent's view of that file
  is now stale and its next edit either fails or clobbers the reformatting. Have
  such hooks **report** the problem (non-zero, with the file and the fix) and let
  the agent apply it — the same content, in the one order that keeps both sides
  consistent. Reserve rewriting for hooks that run at commit or in CI, where no
  agent holds a live view.
- **llms.txt** (llmstxt.org): root-level Markdown index of a site's docs for LLM
  consumption. Status as of mid-2026: community convention, ~10% site adoption,
  not an IETF standard, major crawlers don't commit to fetching it — but coding
  agents and IDE tools do fetch `/llms.txt` and `/llms-full.txt` from docs
  sites routinely. Verdict: cheap to publish for a public docs site (generate it
  from the nav tree in CI); don't hand-maintain it; don't expect SEO/answer-engine
  effects.
- **Structure helps both audiences**: stable heading hierarchies, one topic per
  page, self-contained pages (agents retrieve pages out of context), exact
  command blocks, tables over prose for facts.

## §8 The documentation baseline — what every repo carries

Docs aren't just "whatever got written." A small **baseline set** should exist,
each with **one home** (§4 — the baseline is a floor, never a license to
duplicate). Create each when its trigger fires, not preemptively: an unmaintained
`CONTRIBUTING` or `CODE_OF_CONDUCT` full of rules nobody follows is itself a
finding, not a checkbox win.

**Always (any repo shared with anyone):**

- **README** — the front door (§3): what, why, ≤5-minute quickstart, honest status.
- **LICENSE** — without one, default copyright applies and **no one may legally
  reuse the code** (choosealicense.com). Choose deliberately; it **cannot** be
  inherited from an org default — GitHub requires it in each repo.
- **CHANGELOG** — user-facing change history, updated in the PR that makes the
  change ([rules/02](02-api-reference-changelogs.md) §6); absent it, users reverse-engineer releases from commits.

**When the trigger fires (conditionally required):**

| Trigger | Doc |
|---|---|
| Public, or accepts outside contributions | `CONTRIBUTING.md` (how to propose changes) + `CODE_OF_CONDUCT.md` (behavior + an enforcement contact) |
| Handles anything security-relevant | `SECURITY.md` — how to report a vulnerability **privately** (a channel or advisory, never "open an issue" — unless the repo is *private*, see below) + supported-version policy |
| Users need a place to ask / triage routing | `SUPPORT.md` — where questions go, so issues stay for bugs |
| On-call / production service | runbooks (§5) + an incident/postmortem template |
| AI-assisted repo | `AGENTS.md`/`CLAUDE.md` (§7) |
| Architectural decisions accrue | an ADR log ([`sota-architecture`](../../sota-architecture/SKILL.md)) |
| Multi-maintainer / org project | `CODEOWNERS`, plus `GOVERNANCE.md`/`MAINTAINERS` when decision rights aren't obvious |

**Private-repo carve-out.** While a repository is still private the default advice has
no reachable channel: GitHub's private vulnerability reporting is **public-repo only** —
*"Owners and administrators of public repositories can enable private vulnerability
reporting on their repositories"* (GitHub docs, checked 2026-08-16; the API returns
`404` against a private repo). Meanwhile a private repo's issue tracker is visible only
to collaborators, so for that audience it **is** a private channel. So while private,
point reporters at the tracker or a named address, and do not promise a feature that
cannot be enabled. **Name the switch to make on going public inside the file itself** —
that is the moment the advice inverts, and the moment it is most likely to be forgotten.

**Placement.** GitHub recognizes the community-health files (`CODE_OF_CONDUCT`, `CONTRIBUTING`,
`SECURITY`, `SUPPORT`, PR templates (issue templates: `.github/` only); `FUNDING.yml` only in `.github/`; `GOVERNANCE` is not
one) from **`.github/`, then the repo root, then `docs/`** (that precedence); an org-level **public**
`.github` repo supplies defaults for repos lacking their own (GitHub docs). Keep
exactly one canonical copy — per repo or via the org default, not both. README and
LICENSE live at the repo root (GitHub surfaces them in the repo header) and are
**not** inheritable community-health files.

## §9 The troubleshooting playbook — where solved failures accrue

§5's runbooks serve the on-call reader mid-incident. A **troubleshooting
playbook** serves a different reader: a contributor or an agent who just hit an
error on their own machine, in a test run, or in CI. It is not alert-linked and
not severity-ranked — it is a growing index of **failures already solved once**,
so the second encounter costs a lookup instead of a re-debug.

One entry per failure, three parts, nothing else:

```text
### Symptom: <the literal error text or observable behaviour>
**Diagnosis:** <the actual cause, stated as a fact about this repo>
**Fix:** <exact commands, or the file to change>
```

- **Key on what the reader sees, not on what you now know.** The heading is the
  string they will paste into a search box — the exception name, the status
  code, the log line. "Environment misconfiguration" is unfindable by someone
  staring at `ModuleNotFoundError`.
- **Write it in the PR that fixes the bug**, while the cause is still known. A
  playbook backfilled later doesn't get written.
- **The diagnosis must be repo-specific.** "Check your dependencies" is not a
  diagnosis; "the dev server resolves imports from `src/` only, so a module
  added outside it resolves after a reinstall and not before" is.
- **Delete entries the fix made impossible.** Once a class of failure is closed
  at the root — a validation, a default, a guard — its entry is a false lead
  and goes (§4).
- **It is a repo artifact, not a chat log**: in-repo, linked from both the
  README's contributing path and the agent file (§7), or neither audience finds
  it.

A symptom reported a third time is a signal to **stop writing entries** — that
fix belongs in the code or the setup script, not the playbook.

## §10 Day zero — a new repo inherits no context, however good your tooling

An installed agent skills library, a personal `~/.claude/CLAUDE.md`, a house
style guide: all of it is **ambient** — attached to a machine or an account. A
freshly initialised repo inherits none of it, and neither does the teammate, the
CI runner, or the agent that clones it tomorrow. Whatever the repo's correctness
depends on has to live **in the repo**. Two questions, in this order.

**1. What must exist before the first commit?** Only two things, because both
are expensive to add later:

- **`.gitignore` + secret scanning.** A credential committed in commit 1 is not
  fixed by deleting it in commit 2 — it is in the history, and removing it costs
  a rewrite *plus* rotating the credential ([`sota-secrets-management` rules/04](../../sota-secrets-management/rules/04-detection-and-remediation.md)).
  The pre-commit hook is cheapest while the history is one commit long.
- **`LICENSE`.** Its absence is not neutral (§8): all rights reserved, and not
  inheritable from an org default. Adding one later needs sign-off from everyone
  who has contributed by then.

Everything else in the §8 baseline still follows §8's rule — created when its
trigger fires, not pre-seeded. An empty `CONTRIBUTING.md` on day zero is the
decay problem (§4) with a head start.

**2. What can only the repo tell an agent?** A general skills library knows how
to write a Go service; it cannot know that *this* one is tested behind a flag,
deploys from a branch that isn't the default one, or has a directory nothing may
touch. That gap is the agent file (§7), held to §7's test. Two failure modes to
design out on day zero:

- **Restating ambient rules in the repo file.** If a personal or org-level agent
  file already says "use conventional commits", repeating it in-repo creates two
  copies that drift and spends context twice. Repo file = repo-specific only.
  The inverse is worse: repo-specific facts stranded in a personal file no
  teammate has.
- **Forking the file per tool.** Keep one canonical `AGENTS.md` (§7) and pick
  how the other names reach it, knowing the trade of each:
  1. **A native import**, where the tool has one — Claude Code expands
     `@AGENTS.md` in `CLAUDE.md` into context at launch, so it costs no hop and
     leaves room for tool-specific rules *below* the import. Its docs prescribe
     it over a symlink wherever anyone clones on Windows. Verified limits: max **four** hops, relative
     paths resolve against the importing file, and parsing skips code spans, so
     a backticked `` `@path` `` stays literal. **The trap is an import that
     resolves outside the repo** (e.g. `@~/.claude/…`): the first session asks
     to approve it, and **declining disables it permanently without asking
     again** — the file is present, the content never loads. Gemini CLI has the
     same mechanism (`@./AGENTS.md`; its own examples are all `./`-prefixed) and
     also takes a **list** of context filenames in settings, which needs no
     pointer file at all. **Check each tool's own docs for the form** — assuming
     one tool's syntax works in another is how you ship a file that loads nothing.
  2. **A symlink** — exact, and two failure modes. Git records a symlink as such, and where
     `core.symlinks` is false (set automatically at clone time on filesystems that can't
     represent one) symlinks are "checked out as small plain files that contain the link text"
     (`git help config`): the agent then reads the bare string `AGENTS.md` as the whole file and
     follows nothing. And on **Windows, creating one needs Administrator or Developer Mode**, so
     a repo that depends on it is a repo some contributors cannot set up.
  3. **A one-line pointer file** — `CLAUDE.md` containing
     `See [AGENTS.md](AGENTS.md).` A hop the agent must choose to follow — and in
     Claude Code its presence switches off the direct `AGENTS.md` read (§7).
  4. **CI-generated duplicates** from the canonical file, failing the build on
     drift. Exact and platform-independent, at the cost of a job to maintain.

  Anything else — hand-maintained copies — drifts, and the copy that goes stale
  is the one your teammate's tool reads. A one-time importer that *copies*
  instructions between tools (Claude Code's `/import`) is a migration, not a
  link: it does not re-sync when the original changes.
- **Whichever you pick, confirm it LOADED — presence is not loading.** Ask the tool what it
  actually read (Claude Code v2.1.280+: `/context`, *Memory files*; the `InstructionsLoaded` hook does
  **not** fire for a directly read `AGENTS.md`). This is the §7 agent-doc case of the rule the rest
  of this library keeps hitting: a file in the repo is not a file in the context.

**Bootstrap the invariants as checks, not prose.** Anything the repo must never
regress — no secret in a commit, every internal link resolving, a required file
present — is worth a hook or CI job on day zero, when it costs one file and
passes trivially. The same check proposed at ten thousand commits arrives red
and gets disabled.

**An ambient install doesn't travel — decide per repo.** Rule libraries, agent
skills and linters installed at user scope resolve against *your* home
directory. A teammate's clone and a CI runner resolve nothing, so a repo that
depends on them is one that only works on one machine. Two honest options, and
the choice belongs in the repo's contributing docs either way:

- **Solo or private-to-you** — the ambient install is enough; write down
  nothing, and don't pretend the repo is self-contained.
- **Shared, public, or CI-checked** — make it repo-resident: vendor or
  project-scope the tooling (for this library, `install.sh --project .`, or
  `--copy` to pin a snapshot rather than link to a path only you have), *or*
  state the install step in `CONTRIBUTING.md` so a contributor can reproduce it.
  Whichever you choose, the **gates** must be repo-resident regardless — a
  secret scan that exists only in your shell is not a control on anyone else's
  commit ([`sota-code-security` rules/10](../../sota-code-security/rules/10-silent-control-failure.md): a control nobody else runs is a no-op
  everywhere but your machine).

A pointer file that references tooling the reader doesn't have is worse than no
pointer: it reads as a satisfied requirement. A generated pointer is no exception: this library's `scripts/gen-agents-md.sh` writes the skills directory as an **absolute** path, even from a relative `--skills-dir` on a project-scoped install (measured 2026-10-27, `--dry-run`), so before committing its output to a shared repo, rewrite those paths relative to the repo (over a `--copy` install) or replace them with the install step.

## §11 A durable note records an invariant, not an observation

Anything written to outlive the session — a handover note, an `AGENTS.md` line, an agent's
memory file — should record the **invariant**, not the **observation** it produced. Before
writing one, ask: *what would have to change for this to become false, and is that likely?*
If the answer is "an ordinary refactor", write the invariant instead.

Field-reported: a note said an agent could neither sign *nor anchor* a ledger, because both
needed a hardware token. True when written. An hour later the design split timestamping from
signing and timestamping needed no hardware — so the note was wrong in the direction that
makes an agent ask for help it does not need. The invariant was stable and would have
survived: *"signing requires the hardware token; nothing else does."*

**A wrong note is worse than a missing one, in both directions**: it can let an agent
proceed where it should stop, and stop it where it could proceed. The second is quieter and
therefore lives longer — and the notes that most need updating are the ones nobody re-reads.

## Audit checklist

- [ ] **Durable notes state invariants, not observations** (§11). For each line meant to
      outlive the session, name what would falsify it; if an ordinary refactor would, it
      records an observation and should be rewritten as the invariant beneath it.

- [ ] Baseline present for the repo's stage (§8): README + LICENSE + CHANGELOG always; CONTRIBUTING/CODE_OF_CONDUCT/SECURITY/SUPPORT once public or contribution-accepting; runbooks plus an incident/postmortem template once on-call; CODEOWNERS on a multi-maintainer project — each with one canonical home (no duplicate copies across root/`.github`/`docs`, nor a repo copy beside an org `.github` default), and none pre-seeded and left unmaintained.
- [ ] `SECURITY.md` gives a private vulnerability-reporting channel (not "open an issue" — except on a *private* repo, where the collaborator-only tracker is acceptable and GitHub's private reporting cannot be enabled at all; the file must then name the switch to make on going public) and a supported-version policy; `LICENSE` is present and intentional (its absence = all-rights-reserved, blocking reuse) (§8).
- [ ] Docs classified by Diátaxis mode; no page mixes tutorial/how-to/reference/explanation; titles declare the mode; how-to guides link the tutorial instead of re-teaching basics, and reference is generated or mechanically maintained rather than hand-written (§1).
- [ ] Tutorials run end-to-end on a clean environment (verified recently, versions pinned) (§1).
- [ ] Docs live in-repo (not a wiki, for anything tied to code), change via reviewed PRs, and behavior-changing code PRs touch docs — ideally with an advisory CI nudge when `src/` changes with no docs diff (§2).
- [ ] CI checks links (lychee or equivalent, with `--include-fragments` where `#anchors` matter), lints docs and spell-checks prose; internal links gate PRs, external links run on a schedule rather than failing PRs; code examples in docs are executed in CI or extracted from tested code (§2).
- [ ] The agent file carries only what the agent would otherwise get wrong (§7, §10) (exact commands, deviations, traps) — not a restatement of ambient/global rules or anything readable from the code; one canonical file, with per-tool names symlinked or CI-generated rather than forked.
- [ ] Solved failures land in a troubleshooting playbook keyed on the literal symptom, each entry a repo-specific diagnosis plus an exact fix, written in the PR that fixed them; entries invalidated by a root-cause fix are deleted, a thrice-reported symptom was fixed in code rather than re-documented, and the playbook is in-repo and linked from both the README's contributing path and the agent file (§9).
- [ ] The repo got `.gitignore` + secret scanning and a LICENSE before its first commit (§10), and its must-never-regress invariants are enforced by a hook or CI job rather than described in prose.
- [ ] Nothing the repo depends on resolves only against one contributor's home directory: gates are repo-resident, and any user-scoped tooling a shared repo assumes is either vendored/project-scoped or documented as an install step (§10).
- [ ] README: one-sentence what, why, ≤5-minute copy-pasteable quickstart, honest badges (none red, stale or vanity), ownership/support pointer, and links out for everything beyond the quickstart rather than trying to be the whole manual (§3).
- [ ] Every doc/dir has an owner (CODEOWNERS or equivalent; none needed with one maintainer); operational docs carry a last-reviewed date (or surfaced git metadata) and high-traffic pages get a periodic review sweep (§4).
- [ ] No known-stale pages kept "for reference", and no dated record (decision, measurement, audit, release notes) deleted because its subject is gone; deletions leave redirects/tombstones; no duplicated facts across pages; docs sit as close to the code as they can (docstring > package README > /docs > wiki) and link to the schema, config struct or generated reference instead of restating the values those own (§4).
- [ ] Every page-able alert links to a runbook and each runbook names the alert(s) that fire it; runbooks are command-exact (placeholders marked, with the command that finds them), decision-tree ordered, state each mitigation's blast radius, flag destructive steps with a rollback note, give an escalation path, have been exercised in a game day or drill, and were updated after the last incident that used them (§5).
- [ ] Onboarding guide exists (§6), and the newest joiner actually filed fixes against it.
- [ ] Where the canonical dev loop doesn't run on every supported host, a capability report says per target what works here and what each gap blocks — probing capabilities rather than one implementation's name, and reporting rather than gating (§6).
- [ ] Agent-file verification covers claims as well as commands: every named target resolves **and** every factual assertion (pins, tags, what a target does) still matches its source — with drift-prone assertions replaced by a link to the file that owns the fact (§7).
- [ ] No automation rewrites files in response to an agent's edits (format-on-write hooks report instead); rewriting is confined to commit-time or CI, where nothing holds a live view of the file (§7).
- [ ] One search surface covers internal docs (§6); error messages/alerts/code link into docs.
- [ ] AGENTS.md/CLAUDE.md exists, is short and human-curated, has exact build/test commands, and matches current reality; no forked divergent copies; each tool's own check (Claude Code: `/context`) shows it loaded — a `CLAUDE.md` or `CLAUDE.local.md` beside an `AGENTS.md` suppresses the latter by default; project status is one `Current status: <path>` line, never the status itself (§7).
- [ ] Public docs site: llms.txt generated (not hand-written) if published (§7); pages are self-contained with stable headings.
