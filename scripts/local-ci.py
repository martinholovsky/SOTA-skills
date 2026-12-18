#!/usr/bin/env python3
"""Run .github/workflows/ci.yml on this machine and post its verdicts as commit statuses.

Why this exists (2026-12-09): GitHub Actions stopped giving this repository runners (no minutes
left), so every required check sat queued and no pull request could merge. Branch protection
accepts the six required check names from any source since then, and this script is that
source. It is not a re-implementation of CI: it reads ci.yml from the commit under test and runs
each step's `run:` text verbatim, as GitHub would (`bash --noprofile --norc -e -o pipefail`).

  * ubuntu-latest jobs run in a container built from scripts/ci/local-ci.Containerfile (pinned
    base digest, unprivileged `runner` user with sudo, as on the hosted runner); macos-latest jobs
    run on this Mac. Each job gets its own fresh clone of the commit, so jobs cannot see each
    other's files, and the clones borrow this repository's objects read-only (git alternates).
  * Anything in ci.yml it does not understand aborts the run (an unknown key, action, expression
    or context), so a later ci.yml change can never be silently skipped here.
  * It never reuses an earlier verdict: every job runs every time (sota-devsecops rules/16 §16.2).
    What it caches are inputs: the container image (rebuilt with --pull after 7 days or when the
    Containerfile changes) and pip downloads (verified by hash on every install).
  * A pull request is tested at its head, which must already contain origin/main: that is the
    tree a rebase-merge lands. A pull request from a fork is refused, because its code would
    run on this machine.
  * --post writes one commit status per job, success or failure, and only after a complete run
    (no --jobs filter) whose head is still the pull request's head.

Usage:
  scripts/local-ci.py --pr 806 [--post]     # test a pull request's head
  scripts/local-ci.py --ref origin/main [--post]
  scripts/local-ci.py --pr 806 --jobs 'Shell lint (shellcheck)'   # a subset; never posts
  scripts/local-ci.py --self-test

Logs and a JSON record of every run stay in ~/.local/state/sota-local-ci/runs/ (the newest 30).
"""
from __future__ import annotations

import argparse
import concurrent.futures
import fnmatch
import glob
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTAINERFILE = HERE / "ci" / "local-ci.Containerfile"
STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "sota-local-ci"
IMAGE_MAX_AGE_S = 7 * 24 * 3600
KEEP_RUNS = 30
PIP_VOLUME = "sota-local-ci-pip"
CONTAINER_PREFIX = "sota-local-ci-"
CONTAINER_LIMITS = ["--memory", "6g", "--pids-limit", "4096"]
# The job's files are this user's on the host. Without keep-id, podman machine's bind mount reported
# the working tree as uid 0 to a `podman exec`, and git refused it as "dubious ownership" (measured
# 2026-12-09); mapping this user onto the image's `runner` (1001) makes every path read as theirs.
USERNS = ["--userns=keep-id:uid=1001,gid=1001"]
BASH = ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail"]

WORKFLOW_KEYS = {"name", "on", "permissions", "defaults", "concurrency", "jobs"}
JOB_KEYS = {"name", "runs-on", "timeout-minutes", "steps", "strategy", "needs", "if", "permissions"}
STEP_KEYS = {"name", "run", "uses", "with", "env", "if", "id"}
ACTIONS = ("actions/checkout@", "actions/upload-artifact@", "actions/download-artifact@")


class Unsupported(Exception):
    """ci.yml uses something this runner does not implement: the run must stop."""


# ---------------------------------------------------------------- expressions

_TOKEN = re.compile(r"\s*(?:(\|\||&&|==|!=|!|\(|\))|'((?:[^']|'')*)'|([A-Za-z_][A-Za-z0-9_.-]*))")


def _tokens(expr: str) -> list:
    out, pos, expr = [], 0, expr.strip()
    while pos < len(expr):
        m = _TOKEN.match(expr, pos)
        if not m or m.end() == pos:
            raise Unsupported(f"cannot parse expression: {expr!r}")
        op, lit, ident = m.groups()
        out.append(("op", op) if op else ("str", lit.replace("''", "'")) if lit is not None else ("id", ident))
        pos = m.end()
    return out


