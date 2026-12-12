# 17 — The toolchain a repository expects: declared, checked, kept current

Scope: the runtimes, compilers, build and gate tools and backing services a working copy of a
repository needs, written down once, checked by running it, and kept true as versions and
end-of-life dates move. Pinning *dependencies* is [rules/03](03-dependencies.md) §3.1; the reason a
runtime version needs its EOL date beside it is §3.9 there; a gate that cannot run is
[rules/09](09-gates-that-hold.md). This file is the per-repository list a new contributor, a CI
runner and an agent all start from. The library ships a checker for it:
`<library>/scripts/toolchain-check.py`.

## 17.1 One list, in the repository, checked by running it

Without one, the toolchain lives in three places that drift apart: a README paragraph, the CI
workflow and the heads of whoever set the machine up. A newcomer, or an agent in a fresh
session, finds the gap when a gate fails, or does not find it at all, because a hook that cannot
find its interpreter often exits 0. Measured in this library's own installer (2026-11-21): a
missing `python3` meant three hooks never installed, and the warnings were scattered through a
long run and read as noise. The installer now checks every tool once, up front.

- **Declare it as one table in a `## Toolchain` section of the agent file** (`AGENTS.md`), which
  every session reads ([`sota-docs-workflow` rules/01](../../sota-docs-workflow/rules/01-documentation-architecture.md) §7):

  ```markdown
  ## Toolchain

  Verified: 2026-12-12

  | Tool | Kind | Check | Expect | EOL | Pinned in | Needed by |
  |---|---|---|---|---|---|---|
  | Python | runtime | `python3 --version` | >=3.12 | 2028-10-31 (endoflife.date/python) | .python-version | tests, hooks |
  | gitleaks | tool | `gitleaks version` | >=8.18 | n/a | .pre-commit-config.yaml | pre-commit |
  | PostgreSQL | service | — | 16 | 2028-11-09 (endoflife.date/postgresql) | compose.yaml | integration tests |
  ```

  `Kind` is `runtime`, `tool` or `service`. `Check` is the command that prints the version (`—`
  for something not checkable from a shell, such as a service). `Expect` is `any`, a floor
  (`>=3.12`) or a release line (`16`).
- **A row a gate needs is part of the change that adds the gate.** Adding a hook that calls a new
  binary adds that binary's row in the same pull request; removing the last user of a tool
  removes its row.
- **The table is checked, not read.** `toolchain-check.py` runs each `Check`, compares the
  version with `Expect` and exits 1 on a missing tool or a version outside it. A table nobody
  runs is a README paragraph with columns.

## 17.2 The native pin file holds the version; the table points at it

Each ecosystem already has a file its own tools read. Put the version there, and name that file
in `Pinned in`; never keep a second copy of the number in prose.

- **Per language**: `.python-version` or `requires-python`; `.nvmrc`/`.node-version`, plus
  `engines` and `packageManager` in `package.json`; the `go` and `toolchain` lines in `go.mod`
  (the `go` command acts on them since Go 1.21, per go.dev/doc/toolchain); `rust-toolchain.toml`
  (rustup's override chain); `global.json` for the .NET SDK; `.java-version`; `.ruby-version`.
  **Many tools at once**: `mise.toml` or `.tool-versions` (mise reads both; asdf reads the second).
- **An advisory pin is a comment.** npm's own docs say `engines` "is advisory only and will only
  produce warnings" unless the user sets `engine-strict` (docs.npmjs.com, package.json, read
  2026-12-12). Set `engine-strict=true` in the project's `.npmrc`, or check the version in CI.
