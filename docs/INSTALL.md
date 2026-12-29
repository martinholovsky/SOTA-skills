# Installing, updating and always-on routing

Moved here from the README on 2026-12-17, text unchanged, so the README fits on one screen. [Back to the README](../README.md).

## Installation

Both commands are shown at the top — the **plugin** (`/plugin`, auto-updates on
version bump) or **clone + link** (`./scripts/install.sh`, a local checkout to
read, hack on, or pin). A few details on the clone path:

- Skills are discovered from `.claude/skills/` (per project) or `~/.claude/skills/`
  (personal, all projects); `install.sh` symlinks every skill and your profile.
- `--project DIR` scopes the skills to one repo (the slash commands still go to
  `~/.claude/commands`, on purpose: they are run about work in another project);
  `--copy` pins a snapshot instead of linking.
- **Other agents need `--target all`.** Copilot CLI, Codex, Gemini CLI and Antigravity do not
  document `~/.claude/skills`; `--target all` also links `~/.agents/skills` (Copilot, Codex,
  Cursor, Gemini CLI) and Antigravity's own `~/.gemini/config/skills` /
  `~/.gemini/antigravity-cli/skills` where it is installed, and `--routing` then mirrors the
  directive — ending in the router's absolute path, for an agent with no skills loader — into
  each installed agent's global file. With no flag, the installer offers this when it
  detects one of them, and does it unasked when Claude Code is not installed, writing the
  commands there as skills too. Paths, sources and what is still unverified:
  [docs/MULTI-AGENT.md](MULTI-AGENT.md).
- **On Windows without Developer Mode, the install is a copy.** Git Bash's `ln -s` copies
  silently when a symlink is refused; the installer now detects that and **says so** —
  re-run it after every `git pull`, or enable Developer Mode and re-run for live links.
  Run as an elevated administrator, it links: 43 of 43 skills were real symlinks on
  Windows 11 with Git for Windows 2.56 (measured 2026-10-22). The no-privilege copy path
  above follows the Git for Windows and MSYS2 docs, and was not measured.
  `verify-setup.sh` row **1i** (Windows only) checks what stops the hooks there while every
  other row passes: a `python3` that does not run Python 3.9 or later (a Store app alias with
  nothing behind it, or Python installed only as `python`/`py`), and hook scripts with CRLF
  line endings. Not yet run on a Windows machine.
- Prefer no script? Symlink `skills/*/` into `~/.claude/skills/` and `commands/*.md`
  into `~/.claude/commands/` by hand. You then skip what the script adds beyond links:
  the update-reminder hook, the routing-hook, code-rules-hook, zsh EQUALS hook and listing-budget offers, and the
  reach check.

