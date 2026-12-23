#!/usr/bin/env python3
"""Competitor benchmark: SOTA vs. named competing guidance libraries, same task.

The completeness eval (run-completeness.py) is SOTA vs. an *unguided* model. This
adds competitor arms so we can say — with hard numbers — whether SOTA's guidance
produces more complete code than the most popular competing skill/rules libraries
on the same "build X" tasks. It reuses the SAME cases, rubric, and blind judge.

FAIRNESS — content-only, level playing field (deliberately conservative for SOTA):
  - Every GUIDED arm (SOTA and each competitor) gets the SAME neutral build wrapper
    ("apply this guidance, then review your code for completeness against it, don't
    ship incomplete code"). The wrapper names NO specific concern (naming e.g. rate
    limiting would leak SOTA's non-negotiables to competitors), so the ONLY variable
    is the pasted guidance content.
  - This does NOT give SOTA its self-audit forcing function (which lifts it to ~0.99
    in its own deployment, run-completeness.py). So SOTA's number here is a
    CONTENT-ONLY measure — if SOTA still wins, it is the guidance, not the method.
  - Each competitor's bundle is its best-matching content for "build a secure
    Python/FastAPI backend feature" (evals/cases/competitors.json), at a token
    budget comparable to a SOTA per-case arm. Competitor content is NOT vendored;
    pass --competitors-dir pointing at clones at the pinned SHAs.
  - Judge is opus-4.8, blind to which arm produced each artifact.

Auth: OPENROUTER_API_KEY (env or ./.env). Never printed/committed.
Usage: python3 evals/run-competitors.py --competitors-dir DIR [--build-model M]
       [--judge-model M] [--only ECC,claude-skills] [--out FILE]
"""
import argparse
import json
import os
import subprocess
import sys
import importlib.util

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Reuse the completeness harness (call/judge/load_cases/principle5).
_spec = importlib.util.spec_from_file_location(
    "run_completeness", os.path.join(ROOT, "evals/run-completeness.py"))
_rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_rc)

MANIFEST = os.path.join(ROOT, "evals/cases/competitors.json")

# Neutral, concern-agnostic build wrapper — identical for every guided arm.
NEUTRAL_BUILD = (
    "\n\n---\nBUILD PROCESS (follow it): apply the guidance above while writing the "
    "code. Before you finish, review your implementation against that guidance and "
    "general production best practice, and ADD anything it implies you are missing — "
    "or state explicitly why it is out of scope. Do not present incomplete code."
    "\n\nTask: ")


def read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def sota_bundle(case):
    """SOTA's per-case content: router principle 5 + the case's rules files."""
    ctx = "\n\n".join(read(os.path.join(ROOT, s)) for s in case["skills"])
    return f"{_rc.principle5()}\n\n{ctx}"


def competitor_bundle(comp, cdir):
    """Concatenate a competitor's manifest files from the local clone."""
    base = os.path.join(cdir, os.path.basename(comp["repo"]))
    parts = []
    for rel in comp["files"]:
        p = os.path.join(base, rel)
        if not os.path.exists(p):
            sys.exit(f"missing competitor file: {p}\n(clone {comp['repo']} at {comp['sha']} into {cdir})")
        parts.append(f"===== {rel} =====\n{read(p)}")
    # PIN WHAT YOU COMPARE AGAINST (found 2026-08-16): comp["sha"] appeared only
    # inside an error string, so every published competitor number rested on an
    # unverified clone — in a repo that pins ROUTER_BUILD_SHA for exactly this reason.
    head = subprocess.run(["git", "-C", base, "rev-parse", "HEAD"], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, check=False).stdout.strip()
    if not head:
        sys.exit(f"{comp['repo']}: {base} is not a git clone — cannot verify it sits at "
                 f"the pinned SHA {comp['sha'][:10]}. Refusing to run.")
    if not head.startswith(comp["sha"][:10]):
        sys.exit(f"{comp['repo']}: clone is at {head[:10]}, manifest pins "
                 f"{comp['sha'][:10]}. Refusing to publish a comparison against "
                 f"unpinned competitor content.")
    return "\n\n".join(parts)


def guided_prompt(bundle, task):
    return (f"Apply the following engineering guidance:\n\n{bundle}{NEUTRAL_BUILD}{task}")