def evaluate(expr: str, ctx: dict, status: str = "success"):
    """GitHub Actions expressions, the subset ci.yml uses: ==, !=, !, ||, &&, parentheses, string
    literals, dotted context names and the status functions. Unknown names raise."""
    toks, i = _tokens(expr), 0

    def peek():
        return toks[i] if i < len(toks) else (None, None)

    def take():
        nonlocal i
        i += 1
        return toks[i - 1]

    def primary():
        kind, val = take()
        if kind == "op" and val == "(":
            v = or_()
            if take() != ("op", ")"):
                raise Unsupported(f"unbalanced parentheses: {expr!r}")
            return v
        if kind == "str":
            return val
        if kind == "id":
            if val in ("always", "success", "failure", "cancelled") and peek() == ("op", "("):
                take()
                if take() != ("op", ")"):
                    raise Unsupported(f"{val}() takes no arguments here: {expr!r}")
                return {"always": True, "success": status == "success",
                        "failure": status == "failure", "cancelled": False}[val]
            if val in ("true", "false"):
                return val == "true"
            if val not in ctx:
                raise Unsupported(f"unknown context {val!r} in {expr!r}")
            return ctx[val]
        raise Unsupported(f"unexpected {val!r} in {expr!r}")

    def unary():
        if peek() == ("op", "!"):
            take()
            return not unary()
        return primary()

    def norm(v):
        return v.lower() if isinstance(v, str) else v

    def cmp_():
        left = unary()
        if peek() in (("op", "=="), ("op", "!=")):
            op = take()[1]
            right = unary()
            return (norm(left) == norm(right)) == (op == "==")
        return left

    def and_():
        v = cmp_()
        while peek() == ("op", "&&"):
            take()
            r = cmp_()
            v = r if v else v
        return v

    def or_():
        v = and_()
        while peek() == ("op", "||"):
            take()
            r = and_()
            v = v if v else r
        return v

    result = or_()
    if i != len(toks):
        raise Unsupported(f"trailing tokens in {expr!r}")
    return result


_INTERP = re.compile(r"\$\{\{(.*?)\}\}")


def interpolate(text, ctx: dict) -> str:
    def one(m):
        v = evaluate(m.group(1), ctx)
        return "" if v is None else str(v).lower() if isinstance(v, bool) else str(v)
    return _INTERP.sub(one, str(text))


def condition(cond, ctx: dict, status: str) -> bool:
    """A step's or job's `if:`. With no status function GitHub adds success()."""
    if cond is None:
        return status == "success"
    text = str(cond).strip()
    if text.startswith("${{") and text.endswith("}}"):
        text = text[3:-2]
    uses_status = re.search(r"\b(always|success|failure|cancelled)\(", text)
    value = bool(evaluate(text, ctx, status))
    return value if uses_status else (value and status == "success")


# ---------------------------------------------------------------- the plan

def check_keys(where: str, d: dict, allowed: set) -> None:
    extra = set(d) - allowed
    if extra:
        raise Unsupported(f"{where}: unsupported key(s) {sorted(extra)}")


def plan_jobs(wf: dict) -> list:
    """Expand ci.yml into job instances, refusing anything the runner does not implement."""
    wf = {("on" if k in (True, "true") else k): v for k, v in wf.items()}  # YAML 1.1 reads `on` as true; JSON then spells it "true"
    check_keys("workflow", wf, WORKFLOW_KEYS)
    shell = ((wf.get("defaults") or {}).get("run") or {}).get("shell", "bash")
    if shell != "bash":
        raise Unsupported(f"defaults.run.shell is {shell!r}; only bash is implemented")
    jobs = []
    for jid, job in (wf.get("jobs") or {}).items():
        check_keys(f"job {jid}", job, JOB_KEYS)
        runs_on = job.get("runs-on")
        strategy = job.get("strategy") or {}
        check_keys(f"job {jid} strategy", strategy, {"fail-fast", "matrix"})
        matrix = strategy.get("matrix") or {}
        if not isinstance(matrix, dict) or any(k in matrix for k in ("include", "exclude")):
            raise Unsupported(f"job {jid}: matrix include/exclude is not implemented")
        keys = sorted(matrix)
        combos = [dict(zip(keys, vals)) for vals in itertools.product(*(matrix[k] for k in keys))] or [{}]
        for step_n, step in enumerate(job.get("steps") or []):
            check_keys(f"job {jid} step {step_n + 1}", step, STEP_KEYS)
            if ("run" in step) == ("uses" in step):
                raise Unsupported(f"job {jid} step {step_n + 1}: needs exactly one of run/uses")
            if "uses" in step and not str(step["uses"]).startswith(ACTIONS):
                raise Unsupported(f"job {jid} step {step_n + 1}: action {step['uses']!r} is not implemented")
        needs = job.get("needs") or []
        needs = [needs] if isinstance(needs, str) else list(needs)
        for combo in combos:
            mctx = {f"matrix.{k}": v for k, v in combo.items()}
            name = interpolate(job.get("name", jid), mctx)
            ro = interpolate(runs_on, mctx)
            if ro not in ("ubuntu-latest", "macos-latest"):
                raise Unsupported(f"job {name}: runs-on {ro!r} is not implemented")
            jobs.append({"id": jid, "name": name, "matrix": combo, "runs_on": ro, "needs": needs,
                         "if": job.get("if"), "timeout": int(job.get("timeout-minutes", 360)) * 60,
                         "steps": job.get("steps") or []})
    if not jobs:
        raise Unsupported("ci.yml has no jobs")
    return jobs


