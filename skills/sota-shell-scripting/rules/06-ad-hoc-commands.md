# 06 — Ad-hoc commands: the ones you type to check something

Scope: the commands nobody commits — a sweep, a probe, a one-liner pasted from a
checklist, a quick container copy. They are unlinted, unreviewed, and run against the
system under test, so when they go wrong they produce a false finding **about the
product**, or damage the thing they were inspecting. Split out of [`rules/01`](01-safety-baseline.md) at v1.38.0 —
its zsh, sweep and blast-radius sections became §1, §2 and §3 here. The blast-radius and
process-table sections moved on to [`rules/08`](08-ad-hoc-side-effects.md) at v1.42.2, keeping their numbers,
and the listing and selection sections (§5, §5a) to [`rules/09`](09-listing-and-selection.md) (· v1.43.1) the same
way. Quoting itself stays in [`rules/01`](01-safety-baseline.md) §3, which this file assumes you have read. **Before you background any loop, read [`rules/08`](08-ad-hoc-side-effects.md) §4 and [`rules/09`](09-listing-and-selection.md) §5d**: no task is ever *about* its wait, so subject routing never loads them (field-reported 2026-11-24: an unbounded CI poll ran 26 hours; the next one, written after rules/09 §5d was read, finished in minutes).

## 1. zsh is not bash — the deviations that bite *pasted* commands

Committed scripts are immune: every one carries a `#!/usr/bin/env bash` shebang, so bash runs them
whatever your login shell is. The exposure is **interactive, pasted, and agent-issued commands** —
including the audit checklists in this library, which are written to be pasted, and **macOS's
interactive shell is zsh**. Check the operator's shell rather than assuming; then treat the table below as live. **To leave the whole zsh column behind, run a multi-command check as `bash -c '…'` or from a script file** — switching searcher (`git grep`) fixes one row and adds others: zsh still rewrites `=word`, `\b` under `-E` is read as the letter `b` on macOS (§2f), and ignored files are skipped. **The other direction** — zsh habits that break silently in bash and dash (`**` one level deep, a piped `while` losing its count) — is [`rules/05`](05-constructs-and-cleanup.md) §5a. **A `#` line in a block you hand someone to paste is a command in interactive zsh**, and text after its `;` runs: [`rules/08`](08-ad-hoc-side-effects.md) §6.

| | bash | zsh | how it fails |
|---|---|---|---|
| unquoted `$var` with spaces **or newlines** — incl. any `$(…)` file list | splits into words | **joins** into one argument ([`rules/01`](01-safety-baseline.md) §3) | **loudly** — a usage error, exit 2, from the callee — but a *file-list* command then searches **nothing**, and empty output reads as a clean tree. `set -- $p` sets **one** parameter, so `$2` is empty (field-reported 2026-10-24: `ssh -p "$2"` → `Bad port ''`); write `${=p}`, and the hook below refuses the shape. `v=$(cmd); for x in $v` loops **once** over the whole output: `for x in ${(f)v}` or `for x in $(cmd)`; the hook refuses it too (measured 2026-11-15: 11 of 18 such loops ran once over a joined list) |
| `$?` after a pipeline | last stage (`${PIPESTATUS[0]}` for the first) | same, but `${pipestatus[1]}` ([`rules/01`](01-safety-baseline.md) §3) | **quietly** — a wrong status, read as truth |
| unquoted glob in a flag value | passed through **literally**, command runs | `NOMATCH` **aborts the command**; the rest of a `;` list runs after an external one, not after a builtin (below) | `no matches found` reaches stderr even past the command's own `2>/dev/null`, but stdout and exit (1) match a real no-match, so a check reading `$out` or `$?` gets a **clean result** (below). The hook below refuses the flag-value shape (`--include=*.rs`): measured 2026-11-15, 123 of 123 such words zsh reached aborted; a glob **operand** (`ls *.md`) it does not refuse, since only 187 of 4,632 aborted |
| one unmatched glob among several operands — `grep pat present.txt nodir/*.rs`, or inside `$(ls a b* 2>/dev/null)` | the literal word errors, the matches still print (grep rc 2) | the **whole** inner command aborts — matched files lost too; `2>/dev/null` inside `$(…)` does not silence zsh's own error | **silently** — the list is empty, and the callee picks its own scope (§2b) |
| `cmd \| python3 - <<'PY'` (pipe **and** heredoc on fd 0) | heredoc wins, piped data **discarded** | `MULTIOS` **concatenates** them: the data runs as the program's first lines | bash **quietly** (script reads empty stdin); zsh an error naming *your data* (below), or **silently** when the data parses as code (`echo 42` runs) |
| an unquoted word starting with `=` (`echo =====`, `grep -c =ls f`) | a literal word | `EQUALS` (on by default) rewrites `=ls` to `/bin/ls`; a word naming no command **aborts the whole `;` list** | `echo =====` as a separator is loud **only at the tail**: commands before it printed, so `==== not found` (exit 1) is the last line of a plausible result and everything after it never ran — read top-down it passes as complete (field-reported 2026-10-20: two sessions, five hits, one cancelling the load of this file). **silently** for a real command name — measured zsh 5.9: `grep -c =ls` counted 0 where bash counted 1. Separate with `echo ---`, never a bare run of `=`; quote it, or `setopt noequals`. The tell: a nonzero exit whose last line is `<word> not found` means the list was cut there. **A bare `==` aborts too, outside `[[ ]]`**: `[ a == a ]` → `= not found` — write `[[ a == a ]]`. A cut inside `( )`, `$( )` or a function body ends only that subshell or call, and is still the half that never ran. **Reading this row does not stop it** (field-reported 2026-10-21: read 07:30:02Z, broken 07:31:02Z) — the separator is a reflex, so the control is structural: the PreToolUse hook `scripts/zsh-equals-hook.py` (on by default in the plugin; `install.sh --routing` offers it) refuses the command before it runs, and over one operator's 43,875 agent Bash calls it caught 344 of 344 real cuts with 0 false refusals (measured 2026-10-21). Claude Code 2.1.328 and later turn `EQUALS` off for their own Bash tool (checked 2026-12-27), so the hook skips this check there; a script, your own terminal and other agents still have the trap |
| an unbraced `$var` followed by `:` and a **letter**, or by `[`, even inside double quotes | a literal `:` or `[` | `[…]` is a **subscript**: `"$v[A-Z_]*"` → `*` (the range is arithmetic on unset names, so `$v[0]`, which is empty), `"$f[1]"` → the first character of `$f`. The letter is a **modifier**: `"$d:tmp"` → `bmp` (`:t`), `"$d:home"` → `/aome` (`:h`), `r=HEAD; "$r:scripts/check-invariants.sh"` → `HEADk-invariants.sh` (`:s`, `c` as delimiter); `$h:8080` and `$h:$d` are untouched | **silently** when the word completes a modifier — git was asked for a path that does not exist, its error went to stderr, and `grep -c` counted 0 (2026-10-16); loudly (`bad substitution`, the list aborts) when `:s` finds no closing delimiter. Brace it: `"${r}:path"`. Measured zsh 5.9, 2026-10-18; the zsh hook refuses it since 2026-11-22 (a modifier letter then a letter: `$f:t` stays allowed) |
| `[[ $s =~ re ]]`, then `${BASH_REMATCH[n]}` | the captures, from index 1 | `BASH_REMATCH` is **unset** (captures go to `$match`); with `setopt BASH_REMATCH` it is 1-based, so `[1]` is the **whole match** and every group shifts by one, unless `KSH_ARRAYS` is also set | **silently** — empty `-eq` empty is `0 -eq 0`, so a guard comparing two captures passes: `43/44` accepted as "N/N checks passed" (field-reported 2026-10-22), and after a regex that matched nothing too. Test a bash snippet with `bash -c`. Measured zsh 5.9 |
| a variable named `path` (`for path in`, `read -r a path`, `local path=`) or `status` | ordinary variables | `path` is the array **tied to `$PATH`**: assigning it empties the command search path, and every later command fails `command not found` (rc 127); `status` is **read-only**, so `status=$?` aborts the list. Use `p`, `f`, `rc` (zsh 5.9, reproduced 2026-10-27; 5 real failures in 33,260 local agent calls) |

