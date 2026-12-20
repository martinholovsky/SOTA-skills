---
description: Write a SOTA-skills field report for this session — where the guidance failed, was absent, was wrong, or was right and did not fire. Run it at the END of a working session, while the history is still in context.
---

Write a SOTA-skills field report for this session.

You have been applying the sota-* skills (or should have been). I maintain that library and
have no telemetry: it learns nothing from use unless a session like this one says so. What I
need is not a summary of what you built — it is the places the guidance failed, was absent,
was wrong, or was right and did not fire.

## First, record which version produced this

The evidence is bound to the version that produced it, so the report opens with:

    SOTA-skills version : <from the VERSION file next to the installed library>
    Library commit      : <for a symlink install: the checkout's HEAD, short sha>
    Install type        : symlink / --copy snapshot / plugin / unknown
    Date                : <today>

Resolve it without guessing: `readlink ~/.claude/skills/sota` gives the repo path for a
symlink install — `cat <that>/../../VERSION`, and `git -C <that>/../.. rev-parse --short HEAD`
for the commit. **A symlink install moves with every `git pull` while VERSION stays put** until
a release (field-reported 2026-10-12: one "1.48.0" stamp covered ten content commits), so the
version alone cannot say which text you ran. If the session spanned a pull, give the commit
range. For a plugin install look under
`~/.claude/plugins`. **If you cannot resolve it, write `unknown` and say why.** A wrong
version stamp is worse than none: it is the field a maintainer trusts to decide whether your
finding still applies.

**Do not update the library and re-run this.** The session already happened under the
installed version; updating changes the skills but cannot re-run the work, so you would
produce a report about old behaviour stamped with a new version. Report against what you
actually used. Being months behind is fine — most of the library does not move, and triage
is one `git log` on the file you cite.

## Write the file, don't print it

`FIELD-REPORT-<PROJECT>-<YYYY-MM-DD>.local.md`. Genericise as you write: no company names,
internal service names, private hostnames, or customer data. Products appear only as neutral
examples ("a Postgres instance", "an eBPF sensor").

**Where to put it: the machine's field-report inbox, never a repository.**

```sh
dir="${SOTA_FIELD_REPORTS:-$HOME/.local/share/sota-skills/field-reports}"
mkdir -p "$dir" && cd "$dir" && pwd -P     # print the absolute path you will write to
```

Write both files (the report and, below, its extract) there, whichever project the session was
in. One place per machine is what makes intake find a report: before this was named, sessions
improvised six kinds of location (a repo root, a repo's `evidence/` or `scratchpad/<date>/`,
two different sibling folders, the parent directory), and one report existed as two identical
copies (counted 2026-11-24 on one maintainer's machine, 21 reports outside the library's checkout).
**Do not write it inside the repo you are reporting on**, even an ignored path: a
working-directory secret scanner does not read `.gitignore`
(`sota-secrets-management` rules/04, verified on gitleaks 8.30.1), so the scanner fails on your own report, and an ignore rule is
a fact about one repo that does not travel with this instruction (field-reported 2026-09-15, a
red gate). Set `SOTA_FIELD_REPORTS` to move the inbox (`install.sh --field-reports DIR` records it in
`~/.claude/settings.json`, and install and update offer the default); do not pick a new place per session.

## What is worth reporting, in descending order of value

1. A rule of the library's that CAUSED a defect. Followed literally, it produced the bug.
   This outranks everything else — an absence is a gap, a wrong rule is a liability.
2. A rule you had IN CONTEXT and broke anyway. Say so explicitly and separate these from
   coverage gaps. They are evidence about rule *shape* — placement, salience, wording — and
   they change how the library is written rather than what it contains.
3. Two loaded rules that contradicted each other. Name both, say which you followed, and why.
4. Real surface area with no owning skill — a routing gap. Say what the task was, and which
   skill should have triggered from its description alone.
5. A claim in the library refuted by a primary source you checked this session — a version, a
   flag, an API behaviour, a spec. Freshness rot.
6. Something that worked, if a control or a gate caught a defect that discipline would not
   have. I need to know which mechanisms pay for themselves.

## Per finding, this structure

    What happened        — the concrete sequence, with the command, error or diff
    Why it happened      — the mechanism, not the emotion. "I was careless" is not a mechanism
    Evidence             — a transcript, exit code, file:line, or measurement someone can re-run
    Loaded?              — which rules were in context when it happened, with the search (E)
    What caught it       — the control, the gate, the reader, or "nothing; the user did"
    Proposed change      — target skill + section, and the rule as you would write it
    Confidence           — and what would falsify it

