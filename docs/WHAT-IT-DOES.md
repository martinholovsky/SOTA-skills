# What SOTA-skills does for you — reference

A one-page map of everything the library does on a developer's behalf, organised by what you
are trying to get done. Each row names how to trigger it and the file that does the work, so you
can check the claim yourself. New to the library? Read [GETTING-STARTED.md](GETTING-STARTED.md)
first; this page assumes it is installed.

It works in three ways, and the difference matters:

| | What it means | How sure you can be |
|---|---|---|
| **Enforced** | A hook or a git/CI gate refuses the action, stops it once so it is checked first, or asks. | Prevented or forced through a check, within the hook's stated scope. Rows are marked **🛑**. |
| **Guided** | Your assistant reads the rules for the task while it writes the code, then checks its work against each rules file's audit checklist. | Much more likely, not guaranteed. Measured: with a plain "build X" prompt, best-practice completeness rose from **0.59 to 0.98** on 7 Python build tasks, with the rules pasted into the prompt and a model reading the code. **Not proven in a working agent**: with hidden tests run on 20 fresh tasks, the shipped default changed nothing measurable ([RESULTS](../evals/results/RESULTS.md) §2a). |
| **Found** | An audit reads existing code against the same rules and reports each problem with its location, severity, effort and fix. | As good as the audit's coverage; every finding must cite `file:line`. |

Counts on this page were taken from the tree on 2026-12-03: 43 skills (42 domain skills and the
`sota` router), 307 rules files, 4,357 audit-checklist items, 1,927 checklist probes that each
have a known-bad and a known-good fixture in CI, and 7 slash commands.

## 1. Stopped before it happens (enforced) 🛑

These run as Claude Code hooks: on by default in the plugin, offered by `install.sh` to clone
installs. Each can be switched off with the variable shown. *Refused once per session* means the
first attempt is stopped with what to check; the same command issued again runs, because these are
checks on a deliberate action, not bans. Details and measurements:
[Optional extras](SETUP-OPTIONAL.md#optional-extras-for-plugin-users).

| You are protected from… | What happens | Hook (off switch) |
|---|---|---|
| A zsh command that silently stops halfway or misreads its input (`set -- $p`, a variable named `path`, an unquoted `--include=*.md`, a `git grep` or `sed` escape macOS reads as a letter, and `echo ===` on Claude Code before 2.1.328) | Refused before it runs, with the fix | [`zsh-equals-hook.py`](../scripts/zsh-equals-hook.py) (`SOTA_ZSH_EQUALS_HOOK=off`) |
| Signing a commit or tag with your key before checking the project wants it, the PIN retry counter and the prompts | Refused once per session with what to settle first | [`action-rules-hook.py`](../scripts/action-rules-hook.py) (`SOTA_ACTION_RULES_HOOK=off`) |
| A merge or push chained with `;` or a pipe to a branch switch, so the second half runs after the first failed | Refused once per session | same |
| `pkill -f` that matches the shell running it | Refused once per session | same |
| Printing a secret file (`.env`, a private key, a service-account JSON) into the transcript | Refused once per session | same |
| Deleting or moving an agent's memory folder (the only copy of a project's notes) | Asks first; never blocks | [`memory-guard-hook.py`](../scripts/memory-guard-hook.py) (`SOTA_MEMORY_GUARD=off`) |
| Secrets, lint and format failures, workflow injection reaching a commit | Your repo's own pre-commit / pre-push gates refuse it (see §3) | [`init-gates.sh`](../scripts/init-gates.sh) |
| "Done" claimed on a changed tree that no test run has seen *(opt-in)* | A `Stop` hook refuses to end the turn until a verification command passes on that exact tree | [`verified-done-hook.py`](../scripts/verified-done-hook.py) |
| "Your spec didn't ask for it" as the reason a security control was left out *(opt-in)* | Stops the turn from ending once, so the assistant adds the control or names a real reason it cannot | [`completion-gate-hook.py`](../scripts/completion-gate-hook.py) |