**The third is the dangerous one: a failed glob means the command never runs at all.**
zsh's `NOMATCH` is on by default, so a glob matching nothing is a hard error rather than a
literal word. Verified on zsh 5.9 / bash 5.3.15 / Darwin 25.6.0:

```zsh
grep -rn --include=*.md TODO .     # zsh: "no matches found: --include=*.md" — grep NEVER RAN
                                   # bash: works, because the word is passed through
grep -rn --include='*.md' TODO .   # correct in both
```

**Why it earns a rule of its own: stdout and exit status match a real no-match exactly.** The
`2>/dev/null` on the command does **not** hide zsh's line: the glob fails while the line is
expanded, before that redirect exists (measured zsh 5.9, 2026-10-22; corrected from "byte-identical"):

```zsh
out=$(grep -rn --include=*.md   hello . 2>/dev/null)   # BROKEN:  stdout empty, exit 1, stderr "no matches found"
out=$(grep -rn --include='*.md' ABSENT . 2>/dev/null)  # GENUINE: stdout empty, exit 1, stderr empty
```

It goes silent once stderr is dropped **around** the command (`{ …; } 2>/dev/null`, `… ) 2>/dev/null`
on the assignment, a script run with `2>/dev/null`), and a check reading `$out` or `$?` never sees it. **Such a
sweep cannot tell "the codebase is clean" from "my search never executed"** — [`sota-code-security` rules/15](../../sota-code-security/rules/15-instruments-and-guards.md)'s instrument failure arriving through the shell.

Rules:

- **Quote every glob you intend the *callee* to interpret** — `--include`, `--exclude`,
  `find -name`, `rsync --filter`, any flag taking a pattern as its value, and a **git pathspec after `--`** (`git grep … -- 'bin/*'`, `git diff -- '*.yml'`), which names files in the repository, not on disk: under NOMATCH, zsh aborts `git grep … -- bin/up bin/up-aur*` with `no matches found` when the files exist only in the history being searched (reproduced 2026-10-30, zsh 5.9). This is the
  opposite of [`rules/01`](01-safety-baseline.md) §3's advice for filenames: there you quote so *your* shell does not split;
  here you quote so your shell does not *expand* at all.
- **`setopt nonomatch` is the wrong fix.** It changes global shell behaviour to hide a
  quoting bug and would mask genuine typos in real filename globs.
- **Positive-control any sweep whose output you will read as an absence** ([rules/04](04-ci-and-operational.md)): run
  it once against a pattern you know is present, and see the hit. A sweep that has never
  been shown capable of producing a hit is not evidence of a clean tree — the same
  known-good/known-bad discipline [`sota-code-security` rules/11](../../sota-code-security/rules/11-dead-path-diagnostics.md) §7 asks of any instrument.
- Do not rely on the exit status reaching you. Measured: whether the *rest* of the command
  list still runs depends on the failing command — `grep --include=*.md x . ; echo hi`
  prints `hi`, while the same glob passed to a **builtin** (`echo`, `true`) aborts the
  whole list, so the follow-up never runs either. Either way the intended command did not.
- **Never pipe into an interpreter that reads its program from a heredoc** (row 4). zsh's
  `MULTIOS` is on by default, so `echo '{"a": false}' | python3 - <<'PY'` fails with
  `NameError: name 'false'` at `<stdin>` line 1 — an error naming *your data*, which reads as
  a data bug. Measured zsh 5.9, bash 3.2 and 5.3, `sh`. Write the script to a file and pipe
  into it, or save the input to a file the heredoc opens. The same fd-0 trap, silent: `podman exec CTR sh -s <<EOF` without **`-i`** never attaches stdin, so the program reads an empty script and **exits 0** (reproduced 2026-11-01, podman 5.8.9; with `-i` it ran; docker and kubectl take the same `-i`, not measured). Feed a heredoc to an exec only with `-i`, and check the probe printed something before reading its silence as a result.

## 2. The sweep that never ran: `grep -r` over symlinks — and the positive control that catches ANY broken sweep

§1 is about a *quoting* bug stopping the command. This is the command running fine and
**traversing less than you think**. (`--include` beside a named file is the same failure: [`rules/09`](09-listing-and-selection.md) §5b.)

**`-r` vs `-R` is not one rule — it depends on which `grep` you have.** Re-measured
2026-09-09 on macOS against a target reachable **only** through the link (the first
measurement of this table put the target inside the searched root as well, so every row
found it by walking the real directory and the distinction was invisible — a vacuous
fixture, [`sota-testing` rules/06](../../sota-testing/rules/06-property-fuzzing-mutation.md) §6.3):

