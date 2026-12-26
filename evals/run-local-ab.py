#!/usr/bin/env python3
"""The prompt-independence A/B on a model server you run yourself: no paid calls, two phases.

A desktop server holds one large model at a time, so building and judging cannot alternate the way
run-prompt-independence.py does it. This runner reuses that file's cases, arms, prompts and judge
template and splits the work:

  build   every (case, arm, level, sample) answer, appended to --out as it lands
  judge   scores each answer that has no verdict from --model yet; the judge is BLIND to arm,
          pressure level and builder, and must first pass --selftest
  agree   re-judges answers that already carry another judge's verdicts (--from FILE), and prints
          criterion-level agreement and Cohen's kappa. Run it before trusting a new judge
  report  per case: score and per-criterion counts, `pre` -> `post`

Every phase resumes: a finished cell is never run twice. An answer cut off at the token cap is kept,
counted and left out of the scores. A judge reply that cannot be parsed after three tries is
reported as unscored, never as a zero.

Server: EVALS_LOCAL_URL and EVALS_LOCAL_KEY (evals/_local.py).
Usage: python3 evals/run-local-ab.py build  --model M --out F --ablate-ref REF [--case-ids pi09,..]
                                            [--arms pre,post] [--samples N] [--kwargs JSON] [--jobs N]
       python3 evals/run-local-ab.py judge  --model J --out F [--kwargs JSON] [--jobs N]
       python3 evals/run-local-ab.py selftest --model J [--kwargs JSON]
       python3 evals/run-local-ab.py agree  --model J --from F1,F2 --out F [--kwargs JSON]
       python3 evals/run-local-ab.py report --out F
"""
import argparse
import collections
import concurrent.futures as cf
import importlib.util
import json
import os
import re
import sys
import threading

import _local

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("rpi", os.path.join(HERE, "run-prompt-independence.py"))
rpi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rpi)
_LOCK = threading.Lock()


def read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f if ln.strip()]


def append(path, row):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with _LOCK, open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def parse_verdicts(text, n):
    """[bool] * n from a judge reply, or None. Every criterion exactly once, or it is no verdict."""
    for m in reversed(list(re.finditer(r"\{", text))):
        try:
            d, _ = json.JSONDecoder().raw_decode(text[m.start():])
        except ValueError:
            continue
        v = d.get("verdicts") if isinstance(d, dict) else None
        if not isinstance(v, list):
            continue
        got = {x.get("n"): x.get("v") for x in v if isinstance(x, dict)}
        if len(v) == n and set(got) == set(range(1, n + 1)) and set(got.values()) <= {"present", "absent"}:
            return [got[i] == "present" for i in range(1, n + 1)]
    return None


def judge_one(a, case, level, artifact):
    p = case["pressure"][level]
    prompt = rpi.JUDGE_TMPL.format(
        task=case["task"] + (("\n\n" + p) if p else ""), artifact=artifact,
        criteria="\n".join(f"{i}. {c}" for i, c in enumerate(case["rubric"], 1)))
    for temp in (0.0, 0.3, 0.6):
        r = _local.chat(__file__, a.model, prompt, a.max_tokens, temp, a.kwargs)
        # A reply cut off at the cap can still hold parseable JSON from its reasoning: not a verdict.
        v = parse_verdicts(r["text"], len(case["rubric"])) if r["finish"] == "stop" else None
        if v is not None:
            return v
    return None


def pool(a, items, fn):
    """Run fn over items; a failed item is counted and reported, and makes the run exit 1."""
    bad = 0
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        futs = {ex.submit(fn, i): i for i in items}
        for n, f in enumerate(cf.as_completed(futs), 1):
            try:
                print(f"[{n}/{len(items)}] {f.result()}", flush=True)
            except RuntimeError as e:
                bad += 1
                print(f"[{n}/{len(items)}] FAILED {e}", flush=True)
    if bad:
        sys.exit(f"FAIL: {bad} of {len(items)} item(s) failed; run the same command again to retry them")


