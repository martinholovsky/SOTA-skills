# 05 — Constructs & Cleanup: arrays, IFS, traps, tests, globbing

Scope: the constructs a script is assembled from, and the way each of them fails. Split out
of [`rules/01`](01-safety-baseline.md) at v1.37.0, which keeps the safety baseline — shebang, `set -e` semantics,
quoting, and the zsh deviations that bite pasted commands. Quoting is [`rules/01`](01-safety-baseline.md) §3; this
file is what you reach for once the expansion itself is correct.

## 1. Arrays for command building (SC2089/SC2090/SC2086)

```bash
# BAD — flags in a string; quoting inside the string does NOT survive expansion
opts="-v --exclude '*.log'"
rsync $opts src/ dst/

# GOOD — array; conditional construction is natural
rsync_opts=(-a --delete)
[[ ${VERBOSE:-} ]] && rsync_opts+=(-v)
[[ ${EXCLUDE:-} ]] && rsync_opts+=(--exclude "$EXCLUDE")
rsync "${rsync_opts[@]}" -- "$src/" "$dst/"
```

Empty-array expansion under `set -u` errors on bash < 4.4; if you must support old bash,
use `${arr[@]+"${arr[@]}"}`. On bash ≥ 4.4 `"${arr[@]}"` on an empty array expands to
zero words, which is what you want.

## 2. IFS handling

- Never set `IFS` globally to "fix" splitting — fix the quoting instead. A global
  `IFS=$'\n'` changes behavior of every subsequent `read`, `$*`, and unquoted expansion.
- Scope IFS to the single command that needs it:

```bash
# GOOD — IFS scoped to read; -r stops backslash mangling
while IFS= read -r line; do
  process "$line"
done < "$input"

# GOOD — split a known-delimited string into an array, scoped
IFS=, read -r -a fields <<< "$csv_line"
```

- `read` without `-r` is almost always a bug (SC2162). `IFS=` before `read` preserves
  leading/trailing whitespace.

## 3. trap-based cleanup and mktemp

Every script that creates temp files, locks, background jobs, or partial state gets:

```bash
tmpdir=""
cleanup() {
  local status=$?
  # idempotent: safe to run twice, guards every action
  [[ -n $tmpdir && -d $tmpdir ]] && rm -rf -- "$tmpdir"
  return "$status"   # don't mask the real exit code
}
trap cleanup EXIT

tmpdir=$(mktemp -d)   # never $$-based or hardcoded /tmp names (race + symlink attack)
```

- `trap ... EXIT` covers normal exit, `set -e` exits, and (in bash) signal-initiated exits
  *if* the signal traps re-raise. Standard pattern when you need signal-specific behavior:

```bash
trap cleanup EXIT
trap 'trap - TERM; kill -TERM -- -$$' INT TERM   # forward to process group, then EXIT trap runs
```