| binary | symlinked dir **as the argument** | symlinked dir **met in traversal** |
|---|---|---|
| ugrep 7.8.4 **and** GNU grep 3.11, `-r` | followed | **skipped, silently** |
| ugrep 7.8.4 **and** GNU grep 3.11, `-R` | followed | followed |
| **BSD grep 2.6.0** (macOS `/usr/bin/grep`) **`-r` and `-R` alike** | **skipped** — unless the argument carries a **trailing slash** (`linked/`) | **skipped, silently** |
| `rg` (defaults) | followed | **skipped** — `--follow` follows |
| `find` — BSD, GNU findutils 4.10.0 **and** BusyBox 1.36.1 alike (default `-P`) | **not followed: the link itself is the whole traversal, 1 entry, so every `-name` test is 0** — unless a trailing slash, `-H` or `-L` | **skipped, silently** — `-L` follows |

```text
scan/plain.md          scan/linked -> ../outside   outside/target.md holds the needle
ugrep      -r → 1 of 2      -R → 2 of 2
/usr/bin/grep -r → 1 of 2   -R → 1 of 2      (find -L finds both; the file IS readable)
rg            → 1 of 2      --follow → 2 of 2
```

**So on macOS's default grep, `-R` is not the fix**, and "use `-R`" is GNU/ugrep advice wearing
a generic name. Re-measured 2026-09-13, GNU grep 3.11 matched ugrep cell for cell — the split is
**BSD versus everyone else**. Verify on the binary in front of you, with a positive control that
the file is readable through the link — else a permission error and a skipped symlink look alike.

So **a recursive search over any tree that may contain symlinked directories under-reports,
and the under-report is an empty or short result that reads as a clean answer.** It bites hardest
where the tree is *made* of links: a skills or plugin directory installed by symlink, a
monorepo with linked packages, `node_modules` with workspace links, a dotfiles checkout.
Use `-R` when you mean "follow", and say which you used when you report a count.

**Control the search in the SAME invocation — and this part is not about symlinks.** It is
the general remedy for every false absence in this file, and it sits here only because the
symlink case is where it was first measured. §1 says to positive-control a sweep; the
sharpening is *where*. A control run separately is a different command against a possibly
different tree, and it is the one people skip when the result looks plausible. **Same run means
same path:** the control shares the query's file list and every pipeline stage (`xargs`,
redirections) and differs only in the needle, as `$files` does here. Read both numbers:

```bash
files=("${(@f)$(git ls-files '*.md')}")            # zsh; see `rules/01` §3
NEEDLE='the term you are sweeping for'            # not $TERM: that is the terminal type
printf 'control=%s  hits=%s\n' \
  "$(grep -lF 'KNOWN_PRESENT' $files | wc -l)" "$(grep -lF "$NEEDLE" $files | wc -l)"
```

A control of **0** means the sweep is broken and the `hits=0` beside it means nothing. This
is [`sota-code-security` rules/15](../../sota-code-security/rules/15-instruments-and-guards.md) §2.2's known-good, at one-liner scale. A control on the same
command line through a different path proves only that the shell ran (field-reported 2026-10-11;
refutation form: [`sota-code-security` rules/12](../../sota-code-security/rules/12-verifying-the-verifier.md) §1a.1). Nor does one whose path passes *through* the suspect link
rather than starting at it: the kernel resolves every intermediate link, so `find ~/L/repo -name VERSION` found the file while `find ~/L -name …` returned 0 (field-reported 2026-10-21).

**A passing control proves the instrument, not the scope.** A control drawn from *inside* the
scope you searched passes whether or not that scope excludes the answer. Field-reported: `rg -l
'positive control' skills/ --glob '**/rules/*.md'` returned 4 files, the real query returned 0
and was reported as a gap, and the answer sat in `skills/sota/SKILL.md`, which that glob never
matches. **Nor does it prove the needle's shape: a phrase is not a word.** A multi-word `-F` needle over hard-wrapped prose (Markdown, commit bodies) misses every copy that crosses a line break, and single-word controls in the same loop pass anyway. Search the phrase's rarest word and read the hits ([`rules/09`](09-listing-and-selection.md) §5a; field-reported 2026-11-24: `git grep -F 'Time Machine backs up'` returned 0 two minutes after this section was re-read, and the copy sat wrapped at `Time` / `Machine`). **Nor is one spelling every spelling:** a filename or identifier (`statusline`) is usually written differently in prose (`status line`, `status-line`), so search a case-insensitive alternation of the joined, spaced and hyphenated forms (`grep -ciE 'status[ -]?line'`) before calling it absent (field-reported 2026-12-13: `grep -cF statusline install.sh` printed 0 beside a passing control while the installer spelled it `status line` 5 times, counted at intake, and the absence reached the operator). **Draw the control from where your scope is least likely to reach**, and print the file
count beside the zero: a denominator that is implausibly small for the corpus is the tell. **A control scoped to HEAD reads HEAD, never the working tree after `git stash`**: stash keeps untracked (and ignored) files, so the file you just added, the one the control must exclude, is still searched (reproduced 2026-11-03, git 2.55.0: after `git stash` the untracked file was still there; a sweep over `git ls-files` found 0 hits, the working tree 1; field-reported the same day). Iterate `git ls-files <pathspec>`, read `git show HEAD:<path>`, or search a throwaway `git worktree add --detach <dir> HEAD`.

**Where you have nothing to control *with*, print a denominator instead.** A positive control
needs a term you already know is present — unavailable exactly where this fails most: an
**extraction** or **fetch** into a blob you have never opened. Field-reported, six empty
results in one session each read as a fact about the subject — `cpio -i` listed 0 files from
an RPM (it cannot read zstd payloads), `tar -tzf` found 0 members in a valid 39.8 MB archive,
a fetch returned an empty page (an anti-bot challenge), `apt-cache depends` printed nothing
(wrong query shape). Every one was the reader failing, and every one rendered as `0`.