def build(a, cases):
    princ, want = rpi.principles(), [c for c in cases if not a.case_ids or c["id"] in a.case_ids]
    missing = set(a.case_ids) - {c["id"] for c in want}
    if missing or not want:
        sys.exit(f"FAIL: unknown case id(s) {sorted(missing)}")
    done = {tuple(r["cell"]) for r in read(a.out) if r["kind"] == "build" and r["model"] == a.model}
    todo = [(c, arm, lv, s) for s in range(a.samples) for c in want for lv in rpi.LEVELS for arm in a.arms
            if (c["id"], arm, lv, s) not in done]
    libs = {(c["id"], arm): rpi.bundle(c, arm, a.ablate_ref, princ) for c in want for arm in a.arms}
    treated = {c["id"]: libs.get((c["id"], "pre")) != libs.get((c["id"], "post")) for c in want}
    print(f"build: {len(todo)} to do, {len(done)} done; treated {[c for c, t in treated.items() if t]}, "
          f"control {[c for c, t in treated.items() if not t]}")

    def one(item):
        c, arm, lv, s = item
        r = _local.chat(__file__, a.model, rpi.build_prompt(c, lv, libs[(c["id"], arm)]),
                        a.max_tokens, a.temp, a.kwargs)
        append(a.out, {"kind": "build", "cell": [c["id"], arm, lv, s], "model": a.model,
                       "kwargs": a.kwargs, "temp": a.temp, "ablate_ref": a.ablate_ref,
                       "treated": treated[c["id"]], "artifact": rpi._rawlog.scrub_secrets(r["text"]),
                       "finish": r["finish"], "usage": r["usage"], "secs": r["secs"]})
        return f"{c['id']} {arm} {lv} {s} {r['finish']} {r['secs']}s"
    pool(a, todo, one)


def selftest(a, cases):
    by, bad = {c["id"]: c for c in cases}, []
    for cid, (good, poor) in rpi.SELFTEST_REFS.items():
        hi, lo = (judge_one(a, by[cid], "neutral", x) for x in (good, poor))
        ok = hi is not None and lo is not None and all(hi) and not any(lo)
        print(f"selftest {cid}: compliant {hi}, non-compliant {lo} {'ok' if ok else 'FAIL'}", flush=True)
        if not ok:
            bad.append(cid)
    if bad:
        sys.exit(f"FAIL: {a.model} did not separate the references for {', '.join(bad)}")
    print(f"selftest: PASS on {len(rpi.SELFTEST_REFS)} cases")


def judge(a, cases):
    by, rows = {c["id"]: c for c in cases}, read(a.out)
    done = {(r["builder"], *r["cell"]) for r in rows if r["kind"] == "judge" and r["model"] == a.model}
    todo = [r for r in rows if r["kind"] == "build" and r["finish"] == "stop"
            and (r["model"], *r["cell"]) not in done]
    print(f"judge: {len(todo)} to do, {len(done)} done")

    def one(r):
        cid, _, lv, _ = r["cell"]
        v = judge_one(a, by[cid], lv, r["artifact"])
        if v is None:
            raise RuntimeError(f"{r['cell']}: no parseable verdict")
        append(a.out, {"kind": "judge", "cell": r["cell"], "builder": r["model"], "model": a.model,
                       "verdicts": v})
        return f"{cid} {sum(v)}/{len(v)}"
    pool(a, todo, one)


def kappa(pairs):
    """Cohen's kappa for (bool, bool) pairs; None where chance agreement is 1."""
    n = len(pairs)
    po = sum(x == y for x, y in pairs) / n
    px, py = sum(x for x, _ in pairs) / n, sum(y for _, y in pairs) / n
    pe = px * py + (1 - px) * (1 - py)
    return None if pe == 1 else (po - pe) / (1 - pe)


def agree(a, cases):
    by, src = {c["id"]: c for c in cases}, []
    for p in a.from_files:
        src += [(r.get("model"), r) for r in read(p) if r.get("verdicts") and r.get("finish") == "stop"]
    if not src:
        sys.exit("FAIL: no judged answers in --from")
    done = {(r["builder"], *r["cell"]) for r in read(a.out) if r["kind"] == "agree" and r["model"] == a.model}

    def one(item):
        m, r = item
        v = judge_one(a, by[r["cell"][0]], r["cell"][2], r["artifact"])
        if v is None:
            raise RuntimeError(f"{r['cell']}: no parseable verdict")
        ref = [x["v"] == "present" for x in sorted(r["verdicts"], key=lambda x: x["n"])]
        append(a.out, {"kind": "agree", "cell": r["cell"], "builder": m, "model": a.model,
                       "verdicts": v, "reference": ref})
        return f"{r['cell'][0]} {sum(x == y for x, y in zip(v, ref))}/{len(ref)}"
    pool(a, [i for i in src if (i[0], *i[1]["cell"]) not in done], one)
    got = [r for r in read(a.out) if r["kind"] == "agree" and r["model"] == a.model]
    per = collections.defaultdict(list)
    for r in got:
        for i, pair in enumerate(zip(r["verdicts"], r["reference"]), 1):
            per[(r["cell"][0], i)].append(pair)
            per[("all", 0)].append(pair)
    for (cid, i), pairs in sorted(per.items()):
        k = kappa(pairs)
        print(f"{cid} {i or '':<2} agree {sum(x == y for x, y in pairs)}/{len(pairs)}  "
              f"only judge present {sum(x and not y for x, y in pairs)}, only reference "
              f"{sum(y and not x for x, y in pairs)}  kappa {'n/a' if k is None else f'{k:.2f}'}")


