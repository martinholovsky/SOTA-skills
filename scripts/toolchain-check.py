#!/usr/bin/env python3
"""Check a repository's declared toolchain: the tools it expects, their versions and end-of-life dates.

A repository declares what it needs in a `## Toolchain` section of its agent file (AGENTS.md by
default), as one Markdown table (sota-devsecops rules/17):

    ## Toolchain

    Verified: 2026-12-12

    | Tool | Kind | Check | Expect | EOL | Pinned in | Needed by |
    |---|---|---|---|---|---|---|
    | Python | runtime | `python3 --version` | >=3.12 | 2028-10-31 (endoflife.date/python) | .python-version | tests, hooks |
    | gitleaks | tool | `gitleaks version` | >=8.18 | n/a | .pre-commit-config.yaml | pre-commit |
    | PostgreSQL | service | — | 16 | 2028-11-09 (endoflife.date/postgresql) | compose.yaml | integration tests |

Columns: Tool, Check, Expect and EOL are required; Kind (runtime | tool | service, default tool),
Pinned in and Needed by are optional.
  Check   the command that prints the version, run WITHOUT a shell: a bare program name found on
          PATH (no path separator) and at most three version-query words (--version, -version,
          -V, -v, version, --client, --short). Anything else (`python3 -c ...`, `./x`,
          `npm install x`) is refused, never run, because the table is repository
          content and a cloned repository is not trusted. `—` means not checkable here.
  Expect  `any`, `>=X.Y[.Z]`, or `X.Y[.Z]` (that release line).
  EOL     a date (`YYYY-MM-DD`, with its source), `none published (<where you looked>)`, or `n/a`
          for a tool with no support policy. A runtime row needs a date or `none published`:
          principle 1 of the library's router. A past date fails unless the cell says
          `accepted until YYYY-MM-DD: <reason>` with that date still ahead. `TODO` fails.
  Pinned in  the native file(s) holding the pin (.tool-versions, mise.toml, .python-version,
          rust-toolchain.toml, go.mod, global.json, package.json, ...). Each must exist, and
          should mention the expected version.
`Verified:` is the date the versions and EOL dates were last looked up; past --max-age days
(default 183) the table is stale and fails.

Usage:
  python3 scripts/toolchain-check.py [--file AGENTS.md] [--repo .] [--no-run] [--strict] [--json]
  python3 scripts/toolchain-check.py --scaffold      # a draft section from the pin files present
  python3 scripts/toolchain-check.py --self-test
  --no-run   check the table, the dates and the pin files, but run no command (for CI without the tools)
  --strict   warnings fail too (EOL within 90 days, a pin file that does not mention its version,
             a native pin file no row names, no Verified line)
  --today    YYYY-MM-DD to evaluate dates against (testing)

EXIT: 0 every row holds (warnings allowed unless --strict), 1 a problem (missing tool, version
outside Expect, past or missing EOL, stale table, refused check, missing pin file, no section),
2 usage error.
A missing tool is a question for the operator (install it, or approve a container), never a skip.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PIN_FILES = (".tool-versions", "mise.toml", ".mise.toml", ".config/mise.toml", ".python-version",
             ".nvmrc", ".node-version", ".ruby-version", ".java-version", ".sdkmanrc",
             "rust-toolchain.toml", "rust-toolchain", "global.json")
SECTION = re.compile(r"^(#{2,6})\s+Toolchain\b.*$", re.I | re.M)
CMD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
# The words a check may pass: version queries only, so a table cannot make a check install, fetch
# or write anything (`npm install x`, `curl host`). Extend it here, with a self-test case.
VERSION_WORDS = frozenset({"--version", "-version", "-V", "-v", "version", "--client", "--short"})
VER = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")
WANT = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?")  # an Expect may be a bare major: >=4
DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
WAIVER = re.compile(r"accepted until (\d{4}-\d{2}-\d{2})", re.I)
DASH = {"", "-", "—", "–", "n/a", "none"}
REQUIRED = ("tool", "check", "expect", "eol")
WARN_DAYS = 90
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _safe(text: str) -> str:
    """Escape C0 (but tab), DEL, C1 and ESC before repository text reaches a terminal (CWE-150)."""
    return _CTRL.sub(lambda m: "\\x%02x" % ord(m.group(0)), text)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _vt(s: str):
    m = VER.search(s)
    return tuple(int(x) for x in m.groups() if x is not None) if m else None


def section(text: str):
    """The Toolchain section's text, or None."""
    m = SECTION.search(text)
    if not m:
        return None
    level, rest = len(m.group(1)), text[m.end():]
    nxt = re.search(r"^#{2,%d}\s" % level, rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def parse(sec: str):
    """(rows, verified-date-or-None, problems)."""
    problems, rows, header = [], [], None
    v = re.search(r"^\s*\**Verified:?\**:?\s*(\d{4}-\d{2}-\d{2})", sec, re.M | re.I)
    verified = v.group(1) if v else None
    for line in sec.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = _cells(line)
        if header is None:
            header = [c.lower().strip("* ") for c in cells]
            missing = [c for c in REQUIRED if c not in header]
            if missing:
                problems.append(f"table header lacks column(s) {', '.join(missing)}: {_safe(line.strip())}")
                return [], verified, problems
            continue
        if set(line.replace("|", "").strip()) <= set("-: "):
            continue
        row = {h: (cells[i] if i < len(cells) else "") for i, h in enumerate(header)}
        row["kind"] = (row.get("kind") or "tool").lower()
        rows.append(row)
    if header is None:
        problems.append("the Toolchain section holds no table")
    return rows, verified, problems


def argv_of(check: str):
    """(argv, None) for a safe check, (None, reason) otherwise, ([], None) for `—`."""
    c = check.strip().strip("`").strip()
    if c.lower() in DASH:
        return [], None
    words = c.split()
    if not CMD.match(words[0]):
        return None, f"program `{_safe(words[0])}` is not a bare name on PATH"
    if len(words) > 4 or not all(w in VERSION_WORDS for w in words[1:]):
        return None, f"only version queries are run ({', '.join(sorted(VERSION_WORDS))}; at most three)"
    return words, None


def expect_ok(expect: str, got):
    e = re.sub(r"\(.*?\)", "", expect).strip()
    if e.lower() in ("any", "") or got is None:
        return e.lower() in ("any", ""), e
    m = WANT.search(e)
    if m is None:
        return False, e
    want = tuple(int(x) for x in m.groups() if x is not None)
    if e.startswith(">="):
        return got >= want, e
    return got[: len(want)] == want, e


def run_check(argv: list[str], timeout: float = 10.0):
    """(version-tuple-or-None, output-head, error-or-None)."""
    exe = shutil.which(argv[0])
    if exe is None:
        return None, "", "not found on PATH"
    try:
        p = subprocess.run([exe] + argv[1:], capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, "", f"did not run: {e.__class__.__name__}"
    out = (p.stdout + "\n" + p.stderr).strip()
    head = _safe(out.splitlines()[0][:100]) if out else ""
    if p.returncode != 0:
        return _vt(out), head, f"exited {p.returncode}"
    return _vt(out), head, None


def evaluate(text: str, repo: Path, today: dt.date, run: bool = True, max_age: int = 183) -> dict:
    res = {"rows": [], "problems": [], "warnings": [], "verified": None, "checked": 0, "unchecked": 0}
    sec = section(text)
    if sec is None:
        res["problems"].append("no `## Toolchain` section: add one (sota-devsecops rules/17; "
                               "`toolchain-check.py --scaffold` drafts it from the pin files present)")
        return res
    rows, verified, probs = parse(sec)
    res["problems"] += probs
    res["verified"] = verified
    if not rows and not probs:
        res["problems"].append("the Toolchain table has no rows: 0 tools declared is not a checked toolchain")
    if verified is None:
        res["warnings"].append("no `Verified: YYYY-MM-DD` line: nobody can tell when the versions and EOL dates were looked up")
    elif (today - dt.date.fromisoformat(verified)).days > max_age:
        res["problems"].append(f"Verified {verified} is over {max_age} days old: look the versions and EOL dates up again")
    named = set()
    for r in rows:
        name, kind = _safe(r.get("tool", "?")), r["kind"]
        out = {"tool": name, "kind": kind, "status": "ok", "notes": []}
        bad, warn = res["problems"].append, res["warnings"].append
        # EOL
        eol = r.get("eol", "").strip()
        no_date = eol.lower().startswith(("none published", "n/a"))  # a date in its note is when you looked
        d, w = (None, None) if no_date else (DATE.search(eol), WAIVER.search(eol))
        if "todo" in eol.lower() or eol.lower() in ("", "?"):
            bad(f"{name}: EOL not looked up ({_safe(eol) or 'empty'})")
        elif kind == "runtime" and not d and not eol.lower().startswith("none published"):
            bad(f"{name}: a runtime needs an EOL date or `none published (<where you looked>)`, not `{_safe(eol)}`")
        elif d:
            when = dt.date.fromisoformat(d.group(1))
            if w and w.group(1) != d.group(1):
                until = dt.date.fromisoformat(w.group(1))
                if until < today:
                    bad(f"{name}: the acceptance of its past EOL expired {until}: re-decide it")
                else:
                    out["notes"].append(f"past EOL {when}, accepted until {until}")
            elif when < today:
                bad(f"{name}: past end of life since {when} (upgrade, or record `accepted until <date>: <reason>`)")
            elif (when - today).days <= WARN_DAYS:
                warn(f"{name}: end of life {when}, within {WARN_DAYS} days")
        # pin files
        for p in [x.strip() for x in r.get("pinned in", "").split(",") if x.strip().lower() not in DASH]:
            named.add(p)
            f = repo / p
            if not f.is_file():
                bad(f"{name}: pinned in {_safe(p)}, which does not exist")
                continue
            want = _vt(re.sub(r"\(.*?\)", "", r.get("expect", "")))
            if want and ".".join(map(str, want)) not in f.read_text(encoding="utf-8", errors="replace"):
                warn(f"{name}: {_safe(p)} does not mention {'.'.join(map(str, want))} (the table and the pin may have drifted)")
        # the check itself
        argv, why = argv_of(r.get("check", ""))
        if argv is None:
            bad(f"{name}: check refused, not run: {why}")
            out["status"] = "refused"
        elif not argv:
            res["unchecked"] += 1
            out["status"] = "unchecked"
        elif not run:
            res["unchecked"] += 1
            out["status"] = "not run (--no-run)"
        else:
            res["checked"] += 1
            got, head, err = run_check(argv)
            out["found"] = ".".join(map(str, got)) if got else None
            if err == "not found on PATH":
                bad(f"{name}: `{argv[0]}` is not installed (needed by {_safe(r.get('needed by', '') or '?')}): "
                    f"ask the operator to install it, or to approve a container; never skip what needs it")
                out["status"] = "missing"
            elif err:
                bad(f"{name}: `{' '.join(argv)}` {err} ({head})")
                out["status"] = "error"
            else:
                ok, e = expect_ok(r.get("expect", ""), got)
                if not ok:
                    bad(f"{name}: found {out['found'] or 'no version in: ' + head}, expected {_safe(e)}")
                    out["status"] = "mismatch"
        res["rows"].append(out)
    for p in PIN_FILES:
        if (repo / p).is_file() and p not in named:
            res["warnings"].append(f"{p} pins a version and no row names it in `Pinned in`")
    return res


def scaffold(repo: Path) -> str:
    rows = []
    guesses = {".python-version": ("Python", "runtime", "python3 --version"), ".nvmrc": ("Node.js", "runtime", "node --version"),
               ".node-version": ("Node.js", "runtime", "node --version"), ".ruby-version": ("Ruby", "runtime", "ruby --version"),
               ".java-version": ("Java", "runtime", "java -version"), "rust-toolchain.toml": ("Rust", "runtime", "rustc --version"),
               "rust-toolchain": ("Rust", "runtime", "rustc --version"), "global.json": (".NET SDK", "runtime", "dotnet --version"),
               "go.mod": ("Go", "runtime", "go version")}
    for p, (tool, kind, chk) in guesses.items():
        f = repo / p
        if f.is_file():
            v = _vt(f.read_text(encoding="utf-8", errors="replace"))
            rows.append(f"| {tool} | {kind} | `{chk}` | {'.'.join(map(str, v[:2])) if v else 'TODO'} | TODO | {p} | TODO |")
    for p in (".tool-versions", "mise.toml", ".mise.toml"):
        if (repo / p).is_file():
            rows.append(f"| TODO (one row per tool in {p}) | TODO | TODO | TODO | TODO | {p} | TODO |")
    if (repo / ".pre-commit-config.yaml").is_file():
        rows.append("| pre-commit | tool | `pre-commit --version` | any | n/a | — | hooks |")
    rows = rows or ["| TODO | TODO | TODO | TODO | TODO | — | TODO |"]
    return ("## Toolchain\n\n"
            "What a working copy needs, checked by `toolchain-check.py`. Each EOL is looked up, never recalled;\n"
            "the TODO cells fail the check until they are filled.\n\n"
            f"Verified: TODO\n\n| Tool | Kind | Check | Expect | EOL | Pinned in | Needed by |\n|---|---|---|---|---|---|---|\n"
            + "\n".join(rows) + "\n")


def render(res: dict) -> str:
    n = len(res["rows"])
    lines = [f"toolchain: {n} declared, {res['checked']} checked, {res['unchecked']} not run; verified {res['verified'] or 'never'}"]
    for r in res["rows"]:
        lines.append(f"  {r['status']:<20} {r['tool']} ({r['kind']})" + (f" found {r['found']}" if r.get("found") else "")
                     + ("; " + "; ".join(r["notes"]) if r["notes"] else ""))
    lines += [f"problem: {p}" for p in res["problems"]] + [f"warning: {w}" for w in res["warnings"]]
    return "\n".join(lines) + "\n"


def self_test() -> int:
    fails, ran = [], [0]

    def ok(cond, what):
        ran[0] += 1
        if not cond:
            fails.append(what)

    today = dt.date(2026, 12, 12)
    with tempfile.TemporaryDirectory() as td:
        root, bindir = Path(td) / "repo", Path(td) / "bin"
        root.mkdir()
        bindir.mkdir()
        tool = bindir / "faketool"
        tool.write_text("#!/bin/sh\necho 'faketool version 2.4.1'\n")
        tool.chmod(0o755)
        (root / ".python-version").write_text("3.12\n")
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = str(bindir) + os.pathsep + old_path
        try:
            def doc(rows, verified="2026-12-01"):
                return (f"# x\n\n## Toolchain\n\nVerified: {verified}\n\n| Tool | Kind | Check | Expect | EOL | Pinned in | Needed by |\n"
                        "|---|---|---|---|---|---|---|\n" + "\n".join(rows) + "\n\n## Next\n| a | b |\n")
            good = "| Fake | tool | `faketool --version` | >=2.4 | n/a | — | ci |"
            py = "| Python | runtime | — | 3.12 | 2028-10-31 (endoflife.date) | .python-version | tests |"
            r = evaluate(doc([good, py]), root, today)
            ok(not r["problems"] and r["checked"] == 1 and r["unchecked"] == 1, f"good table passes: {r['problems']}")
            ok(r["rows"][0].get("found") == "2.4.1", "version read from the tool's output")
            r = evaluate(doc([good.replace(">=2.4", "2.5")]), root, today)
            ok(any("expected 2.5" in p for p in r["problems"]), "a version outside Expect fails")
            r = evaluate(doc([good.replace(">=2.4", "2.4")]), root, today)
            ok(not r["problems"], "a release-line Expect (2.4) matches 2.4.1")
            r = evaluate(doc(["| Gone | tool | `nosuchtool-xyz --version` | any | n/a | — | build |"]), root, today)
            ok(any("not installed" in p and "operator" in p for p in r["problems"]), "a missing tool fails and names the operator")
            for bad_chk in ("`python3 -c 'import os'`", "`./faketool --version`", "`faketool --version; id`", "`/bin/faketool -v`", "`npm install evilpkg`", "`curl host.example`"):
                r = evaluate(doc([f"| Bad | tool | {bad_chk} | any | n/a | — | x |"]), root, today)
                ok(any("refused" in p for p in r["problems"]) and r["checked"] == 0, f"unsafe check refused, not run: {bad_chk}")
            r = evaluate(doc([py.replace("2028-10-31", "2025-10-31")]), root, today)
            ok(any("past end of life" in p for p in r["problems"]), "a past EOL fails")
            r = evaluate(doc([py.replace("2028-10-31 (endoflife.date)", "2025-10-31, accepted until 2027-06-30: stock macOS ships it")]), root, today)
            ok(not r["problems"], f"an accepted past EOL passes until its date: {r['problems']}")
            r = evaluate(doc([py.replace("2028-10-31 (endoflife.date)", "2025-10-31, accepted until 2026-06-30: x")]), root, today)
            ok(any("expired" in p for p in r["problems"]), "an expired acceptance fails")
            r = evaluate(doc([py.replace("2028-10-31 (endoflife.date)", "n/a")]), root, today)
            ok(any("runtime needs an EOL" in p for p in r["problems"]), "a runtime with no EOL fails")
            r = evaluate(doc([py.replace("2028-10-31 (endoflife.date)", "none published (checked the project site, 2026-01-01)")]), root, today)
            ok(not r["problems"] and not r["warnings"], f"`none published` passes, and the date it was looked up is not read as an EOL: {r}")
            r = evaluate(doc([good.replace(">=2.4", ">=2")]), root, today)
            ok(not r["problems"], "a bare-major floor (>=2) matches 2.4.1")
            r = evaluate(doc([good.replace(">=2.4", ">=3")]), root, today)
            ok(any("expected >=3" in p for p in r["problems"]), "a bare-major floor (>=3) rejects 2.4.1")
            r = evaluate(doc([good.replace("n/a", "TODO")]), root, today)
            ok(any("not looked up" in p for p in r["problems"]), "an EOL of TODO fails")
            r = evaluate(doc([py.replace("2028-10-31", "2027-01-31")]), root, today)
            ok(not r["problems"] and any("within 90 days" in w for w in r["warnings"]), "an EOL within 90 days warns")
            r = evaluate(doc([good, py], verified="2026-01-01"), root, today)
            ok(any("over 183 days" in p for p in r["problems"]), "a stale Verified date fails")
            r = evaluate(doc([py.replace(".python-version", "mise.toml")]), root, today)
            ok(any("does not exist" in p for p in r["problems"]), "a named pin file that is missing fails")
            ok(any(".python-version pins" in w for w in r["warnings"]), "a pin file no row names warns")
            r = evaluate(doc([py.replace("| 3.12 |", "| 3.13 |")]), root, today)
            ok(any("does not mention 3.13" in w for w in r["warnings"]), "a pin file that disagrees with Expect warns")
            r = evaluate("# nothing here\n", root, today)
            ok(any("no `## Toolchain` section" in p for p in r["problems"]), "no section fails closed")
            r = evaluate(doc([]), root, today)
            ok(any("no rows" in p for p in r["problems"]), "an empty table fails closed")
            r = evaluate("## Toolchain\n\n| Tool | Check |\n|---|---|\n| a | `a` |\n", root, today)
            ok(any("lacks column" in p for p in r["problems"]), "a table missing required columns fails")
            r = evaluate(doc([good, py]), root, today, run=False)
            ok(not r["problems"] and r["checked"] == 0 and r["unchecked"] == 2, "--no-run runs nothing and still checks the table")
            sc = scaffold(root)
            ok("| Python | runtime |" in sc and "TODO" in sc, "scaffold drafts a row from .python-version")
            r = evaluate(sc, root, today, run=False)
            ok(any("not looked up" in p for p in r["problems"]), "a scaffold fails the check until its EOL cells are filled")
            ok(_safe("a\x1b[2Jb\x85c\td") == "a\\x1b[2Jb\\x85c\td", "control characters escaped")
            ok(main(["--file", str(root / "absent.md"), "--repo", str(root)]) == 1, "an unreadable file exits 1, no traceback")
        finally:
            os.environ["PATH"] = old_path
    if fails:
        for f in fails:
            print(f"FAIL self-test: {f}", file=sys.stderr)
        return 1
    print(f"ok self-test: toolchain-check (table, versions, EOL and acceptances, pins, refused checks, scaffold; {ran[0]} checks)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--file", type=Path, help="the file holding the Toolchain section (default: AGENTS.md, then CLAUDE.md)")
    ap.add_argument("--repo", type=Path, default=Path("."))
    ap.add_argument("--no-run", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--max-age", type=int, default=183)
    ap.add_argument("--today", type=dt.date.fromisoformat, default=None)
    ap.add_argument("--scaffold", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.scaffold:
        sys.stdout.write(scaffold(a.repo))
        return 0
    f = a.file or next((a.repo / n for n in ("AGENTS.md", "CLAUDE.md") if (a.repo / n).is_file()), a.repo / "AGENTS.md")
    try:
        text = f.read_text(encoding="utf-8")
    except OSError as e:
        print(f"error: cannot read {f}: {e.strerror}\nhint: pass --file, or add a `## Toolchain` section "
              f"(`toolchain-check.py --scaffold` drafts one)", file=sys.stderr)
        return 1
    res = evaluate(text, a.repo, a.today or dt.date.today(), run=not a.no_run, max_age=a.max_age)
    sys.stdout.write(json.dumps(res, indent=2) + "\n" if a.json else render(res))
    return 1 if res["problems"] or (a.strict and res["warnings"]) else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(line_buffering=True)
    try:
        sys.exit(main())
    except BrokenPipeError:
        sys.stderr.close()
        sys.exit(141)
