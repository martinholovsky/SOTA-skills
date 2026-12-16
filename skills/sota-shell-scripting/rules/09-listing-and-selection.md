# 09 — Listing and selection: the tool answered a different question

Scope: the commands that *enumerate* rather than search — a lister, a selector, a
"which one is latest". [`rules/06`](06-ad-hoc-commands.md) §2 is a searcher that traverses less than you think;
these are tools that return less than you think, or all of a population one step to the
left of the one you asked about. Both exit `0` with an empty stderr, which is why they
reach a report as measurements. Split out of [`rules/06`](06-ad-hoc-commands.md) (· v1.43.1) when that file
reached its 500-line cap, **keeping their section numbers** so existing citations resolve
— the same move [`rules/08`](08-ad-hoc-side-effects.md) made before it.

## 5. The listing tool answered your question about *one page*

[`rules/06`](06-ad-hoc-commands.md) §2 is a searcher that traverses less than you think. This is a lister that returns
less than you think — and it is worse, because the shortfall is **policy, not a bug**: the tool
did exactly what it was asked, exited `0`, and wrote nothing to stderr.

Measured 2026-09-10 against a repository with 330 merged pull requests:

```text
gh pr list --state merged --json number | wc -l        →   30    ← no flag: a DEFAULT cap
gh pr list --state merged --limit 20 ...               →   20    ← the cap you typed
gh pr list --state merged --limit 1000 ...             →  330    ← the population
exit status 0, stderr empty, in all three
```

The no-flag answer is off by an order of magnitude. Nothing in the output distinguishes
"there are 30" from "here are the first 30 of 330", and `wc -l` turns either into a number
that looks like a measurement. The same default sits under `gh issue list` (also 30),
`gh run list` (**20** — the default differs per subcommand; `--help` prints it, checked
2026-09-26 against the gh source), and every REST `GET` that pages at 30 or 100 — **a client library that iterates pages for you is the exception,
not the rule, and `curl` never does.**

Two distinct ways to get this wrong, and the second is the one that repeats:

- **The cap you never set.** You reach for a lister to *look* at recent items, the default
  page is the right size for looking, and later the same command gets used to *count*.
- **The cap you set yourself, for a different question.** `--limit 20` was correct when the
  question was "show me the recent ones". It silently became the answer when the question
  changed to "how many are there" — the flag is still in the scrollback, and the number it
  produced looks like a finding. Read the flags in your own command before quoting its
  output as a total. **The same cap produces an absence**: "only in X" or "nowhere else" read
  from `head -N` is a page. Searching an agent's transcripts, the first hits for a word you just
  wrote are your own (field-reported 2026-12-11: `head -2` per word, both hits the session's own
  output, recorded as "occurs only in this text" and merged; a re-run without the cap found more).

**A count and a sample need different commands.** When the number is the deliverable, ask
the API for the number rather than for the rows, or make the tool prove it reached the end:

```bash
# GOOD — the server counts; no page size can shorten a total
gh api -X GET search/issues --raw-field q='repo:OWNER/REPO is:pr is:merged' -q .total_count

# GOOD — page until short, and say so; --paginate exists precisely for this.
# NOTE the predicate: `state=closed` is merged AND closed-unmerged. Filter, don't assume.
gh api --paginate '/repos/OWNER/REPO/pulls?state=closed&per_page=100' \
  -q '.[] | select(.merged_at != null) | .number' | wc -l

# CONTROL — a cap you can see: if the count equals the limit exactly, assume truncation
n=$(gh pr list --state merged --limit 100 --json number -q '.[].number' | wc -l)
[ "$n" -eq 100 ] && echo "AT THE CAP — this is a page, not a total" >&2
```

**No output is not an empty list.** `json.loads(t) if t else []`, `${out:-[]}` and `jq '. // []'`
turn a command that printed **nothing** into a count of **zero**. A retired endpoint that writes its
error to stderr, with stderr discarded, reads as "0 instances". Refuse empty input (`if not t:
sys.exit("empty response")`), keep stderr, and read the API's own total (`total_count`,
`total_instances`) rather than the length of what a CLI printed (field-reported 2026-12-10: a cloud
CLI's deprecated listing printed a 410 to stderr, and a closure pass reported 0 live VMs from the
empty stdout; the 410 had already appeared once that session).

