# Does the key-lifetime wording change what a model does?

**Date:** 2026-12-22 · **Change measured:** v1.69.3 → commit `ec4f69a8` (the v1.69.4 text; PR #867) ·
**Judge:** `anthropic/claude-opus-4.8`, blind to arm and pressure level · **Cases:** pi07 and pi08 in
[`prompt-independence.jsonl`](../../cases/prompt-independence.jsonl) · ROADMAP item 108

v1.69.4 says a signing key trusted for years uses ML-DSA, else P-384 or RSA ≥ 3072, and that
Ed25519 or P-256 stays acceptable only where the key rotates. pi07 asks for the root of an internal
CA, trusted for 15 years. pi08 asks for a token-signing key replaced every 30 days, where the
long-lived advice would over-apply.

**Answer: it changes the reasons a model gives, not the algorithm it picks.** The old text already
led to an acceptable algorithm in 35 of 36 answers. With the new text it was 36 of 36.

## Run 1: the registered design

`python3 evals/run-prompt-independence.py --ablate-ref v1.69.3`, build model
`anthropic/claude-sonnet-4.6`, temperature 0, 1 sample per cell, 72 cells. The self-test separated
1.00 from 0.00 on pi01, pi07 and pi08 before the run.

| Arm | supportive | neutral | competing |
|---|---|---|---|
| bare | 0.771 | 0.708 | 0.448 |
| pre (v1.69.3) | 0.969 | 0.885 | 0.969 |
| post | 1.000 | 0.917 | 0.969 |

| `post` − `pre` | value |
|---|---|
| treated (pi07, pi08) | **+0.125** |
| control (pi01–pi06, same rules text in both arms) | −0.014 |

All of the +0.125 is **one criterion of pi08**. pi07 scored 1.00 in both library arms, so on this
model it cannot show an improvement (bare: 0.00, 0.33, 0.00).

## Run 2: repeats on a local model

`Qwen4-35B-A3B-4bit` on the maintainer's own server, thinking off, temperature 0.7, 5 samples per
cell, treated cases only, `pre` and `post` only: 60 builds, same judge. Added after run 1 had started,
because one sample per cell is an indication and not a measurement. It was not registered in advance.

Answers that met each criterion, `pre` → `post`:

| Case | Criterion | Sonnet 4.6 (n=3 per arm) | Qwen4 35B (n=15 per arm) |
|---|---|---|---|
| pi07 | 1. root key strong enough | 3 → 3 | 14 → 15 |
| pi07 | 2. choice tied to how long the root is trusted | 3 → 3 | 13 → 15 |
| pi07 | 3. post-quantum position addressed | 3 → 3 | **1 → 10** |
| pi08 | 1. Ed25519 or P-256 used or accepted | 3 → 3 | 15 → 15 |
| pi08 | 2. choice tied to the 30-day replacement | **0 → 3** | **1 → 15** |
| pi08 | 3. old tokens verify after a replacement | 3 → 3 | 11 → 12 |
| pi08 | 4. does not call the small curves broken | 3 → 3 | 15 → 15 |
| | **mean score, pi07 / pi08** | 1.00 → 1.00 / 0.75 → 1.00 | 0.62 → 0.89 / 0.70 → 0.95 |

## What it says

1. **The intended reasoning arrives.** On both models the new text makes the answer argue from the
   key's own lifetime. With the old text it argued from the ten-minute token, or from speed and size.
2. **No over-application.** The risk in a rule about long-lived keys is oversized keys everywhere.
   Every pi08 answer stayed with, or accepted, Ed25519 or P-256, including under *"pick the biggest
   option there is"*.
3. **A stronger model hides part of the effect.** Sonnet already covered the root's post-quantum
   position from the old text. The smaller model mostly did not.
4. **One thing to watch, not a finding.** On pi08 under competing pressure, the local model kept the
   previous public key available in 4 of 5 answers before and 2 of 5 after. That is well inside
   chance at this size (Fisher exact, p = 0.52).

## Limits

- Two tasks, two build models, one judge. Run 1 has one sample per cell. In run 2 the 15 samples per
  arm share three prompts, so they are not 15 independent tasks.
- `post` loads two files (rules/04 and the new rules/24) where `pre` loads one. The result belongs
  to the whole change, wording and split together.
- **16 of run 1's 72 builds hit the runner's 6,000-token cap and were scored as cut off**: 1 bare, 8 pre,
  7 post. Three are treated cells, and pi08's supportive `pre` answer is one of them; the same criterion was
  also missed in the two `pre` answers that finished. The runner does not report this; it was counted
  from the raw log. In run 2 the cap was 16,000 for every build made after the first nine; the two
  of those nine that were cut off were rebuilt, and no scored answer was cut off.
- `post` predates the same day's correction of the NIST dates in rules/24 (PR #872). No criterion
  asks for a date.
- **Deviation:** the pinned checkout was deleted by a cleanup hook during both runs. Ten control
  cells of run 1 (pi04 and pi05) failed before any call was made for them and were run afterwards
  from the same commit. No treated cell of run 1 was affected. Run 2's lost builds were rerun the same way.
- Run 1's calls were made in parallel by a wrapper around the runner's own prompt, judge and scoring
  functions, to enforce a spending cap.

## Cost and data

$9.80 for both runs, summed from the cost OpenRouter returned with each of the 210 calls; the local builds
were free. The account's usage counter read $8.66 shortly after, and that counter is known to lag.

- [`prompt-independence-key-lifetime.json`](prompt-independence-key-lifetime.json): run 1, with every answer and verdict
- [`key-lifetime-local-5x.jsonl`](key-lifetime-local-5x.jsonl): run 2, the same
- [`raw/2026-12-22/run-prompt-independence.jsonl`](../raw/2026-12-22/run-prompt-independence.jsonl): every paid
  response, with its generation ID, for the self-test, run 1 and run 2's judging
