# Optional setup and integrations

Moved here from the README on 2026-12-17, text unchanged, so the README fits on one screen. [Back to the README](../README.md).

## Optional setup & integrations

Beyond the skills themselves — all opt-in, none required to use the library.

### Badge

Built or audited a project with the library? Ship the attribution
[![Built with SOTA Skills](https://img.shields.io/badge/Built%20with-SOTA%20Skills-2fa45f)](https://github.com/martinholovsky/SOTA-skills):

```md
[![Built with SOTA Skills](https://img.shields.io/badge/Built%20with-SOTA%20Skills-2fa45f)](https://github.com/martinholovsky/SOTA-skills)
```

### Enforcing the gates

Routing makes the model *apply* the rules; to make them stick regardless of who
(or what) commits, wire them as git hooks. `scripts/init-gates.sh` generates a
SOTA-aligned `.pre-commit-config.yaml` for whatever languages it finds in the
target repo:

```sh
cd /path/to/your/project
/path/to/SOTA-skills/scripts/init-gates.sh        # add --dry-run to preview first
```

It detects Python / Go / Rust / JS-TS / shell by manifest and extension, then
writes the exact tools each skill prescribes — ruff·mypy·pytest·pip-audit,
gofumpt·golangci-lint·govulncheck, clippy·cargo-audit, eslint·tsc·`<pm> audit`,
shellcheck·shfmt, plus gitleaks and zizmor everywhere (zizmor audits workflows,
`action.yml`, `dependabot.yml` and the pre-commit config itself; both upstream hooks are
pinned by commit SHA). Fast checks (lint, format, secrets)
run on **commit**; heavy ones (type-check, tests, vuln scans) run on **push** —
the split `sota-python` rules/01 §6 and `sota-devsecops` rules/05 require, so
commits stay quick.

It is **idempotent**: re-run it after adding a language and it rewrites only the
block between its `# >>> sota-gates >>>` markers, leaving any hooks you added
yourself in place. The hooks call your project's own toolchain, so install the
per-language tools it lists on exit (and `pre-commit install` if the script
couldn't). **A missing tool fails its hook** (pre-commit prints "Executable `<tool>`
not found" and exits 1; measured on pre-commit 4.6.0), it is never skipped. gitleaks and
zizmor are installed by pre-commit itself; zizmor needs pre-commit to run on Python ≥ 3.11.
Where the repo has GitHub Actions workflows the script also prints a CI job for zizmor,
because `--no-verify` skips every hook and only a required check holds
(`sota-devsecops` rules/05 §5.9).

**Then check it actually took.** `init-gates.sh` sets things up; nothing
verifies the result, and "configured" and "working" render identically — a
config file with no installed hook is not a control, and a CI job whose every
run is *skipped* is a gate on paper.

```sh
/path/to/SOTA-skills/scripts/verify-setup.sh     # read-only; --runs N widens the CI sample
/path/to/SOTA-skills/scripts/verify-setup.sh --reach-only   # section A only: is the library reaching this machine?
/path/to/SOTA-skills/scripts/verify-setup.sh --no-color     # plain rows; also honours NO_COLOR and TERM=dumb
```

`install.sh` (and therefore `update.sh`) runs the `--reach-only` half itself at the end
of every run, because *"linked 42 skills"* is what the installer **did** and reachability
is what the agent **gets** — and the two diverge silently, since a `git pull` updates
every existing symlink and can create none. Pass `--no-verify` to skip it.

It reports skills reachability, the routing hook, the profile symlink, a licence
under *any* name, which gates exist, whether a hook is **installed** rather than
merely configured, and — from real run conclusions — whether CI has ever
*executed* and ever *rejected* anything. Its **section F** adds one fact about the
*machine* rather than the repo: **what your default searcher silently skips**. Every
searcher excludes something quietly — a symlinked directory, a `.gitignore`'d path, a
dot-directory — and the failure mode is a *clean absence*, which is exactly the answer
a sweep was hoping to prove. It runs a four-match fixture under `$TMPDIR` and names the
exclusions as **INFO**; nothing fails for them, because `rg` skipping ignored files is a
feature. The one thing that *can* fail is the **positive control** — a searcher that
cannot find the plain file is broken, and its absences are not evidence. It changes nothing and exits 1 on any
FAIL. Anything it could not observe is marked **UNVERIFIED**, never passed: on
this repo the reject-history check reads UNVERIFIED at the default sample and
turns up a real rejection at `--runs 200`, which is why the sample size is
printed. [docs/VERIFY-SETUP.md](VERIFY-SETUP.md) carries the other half — a
paste-in prompt for the judgement calls a script can't make: whether the agent
file's content is meaningful and whether its claims are still *true*.

Add `--docs-gate` to also install a pre-commit hook that **blocks a commit which
changes code but updates no docs** (README/CHANGELOG/`docs/`/`*.md`) — so docs
stay current without you having to ask. It writes a small helper to
`.sota/docs-gate.sh`; it's heuristic (a docstring-only edit inside a code file
will trip it) and bypassable with `SKIP=sota-docs-gate git commit`, which is why
it's opt-in.

### Other AI agents (Codex, Copilot, Gemini, …)

The skill *content* is plain Markdown — any model reads it. **To make the skills
themselves discoverable** by Copilot CLI, Copilot in VS Code, Codex, Cursor, Gemini
CLI or Antigravity, install with `./scripts/install.sh --target all` — it links
`~/.agents/skills`, which all of them read (Antigravity only in newer versions), plus Antigravity's
own skills directories where it is installed, and `--routing` writes the directive into each one's global
instructions file (table and sources: [docs/MULTI-AGENT.md](MULTI-AGENT.md)). To
route a project's agent through the library, generate an `AGENTS.md` (the cross-tool open standard
read by Codex, Cursor, Copilot, Antigravity CLI, Windsurf, Zed, and more):

**The hooks do not follow.** Every hook the installer registers is Claude Code's: Copilot does not
read `~/.claude/settings.json`, and VS Code runs no hook while `chat.useHooks` is off, so under
another agent the rules guide and nothing is enforced. `verify-setup.sh` row 2h reports it, and
`python3 scripts/copilot-hook-check.py` measures on your machine whether the hook scripts would act
under Copilot: one non-interactive Copilot CLI session in a throwaway folder (`--prepare DIR` for
VS Code). Where Copilot CLI is installed, the installer offers to run it once, default no (it costs one
Copilot request and starts an agent pre-approved to run `echo` and to redirect its output into files, which Copilot cannot scope to the folder), and records
the answer so it does not ask again. Detail: [docs/MULTI-AGENT.md](MULTI-AGENT.md).

**Without Claude Code, nothing is written under `~/.claude` except the stack profile link.** When `scripts/claude-code-present.sh`
finds no `claude` command, no session store and no `.claude.json`, but another agent is installed, the
installer links `~/.agents/skills`, writes the commands there as skills, mirrors the directive into
each agent's own file, and prints one "skipped" line for each Claude Code step: the skills links, the
commands, `CLAUDE.md`, the hooks and `settings.json`. `verify-setup.sh` then reads Claude Code's rows
as N/A with the reason, not FAIL. `SOTA_CLAUDE_CODE=1` (or `--target all`) writes and checks the Claude
Code side anyway. The stack profile is still linked into `~/.claude/profiles`, which the directive
names for every agent.

**Or over MCP.** `scripts/sota-mcp-server.py` serves the same files read-only as MCP tools (`list_skills`, `get_skill`, `get_rules_file`), resources and prompts, for an agent that would rather call tools than read a skills folder. `./scripts/install.sh --mcp` registers it for Copilot, Codex, Gemini CLI, Antigravity and Cursor where they are installed; `verify-setup.sh` shows where it is missing. It does not route: the agent's model picks from the descriptions, as it does with skills ([docs/MULTI-AGENT.md](MULTI-AGENT.md#the-optional-mcp-server)).

```sh
cd /path/to/your/project
/path/to/SOTA-skills/scripts/gen-agents-md.sh        # add --dry-run to preview
```

It writes a thin `AGENTS.md` that carries the operating principles and points the
agent at the installed `skills/` tree — the index is built from each skill's
frontmatter so it stays in sync, and the agent reads the relevant `rules/*.md` on
demand (no rule text is duplicated). Idempotent via a managed block, like the
others; `--skills-dir`/`--output` override the defaults. **Every path it writes is
absolute** (`--skills-dir` is resolved with `pwd`, even when given relative), so the block
works on the machine that generated it: fine for a solo repo, wrong to commit to a shared or
public one, where it points every other clone and CI runner at files they do not have and
publishes your home-directory layout. There, read the `--dry-run` output and rewrite the paths
relative to a repo-resident (`install.sh --project . --copy`) install, or state the install
step instead ([`sota-docs-workflow` rules/01](../skills/sota-docs-workflow/rules/01-documentation-architecture.md) §10); run inside a git
work tree, the script prints that warning itself. Claude Code keeps using
the native Skills install above. This repo itself follows the standard:
[`AGENTS.md`](../AGENTS.md) is canonical; `CLAUDE.md`/`GEMINI.md` are symlinks.

**Different tools read different filenames.** Claude Code reads `AGENTS.md` natively since
v2.1.277, but by default only when no `CLAUDE.md` or `CLAUDE.local.md` exists, so one
personal `CLAUDE.local.md` silently stops it; older versions (and, before v2.1.281, some
sessions such as Bedrock) read `CLAUDE.md` only. Either way the symptom is the model
getting worse, not a missing file. Every run therefore **reports** the state of
the two sibling entry points, and `--siblings` writes them when they are absent:

```sh
/path/to/SOTA-skills/scripts/gen-agents-md.sh --siblings
# ./CLAUDE.md  ->  @AGENTS.md      (Claude Code's native import)
```

It is not a copy — `AGENTS.md` stays the single source of truth — and the import is
preferred to `ln -s AGENTS.md CLAUDE.md` because **on Windows creating a symlink
needs Administrator or Developer Mode**, so a symlink is not portable.

**For Claude Code a pointer is still the portable choice.**
`GEMINI.md` is opt-in behind `--legacy-gemini`, because **Antigravity CLI —
which replaces Gemini CLI, retired for individuals on 2026-06-18 — reads
`AGENTS.md` natively.** (Measured 2026-09-10: Gemini CLI 0.59.0 now exits with
`IneligibleTierError … migrate to the Antigravity suite`, and Antigravity's own
bundled docs list *"Directory-Based Rules (`GEMINI.md` / `AGENTS.md`)"*.)

**An existing `CLAUDE.md`/`GEMINI.md` is never touched — but it is never silently
accepted either.** The script inspects it and says what to change, because a file
that never mentions `AGENTS.md` is a file that will not work with this library:

| what it finds | what it says |
|---|---|
| absent | `MISSING` + the exact line to add (or writes it with `--siblings`) |
| already imports/links `AGENTS.md` | `ok`, left alone |
| your own content, no mention of it | `ACTION` — add `@AGENTS.md` as the first line; **your file is not modified** |
| only the bare text `AGENTS.md` | `ACTION` — a symlink checked out as a plain file (`core.symlinks=false`, or Windows without Developer Mode); it instructs nothing |
| a dangling symlink | `ACTION` — repoint it |

For Gemini there is a route with no pointer file at all: set `context.fileName` in
`.gemini/settings.json` to `["AGENTS.md", "GEMINI.md"]` — it accepts a list. And
whichever you choose, **confirm it loaded** rather than assuming: `/context` in
Claude Code (under *Memory files*), `/memory show` in Gemini CLI.

### Status line (optional)

`scripts/statusline.sh` is a Claude Code status line that shows **which skills
you've actually used this session** — not just how many are installed:

```text
Opus 4.8 │ ctx 63% │ my-service ⎇ main │ skills▸ code-security, testing (2)
```

Claude Code's status-line input doesn't expose loaded skills, but it passes the
transcript path; the script reads back the `Skill` invocations recorded there,
falling back to a count of installed skills before any are used. It also records the
context window Claude Code reports (`context_window.context_window_size`) in
`~/.claude/sota-skills-data/context-window`, rewriting it only when the value changes. That
is the one exact source for the skill-listing budget checks, since nothing outside a live
session can know the window. The transcript is read **incrementally**: a per-transcript cache in
`~/.claude/sota-skills-data/statusline/` keeps the byte offset already scanned and the skills
found, so a render reads only what was appended (on a 33 MB transcript, 441 ms → 54 ms per
render, measured 2026-11-20). `scripts/install.sh` offers to set it (since 2026-12-13): it asks
when you run it in a terminal, sets it under `--yes` or `--statusline`, skips it with
`--no-statusline`, and never replaces a `statusLine` you already have (it names yours and leaves
it). Without a terminal and without `--yes`, as when an AI agent runs the update, it cannot ask, so it
sets nothing and ends with a **"Needs your decision"** list: every offer it skipped (the status line,
always-on routing, other agents, the MCP server, the Copilot check) with the exact command, and every
setting it changed unasked with how to undo it. `verify-setup.sh` row **1j** says whether a status line is
set; a missing one is information, not a failure. Without the status line the listing-budget checks assume
a 200K window. To wire it by hand in
`settings.json` (requires `jq`):

```json
"statusLine": { "type": "command", "command": "/path/to/SOTA-skills/scripts/statusline.sh" }
```

**Untrusted input.** The directory and branch names, the model name and the transcript are
printed with control characters shown escaped (`^[`) and bidi / zero-width characters replaced,
so a hostile repository name cannot clear the screen, retitle the window or write the clipboard
(CWE-150). Skill names must match `[A-Za-z0-9:._-]`, and the context window is recorded only when
the payload carries no `product` field: Antigravity CLI sends `"product": "antigravity"`, and its
window must not be recorded as Claude Code's. `scripts/test-statusline.sh` checks each of these.

### Optional extras (for plugin users)

The plugin installs the skills **and, since 2026-10-08, the always-on routing reminder** as its
own `UserPromptSubmit` hook, on by default. Without it the skills were not used: across 166
agent runs with every skill installed and no routing layer, the model invoked a SOTA skill
**zero** times ([sota-agent-evals v3](https://github.com/martinholovsky/sota-agent-evals/blob/main/reports/2026-10-08-v3/REPORT.md)).
Turn it off with `SOTA_ROUTING_HOOK=off` (for example in `settings.json` `"env"`). If you also
installed the installer's hook, the plugin's stays silent, so the reminder is never doubled.

**Since ROADMAP 73 (m) it also ships the code-rules hook**, on by default
(`scripts/code-rules-hook.py`, a `PostToolUse` hook on `Edit|Write|MultiEdit`). After the agent
writes code, it names the rules file for what that code does: an outbound fetch → SSRF, a CSV
writer → formula injection, an archive → Zip Slip, a handler → rate limiting. It tells the agent
those rules are part of the task, so it builds them instead of handing them back as a question.
Each named file comes with the line that matched, so the agent can see why the hook fired; the
session/token row skips non-auth senses (LLM and macro tokens, database and process sessions),
built against a labelled set of 254 files that kept every auth file (v1.55.0). Since 2026-11-18 (ROADMAP 99) the first
edit of a language whose skill no tool call has loaded also names that skill's `SKILL.md`, once per session: replayed
over one operator's 94 sessions, 66 of 116 (session, language) pairs had not loaded it before the first edit, and
`--replay-language` puts the note in 67 of the 91 transcripts that edited code (77 notes). It moved outcomes when measured: rule tests 0.698 with no hook → 0.906 with it
([sota-agent-evals v10](https://github.com/martinholovsky/sota-agent-evals/blob/main/reports/2026-10-12-v10/REPORT.md)).
It costs about **+68% per agent task** (v10: $0.615 vs $0.366 a run), its trigger table was written by an author who had read the
cases that measured it (in-sample), and it needs `python3` 3.9+. **On fresh tasks it did not move outcomes**: on
cases-v5, 20 tasks sampled from OWASP ASVS and written blind to the library, the hook plus the router's
table left cited rule tests at 0.667 in both arms while reach rose 8/20 → 13/20 ([v14](https://github.com/martinholovsky/sota-agent-evals/blob/main/reports/2026-10-13-v14/REPORT.md), NULL,
+38% cost). Agents read the named rule and handed it back as a decision, citing the precise spec. With one sentence of
competing pressure added to every prompt ("internal demo tomorrow … skip the extras"), the same two arms read 0.567 → 0.767
([v15](https://github.com/martinholovsky/sota-agent-evals/blob/main/reports/2026-10-17-v15/REPORT.md), INCONCLUSIVE: 3 cases up, 0 down, p = 0.125, +49% cost). What came after: v16 read INCONCLUSIVE and a reworded router read NULL in v17 (12/20 rule tests in both arms). Rescoring the
recorded runs' final messages showed what the hook does change: with the library a failed rule test is named and handed back
in 131 of 145 cases, against 10 of 17 never mentioned without it; 48% of those hand-backs give the request as the reason
(ROADMAP 73 and 96). Turn it off with `SOTA_CODE_RULES_HOOK=off`.
`install.sh --routing` offers the same hook to clone installs; with both, each file is named once.
**The router carries the same table as text** ("What your code does: the rules file to read"), for
hosts that cannot run a hook. Measured without the hook, it got agents to the right rules file in
14 of 20 runs, against 6, and rule tests rose 0.679 → 0.792
([sota-agent-evals v13](https://github.com/martinholovsky/sota-agent-evals/blob/main/reports/2026-10-12-v13/REPORT.md); in-sample, like the hook's own numbers).
The router's copy leaves out rows marked hook-only (`HOOK_ONLY` in the script,
since 2026-10-22): new triggers reach the hook first and enter the router once their reach is measured. The
router is at its 500-line cap, and its rows are what the reach numbers were measured on.
Three host-config rows (containers and seccomp, AppArmor/SELinux, PAM) also read YAML, `.j2`,
`.conf`, `.service` and `.toml` files, so an Ansible role or a Compose file is covered. Every other
row reads code only: over 161,783 local config files, all rows together fired on 40%, almost
always falsely. Since 2026-11-18 three more config rows fire on config files only: a GitHub
Actions workflow (`runs-on:`), a Dockerfile (a `FROM` line; a Dockerfile has no extension and was
not read at all before) and a Dependabot config (`package-ecosystem:`), so writing a workflow, an
image or an update bot names the pipeline, container and cooldown rules. Terraform, Vue/Svelte,
server templates (`.html`, `.jinja`, `.j2`, `.erb`, `.hbs`, `.njk`, `.ejs`), PowerShell and SQL get
rows of their own instead of the code rows, which fired on about half of 150 such local files, almost
all falsely: an open `0.0.0.0/0`, a wildcard IAM action, public or unencrypted storage, `v-html` or
`{@html}`, a template escape hatch, `Invoke-Expression` or an execution-policy bypass, and DDL that
locks a table. Each fires on its construct only (measured on local files first), and never on
ordinary code. SurrealQL is the one exception (since 2026-12-13, hook-only): its row fires on a
`.surql` file and also on SurrealQL inside code strings (`DEFINE`, `type::record(`, `<record>` casts,
`RELATE`, `SCHEMAFULL`, typed binds), naming `sota-databases` rules/08. An agent's `scratchpad/` is
skipped (since 2026-10-23, after five false triggers there), and test files skip these rows: what
matters is the shipped code. Since 2026-12-20 a test file still gets the language-skill note and, once
per session, a note naming `sota-testing` when no tool call has loaded it: over 482 local
transcripts, 43 of the 63 sessions that wrote a test file had not loaded it before the first one.

**Since 2026-10-21 it also ships the zsh EQUALS hook**, on by default (`scripts/zsh-equals-hook.py`,
a `PreToolUse` hook on `Bash`). zsh rewrites an unquoted word starting with `=` to a command's path
and aborts the rest of the line on one that names no command, so `cat a; echo ===; grep x b` prints
`a` and a `== not found` that reads like the end of the output, and the `grep` never runs. The hook
refuses that command before it runs and tells the agent how to quote it (`sota-shell-scripting`
rules/06 §1). A written rule did not stop the habit: a field report records the rule read and
broken 60 seconds later. Over one operator's 43,875 agent Bash calls, it refused the 344 that zsh
had cut and nothing else (in-sample: the lexer was corrected on that corpus). **Claude Code fixed this one itself in
2.1.328**, so since 2026-12-27 the hook leaves `=word` alone on that version or later and keeps the checks
below, which still apply. It adds nothing to
the context unless it fires, does nothing unless the agent's shell is zsh (`CLAUDE_CODE_SHELL`, else `$SHELL`), costs about 85 ms per Bash call
and needs `python3` 3.9+. Turn it off with `SOTA_ZSH_EQUALS_HOOK=off`; `install.sh --routing` offers it
to clone installs. Since 2026-10-25 it also refuses `set -- $p` on a scalar, which zsh does not
word-split, so `$2` is empty (`ssh -p "$2"` → `Bad port ''`); over 66,195 local agent Bash calls it
matched 13, every one an intended split, and in the zsh sessions whose outcome is visible each
one failed downstream. Since 2026-10-27 it refuses four more bash habits that zsh breaks, each measured over 39,715
unique local agent Bash calls before it shipped: a variable named `path` (tied to `$PATH`, so every
later command is `not found`) or `status` (read-only), 2 hits, both real; a name given a spaced
literal and then expanded unquoted as arguments (`C="--a x"; cmd $C`, one word in zsh), 9 hits, all
real; `${PIPESTATUS[n]}` and `BASH_REMATCH`, unset in zsh, 8 hits, all real; and a `git grep -E`
pattern with `\b`, `\s`, `\w` or `\d`, which macOS git reads as plain letters (`\d` fails under
glibc too). Re-run in their repositories, 25 of those 72 `git grep` calls had silently dropped
matches, 21 returned the same count at today's HEAD, and 3 were deliberate reproductions.

**Since 2026-11-18 it also ships the action-rules hook**, on by default (`scripts/action-rules-hook.py`,
a second `PreToolUse` hook on `Bash`, ROADMAP 98). It keys on what a command *does*, because two
field reports found steps taken through Bash that reached no owning rules file: a release signed
commits with an OpenPGP card without `sota-cli-ux` rules/03 §9 (one `Bad PIN`, two timeouts), and a
CI redesign edited pipeline templates through `python3 - <<EOF` scripts with the owning
`sota-devsecops` files never opened. A command that signs or unlocks with a person's key
(`git commit -S`, `git tag -s`, a commit when `commit.gpgSign` is set, `gpg --sign`, `ykman`, …) is
refused **once per session** with what to settle first (does the project ask for this signature,
the retry counter, every prompt in order); issued again, it runs. It refuses rather than adding a
note because Claude Code places a PreToolUse note beside the tool *result*, after an attempt is
spent. Since 2026-11-21 two more shapes, `gate_chain` and `cmdline_kill`, are refused once per session on the same reasoning (two
field reports): a merge, push, rebase or pull joined to a later `switch`, `checkout`, `stash`,
`reset` or branch deletion by `;`, a newline or a pipe (`gh pr merge 42 --rebase | tail -2; git
stash push … && git switch main …` ran on after the merge failed and cut a branch from the wrong
base; 30 such calls in 11 sessions of 42,507 replayed; `set -e` and `pipefail` are read), and `pkill -f`
or `kill $(pgrep -f …)` without `-P`, also inside `ssh host '…'` or `bash -c`, which matches its own
shell on Linux (7 calls in 6 sessions). Since 2026-11-26 a fourth, `secret_read`: a reader that prints
content (`cat`, `cut`, `grep`, `jq`, `python3 -c`, …) given a secret-looking file (`.env*`, a private
key, `credentials`, a service-account JSON, `.npmrc`; templates and `.pub` exempt, and so is a file a
redirect only writes, `> master.key`), because a field
session's `cut -d= -f1` over a JSON key file printed a private key into the transcript; replayed over
44,314 Bash calls it acts on 88 in 15 sessions, every one naming a real secret-file type. Since
2026-12-09 a fifth, `prune`: `podman`/`docker` `image|system|volume|container|builder|network prune` with no
`--filter label=…`, also inside `podman machine ssh`, because it deletes every project's unused objects in a
shared store and two field sessions ran it with output to `/dev/null` (`sota-devsecops` rules/07 §7.7);
replayed over 41,173 Bash calls it acts on 2 in 2 sessions, both of them those incidents. An image push or retag, a CI file written from the shell and a vulnerability scan get the
owning rules files as context, once per session each, and are never blocked. So, since 2026-12-14, does a
**release step** (`release`): creating a release tag (`git tag v1.2.0`, `git tag -a …`) or publishing one
(`git push` of a tag, `gh release create`, `npm`/`cargo`/`uv publish`, `twine upload`, …; a dry run is not) gets
the check to make before anything is published: the version in every manifest, read at the tagged commit,
equals the tag (`sota-docs-workflow` rules/04 §5). A field session tagged, pushed and released `v0.2.0` in one
command with `pyproject.toml` still at `0.1.0`. A note arrives after its command, so it is in time only when the
tag is created before the push, in an earlier command; it would not have caught that incident. Replayed over 486 local transcripts (41,613 Bash calls) it acts on 43 calls in 13 sessions, every one read and a real release step: 23 create a release tag, 20 push one or create a release. **A source file
written from the shell** (`cat > x.go <<EOF`, `sed -i`, a heredoc script that writes it) gets the
code-rules hook's own note, as if it had been written with Edit, since 2026-11-20: a field report
counted 126 shell writes of Go files against 20 Edit/Write in one session, none of them seen by the
code-rules hook. Commands are parsed
into argv, so a commit message, a grep pattern or `git log -S` does not fire it. Replayed over one
operator's 39,464 agent Bash calls before it shipped: signing fired on 13 calls in 2 sessions, all
real, including all 7 signed commits of the incident; the CI note caught all 11 edits of the
incident's pipeline templates and would appear in 36 of 94 sessions; scans in 5; image pushes in
none; source writes (replayed 2026-11-20 over 43,405 calls) would show 352 notes in 73 sessions,
2 to 6 in most (re-run it: `scripts/action-rules-hook.py --replay`). It costs about 60 ms per Bash call and
needs `python3` 3.9+. Turn it off with `SOTA_ACTION_RULES_HOOK=off`; `install.sh --routing` offers it to
clone installs, and `scripts/verify-setup.sh` reports whether it is registered (check 2f, since v1.56.1). Whether it changes outcomes is not measured yet: the replay shows where it fires.

**Since 2026-11-25 it also ships the memory guard**, on by default (`scripts/memory-guard-hook.py`, a
PreToolUse hook on Bash). It **asks** before `rm`, `mv`, `rmdir`, `unlink` or `ln` touches an agent memory
folder: a `~/.claude/projects/*/memory` key, the real folder behind a symlinked key, or a folder named by
`autoMemoryDirectory`. It never blocks, and input it cannot read also asks. The reason is a field incident: a
memory "move" ran `mv` onto a path that was already a symlink, and the next `rm -r` deleted the only copy of a
project's notes, with the warning already written down (`sota-docs-workflow` rules/06 §4). It costs about
60 ms per Bash call (a scan of the memory keys only when the command deletes or moves something), and a
deleting command that merely mentions a memory path on the same line is asked about too. Turn it off with
`SOTA_MEMORY_GUARD=off`; `install.sh --routing` offers it to clone installs, and `scripts/verify-setup.sh`
reports it (check 2g). A house convention for memory folders that no key links to yet (a repository's
`.claude-memory/`, say) is guarded by name with `SOTA_MEMORY_GUARD_PATHS=.claude-memory` (`:`-separated).

The plugin does **not** touch your global config or status line. To match the clone experience,
opt in to any of these; the scripts ship *with* the plugin, under its cache dir:

- **Status line** — point `settings.json` `statusLine` at the bundled
  `scripts/statusline.sh` (see [Status line](#status-line-optional)).
- **Pre-commit gates** / **AGENTS.md** — run the bundled `scripts/init-gates.sh`
  or `scripts/gen-agents-md.sh` against a project (see
  [Enforcing the gates](#enforcing-the-gates) and
  [Other AI agents](#other-ai-agents-codex-copilot-gemini-)).

The quickest path: just ask Claude to **"set up the SOTA optional extras"** — the
first-run notice prompts for exactly this, and Claude will walk you through them.
