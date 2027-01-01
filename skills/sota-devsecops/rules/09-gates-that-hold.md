# Gates That Hold — a gate that can fail, still covers you, and says why

[`rules/05`](05-analysis-gates.md) covers the scanners: what to run, where, and how to read what they emit.
This file covers the harder question — **whether any of it actually gates**, which is
a property of the pipeline around the scanner rather than of the scanner.

Split out of [`rules/05`](05-analysis-gates.md) on 2026-09-06, from the subsection *"Gates that don't get
bypassed"*, which had reached 284 lines — more than half that file. Its five subsections
were unnumbered and gained numbers in the move (§1–§3 here, §4–§6 in [`rules/11`](11-after-the-gate-fails.md)), so an older citation of that
subsection means this file as a whole.

Five distinct ways a gate stops gating, in the order they are usually discovered:

| § | The gate… | and the tell is |
|---|---|---|
| **1** | is not *required*, or is bypassed | a green compliance answer that no framework asks to be falsifiable |
| **2** | can no longer **fail** | the known-bad still gets rejected, but from a scope that shrank |
| **3** | ran, failed, and the artifact **shipped anyway** | a verification error at the consumer, three steps from the cause |
| **4** | failed for a reason nobody can **recover** | `Error (exit code 1)`, and the pod is gone |
| **5** | is clean when *you* run it, red when **CI** does | "all gates pass" said before the push |

§1 and §2 are about the gate's *authority and scope*. §3 and [`rules/11`](11-after-the-gate-fails.md) §4 come from one incident
and are two halves of the same failure — the artifact escaped, and then the error message
sent the operator to the wrong subsystem. [`rules/11`](11-after-the-gate-fails.md) §5 is the inverse of §2: the code is in scope,
the gate sees it, and the human's local re-run asks a different question.

**The thread through all five** is [`sota-code-security` rules/15](../../sota-code-security/rules/15-instruments-and-guards.md)'s: a gate is an
instrument, and an instrument that cannot produce a wrong answer on demand has not been
verified. What this file adds is that a gate can be perfectly capable of failing and still
gate nothing — because of *when* it runs, *what* it can still see, or *whether anyone can
read its verdict afterwards*.

Related: probing a control → [`sota-code-security` rules/12](../../sota-code-security/rules/12-verifying-the-verifier.md); instruments and guards →
[`sota-code-security` rules/15](../../sota-code-security/rules/15-instruments-and-guards.md); the scanners themselves → [`rules/05`](05-analysis-gates.md); pipeline identity,
permissions and provenance → [`rules/01`](01-pipeline-security.md) and [`rules/02`](02-provenance-signing.md).

---