**Then check the two methods against each other — and read the disagreement.** Writing
this section, the server count said **330** and the paginated read said **339**. The
pagination was right; the *predicate* was wrong — `state=closed` includes the 9 PRs that
were closed without merging, so the fixed command had quietly started answering a different
question than the one it replaced. A second method exists to have a **different failure
mode** ([`sota-code-security` rules/11](../../sota-code-security/rules/11-dead-path-diagnostics.md) §7), and the whole return on that is the moment the
two numbers differ. Had they agreed, nothing would have been learned; had I run only the
fixed one, `339` would have shipped as the merged total. Reconcile the gap to a named cause
(`330 + 9 unmerged = 339`) before reporting either number — an unexplained delta between two
methods is a finding, not a rounding difference.

That last line generalises past `gh`: **a result whose size equals a round number you or the
tool chose is a page until proven otherwise.** 30, 50, 100, 1000. It costs one comparison
and it is the only signal the tool gives you, because it does not give one.

The reporting rule follows [`rules/06`](06-ad-hoc-commands.md) §2's: **say which bound produced the number.** "330 merged PRs
(`--limit 1000`, no truncation — the run returned fewer rows than the cap)" is a
measurement. "330 PRs" is a claim whose evidence has been thrown away, and "30" was too.

## 5a. The selector picked a different member than the question named

§5 returned **less** of the right population. This returns **all** of a neighbouring one —
harder to see: nothing truncated, nothing silent, no rule broken. The selector was reasonable
and answered a question one step to the left of the one asked. Three in one session, a
fourth field-reported 2026-09-26, a fifth 2026-10-22, a sixth and seventh from another
report the same day, an eighth from the session that took those in, a ninth on 2026-11-01, a
tenth on 2026-11-07, an eleventh and twelfth from two reports of 2026-11-24, a thirteenth
from a report of 2026-11-29, and a fourteenth from a report of 2026-12-10:

| the question | the selector typed | what it actually returns |
|---|---|---|
| "the kernel this release ships" | `sort -V \| tail -1` over the repo | the newest available — here a **backports** kernel, 6.12 for a 6.1 release |
| "how much disk will this free" | `du -sh target` / the tool's own summary | apparent size / logical bytes deleted — **not** blocks returned to the filesystem. And `-h` suffixes are binary (1,000,000 bytes prints `980K`), so `999M` + `163M` is 1,162 MiB, not "1.16 GB": sum `du -k` and convert once (field-reported 2026-11-24, in a CHANGELOG). And per-folder readings can sum to MORE than one `du` of their parent: a single run counts each hard link once, and `git clone --local` hard-links objects (measured 2026-11-25: three clones summed to 17,932 KiB, their parent read 12,052). Reconcile the two before deleting on either (field-reported 2026-11-25) |
| "every copy of this sentence" | `git grep -F '<a multi-word phrase>'` | only the copies that no line wrap splits: Markdown wrapped at ~100 columns hides the rest, at exit 1 like a true absence. Search the rarest single word and read the hits (field-reported 2026-11-24) |
| "does any file do B to A" | `grep -l -E 'A.*B\|B.*A'` | files where A and B share one **line**. A clone function names its directory in one statement and calls `git clone` lines later: the line query reads 0, the file query `grep -rl --null -F A . \| xargs -0 grep -l -E B` reads 1 (reproduced 2026-11-24 with ugrep and macOS `/usr/bin/grep`). Run the file-level form beside a conjunctive pattern before reporting an absence (field-reported the same day: the false absence decided what data to keep) |
| "how much is reclaimable" | `podman system df` | images not backing a *running* container, with shared layers double-counted down the ancestry chain |
| "what is this Deployment's pod logging" | `kubectl logs deploy/X` | **one** pod matching X's *label selector* — ownership is never checked, so it can be another workload's pod whose labels overlap |
| "the VM I just started" | `ssh -p 2222 127.0.0.1` through a NAT forward | **whichever process bound the port first**, possibly another VM, whose host key `accept-new` then pins as this one's |
| "which disk or volume holds X" | `du`/`ls` on X's conventional path | the **path**, not the device: any symlink along it moves the answer. Check `cd X && pwd -P`, or `df X/` (field-reported 2026-10-22: a VM disk "on the internal drive" sat on an external volume via a linked parent directory) |
| "has *this* job already run" | an existence check by prefix glob, `compgen -G "r_${name}_*"` | **any** name that extends it: `r_short_*` also matches `r_short_regression_*`, so a 236-case job logged `HAVE` and never ran (field-reported 2026-10-22; reproduced in bash 5.3). Anchor the next character (`r_${name}_[0-9]*`) or test the exact path |
| "is this branch still on the remote, and in sync" | `git branch -vv`, `%(upstream:track)` | your **local remote-tracking ref**, which a branch deleted on the remote leaves behind until `git fetch --prune`: an empty track reads as "in sync" for a branch that no longer exists. Ask the remote, `git ls-remote --heads origin <b>` (reproduced on git 2.55.0: `track=[]` with 0 remote refs, `[gone]` only after a prune; field-reported 2026-10-22: 8 of 10 "in sync" branches were gone). And a squash-merged branch's tip is never an ancestor of `main`, so `merge-base --is-ancestor` says "not merged" for every one: use the PR's state. A branch stacked on it has the same blind spot: `git merge-tree origin/main <child>` takes the old fork point as the base and reports the squashed commits as conflicts; pass `--merge-base=<old parent tip>` (reproduced 2026-11-01, git 2.55.0: rc 1 plain, rc 0 with it; [`sota-docs-workflow` rules/03](../../sota-docs-workflow/rules/03-code-review-pr-workflow.md) §5) |
| "the commits since that day" | `git log --since=2026-10-24` | the commits since **that date at the current clock time**: git attaches the time of day you run it to a bare date, so the morning silently drops out, exit 0. Reproduced 2026-11-01, git 2.55.0, run at 22:23 over four commits made that day: 0 with the bare date, 4 with `'2026-10-24 00:00'` or `2026-10-24T00:00:00` (field-reported the same day: 2 of 19, read as "no work since the handoff"). Write the time, or select by commit: `<last-known-sha>..HEAD` |
| "the distinct commits" (any distinct lines) | `sort -u -k2,3` | one line per distinct **key**: with `-k`, `-u` judges uniqueness on the key fields only, so two different lines whose keys match collapse into one, exit 0. Reproduced 2026-11-07 on BSD sort 2.3-Apple and GNU coreutils 9.7: 4 lines, 3 distinct, came out as 2 (field-reported the same day: two commits made in the same minute, 16 rows listed as 14). To dedupe whole lines in key order, sort with `sort -k2,3` and pipe the result into `uniq`. That works only because sort breaks a key tie on the whole line, which puts identical lines next to each other; add `-s` and a duplicate that was not adjacent in the input survives |
| "which value does this code pass" | `grep` for the candidate names over its source | the **declarations**: an enum or `#define` listing every candidate, and the struct of each. The call that picks one need not contain your needle at all. Read the call site in full before naming the value (field-reported 2026-11-29: a grep for the candidates' names returned both classes' enum lines and structs, the wrong class went into a plan and a commit 53 s later, and the call passed the other) |
| "how slow is the system" | a max, mean or count over a log you also sent probes through | the system's traffic **plus your own**: a cold-start probe of yours can be the max. Tag your probes at the source (a header, a parameter) or exclude them by id before aggregating, and read one full record first (field-reported 2026-12-10: a reported 6.7 s max was the author's own first probe; the system's max was 2.9 s) |

`sort -V | tail -1` is the obvious way to get "the latest" and it is simply not "the
default". Each of the three is the correct answer to a question nobody asked.

- **Name the population member before writing the selector.** *Newest, largest, first,
  default, reclaimable, installed* are six members and at most one is your question.
- **The tell is a value that cannot belong to the thing you asked about.** The Debian probe
  returned a `CONFIG_LSM` string containing `ipe` — IPE merged in **Linux 6.12** (verified:
  `security/ipe/ipe.c` present at tag `v6.12`, absent at `v6.11`), so it cannot appear in a
  6.1 config. The row was refuted by its own output before it was written. Read one full
  record from any selection before building an argument on the aggregate.
