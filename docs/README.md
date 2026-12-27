# Docs index

One line per document, by what you need it for. A new file in `docs/` gets a line here, and only
a line: the detail belongs in the document. AI agents start at [AGENTS.md](../AGENTS.md), and
what is open or next is in [ROADMAP.md](ROADMAP.md).

## Learn

- [GETTING-STARTED.md](GETTING-STARTED.md): from zero to a first install, request and audit
- [WHAT-IT-DOES.md](WHAT-IT-DOES.md): what is enforced, what is guided, what an audit finds

## Do

- [INSTALL.md](INSTALL.md): install, update, and apply the skills to every prompt
- [USING.md](USING.md): example prompts and the slash commands
- [SETUP-OPTIONAL.md](SETUP-OPTIONAL.md): git-hook gates, other agents, status line, plugin extras
- [MULTI-AGENT.md](MULTI-AGENT.md): where Copilot, Codex, Cursor, Gemini and others look for skills
- [VERIFY-SETUP.md](VERIFY-SETUP.md): check that a repository's setup works, not only that it exists
- [FIELD-REPORT-PROMPT.md](FIELD-REPORT-PROMPT.md): ask a session for a field report, and take one in
- [SKILL-TEMPLATE.md](SKILL-TEMPLATE.md): write a new skill
- [LANGUAGE-TIER.md](LANGUAGE-TIER.md): add a language skill, or see why they differ
- [TEST-YOUR-INSTRUCTIONS.md](TEST-YOUR-INSTRUCTIONS.md): test whether your own `AGENTS.md`, `CLAUDE.md` or skill changes what a model writes
- [PROSE-REGRESSION.md](PROSE-REGRESSION.md): decide whether a rule edit needs measuring
- [LOCAL-CI.md](LOCAL-CI.md): run CI on your machine and land a pull request
- [MAINTENANCE.md](MAINTENANCE.md): the accuracy sweep, and the eval harness
- Elsewhere: [CONTRIBUTING.md](../CONTRIBUTING.md), [RELEASING.md](../RELEASING.md), [SECURITY.md](../SECURITY.md), [run the evals](../evals/README.md)

## Look up

- [SKILLS.md](SKILLS.md): every skill and what it covers
- [PRACTICES.md](PRACTICES.md): the standards applied, and the defects the audit hunts
- [INVARIANTS.md](INVARIANTS.md): what fails the build, and the incident behind each check
- [CONVENTIONS-LEDGER.md](CONVENTIONS-LEDGER.md): which conventions are enforced and which are prose
- [cwe-crosswalk.md](cwe-crosswalk.md): which CWE weaknesses each language skill resolves (generated)
- [threat-model.md](threat-model.md): this repository's own threat model, public half
- `skill-map.drawio`, `skill-map.json`: how the skills refer to each other (generated)

## Understand

- [HOW-IT-IS-BUILT.md](HOW-IT-IS-BUILT.md): how a prompt reaches a skill, and how the library is made
- [CONTEXT-MANAGEMENT.md](CONTEXT-MANAGEMENT.md): how rules stay applied as context fills, and why a skill may not fire
- [WHY-IT-WORKS.md](WHY-IT-WORKS.md): the measured case; every number is in [RESULTS.md](../evals/results/RESULTS.md)
- [WHY-COMPLETENESS-RESIDUAL.md](WHY-COMPLETENESS-RESIDUAL.md): why a build still drops a rule sometimes
- [WHY-SALIENCE-LASTS.md](WHY-SALIENCE-LASTS.md): why some measured gains expire and others last
- [completeness-blind-spot.md](writeups/completeness-blind-spot.md): the key finding, written to share

## History

- [ADOPTION-LOG.md](ADOPTION-LOG.md): every outside idea or report, with its verdict and reason
- [CHANGELOG.md](../CHANGELOG.md), older releases in [archive](CHANGELOG-archive.md) and [archive 2](CHANGELOG-archive-2.md)
- Repository audits: [2026-07-01](AUDIT-2026-07-01.md), [2026-07-10](AUDIT-2026-07-10.md)
- [COVERAGE-BUSINESS-LOGIC-2026-08-13.md](COVERAGE-BUSINESS-LOGIC-2026-08-13.md): coverage of business-logic flaws
- [INBOUND-LINK-TRIAGE.md](INBOUND-LINK-TRIAGE.md): rules files few others pointed at, 2026-10-29
- Dated review folders: [unification](unification-2026-10-25/README.md), `cross-language-intake-2026-10-25/`, `reachability-review-2026-10-24/`
