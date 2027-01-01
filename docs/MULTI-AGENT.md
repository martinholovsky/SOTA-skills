# Using the library from other agents — where each one looks

`scripts/install.sh` is native to Claude Code, which reads `~/.claude/skills`. Most other
agents **do not document that directory**, so a default install may be invisible to them. A
field report (2026-09-29) found this on a Copilot CLI machine: the skills were installed,
`verify-setup.sh` passed, and Copilot saw none of them.

Every path below comes from the vendor's own documentation, **fetched 2026-09-29**, with
the URL and a verbatim quote kept in the intake entry (`docs/ADOPTION-LOG.md`, 2026-09-29).
These paths move. Re-check the linked page before relying on a row.

## The table

| agent | personal skills | global instructions | documents `~/.claude/skills`? |
|---|---|---|---|
| **Claude Code** | `~/.claude/skills` | `~/.claude/CLAUDE.md` | yes (native) |
| **GitHub Copilot CLI** | `~/.copilot/skills`, `~/.agents/skills` | `~/.copilot/copilot-instructions.md` (`COPILOT_HOME` replaces `~/.copilot`) | **no** — `.claude/skills` is project-level only |
| **Copilot in VS Code** | `~/.copilot/skills`, `~/.claude/skills`, `~/.agents/skills` | `~/.copilot/copilot-instructions.md` (Agent Host); `~/.claude/CLAUDE.md` (Local agent, `chat.useClaudeMdFile`) | yes |
| **OpenAI Codex CLI** | `$HOME/.agents/skills` (admin: `/etc/codex/skills`) | `~/.codex/AGENTS.override.md`, else `~/.codex/AGENTS.md` (`CODEX_HOME`) | **no** (not mentioned — undocumented, not tested) |
| **Cursor** | `~/.agents/skills`, `~/.cursor/skills`, plus `~/.claude/skills` and `~/.codex/skills` for compatibility | *User Rules* in Customize → Rules — a settings screen, **no documented file** | yes |
| **Gemini CLI** | `~/.gemini/skills`, `~/.agents/skills` | `~/.gemini/GEMINI.md` | **no** (not mentioned — undocumented, not tested) |
| **Antigravity 2.0 app / IDE** *(fetched 2026-10-06; skills 2026-12-26)* | `~/.gemini/config/skills` (legacy `~/.gemini/antigravity/skills`), then `~/.agents/skills` (documented since, not on the page on 2026-10-06) | `~/.gemini/GEMINI.md`, `~/.gemini/AGENTS.md`, `~/.gemini/config/{AGENTS,GEMINI}.md`, `~/.gemini/config/rules/*.md` | **no** |
| **Antigravity CLI** *(fetched 2026-10-06; skills 2026-12-26)* | `~/.gemini/antigravity-cli/skills`, then `~/.gemini/config/skills`, then `~/.agents/skills` (documented since, not on the page on 2026-10-06); also `~/.gemini/skills`, rank not tested | `~/.gemini/GEMINI.md`, `~/.gemini/AGENTS.md`, `~/.gemini/config/rules/*.md`, `~/.gemini/antigravity-cli/rules/*.md` | **no** |

Project-level equivalents: `.agents/skills` is read by all six non-Claude agents (Antigravity:
*"Antigravity defaults to .agents/skills"*; its workspace rules are `AGENTS.md`/`GEMINI.md` and
`.agents/rules/*.md`). Copilot
(CLI and VS Code) and Cursor also read `.claude/skills`, so `install.sh --project DIR` already
reaches them. Codex and Gemini do not.

