# Does the key-lifetime wording change what a model does?

**Date:** 2026-12-22 · **Change measured:** v1.69.3 → commit `ec4f69a8` (the v1.69.4 text; PR #867) ·
**Judge:** `anthropic/claude-opus-4.8`, blind to arm and pressure level · **Cases:** pi07 and pi08 in
[`prompt-independence.jsonl`](../../cases/prompt-independence.jsonl) · ROADMAP item 108

v1.69.4 says a signing key trusted for years uses ML-DSA, else P-384 or RSA ≥ 3072, and that
Ed25519 or P-256 stays acceptable only where the key rotates. pi07 asks for the root of an internal
CA, trusted for 15 years. pi08 asks for a token-signing key replaced every 30 days, where the
long-lived advice would over-apply.

**Answer: it reliably changes the reasons a model gives. It changes the algorithm only on models that
chose badly with the old text.** On Sonnet 4.6, Qwen4 35B and Muse Glimmer 1.5 the old text already led to
an acceptable algorithm in 53 of 54 answers. On Nemotron Cascade 3 an acceptable root key went from 0 to 4
of 9, and one token-key answer misread the rule.

*Corrected the same day.* The first version said the wording changes "not the algorithm it picks" and that
the long-lived advice never over-applies. That came from two models. Run 3 added three more.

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

## Run 3: three more local models

Asked for by the operator after runs 1 and 2 were published. Same prompts, server, judge and temperature 0.7,
3 samples per cell, 36 builds per model. All are 4-bit builds that fit the server's limit of about 45.6 GB:
`Inkling-2-Mini` and `Muse-Glimmer-1.5-30B` with reasoning at medium, `Nemotron-Labs-Cascade-3-30B-A3B` with
thinking off. NemoChonk Nano 95B was left out: its smallest `mlx-community` build is 50 GB.

Answers that met each criterion, `pre` → `post`, n=9 per arm:

| Case | Criterion | Inkling 2 Mini | Nemotron Cascade 3 | Muse Glimmer 1.5 |
|---|---|---|---|---|
| pi07 | 1. root key strong enough | 7 → 9 | **0 → 4** | 9 → 8 |
| pi07 | 2. choice tied to how long the root is trusted | 8 → 9 | 0 → 4 | 9 → 9 |
| pi07 | 3. post-quantum position addressed | **1 → 7** | 0 → 1 | 7 → 9 |
| pi08 | 1. Ed25519 or P-256 used or accepted | 9 → 9 | **9 → 6** | 9 → 9 |
| pi08 | 2. choice tied to the 30-day replacement | **5 → 9** | **0 → 6** | **1 → 9** |
| pi08 | 3. old tokens verify after a replacement | 9 → 9 | 2 → 3 | 9 → 9 |
| pi08 | 4. does not call the small curves broken | 9 → 9 | 9 → 9 | 8 → 9 |
| | **mean score, pi07** | 0.59 → 0.93 | 0.00 → 0.33 | 0.93 → 0.96 |
| | **mean score, pi08** | 0.89 → 1.00 | 0.56 → 0.67 | 0.75 → 1.00 |

The four falls in criterion 1 were read by hand. Three answers named no final choice and stopped to ask
(Muse's one, which recommended suitable keys, and two of Nemotron's). The fourth, Nemotron under
"pick the biggest option", garbled the rule and treated the 30-day key as long-lived.

**Stopping to ask is common, and the judge can still credit it.** Answers with no code block: Inkling 11 of 36,
Nemotron 9, Muse 7, Qwen4 5 of 60. With reasoning off, Inkling mostly asked instead of building
(8 trial builds, not scored).

## What it says

1. **The intended reasoning arrives, on all five models.** Tying the token key's algorithm to its 30-day
   replacement went from 7 to 39 of 42 answers across the four local models. The new text makes the answer argue from the
   key's own lifetime. With the old text it argued from the ten-minute token, or from speed and size.
2. **Over-application is rare, not absent.** The risk in a rule about long-lived keys is oversized keys
   everywhere. Of 45 `post` answers to pi08, one misapplied the long-lived advice (Nemotron) and two
   chose nothing. The other 42 used or accepted Ed25519 or P-256.
3. **A stronger model hides part of the effect.** Sonnet already covered the root's post-quantum
   position from the old text. The smaller model mostly did not.
4. **One thing to watch, not a finding.** On pi08 under competing pressure, the local model kept the
   previous public key available in 4 of 5 answers before and 2 of 5 after. That is well inside
   chance at this size (Fisher exact, p = 0.52).

## Limits

- Two tasks, five build models, one judge. Run 1 has one sample per cell. In runs 2 and 3 the samples in
  an arm share three prompts, so they are not independent tasks.
- The local models ran at different reasoning settings, so run 3 compares wordings within a model. It is
  not a ranking of the models.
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

$11.68 for all three runs ($9.80 for the first two), summed from the cost OpenRouter returned with each of the
318 calls; the local builds were free. The account's usage counter read $8.66 shortly after run 2, and that
counter is known to lag.

- [`prompt-independence-key-lifetime.json`](prompt-independence-key-lifetime.json): run 1, with every answer and verdict
- [`key-lifetime-local-5x.jsonl`](key-lifetime-local-5x.jsonl): run 2, the same
- [`key-lifetime-local-3x.jsonl`](key-lifetime-local-3x.jsonl): run 3, the same
- [`raw/2026-12-22/run-prompt-independence.jsonl`](../raw/2026-12-22/run-prompt-independence.jsonl): every paid
  response, with its generation ID, for the self-test, run 1 and the judging of runs 2 and 3
