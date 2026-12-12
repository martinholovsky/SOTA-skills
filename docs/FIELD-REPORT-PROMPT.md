# Asking another session for a field report

This library has **no telemetry**. It learns nothing from being used unless the session that
used it says so — and the session that hit the problem is the only observer of it, at the only
moment it is visible.

Field reports are the highest-yield intake this project has. The ledger records **seven
field-report intakes** with near-total adoption — most `adopted with a correction` rather than
as written — against **~4 of 13** for commissioned research
([ROADMAP.md](ROADMAP.md), item 2 of the intake notes). The reason is not that the reporters
are better: a field report supplies a **reproducer**, a research report supplies a citation.

*(The seven is a count of `### … field report / brief` headings in
[ADOPTION-LOG.md](ADOPTION-LOG.md) — recount it rather than trusting this sentence, per
invariant 30's lesson about restated numbers.)*

Paste the prompt below at the **end** of a working session in another project, while its
history is still in context. Asked cold, a model reconstructs plausible-sounding failures it
never had.

---

## The prompt

It ships as a slash command: **`/sota-report`**, installed by `scripts/install.sh` (and
therefore `scripts/update.sh`) into `~/.claude/commands/sota-report.md`. Run it at the **end**
of a working session in the project that hit the problems:

```text
/sota-report
/sota-report focus on the eBPF work and the two gate failures
```

Anything you add after the command is passed through, so you can point it at the part of the
session worth writing up.

**Its sibling is [`/sota-close`](../commands/sota-close.md)**, which runs at the same moment
and points the other way: `/sota-report` tells the *library* what went wrong, `/sota-close`
closes the *session* down — retract, hand off, re-derive, commit. Running both at the end of a
session is the intended shape, and neither needs the other.
[`/sota-resume`](../commands/sota-resume.md) is the third: it opens a session by finding the
open work, where `/sota-close` ended one by recording it. The fourth,
[`/sota-audit`](../commands/sota-audit.md), asks the question in between — whether the rules
that own this surface were applied to what the session actually built. It feeds this one: a
rule it finds missing, wrong or absent is exactly what a field report is for. Its escalation,
[`/sota-deep-audit`](../commands/sota-deep-audit.md), is the same question asked with
independence and scale behind it, and feeds this one the same way.

**The prompt text lives in one place — [`commands/sota-report.md`](../commands/sota-report.md)
— and is not repeated here.** Two homes for one rule is how they drift; this file holds the
reasoning, that file holds the thing that ships. If you want to read it before installing, or
paste it into a tool that has no slash commands, open that file.

## Two ways a report reaches the library

`/sota-report` always writes a **private** `FIELD-REPORT-*.local.md` to the machine's report inbox,
`${SOTA_FIELD_REPORTS:-$HOME/.local/share/sota-skills/field-reports}` (outside every repository,
so no ignore rule or secret scanner is involved, and one place for intake to look), then prints a short
**extract** — finding, mechanism, whether the rule was already loaded, what caught it,
proposed rule, confidence. It never posts anything.

- **Maintaining the library?** Keep the file. An issue is friction you do not need; the
  ledger entry is the record that matters.
- **Using the library on your own work?** Submit the extract via the
  [field report template](https://github.com/martinholovsky/SOTA-skills/issues/new?template=3-field-report.yml).
  This is how the library hears from anyone but its maintainer, and it has no other channel.

**The extract is not the report, and that is deliberate.** This repository is public and
issues are indexed, cached and mirrored — they cannot be truly deleted. Field reports are
written from real sessions and, per this repo's own `.gitignore`, *"routinely name private
repos, internal hosts and customer detail"*. The extract drops transcripts, appendices and
real paths: most of the disclosure risk lives there, and it is the part a maintainer who
cannot run your repo needs least.

**The command is forbidden from posting.** Not "discouraged" — the prompt says print and
stop. The gap between *"I generalised it"* and *"a human confirmed it is safe to publish"* is
where a leak lives, and no genericisation pass by the model that just wrote 400 lines of
private detail closes it. A human reads the extract, then submits it.

Anything security-sensitive goes to the
[private advisory form](https://github.com/martinholovsky/SOTA-skills/security/advisories/new),
never to an issue — see [SECURITY.md](../SECURITY.md).

---

## Why each check is in there

Every one is a failure that has actually happened during intake, not a hypothetical:

| check | what it prevents | where it went wrong |
|---|---|---|
| **A — corpus vocabulary** | a gap declared against a working instrument | 2026-09-14: control returned four files, the search term was simply not the library's. Became a correction to operating principle 3 |
| **B — name the owning skill** | a rule adopted into the wrong file, or a duplicate | 2026-09-12: verified an absence *inside the file the report named*; the topic was owned, better, elsewhere. Had to be removed and replaced with a pointer |
| **C — control arm on a refutation** | "refuted" reported from a harness that reaches nothing | 2026-09-14: two confident refutations from harnesses that could not produce any outcome. The third attempt added a control arm and the mechanism reproduced immediately |
| **D — claim granularity** | a mechanism asserted from one artifact | 2026-09-14: "truncated in place" written into two tracked documents from timestamps alone. True by luck; the first grep had surfaced evidence for the opposite reading |
| **E — "was it loaded?" from the transcript** | the report's highest-value field taken on trust, because the intake cannot see the session | 2026-11-04: "rules/04 was never opened". The transcript showed it *was* read, about 22 hours **after** the incident (2026-11-03T22:08Z, read 2026-11-04T20:44Z), while the report was being written. The claim held only once it was timed against the incident |
| **F — every copy of the target text** | a fix landed in one copy while the installed copy kept the old text, or a probe that matches the exact words broke | 2026-11-04: the proposed bullet lives in `scripts/install.sh` **and** in every agent file that install wrote it into; only the first is in the repo |
| **G — has it happened before?** | a repeat read as a first occurrence, so the shape evidence is lost | 2026-11-04: the same pipe-defeats-`&&` failure was already in the maintainer's memory store and in two earlier ledger entries, with the rule written down. That made it a *shape* finding, not a gap |
| **H — verbatim appendix** | a retyped transcript that cannot be told from a fabricated one | 2026-11-04: `copied=no` under a command that prints `NO`, so the appendix had to be re-run before it could be cited |

*E–H sit in their own section of the command, "Hand over what the intake cannot re-create": A–D
check what the reporter claims about the library, E–H hand over what only the session holds.*

## Known gap: the plugin install's version stamp is unverified

`/sota-report` resolves the version it stamps by reading `VERSION` next to the installed
library. **Only the symlink install has been exercised** — `readlink ~/.claude/skills/sota`
→ repo → `cat …/VERSION`, verified on a real machine at the v1.42.0 cut. The `--copy` and
**plugin** paths are written but untested: no plugin-only install was available. The prompt
tells the model to look under `~/.claude/plugins` and to write `unknown` rather than guess,
so the failure mode is a missing stamp and not a wrong one — but a wrong stamp is exactly
what triage trusts, so this is the first thing to check if a plugin user's report arrives
with an implausible version. **Unblocking it needs a plugin-only install to test against.**

## A report from an old version is still evidence

Reports arrive from whatever version the reporter had. **Do not reject one for being stale,
and never ask the reporter to update and resubmit** — the session happened under the installed
version, updating cannot re-run the work, and a fresh stamp on old behaviour is worse than an
honest old one. The channel is the scarce thing: a stale report costs one `git log`, a report
never sent costs everything in it.

**Most of the library does not move.** Measured 2026-09-14 over a genuine month
(`v1.22.5`, 2026-08-14 → `HEAD`): **93 of 271 rules files changed — 66% untouched.** A
month-old report is more often than not about text that still ships verbatim.

**The triage is one command**, because the extract names the file it is about:

```sh
git fetch -q origin
git cat-file -t <their-commit>     # "commit", or the stamp names nothing you have
git log --oneline <their-commit>..origin/main -- <every-file-the-report-cites>
```

Range from the **commit**, not `v<their-version>`: a symlink install moves with every pull
while `VERSION` stays put, so one version stamp can cover many content commits. Fall back to
the version tag only when the report has no commit, and say so in the ledger entry. Compare
against **`origin/main`**, not your local `HEAD`, which may itself be stale.

Empty output means the text the reporter ran is the text that ships now. It does **not**
mean the finding is true: that is what the next section is for.

When it *did* change, three outcomes — and all three are worth a ledger line:

| what changed | verdict |
|---|---|
| the change already fixed it | **close, and record it** — this is the only signal the library gets that a fix actually reached a user |
| changed for unrelated reasons, the defect survives in new words | **adopt, restated** against current text; the mechanism outlived the wording |
| the section was removed or replaced | **historical** — close with a pointer, but log it: "reported after it was fixed" says whether fixes land |

**Classify by finding type, not by age.** Version-sensitivity varies more than recency does,
and the template's fields already tell you which you have:

- *"A rule I had in context and broke anyway"* — nearly version-independent. It is about
  placement and salience, which survive rewording. A year-old one is still good.
- *"A rule of yours caused the defect"* — low sensitivity; mechanisms outlive edits.
- *A coverage gap* — medium. Check the skill that would **own** it, not only the cited file.
- *A stale version or CVE claim* — high. Recheck against latest first; most likely fixed.

## After the report arrives

**A report is a set of claims, not findings. Nothing in it is trusted as written — not
its version stamp, not its quotes of our text, not its counts, not its measurements, not its
proposed wording.** It was written by a model at the end of a long session, possibly against an
older library, with instruments you never saw. Every claim gets one of four labels in the
ledger entry, with the command that produced the label: **verified** (reproduced here),
**corrected** (reproduced, but the claim or the proposal needed changing), **refuted**, or
**not reproducible here** (and why). An item with no label has not been taken in.

1. **Record what you read, so a revision is visible.** Write the source's line count and the first
   16 hex digits of its `sha256` into the entry's **Source:** line (`wc -l`, `shasum -a 256`). A
   report is often re-sent after it was taken in, with more text. 2026-10-28: an intake that had
   recorded "336 lines" made a 366-line revision visible, and its 30 new lines were taken in;
   its companion recorded neither, and whether a re-sent copy was the same file could only be
   guessed from a file date.
   **Read the report where it lies, in the inbox** (`${SOTA_FIELD_REPORTS:-$HOME/.local/share/sota-skills/field-reports}`),
   and do not move or copy it into a checkout. **Never write its filename into the ledger:** the
   `<PROJECT>` part usually names a private project, so describe the report instead ("a local
   field report, not filed") and let the line count and hash identify it.
2. **The stamp is a claim.** Run the triage above. If the stamp resolves to nothing, or the
   install type is `unknown`, treat every claim about library text as unverified until
   re-checked against `origin/main`.
3. **A claim about our text is re-checked against current `origin/main`, even when the stamp is
   current.** "rules/NN says X", "file F contains none of Y" and "the checklist has no item for
   Z" are searches the reporter ran with an instrument you cannot inspect. Re-run each with a
   positive control in the same invocation, and check the skill that would **own** the topic
   as well as the file the report names. **A quote, line number or format that does not match is
   a lead to the passage that does, not a refutation:** find that passage and test the claim's
   point against it. If the point holds, the label is **corrected**, never **refuted**. 2026-10-28:
   a point that the skill template's section order disagreed with all 42 skills was recorded as
   refuted because its quoted skeleton was really a table; the order mismatch was real.
4. **A behaviour claim is reproduced by you**, in a disposable repo, a scratch directory or a
   container, on both sides of any platform split the claim implies. The report's own
   reproduction counts as a lead, not as evidence.
5. **The proposed wording is a claim too, and it is where most corrections land.** Check every
   flag, command and number in it against your reproduction before it goes into a rules file.
   2026-10-24, one report: its proposed fix `rg --no-ignore` still missed a tracked file in a
   hidden directory (it needed `--hidden` as well), its "`git check-ignore` does not reveal it"
   was false with `--no-index`, and its unexplained macOS non-reproduction had a documented cause
   (BSD `pgrep` excludes ancestors by default). All three were caught only by re-running.
6. **The session-load audit is checked like every other claim, and it bounds what can be
   verified.** `/sota-report` check E has the reporter paste `scripts/session-load-audit.py`
   output verbatim. At intake:
   - **No appendix, or one that does not parse as that script's output** (header, table, the
     "Proves process only" footer): every "loaded / not loaded" claim in the report is unverified.
   - **Re-run it when the transcript is on this machine** (your own sessions, a report from a
     second working tree): the `sha256` in the header must match the file, and the output must
     match the paste. Otherwise label the appendix's own content **not reproducible here
     (transcript not available)** and check it for internal consistency only.
   - **Cross-check each finding's "Loaded?" against the table.** "In context and broken" needs
     a read of that file *before* the incident's timestamp. "Never opened" needs the file absent
     *and* non-zero "Not resolved" counts explained, since those are reads it could not name.
     A diff section run after the session also counts the reporter's **report-writing reads**.
     Before 2026-11-15 it tabled them as `loaded`; it now prints a cutoff and marks them
     `read only after the code was written`. Check first-read times in an older paste by hand,
     and in any paste from before 2026-11-25 whose `--repo` was a separate worktree: it matched
     edits under `--repo` alone, so it printed "No Edit/Write of a changed file" and no cutoff.
     From 2026-12-11 a warning under the cutoff counts Bash calls after it that look like writes to
     a changed file; with that warning present, a `read only after` row is not settled by the table.
     Untracked files count whole as changed files; from 2026-12-12 the "Changed files" line prints how
     many are untracked, and a hit in an untracked file older than the transcript is tabled
     pre-existing (by mtime), not as a new hit. In an older paste, a `not loaded + new hit` row whose
     hit sits in an untracked file is a lead to check the file's age, not a routing gap yet.
   - **Process gaps are findings about rule shape** (category 2): a rules file governing the
     work whose checklist was never read or never re-read after the last edit (BUILD step 4),
     or an audit session that ran none of a loaded file's probes. Record them even when the
     report did not.
   - **The transcript cannot show a rule was applied; the diff section and the walk are the
     reporter's evidence that it was.** Check that every file under "Verdict walk" has a verdict
     per checklist item, with a reason for each "not applicable". Treat `loaded + new hit` and
     `not loaded + new hit` rows as leads: a row the walk confirmed is a rule-shape finding or a
     routing gap respectively; for a routing gap, read the owning skill's description to see why
     it did not fire. Each probe id must resolve at the stamped commit: since invariant 44 gives
     every runnable probe fixtures, `scripts/probe-fixtures/<skill>/<rules-file>/<hash>/` exists.
     The code itself is private to the reporter, so "followed correctly and fully" is verified
     only where you can reproduce the artifact (step 4: your own repos, a public diff). Elsewhere
     the verdicts are labelled **not reproducible here**, like any other claim you cannot re-run.
   - **The hooks section is the outcome evidence for a hook** (check E3, since 2026-11-18). Every
     note marked `followed no`, `partly` or `late` (since 2026-12-12: read only after a later write to the file it was about), and every signing refusal retried without a check, needs
     the reporter's reason. A missing reason is unverified; a pattern of unfollowed notes on one
     hook is a finding about that hook's text or trigger, not about the session. A row of zeros
     says nothing about registration: a silent hook leaves no record.

Then run the intake the way [ADOPTION-LOG.md](ADOPTION-LOG.md) records it:

- **Reproduce every falsifiable claim before adopting** — the reporter's reasoning is usually
  sound and their *supporting* claims are where the errors live.
- **Verify each claimed gap against the library, per item.** A tally is not a verification.
- **Read the "considered and NOT proposed" section** — it has a high adoption rate.
- **Expect `adopted with a correction` to be the common verdict**, not the exception.
- **Write the ledger entry**, including placements that differ from what was proposed and why.
- **Tag every finding row** (since 2026-12-12): `python3 scripts/ledger-tags.py --untagged` lists the new
  rows; add each key to `docs/adoption-log-tags.tsv` with its failure types, primary first (the taxonomy
  is in the file's header), and `--check` must pass. The tags are what turns "does this keep happening?"
  into a count per month instead of a re-read of every intake.
  Invariant 31 requires the entry; the reasoning is what makes it useful later.
