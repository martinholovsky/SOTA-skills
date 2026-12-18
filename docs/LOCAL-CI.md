# Local CI: running ci.yml on the maintainer's machine

Since 2026-12-09 GitHub runs no CI for this repository. Pull requests sat blocked on required checks
that never started: the macOS job was "not acquired by Runner of type hosted even after multiple
attempts". `.github/workflows/ci.yml` is now manual-only (`workflow_dispatch`), and
`scripts/local-ci.py` runs it here instead.

**It was capacity, not minutes.** The first version of this page also said the runner minutes ran
out; measured later the same day, that was wrong for this repository. It is public, so its
standard-runner jobs cost nothing; the account's minutes went to one private repository whose CI
ran on macOS on every push. `scripts/ci-minutes.py --owner OWNER` shows where an account's minutes
go, and [`sota-devsecops` rules/16](../skills/sota-devsecops/rules/16-fast-ci-without-blind-spots.md)
§16.7 is the rule behind it. Running locally is therefore a fallback for when runners are
unavailable, with the costs that section names, not a way to save money here.

## Landing a pull request

```sh
scripts/local-ci.py --pr <N> --post      # runs every job, then posts one status per job
gh pr view <N> --json mergeStateStatus   # CLEAN once all required checks are green
gh pr merge <N> --rebase
scripts/local-ci.py --ref origin/main --post   # optional: the same run on main after the merge
```

`--jobs 'Shell lint (shellcheck),Secret scan (gitleaks)'` runs a subset while you iterate. It never
posts: only a complete run may. `--self-test` runs the runner's own known-bads.

Requirements: podman with a running machine, `gh` signed in, a `.denylist.local` (in the checkout or
the main checkout), and a Mac for the `macos-latest` job.

## What it runs, and what it refuses

- **ci.yml itself, from the commit under test.** Each `run:` step runs verbatim under
  `bash --noprofile --norc -e -o pipefail`, the shell GitHub logs for `shell: bash`. No step is
  copied into the runner, so ci.yml stays the single source of truth.
- **ubuntu-latest jobs run in a container**, built from `scripts/ci/local-ci.Containerfile`: Ubuntu
  26.04 (the runner image GitHub reported on 2026-12-09) pinned by digest, as an unprivileged
  `runner` user with passwordless sudo, as on the hosted runner. **macos-latest jobs run on this
  Mac**, which is the stock-macOS check's whole point.
- **Each job gets its own fresh clone** of the commit, with `origin/*` and tags as GitHub has them
  after a fetch. It borrows this repository's objects read-only (git alternates), so a clone costs
  nothing to make and a job cannot write into another job's tree or into the main checkout.
- **A pull request is tested at its head, which must already contain `origin/main`.** GitHub tests a
  merge commit; a rebase-merge lands the head on top of main, so the up-to-date head is the same
  tree. A head that is behind is refused with "rebase it first".
- **It stops rather than skips.** An unknown workflow, job or step key, an action other than
  checkout, upload-artifact and download-artifact, a runner other than ubuntu-latest and
  macos-latest, or an expression it cannot evaluate ends the run before anything executes. A new
  ci.yml feature therefore cannot pass here without running.
- **A pull request from a fork is refused**, because its code would run on this machine. A
  maintainer reads it first and pushes it to a branch of this repository.
- **Run it only on a commit you would run yourself.** The commit's own ci.yml decides what runs, and
  a macos-latest job runs as you on this Mac with no sandbox, so the container is not a boundary for
  that job. The fork refusal above is the control; nothing inside the runner contains a hostile
  commit. Artifacts are copied on the host, as regular files only: a symlink in an upload or a
  download is skipped and logged, never followed (external review of v1.68.2, F-01: a symlink to a
  host file was copied as that file's contents).

## What it posts

`--post` writes a commit status per job, under the job's name, on the head commit:
`success` only for a job that ran and passed; anything else (failed, errored, skipped) posts
`failure`. It posts only after a complete run, and only if the pull request's head has not moved
during the run. Branch protection accepts the six required names from any source (app id `-1`),
which is what lets a status from here satisfy them; only someone with push access can post one.

## Caching: inputs, never verdicts

Every job runs every time; no earlier pass is reused (`sota-devsecops` rules/16 §16.2).
What is cached:

- **The container image**, tagged with a hash of the Containerfile and rebuilt with `--pull` when
  that changes or when it is more than 7 days old: a layer cache keys on the instruction text, not
  on what `apt` fetched (§16.2a).
- **pip downloads**, in the named volume `sota-local-ci-pip`. The install still checks every hash
  (`--require-hashes`), so a cached wheel is verified, and a missing volume only costs a download.

## Where things are

- Logs and a JSON record per run: `~/.local/state/sota-local-ci/runs/<time>-<sha>/` (the newest 30
  are kept). On a failure the last 25 lines of the job's log are printed with ESC, C1 and bidi
  control characters escaped (`\x1b`, `\u202e`): the log is output of the commit under test, which
  could otherwise clear or rewrite your terminal. Each job has its own `log`; `record.json` holds the results, durations and whether the
  statuses were posted.
- Containers are named `sota-local-ci-<run>-<job>` and removed when the job ends. Remove the image
  and cache with `podman rmi localhost/sota-local-ci:<tag>` and `podman volume rm sota-local-ci-pip`.

## Handing CI back to GitHub

Restore the `push` and `pull_request` triggers at the top of ci.yml (the comment there has them).
Branch protection can stay as it is: GitHub's own check runs satisfy the same names.