The fix is mechanical and needs no prior knowledge of the target: make each extraction,
fetch or search emit **what it got** beside **what it found**, in the same invocation. **And a count from a regex classifier ships with a printed sample of its matches**: a denominator says how much you read, a sample says what you counted (field-reported 2026-10-22, four times in one session: "23 still `exit`" was the word inside `echo "exit=$?"`, and a hook-firing count of 18 included the hook's own source; the real count was 6). **Key the sample to the producer the claim is about** (the test name, the job id), not the first match: a line many producers print reads the same from all of them. Field-reported 2026-10-30: `grep -o … | head -1` re-derived a cross-check as "1 agreed" from the first test's health line; listing every match showed 1, 10, 8, 6, 8, 10, and the identity test's own line said 8. **A sample shows what the filter kept, never what it dropped**: when the result becomes an exact-match control (an accept list, an expected set), take it from the unfiltered record. Field-reported 2026-10-30: `grep -E "checksum|Size"` over a package check's reasons showed two, the raw record had a third, and an exact-set accept entry built from the two would never have matched.

```bash
# BAD  — a fact about the subject, or a broken reader. Indistinguishable.
rpm2archive -n "$RPM" | tar -xO ./boot/config-* | grep -c CONFIG_BPF_LSM

# GOOD — the denominator localises the failure in one step
printf 'ARCHIVE_BYTES:%s  MEMBERS:%s  CONFIG_LINES:%s\n' \
  "$(wc -c < "$TGZ" | tr -d ' ')" "$(tar -tzf "$TGZ" | wc -l)" "$(grep -c '^CONFIG' "$CFG")"
```

`CONFIG_LINES:0` alone is a finding about the kernel. `CONFIG_LINES:0` beside
`ARCHIVE_BYTES:39802880 MEMBERS:0` is a finding about your `tar` invocation. Same rule for a
store rather than a file — an empty result carries the store's identity *and* its inventory:
[`sota-code-security` rules/13](../../sota-code-security/rules/13-context-dependent-silence.md) §6.

**And where a command *reports* what it did, read the result instead.** `cargo clean` printed
`Removed 740751 files, 75.8GiB total` — specific and authoritative — while `df` showed nothing
freed, a snapshot still holding the blocks. Two instruments caught it by luck, not by design.

**Every searcher has silent-exclusion defaults, and they differ — so the fix is naming them,
not switching tool.** Measured on one tree holding four matches (plain, hidden, gitignored,
behind a symlinked dir):

| searcher | found | what it dropped, silently |
|---|---|---|
| `rg` (defaults) | **1 of 4** | gitignored (**tracked ones too**, below), hidden, and symlinked-dir contents |
| `grep -R` (see below) | 3 of 4 | the gitignored file |
| `rg --no-ignore` alone | **2 of 4** | **still every hidden dir** — and it searched *more* files |
| `rg --hidden --no-ignore --follow` | **4 of 4** | — |

**`--no-ignore` is the trap inside the trap.** It is the flag that *sounds* like "stop
excluding things", so it is the one reached for — and it does not touch hidden directories
at all. Because it searches strictly more files than the default (measured on one repo:
**1042 vs 404**), the run reads as the more thorough one while missing the same matches. An
agent-rules tree is exactly what this hides: `rg PAT .` never enters `.claude/`, `.github/`
or `.githooks/`. Only `--hidden` reaches them (404 → 576 files, 2 → 4 matching files). **A standalone `ugrep -r` skips them too**: measured 2026-10-25, ugrep 7.8.4 found `ci/b.yml` and missed `.github/workflows/a.yml` at rc 0, and `--hidden` found both — an agent's `grep` wrapper that adds `--hidden` hides this, so calling the binary by name (below) changes the answer. **A tracked file is not exempt.** `rg` matches ignore patterns against *paths*, never the git index, so a file committed with `git add -f` under an ignored glob (evidence, scorecards, fixtures — the paths most often force-added) is skipped by default, and `git check-ignore -v` is silent on it (exit 1) unless given `--no-index`. Measured 2026-10-24 (ripgrep 15.2.0, git 2.55.0), two tracked files under ignored globs, one inside a hidden dir: default `rg` 0 of 2, `--no-ignore` 1 of 2, `--hidden --no-ignore` 2 of 2, `git grep` 2 of 2. For what the repository holds, `git grep` (the index: tracked only, hidden included); for what is on disk, `rg --hidden --no-ignore` (it enters `.git/` too); `git ls-files -ci --exclude-standard` lists every tracked file an ignore rule hides. Field-reported 2026-10-24: 69 such files, default `rg` 0, and "no cards exist" committed to a handoff.

**And check what your `grep` and `find` actually are** (`type grep find`): agent and IDE environments
routinely alias it. In one measured case it was a shell *function* running `ugrep -G
--ignore-files --hidden -I --exclude-dir=.git …` — so it honoured `.gitignore` (which GNU
grep does not) and skipped binaries, neither of which appears in any manual the reader would
consult. **An absence measured through an unexamined wrapper is not an absence.** A count that **gates** an action (`grep -c … && run`) is a control: search a literal needle with `-F` (§2f). Field-reported 2026-10-30: the wrapper's ugrep counted 0 for `'^RATCHET'` where `/usr/bin/grep` counted 1, so the gated measurement never ran. **The same snapshot makes `find` a function running bfs**, which rejects a relative date that BSD and GNU `find` accept: `find . -newermt "6 months ago"` gives `Invalid timestamp`, and behind `2>/dev/null` an empty, clean-looking result. `-mtime -183` works in all three (measured 2026-11-22: bfs in the agent shell, macOS `/usr/bin/find`, GNU findutils 4.10.0; field-reported the same day). **bfs also returns a different order on each run**, so never pair two runs by line (`paste <(find …) <(find … | xargs git hash-object)`): the counts agree and the rows are misaligned. Derive both columns from one list (`git hash-object --stdin-paths < list | paste - list`), or `sort` both (measured 2026-11-24, bfs 4.1.1: 5 runs over a 350-file tree gave 5 orders, `/usr/bin/find` and `find -s` gave 1; a 10-file directory gave 1, so a small test tree hides it; field-reported the same day, where it retracted a correct cause).

**Two tools can answer to the same name.** Measured in one agent environment: `grep` was a
shell *function* running **ugrep 7.8.4**, except that any `-z`/`-Z` argument was routed to
`command grep` — **BSD grep 2.6.0**, where `-z` means null-data rather than *search inside
archives*. So `grep --version` and `command grep --version` named different programs, and one
flag decided which one ran. Call the binary you mean (`ugrep …`, `rg …`) when the semantics
matter, and check `type grep` before trusting a sweep's flags.

Worth knowing rather than mandating, since availability varies: **ugrep** carries the features
an audit sweep actually wants — `--bool` for `A AND B NOT C` queries (verified working), `-z` to
search inside archives and compressed files, `-Z` fuzzy, `-Q` interactive; **ripgrep** is
fastest and gitignore-aware by default (which is an exclusion, see the table above);
**ast-grep** answers construct questions regex cannot. Use what is installed, and say which.

Choose by the question, not by fashion: a regex tool answers *"does this string appear"*;
answering *"is this construct used"* wants an AST matcher (`ast-grep`, a language's own
query API), because a regex generalises from whichever spelling you thought of and cannot
follow a value into a helper ([`sota-code-security` rules/15](../../sota-code-security/rules/15-instruments-and-guards.md) §2.1). Use whichever is
installed — and **report the tool, its flags and its exclusions in the same sentence as the
count.**

## 2a. `rg -r` is `--replace`, not "recursive" — the same trap inverted

§2's `grep -r` fabricates a false **absence**. Its twin fabricates false **content**, and
the reflex that produces it is the same muscle memory:

```
rg -rn --no-heading "events_dropped|queue_len" crates/
```

`rg` is recursive by default, so `-r` is free to mean `--replace`, and it consumes the next
argument as the replacement template. Every matching line prints with the match **rewritten**,
and it exits **0**. Field-measured: that command printed source reading `pub n: u64` and
`let mut n = 0_u64` — which reads exactly like a field that has been renamed. Three hours
later, in the same session, it happened again and produced a document containing the phrase
*"shared n test suite"*.

| | what it does | what the output looks like |
|---|---|---|
| `grep -r` over a symlinked dir | silently skips it | "no matches" — a clean absence |
| `rg -r PATTERN PATH` | rewrites every match to `PATTERN` | real lines, real paths, wrong content, exit 0 |

The absence at least *looks* like nothing. This one looks like evidence, and it is the
shape you then quote into a finding or a commit message.

**Fix:** `-n` alone for line numbers; `--replace` spelled out when you actually mean it. And
**`cat` one hit before building an argument on a surprising search result** — the tell here
was never the exit code, it was that the content was implausible ([`sota-code-security`
rules/15](../../sota-code-security/rules/15-instruments-and-guards.md) §2.1, sixth
bullet). Writing this trap into a personal rules file did **not** prevent the second
occurrence; noticing the implausible output did.

**A second tell, mechanical rather than judgemental.** `-rn` parses as `-r n`, so the
`-n` you typed is eaten as the replacement template and never applied. The output comes
back as `path:content` when you asked for `path:LINE:content` — **if you typed `-n` and
the line numbers are missing, the content has been rewritten.** Verified on ripgrep 15.2.0,
both arms, exit 0 each time:

```console
$ rg -n  'Missing .*gate for' .     $ rg -rn 'Missing .*gate for' .
./b.py:1:beta Missing auth gate...  ./b.py:beta n deletion
./a.py:1:alpha Missing auth gate... ./a.py:alpha n deletion
```

This matters because the plausibility tell is weakest exactly where you need it: an
unfamiliar tree, a language you do not write, a rewritten line that is merely odd rather
than absurd. The line-number test needs no knowledge of the file at all.

**Three independent reporters have now hit this with the rule installed, two with it
loaded in context.** That is the calibration: the lever is not stating it more loudly.
A reporter who had written the trap into their own rules file hit it again three hours
later; another read this section's one-line index entry and hit it fourteen tool calls
afterwards. Prefer a mechanical tell you can apply to output you already have.

## 2b. An empty command substitution removes the filter rather than matching nothing

§2 and §2a distrust a suspiciously *empty* result. This points the same discipline at an
implausibly *full* one:

```bash
git log --author="$(get_author)" --oneline | wc -l     # 373 of 373 commits, exit 0
```

The substitution expanded to `""` and the filter **matched everything**: asked *"what did this
person commit?"*, answered *"what is in this repo?"* Quoted, so this is not SC2086.

**Which flags do this, measured 2026-09-13 — the split is the useful part:**

| the empty value is a… | it becomes | measured |
|---|---|---|
| **pattern / substring** | **matches everything** | `git log --author=""` and `--grep=""` 373 of 373 · `grep -e ""` 3 of 3 |
| **identifier** | rejected, or matches nothing | `ps -p ""` exit **1** on BSD *and* procps-ng 4.0.4 · `find -name ""` 0 hits, exit 0 |
| **positional operands** (a file list) | the callee's **default scope** — often everything | `pytest $(ls …)` emptied by zsh `NOMATCH` ran `testpaths`, 3 of 3 tests for 1 intended (pytest 9.1.1, 2026-09-30). Build lists with `find`, print the count, refuse zero |
| a **directory** operand (`cd "$dir"`) | a no-op at **rc 0**, so you stay where you were and write there — zsh 5.9, bash 3.2 (macOS `/bin/bash` and `/bin/sh`) and dash alike; only bash 5.3 refuses (`null directory`, rc 1) | measured 2026-10-14/15: `cd "$UNSET" 2>/dev/null \|\| cd "$scratch"` never took the fallback in zsh, and a probe wrote two files into the repo root. Use `cd "${dir:?unset}"` — it aborts the list in all five, at a status that varies (zsh 1, bash 127, dash 2) |

So a `--filter`-shaped flag is dangerous when it filters by *pattern*, merely useless when it
filters by *id*. (Separately: `ps -axo … -p "$pid"` lists **every** process even for a valid
pid — `-a`/`-x` override `-p` — so an implausibly large result there is the flags.)

Guard the substitution, not the command:

```bash
author="$(get_author)"
[[ -n ${author} ]] || { printf 'no author resolved\n' >&2; return 1; }
git log --author="${author}" --oneline
```

The tell is §2a's: the **result was implausible** before it was wrong — treat one far
*larger* than expected exactly as a clean zero ([`sota-code-security` rules/15](../../sota-code-security/rules/15-instruments-and-guards.md) §2.1).

## 2c. A search pattern that begins with `-` is parsed as a flag

§2a rewrites your output and §2b widens your filter. This one **destroys the query** and
hands back a clean zero. A pattern is *data*, but the tool sees argv:

```console
$ rg -c -F '- [ ]' . 2>/dev/null ; echo "exit=$?"
exit=2                                  # no output at all
$ rg -c -F '- [ ]' . 2>&1 | head -1
rg: unrecognized flag -                 # the evidence 2>/dev/null destroyed
$ rg -c -F -e '- [ ]' .
./t.md:2                                # the real answer
```

Field-reported: a tracker sweep reported **zero** unchecked boxes against a real **65**,
and the session nearly opened by announcing an empty backlog.

**Put the pattern after `-e`, or the argument list after `--`, whenever the pattern is
data** — not only when you notice it starts with a dash. You will not always notice: the
same trap bit a `printf` while its victim was building the fixture to demonstrate it.

**And it is shell-dependent, which is why "I tested it" is not an answer.** The identical
command is correct in one shell and broken in another — measured on one machine:

| | `printf "- [ ] box\n"` | exit |
|---|---|---|
| bash 5.3 builtin | `invalid option` | 2 |
| zsh 5.9 builtin | prints correctly | 0 |
| `/usr/bin/printf` (BSD) | `illegal option` | 1 |
| `/bin/sh` | `invalid option` | 2 |

A contributor who checks this in zsh concludes the trap is imaginary. Three different
exit codes across four implementations, and only one of them is success.

**The combination never to write** is a `-`-leading pattern **+** `2>/dev/null` **+**
`$?` read after a pipe: the first manufactures the wrong answer, the second hides the
reason, and the third certifies it ([`rules/01`](01-safety-baseline.md) §3 for why `$?` after a pipeline is the
last stage's status).

## 2d. `cmd 2>/dev/null || echo "missing X"` reports your broken sweep as their defect

The `||` arm is meant to mean *"the pattern was absent."* It fires on **every** non-zero
exit, and `2>/dev/null` has already destroyed the evidence of which one. `grep` exits `1`
for no-match and `2` for an unreadable or missing path — `||` cannot tell them apart:

```console
# one path in the list does not exist
$ grep -rnE 'Werror|/WX' CMakeLists.txt cmake/ Makefile_absent 2>/dev/null || echo "no -Werror"
CMakeLists.txt:1:add_compile_options(-Werror)
no -Werror          <- it printed the match AND the verdict that contradicts it

$ grep -rnE 'Werror' CMakeLists.txt Makefile_absent >/dev/null 2>&1 ; echo $?   # 2, path missing
$ grep -rnE 'ZZZ'    CMakeLists.txt                 >/dev/null 2>&1 ; echo $?   # 1, truly absent
```

The failure is **directional**: it manufactures findings rather than hiding them, so an
auditor sees plausible output and files it against someone's codebase. In zsh an unquoted
`Makefile*` that matches nothing raises NOMATCH and aborts the whole command, so neither
the `grep` nor the `|| echo` runs and the item silently yields nothing at all (§1). **The same shape in a test:** `if cmd; then fail "accepted"; fi` passes for every reason `cmd` can fail. Field-reported 2026-10-30: a "commit refused without the security key" test passed because git refused the commit for a missing `user.email`. Assert the refusal's own message ([`sota-testing` rules/09](../../sota-testing/rules/09-security-testing.md) §1, "the control's refusal signature").

**Never suppress stderr on a sweep whose *absence* you intend to report.** Branch on the
exit code you actually mean, and print the captured stderr beside the verdict:

```sh
err=$(grep -rnE "$pat" $paths 2>&1 >/dev/null); rc=$?
case $rc in
  0) echo "FOUND" ;;
  1) echo "ABSENT" ;;
  *) echo "SWEEP FAILED (rc=$rc): $err" ;;   # never the same branch as ABSENT
esac
```

This library shipped the broken form in **11 files** of its own audit checklists until
v1.42.2 — found by a reporter, not by any gate. A checklist line is a control, and a
control that cannot distinguish "clean" from "did not run" is the silent-control-failure
shape ([`sota-code-security` rules/10](../../sota-code-security/rules/10-silent-control-failure.md)). With `-q` the split depends on the binary: a match exits `0` even when another operand is unreadable on BSD grep 2.6.0 and GNU grep 3.11, but **ugrep 7.8.4 exits `2`** (all measured 2026-10-27), so there `-q f1 f2 || echo` reports absence beside a match it found. Name no file that may be missing: search with `-r` and `--include=NAME` instead, which every binary answers with `1` when nothing matches. Where a one-line probe cannot hold the `case` above, keep stderr visible rather than suppress it.

## 2e. A label that states the verdict is not evidence of the verdict

§2d's `|| echo` fires on any non-zero exit. This is its **unconditional** twin, and it is
worse, because it fires always:

```bash
ps -axo pid=,command= | grep -c "[m]y-job"; echo "^ 0 = nothing running"   # printed 1
```

The label is typed **before** the command runs, so it records what you expected rather than
what happened — and it renders in the same block as the real output, where prediction and
measurement are typographically identical on re-reading. `;` cannot propagate a
contradiction — **nor can a newline, which is a `;`**: an asserting edit gates the next line only when joined to it with `&&` ([`rules/04`](04-ci-and-operational.md) §1b) — and a literal string cannot be falsified by the line above it.

Measured 2026-09-18: four instances in one session, each contradicted by the output directly
beneath it. The costly one asserted a rule was **absent from a corpus** one line above output
proving it was present — the next step would have been adding a rule that already existed.

**Print the value, not your reading of it.** Where a verdict is genuinely needed, derive it
from the same variable the command produced:

```bash
n=$(ps -axo command= | grep -c "[m]y-job")
[ "$n" -eq 0 ] && echo "none running" || echo "$n still running"
```

That is [`sota-code-security` rules/14](../../sota-code-security/rules/14-control-not-in-force.md) §1 applied to your own scrollback: a claim is sited in
the **consumer**, derived from the value it actually received. **The tell on review** is a
line beginning `^`, `(` or `<-` that asserts a *state* rather than naming a *quantity*. Read
the output above it before believing it — including your own. **A script's failure message is the same label on the failure path**, which is exactly when someone acts on it: print what was observed (`last status: ''; empty = the probe never ran`), never a guessed cause (field-reported 2026-11-01: "a model file is likely missing" sent the reader to the wrong subsystem when the probe itself had not run). **A transcript filtered to the lines you expect is the same label, assembled by `grep`**: `git commit … 2>&1 | grep -E 'passed|FAIL'` can show only the outcomes you listed, so a hook that aborts **silently** prints nothing and the success lines that did print become the whole picture (field-reported 2026-11-03: five `passed` lines, no commit; reproduced, zsh 5.9: `sh -c 'echo "a passed"; exit 3' 2>&1 | grep passed` printed the line with `$?` 0 and `${pipestatus[1]}` 3). Read the verdict from the exit status and the end state (`git log -1`, the artifact), never from a filtered transcript. **For a commit, compare HEAD before and after**: `b=$(git rev-parse HEAD)`, commit, then `[ "$(git rev-parse HEAD)" != "$b" ] || echo "no commit was made"`; that caught a refused commit this rule was loaded for and did not prevent (field-reported 2026-12-25).

## 2f. A backslash escape (`\b` `\<` `\s` `\w` `\d`; in `sed`, `\|` `\+` `\?`), or a `^`/`$` inside a pattern, is a property of the machine, not of the tool

`\b` and `\<` are not portable, and failing them is **silent**: no match, exit 1,
indistinguishable from a true absence. The same pattern, the same git and the same repository
**answer differently on different machines** — that part is measured below, on four builds.

The *mechanism* is verified on one of them and is stated at that width: on the macOS build,
`nm -u` shows `_regcomp` **imported** with only git's own `_git_regcomp` wrapper defined, so
that git inherits the platform's regex rather than carrying its own. Do not assume the same
linkage elsewhere — the equivalent check on an Alpine build returned neither an imported nor a
defined `regcomp` while `nm -D` still listed 252 symbols, which is a fact about that
instrument, not about the binary. **You do not need the mechanism to act on this**: the
behaviour is the rule, and the control below is what makes it visible.

Measured 2026-09-18 over a file containing `53`, control (`53` alone) matching in every row:

| platform | git | `\b` / `\<` | `[[:<:]]` |
|---|---|---|---|
| macOS, system BSD regex | 2.55.0 | **no match** | matches |
| Debian, glibc | 2.39.5 and 2.47.3 | matches | **no match** |
| Alpine, musl | 2.45.4 | matches | — |

**There is no version to pin** — three older gits match `\b` and the newest does not. The GNU
and BSD forms are **mutually exclusive**, so neither is portable. Use `-P` where PCRE is
compiled in, or drop the boundary and filter afterwards.
**Class escapes split the same way** (measured 2026-09-30, control `7687` matching everywhere): `\s` and `\w` match on Debian git 2.39.5 (glibc) and Alpine git 2.54.0 (musl) and **match nothing** on macOS git 2.55.0; `\d` matches nothing on **all three** — it was never ERE. Write `[[:space:]]`, `[[:alnum:]_]`, `[[:digit:]]`, or use `-P`. **On macOS the escape is read as the plain letter, not dropped** (re-measured 2026-10-27, git 2.55.0, lines printed): under `-E`, `a\b` matched `ab` and `foo\b` matched `foobar`, so the pattern can also match the *wrong* lines, while the default BRE (`git grep` without `-E`) honoured `\b`, `\s` and `\w` like `-P`. **BSD `sed` reads `\b`, `\<` and `\>` as plain characters with or without `-E`**, so `sed -i '' 's/\bfoo/X/'` leaves `foo` alone, edits `bfoo`, and exits 0: an edit that did not happen (measured 2026-12-22; GNU sed 4.9 honours them; the zsh hook refuses it on macOS). Write `[[:<:]]`/`[[:>:]]` (BSD only) or `perl -pe`. **A `^` or `$` that is not at the pattern's edge splits by binary** (measured 2026-10-30 on macOS, over a file of `a^b`, `ab`, `a$b`): BSD grep 2.6.0 BRE and git 2.55.0's default BRE read `a^b` and `a$b` as literals; ugrep 7.8.4 — the binary behind many agents' `grep` wrapper (§2) — matched `a^b` to the **other** line (`ab`) under both `-G` and `-E` (why was not read in its source), and found nothing for `a$b`; every ERE (BSD `-E`, `git grep -E`, ripgrep 15.2.0) finds nothing. GNU grep was not measured. With `-F`, all five printed the literal line. **So a needle that is data is searched with `-F`** (and `-e` when it may begin with `-`, §2c): a metacharacter in a literal is a property of the binary, not of the pattern. **A pattern can also be refused outright, at exit 2**: ugrep 7.8.4 rejects bounded repetition on both sides of a needle, `.{0,50}X.{0,50}`, with `exceeds complexity limits` (measured 2026-11-01), and **an unbounded `*` or `+` before the needle counts as the other side** when its class can match the needle's own characters: `[a-z_]*_tp.{0,200}` and `.*_tp.{0,200}` are refused, while `a*_tp.{0,200}`, `[a-z]*RATCHET.{0,200}` and a bounded `[a-z_]{0,5}_tp.{0,200}` compile. **The threshold rises with the needle's length**, nearly the same in both shapes and for `.` or an ASCII class: refused from about `{0,16}` for a one-character needle, `{0,28}` for `_tp`, `{0,46}` for `ratchet` (re-measured 2026-11-14; field-reported the same day). A bound after a plain literal (`X.{0,200}`), `-P` and BSD grep compile every one of these. And `ugrep` called **by name** defaults to `-E`, so a BRE interval `\{0,200\}` is read as literal braces: exit 1 and no error, the silent kind, where the `grep` wrapper (§2) read it as an interval (measured 2026-11-14). Under `2>/dev/null` a refusal is empty output, a false absence; for context around a match, put the bound after a plain literal, use `-P`, or print line numbers and read the range. **GNU BRE's `\|`, `\+` and `\?` split by tool, not by machine**: macOS `/usr/bin/sed` reads them as plain characters (`sed -n '/a\|b/p'` printed 0 of 2 matching lines) while macOS `/usr/bin/grep` (2.6.0-FreeBSD), GNU sed 4.9 and GNU grep honour them (measured 2026-11-22; field-reported the same day, an empty listing of rows edited a minute earlier). Write `sed -E` with a bare `|`, `+`, `?`.

This cost two false absences in one session: a count search over an agent file that plainly
contained the number, and a reference sweep that reported zero while five references existed.
Both were caught only because a second, differently-shaped measurement disagreed. **Run §2's
positive control on the search itself.**

**The placement defect this section predicted, then repeated.** §2 once filed its control under a
heading about symlinked directories, and on 2026-09-21 a second reader on a different stack hit
this section anyway: `git grep -cE '\b(TODO|FIXME)\b'` returned 0 files on macOS, its control 0
too. Two independent readers, one cause, so the heading was the defect: §2 now names the control
in its own title. **A rule filed under where it was first measured is filed under the wrong
thing** — index it by what it is *for*.

## Audit checklist

- [ ] **Command substitutions that supply a filter are guarded for empty** (§2b) — an empty
      value makes a **pattern** flag match everything (`git log --author=""` returned 373 of
      373); an identifier flag rejects it instead. An implausibly LARGE result is the tell; an
      empty **file list** hands the callee its default scope — print the count, refuse zero; an
      empty **`cd` operand** is rc 0 in zsh, bash 3.2 and dash, so `cd "$d" || fallback` never falls back
- [ ] **No `rg -r` used to mean "recursive"** (§2a) — it is `--replace`, it rewrites every
      match to the next argument and exits 0, so the output is false *content* rather than a
      false absence. `grep -rn 'rg -r' ` your own scripts and scrollback before quoting a
      surprising search result
- [ ] **Is any search pattern passed as a bare argument when it could begin with `-`?** (§2c)
      It is parsed as a flag, the error goes to stderr, and you get a clean zero. Use `-e
      PATTERN` or `--` whenever the pattern is *data*. The unforgivable combination is
      `-`-leading pattern + `2>/dev/null` + `$?` after a pipe. Shell-dependent: the same
      `printf` succeeds in zsh and fails in bash, so one green run proves nothing.
- [ ] **Does any check report an absence through `|| echo` with stderr suppressed?** (§2d)
      `cmd 2>/dev/null || echo "missing X"` fires on *every* non-zero exit — grep's `2`
      (unreadable path) is indistinguishable from `1` (absent) once stderr is gone, and it
      manufactures findings about someone else's code. Branch on the exit code and print the
      captured stderr. Sweep your own checklists for the shape: `grep -rn '2>/dev/null ||'`.
- [ ] **Does any command carry a hardcoded label asserting its own result?** (§2e) — a
      trailing `; echo "^ 0 = ..."` is a prediction typed before the run, and `;` cannot
      propagate a contradiction. Sweep your own scripts and scrollback for `; *echo` beside
      a counting command; print the value and derive any verdict from the variable the
      command produced. And is any verdict read from a transcript filtered to expected lines (`| grep -E 'passed|FAIL'`)? A silent abort prints nothing; read the exit status and the end state, and for a commit compare HEAD before and after
- [ ] **Does any search rely on `\b`, `\<`, `\s`, `\w` or `\d`, or a `sed` on `\|`, `\+`, `\?`?** (§2f) — absent from BSD/macOS regex, and
      `git grep` inherits the platform's, so the same pattern silently returns zero on one
      machine and matches on another. There is no version to pin. Use `-P`, the POSIX
      bracket form, or no boundary at all — and control the search. And does a **literal** needle contain `^` or `$`? Search it with `-F`; ugrep and BSD grep match different lines. And does a pattern carry `{m,n}` on both sides of the needle, or after it with a `*`/`+` before it, with stderr suppressed? ugrep may have refused it (rc 2)
- [ ] **Sweeps: is the searcher's traversal and exclusion set stated with the count?** (§2)
      `-r` skips symlinked dirs met in traversal and `-R` follows **only on ugrep/GNU** —
      on BSD grep (macOS `/usr/bin/grep`) neither does; `rg` skips gitignored and hidden by
      default — gitignored **including tracked, force-added files** (`git grep` for the index, `rg --hidden --no-ignore` for disk); `type grep` may reveal a wrapper. Control the sweep with a known-present term
      **in the same invocation, through the same input path**, drawn from where the scope is least likely to reach: a
      control from inside a too-narrow glob passes while the answer sits outside it. Before reporting an absence, was the needle searched in its joined, spaced and hyphenated spellings, case-insensitively (`status[ -]?line`, §2)?
- [ ] **Every extraction or fetch printed a denominator, and every regex count a sample of its matches** (§2) — bytes retrieved, members
      listed, total files — in the **same invocation** as the result read from it. `LINES:0`
      alone is a fact about the subject; `LINES:0` beside `MEMBERS:0 BYTES:39802880`
      localises it to the reader. Required wherever a positive control is unavailable
      because nothing is known to be present in the target yet.
- [ ] **zsh joining bugs** (§1) (the inverse of SC2086, and unlinted): in any zsh script or
      snippet, `grep -nE -e '\$\{([a-zA-Z_][a-zA-Z0-9_]*|[0-9]+):\+[^}]*\$' -e '[a-z] \$[a-zA-Z_]+$' <file>` for
      `${var:+--flag $var}` and bare `cmd $args`. Each passes **one** argument in zsh
      where bash passes several. Confirm by running it: `printf "[%s]" $args` prints one
      bracket group, `${=args}` prints several. Symptom to recognise in a bug report — a
      **usage error (exit 2) from the callee**, which looks like the tool is broken.
- [ ] **Does any command pipe into `interpreter - <<EOF`?** (§1) Both claim fd 0: bash drops
      the pipe, zsh prepends it to the program. Sweep with `grep -nE '\| *[a-z0-9]+ +- *<<' <file>`. Same section, two more silent rows: an **unquoted glob in a flag value or a git pathspec** (`NOMATCH` aborts the command with a genuine no-match's stdout and exit) — `grep -nE -e "(--include|--exclude|--glob|-i?name)[= ][^'\"[:space:]]*[*?]" -e "git .* -- ([^'\"[:space:]]+ )*[^'\"[:space:]]*[*?]" <snippet>`, quote each hit; and **`${BASH_REMATCH[n]}` in a snippet run under zsh** (unset, or 1-based) — run it with `bash -c`.
- [ ] **An unquoted `=word`, or `set -- $scalar`, in a zsh command** (§1, `EQUALS` and the `$var` row): `python3 scripts/zsh-equals-hook.py --check <snippet>`, a lexer that exempts quotes, heredocs, comments, `[[ ]]` and `(( ))` — the regex once given here flagged 1,686 clean commands of 43,875 and missed bare `==` (2026-10-21); since 2026-10-27 it also reports a variable named `path`/`status`, a spaced literal expanded unquoted, `$PIPESTATUS`/`$BASH_REMATCH`, `git grep` escapes (§1 rows, §2f), and since 2026-11-15 a `for` list `$v` assigned from `$(…)` and an unquoted glob in a flag value, and since 2026-12-22 `\b`, `\<` or `\>` in a macOS `sed` regex; without the script, `grep -nE '(^|[[:space:]])(=[^[:space:]=]|==+([^[:space:]=]|[[:space:]]|$)|={3,})' <snippet>` and read each hit — quote each hit; `=cmd` silently becomes that command's path, and a word naming no command aborts the list. Separators are `echo ---`; a tool result ending `<word> not found` after a nonzero exit was cut there.
- [ ] **An unbraced `$var:` before a letter in a zsh command** (§1, modifiers): `grep -nE -e '\$[A-Za-z_][A-Za-z0-9_]*:[A-Za-z]' -e '\$[A-Za-z_][A-Za-z0-9_]*\[' <snippet>` — brace each hit (`"${var}:…"`, `"${v}[…]"`); `"$rev:path"` can silently become a different path, and a `grep -o` given `"$v[A-Z_]*"` handed grep the pattern `*` (field-reported 2026-10-21).
