# Threat Model: SOTA-skills, v01

Covers: b568a5a66dc4026eb18fae505c62143d7894cc12
Owner: the maintainer · Last full review: 2026-12-15 · Depth: light model (`/sota-audit` step 3),
reconstructed from code per `sota-threat-modeling` rules/06 · Methodology: STRIDE per boundary
crossing. No LINDDUN pass: the library collects no personal data. Transcripts and field reports
stay on the operator's machine (T5).

**This is the public half.** The repository is public, so this file lists the scope, the system
model, the assumptions and the threats that are **mitigated**. Open threats, accepted residuals
and their exploit paths sit in the maintainer's git-ignored `docs/threat-model.local.md`, keyed
by the same IDs. A T-number missing from §4 is tracked there (`sota-threat-modeling` rules/05 §1).

## 1. Scope and what failure costs

In scope: the Markdown skills an agent loads as instructions, the hook scripts that run on
users' machines, the installer and updater, the release path to the `plugin-dist` branch, the
GitHub workflows, local CI, and the maintainer's own workflow (intake, eval runners). Out of
scope: Claude Code and other host agents, GitHub itself, and the projects users apply the
library to.

What failure costs: the library steers how agents build and audit other people's software, so a
wrong or planted rule spreads to every installer's agent at its next `git pull` or plugin update.
Its hooks also run on those machines, with the user's privileges, on every tool call.

## 2. System model

```mermaid
flowchart LR
  subgraph Internet["Internet (untrusted)"]
    C[Contributor / fork PR]
    R[External repos, reports, web pages]
  end
  subgraph GH["GitHub (TB1)"]
    M[(main, protected)]
    T[(v* tags)]
    D[(plugin-dist branch)]
    WF[workflows]
  end
  subgraph Maint["Maintainer machine (TB5)"]
    A[maintainer's agent]
    LCI[local-ci.py + podman]
    K[(gh token, .env API key, denylist)]
  end
  subgraph User["User machine (TB2)"]
    I[install.sh / update.sh]
    S[(~/.claude skills, settings.json)]
    CC[Claude Code]
    H[hook scripts]
  end
  C -- PR --> M
  R -- intake, TB6 --> A
  A -- branch + PR --> M
  LCI -- reads PR head, posts statuses --> M
  T -- push --> WF -- ff push --> D
  M -- git pull --> I --> S
  D -- plugin update --> S
  S -- instructions, TB4 --> CC
  CC -- stdin JSON, TB3 --> H
```

| Entry point | Who reaches it | Checkpoint (evidence) | Runs with |
|---|---|---|---|
| Pull request | anyone on GitHub | `main` protected, PR-only, admins included (`gh api …/branches/main/protection`); maintainer review | n/a until merged |
| `local-ci.py --pr N` | the maintainer, on a PR | fork PRs refused (`scripts/local-ci.py:530`); Linux jobs in a podman container with memory and PID caps (`:58`, `:357`) ; macos-latest jobs run on the host as the maintainer, unsandboxed, so only a commit the maintainer would run is tested (`docs/LOCAL-CI.md`); artifacts are copied as regular files, a symlink is skipped (`:446`, `:461`) | maintainer's user |
| Tag push → `plugin-dist.yml` | write access only | `permissions: {}` at the top, `contents: write` on one job (`.github/workflows/plugin-dist.yml:18,39`) | GITHUB_TOKEN |
| `ci.yml`, `freshness.yml` | dispatch, schedule | `contents: read` (`ci.yml:15`); actions pinned by SHA | GITHUB_TOKEN, read |
| `install.sh` / `update.sh` | the user | shows what an update changes and asks before taking changed hooks or scripts (`preview_update`; `--yes` or no terminal skips the question); fast-forward only; asks before repointing a hook (`refresh_hook`) | user |
| Plugin hooks (`hooks/hooks.json`) | every Claude Code session with the plugin | stdin JSON; Python and shell, no `shell=True`, git invoked by argv | user |
| `sota-mcp-server.py` (optional) | the MCP client the user configures, over stdio | read-only: serves library files and prompts; a line over 1 MiB is read in bounded pieces and refused, `params`, `arguments` and `id` are type-checked (`scripts/sota-mcp-server.py`, `scripts/test-mcp-server.py`) | user |
| Skill text | every agent that loads a skill | none at runtime: review before merge is the only check | the agent's tools |
| Intake (reports, outside repos) | the maintainer's agent | quotes re-checked against `origin/main`, licence check first (`docs/FIELD-REPORT-PROMPT.md`) | maintainer's agent |

Assets, ranked: **A1** the integrity of the guidance · **A2** the hook code that runs on users'
machines · **A3** the maintainer's credentials (gh token, eval API key, the denylist secret) ·
**A4** private material that must never be published (field reports, transcripts, internal
project names) · **A5** release integrity (tags, `plugin-dist`).

## 3. Assumptions (falsifiable)