Sources: [Copilot CLI skills](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) ·
[Copilot CLI instructions](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions) ·
[VS Code skills](https://code.visualstudio.com/docs/agent-customization/agent-skills) ·
[VS Code instructions](https://code.visualstudio.com/docs/agent-customization/custom-instructions) ·
[Codex skills](https://learn.chatgpt.com/docs/build-skills) ·
[Codex AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md) ·
[Cursor skills](https://cursor.com/docs/skills) · [Cursor rules](https://cursor.com/docs/rules) ·
[Gemini CLI skills](https://geminicli.com/docs/cli/skills/) ·
[Gemini CLI GEMINI.md](https://geminicli.com/docs/cli/gemini-md/) ·
[agentskills.io client guide](https://agentskills.io/client-implementation/adding-skills-support.md) ·
[Antigravity skills](https://antigravity.google/docs/skills) ·
[Antigravity rules](https://antigravity.google/docs/rules).
Gemini CLI's own page says it *"was replaced by Antigravity CLI on June 18th, 2026"* for unpaid
and Google One users, which makes Antigravity the more likely Google agent on a new machine.
Gemini CLI reads `AGENTS.md` only when configured to (`context.fileName`); `GEMINI.md` is its
default (gemini-cli `docs/cli/gemini-md.md`, fetched 2026-10-06).

## How much of a skill reaches the model

An agent may cut a skill before the model sees it. All 43 `SKILL.md` files here are over 8,000 bytes (8,286 to 56,642,
counted 2027-01-01), so the limits below matter.

- **Codex, a skill you name (`$sota`): the first 8,000 bytes only.** It shows you a warning, "exceeded the main prompt
  context limit and was truncated". In 34 of the 43 files the "Rules index" heading starts inside that part; the router's
  tables do not. The router now says near its top to open the file if the text stops early. **Safer: describe the task, or
  ask Codex to "read the sota skill's SKILL.md to the end"**.
- **Codex, a skill it picks itself:** it is told to open the file, read it completely and carry on to the end if a read
  is cut.
- **Codex, the list of skills:** 2% of the context window, or 8,000 characters when the window size is not known. Our
  descriptions total about 38,500 characters, so they can be shortened or dropped from the list.
- **Copilot CLI:** NVIDIA's SkillEvaluator says only the first 32 skills get a full description. **Not confirmed** in
  GitHub's documentation.

Codex: read in its source (openai/codex `cfbdbdcc`, 2026-12-28, `codex-rs/ext/skills/src/render.rs`, `host_prompt.rs` and
`catalog_prompt.rs`), not run. Limits like these move: check them again before you rely on one.

## What the installer does with it

- **Skills: `~/.agents/skills`, plus Antigravity's own directories.** `~/.agents/skills` is
  the personal path Copilot, Codex, Cursor and Gemini CLI all document. Antigravity now documents
  it too, but did not on 2026-10-06, so an older version may not read it: its own folders
  (`~/.gemini/config/skills`, `~/.gemini/antigravity-cli/skills`) are still linked, only
  when its home exists (`~/.gemini/config` or `~/.gemini/antigravity` for the app/IDE,
  `~/.gemini/antigravity-cli` for the CLI). A `--project` install needs nothing extra:
  Antigravity's workspace path is `.agents/skills`. `~/.copilot/skills` is deliberately *not* also written: VS
  Code reads `~/.copilot`, `~/.claude` **and** `~/.agents`, so a third copy of each skill
  would add nothing.
  - `--target all` links into `~/.claude/skills`, `~/.agents/skills` and each detected
    Antigravity skills directory.
  - `--target agents` links into `~/.agents/skills` alone.
  - `--target claude` keeps the old behaviour.
  - With no `--target`, the installer links Claude only. If it finds `~/.copilot`, `~/.codex`
    or `~/.gemini` (the agents that do not document `~/.claude/skills`, Antigravity among them), it **offers** the fan-out
    on an interactive run, or accepts it under `--yes`. A non-interactive run prints a
    one-line hint instead.
  - **Without Claude Code it is not an offer.** `scripts/claude-code-present.sh` looks for a
    `claude` command (on PATH, `~/.local/bin`, `~/.claude/local`; a cmux terminal's `cmux-cli-shims`
    wrapper does not count, since cmux adds it whether or not Claude Code is installed), Claude Code's session store
    (`~/.claude/projects`) and its config file (`.claude.json`); `~/.claude` itself is not evidence,
    since the installer creates it. When none is found and another agent is, a default or
    `--target agents` run links `~/.agents/skills` without asking and writes nothing Claude Code
    alone reads: no `~/.claude/skills` links, no `~/.claude/commands`, no `CLAUDE.md` directive, no
    hooks, no `settings.json`. Each skipped step prints one line. `SOTA_CLAUDE_CODE=1`,
    `--target claude|all` or `--project` write them anyway; no agent found at all keeps the old
    default. `verify-setup.sh` makes the same decision and reads Claude Code's rows (1, 1b, 1c, 1g,
    1i, 1j, 2, 2c–2g) as N/A with the reason. Measured 2026-12-09 in throwaway homes under bash 3.2 and
    5.3: Copilot only, Claude Code and Copilot, no agent, and the override.
- **Commands: written as skills for the other agents.** Claude Code runs the commands from
  `~/.claude/commands`, which no other agent reads. Copilot CLI runs a skill as `/skill-name`
  ("Adding agent skills for GitHub Copilot CLI", docs.github.com, read 2026-12-09), so wherever the
  installer links `~/.agents/skills` (and Antigravity's directories) it also writes each command as
  `<name>/SKILL.md`, rendered by `scripts/command-as-skill.sh`: the command's text with a `name`,
  which a skill requires and a command lacks. A `.sota-command` file marks the folders it wrote; a
  folder of the same name without it is left alone, with a warning. A plain `git pull` does not
  rewrite them, so `verify-setup.sh` check 1d renders each again and reports a stale copy. Each
  description begins "Only when the user types /<name>", because an agent also reads a skill's
  description to load it unasked and `/sota-auto` must not start that way; that is the model's
  reading, not a switch, and is unverified on every agent. Whether Copilot shows them in its
  command list, rather than running them when typed, is also unverified.
- **Directive: every agent that is installed.** With `--routing`, the managed routing block
  also goes into `copilot-instructions.md`, `~/.codex/AGENTS.md` and `~/.gemini/GEMINI.md`
  (read by both Gemini CLI and Antigravity), but only for an agent whose home directory exists.
  - The block ends with the router's **absolute path**: an agent that cannot load a skill by
    name is told which file to read. Agents with a skills loader ignore the line.
  - It follows the same contract as `CLAUDE.md`: a `.bak` before the first change, the block
    **appended** to your own content (never replacing it), and refreshed in place between the
    markers on later runs.
  - Cursor has no file to write, so the installer tells you to paste the block into User
    Rules.
  - It warns if a directive names the `sota` skill while `~/.agents/skills` — or a detected
    Antigravity skills directory — is empty, because such an instruction cannot be followed.
- **Hooks: Claude Code only, so under any other agent the rules guide and nothing is enforced.**
  The installer registers its hooks (the routing reminder, code-rules, action-rules, the memory
  guard and the zsh-equals hook) in `~/.claude/settings.json`, which only Claude Code reads.
  - **Copilot (CLI and VS Code) has hooks of its own and does not read that file.** GitHub's hooks
    reference lists `~/.copilot/hooks/*.json`, the `hooks` key of `~/.copilot/settings.json`, and in
    a repository `.github/hooks/*.json` and `.claude/settings*.json`, never the user-level
    `~/.claude/settings.json`. Seen 2026-12-03 in VS Code's `/hooks` view, on a machine with the
    library installed: **0 user hooks**, while a test folder's own `.claude/settings.json` and
    `.github/hooks/probe.json` were both listed.
  - **VS Code also runs no hook at all while `chat.useHooks` is off**, and an organization can lock
    it off; `/hooks` then marks every hook "Won't run". Turning it on lets every repository you open
    run its own hooks, so it is your decision, not the installer's. `chat.useClaudeHooks` is no way
    around a lock: it configures the deprecated Local harness, not the Copilot one (VS Code's hooks
    page, read through a summary, so treat that detail as unverified).
  - **Whether the library's scripts work under Copilot: measured once, on macOS (the runs below).**
    Registered in a project's `.claude/settings.json`, Copilot CLI gave them Claude's fields, and
    their refusals took effect; their added context did not reach the model. Copilot's camelCase events send
    `toolName` and `toolArgs` (documented as a JSON string; Copilot CLI on macOS sent an object on
    2026-12-10) with tool names such as `bash`; its PascalCase aliases
    send Claude-style `tool_name` and `tool_input`. VS Code warns that sharing a hook location "does
    not establish runtime compatibility". The library's scripts read only Claude's fields and answer
    in Claude's format or by exit code 2, so registered under the camelCase events (`.github/hooks`) they do nothing at all.
    **Measure it on your machine:** `python3 scripts/copilot-hook-check.py` builds a throwaway folder
    with probe hooks in both formats and one real library hook (the zsh-equals hook), runs one
    non-interactive Copilot CLI session there (`--trust-folder` for that folder and run only;
    managed policy still applies), and reports which hooks ran, the fields they received, and
    whether an exit-2 refusal, a Claude-format deny and a Copilot-format deny each took effect, and
    whether context added at the prompt and after a tool reached the model, in each format. The
    prompt-time pair is the open question: GitHub's hooks reference lists no added context for
    `userPromptSubmitted`, while `copilot help hooks` was quoted in a field report as saying it is
    honoured, and the routing hook depends on it. It is written to run on Windows too: each Copilot-format probe
    carries a `powershell` command beside `bash`, and every command is written to read the same in
    PowerShell, cmd.exe and bash (checked as strings by its self-test; not yet run on Windows). For
    VS Code: `--prepare DIR`, then `--analyze DIR`. Where Copilot CLI is installed, `install.sh`
    offers to run it, once and default no, never under `--yes` or without a terminal (it costs one
    Copilot request and starts an agent pre-approved to run `echo` and to redirect its output into files, which Copilot cannot scope to the folder), and keeps
    the answer in `~/.local/share/sota-skills/copilot-hook-check`. No Copilot registration ships until that has
    been run where hooks may run (deferred in [ADOPTION-LOG.md](ADOPTION-LOG.md), 2026-12-03 entry;
    a 2026-12-04 report ran its own PowerShell hooks under Copilot CLI on Windows, which shows hooks
    run there but is not this measurement). **First run on macOS, 2026-12-10, one session,
    Copilot CLI with Claude Code also installed:** the project's `.claude/settings.json` hooks ran
    as well as `.github/hooks/`; the Claude-format pre-tool hook received Claude's fields
    (`tool_name` `Bash`, `tool_input`, `hook_event_name`) and the Copilot one camelCase (`toolName`
    `bash`, `toolArgs`). The Copilot-format prompt hook's context reached the model and the
    Claude-format one's did not. The control command was refused by Copilot itself after both
    hooks allowed it, so the refusal rows are still unmeasured and nothing is registered for
    Copilot yet. Cause, measured the same day by hand in that folder: `--allow-tool shell` does not
    cover a redirect, which Copilot treats as a file write; the same command with `--allow-tool write`
    added ran and wrote its file. The check now passes `shell(echo)` and `write`. **Second run, same
    day, with those permissions (one session):** a Claude-format JSON deny and a Copilot-format JSON
    deny both took effect; Copilot-format context reached the model at prompt time and after a tool,
    Claude-format context at neither. The library hook's row read "NO, it ran", but the model had
    run its command as `echo "=== sota-probe"`, quoted, which the hook rightly allows (replayed
    offline: exit 0), so that row measured nothing. The check now has an exit-2 command with nothing
    to rewrite and reports a rewritten command as not measured. **Third run, same day (one
    session, read back with `--analyze` after a `toolArgs` parsing fix):** every refusal took
    effect, namely the library's zsh-equals hook by exit 2 on its unrewritten command, a probe's
    exit 2, a Claude-format JSON deny and a Copilot-format JSON deny. Copilot-format context reached
    the model at prompt time and after a tool; Claude-format context reached it at neither. So a
    library hook that **refuses** works under Copilot CLI as registered for Claude Code, and one that
    **adds context** (code-rules, the routing hook) does not. Copilot sent `toolArgs` as an object,
    not the documented JSON string. All of it measured in a project's `.claude/settings.json`;
    whether Copilot reads `~/.claude/settings.json` is not. **One answer for both agents, Claude
    Code's half measured 2026-12-10** (Claude Code 2.1.341, three `claude -p` sessions, one per
    shape): a hook printing Claude's `hookSpecificOutput.additionalContext` **and** a top-level
    `additionalContext` reached the model at prompt time, before a tool and after it, the same as
    Claude's format alone. The extra key only logs `[DEBUG] Hook JSON output had unrecognized keys
    (ignored): additionalContext` once per call. A top-level key alone reached the model at none of
    the three. **Copilot's half, measured 2027-01-01** (Copilot CLI 1.0.129, macOS 27.3.1, one session):
    the same double answer reached the model at all three points, Claude's format alone at neither
    of the two tested (prompt time, after a tool), and every refusal took effect. So one answer serves both agents. **Since
    2027-01-01 the three hooks that add notes as JSON print it**: code-rules, action-rules and the opt-in skill-depth
    hook (Claude Code 2.1.358 delivered each code-rules and action-rules note once). That alone does
    not make them act under Copilot: a project has to register them. **Second run, same day and version:**
    Copilot sent a new file to a Claude-format hook as tool `Write` with `path` and `file_text`, so
    code-rules started and stayed silent; it reads those names since then (tested with the recorded
    names, not run again under Copilot). Plain text at prompt time did not reach the model, so the
    routing reminder would add nothing there; it stays plain text, because `--routing` already writes
    the instructions into `copilot-instructions.md`. **Third run, same day and version:** the
    note for a new file reached the model. A changed file arrived as tool `Edit` with `path`, `old_str`
    and `new_str`; the check said yes there too, but the hook could not read `new_str`, so what it
    sent was most likely its general language note (inferred from a replay; the run kept no text). It reads `new_str` since then, and the check
    now counts only a note that names the rule for the written line (tested with the recorded names,
    not run again under Copilot). Windows is not measured.
  - **Antigravity has lifecycle hooks too** (`hooks.json`; its bundled
    `agy-customizations/docs/hooks.md`, read 2026-10-12): `PreInvocation` can inject an
    `ephemeralMessage`, but before **every model call**, not once per prompt; `PreToolUse` can
    allow, deny or rewrite a tool call; `PostToolUse`, `PostInvocation` and `Stop` also exist. Its
    documented `PostToolUse` receives no tool name or arguments and returns `{}`, so the
    code-rules hook cannot be ported to it as written.
  - None is installed for any agent but Claude Code, so for them the directive is the only
    always-on layer the installer sets up.
- **Skill descriptions may not all reach another agent.** Row 1b measures Claude Code's listing
  budget. Copilot in VS Code documents no overall limit, yet in two sessions on 2026-12-03 it gave
  descriptions for the first 30 skills (up to `sota-privacy-compliance`) and names only for the
  other 13, `sota-python`, `sota-testing` and `sota-secrets-management` among them. A name-only
  skill is still reachable through the router's table, which is one more reason to load the router.
  To see your own: ask a fresh session to list its skills, and say which came with a description.
- **Check it:** `scripts/verify-setup.sh` reports four rows:
  - **1e** — skills are live links, not copies.
  - **1f** — each detected agent reaches `~/.agents/skills`, compared against the checkout's
    count, and each detected Antigravity surface finds the router under its own path.
  - **2b** — each detected agent's global file carries the directive.
  - **2h** — where Copilot Chat is installed in VS Code: whether the library's hooks are
    registered where Copilot reads them, and the value of `chat.useHooks` in your settings. A lock
    set by your organization is not visible in those files, so it points you at `/hooks`.

  All four report PARTIAL, never FAIL. Another agent being installed is not evidence that
  you want the library in it.

## The optional MCP server

`scripts/sota-mcp-server.py` serves the library **read-only** over MCP (stdio, standard library
only): `list_skills` returns every skill's description so the agent's own model chooses,
`get_skill` and `get_rules_file` return the files, the files are also MCP resources, and the slash
commands (`commands/*.md`) are MCP prompts. It does not route, write, execute anything or open a connection, and
every request is a lookup in an index built at startup, so no path is ever built from request
input. Dual-era: it answers the 2026-07-28 protocol (`server/discover`, per-request `_meta`) and
the older `initialize` handshake.

Every agent below already loads the skills directly, so this is a second path, **offered, never
imposed**: `install.sh --mcp` registers it for each detected agent (backup first, existing
entries kept), an interactive install or `--update` offers it, and `verify-setup.sh` check **1h**
reports which agents have it, with the enable command where they do not. Formats, from vendor
docs fetched 2026-10-07:

| agent | file | entry under `mcpServers` (Codex: a TOML table) |
|---|---|---|
| Copilot CLI (and VS Code's portable file) | `~/.copilot/mcp-config.json` (`$COPILOT_HOME`) | `{"type":"local","command":"python3","args":[…],"tools":["*"]}` — `tools` is required |
| Codex | `~/.codex/config.toml` (`$CODEX_HOME`) | `[mcp_servers.sota-skills]` `command`/`args`, inside managed markers |
| Gemini CLI | `~/.gemini/settings.json` | `{"command":"python3","args":[…]}` |
| Antigravity | `~/.gemini/config/mcp_config.json` | `{"command":"python3","args":[…]}` |
| Cursor | `~/.cursor/mcp.json` | `{"type":"stdio","command":"python3","args":[…]}` |

Claude Code is not offered it: it reads the skills natively. Tested: a stdio test suite
(`scripts/test-mcp-server.py`, in CI, mutation-checked) and a real client — Claude Code connected
in the modern era and fetched a rules file; that run is also what found a missing required field
(`cacheScope`) the suite had not asserted. Not run against the other five clients.

The installer never edits a Codex `config.toml` it cannot edit safely. It leaves the file
unchanged, with a warning, when the start marker has no end marker: stripping that block would
run to the end of the file and delete every table after it. It also leaves the file unchanged
when a `[mcp_servers.sota-skills]` table already exists outside the markers, for example from
`codex mcp add`, because a second copy would be a duplicate table that TOML forbids. The server
path is TOML-escaped. The test suite counts one reply per request and pins its total, so a
server that silently drops a request fails it (2026-10-07 audit).

## Windows: a copy that looks like a link

Git Bash and MSYS2 do **not** fail `ln -s` when Windows refuses a symlink. They copy and
exit 0: MSYS2's default is `winsymlinks:deepcopy`
([msys2.org/docs/symlinks](https://www.msys2.org/docs/symlinks/)), and Git for Windows
says *"the ln -s command in Git Bash does not create symbolic links. Instead, it creates
copies"* ([gitforwindows.org/symbolic-links](https://gitforwindows.org/symbolic-links)). Without Developer Mode or Administrator rights, the default
install was therefore a **snapshot that `git pull` never reaches**, and nothing said so.

The installer now does three things:
- It sets `MSYS=winsymlinks:nativestrict`. MSYS2 documents this as enabling native
  symlinks. In **Git Bash** it does, for an elevated administrator: measured 2026-10-22 on
  Windows 11 with Git for Windows 2.56, a real link that `-L` sees, and 43 of 43 skills
  linked. For a user without the symlink privilege it is **not verified**.
- It probes once, asserting `-L` on the result rather than trusting the exit status.
- When no link results, it copies **on purpose** with a warning to re-run after every pull.

`verify-setup.sh` check 1e catches an install copied earlier.

**Check 1i, on Windows only (Git Bash, MSYS2 or Cygwin),** reports what stops the hooks there while
every other row passes. Every library hook starts through `python3`, and rows 2c, 2d, 2f and 2g
only ask whether a `python3` is on PATH. 1i runs it: a Python installed only as `python` or `py`
leaves no `python3`, and an App Execution Alias in `…\WindowsApps` with no Python behind it is found
and runs nothing. It also reads each hook script's first line for a carriage return (a copy that
bypassed git, so `.gitattributes` never kept it LF), and notes, for contributors, tracked links
(`CLAUDE.md`, `GEMINI.md`) checked out as text files because `core.symlinks` is off. Tested on macOS
with `SOTA_VERIFY_OS` standing in for `uname -s`; not yet run on a Windows machine.

**A copy now says which release it is.** Every copied skills directory gets a `.sota-install`
stamp (version, commit, source checkout). Before this, nothing could tell a stale copy from a
current one: the update reminder read the *checkout's* `VERSION`, so after a `git pull` it
reported the new release while the copy still served the old guidance. Now:
- the session-start reminder (`scripts/update-reminder.sh`, installed with always-on routing)
  compares each stamp with the checkout and, while they differ, names the copy, both versions and
  the re-install command — on every session, not on a timer, and with no network request;
- check 1e adds the same comparison (`STALE: … a copy of X, checkout is Y`);
- switching back to links removes the stamp.

A deliberate `--copy` is a pin, so the installer does not offer the reminder hook for it; the
forced copy on a machine without symlinks keeps the offer.

**Not done: directory junctions.** Git for Windows documents that *"Directory junctions can be
created by non-administrator users by default"*, which would make the copy unnecessary. How a
junction behaves under Git Bash (`-L`, `readlink`, this installer's pruning) cannot be checked
without a Windows machine, so it stays with the existing Windows deferral in
`docs/ADOPTION-LOG.md`.

**Unverified:** this path was tested on macOS with an `ln` shim that copies and exits 0, as
deepcopy does. It has **not** been run on a real Windows machine.

## Not verified — do not rely on these

- **Symlinked skill folders.** Only Codex documents following them (*"Codex supports
  symlinked skill folders and follows the symlink target"*). **Antigravity CLI follows them
  in practice**, though its docs are silent: run 2026-10-12 with all 43 skills symlinked into
  `~/.gemini/antigravity-cli/skills`, `agy -p` listed exactly the checkout's 43 names, with a
  built-in skill as the control. The 2.0 app and IDE (`~/.gemini/config/skills`) were not run.
  The Copilot, VS Code, Cursor and Gemini pages never mention symlinks, which is an absence,
  not a guarantee.
- **Duplicate skill names.** **Antigravity CLI lists each name once**: `agy` 1.5.25, 2026-12-26, with
  the 51 SOTA entries in all three folders the installer links. Three `agy -p` runs each counted 51,
  not 153, and temporary skills with a different marker per folder showed which copy wins:
  `~/.gemini/antigravity-cli/skills`, then `~/.gemini/config/skills`, then `~/.agents/skills`. The
  2.0 app and IDE were not run. An agent that reads both `~/.claude/skills` and
  `~/.agents/skills` (VS Code, Cursor) sees each skill twice under `--target all`. Gemini
  documents a precedence rule (*"the `.agents/skills/` alias takes precedence"*), and Antigravity
  documents that `~/.gemini/config/skills` "takes precedence over `~/.agents/skills/`"; for the
  others the behaviour is undocumented.
- **`COPILOT_HOME` and skills.** The Copilot CLI page says the variable moves *both
  user-level instruction locations*. It does not say whether the skills directory moves
  with it.
- **The 2.0 app's MCP file.** Antigravity's docs give `~/.gemini/config/mcp_config.json` for the IDE and
  the CLI; the 2.0 app's tab describes only its Settings UI.
- **Antigravity detection.** A `~/.gemini/config` directory is taken to mean the Antigravity
  2.0 app or IDE is installed. Its docs name that path; whether anything else creates it is not
  known. Following **symlinked** skill folders is undocumented; the CLI was observed to follow
  them (above), the 2.0 app and IDE were not checked.
- **Windows home.** No vendor page gives a `%USERPROFILE%` form of these paths; `~` is
  assumed to mean the user's home folder there.