**§4, §5 and §6 moved to [`rules/11`](11-after-the-gate-fails.md)** (· v1.43.0) when this file
reached its cap — that half asks what happens *after* a gate goes red (a verdict that outlives
the executor, reproducing the gate's own invocation, a bespoke watcher's blind spots, and
preserving a failed run's log before re-running it destroys the cause). They keep their section
numbers there.

## 1. What the standards ask for — and the one thing none of them ask

Worth knowing precisely, because it bounds what a green compliance answer is
worth. Two frameworks require **evidence the scan ran**:

- **NIST SSDF (SP 800-218 v1.1)** — **PW.8.2**: "Scope the testing, design the
  tests, perform the testing, and document the results, including recording and
  triaging all discovered issues and recommended remediations…". **PO.3.3**:
  "Configure tools to generate artifacts of their support of secure software
  development practices as defined by the organization" — where the document's
  own footnote defines an artifact as "a piece of evidence".
- **EU CRA (Regulation (EU) 2024/2847)** — Annex VII requires the technical
  documentation to contain "reports of the tests carried out to verify the
  conformity of the product with digital elements and of the vulnerability
  handling processes with the applicable essential cybersecurity requirements".

One does not even require that. **OpenSSF Scorecard's SAST check detects tool
*presence*** — it "looks for known GitHub apps such as CodeQL
(github-code-scanning) or SonarCloud … or the use of 'github/codeql-action' in a
GitHub workflow". Its Dependency-Update-Tool check says so outright: it "can
determine only whether the dependency update tool is enabled; it does not ensure
that the tool is run". Only CI-Tests reads an outcome, and it "only considers
tests which run successfully".

**None of them require evidence that the gate is capable of failing.** A scanner
misconfigured to scan zero files satisfies every clause above and yields a
documented, attestable record of having found nothing — SLSA will even sign
provenance proving that the scan executed, because provenance covers *how the
artifact was built*, never whether the scan was semantically capable of a
finding. So treat a passing compliance check as evidence of process, not of
protection. The missing evidence is a **negative control** — a committed
known-bad the gate must reject on every run — and it is not asked for by any
mainstream framework, which is exactly why it has to be a house rule
([`sota-code-security` rules/12](../../sota-code-security/rules/12-verifying-the-verifier.md) §1 and [`rules/15`](../../sota-code-security/rules/15-instruments-and-guards.md) §3).

*(SSDF and Scorecard wording verified against the primary documents 2026-08-05;
the CRA sentence verified against published copies of the regulation text rather
than EUR-Lex directly — confirm the Annex VII point number before quoting it in
a filing.)*

The mechanics that make everything above real:

- **Required status checks, by exact job name**, in branch protection/rulesets. A check
  that isn't required is a suggestion. Gotchas:
  - The two skip shapes fail in **opposite directions** (GitHub docs). A workflow skipped by
    an `on: … paths:`/branch filter leaves its required checks **Pending**, so the PR blocks
    (fail-closed, and it wedges docs-only PRs). A **job** skipped by `if:` reports
    **Success** and satisfies the required check (fail-open). Required gates therefore take
    no `paths:` filter, or get a same-named no-op fallback, and no gate job carries an `if:`
    that a PR can make false.
  - Renaming a job silently un-requires it (the protection references the old name) —
    review ruleset config when workflows change; alert on required-check list drift.
- **No `continue-on-error: true`, `|| true`, `set +e`, or `exit 0` tails on gate steps.**
  Audit grep across workflows; every hit on a security/test job is a finding (Medium-High).
  Same for tools invoked with their own "don't fail" flags (`--exit-code 0`, `--soft-fail`,
  `npm audit || true`). **And for an output format that changes the exit code:** a scanner in
  SARIF mode often exits 0 on findings by design, leaving the verdict to whoever reads the SARIF.
  zizmor does (`--format=sarif`, measured on 1.33.1: five findings, exit 0), and its official
  action defaults to SARIF, so a step that looks like a gate is a report ([rules/05](05-analysis-gates.md) §5.9). A SARIF
  upload gates only if code-scanning results block the merge in the ruleset; otherwise run the
  scanner a second time in a format that exits non-zero.
- **On GitHub, a private repository on a free plan can have neither.** *"Protected branches are
  available in public repositories with GitHub Free and GitHub Free for organizations"*, and
  *"Rulesets are available in public repositories with GitHub Free and GitHub Free for
  organizations, and in public and private repositories with GitHub Pro, GitHub Team, and GitHub
  Enterprise Cloud"* (GitHub docs, checked 2026-10-27); a field report saw both APIs answer 403
  *"Upgrade to GitHub Pro or make this repository public"*. Record the High finding with that
  constraint and its exits: a paid plan, going public (after [rules/12](12-scm-ci-platform-governance.md) §12.1), or local
  guards (a pre-push hook, an agent deny rule), which enforce nothing server-side.
- **Rulesets apply to admins**; bypass lists are empty or break-glass-only with audit
  ([rules/07](07-runtime-ops.md) §7.5). `[skip ci]` must not be honored on protected branches' required gates
  (merge queue or push-triggered verification covers post-merge).
- **Merge queue** for busy repos: re-runs required checks on the actual merge result —
  closes the "green on stale base, broken on main" hole and the approve-then-push race
  (pairs with dismiss-stale-approvals, [rules/01](01-pipeline-security.md) §1.7).
- Gate jobs must not be modifiable by the change they gate, where the threat model demands
  it: reusable workflows from a protected repo ([rules/01](01-pipeline-security.md) §1.8) — otherwise a PR can edit
  the workflow to neuter the gate that judges the PR. (CODEOWNERS on workflows + required
  review mitigates; required *workflows* / org rulesets solve it properly.)

Audit greps for bypass patterns (run across `.github/workflows/`, CI config, Makefiles):

```
continue-on-error: true        # on gate jobs/steps
|| true     || exit 0     ; true
set +e                         # without a matching set -e re-arm
--soft-fail   --exit-code 0   --no-fail   --exit-zero   --no-exit-codes
--format=sarif / --format sarif   # on the gating run, when nothing else fails the step
npm audit || …    audit-level  none
allow_failure: true            # GitLab equivalent
failFast: false                # fine for matrices; check what consumes the result
if: always()                   # on steps that should be conditional on success
```

Each hit needs a justification or a finding. PowerShell steps match none of these greps: a custom `shell:`
string drops GitHub's fail-fast prepend and exit-code append, and a failing native command
does not stop the step ([`sota-shell-scripting` rules/07](../../sota-shell-scripting/rules/07-powershell.md) §4). Also diff the branch-protection/ruleset
required-checks list against the actual workflow job names — orphaned required checks
(job renamed/deleted) either block everything (visible, gets fixed) or, with
"required check expected but not run" semantics misconfigured, silently stop gating.

## 2. The negative control proves the gate *can* fail — not that it still covers you

A committed known-bad answers "can this gate fail?". It never answers "does this
gate still see the code that matters?", and the two come apart the moment somebody
refactors.

**Where the known-bad lives decides whether it survives.** A fixture beside the gate
proves *today's* gate can fail and says nothing about the gate added next sprint,
because joining the fixture set is a convention — enforced by a line in a contributing
guide and by whoever reviews the PR. Prefer a **`--self-test` mode of the gate runner**
that walks the same registry of checks the normal run walks, injects each check's
declared known-bad, and asserts *that check, by name*, is the one that complains. A
check with no declared known-bad then **fails the self-test** instead of being silently
exempt, and the probe ships to the operator rather than living only in your CI. Full
procedure, including why a non-zero exit for an unrelated reason is a false pass:
[`sota-code-security` rules/12](../../sota-code-security/rules/12-verifying-the-verifier.md) §1b. A gate's scope is a path or module expression, and ordinary,
well-motivated containment moves code out from under it with **no diff to the
workflow file and no change in risk**:

- `govulncheck ./...` analyses **the current module only** — it uses "the same
  package path syntax that the go command uses", and `go list ./...` in a module
  containing a nested `go.mod` silently omits that nested module (verified by
  execution, 2026-08-18). Extract the risky parser into its own module and a
  blocking finding becomes an invisible one.
- Same shape elsewhere: a second `package.json` outside the lockfile the SCA reads,
  a git submodule, a directory added to `.semgrepignore`, a vendored tree, code
  moved into a sidecar image the scanner never pulls.

Through all of it the known-bad sits in the main module, the gate keeps rejecting
it, and the gate keeps proving it *can* fail. This is the temporal form of
[`sota-code-security` rules/11](../../sota-code-security/rules/11-dead-path-diagnostics.md) §2.2: **the same gate's green today does not cover
the scope it had yesterday.** The check is mechanical — have every gate print the
number of units it enumerated (modules, packages, files) and fail the build when
that number **drops**, exactly as you would treat a coverage drop; a refactor that
legitimately shrinks the tree then costs one deliberate baseline update. Containment
is good engineering. Containment without repointing the scanner is just a smaller
blind spot.

**Count the unit the predicate reads, not the container it lives in.** A files count stays
flat while a *format* change empties what the check actually examines. Field-measured in
this library: a check scanning fenced `sh`/`bash` blocks printed `ok (322 instruction files)`
before and after a refactor moved every audit checklist from fences into bullets with inline
code. Its real input dropped from 167 fenced `sh`/`bash` openings to 110 (a line count over the
tracked files), and 16 broken probes sat where it no longer looked. The files denominator was honest and useless. A check over fenced blocks
prints blocks; one over dependency manifests prints manifests, not repositories. **When a
change converts the format of gated content** (fences to bullets, YAML to TOML, one file to
many), re-run the gate's known-bad written in the *new* format before merging.

**Probe a changed exclusion with three known-bad files**: one in the excluded folder, one in a look-alike beside it
(`temporary_probe` next to `temp`), one elsewhere. Only the first may go quiet. Run it **with the folder present and
absent**, since an ignored folder is missing in CI, and read the scanner's own count of skipped files. Bandit 1.9.4, scanning
`.`, 2027-01-01: `-x scripts/temp` excluded nothing while the folder existed and dropped the look-alike when it did not;
`-x ./scripts/temp` was right. Scanning `scripts`, the two spellings swapped: write the exclusion the way the target is written.

**A fixture that simulates a *release* inherits every release-time check.** A negative
control builds a known-bad to prove one gate fires. When that fixture has to look like a
release -- bumping a version, rewriting a changelog heading -- it also satisfies, or breaks,
every *other* check that only runs on a release. Those checks then fire correctly, and the
harness reports their findings as a failure of the gate under test. Seen twice on the same
probe: first a routing check, then a version check whose exemption covers exactly one
untagged version, so the moment the fixture bumped that version every legitimate
current-version claim in the tree became a claim about an untagged one. **Neutralise each
release-time check inside the fixture, and say in a comment which ones and why** -- otherwise
the next one added is misattributed the same way, and the misattribution points at an
innocent gate.

### 2a. A gate that stops at the artifact cannot see a defect that starts at load

§2's blind spot is *lateral* — code moved out from under a gate's path expression. This
one is **depth**, and no scope count reveals it: every gate ran over every file and the
whole class of defect lives past the last line any of them executes.

Formatters, linters, type checkers and most SAST stop at the **compiled artifact**. A
loader, a verifier, a dynamic linker, a runtime capability check, a policy engine and a
kernel all run *after* it. Field-reported: four gates — `fmt`, `clippy` and two
domain-specific lint passes — were green on an eBPF object that the kernel verifier then
refused to load, because the defect was a stack-budget overrun measured at load time
([`sota-rust` rules/07](../../sota-rust/rules/07-tooling-ci.md) §1a). Nothing was misconfigured; the artifact was simply the end of
their reach. The same boundary sits under a container that builds and crashes on start, a
WASM module that compiles and fails instantiation, a plugin that links and fails its
capability check, a Terraform plan that renders and is refused by admission.

- **Name every gate's terminal artifact**, and ask what happens to it next. If the answer
  is "something loads, verifies or admits it", that step is unprobed.
- **One gate per pipeline must execute the artifact on a representative target** — load
  it, start it, instantiate it, `--dry-run` it against the real admission controller.
  Where the target is expensive or exotic (a specific kernel, a device), it is still the
  only gate with reach, so its cost is the price of the class, not a reason to drop it.
- **Green from the artifact-level gates is not evidence about load**, and should not be
  quoted as if it were. This is [`sota-code-security` rules/15](../../sota-code-security/rules/15-instruments-and-guards.md)'s *"state the traversed
  path beside the probe"* applied to a whole pipeline: say where the gates stop.
- **The same boundary runs along the surface, not only the depth.** A content scanner's reach
  is the tree; a push publishes more than the tree: the branch name, every commit message, and a
  pull request's title and body. Field-reported 2026-10-21: a denylist that caught an internal
  name in a file before commit let the same name out through a branch name, and a closed pull
  request keeps its head-ref name, so it stays published. List what each publishing step emits and scan each
  one **before** it leaves (a pre-push hook), since CI runs after the text is public. A gate that
  reports a hit in a public CI log names *where*, never *what*, or it republishes the leak.
- **And across configurations: code a host build never compiles is outside every gate run on that host.** An OS- or architecture-gated arm (Rust `cfg(target_os = …)`, Go `//go:build linux` or a `_linux.go`/`_windows.go` filename suffix, which constrains a file with no build line, C `#ifdef __linux__`) is removed before the compiler, linter or type checker sees it, so the host run is green over code it never read. Measured 2026-11-03: clippy on macOS reported a lint only in the non-Linux function of a pair that both carried it ([`sota-rust` rules/07](../../sota-rust/rules/07-tooling-ci.md) §5). Run the lint and the tests once per gated target (a CI OS matrix) and never quote a host-only green for code it cannot build.
- The mirror-image trap is a gate whose reach is bounded by what the **subject** checks
  first — a runner that exits at a credential check in CI never reaches the code under
  test. Injecting a **dummy** credential makes CI and a laptop measure the same depth.

### 2b. The gate ran — but which binary, and over what?

§2 is a gate whose **scope** drifted sideways; §2a is one whose **reach** stops at the
artifact. This is the third axis and the cheapest to get wrong: **the identity of the tool
that produced the verdict, and the extent it was pointed at.** Both are invisible in a green
tick, and neither leaves a diff.

**Which binary.** `PATH` order decides which `cargo`, `python` or `node` actually ran, and a
version manager's shim loses to anything earlier. Field-measured: a Homebrew `cargo` at
`/usr/local/bin` shadowed the rustup shim while `rustup show active-toolchain` still correctly
reported the pinned nightly — **the pin was fine and the binary was wrong.** The two failure
modes are not equally visible: a nightly-only `-Z` flag died loudly, but **`cargo fmt --check`
exited 0 while silently ignoring every nightly-only key in `rustfmt.toml`**, printing
`Warning: can't set imports_granularity …` and then reporting success. A green format check
from the wrong binary is the kind of green nobody looks at again.

**Over what.** A scoping flag narrows coverage without changing the verdict's shape.
Field-measured: `cargo fmt --check --manifest-path kernel/Cargo.toml` exited 0 on a tree that
`cargo fmt --check` from the repo root reported two diffs on, because the narrower manifest
excluded the workspace member holding most of the code. CI rejected what local had passed.

- **Print the binary and the version in the same invocation as the verdict** — `type cargo`,
  `cargo --version` — rather than trusting the version manager's idea of what is active.
  `type`, not `command -v`: when a shell function or alias shadows the name, `command -v`
  prints only the name (zsh and bash; reproduced 2026-10-12). For a pinned toolchain the
  ground truth is `rustup run <channel> cargo --version`, which execs the real binary and is
  immune to shadowing; `rustup show active-toolchain` reports the *pin*, which is never the
  thing that breaks.
- **Prefer the project's own check script to an ad-hoc invocation** — it encodes the intended
  scope. Where you must go ad-hoc, establish coverage: count the files, or change one
  deliberately and confirm the check goes red. When the repository wraps the compiler in its
  own checker, **that checker is the gate**: run it on the smallest case its CI uses, not on a
  reconstruction of its flags (field-reported 2026-11, local clippy green, the checker red).
- **A check's exit code tells you it ran, never what it ran over.** Treat "passed locally,
  failed in CI" as a scope or binary question first, and a code question second.

### 2c. A PR's CI proves only the arm its own diff shape selects

§2–§2b are about what a gate reaches. This is about which of its code paths a pull request
actually **exercises**. Some checks branch on the shape of the change: a large sweep versus a
small edit, a release versus an ordinary commit, a first run versus an incremental one. The
PR's CI runs one arm, the one that PR's shape selects, and its green says nothing about the
other.

Field-measured in this library's own harness: a counter ran `$(… | grep -c .)` on the list
of probes skipped for being sweep-shaped. The PR that introduced it changed more than 20
skill files, so its CI took the non-empty arm and went green. Every ordinary branch,
**including the default branch**, takes the empty arm, where `grep -c` exits 1 and
`set -euo pipefail` ended the run with no FAIL line ([`sota-shell-scripting` rules/02](../../sota-shell-scripting/rules/02-robustness-correctness.md)). The
default branch went red on the merge commit.

- **Before merging a change to a shape-dependent path, run it on a tree of the other shape.**
  A throwaway branch with a one-file diff is enough to reach a "not a sweep" arm.
- **Watch the default branch's own run on the merge commit** instead of treating the PR's
  green as final. It is the first run on the shape most future commits will have.
- **Name the branch condition beside the check** ("skipped when ≥ N files change") so a
  reviewer can see that a PR only reached one side.
- **A step appended to an existing hook inherits the hook's early exits.** A pre-commit hook that
  ends with `exit 0` when no `.go` file is staged never reaches a step added below it on a commit
  that changes only workflows, and that includes the commit adding the step (field-reported
  2026-11-29: the gate's own commit went through without it, noticed because the gate's output
  lines were missing). Read the hook for every early `exit` before appending, put the step above
  them, and prove it with a commit that touches only the step's own inputs.

### 2d. A scheduled check fires on its run dates, not on its threshold

A freshness, expiry or rotation-age check that runs on a schedule cannot fire between runs. Its
real deadline is **the first run on or after the threshold**, so the comparison is designed against
the schedule, not the calendar. Two delays stack:

- **The schedule.** A check that runs every C fires up to C after the threshold, however exact its
  arithmetic.
- **A strict comparison on whole units.** An age counted in whole months satisfies "older than 3
  months" (`>`) only when it reaches 4, a full month after the window closed. `>=` fires when the
  window is reached.

Field-measured 2026-12-18 in this library's own freshness job, which runs on the 1st of each month
with a 3-month window. The stamp, 2026-09-26, reaches the window on 2026-12-26. A proposed fix
counted whole months, the day of the month included, and compared with `>`: that holds only from
2027-01-26, so the first failing run would have been 2027-02-01, a month after the documented red
date of 2027-01-01. What shipped compares with `>=`. Fake-clock runs: the 2026-12-01 and 2026-12-18
runs pass, the 2027-01-01 run fails.

- **Compare with `>=` in the unit the age is counted in**, so the first run at or past the threshold
  fires. If the promise is finer than the schedule ("stale after 90 days"), run more often than that
  precision, or state the promise in run dates.
- **Write the red date as a run date** ("the 2027-01-01 run fails"), never as the threshold date
  alone. A reader plans around the date in the docs.
- **Test with a fake clock on the run dates either side of the threshold**: the last run before it
  passes, the first run after it fails. A clock set to a day the job never runs proves nothing about
  when it fires.
- The same gap exists wherever a periodic job enforces a deadline. A cleanup job that deletes
  expired records leaves them readable until its next run, which is why
  [`sota-llm-engineering` rules/03](../../sota-llm-engineering/rules/03-rag-retrieval.md) makes expiry a filter applied at read time.

## 3. A gate only gates if failing it makes the artifact unconsumable

Everything above is about a gate being **skipped**. This is the case where the gate
**ran, failed, and the artifact shipped anyway** — because the publish came first.

**If the build publishes to an identifier a deploy watcher can already consume**
(an image-updater, Flux image automation, a `latest`-following chart, a release
channel), then the gates that run *after* that publish do not gate anything. They
only decide whether the artifact ends up *annotated*. The deploy then fails at the
**consumer**, with a verification error — *"no signatures found"*, *"unverified
image"*, *"missing attestation"* — whose cause is three steps upstream in a different
subsystem. Operators triage the message they are given, so a vulnerability, dependency
or test failure reliably sends them to the signing path.

**Build to a candidate identifier; promote after the last gate.**

```
build(:candidate-<build-id>) → scan → sign → promote(:candidate-<build-id> → :release)
```

Four requirements, ordered by how often they are got wrong:

1. **The candidate must be structurally invisible to the watcher, not merely
   different.** Check it against the watcher's own allow-pattern and assert it does
   not match. *"It is a different string"* is not a control; *"it cannot satisfy
   `allowTags`/`filterTags`/the semver constraint"* is.
2. **Promote by retag/copy of the same digest, never by rebuild.** Signatures and
   attestations are digest-keyed, so a same-digest promotion carries them for free —
   and a promotion that re-encodes the manifest silently moves the digest and leaves
   the release tag unsigned. Read the digest back and assert it is unchanged.
3. **Promotion fails closed and is all-or-nothing.** Verify the candidate is present
   everywhere the consumer might read it *before* creating any release identifier;
   with a per-node registry or a multi-region mirror, a partial promotion makes
   admission a coin-flip. If one artifact of a coupled set cannot be promoted, promote
   none.
4. **The candidate is unique per build and never re-pushed.** A reused candidate
   (`:candidate`, `:rc`, `:<version>-rc`) is state every build shares: two concurrent
   builds race it, and a replicated registry (per-node stores with peer sync, a mirror, a
   pull-through cache) can serve an older copy after your push. Field-reported 2026-11-18,
   twice: on a three-node registry with peer sync, a fresh push of a reused candidate was
   served at the previous build's digest by all three nodes, the pushing node included,
   about two minutes later (the sync mechanism is inferred; the registry logged no sync).
   Derive the name from the build (`candidate-<run-id>`) and still select by digest.

**The state-advance trap that makes this self-amplifying.** If the step recording
"last built commit" also sits behind the failing gate, the marker never advances, so
the scheduler rebuilds the same commit forever — each cycle publishing another
unverified artifact. Whatever records build state must depend on the **last** gate.
Depend on too early a step instead and a later failure is never retried; both
directions are bugs, and the dependency belongs on the final promotion.

Distinct from *build once, promote many* ([`rules/06`](06-iac-deployment.md) §6.6), which is about **environment**
promotion — the staging digest is the prod digest. This is ordering **within a single
build**, and the failure it produces is an error message pointing at the wrong subsystem.

**Audit grep:** for each pipeline, find the step that publishes and the steps that
scan/sign/test, and confirm the publish of the *consumable* identifier is topologically
after all of them. A `docker push` / `ko build` / `kaniko --destination` naming the
release tag directly is the finding.

## Audit checklist

- [ ] **Does each gate print the binary and the scope that produced its verdict?** (§2b)
      `PATH` order decides which toolchain ran — a shadowing binary made `cargo fmt --check`
      exit 0 while ignoring every nightly-only config key — and a scoping flag
      (`--manifest-path`, a path arg, an ignore file) narrows coverage without changing how
      the green looks. `type` + `--version` beside the result; for a pin, compare
      against `rustup run <channel> …`, not `rustup show active-toolchain`.
- [ ] **Does every lint and test job run on each OS the code has gated arms for?** (§2a) A
      `cfg(target_os)`, `//go:build` (or `_GOOS.go` filename) or `#ifdef` arm for another OS is never compiled on the host, so a
      host-only job is green over it.
- [ ] **Where do the gates stop, and what runs after?** (§2a) Name each gate's terminal
      artifact. If a loader, verifier, dynamic linker, capability check, admission
      controller or kernel runs after it, at least one gate must **execute** the artifact
      on a representative target — otherwise that whole depth is unprobed while every gate
      is green. Conversely, a gate whose subject exits early (a credential check in CI)
      reaches nothing past that point: inject a **dummy** credential so CI and a developer
      machine measure the same depth. Along the surface too: the branch name, every commit
      message and the PR title/body are scanned by a pre-push hook before they leave, not
      only by CI after they are public.
- [ ] **Does failing a gate make the artifact unconsumable, or merely unannotated?** For each
      pipeline, confirm the *consumable* identifier is published only after every gate: the
      pre-gate identifier **provably fails the deploy watcher's allow-pattern**, promotion is a
      same-digest retag with the digest read back, the candidate name is unique per build (a
      run id, never a reused `:rc`), and build-state advance depends on the final
      promotion — not an intermediate step (§3, [`rules/11`](11-after-the-gate-fails.md) §4). A verification error at the consumer for a
      scan/test cause is the symptom.
- [ ] Every security gate ships a **negative control** (§1, §2) — a committed known-bad it must reject on every run, and it is reachable as a **mode of the runner** (`--self-test`) rather than only as a fixture beside it, so a newly added check with no known-bad fails rather than passing unprobed ([`sota-code-security` rules/12](../../sota-code-security/rules/12-verifying-the-verifier.md) §1b). No framework (SSDF, CRA, Scorecard, SLSA) requires this; a passing compliance check is evidence of process, not protection ([`sota-code-security` rules/12](../../sota-code-security/rules/12-verifying-the-verifier.md))
- [ ] **Is each gate's denominator the unit its predicate reads?** (§2) Blocks, spans or
      manifests, not the files that contain them. After any change that converts the *format*
      of gated content, the gate's known-bad is re-run in the new format.
- [ ] **Was each scanner exclusion probed with three known-bad files?** (§2) Inside it, in a folder with
      a similar name, and elsewhere, with the excluded folder present and absent; only the first is silent.
- [ ] **Does any check branch on the shape of the diff?** (§2c) Sweep versus small edit,
      release versus not. If so, was the other arm run before merge, and was the default
      branch's run on the merge commit read, not just the PR's?
- [ ] **Does each scheduled check with a threshold** (staleness, expiry, rotation age) compare in the
      schedule's own unit with greater-or-equal, and was it run on a fake clock set to the run dates
      on either side of the threshold? (§2d)
- [ ] Does any step of a hook sit after an early `exit` that skips it for the changes it exists to
      check, and was each new step proved on a commit that touches only its own inputs? (§2c)
- [ ] **No required gate is skippable to Success (§1), Medium-High:** no required check's job carries an `if:` that PR-controlled input (labels, paths, actor, branch name) can make false, since a job skipped by `if:` reports Success; and the ruleset's required-check names diff clean against the current job names (a renamed job is silently un-required)
- [ ] Every gate prints the **number of units it enumerated** and the build fails when that number drops — a refactor that moves code into a nested module, a second manifest, a submodule or a sidecar image silently shrinks the gate's scope while the negative control keeps passing (§2, [`rules/11`](11-after-the-gate-fails.md) §5)