Two more hooks do not block but put the right rules in front of the assistant at the right moment:
the **routing reminder** on every prompt ([`plugin-routing-hook.sh`](../scripts/plugin-routing-hook.sh),
`SOTA_ROUTING_HOOK=off`), and the **code-rules hook**, which after each file edit names the rules file
for what that code does ([`code-rules-hook.py`](../scripts/code-rules-hook.py), `SOTA_CODE_RULES_HOOK=off`).

## 2. Best practice while you build (guided)

Describe the task in plain language; the router ([`skills/sota/SKILL.md`](../skills/sota/SKILL.md))
picks the skills it touches and loads only their rules. You do not need to say "SOTA" or name a
skill once always-on routing is set up.

**Applied on every network-reachable endpoint, whatever else routed** (router principle 5): rate
limiting or quotas per caller, transport security with no plaintext fallback, tests for the logic,
and structured logging without secrets or personal data. And every task ends with evidence: the
assistant must show the command it ran and its result before calling anything done (principle 6).

| Area | What you get | Skill |
|---|---|---|
| **Your language** | Idioms, error handling, typing, concurrency, security and tooling for C/C++, C#/.NET, Go, Java/Kotlin, JavaScript/TypeScript, PHP, Python, Ruby, Rust and Swift; formal standards where they exist (SEI CERT, MISRA, ANSSI Rust); when to use formal verification; mutation-testing tools that fail the build | `sota-c-cpp`, `sota-dotnet`, `sota-golang`, `sota-jvm`, `sota-javascript-typescript`, `sota-php`, `sota-python`, `sota-ruby`, `sota-rust`, `sota-swift` |
| **Web frameworks** | React/Next.js and Vue/Nuxt: server/client boundary, Server Actions, caching, hydration, SSR state | [`sota-web-frameworks`](../skills/sota-web-frameworks/SKILL.md) |
| **APIs** | REST, GraphQL, gRPC, websockets/SSE, webhooks, versioning, pagination, idempotency, rate limits | [`sota-api-design`](../skills/sota-api-design/SKILL.md) |
| **Security in code** | Injection (SQL, command, argument injection), authentication, sessions, authorization, cryptography, uploads, browser hardening, constant-time comparison, LLM app security | [`sota-code-security`](../skills/sota-code-security/SKILL.md) |
| **Secrets** | Workload identity over stored keys, storage backends, rotation, leak detection and clean-up | [`sota-secrets-management`](../skills/sota-secrets-management/SKILL.md) |
| **Identity** | OIDC/OAuth 2.1, SAML, SCIM, RBAC/ReBAC, MFA and passkeys, break-glass, Active Directory | [`sota-identity-access`](../skills/sota-identity-access/SKILL.md) |
| **Threat modeling** | STRIDE/LINDDUN, data-flow diagrams, trust boundaries, risk rating — for a new design or reconstructed from existing code | [`sota-threat-modeling`](../skills/sota-threat-modeling/SKILL.md) |
| **Testing** | Suite shape, test design, doubles and test data, contract and e2e tests, property-based testing, fuzzing, **mutation testing**, flaky-test policy, security testing (authz/IDOR) | [`sota-testing`](../skills/sota-testing/SKILL.md) |
| **CI/CD and supply chain** | Hardened pipelines (least-privilege tokens, OIDC, SHA-pinned actions, no workflow injection), frozen installs, SBOM, SLSA provenance and signing, required gates that fail closed, faster CI without blind spots, dependency adoption and removal | [`sota-devsecops`](../skills/sota-devsecops/SKILL.md) |
| **Infrastructure** | Cloud accounts, IAM, networking, cost and DR; Kubernetes platform security; zero-trust networking and TLS/PKI; isolation and sandboxing (seccomp, Landlock, containers, microVMs, AI-agent sandboxes); confidential computing | `sota-cloud-infrastructure`, `sota-kubernetes`, `sota-network-security`, `sota-sandboxing`, `sota-confidential-computing` |
| **Data** | Schema design, zero-downtime migrations, indexes, transactions, pgvector/Qdrant; batch and streaming pipelines, data contracts | `sota-databases`, `sota-data-engineering` |
| **Architecture and concurrency** | Boundaries and DDD, events and sagas, resilience (timeouts, retries, circuit breakers), scalability; races, deadlocks, cancellation, backpressure | `sota-architecture`, `sota-async-concurrency` |
| **Running it** | Structured logs, metrics, OpenTelemetry tracing, SLOs and alerting; measure-first performance work; detection rules and incident response | `sota-observability`, `sota-performance`, `sota-detection-engineering` |
| **AI and ML** | LLM evals, prompt and context engineering, RAG, agents and tools; ML training, serving and drift monitoring; the security of agent skills and plugins themselves | `sota-llm-engineering`, `sota-ml-engineering`, `sota-skill-security` |
| **Product surface** | UI, accessibility (WCAG 2.2) and motion; interface text; marketing copy with claim substantiation; mobile apps; command-line tools | `sota-frontend-design`, `sota-ux-writing`, `sota-copywriting`, `sota-mobile`, `sota-cli-ux` |
| **Shell** | Scripts that survive odd filenames and partial failures, and the ad-hoc commands you type to check something (the false "no matches" a quoting bug produces) | [`sota-shell-scripting`](../skills/sota-shell-scripting/SKILL.md) |
| **Docs and workflow** | READMEs, runbooks, changelogs, PRs and review, commits and releases, spec-driven work, where project data lives | [`sota-docs-workflow`](../skills/sota-docs-workflow/SKILL.md) |
| **Compliance** | GDPR, consent, retention and deletion, SOC 2/ISO 27001/HIPAA evidence; NIST 800-53/171, SSDF, FedRAMP, EU Cyber Resilience Act, IEC 62443 | `sota-privacy-compliance`, `sota-security-compliance` |