**Counting from an agent transcript: count unique `tool_use` ids, never blocks or lines.** A call
is written more than once. Measured 2026-10-22 over 1,840 local Claude Code transcripts: 90,110
Bash `tool_use` blocks, 45,431 unique ids. Of the 44,679 extra blocks, 2,986 repeat inside one
file. The rest are the same id in another file: 24,958 in subagent sidechain files, and 16,735 in
a later session file that re-stamps the record with its own session id. That fits forked subagents and resumed sessions
carrying history forward, but the harness code that writes them was not read. So a recursive
glob roughly doubles the count, and a per-file check can look clean. Join each id to its
`tool_result` when you need the outcome; the join deduplicates too.

## Four checks that decide whether I can act on it

A. Check coverage in the LIBRARY'S vocabulary, not yours. These checks are sweeps whose
*absence* you will report, so first invoke the `sota-shell-scripting` skill and read its
`rules/06` (ad-hoc commands). Before writing "nothing covers this", search for the words the library would use, not the words you would. A real example: a
gap was declared after searching "one instance | a single observation" while the corpus said
"one sample" in six files, including a named failure mode. Run a positive control in the same
command, through the same input path (same file list, same pipeline, only the needle differs), and
drawn from where your scope is least likely to reach (search a term you know is there); if the control returns nothing your instrument is
broken and the absence is worth nothing. A control proves the instrument works; it does not
prove your query asks the corpus's question, **nor that your scope contains the answer**: draw
it from where your search is least likely to reach (the router, `commands/`, a `SKILL.md`),
and print the file count beside the zero (`sota-shell-scripting` rules/06 §2).

B. Name the skill that would OWN the topic, and read its section headings. Twice, reports have
proposed rules for a file that does not cover the subject while the real owner covered it
under different words. Grep answers "does this string appear", never "is this idea covered".

C. Reproduce every falsifiable claim, and include the reproduction. If you assert a mechanism
— "X happens because Y" — build the smallest thing that shows it, and state the falsifier
before you run it. If it does not reproduce, that is an absence claim too: it needs a control
arm proving your harness can produce any outcome, or you have only shown that your instrument
reaches nothing. A null arriving instantly and identically on both runs is usually a harness
that never engaged. Report it as "did not reproduce here", not "refuted".

D. State a claim at the granularity of its evidence. One observation licenses "this happened
once". Words like always, every, by design, is truncated assert a MECHANISM, and a mechanism
is established by reading the code that implements it — never by an artifact, however clean.

## Hand over what the intake cannot re-create

The intake re-checks every claim and labels it verified, corrected, refuted or not reproducible.
It can re-run your commands against the library, but **it cannot see your session**, so for
anything only your session holds, give it the means to re-check, not your conclusion.
Field-reported 2026-11-04: a report's highest-value claim, "rule X was in context, rule Y was never
opened", could not be checked without hunting down the transcript, and its appendix had been
retyped (`copied=no` under a command that prints `NO`).

E. **"Was it loaded?": run the session-load audit, paste it verbatim, then cite it in both
directions.** It ships with the library:

    python3 <library>/scripts/session-load-audit.py --cwd "$PWD"
    python3 <library>/scripts/session-load-audit.py ~/.claude/projects/<dir>/<session-id>.jsonl

`<library>` is two levels above `readlink ~/.claude/skills/sota` for a symlink install, or the
plugin's root under `~/.claude/plugins` (look for `scripts/session-load-audit.py`). `--cwd` picks
the newest transcript recorded for that directory; pass the session's `.jsonl` when that is not this
session (its subagent transcripts beside it are found and listed, so no glob is needed). Paste its output **unedited** as the report's first appendix. It lists,
by unique `tool_use` id with timestamps: the skills invoked; every library file read, searched or
edited and **by which tool** (a rules file read with `cat`, `sed` or `grep` counts); whether each
file's Audit checklist was inside a range you read, and re-read after your last edit; and which of
its runnable probes you ran as published. It prints no command text and no project paths. **It
proves process, never compliance**: a checklist re-read is not a rule applied.

