---
description: End-of-session closure pass — retract what proved wrong and correct it everywhere it reached, hand off open items where the next session will trip over them, update the docs this session made false, re-derive every number from its source, and commit the evidence. Run it at the END of a working session.
---

End-of-session closure pass. Work through these in order and report each one.

**Before step 1: your own summary is not a source.** By this point in a session the context
has usually been compacted at least once, so most of what you would "recall" is your own
earlier prose *about* the work rather than the work. Re-reading it re-runs the reasoning that
produced it, which is the weakest check available. Every step below is executed against
artifacts — `git diff`, `git log`, the file on disk, the command run again — never against
recollection. A verbatim file quoted into context earlier is not primary either: it may
predate an edit made since. Re-read the path.

**The order is load-bearing.** Steps 2–6 all *write*. Anything step 1 fails to catch gets
propagated by them into a doc, a commit message, a memory file, or a hand-off — where the
next session will read it as established.

## 0. Load the shell rules before the first sweep

Steps 1, 2 and 4 are mostly ad-hoc commands whose result you will report: `git log -S`, a grep
for a wrong claim's copies, a count, a PR listing. Invoke the `sota-shell-scripting` skill and
read its `rules/06` (ad-hoc commands) and `rules/09` (listers) **now**. The parenthesised
citations below are pointers into those files, not substitutes for them: a citation loads
nothing. Field-reported 2026-10-11 and seen again 2026-10-12: a closure pass that cited rules/06
throughout never loaded it.

## 1. Retract first

List every claim you made this session that later proved wrong, unverified, or was overtaken
by something you found afterwards. Include the ones only you noticed. **If there are none,
say so explicitly** — that is a valid answer, but it is also a claim, so it means you looked.

"What did I get wrong" is a bad recall query. Sweep the candidate shapes instead:

- anything you asserted *before* running the command that later confirmed it;
- any number produced by arithmetic on a remembered number rather than by counting;
- any absence — "nothing else uses this", "that isn't covered" — backed by a single search;
- any absence whose query used the **tracker's** name for a thing (a trigger row's or backlog
  line's wording) rather than the data's own spelling — field-reported 2026-10-24: `r_terse`
  in the tracker, `terse` in the data, and "the first live run" committed over an earlier one;
- anything the user corrected you on, including corrections you accepted in passing;
- any "should work", "that's fixed", "done" not followed by output;
- any summary of *what changed* in a diff you opened only part of: "the fork changes X only by
  Y" after reading 2 of its 5 changed files is an absence claim (field-reported 2026-12-14: one of
  the 3 unread files swapped a credential lookup);
- any summary of a delegated report: a subagent's "not determined" collapses into your "every"
  (field-reported 2026-11-23: "every runtime's API auth is off by default or partial", where one
  of three runtimes was undetermined). Re-read the agent's own words before keeping the quantifier.

**Then find where the claim went.** A wrong claim does not stay where you said it. It gets
written into a commit message, a doc sentence, a code comment, a ledger row, a memory file, a
PR description. Grep its distinctive words across the tree *and* across this session's commits
(`git log -S '<word>'`), **one word per search, never a phrase**: prose is hard-wrapped, and a
phrase misses every copy a line break splits (field-reported 2026-11-24: 0 hits for a claim that
sat in the agent file, wrapped mid-phrase), **and across the agent's memory directory**, which lives outside the
repository (e.g. `~/.claude/projects/<slug>/memory/`), so neither search reaches it. A stale line
there is an instruction the next session follows (field-reported 2026-10-22: a memory index line
still called a negative result final after the session had overturned it). **That directory is
often a symlink**, and macOS's BSD `grep -r` given a symlink with no trailing slash reads nothing
and exits 1, the same as a clean result. Search `<dir>/` (trailing slash), `<dir>/*.md` or
`find -L`, with a control word you know is there (field-reported 2026-10-22: claim and control both
0 until the slash was added; `sota-shell-scripting` rules/06 §2). Correcting the copy you remember and leaving three behind is worse
than not correcting at all: the retraction makes the survivors look reviewed.

