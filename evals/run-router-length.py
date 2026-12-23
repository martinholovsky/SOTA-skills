#!/usr/bin/env python3
"""Router length sweep — does routing survive a longer SKILL.md?

The 500-line cap on `skills/sota/SKILL.md` is OUR invariant mirroring the platform's
advisory "keep SKILL.md under 500 lines". It is not a loader limit — nothing truncates a
skill at load. So the question the cap is really standing in for is whether ROUTING
DEGRADES as the file grows, and that had never been measured.

Arms vary only the router text; the real file is never mutated (no invariant-1 churn, no
ROUTER_BUILD_SHA trip):

  base          the router as it stands
  +N after      N filler lines AFTER the cross-cutting rules — length without depth
  +N before     N filler lines BEFORE the routing table — the table pushed deeper
  no-router     the without-library arm; it cannot see the treatment, so it is a free
                negative control on the measurement itself

FILLER IS SIGNAL-FREE BY CONSTRUCTION — deterministic prose containing no skill name and
no "sota" string, so it can neither help nor hurt routing. Check it before trusting a run.

Result 2026-08-26 (claude-sonnet-5, 3 samples, temp 0.7): recall FLAT AT 1.000 at 501,
902 and 1,302 lines (~40k prompt tokens), while no-router reproduced 0.867 — exactly the
figure from the 2026-08-25 routing run. Two caveats published with it: the metric is AT
CEILING so it can only detect a drop, and inert filler tests length/depth but NOT
competition between real rules. Write-up: results/2026-08-26/ROUTER-LENGTH.md

Usage: python3 evals/run-router-length.py
"""
import glob, json, os, sys, time, urllib.request
import _http  # noqa: E402
import _rawlog  # noqa: E402 — raw responses kept beside results

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = "anthropic/claude-sonnet-5"
SAMPLES, TEMP = 3, 0.7

def key():
    """Env var, then ./.env, then a clean exit — the same order as run-clean.py.

    This opened .env unconditionally until 2026-08-27 and raised FileNotFoundError
    wherever the file does not exist, which is every CI runner. smoke-runners.py
    caught it on its first CI run; no local run could, because a maintainer's tree
    has a .env.
    """
    k = os.environ.get("OPENROUTER_API_KEY")
    if k:
        return k
    envp = os.path.join(ROOT, ".env")
    if os.path.exists(envp):
        for line in open(envp, encoding="utf-8"):
            line = line.strip()
            if line.startswith("OPENROUTER_API_KEY="):
                return line.split("=", 1)[1].strip().strip("'\"")
    sys.exit("OPENROUTER_API_KEY not found in env or ./.env")


K = key()

def load_cases():
    out = []
    for l in open(os.path.join(ROOT, "evals/cases/router.jsonl"), encoding="utf-8"):
        l = l.strip()
        if l and not l.startswith("#"):
            out.append(json.loads(l))
    return out

ROUTER = open(os.path.join(ROOT, "skills/sota/SKILL.md"), encoding="utf-8").read()
NAMES = ", ".join(sorted(os.path.basename(d) for d in glob.glob(os.path.join(ROOT, "skills/sota-*")) if os.path.isdir(d)))

# --- deterministic, signal-free filler -------------------------------------------
TOPICS = ["cache invalidation", "queue depth", "retry jitter", "clock skew",
          "connection reuse", "buffer sizing", "log sampling", "index bloat",
          "batch windows", "warm standby", "partial writes", "back-pressure"]
def filler(n):
    ls = ["", "## Appendix — operational notes", ""]
    i = 0
    while len(ls) < n:
        t = TOPICS[i % len(TOPICS)]
        ls += [f"- **Note {i+1} — {t}.** Record the observed baseline for {t} before",
               f"  changing it, and re-measure after; an unmeasured change to {t} is a",
               "  guess that reads as a decision. Keep the note beside the setting."]
        i += 1
    return "\n".join(ls[:n])

def real_rules_padding(n):
    """N lines of GENUINE rules prose, with every routing signal stripped.

    Inert filler tests LENGTH. This tests COMPETITION: dense imperative guidance of
    the kind that would actually be added to the router, competing for attention with
    the routing table. Any `sota-*` name is removed so the padding cannot add or
    remove routing signal — verified by the assertion below, because padding that
    leaked a skill name would make a drop unreadable.
    """
    import re
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "skills/sota-*/rules/*.md"))):
        for line in open(f, encoding="utf-8"):
            line = re.sub(r"`?sota-[a-z-]+`?", "the relevant skill", line)
            line = re.sub(r"rules/\d+", "the rules file", line)
            if line.strip():
                out.append(line.rstrip("\n"))
            if len(out) >= n:
                break
        if len(out) >= n:
            break
    body = "\n".join(out[:n])
    assert "sota-" not in body, "padding leaked a skill name — it would confound the arm"
    return "\n\n## Appendix — additional engineering guidance\n\n" + body