- **`kill -- -$$` has a precondition: the script must LEAD its process group** (pgid = `$$`).
  A non-interactive shell does not start a new group, so a script run from another script
  (or any launcher that does not give it one) sits in its parent's group:
  `kill: (-PID) - No such process`, status 1, and the background children survive
  (measured 2026-09-26, bash 5.3 on macOS and Debian bookworm's bash).
  Either start it with `setsid` so it leads its group, or signal your own jobs instead —
  `on_sig() { kill -TERM $(jobs -p) 2>/dev/null; trap - "$1"; kill -"$1" $$; }; trap 'on_sig INT' INT; trap 'on_sig TERM' TERM`
  — which killed the child in the same nested run. Re-raise, never `exit 143`: a fixed exit reports
  TERM for a Ctrl-C, and a script that *exits* on SIGINT instead of dying of it lets its calling
  script carry on (measured 2026-10-26, bash 5.3.15: caller continued after `exit 143`, stopped after the re-raise). Check: `ps -o pgid= -p $$` equals `$$`.

- Cleanup must be **idempotent** (EXIT can follow INT) and must not assume variables are
  set (it can run before initialization completes — hence `tmpdir=""` first, guards inside).
- Don't put logic after `exit` relying on the trap having "finished": the trap *is* the end.
- **An ERR trap without `set -E` is silent exactly where scripts fail — inside functions.**
  bash does not inherit `trap … ERR` into functions, `$( )` or subshells unless `set -E`
  (`errtrace`) is on. Measured 2026-09-27, bash 3.2.57 and 5.3.15: with
  `set -eu; trap 'echo "failed at $LINENO" >&2' ERR` and a `false` inside a function, the
  script exits 1 and **prints nothing**; add `set -E` and it reports line and status. The
  rest varies by shell, so test on the target: in a subshell bash 5.3 fired the trap without
  `-E` and bash 3.2 did not, and with `-E` 5.3 fired it **twice** (child, then parent); 3.2's
  `$LINENO` named the enclosing `case` line, not the failing command; zsh fires in functions
  without `-E` but reports `$LINENO` as 0 there; dash rejects `trap … ERR` (`bad trap`;
  ERR is not POSIX): under `set -e` that ends the script with status 1 at the `trap` line, and
  without it the script runs on with no ERR trap at all (measured 2026-09-29, dash on macOS and
  Debian bookworm). ERR fires where `set -e` would, so
  a failure inside an `if` condition triggers neither. Use `set -eEuo pipefail` when you
  install an ERR trap, and keep the EXIT trap as the portable "it died" signal — it fired
  with status 1 in the same function case.
- `mktemp -d` for dirs, `mktemp` for files; honor `TMPDIR`. GNU vs BSD `mktemp` differ on
  templates — `mktemp -d "${TMPDIR:-/tmp}/myscript.XXXXXX"` is portable enough; plain
  `mktemp -d` works on both modern GNU and macOS.

## 3a. Sourcing a script to test one function relocates the script

"Run one function from a large script" is how shell gets tested at all, and both obvious
moves fail — the second one **silently**:

```bash
# attempt 1 — strip the entry point and eval the rest
eval "$(sed '$d' scripts/ci-local.sh)"
#   -> BASH_SOURCE[0]: unbound variable
#   the script derives REPO_ROOT from BASH_SOURCE, which eval never sets

# attempt 2 — strip it into a temp file and source THAT
sed '$d' scripts/ci-local.sh > /tmp/lib.sh && source /tmp/lib.sh
#   -> no error at all. REPO_ROOT is now /tmp, because BASH_SOURCE points at the COPY,
#      and the script's own `cd -- "$REPO_ROOT"` has moved you out of the repository
```

Attempt 2 is the dangerous one: it succeeds. Every `git` call in every function under test
then fails, and the harness emits a **correct, well-written diagnostic about healthy code** —
field-measured as `the compiled-in scan found 0 path(s); it has stopped working`, from a scan
that was fine. That is [`sota-code-security` rules/15](../../sota-code-security/rules/15-instruments-and-guards.md) §2.1's sixth failure mode: the harness is
newer than the subject, so it owns the prior.

**The better fix is in the script, not the test.** Guard the entry point so the file can be
sourced as a library:

```bash
[[ ${BASH_SOURCE[0]} == "$0" ]] && main "$@"
```

Failing that, source the copy and `cd` back before calling anything:

```bash
bash -c 'source "$SCRATCH/lib.sh"; cd "$REAL_REPO_ROOT"; the_function_under_test'
```

Any script that resolves its own root from `BASH_SOURCE`/`$0` — which is the correct way to
do it — carries this hazard for anyone who sources it.

## 3b. In-place edit on a symlink — and why `sed -i` is the trap, not the fix

`sed -i` and `perl -pi` are treated as interchangeable spellings of "edit this file in
place". They are not — and the difference is **per implementation, not per tool**, which is
the part that bites: the safe behaviour exists only on the platform you develop on.

Measured 2026-09-13, editing a symlink that points at a regular file:

| implementation | `-i` on a symlink | exit | the link afterwards |
|---|---|---|---|
| **BSD sed** (macOS `/usr/bin/sed`) | refuses: `in-place editing only works for regular files` | **1** | intact |
| **GNU sed 4.9** (Debian) | **silently replaces the link with a regular file** | **0** | gone |
| **BusyBox sed 1.37.0** (Alpine) | **silently replaces the link with a regular file** | **0** | gone |
| **perl -pi** (5.34.1) | **silently replaces the link with a regular file** | **0** | gone |
| GNU sed `-i --follow-symlinks` | edits the **target**, link preserved | 0 | intact |

In every silent case the **target is never modified**, so the two paths diverge without a
word: the former target still holds the old content, and what was a view of it is now an
independent copy.

**The dangerous shape is the platform split, and it runs the wrong way.** A developer on
macOS types `sed -i`, sees it refuse on a symlink, and concludes the idiom is safe. The same
script in CI — Debian, Alpine, any Linux image — destroys the link silently and exits 0. The
machine where you *test* the safety is the only machine that has it.

- **Do not rely on `sed -i` refusing.** That is BSD behaviour, not `sed` behaviour. The only
  portable assumption is that an in-place edit **replaces** a symlink.
- **Enumerate regular files when you sweep**, rather than paths:
  `git ls-files -s '*.md' | awk '$1=="100644"{print $4}'` — mode `120000` is a symlink.
  `find . -type f` excludes them for the same reason; `find . -type l` finds them.
- **`--follow-symlinks` is GNU-only**, so a script that needs it is a script that has just
  become non-portable — say so in a comment rather than discovering it on a BSD runner.
- **Pick a delimiter that is in neither the pattern nor the replacement** (`s{…}{…}` in perl, `s#…#…#`).
  An escaped delimiter does not save you: `\|` under `s|…|…|` is alternation in perl and in `sed -E`
  (BSD and GNU, reproduced 2026-12-22), so the edit lands on another line at exit 0. Afterwards,
  read `git diff` and check that only the lines you meant have changed.
- **`git status` shows this as `T` (typechange), not `M`** — one character apart in a list
  you are skimming, and the only signal you get.

Why it is worth a rule rather than a footnote: **a repository's symlinks are usually load
bearing, and a sweep is exactly what destroys them.** Field-reported the same day:
`git ls-files '*.md' | xargs perl -pi -e …`, run to hand-test a probe, converted a repo's
tracked `CLAUDE.md` and `GEMINI.md` into regular files, and `git add -A` staged the type
change before anyone noticed.

## 3c. A hard link does not survive the way tools actually update files

§3b is an in-place edit destroying a **symlink**. This is the mirror: reaching for a **hard**
link to avoid that, and getting a failure mode that is strictly worse because nothing breaks.

Measured 2026-09-13:

```console
$ ln real.txt hard.txt      # same inode: 51720584 51720584, contents agree
$ printf 'v2\n' > .tmp && mv -f .tmp real.txt      # how an atomic writer updates
$ cat real.txt; cat hard.txt
v2
v1                          # inodes now 51720587 vs 51720584
$ ln somedir somedir2
ln: somedir: Is a directory
```

**Nothing errors and no link is broken** — `hard.txt` is simply a stale file that looks
correct. Compare a symlink, whose failure mode is loud and obvious.

- **Almost nothing edits a file in place.** git never does; nor does any "atomic write"
  (`mktemp` + `mv`), which is most config-writing tools, most editors, and most formatters.
  Each one writes a new inode and renames over the old name, and every hard link to the old
  inode silently keeps the old content.
- **You cannot hard-link a directory at all**, so any design that links *directories* into
  place is out before you start — a symlink to a directory also picks up new files inside it
  for free, which a per-file link can never do.
- **Prefer the symlink and accept its loud failure.** "Broken link" is an error message;
  "stale content that looks correct" is a bug report six weeks later.

## 3d. Rewriting a script that is still running changes what it runs

§3b and §3c are what an edit does to *other names* for a file. This is what it does to a
**process** that is executing the file. bash reads a script as it runs rather than loading
it all up front, so how the new content is written decides what the running process
executes next:

- **Truncate and write the same file** (`>`, `cat >`, an editor's save-in-place, Python's
  `write_text`): the running process keeps its byte offset into the **new** content, and
  executes whatever now sits there.
- **Write a new file and rename it over the old one** (`mv`, `sed -i`, `perl -pi`; all three
  measured on macOS to give the file a new inode): the running process keeps the old inode
  and finishes the **original** script.

Measured on macOS bash with the falsifier stated first ("if the running script prints only
its original lines, this is wrong"). A 4-line script echoed line 1 and slept, then was
rewritten mid-run. After truncate-and-write it printed `EDITED line 3`; after write-and-rename
it printed the original line 3. Field case in this library: a 27-minute run died with
`$1: unbound variable` and a syntax error at a line that was valid in both versions, after the
script was rewritten beneath it. **Never rewrite a script while it runs**: write a new file and
rename it over the old one, or wait for the run to end. Measured on Linux (2026-10-27) in bash 5.2, dash 0.5.12, zsh 5.9, mksh 59c, BusyBox 1.37 and
ksh93u+m 1.0.10: write-and-rename left every one on its original lines. Truncate-and-write made
bash run the edit, and made the other five, which had read ahead, carry on from their old byte
offset in the new file and run a fragment (`ITED4: not found`, exit 127).

## 3e. A heredoc inside a heredoc closes the outer one, and the rest runs as shell

A heredoc ends at the **first** line equal to its delimiter; there is no nesting. A payload that
contains the same delimiter closes the outer heredoc early, and **every line after it is read as
shell**: a script that writes a script, an edit script whose replacement text carries an example
heredoc, a Python program fed on stdin that patches a shell file. Measured 2026-10-25 on bash 5.3,
bash 3.2 and zsh 5.9 alike:

```bash
# collide.sh — the payload contains a line that is exactly PY (a nested <<'PY' … PY has one)
python3 - <<'PY'
print('outer start')
inner = '''
PY
touch LEAKED_AS_SHELL      # runs as a shell command, in both shells
print('outer end')
PY
```

`bash collide.sh` printed Python's `SyntaxError` (the program was cut at the inner `PY`), then
**created `LEAKED_AS_SHELL`**, then failed on `print(...)`. The failure is loud only by accident: in
the field the leaked lines were shell commands meant to be written into a file, and only an
unrelated unmatched quote further down stopped zsh before it ran them.

- **Give every nesting level its own delimiter**: `<<'EDIT'` around a payload that contains
  `<<'PY'`. A quoted delimiter (`'PY'`) stops expansion; it does not make the heredoc nest.
- **Or do not nest**: write the payload to a file with an editor or a single-level heredoc, and pass
  the path. For an agent, the file-writing tool is the safe default for any program that itself
  contains a heredoc.

## 4. Test constructs, printf, declarations

- `[[ ]]` over `[ ]` in bash: no word splitting of unquoted vars, `&&`/`||` inside,
  `=~` regex, `<`/`>` string comparison without escaping. Use `[ ]` only in POSIX `sh`.
- Arithmetic: `(( count > 3 ))`, not `[ $count -gt 3 ]`. But beware `(( x ))` returns
  nonzero when x=0 — under `set -e`, `(( count++ ))` with count=0 kills the script;
  write `(( ++count ))` or `count=$((count + 1))`.
- `printf` over `echo` for any variable data: `echo` behavior with `-n`, `-e`, and
  backslashes is implementation-defined (dash interprets escapes by default; a variable
  that *is* `-n` vanishes). `printf '%s\n' "$var"` is exact (SC2028 hints at this).
- **A function that redirects its own stdin (`<file`, `sudo -S <pw`) replaces whatever is piped into
  it.** The data is dropped and the command exits 0 (reproduced 2026-12-22 in bash and zsh: 0 bytes
  written, 8 without the redirect). Pass the data through a file or a second descriptor.
- `local` for every function variable (SC2034 finds unused leaks); remember the SC2155
  split-declaration rule from [`rules/01`](01-safety-baseline.md) §2.
- `readonly` (or `declare -r`) for constants and config resolved at startup — catches
  accidental reassignment at the point of the bug:

```bash
readonly SCRIPT_NAME=${0##*/}
readonly DEFAULT_REGION=${REGION:-eu-central-1}
```

## 4a. jq inside a script: two traps that exit 0

- **A code point in a jq regex is `\x{HHHH}`, never `\uHHHH`.** jq's regex engine (Oniguruma)
  does not read `\u0000` in a pattern as a code point: `gsub("[\\u0000-\\u001f]"; "")`
  turned `x`, ESC, `[31my` into `x`, ESC, `y`, keeping the ESC and deleting the harmless text,
  and `"[\\u0080-\\u009f]"` rewrote the plain text `Opus 5.5` as `???? ?.?` (jq 1.7.1 and
  1.8.2, measured 2026-11-10). `"[\\x{0000}-\\x{001f}]"` matches the intended range. A
  `\uHHHH` in a jq *string literal* is fine; only the pattern misreads it.
- **`x?` on a wrong type yields no value, and no value ends the program at exit 0.**
  `jq -n '{a:"s"} | (.a.b?) as $x | "LINE"'` prints nothing; inside an array the slot vanishes
  and every later field shifts left (`[(.cw.size? | tostring), .product]` gave
  `["antigravity"]` for `{"cw":"x","product":"antigravity"}`). Give every optional access that
  feeds `as $v` or an array slot a fallback: `(.a.b? // null)`. Both measured on jq 1.7.1 and
  1.8.2, field-reported 2026-11-10: a status line printed a blank line on a wrongly typed payload.

## 5. Globbing pitfalls and never parsing ls

- A glob that matches nothing stays **literal**: `rm ./*.tmp` with no matches tries to
  remove the file `./*.tmp`. Choose explicitly:
  - `shopt -s nullglob` — no match → zero words (right for loops over files; beware: makes
    `ls *.tmp` become bare `ls`).
  - `shopt -s failglob` — no match → error (right for "these files must exist" scripts).
- `for f in ./*` not `for f in *` — a file named `-rf` becomes an option otherwise; same
  reason as `--` separators.
- Dotfiles are excluded from `*` unless `shopt -s dotglob`.
- **Never parse `ls`** (SC2012/SC2045): output is for humans, mangles non-ASCII/newline
  names, and splits on whitespace.

```bash
# BAD
for f in $(ls /data); do ...
count=$(ls | wc -l)

# GOOD
for f in /data/*; do
  [[ -e $f ]] || continue   # or rely on nullglob
  ...
done
count=$(find /data -mindepth 1 -maxdepth 1 -printf '.' | wc -c)   # GNU; or a glob-into-array
files=(/data/*); count=${#files[@]}                               # with nullglob
```

**Quote a glob passed as a flag value** (`--include`, `--exclude`, `-name`) in any command pasted
into an interactive shell — unquoted, zsh's `NOMATCH` aborts the command, and its stdout and exit
status are indistinguishable from a genuine no-match ([`rules/06`](06-ad-hoc-commands.md) §1; only
stderr carries the error). Positive-control every sweep read as an *absence* against a pattern
known to be present.

## 5a. zsh habits that break silently in bash, and in `sh`

A one-liner learned or tested in zsh, which is macOS's interactive shell and a common agent
shell, can change meaning in bash, which is the login and agent shell on most Linux hosts, and
in `sh`, which is dash on Debian and Ubuntu and BusyBox ash on Alpine.
[`rules/06`](06-ad-hoc-commands.md) §1 covers the other direction. Every row here except the
last two fails **silently**, at exit 0 with a plausible result. Measured 2026-10-21 on bash 5.3.15
(macOS), 5.2.37 (Debian), 3.2.57 (macOS `/bin/bash`), zsh 5.9, dash 0.5.12 and BusyBox ash; the
`case` row 2026-12-02 on bash 3.2.57 (macOS `/bin/bash` and `/bin/sh`), 4.4.23, 5.2.37, 5.3.20,
zsh 5.9, Debian's dash and BusyBox 1.36. macOS's `/bin/bash` was still 3.2.57 on macOS 26.7.3 and on
a fresh macOS 27.2.1 (2026-12-02), where it is the only bash:

| construct | zsh | bash | dash / BusyBox | write instead |
|---|---|---|---|---|
| `**/*.md`, `grep … src/**/*.ts` | recursive | **one directory level**: `globstar` is off by default, and bash 3.2 has no `globstar` at all | one level | `find src -name '*.ts'`, `git ls-files '*.ts'`, or `grep -r --include='*.ts' … src/`. This library shipped the bare form in a checklist, which found 1 of 3 files under bash |
| `n=0; cmd \| while read -r l; do n=$((n+1)); done; echo "$n"` | **2**: the last stage runs in the current shell | **0**: the loop ran in a subshell | 0 | feed the loop: `done < <(cmd)` (bash, BusyBox) or a heredoc (everywhere, dash included); `shopt -s lastpipe` works only in a bash ≥ 4.2 script ([`rules/02`](02-robustness-correctness.md) §4, SC2031) |
| `a=(x y z); echo "${a[1]}"` | `x`: 1-based | `y`: 0-based | a syntax error | `${a[0]}` in bash. `${pipestatus[1]}` against `${PIPESTATUS[0]}` is the same split |
| `echo 'a\tb'` | prints a tab | prints `\t` | dash: a tab; BusyBox: `\t` | `printf '%s\n' "$data"` for data, `printf 'a\tb\n'` for escapes (§4) |
| `j=0; (( j++ ))` under `set -e` | **ends the script, rc 1, no message** | bash 5.2 and 5.3: **the same**; bash 3.2: carries on | `j++: not found` (127) | `(( ++j ))` or `j=$((j + 1))`. Test on the bash you deploy to: macOS `/bin/bash` hides this |
| `m=08; echo "$((m + 1))"`: any zero-padded month, day, hour or minute | 9 | **`08: value too great for base`**, so a `date +%m` script fails in August and September only | dash: an error | `$(( ${m#0} + 1 ))` everywhere; `$(( 10#$m + 1 ))` in bash, zsh and BusyBox, but dash rejects it |
| `"$(case "$v" in a) echo A ;; esac)"`: a `case` inside a command substitution | works | bash 4.4, 5.2, 5.3: works. **bash 3.2**, macOS's `/bin/bash` and `/bin/sh`: the first pattern's `)` closes the substitution, so stderr gets a `syntax error` and the value is the leftover code. As a command's argument the script **carries on at rc 0**; in an assignment under `set -e` it ends. **`bash -n` passes it**: 3.2 parses a substitution only when it runs it | works | set a variable with a plain `case` statement first, or open every pattern with `(`, `in (a) … ;; esac`, which all seven shells above accept. This library's `install.sh` shipped the bare form and printed raw code on every stock Mac |

**The tell is a result that differs between shells, so a one-liner that passed in one shell is
not tested for another.** Run it in the shell that will run it: `bash -c '…'` on a zsh machine
reproduces a Linux agent, and `docker run --rm debian sh -c '…'` reproduces dash. A script whose
users run `#!/usr/bin/env bash` on a stock Mac gets bash 3.2 whatever their login shell is, and a
`bash -n` in a newer bash says nothing about it: **run** the script under `/bin/bash`.

## Audit checklist

- [ ] **jq regexes and optional accesses** (§4a): a `\uHHHH` inside a `test`/`match`/`sub`/`gsub`
      pattern is a finding (write `\x{HHHH}`); an `x?` feeding `as $v` or an array slot with no
      `// fallback` is a finding wherever the input can carry a wrong type.

- [ ] **A heredoc whose payload contains its own delimiter?** (§3e) The nested shape — a second
      opener of the same delimiter before the first one closed — is mechanical:
      ``awk -v q="'" 'BEGIN{re="<<-?[" q "\"]?[A-Za-z_]+"} {for(k in open) if(open[k] && $0==k){open[k]=0; next}} match($0,re){d=substr($0,RSTART,RLENGTH); sub(/^<<-?/,"",d); sub(/^[^A-Za-z_]/,"",d); if(open[d]) print FILENAME":"NR": second <<"d" opened before the first one closed"; open[d]=1}' <file>``
      prints each one (tested on BSD awk: a nested `<<'PY'` flagged; distinct delimiters, a reused
      `EOF` and a quoted `<<-"END"` not). A payload line that merely equals the delimiter is not
      mechanical: its tell at run time is the payload's own lines failing as shell commands. HIGH in a
      script that edits files, since the leaked lines run.
- [ ] **Is any long-running script rewritten while it may be executing?** (§3d) A deploy that
      writes over `run.sh` with `cat >` while a cron job is mid-run, or an agent editing a
      harness it just started, makes the running process execute a splice of old and new.
      Write elsewhere and `mv` it into place.
- [ ] **Any hard link used to keep two paths in sync?** (§3c) It survives nothing that
      writes-and-renames — git, `mktemp`+`mv`, most editors and formatters — and the stale
      copy is a valid file with no broken link and no error. Directories cannot be hard-linked
      at all. Prefer a symlink: its failure is loud.
- [ ] **Any in-place sweep (`perl -pi`, `sed -i`) over a path list that could contain a
      symlink?** (§3b) Measured: **GNU sed, BusyBox sed and `perl -pi` all replace the link
      with a regular file at exit 0**, target untouched, the two copies then diverging. Only
      **BSD** sed refuses — so a macOS developer sees the safe behaviour and CI does not.
      Never rely on the refusal; enumerate regular files instead
      (`git ls-files -s | awk '$1=="100644"{print $4}'`, or `find -type f`), and remember
      `git status` reports this as `T`, not `M`. Does any substitution escape its own delimiter
      (`s|a\|b|…|`)? Change the delimiter, and read the diff.

- [ ] **Scripts that resolve their own root guard their entry point** (§3a) —
      `[[ ${BASH_SOURCE[0]} == "$0" ]] && main "$@"` — so a caller can source them to test one
      function without the script `cd`-ing itself somewhere else and failing every `git` call

- [ ] SC2046 (unquoted `$(...)`), SC2068 (unquoted `$@`/array), SC2048 (`$*`); SC2089/SC2090/SC2086, options built in a string
      and expanded unquoted instead of an array (§1); a bare `"${arr[@]}"` under `set -u` where bash < 4.4 must be supported.
- [ ] SC2012/SC2045 (§5) — `grep -rn 'in \$(ls\|ls .*| *wc\|ls .*| *grep' --include='*.sh'`
- [ ] SC2162 (§2) — `grep -rn 'read [^-]' --include='*.sh'` (missing `-r`); `IFS` set globally rather than scoped to one command:
      `grep -rnE '^[[:space:]]*(export[[:space:]]+)?IFS=[^[:space:]]*[[:space:]]*(;|#|$)' --include='*.sh' .` (4/4 bad, 0/5 good, BSD grep and ugrep;
      it misses a value holding a literal space).
- [ ] Temp files (§3): `grep -rn '/tmp/[a-zA-Z]\|\$\$' --include='*.sh'` — predictable names,
      `$$`-suffixed paths → HIGH (race), must be `mktemp`.
- [ ] Cleanup (§3): every `mktemp` has a reachable `trap ... EXIT`; cleanup function is
      idempotent and preserves `$?`.
- [ ] ERR trap without errtrace (§3): `grep --null -rlE "trap .*ERR" --include='*.sh' . | xargs -0 grep -LE
      'set -[a-zA-Z]*E|set -o errtrace'` lists files whose ERR trap misses function failures
      (bash; in a `#!/bin/sh` script the ERR trap itself is the defect).
- [ ] `grep -rn 'echo .*\$' --include='*.sh'` — variable data through `echo` (SC2028 area);
      MEDIUM unless value is constrained (§4). Post-increment under `set -e`, which ends the script when the value was 0:
      `grep -rnE '(^|[^$])\(\([[:space:]]*[A-Za-z_][A-Za-z0-9_]*(\+\+|--)[[:space:]]*\)\)' --include='*.sh' .` (3/3 bad, 0/5 good, BSD grep and
      ugrep); function variables not declared `local`.
- [ ] Glob loops without nullglob/failglob or `[[ -e $f ]]` guard (§5); `for f in *` without the `./` prefix, so a file named `-rf` becomes an option.
- [ ] A pasteable command with an unquoted glob as a flag value (`--include=*.sh`, `-name *.py`), or an absence never positive-controlled (§5) — zsh `NOMATCH` aborts it and it reads as no-match.
- [ ] **A bare `**` in a bash script or a pasteable command** (§5a): `grep -nE "(^|[[:space:]=])[^[:space:]'\"]*[*][*](/|\$|[[:space:]])" <file>` — bash matches one level unless `shopt -s globstar` (bash ≥ 4.0) is set; use `find`, `git ls-files` or `grep -r --include`.
- [ ] **Zero-padded numbers in arithmetic** (§5a): `grep --null -lE 'date \+%[mdHMSj]' <file> | xargs -0 -r grep -LE '10#|#0[}]'` names a script that reads a zero-padded field and never strips (`${v#0}`) or bases (`10#$v`) one — file-level, so where it does, still check each value reaching `$(( ))`; it fails only on `08` and `09`.
- [ ] **A `case` inside `$( )` in a script macOS's bash 3.2 may run** (§5a): `grep -nE '\$\(case[^)]*[[:space:]]in[[:space:]]+[^([:space:]]' <file>` names one whose first pattern has no leading `(` on the same line; a pattern on the next line is not caught, so also read every `$(case`. HIGH in an installer or anything a stock Mac runs: 3.2 prints a syntax error and the leftover code, and `bash -n` passes it.