Your own stack choices go in `profiles/<you>.md` (copied from
[`profiles/example.md.template`](../profiles/example.md.template)); the skills treat it as the
default for building and the baseline for audits. On security-relevant choices the assistant is told
to stop and ask rather than assume (principle 2).

## 3. Setting a project up

| You want… | Run | What it does |
|---|---|---|
| A new or existing repo set up the way the library expects | `/sota-init` (or `/sota-init data` for the data-location part alone) | Inventories what exists, agrees a plan, then adds only what is missing — licence, `.gitignore`, secret scanning, gates, an agent file with this project's own facts, where project data lives — in one commit `git revert` undoes ([command](../commands/sota-init.md)) |
| Commit and push gates for your languages | [`scripts/init-gates.sh`](../scripts/init-gates.sh) (`--dry-run` to preview) | Detects Python, Go, Rust, JS/TS and shell and writes a pre-commit config with each skill's tools: ruff, mypy, pytest, pip-audit; gofumpt, golangci-lint, govulncheck; clippy, cargo-audit; eslint, tsc, the package manager's audit; shellcheck, shfmt; plus gitleaks and zizmor everywhere. Fast checks on commit, heavy ones on push |
| The same guidance for Codex, Copilot, Gemini CLI or Cursor | [`scripts/gen-agents-md.sh`](../scripts/gen-agents-md.sh), or the read-only MCP server [`sota-mcp-server.py`](../scripts/sota-mcp-server.py) | An `AGENTS.md` entry point, or the skills served as MCP tools ([MULTI-AGENT](MULTI-AGENT.md)) |
| Whether the hooks would work under GitHub Copilot | [`scripts/copilot-hook-check.py`](../scripts/copilot-hook-check.py) | Builds a throwaway folder with probe hooks and one real library hook, runs one non-interactive Copilot CLI session in it (`--prepare DIR` for VS Code), and reports which hooks ran, what they received, which refusals took effect and whether context added at the prompt or after a tool reached the model; written to run on Windows too, not yet run there |
| To know the setup is real, not just configured | [`scripts/verify-setup.sh`](../scripts/verify-setup.sh), from inside the project | Read-only: skills reachable, hooks registered, gates installed, CI that has actually run and rejected something ([VERIFY-SETUP](VERIFY-SETUP.md)) |

## 4. Reviewing code that already exists (found)

