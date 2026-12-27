# SOTA Engineering Skills

<p align="center">
  <a href="https://github.com/martinholovsky/SOTA-skills/releases"><img src="https://img.shields.io/github/v/release/martinholovsky/SOTA-skills?color=2fa45f&label=release" alt="Latest release"></a>
  <a href="docs/LOCAL-CI.md"><img src="https://img.shields.io/badge/CI-run%20locally-2fa45f" alt="CI: run locally, posted as commit statuses"></a>
  <img src="https://img.shields.io/badge/skills-43-2fa45f" alt="43 skills">
  <img src="https://img.shields.io/badge/modes-BUILD%20%2B%20AUDIT-2fa45f" alt="BUILD + AUDIT">
  <a href="#license"><img src="https://img.shields.io/badge/license-CC%20BY%204.0%20%2B%20Apache--2.0-blue" alt="License: CC BY 4.0 (content) + Apache-2.0 (code)"></a>
</p>

<p align="center">
  <img src="assets/social-preview.png" alt="SOTA Engineering Skills — 40+ Claude Code skills to build and audit software at state-of-the-art practices" width="100%">
</p>

**Make your AI coding assistant build and audit like your most senior engineer.** SOTA-skills is
a library of engineering rules that your assistant (Claude Code, Codex, Gemini CLI and others)
reads while it works: only the rules a task needs, checked again before it says it is done. In Claude
Code a short reminder to use them is repeated on every prompt.

<img src="assets/how-it-works.png" alt="How it works: a plain prompt is routed automatically — the sota router maps the task to skills, only the matching rules files load, and the rules are applied in BUILD or AUDIT mode; a return path shows the routing directive re-stated on every prompt so the rules survive a long session" width="100%">

- **Why it matters.** Assistants write code that works and quietly leave things out: tests, rate
  limits, input validation, logging, TLS settings.
- **What we measured.** With the rules pasted into one prompt, best-practice coverage on 7 Python
  build tasks rose from **~59% to ~98%**, judged by a model reading the code. It rose on all six models
  tried, from three labs. Asking for "production-complete code" without the library got to 86%.
  **In a working agent, scored by running hidden tests, the gain is not proven:** on 20 fresh tasks the default setup
  scored the same with and without its routing table and code hook (0.667), at 38% more cost. Naming the right rules
  files in the prompt did help on an earlier set (0.698 to 0.868)
  ([every measured number](evals/results/RESULTS.md)).