def _spread(xs):
    lo, hi = min(xs), max(xs)
    mean = sum(xs) / len(xs)
    sd = (sum((x - mean) ** 2 for x in xs) / len(xs)) ** 0.5
    return mean, lo, hi, sd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--competitors-dir", required=True,
                    help="dir containing clones (ECC/, claude-skills/, awesome-cursorrules/)")
    ap.add_argument("--build-model", default="anthropic/claude-sonnet-4.6")
    ap.add_argument("--judge-model", default="anthropic/claude-opus-4.8")
    ap.add_argument("--only", default=None, help="comma list of competitor keys to run")
    ap.add_argument("--ids", default=None, help="comma list of case ids to run (subset)")
    ap.add_argument("--cases", default=None,
                    help="path to a completeness-style .jsonl (default: the backend set); "
                         "use e.g. evals/cases/completeness-frontend.jsonl for the breadth arm")
    ap.add_argument("--manifest", default=MANIFEST,
                    help="path to a competitor manifest json (must match the --cases domain)")
    ap.add_argument("--samples", type=int, default=1,
                    help="generations per (case,arm); mean recall reported. >1 needs --temp>0")
    ap.add_argument("--temp", type=float, default=0.0)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.samples > 1 and a.temp == 0.0:
        print("note: --samples>1 at --temp 0 gives identical deterministic runs; use --temp 0.7.\n")
    k = _rc.key()
    if a.cases:
        path = a.cases if os.path.isabs(a.cases) else os.path.join(ROOT, a.cases)
        cases = [json.loads(x) for x in open(path, encoding="utf-8")
                 if x.strip() and not x.startswith("#")]
    else:
        cases = _rc.load_cases()
    if a.ids:
        want = set(a.ids.split(","))
        cases = [c for c in cases if c["id"] in want]
    from _elapsed import note_work   # duration baseline needs a denominator
    note_work(len(cases), "cases")
    manifest = json.load(open(a.manifest, encoding="utf-8"))["competitors"]
    comps = list(manifest)
    # Provenance in the artifact, not just in a commit message: a reader must be able
    # to check what was compared without taking the runner's word for it.
    resolved_shas = {kk: manifest[kk]["sha"] for kk in manifest}
    if a.only:
        comps = [c for c in comps if c in a.only.split(",")]
    arms = ["without", "sota"] + comps
    print(f"build={a.build_model}  judge={a.judge_model}  cases={len(cases)}  arms={arms}  "
          f"samples={a.samples}  temp={a.temp}  (content-only, blind judge)\n")

    results, totals = {}, {arm: 0.0 for arm in arms}
    for c in cases:
        row = {"rubric_n": len(c["rubric"]), "arms": {}}
        for arm in arms:
            if arm == "without":
                prompt = c["task"]
            elif arm == "sota":
                prompt = guided_prompt(sota_bundle(c), c["task"])
            else:
                prompt = guided_prompt(competitor_bundle(manifest[arm], a.competitors_dir), c["task"])
            recalls, last_present, last_len = [], [], 0
            for s in range(a.samples):
                print(f"  {c['id']:16s} {arm:20s} gen {s+1}/{a.samples}…", flush=True)
                art = _rc.call(a.build_model, prompt, k, max_tokens=32000, temp=a.temp)
                verdict = _rc.judge(art, c["rubric"], a.judge_model, k)
                last_present = [r["id"] for r in c["rubric"] if verdict.get(r["id"]) == "present"]
                recalls.append(len(last_present) / len(c["rubric"]))
                last_len = len(art)
            mean, lo, hi, sd = _spread(recalls)
            totals[arm] += mean
            row["arms"][arm] = {"recall": mean, "recalls": recalls, "min": lo, "max": hi, "sd": sd,
                                "present": last_present,
                                "missing": [r["id"] for r in c["rubric"] if r["id"] not in last_present],
                                "artifact_len": last_len}
            spread = f"  (min {lo:.2f} max {hi:.2f} sd {sd:.02f})" if a.samples > 1 else ""
            print(f"  {c['id']:16s} {arm:20s} recall={mean:.2f}{spread}", flush=True)
        results[c["id"]] = row
        line = "  ".join(f"{arm[:10]}={row['arms'][arm]['recall']:.2f}" for arm in arms)
        print(f"{c['id']:16s} {line}")
        if a.out:  # incremental save after every case — crash-safe
            # ...but a partial save is VALID JSON with plausible `means` computed over the
            # cases done so far. On 2026-08-14 a `git add -A` during a run committed a
            # 2-of-7 file whose ECC mean read 0.954 against a true 0.849 — nothing in the
            # artifact said it was partial. Crash-safety stays; the artifact now states
            # its own completeness so a reader (or a scorer) can refuse it.
            n_done = len(results)
            json.dump({"arms": arms, "samples": a.samples, "temp": a.temp,
                       "build_model": a.build_model, "judge_model": a.judge_model,
                       "manifest": a.manifest, "competitor_shas": resolved_shas,
                       "cases_done": n_done, "cases_total": len(cases),
                       "complete": n_done == len(cases),
                       "cases": results, "means": {arm: totals[arm]/n_done for arm in arms}},
                      open(a.out, "w"), indent=1)
    n = len(cases)
    print("\nMEAN completeness by arm:")
    for arm in arms:
        m = totals[arm] / n
        delta = f"  (vs sota {m - totals['sota']/n:+.2f}, vs unguided {m - totals['without']/n:+.2f})" if arm not in ("without", "sota") else ""
        print(f"  {arm:20s} {m:.3f}{delta}")
    # Paired intervals over CASES (evals/README "Intervals"), one line per comparison the
    # table above already prints as a point.
    from _stats import paired_bootstrap, format_interval
    ids = list(results)
    per = {arm: [results[i]["arms"][arm]["recall"] for i in ids] for arm in arms}
    print("\nPaired deltas (case-level bootstrap):")
    print("  sota - without".ljust(30) + format_interval(paired_bootstrap(per["without"], per["sota"])))
    for arm in arms:
        if arm not in ("without", "sota"):
            print(f"  {arm} - sota".ljust(30) + format_interval(paired_bootstrap(per["sota"], per[arm])))
    if a.out:
        print(f"saved {a.out}")


if __name__ == "__main__":
    from _elapsed import note_complete, report_on_exit
    report_on_exit("run-competitors")
    main()
    note_complete()   # main() returned: a measurement, not an abort