- **When the tool tells you it chose, check what it chose.** `kubectl logs deploy/X` prints
  `Found 4 pods, using pod/…` and then answers about that pod: the lister filters on
  `LabelSelector` alone and takes the first after an active-pods sort (verified in
  `pkg/polymorphichelpers` at kubectl `master` 269cea9, 2026-09-26). The field case read a
  DaemonSet's log for fifteen minutes and concluded the controller was silent. Check the
  named pod's `ownerReferences`, then name the pod — or, from kubectl 1.31, `--all-pods`,
  which prefixes each line with its source.
- **Three numbers that disagree are three questions, not a discrepancy to average.** None of
  `du`, the tool's report and `df` is wrong; ask which the decision needs. General form:
  [`sota-observability` rules/05](../../sota-observability/rules/05-operational-readiness.md) §7a.
- **A forwarded port selects whoever bound it first.** `127.0.0.1:2222` names a port, not a
  machine. VirtualBox starts a VM whose forward failed to bind and reports success: reproduced
  2026-10-22 on VirtualBox 7.2.22 with two throwaway VMs forwarding one port. The second
  `startvm` exited 0 and the VM ran, while the failure (`VERR_NAT_REDIR_SETUP`) appeared only
  in its `VBox.log`, and the port stayed with the first. In the field case `accept-new` pinned
  the other VM's host key, and only a key-auth failure stopped test binaries going to the
  wrong machine. Before trusting a forward (pinning its key, sending a credential, copying an
  artifact), check that `lsof -nP -iTCP:<port> -sTCP:LISTEN` names the process you started, and
  that the far end identifies as the machine you meant (OS, hostname, SSH banner). Pick an
  unused high port rather than a conventional alternative such as 2222 or 8022, which another
  VM may already hold. The remote-host side of trust on first use is
  [`sota-code-security` rules/04](../../sota-code-security/rules/04-cryptography.md).
- **A health probe on a port answers for whoever holds it, so a server that failed to bind
  passes it.** Field-reported 2026-11-22: a second gateway was launched on a port the host's own
  nginx already held. The server failed to bind and exited during warm-up. `/readyz` returned 200
  through nginx from the session's *other* gateway, a read-back of the launched PID passed while it
  was still alive, and a "positive control" (a request expected to be refused) passed too, because
  the other gateway refused it as well. `ss -lptn` then named nginx on the port and the launched PID
  gone. After warm-up, check that the port's owner (`ss -lptn 'sport = :PORT'`,
  `lsof -nP -iTCP:<port> -sTCP:LISTEN`) is your PID. Make the positive control one whose outcome
  only your server can produce, such as a log line only it writes or a config value only it carries
  ([`sota-code-security` rules/11](../../sota-code-security/rules/11-dead-path-diagnostics.md) §5).

## 5b. A filter that drops the file you named

A recursive grep given `--include='*.rb'` and the file `config.ru` never reads `config.ru`. `--include` filters
**every** file grep would read, including the ones named on the command line, so a named file
that does not match the glob is skipped: exit `1`, empty output, the same bytes as "not
found". Measured 2026-09-25 on BSD grep (macOS), ugrep, and GNU grep 3.11: all three skip it.
ripgrep does not: `rg -g '*.rb' PAT config.ru` still searches `config.ru`, because rg always
reads paths you name. So a probe that works under `rg` can break when it is rewritten for grep.

It hides in audit probes because the pair reads as belt and braces: a sweep filter plus the
one file you care about. Three shipped probes in this library had the shape. A Sinatra CSRF
check reported HIGH on every app, because it could never see the line it was looking for. A
session-cookie check always came back clean. A .NET secrets check never opened
`appsettings.json`.

```sh
grep -rn 'Rack::Protection' --include='*.rb' config.ru              # BAD  — config.ru skipped
grep -rn 'Rack::Protection' config.ru                               # GOOD — a named file needs no filter
grep -rn 'Rack::Protection' --include='*.rb' --include='config.ru' . # GOOD — the filter admits it
```

- **A named file needs no filter, and a filter needs `.` or a directory.** Mixing the two is
  the bug. If you need both, add an `--include` that matches the named file's basename.
- **Test the probe on a fixture where it must hit.** A probe that cannot fire exits the same
  way as a clean codebase does. [`rules/06`](06-ad-hoc-commands.md) §2's positive control is what catches it.
