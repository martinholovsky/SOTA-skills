# 08 — Ad-hoc commands: when the check itself does damage

Scope: the sibling of [`rules/06`](06-ad-hoc-commands.md). That file is about a verification command returning the
**wrong answer**; this one is about a verification command with **side effects** — it
destroys what it was inspecting, or exhausts a resource nobody budgets. Split out of
[`rules/06`](06-ad-hoc-commands.md) at v1.42.2 when that file reached its 500-line cap; §3 and §4 keep their
numbers so every existing citation still names the right section. §6 covers a command
you hand someone else to paste, whose side effects land in their shell. [`rules/06`](06-ad-hoc-commands.md) §2's
discipline — state the traversal, print the denominator, control the sweep — is assumed.

**The unifying property:** "I am only checking something" bounds nothing. A read-only
*intent* is not a read-only *command*, and the blast radius of a probe is whatever the
probe actually invokes.

## 3. An ad-hoc command can destroy the thing it was checking

The failure modes above are about *wrong answers*. A verification command can also do
**damage**, and nothing about "I am only checking something" bounds its blast radius.
Field-reported: a command whose entire purpose was to check a claim copied a 40 GB build
directory into a container on a host already at 99% full, which corrupted the container
runtime's storage and cost ~64 GB of images. The check was never run.

Before an ad-hoc command that **writes at scale** — a container copy or build, an image
export, a bulk archive, a recursive `cp`/`rsync`, anything with `--output` on a big tree:

- **Look at headroom first** (`df -h` on the target filesystem, and on the runtime's own
  storage, which is often a different one). A verification step is not exempt from capacity
  planning; it is just unbudgeted.
- **Prefer read-only**: mount the source `:ro`, and send output **outside the source tree**
  to a path you chose. A check that cannot write to its subject cannot corrupt it.
- **Bound it before running it** — `du -sh` the thing you are about to copy. "It is only the
  repo" is a guess about size, and the number is one command away.
- **Build output is the trap, and it is never in your mental model of the repo.** `target/`,
  `node_modules/`, `.venv/`, `vendor/`, `build/` and `dist/` reach tens of gigabytes and are
  exactly what a naive recursive copy takes. Exclude them, or better, do not copy: point the
  tool's output elsewhere (`CARGO_TARGET_DIR=/build`, `--target-dir`, `-o`) and leave the
  source read-only.
- **"Elsewhere" means a directory no other build uses.** A side build that shares a target
  directory can leave it **stale**, not just full. Incremental builds judge freshness by
  modification time, and a checkout made for an A/B has files written *later* than your
  current edits, so its artifacts look newer and get reused. Reproduced 2026-10-22 on cargo
  1.97.1: a gate built a newer checkout; a side build put an older checkout at the same source
  path, into the same target directory; the gate then edited one file, rebuilt, and failed
  with `E0599` against the old build of its dependency. Its own target directory built
  cleanly. Give every side build its own target directory, especially at the same source path.
- **A scaffolding command run inside a project may edit the project.** `cargo new` inside a
  workspace adds the crate to the tracked `Cargo.toml`, and `-q` hides the notice (reproduced
  2026-12-22, cargo 1.97.1). Create fixtures outside the repository.
- **A full disk is not a clean failure.** On a VM-backed container runtime the guest's disk is
  a sparse file on the host's, so exhausting the host surfaces *inside* the VM as I/O errors
  and can corrupt the filesystem and image store — minutes later, in an unrelated command,
  long after the one that caused it.
- Cleanup on a shared runtime is not housekeeping, and neither is **stopping or restarting** it
  "to speed something up": a `podman machine stop` ends every co-tenant's containers and any
  state they held only in memory. List what is running and whose it is first: see
  [`sota-devsecops` rules/07](../../sota-devsecops/rules/07-runtime-ops.md) §7.7.

## 3a. An experiment's memory has no ceiling unless you give it one

§3 is the disk and §4 the process table. Memory is what an analysis, fuzzer or model step spends,
and nothing bounds it by default. Field-reported 2026-10-22: a one-off analyzer run over a 4.4 MB
binary recursed without bound, reached a **28.4 GB** maximum resident set (`/usr/bin/time -l`),
died with exit 137 and pushed the machine into swap. The user noticed before the agent did.

- **Look at headroom first**: `vm_stat` on macOS, `MemAvailable` in `/proc/meminfo` on Linux
  (`free` is absent from slim images).