The plugin (or `--copy`) installs the skills, and the plugin also registers its hooks (the
routing reminder among them); a few extras (status line, pre-commit gates, AGENTS.md) aren't
auto-enabled — see [Optional extras for plugin users](SETUP-OPTIONAL.md#optional-extras-for-plugin-users). On
first run the plugin shows a one-time notice pointing there.

### Install from the Claude directory

**Pending listing**: not yet in Anthropic's plugin directory. Once listed, find
**SOTA Engineering Skills** under Customize → Plugins → Discover in claude.ai or the desktop
app, or in `/plugin` in Claude Code. The listing is built from a generated branch,
`plugin-dist`, which holds only what the plugin loads (skills, slash commands, hooks and the
scripts they run) and is published by CI on each release tag
([RELEASING.md §4b](../RELEASING.md#4b-the-claude-plugin-directory-plugin-dist--automatic-on-the-tag)).

What you get depends on where you use it (Anthropic's
[plugin support table](https://claude.com/docs/plugins/platform-support), read 2026-11-01):
**in claude.ai chat the skills and slash commands load but hooks are ignored**, so there is no
per-prompt routing reminder and the skills are used only when something names them. In Cowork
and Claude Code the hooks run. A plugin installed on your claude.ai account also appears in
Claude Code as a synced plugin. Every hook, what it reads and writes, and how to turn it off is
listed in the listing's own README, [`plugin/README.md`](../plugin/README.md).

### An install is personal, not repo-resident

Installing once makes the skills apply in **every** project you open, new ones
included — there is nothing to run per repo, and a brand-new repo is covered the
moment you start work in it. But the install resolves against *your* home
directory: a teammate's clone and a CI runner see none of it.

So for a repo shared with anyone, decide explicitly:

```sh
./scripts/install.sh --project .   # repo-resident: .claude/skills/ in the repo
./scripts/install.sh --project . --copy   # ...pinned snapshot, not symlinks to your paths
```

— or leave it personal and put the install step in `CONTRIBUTING.md` so a
contributor can reproduce it. What must **not** stay personal is the gates: a
secret scan that lives only in your shell doesn't run on anyone else's commit.
Wire those into the repo with [`init-gates.sh`](SETUP-OPTIONAL.md#enforcing-the-gates).

And the things no install can supply per repo — gates, LICENSE, `.gitignore`, an
agent file, and the order to create them in — are the day-zero list in
[`sota-docs-workflow` rules/01 §10](../skills/sota-docs-workflow/rules/01-documentation-architecture.md).
The router raises it once, unprompted, the first time it meets a repo that has
none of them.

### Updating

**Plugin install:** updates ship when the version bumps — `/plugin update
sota-skills@sota-skills` (or `/plugin marketplace update sota-skills`).

**Do not assume auto-update covers you.** Per the
[Claude Code docs](https://code.claude.com/docs/en/discover-plugins#configure-auto-updates)
(checked 2026-07-30): *"Third-party and local development marketplaces have
auto-update disabled by default"* — this is a third-party marketplace, so unless you
turned it on (`/plugin` → **Marketplaces** → the entry → **Enable auto-update**),
nothing updates on its own. Even with it enabled, the check runs *after* your session
starts "with a random delay of up to ten minutes", and the running session keeps the
versions it loaded at launch, so a refresh lands on `/reload-plugins` or your next
launch — never mid-turn. Run `/plugin update` when you want a known-current library.

**An occasional nudge, with no telemetry.** Nothing pushes updates on either path,
so a `SessionStart` hook (`scripts/update-reminder.sh`) mentions — at most once
every **14 days** — that your copy
has been sitting for a while, and how to check. **It makes no network request.** It
cannot tell whether a new version exists, only how long since it last spoke: the
useful part was the reminder, and a real check from every session start would turn a
documentation library into something that reports when and how often you work. You
run the check. Installed by `install.sh` (clone) and by the plugin's own hook; silence
it with `SOTA_UPDATE_REMINDER_DAYS=0`, or set your own interval in days. The one thing it
*can* know locally it says every session: a **copied** install (no symlinks, e.g. Git Bash
without Developer Mode) is stamped with its release, and once `git pull` moves the checkout past
it, the hook names the stale copy and the re-install command. A second local fact, said **once**: a default-on
hook script that a `git pull` brought to a clone install and nothing registered (the code-rules
hook, or the zsh `EQUALS` hook when the agent's shell is zsh), since only `install.sh --routing`
writes `settings.json`. A fresh install stays silent: it was just offered every hook. A third, said
every session while true: a **symlink** install whose checkout is on a feature branch, or carries
uncommitted changes, so the session is loading unreleased text (the cue for a maintainer to work in a
`git worktree`, AGENTS.md step 1). It runs when the hook does: at session start and, since the hook is
registered with no matcher, again on resume, `/clear` and compaction (Claude Code's hooks reference
lists those as SessionStart sources). It does not re-check between compactions in a long session.

**What does it need?** Every run starts with a required-tools list: `git`, `jq` (every hook
installer and the status line) and `python3` 3.9 or newer, which macOS's own
`/usr/bin/python3` meets (below 3.9 a hook would fail on every call and, since a hook exits 0 on
any error, say nothing, so the installer skips it; the session-load audit needs the same 3.9). Each line names what the tool
enables and the install command for your package manager; `scripts/install.sh --check-tools`
prints only that list and exits 1 when something required is missing or too old.

**Which version am I on?** `scripts/install.sh --version` reports the release, the
checkout (`git describe`), whether your remote is ahead as of the last fetch, and
whether the skills are symlinked (update live) or a pinned `--copy` snapshot. Quote
it in a bug report — otherwise a report about a rule's behaviour can't be tied to the
release that produced it.

**Clone install:** because linking is symlink-based, **existing skills update
the moment you pull** — the symlinks already point at the live files:

```sh
git -C /path/to/SOTA-skills pull
```

To also pick up **newly added** skills (a pull alone won't link a brand-new
skill directory) and prune links to removed ones — pull and re-link at once:

```sh
./scripts/update.sh                  # show what would change, fast-forward (local edits set aside, never a conflict to resolve), then re-link
./scripts/install.sh --update        # the same thing — update.sh is a thin alias
```

Before anything moves, it prints how many commits are coming, both versions, how many skill, command,
hook and script files change, and the `git diff` command that shows them. When hooks or scripts change
it names each file and **asks first**, because those run on your machine; answering no leaves the
checkout as it was. `--yes`, or a run with no terminal, prints the same lines and carries on. It then
moves to exactly the commit it showed, even if a newer one was published meanwhile.

It's idempotent: re-running only links what's new and prunes what's gone, and
never replaces a skill-named entry it did not install (`--copy` snapshots don't auto-update —
re-run to refresh). *Its own* means a link into this checkout or another clone of the library,
a dangling link, or a copy carrying the `.sota-skill` marker the installer writes into each copied
skill (or, for a copy made before the marker, a stamped folder and a matching `name:`). Anything
else with a skill's name, such as your own `sota/` directory, is kept and reported, and a
non-interactive run or `--yes` keeps it. Interactively it asks first, default no: a link is
replaced without touching its target, a real directory is moved aside to
`~/.local/share/sota-skills/replaced/`, never deleted. A copy is refreshed by building the new one
beside it and swapping, so a failed refresh leaves the previous copy in place, and the next
run clears what an interrupted one left behind. With always-on routing enabled, a re-run also **refreshes
the managed routing directive and reminder hook in place** when their wording
changes upstream — prompting first, backing up, touching only the managed
block; a hook you customized is left untouched. Before it asks anything, a re-run
verifies every piece (the directive matches this checkout's, each hook runs the exact
command it would write and that script exists; a hook naming the same script through a
symlinked path, such as `~/Github` → `/Volumes/x/Github`, counts as that command): when all of them hold it asks nothing and
prints one ✓ line per piece (`+` without colour), and a hook still pointing at a moved checkout is offered a
repoint. A `git pull` alone never
rewrites the block: `scripts/verify-setup.sh` check 2e reports one that is older
than your checkout, and `scripts/install.sh --print-routing-block` prints the
current text without changing anything.

**What an update does *not* refresh: the gates in your own repos.** `update.sh`
re-links skills and re-syncs this checkout's own hooks; it never reaches a repo you
ran [`init-gates.sh`](SETUP-OPTIONAL.md#enforcing-the-gates) in, so those gates stay at the release
that generated them. Re-run `init-gates.sh` there — it rewrites only its own managed
block, so it is safe to repeat. This matters most for **hook types**: pre-commit
writes `.git/hooks/<type>` at install time, so a config that *gains* a
`pre-push` stage installs nothing on its own and the new gate silently never runs
(verified on pre-commit 4.6.0). `verify-setup.sh` check **9a** reports exactly that —
a declared stage with no hook file — which check 9 cannot see, because a different
hook being present makes it read "installed".

### Pin a version, and review a change before you take it

This library tells your agent what to do and runs hooks on your machine, so an update is a change
to both. By default a clone follows `main` and a plugin follows releases. To decide yourself:

```sh
cd /path/to/SOTA-skills
git fetch --tags
git diff HEAD <release-tag> -- skills commands hooks scripts   # read what would change
git checkout <commit>                                          # pin: linked skills follow at once
./scripts/install.sh                                           # link added skills, drop removed ones
```

Pin the **commit** (`git rev-parse '<release-tag>^{commit}'`): a tag can be moved, and this
repository's tags and commits are not signed. A pinned checkout is on no branch, so `update.sh`
refuses it: repeat the steps above, or `git switch main` to follow `main` again.

For the plugin, pin the marketplace to a release tag:
`/plugin marketplace add martinholovsky/SOTA-skills#<release-tag>`
([Claude Code docs](https://code.claude.com/docs/en/discover-plugins), read 2026-12-23). A branch or
tag is the finest pin that command takes, so for a commit use the clone.

### Uninstalling

**Plugin:** `/plugin marketplace remove sota-skills` removes the marketplace and uninstalls its
plugin.

**Clone:** see what would go, then remove it:

```sh
./scripts/uninstall.sh          # lists what it would remove, changes nothing
./scripts/uninstall.sh --yes    # removes it
```

It takes out the links into this checkout, the commands written as skills, the marked blocks in
each agent's instruction file, our hooks, status line and field-report setting in
`~/.claude/settings.json`, and our MCP server entries. Every file it edits keeps a copy beside it,
`NAME.before-uninstall`. It leaves your own skills, hooks and text, `--copy` snapshots,
`skillListingBudgetFraction` (your other skills use it too), field reports in
`~/.local/share/sota-skills/`, and the checkout, which you can then delete. **Run it before you
delete the checkout**: it finds its own entries by that path. An install made with
`--project DIR` is links in `DIR/.claude/skills`: delete those by hand.

### The skill listing budget — raise it, or most of these descriptions never reach the model

Claude Code reserves a per-turn character budget for the skill listing and computes it as
`(context tokens x 4) x skillListingBudgetFraction`, where the fraction **defaults to
0.01**. On a 200k-context model that is **8,000 characters** for *every* skill you have
installed, from every source. This library's 42 descriptions are about **38,240** of it —
and the budget is shared, so what matters is your machine's total. On the machine this was
found on, the engine counted **65 skills / 47,324 characters** against an 8,000 budget: our
42 plus 23 built-in skills that are compiled into the binary and invisible to any script.

Over budget, entries are **ranked by recent usage** and the ones that do not fit are
rendered as a bare `- name` with **no description at all** — so they carry no trigger
vocabulary and cannot be auto-selected on what they do. It is not a tail-trim: it is
all-or-nothing per skill. A skill you have **never used ranks zero and is dropped first**,
which is a discovery ratchet — invisible because unused, unused because invisible.

*Measured 2026-09-11 by reading the shipped `claude` binary (2.1.268), not inferred from
behaviour, and confirmed live: roughly 20 of these 42 skills were listed name-only in the
session that found it.*

**Claude Code does notice — and tells nobody.** Forcing the condition and reading the log it
wrote gives `[WARN] Skill listing over budget: 65 skills, 47324 chars > 8000 budget —
descriptions will be truncated.` That line goes to `~/.claude/debug/` and appears nowhere
else, which is exactly why a whole session can run on a crippled listing unnoticed.
*Since then (code.claude.com/docs/en/skills, re-read 2026-10-20):* the docs name two places to
look in a session. `/doctor` estimates the listing's context cost and its biggest
contributors. The Skills row in `/context` reports the listing's size **after** the budget is
applied, so it matches what the model receives (before v2.1.196 it counted every description
in full). The docs also say the over-budget warning is written to the debug log; they do not
say whether `/doctor` shows it. Not re-measured here.

**Why it still works anyway, and what actually breaks.** The `sota` router is used every
session, so it ranks near the top and keeps its description — and a name-only skill is
still **invocable by name**, which is exactly what the router's routing table does. That is
why always-on routing below is the recommended path and not a nicety: it is the mitigation.
What is genuinely lost is *direct* auto-selection of a domain skill when the router has not
fired, which is most likely for the skills you have never used.

**`scripts/install.sh` offers to fix this**, on install and on `--update`, in the same
shape as everything else it touches.
- **It measures what the listing actually holds**, not what the installer just linked:
  personal skills, your account's synced claude.ai skills, every *enabled* plugin, and the
  project's own. `scripts/skill-listing-sources.sh` does this for all three checks
  (installer, `verify-setup.sh`, the plugin hook). It adds 25% for the built-in skills,
  which are compiled in and not on disk.
- **It sizes the budget for the context window you actually run.** The budget scales with
  the window, and 1M context gives five times the budget of 200K. Only a live session
  knows the window exactly, so the checks use, in order:
  - the window `scripts/statusline.sh` last **observed**, which it records;
  - `CLAUDE_CODE_DISABLE_1M_CONTEXT=1`, which forces 200K;
  - a `[1m]` model setting.

  Otherwise the window is **unknown** and 200K is assumed. The model name alone can't rule
  1M out, because several current models run 1M natively with no suffix.
- **When it fits, it does nothing and says so.** When it doesn't, it asks before writing,
  backs the file up, writes *through* a symlink so dotfiles stay in charge, and never
  lowers a value you already set. For this library's skills alone that is about
  **0.07** at 200K, or **0.02** at a known 1M window (measured at 42 skills).
- **It warns if the library is installed twice** (a clone *and* the plugin). Every skill is
  then listed twice, and the fix is to remove one copy, not to raise the budget.

To set it by hand instead, in `~/.claude/settings.json`:

```json
{ "skillListingBudgetFraction": 0.07 }
```

Be aware of what you are buying: the listing is sent **every turn**, so this reserves ~7% of
the context window for it. `skillListingMaxDescChars` (default 1536) is a separate per-skill
cap — no description here exceeds it, so it does not apply.

**Plugin users get told, because a plugin cannot fix this itself.** Verified against the
2.1.268 binary: the settings precedence is
`["userSettings","projectSettings","localSettings","flagSettings","policySettings"]` — there
is **no plugin scope** — and a plugin contributes skills, hooks, agents, commands and MCP
servers only. So the plugin ships a `SessionStart` hook
(`scripts/plugin-budget-check.sh`). It measures the same sources as the installer and
compares them against the budget at your session's window; a `[1m]` model in the hook's
input counts as proof of 1M. It **says so with the numbers, the window it assumed and the
exact setting** when they do not fit, and separately when the library is installed twice. It does not write your settings: that reserves a share of every context window, so it is
your call. It speaks once per (size, fraction) pair — silent once fixed, and audible again if
you install more skills.

**To check your own install:** `scripts/verify-setup.sh` reports it as check **1b**, with the
arithmetic, the per-source breakdown and the window it used, and a double install as **1g**. By hand: look at the skill
list Claude is given and count entries that are a bare name with no text after the colon.
Any such skill is installed, correct, and unreachable except by name. (Check **1**, whether every
skill is reachable at all, reads a plugin-only install through the same lister since v1.58.0;
before, its directory walk stopped three levels short of a plugin's skills and read FAIL.)

### Always-on routing (recommended)

Skill descriptions are matched per prompt, so routing is opt-in and depends on
how you phrase the request. To make the skills apply to **every** session
regardless of wording, pin the routing instruction where Claude Code always
sees it.

**The quick path:** `./scripts/install.sh` offers to set this up for you after
linking the skills — interactive and **dotfiles-aware**: it detects an existing
or symlinked `~/.claude/CLAUDE.md` / `settings.json`, **asks before touching
anything** (recommended answer pre-filled), backs up first, writes *through* a
symlink so dotfiles stay in charge, and uses managed markers so re-runs refresh
the managed block in place and never duplicate it. Use `--routing` to force,
`--no-routing` to skip, `--yes` for non-interactive. With no terminal and no
`--yes` (an AI agent running the installer) routing is **not** set up; the run
ends with a "Needs your decision" list that names it and every other skipped
offer with its command. Or wire the three layers by hand:

Three layers, strongest last:

**1. A stack profile.** Copy the template, fill in your stack, and symlink it
into `~/.claude/` so the router finds it in every project (not just this repo):

```sh
cp profiles/example.md.template profiles/<you>.md   # edit it — profiles/*.md is git-ignored
mkdir -p ~/.claude/profiles
ln -sfn "$(pwd)/profiles/<you>.md" ~/.claude/profiles/<you>.md
```

**2. A global directive.** `~/.claude/CLAUDE.md` is loaded into every session,
every project. Add a routing mandate so the skills apply without trigger words:

```md
# Global engineering directive

Always, on every answer: (1) **validate before you assert** — verify any claim
about code, system state, config, versions, or facts against a primary source
(read the file / run the command / fetch official docs) before answering or
proposing, and label anything unverified as such; (2) **keep docs current** —
when you change code/behavior/config, update the affected docs (README,
CHANGELOG, comments, runbooks, AGENTS.md) in the same change, unprompted.

For any task that builds, designs, refactors, debugs, reviews, or audits code —
in any language or repo — consult the `sota` router skill first, load the
matching `sota-*` skills, and apply their rules before acting. This holds even
when I never say "SOTA" or "audit". Treat `~/.claude/profiles/<you>.md` as the
BUILD default and AUDIT baseline, and stop-and-ask on security-relevant choices.
```

**3. (Optional) A per-prompt reminder.** A directive read many turns ago can
fade from a long context; a `UserPromptSubmit` hook in `~/.claude/settings.json`
re-injects it on every prompt. `install.sh --routing` writes exactly this, and
`--update` offers to refresh the wording when a release changes it. The `grep` before
`echo` skips background-task notifications, which reach this hook as prompts beginning
`<task-notification>` and are not a decision point; any other input prints the reminder:

```json
{
  "hooks": {
    "UserPromptSubmit": [
      { "hooks": [ { "type": "command",
        "command": "grep -qE 'prompt.:.<task-notification>' || echo 'sota standing rules (every answer): (1) VALIDATE — check any claim about code, system state, config, versions or facts against a primary source before asserting it, and label anything unverified. (2) KEEP DOCS CURRENT — update affected docs in the same change. (3) ROUTE BEFORE YOU ACT — if the turn touches code, a diff, a config or a build/CI file, invoke the sota skill FIRST and apply the matching sota-* skills. Reading a file counts. If you have already read code this session without routing, route now. Routing is per task SHAPE, not per session: if the work has changed shape since you last routed — different layer or language, or from building to verifying — route again. Treat ~/.claude/profiles as the stack baseline; stop and ask on security-relevant choices.'" } ] }
    ]
  }
}
```

Each rule is a **numbered imperative of equal weight**. That is not cosmetic: in
a real session where routing was the *third clause of a run-on sentence*, rules
(1) and (2) were obeyed every turn and the routing clause was dropped every turn
— same text, same repetition, opposite outcome. Rule (3)'s last sentence makes
the trigger **recoverable**: a long session often becomes a code task without any
single prompt saying so, and routing late beats not routing.

If you hand-edit the wording, keep the phrase **`sota-* skills`** in it — that is
the marker `install.sh` uses to recognise the hook as its own. Reword past it and
your hook stops receiving updates, and a later `--update` adds a second one
beside it instead of refreshing it.

No mechanism *in the skills* forces a model to run a skill — the three layers feed it
instructions it chooses to follow, making routing reliable, not phrasing-dependent.

#### Advisory vs enforced — read this before calling the library "only advisory"

That sentence is about the **skills**, and it is often read as "nothing here can enforce
anything". Three corrections, each re-checked 2026-10-02:

- **The host can enforce, and some of it ships here.** Claude Code hooks are not advice: a
  `Stop` hook can block the turn from ending, `PreToolUse` can deny or rewrite any tool call
  ([hooks docs](https://code.claude.com/docs/en/hooks)), and the
  [Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) exposes the same loop with
  hooks and permissions programmatically. **`scripts/verified-done-hook.py`** uses that: an
  opt-in Stop hook that refuses "done" on a changed tree until a verification command has
  passed on exactly that tree (router principle 6, enforced). **`scripts/completion-gate-hook.py`**,
  also opt-in, blocks once when the final message declines a security control and gives the
  request as the reason ("your spec didn't set a maximum, so I didn't add one"); its header
  states what its detector catches and misses (ROADMAP 96). **`scripts/zsh-equals-hook.py`**, on by
  default in the plugin, is a PreToolUse hook that refuses a zsh command carrying an unquoted `=word`, or a `set -- $scalar` zsh will not split, before it runs
  (`sota-shell-scripting` rules/06 §1), a reflex the written rule did not stop (the `=word` half only on Claude Code before 2.1.328, which fixed it). Since 2026-10-27 it also refuses a variable named `path` or `status`, a spaced literal expanded unquoted as arguments, `PIPESTATUS`/`BASH_REMATCH`, and a `git grep` escape the platform reads as a plain letter (rules/06 §2f); since 2026-11-15, `for x in $v` where `v` came from `$(…)` in the same command, which zsh loops over once, and an unquoted glob in a flag value (`--include=*.rs`), which zsh aborts with `no matches found`; since 2026-11-22, an unbraced `$name:` before a modifier letter (`git show $c:libs/x` lowercases `$c`), and since 2026-12-22, on macOS, a `sed` regex holding `\b`, `\<` or `\>`, which BSD sed reads as plain characters. The git hooks from
  `scripts/init-gates.sh` and CI are enforcement on every host, whatever the agent.
- **The router is not an always-on 43 KB blob.** Only each skill's frontmatter `description`
  is in every turn's listing; the router's body loads when the skill is invoked
  ([CONTEXT-MANAGEMENT](CONTEXT-MANAGEMENT.md#the-precondition-all-six-defenses-assume-measured-in-the-field-2026-08-05)).
- **The evals measure guidance, not an agent loop.** Every runner script in `evals/` is a
  chat-completion call with the rules in the prompt; no tools run and nothing the model writes
  is executed. So the lifts here are real for that condition. **The agent-loop condition is
  measured in a separate repo, [sota-agent-evals](https://github.com/martinholovsky/sota-agent-evals)**: Claude Agent SDK sessions with tools,
  scored by hidden tests in a no-network container with no model judge. Its v2 run (2026-10-02)
  was clean and read **not supported** on near-saturated cases. v3 (2026-10-08) hit the ceiling in every arm, and **its library arms never invoked a skill**: 0 of 166 library runs since v2. That arm installed skills without the routing layer `install.sh` adds. **v4 (2026-10-09) added it: 20/20 runs then invoked the library**, but the router is mostly where they stopped (3/20 went further, 0/20 read a rules file). Pass rates were at the ceiling in both arms ([v4 report](https://github.com/martinholovsky/sota-agent-evals/blob/main/reports/2026-10-09-v4/REPORT.md)). Later versions had room to move: naming the right rules files in the prompt helped, and the shipped default changed nothing measurable on fresh tasks ([all runs](../evals/results/RESULTS.md#2a-agent-loop-scored-by-hidden-tests-2026-10-02-to-2026-11-19))
  ([evals/README](../evals/README.md#what-the-evals-do-not-measure)).

What stays advisory is everything a hook cannot check mechanically: whether a rule was
*applied well*. The line is "can a program decide it from the tree or the tool log", not
"skills vs harness".

**With the hook in place, re-typing the same instruction adds nothing mechanically.**
Rule (1) is already prepended to every prompt you send, so "always validate your
claims" is a second copy of text the model has just received. What is *not*
redundant is naming the **technique** instead of the goal — "re-read the state,
don't trust your summary", "verify at the remote", "run it rather than reason about
it". The failure mode this library keeps finding is never *forgot to care*; it is
*checked the wrong artefact*, and only the specific phrasing redirects that.
Operating principle 7 is the generic form of it. (Reported from a session using the
library, 2026-08-18: an observation about mechanism, not a measured effect — nobody
can run the counterfactual.)