- **AS1**: only the maintainer can push to this repository. Check: collaborators list.
- **AS2**: GitHub enforces branch protection for admins too. Check: `enforce_admins` is true.
- **AS3**: a fork's code never runs on the maintainer's machine outside a container. Check:
  `local-ci.py:530`, and no other script checks out PR heads.
- **AS4**: hooks and the session-start scripts read stdin and the repository, and write only to
  `.git/` (`verified-done-hook.py`, `completion-gate-hook.py`) and to the per-user data folder
  `$CLAUDE_PLUGIN_DATA`, else `${CLAUDE_CONFIG_DIR:-~/.claude}/sota-skills-data`
  (`action-rules-hook.py` and `code-rules-hook.py` under `run/`, created 0700 and refused unless owned
  by the user; `update-reminder.sh`, `plugin-budget-check.sh`, `plugin-notice.sh`, `statusline.sh`).
  No hook keeps state in the shared temp directory. Check: grep each `scripts/*-hook.*` and those four
  scripts for writes outside their self-tests. Corrected 2026-12-18: it said "outside the temp
  directory and `.git/`", false for the four session scripts, and the temp directory was the defect
  (an external review of v1.68.2).
- **AS5**: nothing in CI uses the denylist secret on a fork PR. Check: `denylist-parity.yml`
  runs on `pull_request`, and GitHub withholds secrets from fork PRs.

## 4. Threats and dispositions (mitigated only)