- **Run it under a cap.** On Linux, `prlimit --data=<bytes> <cmd>` (measured: util-linux 2.41.5
  capped the child's `ulimit -d` at the value given), or a cgroup ([`sota-sandboxing` rules/02](../../sota-sandboxing/rules/02-linux-os-hardening.md) R7.2b).
  **macOS accepts no memory rlimit at all**, so there it is a container with `--memory`, or a
  supervisor that sums RSS over the process tree (`ps -Ao pid=,ppid=,rss=`) and kills the tree past
  the cap. In the field case a 4 GB supervisor fired twice in the next hour, at 4.7 and 4.9 GB,
  before the machine felt it.
- **Measure what a run used**: on macOS `/usr/bin/time -l` prints the peak resident set ("maximum
  resident set size"), so the next cap can be set from a number.

## 3b. A crash on purpose leaves the operating system's crash artifacts behind

Reproducing a "failure that bypasses catch/recover" means running programs that abort, segfault or
trap: an overrun under a debug allocator, a C-stack overflow, a `noexcept` violation, an integer
trap. The operating system records each one, outside the scratch directory you worked in:

- **macOS** writes a report per crash to `~/Library/Logs/DiagnosticReports/` (`<process>-<date>-<time>.ips`)
  and may show a dialog;
- **Linux** writes a core file or a `systemd-coredump` entry (`coredumpctl list`), depending on
  `kernel.core_pattern` and `ulimit -c`.

The report names the **runtime** (`/usr/local/…/Python`, `ruby`), not your script, so it reads as a
fault in the installation. Field-reported 2026-10-25: 21 reports in one session (`Python-*` ×2,
`ruby-*` ×6, `t-*` ×13 for test binaries named `t`), and the operator asked whether the machine was
broken. **Say so before launching crash reproductions**, and attribute a report afterwards by its
launch time against the script's modification time (`stat -f '%Sm' -t '%H:%M:%S' <script>` on macOS,
`stat -c %y` on Linux) and its stack against the script's last statement.

## 3c. A symlink to a directory redirects `mv`, `ln -s` and `rm -r link/` into its target

A path that "should not exist yet" is often a symlink an earlier session made. Then the command
acts on the directory it points at, not on the name you typed. Measured 2026-11-23 with `link → real`,
on macOS (BSD `mv`/`ln`/`rm`) and GNU coreutils 9.7 (Debian container):

| Command | What happened |
|---|---|
| `mv src link` | `src` moved **into** `real/` (`real/src`), on both |
| `ln -s other link` | the new link was created **inside** `real/` (`real/other`), on both; `ln -sfn other link` replaced the link |
| `rm -r link/` (trailing slash) | macOS deleted **`real` itself** at exit 0, leaving `link` dangling; GNU deleted `real`'s **contents**, then refused the link (`Not a directory`, exit 1) |
| `rm -r link` (no slash) | only the link went, on both |

Before any `mv`, `ln`, `cp` or `rm` on a path that may already exist, run `ls -ld -- <path>` and
`readlink -- <path>` on the source **and** the destination. Replace a link with `ln -sfn`, remove
one by naming it without a trailing slash, and copy, compare and count before deleting the only
real folder. Field-reported 2026-11-23: a "move the agent memory into the repository" step ran `mv`
onto a path that was already a symlink, and the `rm -r` that followed deleted the only real copy of
a project's notes ([`sota-docs-workflow` rules/06](../../sota-docs-workflow/rules/06-where-project-data-lives.md) §4).

## 4. The loop you left running exhausts the process table — and takes cleanup with it

§3 is about a command that writes too much. This is the same idea aimed at a resource
nobody budgets: **processes**. It is the more dangerous of the two, because running out
of disk still lets you run `rm`, and running out of processes does not let you run
anything at all.

**The shape.** A wait loop, backgrounded, with no bound on its iterations:

```bash
# WRONG — nothing here ever stops, and each tick spawns
while ! pgrep -f "run-eval.py" >/dev/null; do sleep 60; done &
```

Every iteration forks (`pgrep`, `grep`, `ps`, the subshells in a `$(…)`), and a
backgrounded loop outlives the command that started it — often the whole session. [`rules/06`](06-ad-hoc-commands.md) §1's
`pgrep -f` self-match is what makes it never stop: the loop's own argv contains the
pattern, so it matches itself forever. [`rules/06`](06-ad-hoc-commands.md) §1 frames that cost as *a burned timeout*. The
larger cost is that it never stops **spawning**.

**How big it gets, measured — and read the attribution note.** At failure on the machine
below, `ps -A | wc -l` read **11,463** against a `kern.maxprocperuid` of **11,136**: the
per-user table was full, with **≈10,700 `/bin/sh`** in it.

**Correction (2026-09-10): those figures are the *signature*, not evidence for this
section's cause.** When this section was first written the numbers were attributed to
backgrounded wait loops, which had indeed been running that hour — but parentage had not
been checked, and the section said so. It was checked afterwards, and the `/bin/sh`
processes belonged to a **self-recursive `PATH` shim** ([`rules/03`](03-security.md) §3a); deleting one file
took the count to **691**. The tell was in the evidence all along: a `zsh` wait loop spawns
`zsh`, `sleep` and `pgrep` — never **10,700 `/bin/sh`**.

**Two unrelated causes produce this identical signature** — an unbounded backgrounded loop
(this section) and a wrapper that shadows a command it calls ([`rules/03`](03-security.md) §3a) — and **only a
parentage check distinguishes them**: `ps -axo pid=,ppid=,command=`, grouped by ppid.
Sequential PIDs with one child each is a recursion; many children under one parent is a pool
or a loop. Fixing the wrong one leaves the machine exactly as exposed, so **do not pick
between them from whichever you happen to have been doing that hour.**

The mechanism and the remedies below are unchanged and independently sound: an unbounded
backgrounded wait *is* a real way to fill the process table, whether or not it was this
incident's cause.

**Recognise the signature, because it is not the one you expect:**

- It does **not** degrade gradually. It hits a ceiling and *every* tool fails at once.
- The error is `fork failed: resource temporarily unavailable`, and it appears in the
  agent's shell and the operator's interactive shell **simultaneously** — which reads
  like the machine broke, not like a script did something.
- **The cleanup tools are inside the blast radius.** `ps -o ppid`, `killall`, `pkill`,
  even `echo` in a fresh shell, all need to fork. So does the diagnosis: you cannot
  learn which process leaked because listing parents requires a process.
- `kill` being a **shell builtin does not rescue you** if each command runs in a newly
  spawned shell — that spawn is the thing failing, before any builtin executes.
- What is left is a GUI process manager (already running, kills internally) or a
  reboot. Plan for that before you background anything.

**So:**

- **Do not poll work that something else already reports.** Where a harness, CI or job
  runner notifies on completion, waiting for that notification costs nothing; a polling
  loop costs a process per tick and buys the same answer later.
- **Never background an unbounded wait.** Before writing any repeating loop, ask what
  makes it *stop* — and if the answer is a `pgrep` on a pattern the loop's own argv
  contains, the answer is **nothing** ([`rules/06`](06-ad-hoc-commands.md) §1).
- **Bound the iterations, not just the sleep**: `for i in $(seq 1 60)`, never a bare
  `while true` / `until`. A loop that gives up is a loop that cannot leak forever.
- **Keep it in the foreground** so it dies with the command that started it, and **watch
  an artifact rather than a process** ([`rules/01`](01-safety-baseline.md) §2a: the launcher's
  exit is not the job's) — `until grep -q DONE run.log` forks less and
  cannot match itself.
- **Check headroom for the resource you are about to spend**, exactly as §3 asks for
  `df -h`: `ps -A | wc -l` against `sysctl -n kern.maxprocperuid` (macOS) or `ulimit -u`.
  A loop that ticks every 60s for a day is 1,440 spawns *if each one exits* — and a
  leaked-process count that climbs while you watch it is the cheapest early warning
  there is, because at the ceiling you can no longer run the command that would tell you.

Blast radius is not only disk (§3). It is whatever finite resource the command consumes
without anyone counting — and the process table is the one whose exhaustion disables the
tools you would use to recover.

## 5. A command with no input source waits on a stdin nobody will close

`cat > file` with nothing redirected in, `read` without `-t`, or a tool whose file argument
expanded empty and so fell back to stdin: each reads fd 0. In a terminal, that waits for you to
type. **In an agent's shell, fd 0 may be a socket held open by the harness**, so it waits until
the tool's timeout. The harness may then background it, leaving a process running that someone
has to stop. Measured 2026-10-14 in one agent shell (macOS, zsh 5.9):

```console
$ ls -l /dev/fd/0                    →  srw-rw-rw- …          a socket, not a tty or /dev/null
$ timeout 5 cat > out                →  rc=124 after 5 s      blocked
$ timeout 5 cat > out </dev/null     →  rc=0 at once          EOF
```

Only `cat` was measured. The other readers follow from the same fd but were not run, and other
agent shells may give a closed stdin instead, so check `ls -l /dev/fd/0` rather than assuming.

- **Give every ad-hoc command an input**, a file or `</dev/null`, unless it is meant to read one.
- **A command that hangs with no CPU is waiting for input until shown otherwise.** Read the
  command for a bare reader before blaming the work.

## 6. A command you hand to a human is a new command

A block written for someone else to paste has not been run, even when every command in it
has been run. Field-reported 2026-11-16 (one hand-off, two defects). The agent's own probes
used `wget -q -T 5` and failed fast. The block it wrote for the operator used `wget -qO-` with
no timeout, and the operator was left with no output and no exit code. It was **retyped for a
human** rather than copied. Retyping rebuilds the command from memory, dropping the flags that
were learned the hard way and adding affordances that are hazards of their own:

**A `#` is not a comment in interactive zsh** unless `setopt interactivecomments` is set, and
zsh leaves it off by default. Some configurations turn it on, so the author's own terminal may
not show the problem. Measured 2026-11-16 with zsh 5.9 (`PS1= zsh -f -i < block`), on this
library's maintainer machine, whose login zsh also has the option off:

| pasted line | interactive zsh, option off |
|---|---|
| `# pick a pod, then:` | `command not found: #` |
| `# pick a pod (e.g. pod-0), then:` | `no matches found: (e.g. pod-0),` |
| `# note: first check; echo RAN` | `command not found: #`, then **`RAN`**: the text after `;` executes |
| `echo a # trailing note; echo RAN` | prints `a # trailing note`, then **`RAN`**: a trailing note becomes arguments |
| `ls /missing # (why)` | `unknown file attribute: h`: `(why)` is a glob qualifier, and `ls` never ran |

Controls: the same text run as a script (`zsh -f file`), or with `setopt interactivecomments`
first, gives no errors, and bash 3.2 `--norc -i` treats every line as a comment. So a
handed-over line like `# then; kubectl delete …` **runs the delete** in a stock interactive zsh.

- **Copy the command you ran and verified; never retype it.** Keep its timeouts, its
  `</dev/null` (§5) and its flags, and give each step a visible exit status that it still returns
  (`; rc=$?; echo "rc=$rc"; exit "$rc"` — a bare trailing `echo` makes the step's status its own 0,
  [rules/01](01-safety-baseline.md) §2).
  If you could not run it yourself, say so in the hand-off. When a failed attempt is
  expensive, rehearse first ([`sota-cli-ux` rules/03](../../sota-cli-ux/rules/03-behavior-lifecycle.md) §9).
- **No `#` inside a block meant for pasting**, neither on its own line nor after a command. Put
  the prose outside the fence. Failing that, make the block's first line
  `setopt interactivecomments 2>/dev/null` (a silent no-op in bash).

## Audit checklist

- [ ] **No `mv`, `ln -s` or `rm -r` acts on a path that may be a symlink to a directory without
      checking it first** (§3c): `ls -ld --` and `readlink --` were run on source and destination;
      links are replaced with `ln -sfn` and removed without a trailing slash.
- [ ] **Crash reproductions announced, and their artifacts attributed** (§3b): before a session
      runs programs that abort on purpose, the operator is told that crash reports will appear
      (`ls -lt ~/Library/Logs/DiagnosticReports/ | head`, `coredumpctl list`). A report found
      afterwards is matched to a script by launch time and stack, never assumed. LOW.
- [ ] **Ad-hoc experiments that can grow in memory** (§3a): headroom read first (`vm_stat`,
      `MemAvailable`), and a cap in place: `prlimit --data` or a cgroup on Linux, a container or an RSS
      supervisor on macOS, which accepts no memory rlimit.
- [ ] **Ad-hoc commands that write at scale** (§3): headroom checked (`df -h` on the target
      *and* the runtime's own filesystem), source mounted read-only, output outside the source
      tree, size bounded with `du -sh` before the copy, and build output (`target/`,
      `node_modules/`, `.venv/`, `vendor/`) excluded or redirected rather than copied. A
      side build or A/B checkout writes to its **own** target directory, never a gate's or
      a teammate's: a shared one is reused by mtime and goes stale.
- [ ] **Backgrounded wait loops** (§4): does any `&`-ed loop lack a bound on its
      iterations, and does anything make it stop other than a `pgrep` that matches the
      loop's own argv? Grep for the shape — `grep -nE '(while|until).*(true|pgrep|ps ).*&\s*$' <file>`
      — and for polling of work a harness already reports. Headroom for the resource
      being spent is checked (`ps -A | wc -l` vs `ulimit -u`), not just `df -h`. If the
      table is already full, **establish parentage before assigning blame** — a
      self-recursive wrapper ([`rules/03`](03-security.md) §3a) produces the same signature, and only
      `ps -axo pid=,ppid=,command=` tells the two apart.
- [ ] **Commands with no input source** (§5): does any ad-hoc command run a stdin reader
      (`cat >`, `read` without `-t`, a tool with an empty file argument) with nothing
      redirected in? In an agent shell whose stdin is an open socket it blocks until the
      timeout. Add `</dev/null`.
- [ ] **Commands handed to a human** (§6): each one is copied from a command that was run,
      with its timeouts and flags intact and an exit status per step, or is marked as not
      run. The paste block holds no `#` text, on its own line or after a command, unless its
      first line sets `interactivecomments`.