**And a decision the user made on it.** No grep finds this copy, and it has the largest blast
radius. A choice made on a retracted premise is void: restate the corrected premise and ask again
before acting on it. Approval in one context does not extend to the next (field-reported
2026-10-22: a VM resize approved on a misread OOM kill, which was in fact a SIGTERM from another
session's restart, was re-asked and re-chosen on the corrected premise).

**Delete or supersede — decide per line, this is where the pass goes wrong.**

- **Delete** when the line states *current state*: a README sentence, a rule's imperative, a
  count, a capability claim. A caveat beside a wrong line leaves both readings live and the
  reader picks one. Prefer deleting a wrong line to annotating it.
- **Supersede** — keep the original, add the correction and its date beside it — when the line
  is a *record*: a changelog entry, a measurement, a ledger verdict, a dated claim. Editing a
  record rewrites history and destroys the trail showing the number moved.

Cite the primary source for each correction: the command re-run and its output, the file at
the line, the doc or advisory fetched now. "I realised it was wrong" is not a source.

## 2. Record open items where a new session will trip over them

A backlog row is not a hand-off. The next session reads what its harness puts in front of it:
the worklist or resume file, the branch it lands on, `CLAUDE.md`/`AGENTS.md`, an open PR, a
failing check. An item filed anywhere else is a note to yourself.

Per open item, one line with three fields: **what it is · where it now lives · what a future
session would have to read to find it.** If the third answer is "search the repo", it is not
recorded. Prefer the artifact the next session is already forced to read — a failing gate, a
draft PR, a TODO at the line it applies to, the branch name itself.

**Re-test the deferral triggers your own work fired.** A deferral row names a condition ("re-run
when a new input domain lands", "before milestone N starts"), and the session that makes it
true is the one placed to notice. Search the trackers for the deferrals whose trigger names
something this session changed, and move each fired one to an open item with the date it
fired. A trigger nobody re-reads schedules nothing (field-reported 2026-10-22: three fired
deferrals in one repo, found only by a later resume pass).

**Status lives in exactly one place.** If an item's state is tracked in a ledger, every summary
above it is *derived* — update the summary in the same change, or it drifts within a day. (In
this library's own roadmap that drift happened three times in one session, and the summary is
always the stale half and the half people read; it took invariant 26 to stop it.)

**A pushed branch with no PR is checked by nothing** — every gate runs on the PR — and it reads
as finished. Name every branch you pushed and say whether a PR exists, asking the remote itself:

```sh
b=$(git rev-parse --abbrev-ref HEAD)
git ls-remote --heads origin "$b"             # the remote, not a tracking ref
git ls-remote --heads origin main | wc -l     # control: 1 (use the default branch's name)
gh pr list --head "$b" --state all
```

A remote-tracking ref (`git branch -r`) outlives a branch the host deleted, including by a
delete-on-merge setting, until a `git fetch --prune`: never report a branch as on the remote, or
hand it over to prune, from one (`sota-shell-scripting` rules/09 §5a, `sota-docs-workflow` rules/04
§3; field-reported 2026-12-14, a merged branch reported as "still on GitHub" that the host had
already deleted).

## 3. Update documentation, memory and agent files

Same change as the work, not a follow-up. Then remove what this session made false: **prefer
deleting a line to adding a caveat beside it.** Two contradicting lines cost a reader more
than one missing line.

Agent files — `CLAUDE.md`, `AGENTS.md`, skills, memory entries — are **instructions, not
notes.** They load into sessions that know nothing about today, so a stale line there is
*executed*, not merely read, and a line that is merely noise still spends the budget that
makes the rest adhere. Cheapest test before writing one: *would I want this injected into an
unrelated task next week?* If not, it belongs in the worklist from step 2.

Write the mechanism, not the episode. "X silently returns empty when Y, so control it with Z"
survives; "we hit something odd on Tuesday" does not. Deleting is half the update — stale
instructions do not decay quietly, they get followed.

### 3a. Re-read every doc that describes what you changed, and nothing else

The docs you remember editing are not the docs your change made stale: a README sentence, an
index row, a runbook step or a comment two directories away can describe the thing you just
changed, and nothing makes you open it. So find them mechanically, and keep the bound — **the
files this session changed, times the docs that mention them**, not the whole repository:

```sh
base=$(git merge-base HEAD origin/HEAD 2>/dev/null || git merge-base HEAD main)
git diff --name-only "$base" | while IFS= read -r f; do   # committed + uncommitted, tracked
  printf '%4s docs mention  %s\n' \
    "$(git grep -l -F -e "$(basename "$f")" -- '*.md' '*.txt' '*.rst' ":!$f" | wc -l | tr -d ' ')" "$f"
done
```

Then `git grep -n -F -e <name>` for the lines themselves, over all tracked files so that code
comments count. Three rules keep it bounded:

- **Skip records.** A changelog, a dated report, an eval result or an ADR describes the past;
  step 1 supersedes a record and never edits it. Re-read what states *current* behaviour:
  README, guides, indexes, runbooks, agent files, comments.
- **A generic basename is not a search.** `README.md` or `install.sh` matches half the tree.
  Search the **names** the change touched instead — a renamed flag or function, a default you
  changed, a count or a measured number you moved — which no filename search can find anyway.
- **And the guarantee, not only the name.** When a change relaxes or replaces what enforces a
  property ("every X requires Y", "never Z"), search that property's own words too: prose states
  a guarantee without naming the flag behind it, so a name search leaves every copy intact
  (field-reported 2026-12-10: 8 stale "per-action approval" lines, the agent file among them).
- **Report the denominator** — *N files changed, M docs checked, K lines fixed* — because "no
  stale docs" over zero docs checked is the empty sweep this command exists to prevent.
- **The loop sees only tracked files.** Run the same name searches over the agent's memory
  directory too, as `<dir>/` with a control (step 1: it is often a symlink); its index loads
  into every session.

Fix every claim your change made false, in this pass. Staleness the session did not cause, in
docs that do not mention its changes, is out of scope: list it in step 2's hand-off if you saw
it, and leave it.

### 3b. Is the threat model still true?

A threat model is a document the code makes false, and nothing else in this pass would notice.
Run `python3 <library>/scripts/threat-model-check.py` from the repository root (`<library>` as in
`/sota-init`: two levels above `readlink ~/.claude/skills/sota`, or the plugin's root). It is read
only. Report its status line, then act on it:

- **`no-code`, `declined` or `current`**: one line, nothing to do. A decline stays until someone
  deletes its line; do not ask again.
- **`missing`** (no model, and no decline recorded): offer it **once**, in one question with three
  answers. **Yes**: invoke the `sota-threat-modeling` skill and build the light model
  `/sota-audit` step 3 defines, from the **code**, not the docs: one table of entry point ·
  authn/authz checkpoint (`file:line`) · asset or store reached · privilege it runs with, then the
  assumptions the code implies, each checked against the code or config or marked **unverified**.
  Build the full reconstruction (`sota-threat-modeling` rules/06) only if the operator asks for it.
  Write it with a `Covers: <HEAD sha>` line, and add `Threat model: <path>` to the agent file. **Not now**: nothing is written, and the next close asks
  again. **No**: write `Threat model: declined <date>: <the operator's reason>` in the agent file,
  outside any generated block, so no later close asks. **Where it lives is the operator's
  call** on a public or broadly shared repository (`sota-threat-modeling` rules/05 §1: the full
  register is a list of unfixed weaknesses); ask before writing it into the tree.
- **`unlinked`**: a model exists that no agent-file line names. Add the line, then treat it as
  `unpinned` if it has no `Covers:` line.
- **`unpinned`**: read the model against the code at HEAD, fix what is false, then write `Covers:
  <sha>`. If that is more than this pass can do, record it as an open item in step 2.
- **`stale`**: it lists every commit since the pin that touched a re-model trigger surface
  (`sota-threat-modeling` rules/05 §4), and what each touched. A path match is a lead: read each
  commit, update only the affected rows and diagram region with a one-line model changelog entry,
  then move `Covers:` to the default branch's HEAD (on a feature branch, after the merge: step 6). `(document)`
  marks a path that is prose, not code: still a lead, read last. Too much for this pass: an open item in step 2, with the count.

On an upstream you do not own (step 6's first guard), report the status and write nothing.

### 3c. Is the project's current status still true?

Run `python3 <library>/scripts/project-status-check.py` from the repository root. It is read only. It
finds the page the agent file's `Current status:` line names, and lists the commits since that page was
last checked which touch a path it names, or the changelog. Report its status line, then act on it:

- **`declined` or `external`**: one line. For `external`, say the status kept elsewhere was not checked.
- **`current`**: no later commit points at it, which is not proof that it is true. If **this session**
  changed what works, what is next or what waits on the operator, update the page anyway.
- **`stale`**: read each listed commit and correct the lines it made false. A path match is a lead.
- **`unchecked`**: read the section against the repository, fix it, then add the check line.
- **`unscoped`**: name the file or folder each line is about, in backticks.
- **`missing`**, **`unlinked`** or **`broken`**: propose the line, once, in one question, as `/sota-init`
  step 2 describes. A **No** is written as `Current status: declined <date>: <the operator's reason>`.

After updating, write `Status checked: <today> at <the default-branch commit you checked against>`, in
the **last** commit of the session's change: the check counts from the commit that wrote the line. Never
write the id of the commit you are making (it does not exist yet) or of a branch commit (a rebase or
squash merge replaces it). Verify each line against the repository, not from memory, and keep status on
that one page: a copy in the agent file, the README or a memory note is the one that goes stale.

## 4. Validate by execution, not recall

Every number you write in this pass is re-derived **now**, with the command shown next to it — and so is every aggregate status ("all", "every", "done", "none left"), including the ones step 3 already wrote into memory or a tracker.
A number carried forward from earlier in the session is recall, and recall is the thing this
pass exists to compensate for.

- **Count, do not compute.** "43 files, so 41 after the two deletions" is arithmetic on a
  remembered 43. Nor is a difference of two totals a count of the items that changed: "16 vs
  8 blocked" is not "8 flipped". Count the transitions each way.
- **Two derivations that disagree are a finding, not rounding.** Reconcile to a named cause
  before reporting either number — and note that the fix for one can silently change the
  population the other counted. (Measured here: 330 vs 339 merged PRs reconciled to a wrong
  predicate, `state=closed` including closed-unmerged — `sota-shell-scripting` rules/09 §5.)
- **Every absence needs a positive control in the same invocation and through the same input
  path** (same file list, same pipeline, only the needle differs) — search for something you
  have already seen, drawn from where your scope is least likely to reach: a control from
  inside a too-narrow scope passes anyway (`sota-shell-scripting` rules/06 §2). If the control
  comes back empty, the instrument is broken and the absence is worth nothing. "Independent" means a different failure mode, not a
  different phrasing: two searches of a symlink tree agreed on zero and both were wrong
  (`sota-shell-scripting` rules/06 §2).
- **A count of live resources comes from the API's own total, with stderr kept.** "0 instances"
  from the length of a list a CLI printed is also the reading of a retired endpoint that wrote
  its error to the stderr you discarded (`sota-shell-scripting` rules/09 §5). And a max or count
  over a log you also sent probes through includes your own probes (rules/09 §5a).
- **Three tells worth a second look.** A result whose size equals a round number you or the tool
  chose is a page, not a total (`sota-shell-scripting` rules/09 §5). An implausibly *large*
  result is usually an empty value that removed a filter rather than matching nothing
  (`sota-shell-scripting` rules/06 §2b). And a zero from a pattern using a backslash
  escape (`\b`, `\s`, `\w`; `\d` everywhere) under `git grep -E` or `git log -G` on macOS is the
  pattern, not the corpus: macOS reads the escape as the plain letter, so it usually matches nothing
  and can match the wrong lines, silently
  (`sota-shell-scripting` rules/06 §2f).

## 5. State plainly what is not done

Three separate lists, not one:

- **Not done** — scope you did not cover. Say it in the sentence the user would use, not in a
  softened one.
- **Blocked, and on whom** — a person, a credential, an upstream fix, a decision the user has
  not made. Name the unblocking event. "Blocked" with no owner is "not done".
- **Uncertain** — claims you are shipping that could still be wrong, at the granularity of
  their evidence. One observation licenses "this happened once"; *always*, *every*, *by design*
  assert a mechanism, and a mechanism is established by reading the code that implements it,
  never by an artifact however clean.

If a check was **skipped** rather than passed, say skipped. A gate whose environment cannot
reach the defect is green and proves nothing — report the depth it actually reached.

## 6. Commit the evidence, then confirm it landed

Four guards before anything is written, and one case they do not reach:

- **No repository at all?** Then no commit and no history protect the evidence. Put it in one
  named folder outside ephemeral space, list that folder's contents, and say in the closing
  message that the folder is the whole record (field-reported 2026-12-16, a downloaded release
  copy worked in place).
- **Is this repo yours to commit to?** On an upstream you do not own, a diff against a tracked
  file rides on every branch cut from it, into every later PR. Ask first, and keep agent
  scaffolding in `.git/info/exclude` rather than the tracked `.gitignore`.
- **Check the branch before the first commit, not at push time.** `git rev-parse
  --abbrev-ref HEAD` — if it is the default branch, branch now. The trigger is the moment
  right after a merge, when the checkout returns to `main` and work simply continues.
- **Do not commit private files.** Read `git status --porcelain` and the staged list by eye;
  never `git add -A` blind. Reports, transcripts, `*.local.*`, anything carrying a hostname,
  a customer, or a credential stays out.
- **Move what you keep out of ephemeral space first.** Anything in the scratchpad, `/tmp` or
  `$TMPDIR` that a commit, doc or result will cite, or that the next session needs, goes to the
  project's declared tracked or kept-not-committed place (read `sota-docs-workflow` rules/06 if the
  project declares none). Then
  search the staged diff and the message for scratchpad and temp paths; a hit is a citation of
  something that will vanish.

The message carries the **evidence**, not a description of the change — the diff already
describes the change:

- what was retracted, and every file the correction landed in;
- the command and its result for any number the message states;
- what is still open, in one line.

Then confirm the commit exists and the push landed: two facts, and checking the second cannot
see the first. A commit a pre-commit hook refused leaves HEAD where it was, a push of the
unchanged branch exits 0, and the two SHAs then match the *previous* commit (field-reported twice,
2026-10-22 and 2026-12-20; reproduced on git 2.55). So record HEAD first and require it to move:

```sh
before=$(git rev-parse HEAD)
git commit -F msg.txt \
  && git push -u origin "$(git rev-parse --abbrev-ref HEAD)" \
  && [ "$(git rev-parse HEAD)" != "$before" ] \
  && git rev-parse HEAD '@{u}'
```

`&&`, never `;` — `;` ignores exit status, and a gate-then-act chain written with it will
report success after a printed FAIL. Do not pipe the push through `tail`/`head` and read the
result either: `$?` after a pipeline is the *last stage's* status. The chain must reach the end
and the two SHAs must match. If the commit ran in an earlier call, compare with the SHA that
call printed, not with HEAD now. If the branch needs a PR, open it or say plainly that it is
unlanded.

**A SHA you write down names a commit on the default branch.** A pin in an evidence file, a
report, an undo range or a `Covers:` line that names a branch commit dies with the merge: a
rebase or squash merge rewrites every SHA, and the old one survives only while its branch ref
does. Write it after the merge, from `main`, or re-pin it then (`git merge-base --is-ancestor
<sha> origin/main` must succeed).

## Finally

Print the six answers in order, short, with the commands beside the numbers. **If a step
produced nothing, say so in one line rather than omitting it** — an omitted step is
indistinguishable from a completed one, and this pass is read by someone who was not here.

$ARGUMENTS
