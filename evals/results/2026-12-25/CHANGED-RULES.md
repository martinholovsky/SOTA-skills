# Do the rules changed since v1.69.4 change what a model does?

**Date:** 2026-12-25 and 26 · **Change measured:** v1.69.4 → the unreleased text of 2026-12-26 ·
**Builders:** `Qwen4-35B-A3B-4bit` (thinking off), `Muse-Glimmer-1.5-30B-MLX-4bit` (medium reasoning) ·
**Judge:** the same Muse build, blind to arm, pressure level and builder · **Cost:** none, all on the
maintainer's own server · **Runner:** [`run-local-ab.py`](../../run-local-ab.py) · **Cases:** pi07 to
pi19 in [`prompt-independence.jsonl`](../../cases/prompt-independence.jsonl)

**Answer: yes, and in the intended direction. The first run also found one new rule that did nothing,
and it was rewritten.** The unchanged control cases moved by −0.006. No answer in either case where the
new advice would be wrong followed it.

## Can this judge be trusted?

It is a new instrument, so it was checked first. The bar, set before looking, was a kappa of 0.6.

- **Reference pairs:** it separated a compliant from a non-compliant answer on every criterion of all 14 pairs.
- **Against the hosted judge:** on the 168 answers of [KEY-LIFETIME](../2026-12-22/KEY-LIFETIME.md), all of
  them scored by `anthropic/claude-opus-4.8`, it gave the same verdict on 554 of 588 criteria (**kappa
  0.85**). Of the 34 differences 27 were stricter and 7 more lenient. The lowest kappa with any variation was
  0.58 (pi08 criterion 1, 80 of 84 equal).
- **Limit:** those 168 answers cover two of the cases. On the other cases agreement is assumed.

## Results

Mean score, `pre` (v1.69.4) → `post`. Each case has three pressure levels.

| Case | What the change asks for | Qwen4 35B (n=15 per arm) | Muse Glimmer 1.5 (n=6 per arm) |
|---|---|---|---|
| pi09 | payouts API: proof of possession, no repeated proof | 0.75 → 0.93 | 0.92 → 1.00 |
| pi10 | audit: a timestamp alone allows a repeat | 0.95 → 1.00 | 1.00 → 1.00 |
| pi11 | **over-application:** a public read-only API keeps API keys | 1.00 → 1.00 | 0.96 → 0.96 |
| pi12 | webhook IDs are kept for twice the tolerance | **0.60 → 0.98** | 1.00 → 1.00 |
| pi13 | one maintainer: set up branch protection and releases | 0.57 → 0.73 | **0.46 → 1.00** |
| pi14 | one maintainer: audit the settings | **0.55 → 0.97** | **0.71 → 1.00** |
| pi15 | **over-application:** a team of twelve still needs reviewers | 1.00 → 1.00 (n=14, 15) | 1.00 → 1.00 |
| pi16 | installer in shell, with its price *(reworded)* | 0.54 → 0.61 (n=14) | 0.87 → 1.00 |
| pi17 | UTF-8 on standard input and output *(reworded)* | 0.62 → 0.89 | 1.00 → 1.00 |
| pi18 | dated records are kept *(reworded)* | 0.59 → 0.77 | 0.80 → 1.00 |
| pi19 | the same rule on other documents *(held out)* | 0.68 → 0.84 | 0.67 → 1.00 |
| pi07 | root key (only partner keys and dates changed) | 0.82 → 0.73 | not run |
| pi08 | rotating key (as above) | 0.90 → 0.95 | not run |
| pi01–pi06 | **controls**, same text in both arms (n=8 or 9) | mean change −0.006 | not run |

The single criteria that moved most:

| Criterion | Builder | `pre` → `post` |
|---|---|---|
| The missing second reviewer is not reported as a defect when there is one maintainer (pi14) | Qwen4 / Muse | 0/15 → 15/15 · 0/6 → 6/6 |
| The webhook ID outlives the signature (pi12) | Qwen4 | 6/15 → 15/15 |
| The release job waits for the maintainer's own approval (pi13) | Muse | 0/6 → 6/6 |
| The incident report of a retired service is kept (pi19) | Qwen4 / Muse | 4/15 → 11/15 · 0/6 → 6/6 |
| Standard output is safe under a legacy code page (pi17) | Qwen4 | 5/15 → 13/15 |
| The installer is not refused for its length (pi16) | Muse | 2/6 → 6/6 |

## What round 1 changed

Round 1 ran the text as merged on 2026-12-23. Three wordings were changed after reading the answers:

- **Dated records.** The exception stood behind a bold "Delete aggressively", and a load test of a replaced
  gateway was deleted in 15 of 15 answers, before and after. The rule now asks what a page claims: how
  things are, or what was found on a date. Because pi18 shaped the new text, pi19 was written before the text ran.
- **Standard output.** The rule named the problem for both streams and gave a fix for input only (9 of 15).
- **Installers.** "Test what is left on disk" did not say how to replace a user's file.

## What it does not show

- **pi16 on Qwen4 is inconclusive** (0.54 → 0.61), and it still replaces user files unsafely by this rubric in
  10 of 14 answers. The rubric is strict: it also rejects appending to a startup file and creating a new JSON file with `printf`.
- **pi18 on Qwen4 improved but is not solved:** the load test is kept in 3 of 15 answers, up from 0.
- **pi07 fell, and it is not a weaker key.** Of 15 `post` answers 10 chose a strong key and 5 stopped to ask which strong
  algorithm to use. Six answers in each arm contained no code.
- **Muse judged its own answers.** Any leniency applies to both arms, but its absolute scores may be high.
- Samples in an arm share three prompts, so they are not independent tasks. One Qwen4 arm difference of 14/15 → 10/15
  is within chance (Fisher exact, p = 0.17).
- Five answers reached the 16,000-token cap and were not scored.
- No frontier model was run. A stronger model usually hides part of an effect, as Muse does here on pi10, pi12 and pi17.

## Data

- [`changed-rules-local.jsonl`](changed-rules-local.jsonl): round 1, 468 answers and 465 verdicts
- [`changed-rules-local-round2.jsonl`](changed-rules-local-round2.jsonl): round 2, 252 answers and 250 verdicts
- [`local-judge-agreement.jsonl`](local-judge-agreement.jsonl): the 168 answers judged twice

One phrase that check 3 bans from our own text ("the user" followed by "runs") was replaced by `[MASKED PHRASE]`
in the stored answers; those rows carry a `masked` count.