| You want… | Run | What you get |
|---|---|---|
| An audit of a codebase you finished or inherited | `/sota-audit` ([command](../commands/sota-audit.md)) | Agreed scope, trust boundaries mapped, scanners run, every applicable rules file's checklist walked item by item; findings as `file:line \| rule \| severity \| effort \| fix`, then fixes you agree to |
| A hostile whole-repo review before a milestone or go/no-go | `/sota-deep-audit` ([command](../commands/sota-deep-audit.md)) | Threat model rebuilt from the code, control-presence matrix, code plus history, decisions, results and plans; every serious finding handed to an independent refuter. Expensive by design |
| To know whether the project itself is right, at a major release or a change of direction | `/sota-deep-review` ([command](../commands/sota-deep-review.md)) | A few hard questions specific to your repository, answered and then checked claim by claim; proposals you accept or refuse one at a time; a record the next review builds on |
| A review of a single area | Ask for it ("audit the auth flow", "review this CI workflow") | The matching skills in AUDIT mode |

Beyond what a scanner reports, the audits look for classes no single tool sees: controls that are
present but never enforce anything, gates that cannot fail, searches that never ran and were read
as a clean result, dependencies declared but never reached, values that are always empty, and
decisions that stopped being right. The full list:
[What the audit hunts that a scanner can't](PRACTICES.md#what-the-audit-hunts-that-a-scanner-cant).

## 5. Keeping the assistant on track across a long session

| Problem | What the library does |
|---|---|
| Rules forgotten by turn 80 | The routing reminder re-injects the standing rules on every prompt ([CONTEXT-MANAGEMENT](CONTEXT-MANAGEMENT.md)) |
| A session starts cold on half-finished work | `/sota-resume` inventories every tracker, checkbox and marker and finishes one item at a time ([command](../commands/sota-resume.md)) |
| Nobody will be there to answer prompts | `/sota-auto` works the open items unattended and reports every decision it took for you ([command](../commands/sota-auto.md)) |
| A session ends with wrong claims and loose ends | `/sota-close` retracts what proved wrong everywhere it spread, hands off open items, fixes the docs it made stale and re-derives every number ([command](../commands/sota-close.md)) |
| Not sure which rules actually loaded | [`statusline.sh`](../scripts/statusline.sh) shows the skills used in the session; [`session-load-audit.py`](../scripts/session-load-audit.py) lists what the session read from its transcript |
| Stale versions and advisories | Fast-moving facts are written as "check the source", not as a pinned number; a monthly job flags the library past its 6-month re-verification window ([MAINTENANCE](MAINTENANCE.md)) |
| The library itself was wrong or missing something | `/sota-report` writes a field report from the session ([command](../commands/sota-report.md)); it is the only signal the maintainers get |

## 6. What it does not do

- **It runs nothing in production.** It is Markdown your assistant reads, plus hooks and gate
  configs on your machine and in your repo. No account, no telemetry.
- **Guided is not guaranteed.** Only the 🛑 rows and the gates you install refuse anything. The
  rest raises the odds, by a measured amount on the tasks measured: see
  [WHY-IT-WORKS](WHY-IT-WORKS.md) for the method and what was not measured, and
  [WHY-COMPLETENESS-RESIDUAL](WHY-COMPLETENESS-RESIDUAL.md) for why a cross-cutting rule is still
  dropped now and then.
- **The hooks are Claude Code's.** Other agents get the skills, the directive and your repo's git
  gates, which hold whatever wrote the commit, but none of the §1 hooks: under them the rules
  guide and nothing in §1 is enforced. Copilot reads hooks from other files, and VS Code runs
  none while `chat.useHooks` is off; `verify-setup.sh` row 2h reports both
  ([MULTI-AGENT.md](MULTI-AGENT.md)).

## Where next

- [GETTING-STARTED.md](GETTING-STARTED.md) — install, first request, first audit
- [Skills](SKILLS.md#skills) — the full table, one row per skill
- [Standards & practices baked in](PRACTICES.md#standards--practices-baked-in) — which standards findings cite
- [Docs index](README.md): every document, one line each