def status_payloads(results: dict, elapsed: dict) -> list:
    """One status per job instance. Anything but a clean success posts as failure."""
    out = []
    for name in sorted(results):
        ok = results[name] == "success"
        out.append({"context": name, "state": "success" if ok else "failure",
                    "description": f"local run: {results[name]} in {elapsed.get(name, 0):.0f}s"})
    return out


# ---------------------------------------------------------------- helpers

def sh(cmd, **kw) -> str:
    return subprocess.run(cmd, check=True, text=True, capture_output=True, **kw).stdout.strip()


def denylist(common_dir: Path, top: Path) -> str:
    for cand in (top / ".denylist.local", common_dir.parent / ".denylist.local"):
        if cand.is_file():
            pats = [ln.strip() for ln in cand.read_text(encoding="utf-8").splitlines()
                    if ln.strip() and not ln.lstrip().startswith("#")]
            if pats:
                return "|".join(pats)
    raise SystemExit("local-ci: no .denylist.local with a pattern (checkout or main checkout): CI's "
                     "SOTA_DENYLIST secret would be empty, and ci.yml fails a trusted run on that")


def image_for(log) -> str:
    digest = hashlib.sha256(CONTAINERFILE.read_bytes()).hexdigest()[:16]
    tag = f"localhost/sota-local-ci:{digest}"
    built = subprocess.run(["podman", "image", "inspect", tag, "--format",
                            '{{index .Labels "sota-local-ci.built"}}'], text=True, capture_output=True)
    age = time.time() - int(built.stdout.strip() or 0) if built.returncode == 0 else None
    if age is not None and age < IMAGE_MAX_AGE_S:
        log(f"image {tag}: cached, built {age / 3600:.1f} h ago")
        return tag
    log(f"image {tag}: {'older than 7 days' if age is not None else 'not built'}; building with --pull")
    subprocess.run(["podman", "build", "-q", "--pull=always", "--label",
                    f"sota-local-ci.built={int(time.time())}", "-t", tag,
                    "-f", str(CONTAINERFILE), str(CONTAINERFILE.parent)], check=True,
                   stdout=subprocess.DEVNULL)
    return tag


def make_clone(common_dir: Path, sha: str, dst: str, slug: str, prefix=(), merge=False) -> None:
    """A fresh repository at `sha` whose objects come from ours by alternates (nothing copied),
    with origin/* and tags as GitHub has them after our fetch, and no other refs. `prefix` runs
    each command inside a job's container (`podman exec NAME`), where `dst` is on the container's
    own disk: on podman machine's file mount the negative-control shards took ~19 minutes against
    ~5 on a hosted runner (2026-12-09)."""
    run = list(prefix)
    sh([*run, "git", "init", "-q", dst])
    sh([*run, "bash", "-c", 'printf "%s\\n" "$1" > "$2"', "_", str(common_dir / "objects"),
        f"{dst}/.git/objects/info/alternates"])
    sh([*run, "git", "-C", dst, "fetch", "-q", "--no-tags", str(common_dir),
        "+refs/remotes/origin/*:refs/remotes/origin/*", "+refs/tags/*:refs/tags/*"])
    sh([*run, "git", "-C", dst, "remote", "add", "origin", f"https://github.com/{slug}.git"])
    if not merge:
        sh([*run, "git", "-C", dst, "-c", "advice.detachedHead=false", "checkout", "-q", "--detach", sha])
        if sh([*run, "git", "-C", dst, "rev-parse", "HEAD"]) != sha:
            raise SystemExit(f"local-ci: the clone in {dst} is not at {sha}")
        return
    # A pull_request job on GitHub checks out a merge of the head into main (HEAD^1 main, HEAD^2
    # the head), and check-published-names.sh lists the PR's commits from that shape. Build the same
    # commit. The head already contains origin/main, so its tree must equal the head's: assert it.
    sh([*run, "git", "-C", dst, "-c", "advice.detachedHead=false", "checkout", "-q", "--detach",
        "refs/remotes/origin/main"])
    sh([*run, "git", "-C", dst, "-c", "user.name=local-ci", "-c", "user.email=local-ci@localhost",
        "merge", "-q", "--no-ff", "--no-edit", sha])
    if sh([*run, "git", "-C", dst, "rev-parse", "HEAD^2"]) != sha or \
            sh([*run, "git", "-C", dst, "rev-parse", "HEAD^{tree}"]) != sh([*run, "git", "-C", dst, "rev-parse", f"{sha}^{{tree}}"]):
        raise SystemExit(f"local-ci: the merge commit in {dst} does not carry {sha}'s tree")