TABLE = "## Routing table"
XCUT_END = "## Day zero"
def variant(name):
    if name == "base": return ROUTER
    n = 400 if "400" in name else 800
    f = real_rules_padding(n) if "real" in name else filler(n)
    if "before" in name:
        i = ROUTER.index(TABLE); return ROUTER[:i] + f + "\n\n" + ROUTER[i:]
    i = ROUTER.index(XCUT_END);  return ROUTER[:i] + f + "\n\n" + ROUTER[i:]

def build_prompt(cases, router):
    keep = ("id", "prompt")
    tasks = json.dumps([{k: v for k, v in c.items() if k in keep} for c in cases], indent=1)
    head = ("You are routing an engineering task to skills. For each prompt, list the "
            f"sota-* skill names that should load. Available skills: {NAMES}.")
    lib = (f"\n\nApply this router (its routing table AND cross-cutting rules):\n\n{router}\n\n"
           if router else "\n\nUse only the skill names above and your own judgment.\n\n")
    return (f"{head}{lib}Cases:\n{tasks}\n\n"
            'Output ONLY a JSON object mapping each case id to a list of skill-names, '
            'e.g. {"x1": ["sota-testing"]}. No prose, no code fence.')

def call(prompt):
    body = json.dumps({"model": MODEL, "messages": [{"role": "user", "content": prompt}],
                       "temperature": TEMP}).encode()
    r = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=body,
        headers={"Authorization": f"Bearer {K}", "Content-Type": "application/json"})
    with _http.urlopen(r, timeout=300) as f: d = json.load(f)
    _rawlog.record(__file__, r, d)   # keep the raw response (evals/_rawlog.py)
    txt = d["choices"][0]["message"]["content"]
    if not txt: sys.exit("empty completion")
    s, e = txt.find("{"), txt.rfind("}")
    return json.loads(txt[s:e+1]), (d.get("usage") or {}).get("prompt_tokens")

def score(cases, preds):
    tot, miss = 0.0, {}
    for c in cases:
        exp, got = set(c["expect"]), set(preds.get(c["id"], []))
        r = len(exp & got) / len(exp)
        if r < 1.0: miss[c["id"]] = sorted(exp - got)
        tot += r
    return tot / len(cases), miss

def main():
    """Run the sweep.

    This block ran at MODULE level until 2026-08-27, so merely importing this file
    executed the whole sweep and made live API calls — `evals/smoke-runners.py` tripped
    it, and only its patched `urlopen` stopped real requests. A script with side effects
    on import is a trap for every tool that introspects it.
    """
    cases = load_cases()
    print(f"cases={len(cases)}  model={MODEL}  samples={SAMPLES}  temp={TEMP}\n")
    results = {}
    for arm in ("no-router", "base", "+400 before", "+400 real before"):
        router = "" if arm == "no-router" else variant(arm)
        lines = 0 if not router else router.count("\n") + 1
        prompt = build_prompt(cases, router)
        recs, last = [], {}
        ptok = None
        for _ in range(SAMPLES):
            preds, ptok = call(prompt)
            r, last = score(cases, preds); recs.append(r)
        m = sum(recs) / len(recs)
        results[arm] = {"recall": m, "recalls": recs, "lines": lines, "prompt_tokens": ptok, "misses": last}
        print(f"{arm:14s} lines={lines:5d} ptok={ptok:7,}  recall={m:.3f}  "
              f"[{'/'.join(f'{x:.2f}' for x in recs)}]  misses={sorted(last)}")
    # Date-stamped, not pinned to the day this sweep first ran: a hardcoded past date
    # means every re-run silently OVERWRITES the record it should be compared against
    # (`sota-code-security` rules/11 §2.7) — a result file is telemetry too, and this
    # one overwrote the very baseline a re-run should be compared against.
    out = os.path.join(ROOT, "evals/results", time.strftime("%Y-%m-%d"),
                       "router-length-real-rules.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(results, open(out, "w", encoding="utf-8"), indent=1)
    print(f"saved {out}")
    b = results["base"]["recall"]
    print("\nvs base:")
    for a, v in results.items():
        if a in ("base", "no-router"): continue
        print(f"  {a:14s} {v['recall']-b:+.3f}")
    return results


if __name__ == "__main__":
    main()