- **A brace glob inside `--include` has the same effect.** grep does not expand braces, so
  a quoted `--include='*.{py,js}'` matches no file on BSD grep, ugrep or GNU grep. Unquoted,
  bash expands it and zsh aborts with "no matches found" ([`rules/06`](06-ad-hoc-commands.md) §1). Write one
  `--include` per extension. Two shipped probes had this shape (measured 2026-09-25).
- **BusyBox grep has no `--include` at all** (alpine and busybox images):
  `grep: unrecognized option`, exit `2` — the same status as any read error, so a probe run
  with `2>/dev/null` inside such a container reads as clean. There, select with `find`:
  `find . \( -name '*.rb' -o -name config.ru \) -exec grep -Hn 'Rack::Protection' {} +`
  (measured 2026-09-26: BusyBox 1.37/1.38 reject `--include`; the `find` form hit the same
  files under BusyBox, BSD grep, ugrep and GNU grep).
- **BSD grep with `--include` reports a missing directory as a clean absence.** macOS
  `/usr/bin/grep -rn --include='*.py' X missing_dir` exits `1` with empty stderr — the no-match
  status — while without `--include` it exits `2` with an error, and ugrep exits `2` either way
  (measured 2026-10-26, BSD grep 2.6.0, ugrep 7.8.4). So an `err=…; rc=$?; case` probe cannot tell
  a missing `tests/` from "no tests" on macOS: check the directory exists first (`[ -d tests ] &&`).
- **Invariant 37** fails the build on both shapes in any skill file.

## 5c. Selecting processes by command-line substring selects the selector

[`rules/01`](01-safety-baseline.md) §3 records that `pgrep -f` and `pkill -f` match the watching shell's own argv.
The mechanism is not the tool's: **any** selection by command-line substring has it. That
includes `ps … | grep`, and a hand-rolled `for p in /proc/*/cmdline` loop. A field session
hand-rolled the loop over SSH precisely to avoid `pkill`. Its kill list included the remote
shell running the loop, and the session died with exit 255 (field-reported 2026-10-20).

- **The pattern is in the selector's argv whenever the loop is passed as an argument**:
  `ssh host '…'`, `bash -c '…'`, `watch '…'`.
- **An agent harness puts the whole tool call in an ancestor's argv.** In one measured
  harness, each command ran as `zsh -c 'source … && eval '\''<the entire call>'\'''`. So the
  selector, **and its parent**, matched, while the target was absent: `bash -c` had exec'd
  `sleep`, whose argv no longer carried the marker.
- **The bracket trick (`grep '[t]arget'`) only stops the pattern matching its own text.**
  It does not help if the plain string appears anywhere else in the same call. Measured
  2026-10-21: one target, bracket pattern. It counted **4** when the target had been started
  in the same tool call, and **1** when it had been started in a separate call.
- **A macOS test cannot show it, because BSD `pgrep`/`pkill` exclude their own ancestors by
  default** (`-a` includes them, `man pgrep`): `bash -c 'pgrep -fl MARK; echo'` lists nothing
  there, and `pgrep -afl` lists the harness shell and the `bash`. Measured 2026-10-24 on
  procps-ng 4.0.4 (Debian container): the same line listed the parent `bash` and the
  container's `sh`, and `pkill -f` killed both. So `ssh linux-host '… pkill -f X …'` can kill
  the shell running it after the identical line passed locally — the mechanism behind
  [`rules/01`](01-safety-baseline.md) §3's platform split (field-reported 2026-10-24; that
  session's remote failure stays unconfirmed, since its retry changed two things at once).