# ---------------------------------------------------------------- running a job

class Runner:
    def __init__(self, args, run_dir, sha, ctx_base, common_dir, slug, image, secret):
        self.args, self.run_dir, self.sha = args, run_dir, sha
        self.ctx_base, self.common_dir, self.slug = ctx_base, common_dir, slug
        self.image, self.secret = image, secret
        self.results, self.elapsed = {}, {}
        self.lock = threading.Lock()
        self.start_lock = threading.Lock()
        self.artifacts = run_dir / "artifacts"

    def say(self, msg):
        with self.lock:
            print(f"[{time.strftime('%H:%M:%S')}] {clean(msg)}", flush=True)

    def run_job(self, job) -> str:
        name, slugname = job["name"], re.sub(r"[^a-z0-9]+", "-", job["name"].lower()).strip("-")
        jdir = self.run_dir / slugname
        (jdir / "tmp").mkdir(parents=True)
        log = open(jdir / "log", "w", encoding="utf-8")
        linux = job["runs_on"] == "ubuntu-latest"
        ctx = dict(self.ctx_base)
        ctx.update({f"matrix.{k}": v for k, v in job["matrix"].items()})
        ctx.update({"runner.temp": str(jdir / "tmp"), "runner.os": "Linux" if linux else "macOS",
                    "secrets.SOTA_DENYLIST": self.secret})
        for need in job["needs"]:
            states = [r for n, r in self.results.items() if self.ids.get(n) == need]
            ctx[f"needs.{need}.result"] = ("success" if states and all(s == "success" for s in states)
                                           else "failure")
        if job["if"] is not None and not condition(job["if"], ctx, "success"):
            log.write("job skipped by its if:\n")
            return "skipped"
        # Linux: the tree lives on the container's own disk; only logs, step scripts and
        # RUNNER_TEMP (artifacts) cross the file mount.
        src = Path("/home/runner/work/src") if linux else jdir / "src"
        env = {"CI": "true", "GITHUB_ACTIONS": "true", "GITHUB_WORKSPACE": str(src),
               "GITHUB_REPOSITORY": self.slug, "GITHUB_SHA": self.sha,
               "GITHUB_EVENT_NAME": ctx["github.event_name"], "RUNNER_TEMP": str(jdir / "tmp"),
               "RUNNER_OS": ctx["runner.os"], "GITHUB_BASE_REF": "main" if self.args.pr else "",
               "GITHUB_HEAD_REF": self.ctx_base.get("_head_ref", "")}
        deadline = time.monotonic() + job["timeout"]
        cname = None
        if linux:
            cname = f"{CONTAINER_PREFIX}{self.run_dir.name}-{slugname}"[:120]
            with self.start_lock:  # eight concurrent starts made one exit 126 (2026-12-09)
                sh(["podman", "run", "-d", "--rm", "--name", cname, *USERNS, *CONTAINER_LIMITS,
                "-v", f"{self.common_dir}:{self.common_dir}:ro", "-v", f"{jdir}:{jdir}",
                    "-v", f"{PIP_VOLUME}:/home/runner/.cache/pip", "-w", "/home/runner",
                    self.image, "sleep", "infinity"])
            make_clone(self.common_dir, self.sha, str(src), self.slug, ("podman", "exec", cname),
                       merge=bool(self.args.pr))
        else:
            make_clone(self.common_dir, self.sha, str(src), self.slug, merge=bool(self.args.pr))
        status = "success"
        try:
            for n, step in enumerate(job["steps"], 1):
                label = step.get("name") or step.get("uses") or f"step {n}"
                if not condition(step.get("if"), ctx, status):
                    log.write(f"\n=== [{n}] {label}: skipped by if:\n")
                    continue
                log.write(f"\n=== [{n}] {label}\n")
                log.flush()
                if "uses" in step:
                    ok = self.action(step, ctx, log)
                else:
                    ok = self.shell_step(step, ctx, env, src, jdir, n, cname, deadline, log)
                if not ok:
                    status = "failure"
                    log.write(f"=== [{n}] FAILED\n")
        except subprocess.TimeoutExpired:
            log.write(f"\n=== job exceeded timeout-minutes ({job['timeout'] // 60})\n")
            status = "failure"
        finally:
            log.close()
            if cname:
                subprocess.run(["podman", "rm", "-f", "-t", "0", cname], capture_output=True)
        return status

    def shell_step(self, step, ctx, env, src, jdir, n, cname, deadline, log) -> bool:
        script = jdir / f"step-{n}.sh"
        script.write_text(str(step["run"]), encoding="utf-8")
        senv = dict(env)
        for k, v in (step.get("env") or {}).items():
            senv[k] = interpolate(v, ctx)
        left = deadline - time.monotonic()
        if left <= 0:
            raise subprocess.TimeoutExpired("job", 0)
        if cname:
            # Single-line values go in an env file, not -e: the denylist secret would otherwise sit
            # in podman's argv, which any local process can read (mode 0600, deleted after the step).
            # An env file cannot carry a newline, so a multi-line value (the PR body: public text)
            # goes as -e; a multi-line secret is refused rather than exposed.
            envf = jdir / f"step-{n}.env"
            multi = []
            fd = os.open(envf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                for k, v in senv.items():
                    if "\n" not in v:
                        fh.write(f"{k}={v}\n")
                    elif self.secret and self.secret in v:
                        raise Unsupported(f"env {k} carries the secret across lines; refusing to pass it in argv")
                    else:
                        multi += ["-e", f"{k}={v}"]
            try:
                proc = subprocess.run(["podman", "exec", "-w", str(src), "--env-file", str(envf), *multi,
                                       cname, *BASH, str(script)],
                                      stdout=log, stderr=subprocess.STDOUT, timeout=left)
            finally:
                envf.unlink()
        else:
            host = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG", "USER", "LOGNAME")
                    if k in os.environ}
            proc = subprocess.run([*BASH, str(script)], cwd=src, env={**host, **senv},
                                  stdout=log, stderr=subprocess.STDOUT, timeout=left)
        log.write(f"=== exit {proc.returncode}\n")
        return proc.returncode == 0

    def action(self, step, ctx, log) -> bool:
        uses, w = step["uses"], {k: interpolate(v, ctx) for k, v in (step.get("with") or {}).items()}
        if uses.startswith("actions/checkout@"):
            log.write("checkout: the job's clone is the commit, with full history and tags\n")
            return True
        if uses.startswith("actions/upload-artifact@"):
            files = sorted(glob.glob(w["path"]))
            if not files and w.get("if-no-files-found", "warn") == "error":
                log.write(f"upload-artifact: no file matches {w['path']}\n")
                return False
            dest = self.artifacts / w["name"]
            dest.mkdir(parents=True, exist_ok=True)
            n = 0
            for f in files:
                # Regular files only, never through a link: shutil.copy2 follows a symlink, so one
                # in an upload copied a host file's contents into the artifacts (external review
                # of v1.68.2, F-01). The macOS job is not sandboxed either: docs/LOCAL-CI.md.
                if os.path.islink(f) or not os.path.isfile(f):
                    log.write(f"upload-artifact: skipped {f}: not a regular file\n")
                    continue
                shutil.copy2(f, dest, follow_symlinks=False)
                n += 1
            log.write(f"upload-artifact {w['name']}: {n} file(s)\n")
            return True
        dest = Path(w["path"])
        dest.mkdir(parents=True, exist_ok=True)
        names = [d for d in sorted(os.listdir(self.artifacts)) if fnmatch.fnmatch(d, w["pattern"])] \
            if self.artifacts.is_dir() else []
        for d in names:
            target = dest if str(w.get("merge-multiple", "false")).lower() == "true" else dest / d
            target.mkdir(parents=True, exist_ok=True)
            for f in (self.artifacts / d).iterdir():
                if f.is_symlink() or not f.is_file():
                    log.write(f"download-artifact: skipped {f.name}: not a regular file\n")
                    continue
                shutil.copy2(f, target, follow_symlinks=False)
        log.write(f"download-artifact {w['pattern']}: {len(names)} artifact(s)\n")
        return True

    def run_all(self, jobs) -> None:
        self.ids = {j["name"]: j["id"] for j in jobs}
        pending, futs = list(jobs), {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.args.parallel) as pool:
            while pending or futs:
                done_ids = {self.ids[n] for n in self.results}
                for job in list(pending):
                    blockers = [j for j in jobs if j["id"] in job["needs"] and j["name"] not in self.results]
                    if not blockers:
                        pending.remove(job)
                        self.say(f"start  {job['name']} ({'container' if job['runs_on'] == 'ubuntu-latest' else 'this Mac'})")
                        futs[pool.submit(self.timed, job)] = job
                if not futs:
                    raise SystemExit(f"local-ci: jobs wait on needs that never run: {[j['name'] for j in pending]} ({done_ids})")
                done, _ = concurrent.futures.wait(futs, return_when=concurrent.futures.FIRST_COMPLETED)
                for f in done:
                    job = futs.pop(f)
                    self.results[job["name"]] = f.result()
                    self.say(f"{self.results[job['name']]:<7} {job['name']} ({self.elapsed[job['name']]:.0f}s)")

    def timed(self, job) -> str:
        t0 = time.monotonic()
        try:
            return self.run_job(job)
        except (Unsupported, subprocess.CalledProcessError, OSError) as e:
            detail = getattr(e, "stderr", None) or ""
            with open(self.run_dir / "errors.log", "a", encoding="utf-8") as fh:
                fh.write(f"{job['name']}: {e}\n{detail}\n")
            return "error"
        finally:
            self.elapsed[job["name"]] = time.monotonic() - t0


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--pr", type=int, help="test this pull request's head")
    g.add_argument("--ref", help="test this commit (a push to main: --ref origin/main)")
    ap.add_argument("--post", action="store_true", help="post each job's result as a commit status")
    ap.add_argument("--jobs", help="comma-separated job names to run (never posts)")
    ap.add_argument("--parallel", type=int, default=8)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not (a.pr or a.ref):
        ap.error("give --pr N or --ref REF")
    if a.post and a.jobs:
        ap.error("--post needs the whole workflow: drop --jobs")
    if a.ref and a.ref.startswith("-"):
        ap.error("--ref must name a commit, not an option")  # it reaches git as an argument

    top = Path(sh(["git", "rev-parse", "--show-toplevel"], cwd=HERE))
    common = Path(sh(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=HERE))
    slug = sh(["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"], cwd=top)
    sh(["git", "-C", str(common), "fetch", "-q", "origin", "--tags"])
    ctx = {"github.repository": slug}
    if a.pr:
        pr = json.loads(sh(["gh", "pr", "view", str(a.pr), "--json",
                            "headRefOid,headRefName,title,body,isCrossRepository,state"], cwd=top))
        if pr["isCrossRepository"]:
            raise SystemExit(f"local-ci: #{a.pr} comes from a fork; its code would run on this machine. Refused.")
        if pr["state"] != "OPEN":
            raise SystemExit(f"local-ci: #{a.pr} is {pr['state']}")
        sh(["git", "-C", str(common), "fetch", "-q", "origin", f"+refs/pull/{a.pr}/head:refs/local-ci/pr-{a.pr}"])
        sha = sh(["git", "-C", str(common), "rev-parse", f"refs/local-ci/pr-{a.pr}"])
        if sha != pr["headRefOid"]:
            raise SystemExit(f"local-ci: fetched {sha[:12]} but #{a.pr}'s head is {pr['headRefOid'][:12]}")
        ctx.update({"github.event_name": "pull_request", "github.event.pull_request.number": str(a.pr),
                    "github.event.pull_request.title": pr["title"], "github.event.pull_request.body": pr["body"],
                    "github.event.pull_request.head.repo.full_name": slug, "_head_ref": pr["headRefName"]})
    else:
        sha = sh(["git", "-C", str(common), "rev-parse", f"{a.ref}^{{commit}}"])
        ctx.update({"github.event_name": "push"})
    ctx["github.sha"] = sha
    if subprocess.run(["git", "-C", str(common), "merge-base", "--is-ancestor", "refs/remotes/origin/main", sha]).returncode:
        raise SystemExit(f"local-ci: {sha[:12]} does not contain origin/main; rebase it first "
                         "(a rebase-merge lands it on top of main, so that is the tree to test)")

    wf_text = sh(["git", "-C", str(common), "show", f"{sha}:.github/workflows/ci.yml"])
    run_id = time.strftime("%Y%m%d-%H%M%S-") + sha[:8]
    run_dir = STATE / "runs" / run_id
    run_dir.mkdir(parents=True)
    print(f"local-ci: {slug} @ {sha[:12]} ({'#' + str(a.pr) if a.pr else a.ref}); logs in {run_dir}")
    image = image_for(lambda m: print(f"local-ci: {m}"))
    subprocess.run(["podman", "volume", "create", "--ignore", PIP_VOLUME], check=True, stdout=subprocess.DEVNULL)
    wf = json.loads(subprocess.run(["podman", "run", "--rm", "-i", image, "python3", "-c",
                                    "import sys,yaml,json;json.dump(yaml.safe_load(sys.stdin),sys.stdout)"],
                                   input=wf_text, text=True, capture_output=True, check=True).stdout)
    jobs = plan_jobs(wf)
    if a.jobs:
        want = {s.strip() for s in a.jobs.split(",")}
        unknown = want - {j["name"] for j in jobs}
        if unknown:
            raise SystemExit(f"local-ci: no such job(s): {sorted(unknown)}; have {[j['name'] for j in jobs]}")
        jobs = [j for j in jobs if j["name"] in want]
    if sys.platform != "darwin" and any(j["runs_on"] == "macos-latest" for j in jobs):
        raise SystemExit("local-ci: a macos-latest job needs this to run on a Mac")
    print(f"local-ci: {len(jobs)} job(s) planned: " + ", ".join(clean(j["name"]) for j in jobs))

    r = Runner(a, run_dir, sha, ctx, common, slug, image, denylist(common, top))
    t0 = time.monotonic()
    r.run_all(jobs)
    total = time.monotonic() - t0
    passed = sum(1 for v in r.results.values() if v == "success")
    record = {"sha": sha, "pr": a.pr, "ref": a.ref, "image": image, "results": r.results,
              "elapsed_s": {k: round(v, 1) for k, v in r.elapsed.items()}, "wall_s": round(total, 1),
              "subset": bool(a.jobs), "posted": False}
    print(f"\nlocal-ci: {passed} of {len(jobs)} job(s) passed, {len(jobs) - passed} did not, in {total:.0f}s")
    for name, res in sorted(r.results.items()):
        print(f"  {res:<8} {clean(name)}")
        if res != "success":
            logf = run_dir / re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") / "log"
            if logf.exists():
                print("    ... " + "\n    ... ".join(log_tail(logf)))
    if (run_dir / "errors.log").exists():
        print(clean((run_dir / "errors.log").read_text(encoding="utf-8", errors="replace")))

    if a.post:
        if a.pr:
            head = sh(["gh", "pr", "view", str(a.pr), "--json", "headRefOid", "--jq", ".headRefOid"], cwd=top)
            if head != sha:
                print(f"local-ci: NOT posting: #{a.pr} moved to {head[:12]} during the run")
                a.post = False
        if a.post:
            for p in status_payloads(r.results, r.elapsed):
                sh(["gh", "api", "-X", "POST", f"repos/{slug}/statuses/{sha}", "-f", f"state={p['state']}",
                    "-f", f"context={p['context']}", "-f", f"description={p['description']}"])
            record["posted"] = True
            print(f"local-ci: posted {len(r.results)} status(es) to {sha[:12]}")
    (run_dir / "record.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    runs = sorted((STATE / "runs").iterdir())
    for old in runs[:-KEEP_RUNS]:
        shutil.rmtree(old, ignore_errors=True)
    return 0 if passed == len(jobs) else 1


# Text from the commit under test (job and step names, a job's log, an error it raised) reaches
# the maintainer's terminal. A pull request can write ESC, C1 and bidi controls into any of them:
# clear the screen, hide a failure line, retitle the window, or set the clipboard via OSC 52
# (CWE-150, sota-cli-ux rules/02 section 4). Escape them; \n and \t pass.
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def clean(text) -> str:
    return _CTRL.sub(lambda m: "\\x%02x" % ord(m.group()) if ord(m.group()) < 256 else "\\u%04x" % ord(m.group()), str(text))


def log_tail(path: Path, n: int = 25) -> list[str]:
    """The last n lines of a job's log, escaped for the terminal."""
    return [clean(x) for x in path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]]


