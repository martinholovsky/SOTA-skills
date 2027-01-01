#!/usr/bin/env python3
"""Is this repository's threat model present, pinned, and still true? Read only.

`/sota-close` and `/sota-init` run this; `sota-threat-modeling` rules/05 §4 is the rule. One line in
the agent file (AGENTS.md, CLAUDE.md, CLAUDE.local.md or GEMINI.md) records the operator's answer, so
an offer made once is not made again:

    Threat model: docs/threat-model.md
    Threat model: kept outside this repository (<where>), covers 1a2b3c4
    Threat model: declined 2026-12-14: a static site with no input

An in-repository model records the last commit it was checked against in a line of its own:

    Covers: 1a2b3c4      (any line starting `Covers:`, case-insensitive, Markdown emphasis allowed)

Status, one per run:
  no-code    no tracked source file: nothing to model (exit 0)
  declined   the agent file records a decline (exit 0)
  current    pinned, and no commit since the pin touches a re-model trigger surface (exit 0)
  missing    no line, no model file (exit 1): offer to build one
  unlinked   a model file exists but no agent-file line names it (exit 1): add the line
  unpinned   a model with no `Covers:` commit, or one this clone cannot resolve (exit 1)
  stale      commits since the pin touch trigger surfaces (exit 1): review them, update the
             affected rows, move the pin (rules/05 §4, incremental update discipline)
  usage error, or not a git work tree: exit 2, the error on stderr (JSON there under --json)

Trigger surfaces are file paths, the CI heuristics rules/05 §4 names: dependency manifests (not
lockfiles, which churn on every bump), interface definitions (`*.proto`, GraphQL, OpenAPI),
infrastructure and container files, and paths naming auth, sessions, tokens, crypto, middleware,
routes, handlers, webhooks or uploads; pipeline definitions; and code that runs on a user's or
developer's machine (git, agent and pre-commit hooks, installers and updaters). Test, fixture, example
and vendored paths are not surfaces. A path match is a candidate for a person to read, never a
verdict: the output lists the commits and what each touched. A document whose name matches
(`SESSION-PLAN.md`) is marked `(document)`: it runs nothing, but a design note can be a real lead.

The report goes to stdout. Commit subjects, paths and the agent-file line are repository content,
so control characters, DEL, C1 and bidi controls are escaped before printing (CWE-150), and git runs
with `core.fsmonitor=false`, since a configured monitor is a program the index read would start.

Usage:
  python3 scripts/threat-model-check.py [--repo .] [--json] [--limit 30]
  python3 scripts/threat-model-check.py --self-test

EXIT: 0 no-code, declined or current; 1 any other status (an action for the operator); 2 error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

AGENT_FILES = ("AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", "GEMINI.md")
LINE = re.compile(r"^\s*(?:[-*]\s+)?\**threat[ -]model\**\s*:\**\s*(.+?)\s*$", re.I | re.M)
COVERS = re.compile(r"^\s*(?:[-*]\s+)?\**covers\**\s*:\**\s*`?([0-9a-f]{7,40})\b", re.I | re.M)
INLINE_COVERS = re.compile(r"\bcovers\s+`?([0-9a-f]{7,40})\b", re.I)
# rules/05's checklist finds a machine-readable register this way; a prose model by its name
MODEL_FILE = re.compile(r"(^|/)threat[-_ ]?model[^/]*\.(md|ya?ml|json|py)$|(^|/)threagile[^/]*\.ya?ml$|(^|/)tm\.py$", re.I)
# a model inside a test fixture or an example is not the project's own (found on this library's tree:
# two probe fixtures named docs/threat-model.md read as an unlinked model)
NOT_OURS = re.compile(r"(^|/)(tests?|testdata|__tests__|spec|fixtures?|probe-fixtures|examples?|vendor|node_modules)/", re.I)
SOURCE = re.compile(r"\.(py|go|rs|c|h|cc|cpp|cxx|hpp|java|kts?|cs|php|rb|swift|jsx?|mjs|cjs|tsx?|sh|bash|scala|ex|exs|dart)$")

MANIFESTS = {"package.json", "pyproject.toml", "setup.py", "setup.cfg", "go.mod", "Cargo.toml", "Gemfile",
             "composer.json", "pom.xml", "build.gradle", "build.gradle.kts", "Package.swift", "Pipfile",
             "mix.exs", "pubspec.yaml"}
SURFACES = (
    ("dependency", lambda p: os.path.basename(p) in MANIFESTS or re.search(r"(^|/)requirements[^/]*\.txt$|\.csproj$", p)),
    ("interface", lambda p: re.search(r"\.(proto|graphqls?|gql)$|(^|/)(openapi|swagger)[^/]*\.(ya?ml|json)$", p, re.I)),
    ("infrastructure", lambda p: re.search(r"\.(tf|tfvars|bicep)$|(^|/)(Dockerfile|Containerfile)[^/]*$|"
                                           r"(^|/)(docker-)?compose[^/]*\.ya?ml$|(^|/)(k8s|kubernetes|helm|charts|deploy|manifests)/",
                                           p, re.I)),
    ("auth-or-entry", lambda p: re.search(r"(^|[/_.-])(auth\w*|login|session\w*|oauth|oidc|jwt|tokens?|permissions?|"
                                          r"rbac|acl|crypto\w*|middleware|routes?|router|handlers?|webhooks?|uploads?|"
                                          r"api)([/_.-]|$)", p, re.I)),
    ("pipeline", lambda p: re.search(r"(^|/)\.(github/workflows|circleci|buildkite)/|(^|/)\.gitlab-ci[^/]*\.ya?ml$|"
                                     r"(^|/)(Jenkinsfile|azure-pipelines|bitbucket-pipelines)[^/]*$|(^|/)action\.ya?ml$", p)),
    # `hooks/` alone would match every React project, so a folder of that name counts only for
    # script and config files, never .js/.ts.
    ("runs-on-machine", lambda p: re.search(r"(^|/)\.pre-commit-config\.yaml$|(^|/)\.(husky|githooks)/|"
                                            r"(^|/)hooks/[^/]+\.(json|ya?ml|sh|py)$|"
                                            r"[-_]hooks?\.(py|sh|rb)$|(^|/)(un)?(install|update|upgrade|bootstrap)(er)?\.(sh|ps1|py)$", p)),
)

DOCUMENT = re.compile(r"\.(md|markdown|rst|adoc)$", re.I)   # not .txt: requirements.txt is a manifest


def git(repo: Path, *args: str) -> tuple[int, str]:
    p = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(repo), *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout


UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def clean(text: str) -> str:
    """Repository text made safe for a terminal: C0 but tab, DEL, C1 and bidi controls as \\xNN/\\uNNNN."""
    return UNSAFE.sub(lambda m: ("\\x%02x" % ord(m.group())) if ord(m.group()) < 0x100 else ("\\u%04x" % ord(m.group())), text)


MODEL_DIRS = {"", "docs", "doc", "security", "threat-model", "threat-models", "threatmodel", "threat_model"}


def is_model_path(path: str) -> bool:
    """The project's own model sits at the root or directly under a docs/security folder (rules/05 §1).
    Measured 2026-12-14 over 29 local projects: 9 matched by name anywhere, 4 of them wrongly (reference
    files inside bundled skills, `skills/*/references/threat-model.md`, and a scanner's own
    `src/…/threat_model.py` source); this placement rule keeps the 5 real models and drops the 4."""
    if not MODEL_FILE.search(path) or NOT_OURS.search(path):
        return False
    parent = os.path.dirname(path)
    return os.path.basename(parent).lower() in MODEL_DIRS


def agent_line(repo: Path) -> tuple[str | None, str | None]:
    """(file, value) of the first `Threat model:` line in an agent file, read from disk."""
    for name in AGENT_FILES:
        f = repo / name
        if f.is_file():
            m = LINE.search(f.read_text(encoding="utf-8", errors="replace"))
            if m:
                return name, m.group(1).strip()
    return None, None


def surfaces(path: str) -> list[str]:
    if NOT_OURS.search(path):
        return []
    mark = " (document)" if DOCUMENT.search(path) else ""
    return [name + mark for name, test in SURFACES if test(path)]


def check(repo: Path, limit: int = 30) -> dict:
    rc, top = git(repo, "rev-parse", "--show-toplevel")
    if rc != 0:
        return {"status": "error", "detail": "not a git work tree: %s" % repo}
    repo = Path(top.strip())
    rc, files = git(repo, "ls-files")
    tracked = files.split("\n") if files else []
    out: dict = {"repo": str(repo), "tracked_files": len([f for f in tracked if f])}
    src = [f for f in tracked if SOURCE.search(f)]
    out["source_files"] = len(src)
    where, value = agent_line(repo)
    out["agent_line"] = {"file": where, "value": value} if where else None
    models = [f for f in tracked if is_model_path(f)]
    out["model_files"] = models
    if value and re.match(r"declined\b", value, re.I):
        out["status"] = "declined"
        return out
    if not src and not value and not models:
        out["status"] = "no-code"
        return out
    model, pin = None, None
    if value:
        token = value.strip("`").split()[0].strip("`,;()")
        if (repo / token).is_file():
            model = token
        else:
            out["external"] = value
            m = INLINE_COVERS.search(value)
            pin = m.group(1) if m else None
    elif models:
        out["status"] = "unlinked"
        return out
    else:
        out["status"] = "missing"
        return out
    if model:
        out["model"] = model
        m = COVERS.search((repo / model).read_text(encoding="utf-8", errors="replace"))
        pin = m.group(1) if m else None
    out["pin"] = pin
    if not pin or git(repo, "rev-parse", "--verify", "--quiet", pin + "^{commit}")[0] != 0:
        out["status"] = "unpinned"
        return out
    rc, log = git(repo, "log", "--no-merges", "--name-only", "--format=\x01%h %s", pin + "..HEAD")
    commits, hits = 0, []
    for block in log.split("\x01")[1:]:
        lines = [l for l in block.split("\n") if l.strip()]
        commits += 1
        head, paths = lines[0], lines[1:]
        if model:
            paths = [p for p in paths if p != model]
        touched = sorted({s for p in paths for s in surfaces(p)})
        if touched:
            hits.append({"commit": head, "surfaces": touched,
                         "paths": [p for p in paths if surfaces(p)][:5]})
    out["commits_since_pin"] = commits
    out["candidates"] = len(hits)
    out["shown"] = hits[:limit]
    out["status"] = "stale" if hits else "current"
    return out


def render(r: dict) -> str:
    s = r["status"]
    lines = ["threat-model-check: %s" % s]
    lines.append("  tracked files %d, source files %d" % (r["tracked_files"], r["source_files"]))
    if r.get("agent_line"):
        lines.append("  agent file %s: Threat model: %s" % (r["agent_line"]["file"], r["agent_line"]["value"]))
    else:
        lines.append("  agent file: no `Threat model:` line in %s" % ", ".join(AGENT_FILES))
    if r.get("model_files"):
        lines.append("  model files tracked: %s" % ", ".join(r["model_files"]))
    if "pin" in r:
        lines.append("  covers: %s" % (r["pin"] or "no `Covers:` commit"))
    if "commits_since_pin" in r:
        lines.append("  %d commit(s) since the pin, %d touch a trigger surface" % (r["commits_since_pin"], r["candidates"]))
        for h in r["shown"]:
            lines.append("    %s  [%s]  %s" % (h["commit"][:72], ", ".join(h["surfaces"]), ", ".join(h["paths"])))
        if r["candidates"] > len(r["shown"]):
            lines.append("    ... %d more (--limit)" % (r["candidates"] - len(r["shown"])))
    lines = [clean(l) for l in lines]
    nxt = {"no-code": "nothing to model",
           "declined": "nothing to do; the decline stands until someone removes the line",
           "current": "nothing to do",
           "missing": "offer to build one (sota-threat-modeling), or record `Threat model: declined <date>: <reason>`",
           "unlinked": "add `Threat model: <path>` to the agent file",
           "unpinned": "check the model against the default branch's HEAD, then write `Covers: <that sha>` in it",
           "stale": "read each listed commit; update the affected rows (rules/05 §4), then move `Covers:` to "
                    "the default branch's HEAD, after any merge: a branch commit's id dies with a squash or rebase merge"}[s]
    lines.append("  next: " + nxt)
    return "\n".join(lines)


def self_test() -> int:
    fails = []

    def ok(cond: bool, what: str) -> None:
        if not cond:
            fails.append(what)

    def run(d: Path, *a: str) -> None:
        subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True,
                       env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})

    def commit(d: Path, files: dict, msg: str) -> str:
        for k, v in files.items():
            (d / k).parent.mkdir(parents=True, exist_ok=True)
            (d / k).write_text(v, encoding="utf-8")
        run(d, "add", "-A")
        run(d, "commit", "-q", "-m", msg)
        return git(d, "rev-parse", "--short", "HEAD")[1].strip()

    with tempfile.TemporaryDirectory() as t:
        d = Path(t) / "r"
        d.mkdir()
        run(d, "init", "-q")
        commit(d, {"README.md": "docs only\n"}, "docs")
        ok(check(d)["status"] == "no-code", "a docs-only repository is no-code")
        commit(d, {"app/main.py": "print(1)\n", "tests/fixtures/good/docs/threat-model.md": "# x\n"}, "code")
        ok(check(d)["status"] == "missing", "code, no line, a model only inside a fixture: missing")
        commit(d, {"docs/threat-model.md": "# TM\n"}, "model")
        ok(check(d)["status"] == "unlinked", "a model file no agent line names: unlinked")
        commit(d, {"AGENTS.md": "# a\n\n- **Threat model:** `docs/threat-model.md`\n"}, "line")
        ok(check(d)["status"] == "unpinned", "a linked model with no Covers line: unpinned")
        commit(d, {"docs/threat-model.md": "# TM\n**Covers:** `deadbeef`\n"}, "bad pin")
        ok(check(d)["status"] == "unpinned", "a pin this clone cannot resolve: unpinned")
        head = git(d, "rev-parse", "--short", "HEAD")[1].strip()
        commit(d, {"docs/threat-model.md": "# TM\nCovers: %s\n" % head}, "pin")
        r = check(d)
        ok(r["status"] == "current" and r["commits_since_pin"] == 1 and r["candidates"] == 0,
           "the model's own update after the pin is not a trigger: current (%s)" % r)
        commit(d, {"app/util.py": "x = 1\n", "README.md": "more\n"}, "no surface")
        ok(check(d)["status"] == "current", "a commit touching no surface keeps it current")
        commit(d, {"app/auth/login.py": "def login(): pass\n"}, "auth")
        commit(d, {"pyproject.toml": "[project]\nname='x'\n"}, "dep")
        commit(d, {"uv.lock": "x\n"}, "lockfile only")
        r = check(d)
        ok(r["status"] == "stale" and r["candidates"] == 2, "auth path and manifest are candidates, a lockfile is not (%s)" % r)
        ok(r["shown"][0]["surfaces"] == [] or "dependency" in r["shown"][0]["surfaces"], "newest first: the manifest commit")
        ok(check(d, limit=1)["shown"].__len__() == 1, "--limit caps what is shown, not the count")
        (d / "AGENTS.md").write_text("Threat model: declined 2026-12-14: a toy\n", encoding="utf-8")
        ok(check(d)["status"] == "declined", "a decline read from disk wins, committed or not")
        (d / "AGENTS.md").write_text("Threat model: kept in the security wiki, covers %s\n" % head, encoding="utf-8")
        r = check(d)
        ok("default branch's HEAD" in render(r), "the stale advice names the default branch, not the current one")
        ok(r["status"] == "stale" and r.get("external"), "an external model pinned on its agent line is checked (%s)" % r.get("status"))
        (d / "AGENTS.md").write_text("Threat model: kept in the security wiki\n", encoding="utf-8")
        ok(check(d)["status"] == "unpinned", "an external model with no pin: unpinned")
        ok(check(Path(t))["status"] == "error", "not a work tree: error")
        (d / "AGENTS.md").write_text("Threat model: docs/threat-model.md\n", encoding="utf-8")
        commit(d, {"src/api.py": "x\n"}, "fix \x1b[2J\u202eevil\x9b")
        out = render(check(d))
        ok("\x1b" not in out and "\u202e" not in out and "\x9b" not in out and "\\x1b[2J" in out,
           "control and bidi characters in a commit subject are escaped: %r" % out[-160:])
    for p, want in (("docs/THREAT-MODEL.md", True), ("THREAT-MODEL.md", True), ("services/pay/docs/threat-model.md", True),
                    ("security/threagile.yaml", True), ("tm.py", True),
                    ("skills/ci-cd/references/threat-model.md", False), ("src/vuln_aid/recon/threat_model.py", False),
                    ("tests/fixtures/docs/threat-model.md", False), ("docs/threat-model-notes/x.md", False)):
        ok(is_model_path(p) == want, "is_model_path(%r) = %s, want %s" % (p, is_model_path(p), want))
    for p, want in (("src/api/users.py", ["auth-or-entry"]), ("internal/session_store.go", ["auth-or-entry"]),
                    ("deploy/k8s/app.yaml", ["infrastructure"]), ("proto/v1/svc.proto", ["interface"]),
                    ("requirements-dev.txt", ["dependency"]), ("docs/apiary.md", []), ("tokenizer.py", []),
                    ("docs/SESSION-PLAN.md", ["auth-or-entry (document)"]), ("deploy/NOTES.rst", ["infrastructure (document)"]),
                    ("requirements.txt", ["dependency"]),
                    ("src/rapid.py", []), ("Cargo.lock", []), ("package-lock.json", []),
                    (".github/workflows/ci.yml", ["pipeline"]), (".gitlab-ci.yml", ["pipeline"]),
                    ("Jenkinsfile", ["pipeline"]), ("hooks/hooks.json", ["runs-on-machine"]),
                    ("scripts/action-rules-hook.py", ["runs-on-machine"]), ("scripts/install.sh", ["runs-on-machine"]),
                    (".pre-commit-config.yaml", ["runs-on-machine"]), (".githooks/pre-push", ["runs-on-machine"]),
                    ("src/hooks/useCart.ts", []), ("src/hooks/useCart.jsx", []), ("docs/hook-notes.md", []),
                    ("scripts/reinstall-notes.md", []), (".github/ISSUE_TEMPLATE/bug.yml", []),
                    ("tests/auth/test_login.py", []), ("scripts/probe-fixtures/x/good/.github/workflows/a.yml", [])):
        ok(surfaces(p) == want, "surfaces(%r) = %s, want %s" % (p, surfaces(p), want))
    for f in fails:
        print("FAIL:", f)
    print("self-test: %s" % ("ok" if not fails else "FAILED %d" % len(fails)))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    r = check(Path(a.repo), a.limit)
    if r["status"] == "error":
        if a.json:
            sys.stderr.write(json.dumps({"status": "error", "code": "not_a_work_tree", "message": r["detail"]}) + "\n")
        else:
            sys.stderr.write("error: %s\nhint: pass --repo <a git checkout>\n" % clean(r["detail"]))
        return 2
    print(json.dumps(r, indent=1) if a.json else render(r))
    return 0 if r["status"] in ("no-code", "declined", "current") else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:              # `| head` closed the pipe: exit quietly, as rules/02 §4 asks
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(141)