Then, for every rules file a finding calls loaded or not loaded, cite the id from that table and
its **timestamp relative to the incident**. A read made *after* the incident, while writing the
report, does not count as loaded. That 2026-11-04 report's "never opened" file had in fact been
read, about 22 hours after the incident, to write the report. "Never opened" is an absence claim:
the file must be missing from the table **and** the audit's "Not resolved" counts must be read, since
a path built from a variable or a directory-wide search is counted there rather than named. If
the script is missing or exits 2, say so and fall back to a manual search: unique `tool_use` ids
naming the file, a positive control (a file you know you read), and the total id count.

E2. **Then check what the session built: mechanically first, then by walking.** The transcript says
what you read; only the code says what you did with it. Re-run with `--diff <base>`, where the base
is the commit the session started from (the SHA before your first edit, or
`git merge-base HEAD origin/HEAD`). The script refuses a base that does not resolve, because an
empty comparand reads as a clean diff. It runs every runnable checklist probe over the files
changed since the base, counts hits on **added lines only**, and joins them with the transcript:

- `loaded + new hit`: a rule you had in context, and the code still trips it. Category 2 above,
  once the walk confirms it.
- `not loaded + new hit`: a rule that never reached you. A routing gap (category 4), once confirmed.
- `read only after the code was written`: first read after your last Edit/Write of the files that
  rules file's new hits are in (with no new hit: of any changed file, a changed doc's edit not
  counting while the diff holds code),
  usually while writing this report. It was not in front of you, so a hit is a routing gap too.
  The line above the table names the cutoff; code written through Bash leaves no cutoff, and then
  every read counts as loaded, which the script says. Code written through Bash *after* an early
  Edit/Write leaves a cutoff that is too early: a warning line then counts those Bash writes, and
  a `read only after` row may have been read before part of the code. Running `--diff` from a clean worktree is
  fine: every worktree of `--repo`'s repository is matched. If the line says Edit/Write calls were
  made *outside* them, `--repo` is not the repository you edited.

Then **walk every file listed under "Verdict walk"**: each Audit-checklist item marked met, not
met, not applicable with the reason, or not checked. **Verdict only: fix nothing during the
report**, because a fix changes the artifact the report describes. `/sota-audit` is the command
that fixes, before or after this one, and if it already ran this session over the same diff,
cite its verdicts instead of repeating them. A hit is a lead to read, not a finding: in the first
real run, 4 of 9 sampled hits were real deviations and the rest were probes from a domain the code
was not in. No hit is not compliance either; the script prints how few checklist items carry a
runnable probe at all. Paste the diff section verbatim beside the session table. Per-item verdicts
go in the private report, and the hit locations (`--show-hits`) stay on your machine.

E3. **Did the hooks act, and did you act on them?** The same audit ends with "Hooks that acted":
every refusal, ask, context note and Stop block a library hook produced, by `tool_use` id and time.
For an **ask**, the transcript records the hook's answer and never how it was resolved: say whether a
prompt reached the person, and if you do not know, say that (a permission mode may resolve it). For a
note that names rules files it says whether each was **read after the note**, only before it, or
never, and `late` when the read came only after a later write to the file the note was about; for a signing refusal, whether you read the PIN counter or the signing config, or asked the
person, before the retry. Paste it with E's appendix, then for **every note marked `followed no`,
`partly` or `late`, and every refusal retried without a check, say why**: you judged the file irrelevant (say
why), it was already in context (cite the earlier read), or you missed it. That answer is the
evidence on whether a hook changes behaviour; the replay that justified each hook could only show
where it fires. A hook that ran and printed nothing leaves no record, so a row of zeros is not
evidence the hook was installed: check the settings before calling it absent.

F. **Quote the text you propose to change, and find every copy.** Give `file:line` at the stamped
commit, before and after. Then `git grep -nF '<its rarest word>'` across the checkout and
print the hit count (one word, not a phrase: Markdown here is hard-wrapped, and a phrase misses
every copy a line break splits). The same sentence often lives in a rules file, a generated block **and the
installed copy that block was written into** (an agent file outside the repo), and a gate or probe
may match its exact words. List every hit, and say which ones you expect to change.

G. **Has it happened before?** Search the intake ledger (`docs/ADOPTION-LOG.md`), `git log -S`
on the key word (a phrase misses wrapped copies), and **your own memory or notes store** for the same mechanism (with a control
word you know is there: a symlinked store searched as `grep -r word dir` reads nothing on BSD grep,
so search `dir/` — `/sota-close` step 1). A repeat with the
rule already written down is evidence about the rule's *shape*, which is category 2 above. Print
the commands and their hits, including zero.

