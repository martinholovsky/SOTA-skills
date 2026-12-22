#!/usr/bin/env python3
"""Does this repository say where its current status lives, and is that page still true? Read only.

`/sota-close` and `/sota-init` run this. Agents load the agent file (AGENTS.md, CLAUDE.md,
CLAUDE.local.md or GEMINI.md) by themselves, so one line there leads every tool to the one page that
holds status, and no second copy has to be kept current:

    Current status: docs/ROADMAP.md
    Current status: kept outside this repository (<where>)
    Current status: declined 2026-12-22: a single-file script

The page records when someone last checked it against the repository, and the default-branch commit
they checked it against (never the commit that carries the line: a commit cannot hold its own id):

    Status checked: 2026-12-22 at 1a2b3c4

WHAT COUNTS AS STALE. Not age, and not a number of commits: thirty typo fixes change no status and
one commit can. A later commit is a candidate when it touches
  - a tracked path the status names, in backticks or as a link, within the section that holds the
    `Status checked:` line (put the line under the heading whose content it vouches for; under the
    page's title it vouches for the whole page), or
  - a CHANGELOG, which is the project itself saying that something a user would notice changed.
A candidate is a lead for a person to read, never a verdict. The reverse holds too: `current` means no
such commit, not that every sentence is true.

"Later" means after the commit that last wrote the `Status checked:` line, found with `git blame`. The
recorded commit alone would make every pull request that updates its own status stale on arrival. The
number of commits between the two is printed, since work merged beside the check is among them.

Status, one per run:
  declined   the agent file records a decline (exit 0)
  external   the line says status is kept elsewhere, which this cannot check (exit 0)
  current    checked, and no later commit is a candidate (exit 0)
  missing    no line, no page with a usual name (exit 1)
  unlinked   a page with a usual name exists, but no agent-file line names one (exit 1)
  broken     the line names no file in this repository (exit 1)
  unchecked  the page has no `Status checked:` line, or its commit is not in this clone (exit 1)
  unscoped   the section names no tracked path and there is no CHANGELOG: nothing to compare (exit 1)
  stale      later commits are candidates (exit 1)
  usage error, not a git work tree, or a git command that failed: exit 2, the error on stderr (JSON there under --json)

Commit subjects, paths and the agent-file line are repository content, so control characters, DEL, C1
and bidi controls are escaped before printing (CWE-150); git runs with `core.fsmonitor=false`, since a
configured monitor is a program; and a page that resolves outside the repository is not read.

Usage:
  python3 scripts/project-status-check.py [--repo .] [--json] [--limit 20]
  python3 scripts/project-status-check.py --self-test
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
LINE = re.compile(r"^\s*(?:[-*]\s+)?\**current status\**\s*:\**\s*(.+?)\s*$", re.I | re.M)
CHECKED = re.compile(r"^\s*(?:[-*]\s+)?\**status checked\**\s*:\**\s*(\d{4}-\d{2}-\d{2})\s+at\s+`?([0-9a-f]{7,40})\b",
                     re.I | re.M)
HEADING = re.compile(r"^(#{1,6})\s")
FENCE = re.compile(r"^\s*(```|~~~)")
LINK = re.compile(r"\]\(<?([^)\s>]+)>?\)")
CODE = re.compile(r"`([^`\n]+)`")
# Usual names, at the root or directly under docs/. Exact stems: over 41 local repositories a
# substring match also took PNSTATUSDOT.md, PLAN-15.md and dated one-off plans (2026-12-22).
PAGE = re.compile(r"^(?:docs?/)?(?:(?:project[-_ ]?)?(?:roadmap|status|brief|plan)|todo|backlog|worklist|"
                  r"next[-_ ]?steps|(?:session[-_ ]?)?handoff)\.(?:md|rst|txt)$", re.I)
CHANGELOG = re.compile(r"(?:^|/)(?:changelog|changes|history|news)(?:\.(?:md|rst|txt))?$", re.I)
UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")
OK = ("declined", "external", "current")


def git(repo: Path, *args: str) -> tuple[int, str]:
    p = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false", "-C", str(repo), *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout


class GitError(Exception):
    pass


def must(repo: Path, *args: str) -> str:
    """Output of a git command whose failure must not read as an empty, and so clean, answer."""
    rc, out = git(repo, *args)
    if rc != 0:
        raise GitError("git %s failed (exit %d) in %s" % (args[0], rc, repo))
    return out


def clean(text: str) -> str:
    """Repository text made safe for a terminal: C0 but tab, DEL, C1 and bidi controls as \\xNN/\\uNNNN."""
    return UNSAFE.sub(lambda m: ("\\x%02x" if ord(m.group()) < 0x100 else "\\u%04x") % ord(m.group()), text)


def unfenced(text: str) -> str:
    """The text with fenced code blocks blanked, line numbers kept: an example line is not a record."""
    out, fence = [], None
    for line in text.split("\n"):
        m = FENCE.match(line)
        if m and fence in (None, m.group(1)):
            fence = None if fence else m.group(1)
            out.append("")
        else:
            out.append("" if fence else line)
    return "\n".join(out)


def read(path: Path) -> str:
    return unfenced(path.read_text(encoding="utf-8", errors="replace"))


def agent_line(repo: Path) -> tuple[str | None, str | None]:
    """(file, value) of the first `Current status:` line in an agent file, read from disk."""
    for name in AGENT_FILES:
        f = repo / name
        if f.is_file():
            m = LINE.search(read(f))
            if m:
                return name, m.group(1)
    return None, None


def page_of(repo: Path, value: str) -> str | None:
    """The repository file the value names, or None. A path resolving outside the repository is None."""
    m = LINK.search(value) if value.startswith("[") else None
    token = (m.group(1) if m else value.split()[0].strip("`*,;()")).split("#")[0]
    if not token:
        return None
    target = repo / token
    try:
        rel = target.resolve().relative_to(repo.resolve())
    except ValueError:
        return None
    return rel.as_posix() if target.is_file() else None


def section(text: str, lineno: int) -> str:
    """The section holding line `lineno` (0-based): its nearest heading to the next of the same or a
    higher level. With no heading above it, the whole text."""
    lines = text.split("\n")
    start, level = 0, 0
    for i in range(lineno, -1, -1):
        m = HEADING.match(lines[i])
        if m:
            start, level = i, len(m.group(1))
            break
    end = len(lines)
    if level:
        for i in range(lineno + 1, len(lines)):
            m = HEADING.match(lines[i])
            if m and len(m.group(1)) <= level:
                end = i
                break
    return "\n".join(lines[start:end])


def named_paths(text: str, page: str, tracked: list[str]) -> list[str]:
    """Tracked files, and folders written with a slash, that the text names from the root or the page."""
    files = set(tracked)
    folders = {f[:i] for f in tracked for i, c in enumerate(f) if c == "/"}
    tokens = {t for code in CODE.findall(text) for t in code.split()} | set(LINK.findall(text))
    out = set()
    for tok in tokens:
        bare = re.sub(r":\d+(?:-\d+)?$", "", tok.split("#")[0].strip("`'\",;()"))
        if not bare or bare.startswith("/"):
            continue
        for cand in (os.path.normpath(bare), os.path.normpath(os.path.join(os.path.dirname(page), bare))):
            if cand in files:
                out.add(cand)
            elif "/" in bare and cand in folders:
                out.add(cand + "/")
    return sorted(out - {page} - set(AGENT_FILES))


def check(repo: Path, limit: int = 20) -> dict:
    rc, top = git(repo, "rev-parse", "--show-toplevel")
    if rc != 0:
        return {"status": "error", "code": "not_a_work_tree", "detail": "not a git work tree: %s" % repo}
    repo = Path(top.rstrip("\n"))
    tracked = [f for f in must(repo, "ls-files").split("\n") if f]
    where, value = agent_line(repo)
    out: dict = {"repo": str(repo), "tracked_files": len(tracked),
                 "agent_line": {"file": where, "value": value} if where else None,
                 "pages": [f for f in tracked if PAGE.match(f)]}
    if not value:
        out["status"] = "unlinked" if out["pages"] else "missing"
        return out
    if re.match(r"declined\b", value, re.I):
        out["status"] = "declined"
        return out
    page = page_of(repo, value)
    if not page:
        # only an explicit "kept ..." or a URL is external: a typo in a path must not read as fine
        out["status"] = "external" if re.match(r"kept\b|\[?[^\s]*https?://", value, re.I) else "broken"
        return out
    out["page"] = page
    text = read(repo / page)
    m = CHECKED.search(text)
    out["checked"] = {"date": m.group(1), "commit": m.group(2)} if m else None
    if not m or git(repo, "rev-parse", "--verify", "--quiet", m.group(2) + "^{commit}")[0] != 0:
        out["status"] = "unchecked"
        return out
    pin = m.group(2)
    lineno = text.count("\n", 0, m.start(1))
    names = named_paths(section(text, lineno), page, tracked)
    logs = [f for f in tracked if CHANGELOG.search(f)]
    out["names"], out["changelogs"] = names, logs
    if not names and not logs:
        out["status"] = "unscoped"
        return out
    # the commit that last wrote the line; an uncommitted line was written now, and an untracked page
    # (or a failed blame) falls back to the recorded commit, which can only list more
    base = pin
    rc, blame = git(repo, "blame", "--porcelain", "-L", "%d,%d" % (lineno + 1, lineno + 1), "--", page)
    if rc == 0 and blame:
        sha = blame.split()[0]
        base = "HEAD" if set(sha) == {"0"} else sha
    out["written_in"] = base
    out["between"] = int(must(repo, "rev-list", "--count", "--no-merges", "%s..%s" % (pin, base)))
    log = must(repo, "log", "--no-merges", "--no-show-signature", "--name-only", "--format=%x01%h %s", base + "..HEAD")
    commits, hits = 0, []
    for block in log.split("\x01")[1:]:
        head, *paths = [l for l in block.split("\n") if l.strip()]
        commits += 1
        touched = [p for p in paths if p != page and
                   (p in logs or any(p == n or (n.endswith("/") and p.startswith(n)) for n in names))]
        if touched:
            hits.append({"commit": head, "paths": touched[:5]})
    out.update(commits_since=commits, candidates=len(hits), shown=hits[:limit])
    out["status"] = "stale" if hits else "current"
    return out


NEXT = {
    "declined": "nothing to do; the decline stands until someone removes the line",
    "external": "nothing this can check; confirm it by hand where it is kept",
    "current": "nothing to do",
    "missing": "offer a short status page, or record `Current status: declined <date>: <reason>`",
    "unlinked": "add `Current status: <path>` to the agent file, naming the one page that holds status",
    "broken": "make the line name a file here, or `kept outside this repository (<where>)`; status "
              "written in the agent file itself belongs on the page",
    "unchecked": "check the page against the repository, then write `Status checked: <date> at <default-branch commit>`",
    "unscoped": "name the files or folders each status line is about, so a later change can be matched to it",
    "stale": "read each commit, correct what it made false, then rewrite the `Status checked:` line",
}


def render(r: dict) -> str:
    lines = ["project-status-check: %s" % r["status"], "  tracked files %d" % r["tracked_files"]]
    if r["agent_line"]:
        lines.append("  agent file %s: Current status: %s" % (r["agent_line"]["file"], r["agent_line"]["value"]))
    else:
        lines.append("  agent file: no `Current status:` line in %s" % ", ".join(AGENT_FILES))
        lines.append("  pages with a usual name: %s" % (", ".join(r["pages"]) or "none"))
    if "checked" in r:
        c = r["checked"]
        lines.append("  checked: %s" % ("%s at %s" % (c["date"], c["commit"]) if c else "no `Status checked:` line"))
    if "names" in r:
        lines.append("  compared with %d named path(s), %d changelog(s): %s"
                     % (len(r["names"]), len(r["changelogs"]), ", ".join((r["names"] + r["changelogs"])[:8]) or "none"))
    if "commits_since" in r:
        lines.append("  %d commit(s) landed between the checked commit and the line itself" % r["between"])
        lines.append("  %d commit(s) since, %d touch what the status names" % (r["commits_since"], r["candidates"]))
        lines += ["    %s  [%s]" % (h["commit"][:72], ", ".join(h["paths"])) for h in r["shown"]]
        if r["candidates"] > len(r["shown"]):
            lines.append("    ... %d more (--limit)" % (r["candidates"] - len(r["shown"])))
    lines.append("  next: " + NEXT[r["status"]])
    return "\n".join(clean(l) for l in lines)


def self_test() -> int:
    fails: list[str] = []
    ran = [0]

    def ok(cond: bool, what: str) -> None:
        ran[0] += 1
        if not cond:
            fails.append(what)

    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

    def run(d: Path, *a: str) -> None:
        subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, env=env)

    def write(d: Path, files: dict) -> None:
        for k, v in files.items():
            (d / k).parent.mkdir(parents=True, exist_ok=True)
            (d / k).write_text(v, encoding="utf-8")

    def commit(d: Path, files: dict, msg: str) -> str:
        write(d, files)
        run(d, "add", "-A")
        run(d, "commit", "-q", "-m", msg)
        return git(d, "rev-parse", "--short", "HEAD")[1].strip()

    def expect(d: Path, want: str, what: str) -> dict:
        r = check(d)
        ok(r["status"] == want, "%s: want %s, got %s" % (what, want, r))
        return r

    page = "# Roadmap\n\n## Now\n\nStatus checked: 2026-12-22 at %s\n\n- parser: `src/parse.py` works\n%s\n## History\n\n- `old/gone.py`\n"
    with tempfile.TemporaryDirectory() as t:
        (Path(t) / "outside.md").write_text("Status checked: 2026-12-22 at abcdef1\n", encoding="utf-8")
        d = Path(t) / "r"
        d.mkdir()
        run(d, "init", "-q")
        ok(check(Path(t))["status"] == "error", "not a work tree: error")
        commit(d, {"README.md": "x\n", "src/parse.py": "1\n", "old/gone.py": "1\n", "docs/PLAN-15.md": "x\n"}, "one")
        expect(d, "missing", "no line and no usual page (PLAN-15.md is not one)")
        commit(d, {"docs/ROADMAP.md": "# Roadmap\n"}, "page")
        expect(d, "unlinked", "a page no agent line names")
        commit(d, {"AGENTS.md": "# a\n\n```text\nCurrent status: docs/ROADMAP.md\n```\n"}, "example only")
        expect(d, "unlinked", "a line inside a code fence is an example")
        for value, want in (("declined 2026-12-22: a toy", "declined"), ("kept outside this repository (the tracker)", "external"),
                            ("https://example.invalid/board", "external"), ("docs/RODMAP.md", "broken"),
                            ("Phase 2 in progress", "broken"), ("../outside.md", "broken")):
            write(d, {"AGENTS.md": "Current status: %s\n" % value})
            expect(d, want, "line value %r" % value)
        for value in ("docs/ROADMAP.md", "`docs/ROADMAP.md` (the open items)", "[docs/ROADMAP.md](docs/ROADMAP.md)"):
            write(d, {"AGENTS.md": "- **Current status:** %s\n" % value})
            expect(d, "unchecked", "a page with no check line, written as %r" % value)
        c0 = commit(d, {"AGENTS.md": "Current status: docs/ROADMAP.md\n"}, "line")
        commit(d, {"docs/ROADMAP.md": page % ("deadbeef", "")}, "bad commit")
        expect(d, "unchecked", "a commit this clone does not hold")
        write(d, {"docs/ROADMAP.md": "# R\n\nStatus checked: 2026-12-22 at %s\n\nAll fine.\n" % c0})
        expect(d, "unscoped", "names nothing tracked, no changelog")
        write(d, {"docs/ROADMAP.md": page % (c0, "")})
        expect(d, "current", "an uncommitted line was written now")
        # a branch that changes the parser, then records its own status in its last commit
        run(d, "checkout", "-q", "--", "docs/ROADMAP.md")
        commit(d, {"src/parse.py": "2\n"}, "the work itself")
        commit(d, {"docs/ROADMAP.md": page % (c0, "")}, "status")
        r = expect(d, "current", "work landed with its own status update is not stale on arrival")
        ok(r.get("between") == 3, "commits between the recorded commit and the line are counted: %s" % r.get("between"))
        for i in range(30):
            commit(d, {"README.md": "typo %d\n" % i}, "typo")
        commit(d, {"old/gone.py": "2\n"}, "a path only another section names")
        r = expect(d, "current", "31 commits that touch nothing the section names")
        ok(r.get("commits_since") == 31, "the denominator is printed: %s" % r.get("commits_since"))
        commit(d, {"docs/ROADMAP.md": page % (c0, "- note\n")}, "page edited, line not rewritten")
        commit(d, {"src/parse.py": "3\n"}, "fix \x1b[2J\u202eevil\x9b")
        r = expect(d, "stale", "a named file changed")
        ok(r.get("candidates") == 1, "only the parser commit is a candidate, not the page's own edit: %s" % r)
        text = render(r)
        ok("\\x1b[2J" in text and not re.search("[\x1b\u202e\x9b]", text), "control characters escaped: %r" % text)
        head = git(d, "rev-parse", "--short", "HEAD")[1].strip()
        commit(d, {"docs/ROADMAP.md": page % (head, "")}, "re-checked")
        expect(d, "current", "rewriting the line clears it")
        commit(d, {"CHANGELOG.md": "- new\n"}, "feature")
        commit(d, {"CHANGELOG.md": "- newer\n"}, "feature 2")
        r = expect(d, "stale", "a changelog entry is a candidate")
        ok(r["candidates"] == 2 and len(check(d, limit=1)["shown"]) == 1, "--limit caps what is shown, not the count")
        head = git(d, "rev-parse", "--short", "HEAD")[1].strip()
        commit(d, {"docs/ROADMAP.md": page % (head, "- guides: `docs/`\n")}, "names its own folder")
        commit(d, {"docs/ROADMAP.md": page % (head, "- guides: `docs/`\n- note\n")}, "page edited again")
        expect(d, "current", "the page's own edit, under a folder the status names")
        commit(d, {"docs/guide.md": "x\n"}, "a guide")
        expect(d, "stale", "another file in that folder")
        run(d, "rm", "-q", "--cached", "docs/ROADMAP.md")
        run(d, "commit", "-q", "-m", "untrack the page")
        expect(d, "stale", "an untracked page is judged from the recorded commit")
        try:
            must(d, "log", "no-such-revision..HEAD")
            ok(False, "a failed git command must raise, not read as no commits")
        except GitError:
            ok(True, "")
    files = ["src/a.py", "docs/x.md", "evals/run.py", "docs/R.md", "AGENTS.md"]
    for text, want in (("`src/a.py:12`", ["src/a.py"]), ("[x](x.md#top)", ["docs/x.md"]), ("`python3 evals/run.py --go`", ["evals/run.py"]),
                       ("`src/`", ["src/"]), ("`src`", []), ("`./src/a.py`", ["src/a.py"]), ("src/a.py unquoted", []),
                       ("`docs/R.md` `AGENTS.md`", []), ("`/src/a.py`", []), ("`nope.py`", [])):
        got = named_paths(text, "docs/R.md", files)
        ok(got == want, "named_paths(%r) = %s, want %s" % (text, got, want))
    for p, want in (("ROADMAP.md", True), ("docs/STATUS.md", True), ("docs/PROJECT-BRIEF.md", True), ("SESSION-HANDOFF.md", True),
                    ("PLAN.md", True), ("PNSTATUSDOT.md", False), ("docs/PLAN-15.md", False), ("a/b/TODO.md", False)):
        ok(bool(PAGE.match(p)) == want, "PAGE %r, want %s" % (p, want))
    for f in fails:
        print("FAIL:", f)
    print("self-test: %s (%d of %d)" % ("ok" if not fails else "FAILED", ran[0] - len(fails), ran[0]))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    try:
        r = check(Path(a.repo), a.limit)
    except GitError as e:
        r = {"status": "error", "code": "git_failed", "detail": str(e)}
    except FileNotFoundError as e:
        r = {"status": "error", "code": "not_found", "detail": "cannot run or read %s" % e.filename}
    if r["status"] == "error":
        if a.json:
            sys.stderr.write(json.dumps({"status": "error", "code": r["code"], "message": r["detail"]}) + "\n")
        else:
            sys.stderr.write("error: %s\nhint: needs git on PATH, and --repo <a git checkout>\n" % clean(r["detail"]))
        return 2
    print(json.dumps({**r, "next": NEXT[r["status"]]}, indent=1) if a.json else render(r))
    sys.stdout.flush()                   # here, so a closed pipe is caught below and not at shutdown
    return 0 if r["status"] in OK else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:              # `| head` closed the pipe: exit quietly
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(141)
    except KeyboardInterrupt:
        sys.exit(130)
