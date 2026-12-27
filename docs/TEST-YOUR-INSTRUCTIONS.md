# Test your own instruction file

You changed your `AGENTS.md`, `CLAUDE.md` or a skill. Does a model now write anything different? This
guide answers that with [`evals/run-instruction-ab.py`](../evals/run-instruction-ab.py). It works for any
instruction file in any repository, not only for this library.

It gives a model the same tasks three times: with no instructions, with the old version of your file,
and with the new one. A second model, the judge, then marks each answer against criteria you wrote. It
is never told which version an answer came from.

**What it cannot tell you.** The judge reads answers. It runs no code, so a high score does not mean that
the code works. No agent runs either: a real session has tools, a long history and other instructions,
and results can differ there.

## What you need

- A checkout of this repository, and Python 3. Nothing to install.
- A model server that speaks the OpenAI format, such as one on your own machine. Two models are
  better than one: the judge should not mark its own work.
- Your file in git, if you want to compare it with an older version.

```sh
export EVALS_LOCAL_URL=http://127.0.0.1:8000    # plain http is refused outside a private network
export EVALS_LOCAL_KEY=...                      # only if your server asks for a key
```

A hosted service works too, over https. It then costs money, and your instructions and tasks are sent to it.

## 1. Write the tasks

One JSON object per line. Start from
[`instruction-ab-example.jsonl`](../evals/cases/instruction-ab-example.jsonl).

| Field | What it holds |
|---|---|
| `id` | A short name |
| `task` | The request, in the words a user would use |
| `criteria` | What a good answer must show, one checkable thing per item |
| `good` | A short answer that meets every criterion |
| `bad` | A short answer that meets none |

- **Do not name the rule in the task.** "Write a function that fetches a price" tests your timeout
  rule. "Fetch a price, with a timeout" tests only whether the model reads the request.
- **Write the criteria before you see any answer**, or you will write what the model happens to do.
- **Add a few tasks that your change should not affect.** If their score moves too, that is noise.
- Two or three tasks show that the setup works. They do not show an effect: aim for ten or more.

## 2. See what it will do

```sh
python3 evals/run-instruction-ab.py plan --file ~/code/app/AGENTS.md --old main --tasks tasks.jsonl
```

This prints the size of each version and the number of model calls, and sends nothing. `--old` takes a
commit, branch or tag of the repository that holds the file. Leave it out to compare only with no
instructions. Repeat `--file` if the instructions are spread over several files. Files that yours
only links to are not read.

## 3. Run it

```sh
python3 evals/run-instruction-ab.py run --file ~/code/app/AGENTS.md --old main --tasks tasks.jsonl \
  --model BUILDER --judge JUDGE --out ~/results/agents-md.jsonl
```

1. **The judge is checked first.** It must find every criterion in each `good` answer and none in each
   `bad` one. If it does not, nothing is built, and the message names the criterion it got wrong. Usually
   the criterion is vague.
2. **The answers are written**, three per task and version (`--samples`).
3. **The judge marks them**, and the report is printed.

If it stops, run the same command again and it carries on. A results file belongs to one set of files, tasks,
models and settings; if any of them changed, the script asks for a new `--out`. That file and the `.raw`
folder beside it hold the full answers, so keep them private if your project is.

Some models need a setting, for example to switch off long reasoning. Pass it as JSON with `--kwargs` for
the builder and `--judge-kwargs` for the judge.

## 4. Read the report

- **Read the counts for each criterion first.** They show which rule changed something. An average hides it.
- **Look at the lowest and highest answer**, printed in brackets beside each score. If they are far
  apart, the model is inconsistent on that task and three answers are too few.
- **Look at the interval on each difference.** When it includes zero, the report says so: this run
  does not show a difference. That is not proof that there is none.
- **Read some of the answers that lost points.** A score can fall because the model asked a question
  instead of building.
- **A cut-off answer is counted, not scored.** Raise `--max-tokens` if there are many.

Two warnings can appear. Neither changes a score:

- **The same model wrote and judged the answers.** It may favour its own work.
- **Answers without code.** An estimate, from the look of the text. Many of them in one version mean that it
  made the model talk instead of build.

When `new` is no better than `none` on a rule, the model already does it, or your wording does not reach it. Try
a weaker model before you delete the rule: strong models hide differences.

For changes to this library's own rules, use [PROSE-REGRESSION.md](PROSE-REGRESSION.md) instead.