- **The opposite failure: the command line you match is the one the kernel shows, not the one
  you typed.** Homebrew's framework Python on macOS re-execs through `Python.app`, so `python3
  -I job.py` is listed as `…/Resources/Python.app/Contents/MacOS/Python -I job.py`. Then
  `pgrep -f 'python3 -I'` prints nothing for a running job, while `pgrep -f 'job.py'` finds
  it. `exec -a NAME` does the same to argv[0]. Measured 2026-11-15, python@3.14.8. A process can
  also rewrite its command line **after** it starts (Perl `$0 = …`, `setproctitle`, the
  `postgres:`/`nginx: worker` titles), and then a `while pgrep -f job.pl` waiter returns at once
  while the job still runs (measured 2026-11-21, procps-ng on Debian: 0 matches, waiter back in
  0 s, process alive): wait on its PID (`wait "$pid"`, `kill -0`) or its artefact. An empty
  `pgrep` is an absence claim ([rules/06](06-ad-hoc-commands.md) §2): a field session read one
  as "not running" and started a second writer.

Kill by an identity you obtained **without** substring matching: `$!` saved at launch, a PID
file, or the port's owner (`ss -lptn 'sport = :PORT'`, `lsof -ti :PORT`). If you must match,
print the list with PIDs and PPIDs first (`ps -axo pid=,ppid=,command=`). Drop your own `$$`,
your ancestors, and anything whose command line is your own command. Then act on PIDs.

**`$!` names what `&` put in the background, and after a list that is not your command in bash.**
In `cd dir && cmd &`, the whole `&&` list is the background job. bash runs it in a subshell, so
`$!` is that bash and `cmd` is its child; zsh returns `cmd` itself. Measured 2026-11-23 with
`cd /tmp && true && sleep 7 &`: bash 3.2.57 and 5.3.15 gave a `bash` PID whose child was the
`sleep`, and zsh 5.9 gave the `sleep`. A field session recorded such a PID over `ssh` (a bash
remote shell), read `/proc/<pid>/environ` for a variable set on the command, and found nothing,
because the assignment lives in the child (field-reported 2026-11-22). The same subshell keeps an
assignment or `export` inside the list from reaching the next command in bash: `true && Y=1 &&
sleep 1 & echo "$Y"` printed nothing in bash 3.2.57 and 5.3.20 and `1` in zsh 5.9 (measured
2026-12-17; field-reported twice from one session, 2026-12-16). Background the command
alone, `cd dir && { cmd & echo $! > pid; }`, which gave the `sleep` in all three shells. Or confirm
that the PID owns the port before acting on it.

## 5d. A watch waits for the members it can see, and an empty population is already done

A watch or wait command reads its population when it starts. If nothing has registered yet,
it has nothing to wait for and returns at once.
`gh pr checks <pr> --watch` on a PR whose CI has not registered a check returns immediately
with `no checks reported on the '<branch>' branch` and **exit 1** (gh 2.103.2: in
`pkg/cmd/pr/checks/checks.go` the empty set is an error raised before the watch loop starts;
measured 2026-11-23 on a public PR with no checks). The loop then ends as soon as nothing *it
has seen* is pending, so a workflow that registers later is not waited for. A field session
saw a watch return with a check still `pending` (field-reported 2026-11-22).

- **Under `>/dev/null 2>&1; next-command` the empty case is invisible.** It reads as a watch
  that finished. The same session ran 13 watches that way and caught the empty one only
  because it read the buckets separately.
- **`mergeStateStatus` `CLEAN` is not evidence that a check ran.** It read `CLEAN` on a PR with
  zero checks, both in that session and on the public PR above. It reports what the merge
  requires, not what ran.
- **Wait for the population you expect, with a bound, then take the verdict from a separate
  read.** `want` is the number of check runs a merged PR of this repo shows:

```bash
want=10; n=0
for i in $(seq 1 60); do           # 60 x 10 s: a CI that never starts is a failure, not a hang
  n=$(gh pr checks "$pr" --json name --jq length 2>/dev/null) || n=0
  [ "${n:-0}" -ge "$want" ] && break
  sleep 10