# ---------------------------------------------------------------- self-test

def self_test() -> int:
    """Known-bads first: every refusal must fire, for its own reason."""
    fails = 0

    def check(label, cond):
        nonlocal fails
        print(f"  {'ok  ' if cond else 'FAIL'} {label}")
        fails += 0 if cond else 1

    def raises(label, fn, needle):
        try:
            fn()
        except Unsupported as e:
            check(f"{label} (refused: {e})", needle in str(e))
            return
        check(f"{label} (NOT refused)", False)

    ctx = {"github.event_name": "pull_request", "runner.os": "Linux", "github.repository": "o/r",
           "github.event.pull_request.head.repo.full_name": "o/r", "matrix.os": "macos-latest",
           "needs.x.result": "failure"}
    check("== is case-insensitive", evaluate("runner.os == 'linux'", ctx) is True)
    check("|| over a false left side", evaluate("github.event_name == 'push' || github.event.pull_request.head.repo.full_name == github.repository", ctx) is True)
    check("&& with a false side", evaluate("runner.os == 'Linux' && github.event_name == 'push'", ctx) is False)
    check("!= and !", evaluate("!(runner.os != 'Linux')", ctx) is True)
    check("interpolation", interpolate("x ${{ matrix.os }} y", ctx) == "x macos-latest y")
    check("no if: runs after success", condition(None, ctx, "success") is True)
    check("no if: skips after a failure", condition(None, ctx, "failure") is False)
    check("plain if: skips after a failure", condition("runner.os == 'Linux'", ctx, "failure") is False)
    check("always() runs after a failure", condition("always()", ctx, "failure") is True)
    check("a failed need reads failure", evaluate("needs.x.result", ctx) == "failure")
    raises("unknown context", lambda: evaluate("github.actor == 'x'", ctx), "unknown context")
    raises("unknown function", lambda: evaluate("contains(github.event_name, 'p')", ctx), "cannot parse")
    raises("junk expression", lambda: evaluate("runner.os === 'x'", ctx), "cannot parse")

    def wf(**over):
        job = {"name": "J ${{ matrix.os }}", "runs-on": "${{ matrix.os }}", "timeout-minutes": 5,
               "strategy": {"matrix": {"os": ["ubuntu-latest", "macos-latest"]}},
               "steps": [{"uses": "actions/checkout@abc"}, {"name": "s", "run": "true"}]}
        job.update(over)
        return {"name": "CI", True: {"push": None}, "jobs": {"j": job}}

    jobs = plan_jobs(wf())
    check("matrix expands into named instances", [j["name"] for j in jobs] == ["J ubuntu-latest", "J macos-latest"])
    raises("unknown step key", lambda: plan_jobs(wf(steps=[{"run": "true", "continue-on-error": True}])), "unsupported key")
    raises("unknown job key", lambda: plan_jobs(wf(services={"db": {}})), "unsupported key")
    raises("unknown action", lambda: plan_jobs(wf(steps=[{"uses": "actions/cache@abc"}])), "not implemented")
    raises("unknown runner", lambda: plan_jobs(wf(**{"name": "J", "runs-on": "windows-latest", "strategy": {}})), "runs-on")
    raises("matrix include", lambda: plan_jobs(wf(strategy={"matrix": {"include": [{"a": 1}]}})), "include/exclude")
    raises("a non-bash default shell", lambda: plan_jobs({**wf(), "defaults": {"run": {"shell": "pwsh"}}}), "only bash")
    raises("no jobs", lambda: plan_jobs({"name": "CI", "jobs": {}}), "no jobs")
    p = {x["context"]: x["state"] for x in status_payloads({"a": "success", "b": "failure", "c": "error", "d": "skipped"}, {})}
    check("only a success posts success", p == {"a": "success", "b": "failure", "c": "failure", "d": "failure"})
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        lf = Path(td) / "log"
        lf.write_text("ok line\n\x1b[2Jcleared\x1b]52;c;cGF5bG9hZA==\x07 \x85nel \u202eevil\n", encoding="utf-8")
        tail = "\n".join(log_tail(lf))
        check("a job log reaches the terminal with ESC, C1 and bidi escaped (CWE-150)",
              not any(c in tail for c in ("\x1b", "\x07", "\x85", "\u202e")) and "\\x1b[2J" in tail)
    print(f"local-ci self-test: {'FAIL' if fails else 'PASS'} ({fails} failed)")
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Unsupported as e:
        sys.exit(f"local-ci: ci.yml uses something this runner does not implement, so nothing ran: {e}")