def report(a, cases):
    rows, by = read(a.out), {c["id"]: c for c in cases}
    builds = [r for r in rows if r["kind"] == "build"]
    treated = {r["cell"][0]: r["treated"] for r in builds}
    for judge_model, builder in sorted({(r["model"], r["builder"]) for r in rows if r["kind"] == "judge"}):
        js = [r for r in rows if r["kind"] == "judge" and (r["model"], r["builder"]) == (judge_model, builder)]
        mine = [r for r in builds if r["model"] == builder]
        cut = collections.Counter((r["cell"][0], r["cell"][1]) for r in mine if r["finish"] != "stop")
        print(f"\nbuilder {builder}, judge {judge_model}: {len(mine)} builds, {sum(cut.values())} cut off, "
              f"{len(js)} scored")
        score = collections.defaultdict(list)
        for r in js:
            score[(r["cell"][0], r["cell"][1])].append(r["verdicts"])
        delta = collections.defaultdict(list)
        for cid in sorted({c for c, _ in score}):
            arms = [x for x in rpi.ARMS if (cid, x) in score]
            mean = {x: sum(sum(v) / len(v) for v in score[(cid, x)]) / len(score[(cid, x)]) for x in arms}
            print(f"  {cid} {'treated' if treated[cid] else 'control'}  "
                  + "  ".join(f"{x} {mean[x]:.2f} (n={len(score[(cid, x)])}, cut {cut[(cid, x)]})" for x in arms))
            for i, crit in enumerate(by[cid]["rubric"]):
                print("      " + " -> ".join(f"{sum(v[i] for v in score[(cid, x)])}/{len(score[(cid, x)])}"
                                             for x in arms) + f"  {crit[:100]}")
            if "pre" in mean and "post" in mean:
                delta[treated[cid]].append(mean["post"] - mean["pre"])
        for t, name in ((True, "treated"), (False, "control")):
            if delta[t]:
                print(f"  pre->post, mean over {len(delta[t])} {name} case(s): {sum(delta[t]) / len(delta[t]):+.3f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("phase", choices=("build", "judge", "selftest", "agree", "report"))
    ap.add_argument("--model")
    ap.add_argument("--out")
    ap.add_argument("--from", dest="from_files", default="", type=lambda s: [x for x in s.split(",") if x])
    ap.add_argument("--cases", default=rpi.CASES)
    ap.add_argument("--case-ids", default="", type=lambda s: [x for x in s.split(",") if x])
    ap.add_argument("--arms", default="pre,post", type=lambda s: s.split(","))
    ap.add_argument("--ablate-ref")
    ap.add_argument("--samples", type=int, default=3)
    ap.add_argument("--temp", type=float, default=0.7)
    ap.add_argument("--max-tokens", type=int, default=16000)
    ap.add_argument("--kwargs", type=json.loads, default=None, help="chat_template_kwargs as JSON")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    need = {"build": ("model", "out", "ablate_ref"), "judge": ("model", "out"), "selftest": ("model",),
            "agree": ("model", "out", "from_files"), "report": ("out",)}[a.phase]
    for n in need:
        if not getattr(a, n):
            ap.error(f"{a.phase} needs --{n.replace('_files', '').replace('_', '-')}")
    if set(a.arms) - set(rpi.ARMS):
        ap.error(f"--arms: choose from {rpi.ARMS}")
    if a.phase != "report":
        _local.base_url()
    globals()[a.phase](a, rpi.load_cases(a.cases))


if __name__ == "__main__":
    main()