- **CI reads the same file.** The setup actions each take the pin file as an input:
  `python-version-file`, `node-version-file`, `go-version-file`, `java-version-file`, and
  `global-json-file` for .NET (each action's `action.yml`, read 2026-12-12). A version literal in a
  workflow beside a pin file is two sources of truth, and CI tests the one the developers do not use.
- The checker warns when a named pin file does not mention the expected version, and when a known
  pin file exists that no row names. Both are drift.

## 17.3 Every runtime row has a looked-up EOL date, and a past one is a decision with an expiry

The router's principle 1 asks for the EOL date beside every platform or runtime version, because a
version can be recalled with no felt uncertainty and an EOL date cannot ([rules/03](03-dependencies.md) §3.9).
The table is where that date lives for a repository.

- **The EOL cell holds one of three things**: a date with its source; `none published (<where you
  looked>, <date>)`; or `n/a` for a tool with no support policy. A runtime row needs one of the
  first two. `TODO` fails, and that is what `--scaffold` writes, so a drafted table cannot pass
  until someone looks the dates up.
- **A past EOL fails, unless the row records the decision**: `accepted until <date>: <reason>`.
  Keeping an old floor is often right. This library supports a Python 3.9 floor (EOL 2025-10-31)
  because the `/usr/bin/python3` on stock macOS is 3.9.6, and scripts that users run must work
  there. But that is a decision, and a decision with no expiry is one that nobody re-reads. When
  the date passes, the check fails again and the decision is taken again.
- **Within 90 days of an EOL date the checker warns**, early enough to plan the upgrade rather
  than discover it.

## 17.4 Kept current: a stale table fails, and something reads the pin files

Versions and EOL dates change with no diff in the repository, so only a date can show the table
has aged. This is the same reason the library dates its own re-verification sweep.

- **The `Verified: YYYY-MM-DD` line is the date the versions and EOL dates were last looked up.**
  The checker fails when it is more than 183 days old (`--max-age`). A row that changes when a pin
  is bumped does not move it. A look-up of every row does.
- **Something must update the pin files.** Renovate has `mise` and `asdf` managers that update
  those files (Renovate's manager docs, read 2026-12-12). Check that your updater reads the pin files
  you actually use: a pin that no bot reads ages silently, while the dependencies around it stay
  current.
- **When the check runs:**
  - at the start of a session (`/sota-resume`), so a missing tool is found before the work and
    not halfway through it;
  - in CI with `--no-run`, which checks the dates, acceptances and pin files without needing the
    tools;
  - in full wherever the tools are installed.

## 17.5 A missing tool is a question, and the checker runs nothing it was not built to run

- **A missing or out-of-range tool stops the work it is needed for.** Name it, give the install
  command from the tool's own docs, and ask the operator to install it or to approve a disposable
  container. Never install it unasked, never swap in a weaker check without saying so, and never
  report an unrun check as passed (the router's principle 6).
- **The table is repository content, and a cloned repository is not trusted.** A checker that ran
  each `Check` cell through a shell would let any repository run code on the reader's machine.
  `toolchain-check.py`:
  - runs only a bare program name found on `PATH`;
  - passes only version-query words (`--version`, `-version`, `-V`, `-v`, `version`, `--client`,
    `--short`);
  - uses no shell and gives each check a 10-second timeout.

  It refuses anything else, such as `python3 -c ...`, `./x` or `npm install x`, and does not run
  it. A home-grown checker needs the same property ([`sota-code-security` rules/01](../../sota-code-security/rules/01-input-injection.md) §3).

## Audit checklist

- [ ] **A declared toolchain exists and is checked by running it** (§17.1) — `python3 <library>/scripts/toolchain-check.py` from the repository root exits 0. No `## Toolchain` section = Low; Medium where a gate or hook skips silently when its tool is missing.
- [ ] **Versions live in native pin files that CI also reads** (§17.2) — `grep -rnE --include='*.yml' --include='*.yaml' -e '(python|node|go|java|dotnet)-version:[[:space:]]*"?[0-9]' .github/workflows` — each hit in a repository that also has a pin file for that runtime = Low (CI tests a version developers may not use); an `engines` field with no `engine-strict` and no CI version check = Info.
- [ ] **Every runtime row has a looked-up EOL date, and every past one carries an unexpired `accepted until`** (§17.3) — a runtime past EOL with no recorded decision = Medium; an acceptance with no date = Low.
- [ ] **The table is fresh and something updates its pins** (§17.4) — `Verified:` within 183 days, and an updater (Renovate, Dependabot or a scheduled job) configured for each pin file in use; a stale table, or a pin file no updater reads = Low.
- [ ] **A missing tool stops the work and is put to the operator, and the checker runs no repository-supplied code** (§17.5) — a check run through a shell, or with arbitrary arguments, from repository content = High (code execution on clone-and-check); a missing tool reported as a pass = Medium.
