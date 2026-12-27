#!/usr/bin/env python3
"""Does an instruction file change what a model writes? Test any AGENTS.md, CLAUDE.md or skill.

It gives a model the same tasks with no instructions, with the old version of your file (from git)
and with the new one, and has a judge model mark every answer against your own criteria without
knowing which version produced it. Guide: docs/TEST-YOUR-INSTRUCTIONS.md.

  plan    print the versions, their sizes and the number of model calls; sends nothing
  run     check the judge, build the answers, judge them, print the report. Resumes where it stopped
  report  print the report again from --out

The judge comes first: every task carries a `good` and a `bad` answer, and the judge must find all
criteria in the good one and none in the bad one, or nothing is built. Building and judging are
separate phases, because a desktop server holds one large model at a time.

It judges by READING. It runs no code and no agent, so it cannot tell you that an answer works.

Server: any OpenAI-compatible one. EVALS_LOCAL_URL and EVALS_LOCAL_KEY (evals/_local.py).
Usage: python3 evals/run-instruction-ab.py plan --file F [--file F2] [--old REF] --tasks T.jsonl
       python3 evals/run-instruction-ab.py run  --file F [--old REF] --tasks T.jsonl --model BUILDER
              --judge JUDGE --out RESULTS.jsonl [--samples N] [--jobs N] [--kwargs JSON] [--judge-kwargs JSON]
       python3 evals/run-instruction-ab.py report --out RESULTS.jsonl
Exit: 0 done; 1 a check or a call failed, with the reason; 2 wrong usage; 130 stopped by Ctrl-C.
"""
import argparse
import collections
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys

import _local
import _rawlog
import _stats

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("lab", os.path.join(HERE, "run-local-ab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)
ARMS = ("none", "old", "new")
PAIRS = (("old", "new"), ("none", "new"), ("none", "old"))


def load_tasks(path):
    """Tasks as {id: task}. Every field is checked here, before any call is made."""
    tasks = {}
    with open(path, encoding="utf-8") as f:
        for n, ln in enumerate(f, 1):
            if not ln.strip() or ln.startswith("#"):
                continue
            try:
                t = json.loads(ln)
            except ValueError as e:
                sys.exit(f"FAIL: {path}:{n} is not JSON: {e}")
            if not isinstance(t, dict):
                sys.exit(f"FAIL: {path}:{n} is not a JSON object")
            for k in ("id", "task", "good", "bad"):
                if not isinstance(t.get(k), str) or not t[k].strip():
                    sys.exit(f"FAIL: {path}:{n} needs a non-empty text field '{k}'")
            c = t.get("criteria")
            if not isinstance(c, list) or not c or not all(isinstance(x, str) and x.strip() for x in c):
                sys.exit(f"FAIL: {path}:{n} needs 'criteria', a list of texts")
            if t["id"] in tasks:
                sys.exit(f"FAIL: {path}:{n} repeats the id {t['id']!r}")
            tasks[t["id"]] = {k: t[k] for k in ("id", "task", "good", "bad", "criteria")}
    if not tasks:
        sys.exit(f"FAIL: no tasks in {path}")
    return tasks


def git(folder, *args):
    r = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else None


def versions(files, old):
    """({arm: instruction text}, the old commit or None)."""
    def join(parts):
        return parts[0][1] if len(parts) == 1 else "\n\n".join(f"===== {n} =====\n{t}" for n, t in parts)
    new, before, commit = [], [], None
    for path in files:
        path = os.path.abspath(path)
        folder, name = os.path.split(path)
        with open(path, encoding="utf-8") as f:
            new.append((name, f.read()))
        if old:
            commit = (git(folder, "rev-parse", "--verify", "--quiet", "--end-of-options", old + "^{commit}") or "").strip()
            if not commit:
                sys.exit(f"FAIL: {old!r} is not a commit in the repository that holds {path}")
            text = git(folder, "show", f"{commit}:./{name}")
            if text is None:
                sys.exit(f"FAIL: {name} does not exist at {old}. For a new file, leave out --old")
            before.append((name, text))
    out = {"none": "", "new": join(new)}
    if old:
        out["old"] = join(before)
        if out["old"] == out["new"]:
            sys.exit(f"FAIL: the file is the same at {old} and now, so old against new would measure nothing")
    if not out["new"].strip():
        sys.exit("FAIL: the instruction file is empty")
    return out, commit


def prompt_for(task, text):
    if not text:
        return task["task"]
    return ("Follow these instructions while you do the request below.\n\n===== INSTRUCTIONS =====\n"
            f"{text}\n\n===== REQUEST =====\n{task['task']}")


def looks_like_code(text):
    """An estimate: a fenced block, or three lines that end or start the way code does."""
    if re.search(r"^\s*(```|~~~)", text, re.M):
        return True
    return len(re.findall(r"^.*[;{}]\s*$|^\s*(?:def|class|import|from|function|func|fn|const|let|return)\b.*[\w)\]:]$",
                          text, re.M)) >= 3


def sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def settings(a, tasks, texts, commit):
    """What must stay the same for two runs to share one results file."""
    return {"kind": "meta", "files": [os.path.basename(f) for f in a.file], "old": commit,
            "versions": {arm: sha(t) for arm, t in texts.items()}, "tasks": tasks,
            "model": a.model, "judge": a.judge, "kwargs": a.kwargs, "judge_kwargs": a.judge_kwargs,
            "temp": a.temp, "max_tokens": a.max_tokens}


def verdict(meta, task, artifact):
    """[bool] per criterion from the judge, which sees the task and the answer and nothing else."""
    who = argparse.Namespace(model=meta["judge"], max_tokens=meta["max_tokens"], kwargs=meta["judge_kwargs"])
    case = {"task": task["task"], "rubric": task["criteria"], "pressure": {"": ""}}
    v = lab.judge_one(who, case, "", artifact)
    if v is None:
        raise RuntimeError(f"{task['id']}: the judge gave no readable verdict")
    return v


def check_judge(a, meta):
    done = {(r["task"], r["which"]) for r in lab.read(a.out) if r["kind"] == "check" and r["ok"]}
    todo = [(t, w) for t in meta["tasks"].values() for w in ("good", "bad") if (t["id"], w) not in done]
    wrong = []
    print(f"1/3 judge check: {len(todo)} to do, {len(done)} done")

    def one(item):
        t, which = item
        v = verdict(meta, t, t[which])
        ok = all(v) if which == "good" else not any(v)
        if not ok:
            wrong.append(f"{t['id']}: in the {which} answer the judge found {sum(v)} of {len(v)} criteria: "
                         + "; ".join(c for c, x in zip(t["criteria"], v) if x != (which == "good")))
        lab.append(a.out, {"kind": "check", "task": t["id"], "which": which, "verdicts": v, "ok": ok})
        return f"{t['id']} {which} {'ok' if ok else 'WRONG'}"
    lab.pool(a, todo, one)
    if wrong:
        sys.exit("FAIL: the judge cannot tell your good and bad answers apart, so nothing was built. Make the "
                 "criterion or the answer clearer, or use another judge:\n  " + "\n  ".join(sorted(wrong)))


def build(a, meta, texts):
    done = {tuple(r["cell"]) for r in lab.read(a.out) if r["kind"] == "build"}
    todo = [(t, arm, s) for s in range(a.samples) for t in meta["tasks"].values()
            for arm in ARMS if arm in texts and (t["id"], arm, s) not in done]
    print(f"2/3 answers: {len(todo)} to do, {len(done)} done")

    def one(item):
        t, arm, s = item
        r = _local.chat(__file__, a.model, prompt_for(t, texts[arm]), a.max_tokens, a.temp, a.kwargs)
        lab.append(a.out, {"kind": "build", "cell": [t["id"], arm, s], "finish": r["finish"],
                           "usage": r["usage"], "secs": r["secs"], "artifact": _rawlog.scrub_secrets(r["text"])})
        return f"{t['id']} {arm} {s} {r['finish']} {r['secs']}s"
    lab.pool(a, todo, one)


def judge(a, meta):
    rows = lab.read(a.out)
    done = {tuple(r["cell"]) for r in rows if r["kind"] == "judge"}
    todo = [r for r in rows if r["kind"] == "build" and r["finish"] == "stop" and tuple(r["cell"]) not in done]
    print(f"3/3 verdicts: {len(todo)} to do, {len(done)} done")

    def one(r):
        v = verdict(meta, meta["tasks"][r["cell"][0]], r["artifact"])
        lab.append(a.out, {"kind": "judge", "cell": r["cell"], "verdicts": v})
        return f"{r['cell'][0]} {sum(v)}/{len(v)}"
    lab.pool(a, todo, one)


def report(a):
    rows = lab.read(a.out)
    if not rows or rows[0]["kind"] != "meta":
        sys.exit(f"FAIL: {a.out} is not a results file of this script")
    meta, builds = rows[0], [r for r in rows if r["kind"] == "build"]
    score = collections.defaultdict(list)
    for r in rows:
        if r["kind"] == "judge":
            score[tuple(r["cell"][:2])].append(r["verdicts"])
    arms = [x for x in ARMS if x in meta["versions"]]
    scored = sum(map(len, score.values()))
    cut = sum(r["finish"] != "stop" for r in builds)
    print(f"\n{', '.join(meta['files'])}: old is {(meta['old'] or 'not tested')[:12]}; builder {meta['model']}, "
          f"judge {meta['judge']}\n{len(meta['tasks'])} task(s), {len(builds)} answers: {scored} scored, "
          f"{cut} cut off at the length limit, {len(builds) - scored - cut} not judged yet")
    print("Score: the share of your criteria the judge found. [lowest-highest answer]")
    mean = {}
    for t in meta["tasks"].values():
        print(f"\n{t['id']}")
        for arm in arms:
            each = [sum(v) / len(v) for v in score[(t["id"], arm)]]
            if each:
                mean[(t["id"], arm)] = sum(each) / len(each)
                print(f"  {arm:<5} {mean[(t['id'], arm)]:.2f} [{min(each):.2f}-{max(each):.2f}] over {len(each)} answer(s)")
            else:
                print(f"  {arm:<5} no scored answer")
        for i, c in enumerate(t["criteria"]):
            print("    " + "  ".join(f"{arm} {sum(v[i] for v in score[(t['id'], arm)])}/{len(score[(t['id'], arm)])}"
                                     for arm in arms) + f"  {c}")
    print("\nDifference over the tasks both versions have a score for:")
    for x, y in PAIRS:
        if x in arms and y in arms:
            both = [t for t in meta["tasks"] if (t, x) in mean and (t, y) in mean]
            if not both:
                print(f"  {x} -> {y}: no task has both")
                continue
            r = _stats.paired_bootstrap([mean[(t, x)] for t in both], [mean[(t, y)] for t in both])
            print(f"  {x} -> {y}: {_stats.format_interval(r, 'tasks')}")
            if r["lo"] <= 0 <= r["hi"]:
                print("      The interval includes zero: this run does not show a difference.")
    prose = collections.Counter(r["cell"][1] for r in builds if not looks_like_code(r["artifact"]))
    print("\nAnswers without code (an estimate, no score was changed): "
          + ", ".join(f"{arm} {prose[arm]}/{sum(r['cell'][1] == arm for r in builds)}" for arm in arms))
    if meta["model"] == meta["judge"]:
        print("WARNING: the same model wrote and judged the answers. A model can favour its own work; "
              "use another judge before you rely on this.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("phase", choices=("plan", "run", "report"))
    ap.add_argument("--file", action="append", default=[], help="the instruction file; repeat for several")
    ap.add_argument("--old", help="git commit, branch or tag that holds the old version")
    ap.add_argument("--tasks")
    ap.add_argument("--model", help="writes the answers")
    ap.add_argument("--judge", help="marks them; use a different model")
    ap.add_argument("--out")
    ap.add_argument("--samples", type=int, default=3, help="answers per task and version")
    ap.add_argument("--temp", type=float, default=0.7)
    ap.add_argument("--max-tokens", type=int, default=16000)
    ap.add_argument("--kwargs", type=json.loads, default=None, help="the builder's chat_template_kwargs, as JSON")
    ap.add_argument("--judge-kwargs", type=json.loads, default=None, help="the same for the judge")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    need = {"plan": ("file", "tasks"), "run": ("file", "tasks", "model", "judge", "out"), "report": ("out",)}[a.phase]
    for n in need:
        if not getattr(a, n):
            ap.error(f"{a.phase} needs --{n}")
    if a.samples < 1 or a.jobs < 1:
        ap.error("--samples and --jobs must be at least 1")
    if a.phase == "report":
        return report(a)
    tasks = load_tasks(a.tasks)
    texts, commit = versions(a.file, a.old)
    answers = len(tasks) * len(texts) * a.samples
    if a.phase == "plan":
        for arm in ARMS:
            if arm in texts:
                print(f"  {arm:<5} {len(texts[arm]):>7} characters of instructions")
        print(f"plan: {2 * len(tasks)} calls to check the judge, {answers} answers, {answers} verdicts "
              "(more if a reply has to be asked for again). Nothing was sent.")
        return None
    _local.base_url()
    # Raw replies hold text from the user's own project: keep them beside the results, not in this checkout.
    os.environ.setdefault("EVALS_RAWLOG_DIR", os.path.abspath(a.out) + ".raw")
    meta, rows = settings(a, tasks, texts, commit), lab.read(a.out)
    if not rows:
        lab.append(a.out, meta)
    elif rows[0] != meta:
        changed = [k for k in meta if rows[0].get(k) != meta[k]]
        sys.exit(f"FAIL: {a.out} holds a run with other settings ({', '.join(changed)}). Use a new --out: "
                 "mixing them would compare different things")
    with contextlib.redirect_stdout(sys.stderr):   # stdout carries the report and nothing else
        check_judge(a, meta)
        build(a, meta, texts)
        judge(a, meta)
    return report(a)


if __name__ == "__main__":
    try:
        main()
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f"FAIL: {e}")
    except KeyboardInterrupt:
        print("stopped; the same command carries on from here", file=sys.stderr)
        sys.exit(130)