- **What is in it.** **43 skills (352 files, ~96k lines)** across security, architecture, APIs,
  databases, testing and operations, plus ten language skills (Rust, Go, C/C++, Java/Kotlin,
  Python, JS/TS, C#/.NET, PHP, Ruby, Swift). Each can **build** new code or **audit** existing code. Fast-moving facts are checked against primary sources at each full
  sweep (the `LAST-VERIFIED` stamp).
- **What it costs.** Free to use. Two commands to install; nothing to run in production. It adds
  rules to the assistant's context, loaded per task rather than all at once.
- **Status.** Actively maintained, released often (see the release badge), with every change
  gated by checks that are themselves tested ([what is enforced](docs/CONVENTIONS-LEDGER.md)).
  Native on Claude Code; other agents get the skills but not the per-turn reminder, and no lift
  has been measured through them yet ([per-agent detail](docs/MULTI-AGENT.md)).

## Quick start

Install as a Claude Code plugin:

```text
/plugin marketplace add martinholovsky/SOTA-skills
/plugin install sota-skills@sota-skills
```

Or clone it and run the installer. Both give you the same skills, slash commands and hooks (the
per-prompt routing reminder, the code-rules hook and the shell-command guards): on by default in the
plugin, offered by the installer. The clone also
offers a global routing directive in `~/.claude/CLAUDE.md`, the status line, skills for other agents,
a read-only MCP server and `verify-setup.sh`, and lets you read, change or pin a local copy:

```sh
git clone https://github.com/martinholovsky/SOTA-skills && cd SOTA-skills
./scripts/install.sh                 # all projects: ~/.claude/skills
./scripts/install.sh --target all    # also Codex, Copilot, Cursor, Gemini CLI, Antigravity
```

Then ask in plain language. The right skills load on their own:

```text
Design a multi-tenant invoicing service.
Run a full audit of this repo — severity, effort, and fix on every finding.
```

Every install option, updating, and the always-on routing hook: [`docs/INSTALL.md`](docs/INSTALL.md).

## Slash commands

Eight commands, available in any project once installed:

| Command | When | What it does |
|---|---|---|
| `/sota-init` | a new repository, or one to tidy | adds what is missing (licence, secret scanning, gates, agent file), never overwrites, one revertable commit |
| `/sota-resume` | start of a session | finds the open work in trackers and `TODO`s, shows it, then does what you agree to |
| `/sota-auto` | unattended, e.g. overnight | the same, without waiting on you; queues anything irreversible and reports every decision |
| `/sota-close` | end of a session | corrects what proved wrong, records open items, re-derives every number, commits the evidence |
| `/sota-audit` | finished work, or code you did not write | audits it against the library, item by item, then fixes what you agree to |
| `/sota-deep-audit` | a milestone or go/no-go | the heavy audit: threat model, independent agents, every serious finding challenged by a second one |
| `/sota-deep-review` | a major release or a change of direction | asks the hard questions only this project raises, checks its own answers, then proposes changes one at a time for your yes or no |
| `/sota-report` | end of a session | writes a private report on where the guidance failed, for this library to fix |

Each in full, with example prompts: [`docs/USING.md`](docs/USING.md).

## Where to go next

| You want to… | Read |
|---|---|
| decide whether it is worth adopting | [what it does for you](docs/WHAT-IT-DOES.md) · [measured results](evals/results/RESULTS.md) · [why it works](docs/WHY-IT-WORKS.md) |
| start from zero, in ten minutes | [beginner's guide](docs/GETTING-STARTED.md) |
| install, update, or make it apply to every prompt | [`docs/INSTALL.md`](docs/INSTALL.md) |
| use it day to day, or tell us where it failed | [`docs/USING.md`](docs/USING.md) |
| see every skill and what it covers | [`docs/SKILLS.md`](docs/SKILLS.md) |
| see the standards it applies and the defects its audit hunts | [`docs/PRACTICES.md`](docs/PRACTICES.md) |
| add gates, other agents, a status line, or plugin extras | [`docs/SETUP-OPTIONAL.md`](docs/SETUP-OPTIONAL.md) |
| understand how it is built, or contribute | [`docs/HOW-IT-IS-BUILT.md`](docs/HOW-IT-IS-BUILT.md) · [CONTRIBUTING.md](CONTRIBUTING.md) |
| find a document (AI agents start at AGENTS.md) | [docs index](docs/README.md) · [AGENTS.md](AGENTS.md) |
| see what is planned | [roadmap](docs/ROADMAP.md) |

**Found a gap?** The library has no telemetry, so a wrong or missing rule stays wrong until
someone says so: [open an issue](https://github.com/martinholovsky/SOTA-skills/issues/new/choose),
or run `/sota-report` at the end of a session. Security-sensitive guidance goes to a
[private advisory](SECURITY.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md): keep skills generic, verify fast-moving claims against
primary sources, and keep each **skill** file (`skills/**`) at 500 lines or fewer.
**45 invariants** enforce this in `scripts/check-invariants.sh` (pre-commit and CI; one line
each in [docs/INVARIANTS.md](docs/INVARIANTS.md)). The full list of what they cover:
[`docs/HOW-IT-IS-BUILT.md`](docs/HOW-IT-IS-BUILT.md#contributing-in-detail).

## License

© 2026 Martin Holovsky. Two licences, split by what the file is:

- **Content** — skills, rules, docs, eval cases and everything else not listed below — is
  [CC BY 4.0](LICENSE), Creative Commons Attribution 4.0 International. Use, adapt, and share
  freely (including commercially); just give attribution: *"SOTA Engineering Skills by Martin
  Holovsky, CC BY 4.0."*
- **Code** — every `*.sh` and `*.py` file, `hooks/hooks.json` and `.github/workflows/*` — is
  [Apache-2.0](LICENSE-APACHE) (from 2026-10-02; earlier releases shipped it under CC BY 4.0).
  CC licences are not designed for software; Apache-2.0 adds the patent grant and the
  warranty disclaimer code needs.

`profiles/` holds personal stack profiles and is git-ignored except
`profiles/example.md.template` — copy that to `profiles/<you>.md` and edit it;
your real profile stays local and is never committed.
