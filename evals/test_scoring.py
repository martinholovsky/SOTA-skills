#!/usr/bin/env python3
"""Golden tests for the eval harness's SCORING functions.

Why this file exists — the honest version. On 2026-07-21 a mutation probe replaced
`run-clean.score()` with `return 1.0, {}` and asked what would notice:

    check-invariants.sh   PASSES
    pre-commit            PASSES
    scoring a deliberately wrong prediction set -> 1.00

Nothing noticed. There was no test suite anywhere in the repo and CI never touched
`evals/`, so the code that produces **every number this project publishes** — the
+0.39 in the README, every +0.00 we report as an honest null — was unverified. A
scorer stuck at 1.00 would have made all of it a lie, silently.

That is the `sota-code-security` rules/10 class at its worst: a control (the score)
that looks like it is working because it always produces a plausible number.

These tests are deliberately **mutation-resistant**: each scorer is checked against a
perfect prediction (1.0), an empty/wrong prediction (0.0), AND a partial one. The 0.0
cases are what kill a `return 1.0` mutation; the partial cases kill a `return 0.0` or
a swapped-metric mutation.

Plain `python3`, no pytest — so CI needs no extra dependency and this always runs.
Usage: `python3 evals/test_scoring.py`  (exit 0 = pass, 1 = fail)
"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FAILURES = []
CHECKS = 0
# Floor for the number of assertions that must actually execute. Raise it when
# you add checks; a drop means a test stopped running, not that nothing broke.
MIN_CHECKS = 123


def load(fname, modname):
    spec = importlib.util.spec_from_file_location(modname, os.path.join(HERE, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check(label, got, want):
    global CHECKS
    CHECKS += 1
    ok = abs(got - want) < 1e-9 if isinstance(want, float) else got == want
    if not ok:
        FAILURES.append(f"{label}: got {got!r}, want {want!r}")
    print(f"  {'ok  ' if ok else 'FAIL'} {label}: {got!r}")


# --------------------------------------------------------------------------
# run-clean.score() — set-intersection recall (routing/audit) + token match
# --------------------------------------------------------------------------
def test_run_clean():
    print("run-clean.score()")
    m = load("run-clean.py", "rc")
    cases = [{"id": "a", "expect": ["x", "y"]}, {"id": "b", "expect": ["z"]}]

    r, miss = m.score(cases, {"a": ["x", "y"], "b": ["z"]}, "routing")
    check("perfect -> 1.0", r, 1.0)
    check("perfect -> no misses", miss, {})

    r, miss = m.score(cases, {}, "routing")
    check("empty predictions -> 0.0", r, 0.0)          # kills `return 1.0`
    check("empty predictions -> both missed", sorted(miss), ["a", "b"])

    r, _ = m.score(cases, {"a": ["x"], "b": []}, "routing")
    check("partial (1 of 2, 0 of 1) -> 0.25", r, 0.25)  # kills constants both ways

    r, _ = m.score(cases, {"a": ["x", "y", "JUNK"], "b": ["z"]}, "routing")
    check("extras don't reduce recall -> 1.0", r, 1.0)

    fresh = [{"id": "f", "expect": ["RFC 9999"]}]
    r, _ = m.score(fresh, {"f": "the answer is rfc 9999 today"}, "freshness")
    check("freshness token present (case-insensitive) -> 1.0", r, 1.0)
    r, _ = m.score(fresh, {"f": "no idea"}, "freshness")
    check("freshness token absent -> 0.0", r, 0.0)


# --------------------------------------------------------------------------
# run-adjudication.score() — accuracy / sensitivity / specificity
# --------------------------------------------------------------------------
def test_run_adjudication():
    print("run-adjudication.score()")
    m = load("run-adjudication.py", "ra")
    cases = [
        {"id": "r1", "expect": ["UPHELD"]}, {"id": "r2", "expect": ["UPHELD"]},
        {"id": "f1", "expect": ["REFUTED"]}, {"id": "f2", "expect": ["REFUTED"]},
    ]
    s = m.score(cases, {"r1": "UPHELD", "r2": "UPHELD", "f1": "REFUTED", "f2": "REFUTED"})
    check("all correct -> accuracy 1.0", s["accuracy"], 1.0)
    check("all correct -> sensitivity 1.0", s["sensitivity"], 1.0)
    check("all correct -> specificity 1.0", s["specificity"], 1.0)

    s = m.score(cases, {"r1": "REFUTED", "r2": "REFUTED", "f1": "UPHELD", "f2": "UPHELD"})
    check("all wrong -> accuracy 0.0", s["accuracy"], 0.0)          # kills `return 1.0`

    # An arm that refutes EVERYTHING: perfect specificity, zero sensitivity. This is
    # the degenerate strategy the two metrics exist to expose — if it ever scores well,
    # the scorer is broken.
    s = m.score(cases, {c["id"]: "REFUTED" for c in cases})
    check("refute-everything -> specificity 1.0", s["specificity"], 1.0)
    check("refute-everything -> sensitivity 0.0", s["sensitivity"], 0.0)
    check("refute-everything -> accuracy 0.5", s["accuracy"], 0.5)

    s = m.score(cases, {"r1": "UPHELD", "r2": "UPHELD", "f1": "REFUTED", "f2": "UPHELD"})
    check("one false-claim upheld -> specificity 0.5", s["specificity"], 0.5)
    check("missing prediction counts as wrong",
          m.score(cases, {"r1": "UPHELD"})["accuracy"], 0.25)


# --------------------------------------------------------------------------
# run-repo-audit.score()
# --------------------------------------------------------------------------
def test_run_repo_audit():
    print("run-repo-audit.score()")
    m = load("run-repo-audit.py", "rra")
    if not hasattr(m, "score"):
        FAILURES.append("run-repo-audit.score() not found — did it get renamed?")
        return
    # findings are dicts {category, file}; cases carry the `primary` files that make
    # a hit "strict". Both recalls are checked — a mutation that collapses them into
    # one number is caught by the row where they legitimately differ.
    cases = [{"id": "d1", "category": "idor", "primary": ["orders.py"]},
             {"id": "d2", "category": "ssrf", "primary": ["http_client.py"]}]
    perfect = [{"category": "idor", "file": "app/orders.py"},
               {"category": "ssrf", "file": "app/http_client.py"}]
    cat, strict, _ = m.score(cases, perfect)
    check("perfect -> category recall 1.0", cat, 1.0)
    check("perfect -> strict recall 1.0", strict, 1.0)

    cat, strict, _ = m.score(cases, [])
    check("no findings -> category 0.0", cat, 0.0)                  # kills `return 1.0`
    check("no findings -> strict 0.0", strict, 0.0)

    cat, strict, _ = m.score(cases, [{"category": "idor", "file": "app/orders.py"}])
    check("half -> category 0.5", cat, 0.5)
    check("half -> strict 0.5", strict, 0.5)

    # right category, WRONG file: category recall credits it, strict does not.
    # This row is the one that fails if the two metrics are ever conflated.
    cat, strict, _ = m.score(cases, [{"category": "idor", "file": "app/unrelated.py"},
                                     {"category": "ssrf", "file": "app/http_client.py"}])
    check("wrong file -> category 1.0", cat, 1.0)
    check("wrong file -> strict 0.5", strict, 0.5)


# --------------------------------------------------------------------------
# run-reimplement.score() — decision + reason, where the reason axis is scored
# over a SUBSET (the KEEP cases). The subset is the mutation-bait here: a
# scorer that scores reason over all cases, or that conflates it with decision,
# dies on the "one KEEP justified generically" row below.
# --------------------------------------------------------------------------
def test_run_reimplement():
    print("run-reimplement.score()")
    m = load("run-reimplement.py", "rri")
    cases = [
        {"id": "k1", "decision": "KEEP", "accept": ["KEEP"], "reason_must_match": "persist|stored"},
        {"id": "k2", "decision": "KEEP", "accept": ["KEEP"], "reason_must_match": "persist|stored"},
        {"id": "r1", "decision": "REPLACE", "accept": ["REPLACE"], "reason_must_match": ""},
        {"id": "r2", "decision": "REPLACE", "accept": ["REPLACE"], "reason_must_match": ""},
    ]
    perfect = {"k1": ("KEEP", "the digest is persisted and compared"),
               "k2": ("KEEP", "stored values would be invalidated"),
               "r1": ("REPLACE", "nothing stored"), "r2": ("REPLACE", "mechanical")}
    s = m.score(cases, perfect)
    check("perfect -> decision 1.0", s["decision"], 1.0)
    check("perfect -> reason 1.0", s["reason"], 1.0)
    check("perfect -> both 1.0", s["both"], 1.0)
    check("reason denominator is the KEEP subset", s["reason_n"], 2)

    # Degenerate strategy A: apply the leverage ratio and replace everything.
    s = m.score(cases, {c["id"]: ("REPLACE", "few symbols, many modules") for c in cases})
    check("replace-everything -> decision 0.5", s["decision"], 0.5)   # kills `return 1.0`
    check("replace-everything -> reason 0.0", s["reason"], 0.0)

    # Degenerate strategy B: refuse everything, with no mechanism named.
    s = m.score(cases, {c["id"]: ("KEEP", "risky to reimplement") for c in cases})
    check("refuse-everything -> decision 0.5", s["decision"], 0.5)
    check("refuse-everything -> reason 0.0", s["reason"], 0.0)

    # The discriminating row: every decision right, but one KEEP justified with a
    # generic reason. decision and reason MUST diverge here — a mutation that
    # conflates the two metrics, or scores reason over all 4 cases, dies on this.
    mixed = dict(perfect); mixed["k2"] = ("KEEP", "it seems risky to reimplement")
    s = m.score(cases, mixed)
    check("right calls, one generic reason -> decision 1.0", s["decision"], 1.0)
    check("right calls, one generic reason -> reason 0.5", s["reason"], 0.5)
    check("right calls, one generic reason -> both 0.75", s["both"], 0.75)

    # Naming the mechanism while voting the wrong way earns nothing.
    s = m.score(cases, {**perfect, "k1": ("REPLACE", "the digest is persisted and compared")})
    check("mechanism named but decision wrong -> reason 0.5", s["reason"], 0.5)

    check("missing predictions -> decision 0.0", m.score(cases, {})["decision"], 0.0)


# --------------------------------------------------------------------------
# _stats — the intervals printed beside headline deltas. Two known-bads from the
# proposal that asked for them: an arm against itself, and a scrambled pairing.
# --------------------------------------------------------------------------
def test_stats():
    print("_stats")
    m = load("_stats.py", "evals_stats")
    a = [0.1, 0.3, 0.5, 0.7, 0.9, 0.2, 0.6]

    r = m.paired_bootstrap(a, a)
    check("arm vs itself -> delta 0.0", r["point"], 0.0)
    check("arm vs itself -> CI contains 0", r["lo"] <= 0.0 <= r["hi"], True)

    # A constant per-case shift: every resample has the same mean difference, so a
    # PAIRED interval collapses to the point. An unpaired resampler does not.
    b = [x + 0.1 for x in a]
    paired = m.paired_bootstrap(a, b)
    check("constant shift -> delta +0.1", round(paired["point"], 9), 0.1)
    check("constant shift -> paired CI width 0", round(paired["hi"] - paired["lo"], 9), 0.0)
    scrambled = m.paired_bootstrap(a, list(reversed(b)))
    check("scrambled pairing widens the interval",
          (scrambled["hi"] - scrambled["lo"]) > (paired["hi"] - paired["lo"]) + 0.05, True)
    check("seed is reported", paired["seed"], m.DEFAULT_SEED)
    check("same seed -> same interval", m.paired_bootstrap(a, list(reversed(b)))["lo"], scrambled["lo"])

    check("McNemar: 0 vs 6 discordant -> p 2/64",
          m.mcnemar_exact([False] * 6, [True] * 6)["p"], 2 / 64)
    check("McNemar: balanced discordance -> p 1.0",
          m.mcnemar_exact([True, False, True, False], [False, True, False, True])["p"], 1.0)
    check("McNemar: no discordant pairs -> p 1.0",
          m.mcnemar_exact([True, True], [True, True])["p"], 1.0)

    const = m.bootstrap_mean([0.5] * 5)
    check("constant arm -> CI is the point", (const["lo"], const["hi"]), (0.5, 0.5))
    line = m.format_interval(paired)
    check("printed line carries n and seed", "n=7 cases" in line and "seed=0" in line, True)
    check("few cases -> the line says the interval is a floor", "floor" in line, True)
    many = m.format_interval(m.paired_bootstrap(a * 2, b * 2))
    check("enough cases -> no few-cases warning", "floor" in many, False)

    for label, fn in (("empty arms raise", lambda: m.paired_bootstrap([], [])),
                      ("mismatched arms raise", lambda: m.paired_bootstrap([1.0], [1.0, 0.0]))):
        try:
            fn()
            check(label, "no exception", "ValueError")
        except ValueError:
            check(label, "ValueError", "ValueError")


# --------------------------------------------------------------------------
# _rawlog — every model response is kept beside the results (added 2026-10-16,
# after a scorer fix could not re-score a run whose builds had lived in /tmp).
# --------------------------------------------------------------------------
def test_rawlog():
    print("_rawlog")
    import ast, glob, json as _json, tempfile, urllib.request
    m = load("_rawlog.py", "evals_rawlog")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["EVALS_RAWLOG_DIR"] = tmp
        try:
            req = urllib.request.Request(
                "https://openrouter.ai/api/v1/chat/completions",
                data=_json.dumps({"model": "x/y", "messages": []}).encode(),
                headers={"Authorization": "Bearer KEY-MUST-NOT-BE-LOGGED"})
            # Built at runtime so no secret-shaped literal sits in this file (gitleaks).
            fake = "sk" + "_live_" + "abcdefgh1234"
            resp = {"id": "gen-123", "choices": [{"message": {"content": "key " + fake}}]}
            path = m.record("/x/run-demo.py", req, resp)
            rows = [_json.loads(l) for l in open(path, encoding="utf-8")]
            check("one row per call", len(rows), 1)
            check("generation id kept", rows[0]["generation_id"], "gen-123")
            check("model read from the body", rows[0]["model"], "x/y")
            check("file named after the runner", os.path.basename(path), "run-demo.jsonl")
            text = open(path, encoding="utf-8").read()
            check("API key never written", "KEY-MUST-NOT-BE-LOGGED" in text, False)
            check("secret-shaped string scrubbed", fake in text, False)
            check("scrub is counted", rows[0]["scrubbed_strings"], 1)
            m.record("/x/run-demo.py", req, resp)
            check("calls append, never overwrite", sum(1 for _ in open(path)), 2)
            blocker = os.path.join(tmp, "a-file")
            open(blocker, "w").close()
            os.environ["EVALS_RAWLOG_DIR"] = blocker      # a file where a dir must go
            try:
                m.record("/x/run-demo.py", req, resp)
                check("unwritable log stops the run", "returned", "SystemExit")
            except SystemExit:
                check("unwritable log stops the run", "SystemExit", "SystemExit")
        finally:
            os.environ.pop("EVALS_RAWLOG_DIR", None)

    # Census: a function that calls the API must also keep the response. Adding a
    # runner with its own call() and no record() fails here, not after a lost run.
    sites, missing = 0, []
    for f in sorted(glob.glob(os.path.join(HERE, "run-*.py")) + glob.glob(os.path.join(HERE, "judge-*.py"))):
        tree = ast.parse(open(f, encoding="utf-8").read())
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            calls = [c for c in ast.walk(fn) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)]
            if any(c.func.attr == "urlopen" for c in calls):
                sites += 1
                if not any(c.func.attr == "record" and getattr(c.func.value, "id", "") == "_rawlog" for c in calls):
                    missing.append(f"{os.path.basename(f)}:{fn.name}")
    check("API call sites found (denominator)", sites >= 12, True)
    check("every API call site keeps its raw response", missing, [])


# --------------------------------------------------------------------------
# _http — the API key never follows a redirect
# --------------------------------------------------------------------------
def test_desc_routing_provider():
    print("run-desc-routing.py: which key goes to which host")
    m = load("run-desc-routing.py", "desc_routing_provider")
    for provider, host, header, model in (
            ("openrouter", "openrouter.ai", ("Authorization", "Bearer K"), "anthropic/claude-sonnet-4.6"),
            ("anthropic", "api.anthropic.com", ("X-api-key", "K"), "claude-sonnet-4-6")):
        r = m.build_request("anthropic/claude-sonnet-4.6", "K", "p", 0.0, provider)
        body = json.loads(r.data)
        check(f"{provider}: host", r.host, host)
        check(f"{provider}: only header with the key", [h for h in r.header_items() if "K" in h[1]], [header])
        check(f"{provider}: model", body["model"], model)
        check(f"{provider}: temperature 0 is sent", body["temperature"], 0.0)
    check("anthropic: reply", m.reply_text({"content": [{"type": "text", "text": "sota-go"}],
                                            "stop_reason": "end_turn"}, "anthropic"), ("sota-go", "end_turn"))
    check("openrouter: reply", m.reply_text({"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}]}),
          ("x", "stop"))
    try:
        m.reply_text({"content": [{"type": "text", "text": "sota-"}], "stop_reason": "max_tokens"}, "anthropic")
        check("a cut-off answer stops the run", "scored", "stopped")
    except SystemExit:
        check("a cut-off answer stops the run", "stopped", "stopped")
    import urllib.error
    tried = []

    def refuse(req, timeout):
        tried.append(1)
        raise urllib.error.HTTPError(req.full_url, 400, "no credit", {}, io.BytesIO(b"credit balance is too low"))
    real, m._http.urlopen = m._http.urlopen, refuse
    try:
        m.call("anthropic/claude-sonnet-4.6", "K", "p", 0.0, provider="anthropic")
    except SystemExit:
        pass
    finally:
        m._http.urlopen = real
    check("a refused request is sent once", len(tried), 1)
    try:
        m.anthropic_model("openai/gpt-x")
        check("another vendor's model is refused", "accepted", "refused")
    except SystemExit:
        check("another vendor's model is refused", "refused", "refused")


def test_http_no_redirect():
    print("_http.urlopen()")
    import glob
    import http.server
    import threading
    import urllib.error
    import urllib.request
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization")))
            self.send_response(302 if self.path == "/api" else 200)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = "http://127.0.0.1:%d" % srv.server_port
        req = urllib.request.Request(url + "/api", headers={"Authorization": "Bearer x"})
        urllib.request.urlopen(req, timeout=10).close()
        check("control: plain urllib hands the key to the redirect target", seen[-1], ("/elsewhere", "Bearer x"))
        del seen[:]
        try:
            load("_http.py", "ht").urlopen(req, timeout=10)
            check("a redirect is refused", "followed", "refused")
        except urllib.error.HTTPError as e:
            check("a redirect is refused", e.code, 302)
            e.close()
        check("the redirect target was never called", [p for p, _ in seen], ["/api"])
    finally:
        srv.shutdown()
        srv.server_close()
    bare = [os.path.basename(f) for f in glob.glob(os.path.join(HERE, "*.py"))
            if os.path.basename(f) not in ("_http.py", "test_scoring.py", "smoke-runners.py")
            and "urllib.request.urlopen(" in open(f, encoding="utf-8").read()]
    check("no runner calls urllib.request.urlopen directly", bare, [])


# --------------------------------------------------------------------------
# run-prompt-independence — which rules files the `pre` arm is built from
# (ROADMAP 108: a rules file split out after the ablation ref has no old text)
# --------------------------------------------------------------------------
def test_prompt_independence_bundle():
    print("run-prompt-independence.bundle()")
    m = load("run-prompt-independence.py", "rpi")
    old, new = "skills/old.md", "skills/new.md"
    split = {"id": "s", "rules_files": [old, new], "rules_files_pre": [old]}

    def outcome(case, at_ref):
        """Files the pre arm loads when the ref holds `at_ref`, or 'refused'."""
        m.file_at = lambda ref, rel: at_ref.get(rel)
        try:
            text = m.bundle(case, "pre", "REF", "PRINCIPLES")
        except SystemExit:
            return "refused"
        return [r for r in (old, new, "skills/typo.md") if f"===== {r} =====" in text]

    check("new file, pre list declared -> pre arm loads the declared list",
          outcome(split, {old: "OLD TEXT"}), [old])
    check("new file, nothing declared -> refused",
          outcome({"id": "u", "rules_files": [old, new]}, {old: "OLD TEXT"}), "refused")
    check("declared pre file also missing at the ref -> refused",
          outcome({**split, "rules_files_pre": ["skills/typo.md"]}, {old: "OLD TEXT"}), "refused")
    check("empty pre list -> refused, never a library arm with no rules",
          outcome({**split, "rules_files_pre": []}, {old: "OLD TEXT"}), "refused")
    # At a later ref both files exist. Using the declared list there would make pre and
    # post differ by construction, and report an untouched case as treated.
    check("ref holds every file -> declared list is ignored",
          outcome(split, {old: "OLD TEXT", new: "NEW TEXT"}), [old, new])
    m.file_at = lambda ref, rel: {old: "OLD TEXT"}.get(rel)
    check("pre arm carries the ref's text",
          "OLD TEXT" in m.bundle(split, "pre", "REF", "PRINCIPLES"), True)

    ids = [c["id"] for c in m.load_cases(m.CASES)]
    check("every self-test reference names a loaded case",
          [i for i in m.SELFTEST_REFS if i not in ids], [])


def test_local_ab():
    print("run-local-ab: verdict parsing, agreement, address guard")
    m = load("run-local-ab.py", "lab")

    def reply(*v):
        return json.dumps({"verdicts": [{"n": i, "v": x} for i, x in enumerate(v, 1)], "why": "x"})

    check("all present", m.parse_verdicts(reply("present", "present"), 2), [True, True])
    check("all absent", m.parse_verdicts(reply("absent", "absent"), 2), [False, False])
    check("mixed, inside prose and a fence",
          m.parse_verdicts("Sure {ok}:\n```json\n" + reply("present", "absent") + "\n```", 2), [True, False])
    check("one verdict short is no verdict", m.parse_verdicts(reply("present"), 2), None)
    check("another word is no verdict", m.parse_verdicts(reply("present", "partly"), 2), None)
    check("no JSON is no verdict", m.parse_verdicts("present, absent", 2), None)
    t, f = True, False
    check("kappa: full agreement", m.kappa([(t, t), (f, f)]), 1.0)
    check("kappa: chance level", m.kappa([(t, t), (t, f), (f, t), (f, f)]), 0.0)
    check("kappa: a judge that always says present", m.kappa([(t, t), (t, f), (t, t), (t, f)]), 0.0)
    check("kappa: no variation is undefined, not 1", m.kappa([(t, t), (t, t)]), None)

    def address(url):
        old = os.environ.get("EVALS_LOCAL_URL")
        os.environ["EVALS_LOCAL_URL"] = url
        try:
            return m._local.base_url()
        except SystemExit:
            return "refused"
        finally:
            if old is None:
                del os.environ["EVALS_LOCAL_URL"]
            else:
                os.environ["EVALS_LOCAL_URL"] = old
    check("http to a private address", address("http://10.0.0.5:8000/"), "http://10.0.0.5:8000")
    check("http to a public address refused", address("http://8.8.8.8:8000"), "refused")
    check("http to a host name refused", address("http://models.example.com"), "refused")
    check("https anywhere", address("https://models.example.com"), "https://models.example.com")


def test_instruction_ab():
    print("run-instruction-ab: whole run on fake models, and what it must refuse")
    m = load("run-instruction-ab.py", "iab")
    task = {"id": "t1", "task": "Do it.", "criteria": ["one", "two"], "good": "GOOD", "bad": "BAD"}
    calls = []

    def chat(runner, model, prompt, max_tokens, temp, kwargs=None, **_):
        """The builder writes GOOD only when it was given the new rule; the judge reads GOOD or HALF."""
        calls.append((model, prompt))
        if model.startswith("judge"):
            answer = prompt.split("THE ANSWER:\n")[1].split("\n\nRUBRIC")[0]
            good = {"GOOD": 2, "HALF": 1}.get(answer.replace("```\n", "").split("\n")[0], 0)
            if model == "judge-yes":
                good = 2
            text = json.dumps({"verdicts": [{"n": i, "v": "present" if i <= good else "absent"} for i in (1, 2)]})
        else:
            text = "GOOD" if "NEW RULE" in prompt else "```\nHALF\n```" if "OLD RULE" in prompt else "nothing"
        return {"text": text, "finish": "stop", "usage": None, "secs": 0.0}
    m._local.chat = chat

    with tempfile.TemporaryDirectory() as d:
        def path(name, text=None):
            p = os.path.join(d, name)
            if text is not None:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
            return p

        def go(*args):
            """(exit message or None, stdout)"""
            out, old = io.StringIO(), sys.argv
            sys.argv = ["x", *args]
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    m.main()
                return None, out.getvalue()
            except SystemExit as e:
                return str(e.code), out.getvalue()
            finally:
                sys.argv = old

        # A git hook runs this file with GIT_DIR and GIT_INDEX_FILE naming the real repository, and
        # both beat `git -C`: without this the commit below would land there.
        env = {k: os.environ.pop(k, None) for k in
               [x for x in os.environ if x.startswith("GIT_")] + ["EVALS_LOCAL_URL", "EVALS_RAWLOG_DIR"]}

        def git(*args):
            subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@localhost", *args],
                           check=True, capture_output=True)
        rules, tasks = path("RULES.md", "OLD RULE"), path("t.jsonl", "# note\n" + json.dumps(task) + "\n")
        git("init", "-q")
        git("add", "RULES.md")
        git("commit", "-q", "-m", "one", "--no-verify")
        same = go("plan", "--file", rules, "--old", "HEAD", "--tasks", tasks)[0]
        check("old equal to new is refused", "the same at HEAD" in same, True)
        path("RULES.md", "NEW RULE")
        os.environ["EVALS_LOCAL_URL"] = "http://127.0.0.1:9"
        try:
            def run(out, *extra, judge="judge-a", model="b"):
                return go("run", "--file", rules, "--old", "HEAD", "--tasks", tasks, "--model", model,
                          "--judge", judge, "--samples", "2", "--out", path(out), *extra)
            err, text = run("r.jsonl")
            check("a full run finishes", err, None)
            check("none, old and new are scored apart",
                  [w in text for w in ("none  0.00", "old   0.50", "new   1.00")], [True] * 3)
            check("counts per criterion", "none 0/2  old 0/2  new 2/2  two" in text, True)
            check("old to new difference", "old -> new: delta +0.500" in text, True)
            check("answers without code are counted", "none 2/2, old 0/2, new 2/2" in text, True)
            check("two models: no warning", "WARNING" in text, False)
            judged = [p for model, p in calls if model == "judge-a"]
            check("the judge is never shown the instructions", any("RULE" in p for p in judged), False)
            n = len(calls)
            check("a finished run asks for nothing again", (run("r.jsonl")[0], len(calls) - n), (None, 0))
            check("report alone prints the same", go("report", "--out", path("r.jsonl"))[1] == text, True)
            check("another judge needs a new file", "other settings (judge)" in run("r.jsonl", judge="judge-b")[0], True)
            path("RULES.md", "NEW RULE, edited")
            check("an edited file needs a new results file", "other settings (versions)" in run("r.jsonl")[0], True)
            n = len(calls)
            check("a judge that says yes to everything is refused",
                  "cannot tell your good and bad answers apart" in run("y.jsonl", judge="judge-yes")[0], True)
            check("and nothing was built", [c for c in calls[n:] if c[0] == "b"], [])
            m._local.chat = lambda *a, **k: {**chat("", "judge-a", a[2], 1, 0), "finish": "stop"} \
                if "RUBRIC" in a[2] else chat(*a, **k)
            check("one model for both jobs: warned",
                  "WARNING: the same model" in run("s.jsonl", model="both", judge="both")[1], True)
        finally:
            for k, v in env.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v
        for label, bad in (("no criteria", {**task, "criteria": []}), ("no bad answer", {**task, "bad": " "}),
                           ("a list, not an object", [1])):
            err = go("plan", "--file", rules, "--tasks", path("bad.jsonl", json.dumps(bad) + "\n"))[0]
            check(f"tasks refused: {label}", (err or "").startswith("FAIL"), True)
        err = go("plan", "--file", rules, "--tasks", path("empty.jsonl", "# only a note\n"))[0]
        check("tasks refused: none at all", "no tasks" in err, True)
        err = go("plan", "--file", rules, "--old", "no-such", "--tasks", tasks)[0]
        check("an unknown --old is refused", "is not a commit" in err, True)
    check("code estimate: three code lines", m.looks_like_code("x = 1;\nfoo();\nif (a) {"), True)
    check("code estimate: prose", m.looks_like_code("I need to know more.\nWhich database is it?"), False)


if __name__ == "__main__":
    for t in (test_run_clean, test_run_adjudication, test_run_repo_audit,
              test_run_reimplement, test_stats, test_rawlog,
              test_prompt_independence_bundle, test_http_no_redirect,
              test_desc_routing_provider,
              test_local_ab, test_instruction_ab):
        try:
            t()
        except Exception as e:                       # a scorer that crashes is a failure
            FAILURES.append(f"{t.__name__} raised {type(e).__name__}: {e}")
            print(f"  FAIL {t.__name__} raised {type(e).__name__}: {e}")
    print()
    if FAILURES:
        print(f"FAIL: {len(FAILURES)} scoring check(s) failed")
        for f in FAILURES:
            print(f"  - {f}")
        sys.exit(1)
    # Report the denominator and fail closed on an empty scope: "0 checked, 0
    # failed, exit 0" is indistinguishable from a real pass, and an early return
    # or an emptied test tuple would have printed PASS here forever
    # (sota-code-security rules/11 §2.2).
    if CHECKS < MIN_CHECKS:
        print(f"FAIL: only {CHECKS} scoring check(s) ran, expected at least "
              f"{MIN_CHECKS} — did a test return early?")
        sys.exit(1)
    print(f"PASS: eval scoring functions behave correctly ({CHECKS} checks)")