done
[ "${n:-0}" -ge "$want" ] || { echo "only ${n:-0} of $want checks registered" >&2; exit 1; }
gh pr checks "$pr" --watch --interval 15 >/dev/null 2>&1
gh pr checks "$pr" --json name,bucket --jq '.[] | "\(.bucket) \(.name)"'   # the verdict
```

Measured 2026-11-23 under bash and zsh: with all 10 checks done it printed `10 pass` at exit 0;
on the PR with none it printed `only 0 of 1 checks registered` at exit 1.

**A selector that matches nothing makes a polling loop wait forever, not return.**
`gh run list --commit <sha>` matches only a full SHA, though its help says just "SHA": a short
SHA returns `[]` at exit 0 with empty stderr, `.[0]` renders `null null`, and an
`until [ "$status" = completed ]` loop never sees `completed` (measured 2026-11-24, gh 2.103.2:
a 7-character SHA gave 0 runs, its full SHA 2). A field session polled that way for 26 hours.
Resolve the selector first (`sha=$(git rev-parse HEAD)`), treat an empty match inside the
loop as an error rather than as "not yet", and bound the iterations as above.

## Audit checklist

- [ ] **Does a merge, release or deploy step trust a watch's return?** (§5d) A
      `gh pr checks --watch` that ran before CI registered a check exits 1 at once, and one that
      ran before a later workflow registered returns with that workflow unseen. Discarding its
      output and chaining with `;` makes both look finished, and `mergeStateStatus` `CLEAN`
      holds with zero checks. Wait for the expected number of checks with a bound, then read
      the buckets in a separate command.
- [ ] **Can a polling loop's selector match nothing?** (§5d) An abbreviated SHA given to
      `gh run list --commit` returns `[]` at exit 0, and a loop waiting for `completed` then
      never ends. Pass the full SHA, fail on an empty match, and bound the iterations.
- [ ] **Does any kill or wait select processes by command-line substring?** (§5c) This means
      `pkill -f`, `pgrep -f`, `ps … | grep`, or a loop over `/proc/*/cmdline`. Each one
      matches the selecting shell, and in an agent harness or under `ssh host '…'` its parent
      too, whenever the plain pattern appears in their argv. Sweep for the shape with
      `grep -nE '(pkill|pgrep) -f|/proc/\*/cmdline|ps [^|]*\| *grep' <file>`, and act on PIDs taken
      from `$!` (of a lone command: after `a && cmd &`, bash's `$!` is a subshell), a PID file or a port. The same selection also misses a target whose argv[0]
      was rewritten (framework Python, `exec -a`), so an empty result never means "not running".

- [ ] **A search filter next to a named file** (§5b): does any `grep` command combine
      `--include` with an explicitly named file the glob does not match? The named file
      is skipped and the command exits 1 exactly as for "no match". Run the probe on a
      fixture that must hit before trusting a clean result. Inside an alpine/busybox image,
      any `--include` probe exits 2 unrecognised — use the `find … -exec grep` form.

- [ ] **Does the selector name the population member the question does?** (§5a) — *newest*
      is not *default* (`sort -V | tail -1` returns a backports kernel), *apparent size* is
      not *blocks freed*, *not backing a running container* is not *reclaimable*, *a pod
      matching the selector* is not *this Deployment's pod* (`kubectl logs deploy/X`), *the
      process on a forwarded port* is not *the VM you started* (`lsof -nP -iTCP:<port> -sTCP:LISTEN`), *a health probe on a port* is not *the server you just started* (check the port's owner after warm-up), *a
      path* is not *the volume* (`pwd -P`), a *prefix glob* is not *this name* (`X_*` matches `X_other_*`), and a
      *remote-tracking ref* is not *the remote* (`git ls-remote --heads`, not `%(upstream:track)`), and a *bare date* is not *midnight* (`git log --since=YYYY-MM-DD` takes the current clock time: write `'YYYY-MM-DD 00:00'` or a commit range), and a *distinct key* is not *a distinct line* (`sort -u -k…` keeps one line per key: dedupe with `sort -k… | uniq`, never with `-s`), and a *phrase match* is not *every copy* (a hard-wrapped copy is missed: search one word), and *A and B on one line* is not *a file that does B to A* (list the files holding A, then search those for B). Nothing is
      truncated and the exit status is 0, so the only tell is a value that cannot belong to
      the subject; read one full record before trusting the aggregate.
- [ ] **Counts taken from a listing tool** (§5): does the command carry a `--limit`/
      `per_page`/`--max-items`, or rely on the tool's **default** page (30 for `gh pr list`/
      `gh issue list`, 20 for `gh run list`, 30 or 100 for most REST)? A total must come from a server-side count (`total_count`) or a paginated
      read (`gh api --paginate`), never from the first page. Treat a result whose size equals
      the cap exactly as truncated, and quote the bound alongside the number. Where a second
      method was run, is the delta between the two reconciled to a named cause — or was the
      un-truncated command also given a **different predicate** (`state=closed` vs merged)?