H. **The appendix is verbatim or marked.** Paste tool output exactly as the tool printed it. If you
trimmed, reordered or retyped anything, mark it `[edited: …]`. A retyped transcript cannot be
told apart from a fabricated one, so a re-run becomes the only evidence.

When a proposal adds text to something **every session loads** (an agent-file block, the
router), give its current size and the number of lines you would add. That is the budget judgement
you are handing to the maintainer, so hand over the numbers with it.

## Three sections that make a report land

- "Considered and NOT proposed" — things you thought about and rejected, with the reason. This
  is where reviewer judgement adds the most, and items from it have been adopted more often
  than you would expect.
- Evidence strength per finding — grade them yourself. "This rests on one case", "this is a
  near-miss I caught before acting", "these two come from the same stack". A report that
  grades itself honestly is easier to adopt, not harder.
- An appendix with artifacts — transcripts, the relevant function, the log. Genericised. I
  cannot see your repo, and "trust me" is not evidence.

## What makes a report worthless

- A tally instead of per-item verification. "15 of 19 already covered" has been wrong twice.
- Proposals with no reproduction, where the mechanism is plausible and untested.
- Findings phrased as feelings about the guidance rather than as falsifiable claims.
- Praise. I cannot act on it.
- Padding to reach a count. Two real findings beat six thin ones; say if there is only one.

## Then offer a publishable extract — but do not publish it

The file above is **private by default** and stays that way. After writing it, write a short
**extract** suitable for a public issue to its own file beside the report (below), and print it;
do not post it:

    What happened            generalised: "an eBPF sensor", not the real name
    Why — the mechanism
    Was the rule already loaded?     the highest-value field
    What caught it
    Proposed change          target skill, and the rule as you would write it
    Confidence + falsifier

**Rules for the extract, and they are not negotiable:**

- **Leave out transcripts, appendices, logs and real paths.** They carry most of the
  disclosure risk and are the least useful part to a maintainer who cannot run your repo.
- **Generalise every name** — repo, host, service, customer, branch, internal tool.
- 30–60 lines. If it is longer, you are pasting the report rather than extracting from it.
- **Never post it yourself.** No `gh issue create`, no API call, no browser. Print it and
  stop. The gap between "I generalised it" and "a human confirmed it is safe to publish" is
  where a leak lives, and a public issue is indexed and cached before anyone notices.

**Write the extract to `FIELD-REPORT-<PROJECT>-<DATE>-EXTRACT.local.md`**, beside the report
(the same inbox) — so the operator can read the exact bytes before anything is sent,
and so the submit command can reference a file rather than a paste buffer.

Then print **both files' absolute paths** and stop. The full report is the one a maintainer
takes in, so it is never left out of this message, and a bare filename is useless to a reader
in another directory:

    Full report:    <inbox>/FIELD-REPORT-<PROJECT>-<DATE>.local.md
    Extract:        <inbox>/FIELD-REPORT-<PROJECT>-<DATE>-EXTRACT.local.md   (read it first)
    Submit it:      gh issue create --repo martinholovsky/SOTA-skills \
                      --title "[field-report] <one line>" \
                      --body-file <inbox>/FIELD-REPORT-<PROJECT>-<DATE>-EXTRACT.local.md \
                      --label field-report
    No gh?          https://github.com/martinholovsky/SOTA-skills/issues/new?template=3-field-report.yml

**Do not run that command.** Print it. The operator reads the file, then runs it if they are
satisfied there is nothing private in it.

**Only if the operator says they want to submit**, and only then, two best-effort checks —
both silent on failure, neither blocking:

- **Version delta.** If the library's git repo is reachable locally, compare the installed
  VERSION against the newest tag and add one line to the extract: *"reported against 1.38.2;
  latest at time of filing 1.41.2"*. Never fetch on the report itself — this library makes no
  network request unless a human asked for one.
- **Duplicate search.** `gh issue list --repo martinholovsky/SOTA-skills --search "<key
  phrase>" --state all --limit 5`. If something matches, show it and ask whether to comment on
  that issue instead of opening a new one.

If anything in the finding is **security-sensitive** — insecure guidance, an understated
severity, a real credential — say so and point at the private advisory form instead of the
issue tracker: https://github.com/martinholovsky/SOTA-skills/security/advisories/new

## Finally

If nothing failed this session, say that instead of inventing material — a clean session is
data too, particularly about which parts of the library are load-bearing under real work.

$ARGUMENTS