| ID | Threat (actor → action → asset → impact) | Class | Disposition | Control and its evidence |
|---|---|---|---|---|
| T2 | A fork contributor gets local CI to run their PR's code, which reads the gh token and the API key (A3) | E, I | mitigated | Fork PRs refused before checkout (`local-ci.py:530`); GitHub CI is dispatch-only with read permissions |
| T3 | A compromised or retagged action, or a workflow injection, writes to the repository (A1, A5) | T | mitigated | Every action pinned by full SHA; default permissions read or `{}`; one write-scoped job, run only by a tag push and after the maintainer's approval; the repository allows only GitHub's own actions and requires a full SHA (setting, 2026-12-26); zizmor in pre-commit (`.pre-commit-config.yaml:42`) |
| T4 | The maintainer commits an API key, and it is public for good (A3) | I | mitigated | gitleaks in pre-commit; CI scans the full history and requires the scanned count to equal `git rev-list --all --count` (`ci.yml`, the "Secret scan" job); `.env*` and key files are git-ignored. Until 2026-12-23 the config missed the one key type the eval runners use (OpenRouter); it has its own rule now |
| T5 | A session's private material (report filename, client name, transcript id) is published in a commit, branch name or message (A4) | I | mitigated | `*.local.*` git-ignored (`.gitignore:17`); the internal-name denylist in invariant 3 and in the pre-push check of what a push publishes (`scripts/check-published-names.sh`) |
| T6 | A release rewrites `plugin-dist` history or ships a commit other than the tag (A5) | T | mitigated | Fast-forward push only, no `--force` (`scripts/publish-plugin-dist.sh:17,113`); RELEASING.md checks `SOURCE_COMMIT` against the tag commit. Settings since 2026-12-26: a ruleset with no bypass blocks moving or deleting `v*` tags and force-pushing or deleting `plugin-dist`; new releases are immutable. Residual: an administrator can switch the settings off |
| T9 | Another local user on a shared host creates a hook's state folder in `/tmp` first, so the hook's guard (the signing and secret-read refusals) silently stops for everyone else (A2) | D, T | mitigated | State moved to the per-user data folder, created 0700 and refused unless owned by the user (`own_dir()` in `action-rules-hook.py` and `code-rules-hook.py`); an unusable folder turns refusals into notes that say why, never a silent pass. Both hooks' self-tests cover it |
| T8 | The installer overwrites or empties a user's `settings.json` or `CLAUDE.md`, or points a hook at the wrong checkout (A2) | T | mitigated | It asks before repointing a hook. Every config write goes through `write_through()` in `scripts/install.sh`: refuse an empty or unwritable result, stage beside the target, compare, rename, and only then report success; symlinks and hard links are kept. Until 2026-12-23 a failed tool could empty the file. `scripts/test-install-config.sh` runs in CI |
| T16 | The installer deletes or replaces a skill-named folder or link it did not install, destroying the user's own skill (A2) | T, D | mitigated | A name held by something the library did not install is kept and reported (`scripts/install.sh`, "was not installed by this library"); interactively it asks, default no, and moves a folder aside instead of deleting it. `scripts/test-install-ownership.sh` runs in CI and failed 4 of 8 against the earlier installer. `--update` refuses a checkout with staged changes (`pull_checkout`). `scripts/uninstall.sh` previews by default and removes only links into its own checkout and folders carrying the installer's `.sota-command` marker; `scripts/test-install-config.sh` checks that a user's own skill, hooks and text survive it |
| T12 | A repository unpacked from an archive names programs in its own `.git` (file monitor, content filter, `post-index-change` hook, a submodule's filter), and the opt-in `verified-done-hook.py` starts them when it runs `git add` in that folder (A2) | E | mitigated | The hook's git calls switch off the monitor and hooks, empty every filter the repository's config defines, and keep submodules out of `git add` (`NO_REPO_PROGRAMS`, `without_repo_filters()`, `submodules()`). Its self-test plants all four, proves plain `git add` starts each, then that the hook starts none. Residual: git before 2.31 ignores the filter override |

## 5. Security requirements

- **SR1** (T2): `local-ci.py` refuses `isCrossRepository` PRs. *Verification: no abuse-case test
  yet; one is in the local register.*
- **SR2** (T3): every `uses:` carries a 40-hex SHA; default permissions stay read or `{}`.
  *Verification: zizmor (offline) in pre-commit.*
- **SR3** (T4): the CI secret scan covers every commit, counted. *Verification: the count
  assertion in `ci.yml`, and `scripts/test-gitleaks-config.sh`, which makes a random OpenRouter key and
  requires the config to catch it.*
- **SR4** (T5): no denylisted name in any tracked file, branch name or commit message.
  *Verification: invariant 3 and its negative-control probe; the pre-push check.*

## 6. Risk register

Kept in `docs/threat-model.local.md` (git-ignored): open threats, accepted residuals with owner
and review date. Not published, by the rule this file's header cites.

## 7. Re-model triggers and history

Re-model when a change matches `sota-threat-modeling` rules/05 §4, and for this repository in
particular when it:

- adds or changes a hook, or registers one in `hooks/hooks.json` (new code on users' machines);
- adds a workflow, a trigger, a permission or a secret;
- changes how `install.sh`/`update.sh` write `settings.json` or fetch code;
- adds a script that runs a PR's code, calls a paid API, or reads transcripts;
- changes branch protection or who has write access.

`python3 scripts/threat-model-check.py` lists the commits since the `Covers:` line that touched
such a surface; `/sota-close` runs it.

| Date | Version | What changed |
|---|---|---|
| 2026-12-15 | v01 | First model: light reconstruction from code at the pinned commit, during a `/sota-close` |
| 2026-12-19 | v01 | Pin moved to the external-review intake (PR #857), which rewrote AS4, added T9 (hook state in a shared temp folder), the MCP server row and the local-CI trust boundary; the checker's only other hit since the pin was probe-fixture paths, which are not entry points |
| 2026-12-20 | v01 | Pin moved to v1.69.2 plus the field-report intake (PR #865). Added T16 (installer ownership, from the second external review, PR #862). The code-rules hook now notes test files too, from the same transcript read as before; the session-load audit change is a printed label. Neither changes a boundary. The checker flagged only `session-load-audit.py`; the hook and installer changes were found by reading §7's list |
| 2026-12-21 | v01 | Pin moved to the post-quantum change (PR #867). The checker listed three commits, all by path: rule text about signing keys and probe fixtures. No hook, installer, script or trust boundary changed, so no row changes. |
| 2026-12-23 | v01 | Pin moved to the Swift and Rust probes (PR #876). The checker listed two commits, both by path: probe fixtures. Read as well, because the checker does not list them: the zsh hook now also refuses a macOS `sed` word boundary (same input, same refusal path, and it looks for `sed` on `PATH`), and `project-status-check.py` is new (reads the repository and runs git; writes nothing outside its self-test). No boundary changed, so no row changes. |
| 2026-12-23 | v01 | Pin moved to the self-audit's first three changes (PRs #881 to #883). T8 rewritten (every config write is staged, compared and renamed), T16 gained the uninstaller, T4 the OpenRouter rule. The checker now lists hooks, installers and pipelines, the surfaces this section names, so they no longer have to be found by reading |
| 2026-12-26 | v01 | Pin moved to the release settings (PR #886). T3 and T6 gained the repository settings applied that day. The other listed commit (PR #884) is a lint pass, a new CI lint step and the OpenRouter rule already in T4; its hook edits do not change behaviour. Read as well: the local-model eval runner (PR #885) sends its own key only over https or to a private address, refuses redirects and never reads the OpenRouter key, so no row changes |
| 2026-12-26 | v01 | Pin moved to the Antigravity correction (PR #890). The checker listed two commits, both in `scripts/install.sh`: comments and the text of one warning, so no row changes. Read as well: `/sota-deep-review` (PR #889) is a command file, covered by the skill-text row. The line cited for the hook question is corrected (586, not 528) |
| 2027-01-01 | v01 | Pin moved to the installer's closing list (`e7de0fa1`). The checker listed four commits. The update preview (`161dc8ec`) had already changed its row. The other three change no row: the closing list prints what was skipped or changed, the zsh hook refuses less and only on a readable version, and the code-rules hook gained tests. T12 added as mitigated, with the change that fixes it |
| 2027-01-01 | v01 | Pin moved to the merge that fixed T12 (`b568a5a6`). One listed commit, `115647ac`, is that fix; its row was already written |
