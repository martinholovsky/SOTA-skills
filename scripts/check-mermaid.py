#!/usr/bin/env python3
"""Does every Mermaid diagram in these Markdown files parse? Read only.

A diagram that does not parse shows as an error box, or as raw source, on every viewer that renders
Mermaid, and nothing else in a docs-only change notices: the file is valid Markdown, links resolve,
and the text reads fine in a diff. Measured 2026-12-17: a threat model's diagram carried an
unquoted `(` inside an edge label (`-->|HTTP(S) only|`) from the commit that wrote it, and was found
only when a person opened it in an editor that renders Mermaid.

What it does: finds every fenced block whose info string is `mermaid` (``` or ~~~ fences, indented
up to three spaces), renders all of them in one `mmdc` (mermaid-cli) call, and only if that fails
renders each block alone, to name the block that broke. A block that parses is not a block that
reads well: rendering it and looking at it stays a review step (sota-docs-workflow).

What a pass means: the pinned renderer's Mermaid version accepts every block. GitHub, editors and
other viewers bundle their own Mermaid versions, so a pass there is likely, not proven; plain
flowchart syntax with every label quoted ("...") keeps the gap small.

Exit: 0 every block parses (or the files hold none; the denominator is printed either way),
      1 at least one block does not parse (file:line of its opening fence, then the parser's error),
      2 usage error, an unreadable file, no files in scope, or the renderer missing or failing to
        start: a gate that cannot render must not pass.

Usage:
  python3 scripts/check-mermaid.py FILE...      # what a pre-commit hook passes
  python3 scripts/check-mermaid.py --all        # every tracked *.md / *.markdown file (git ls-files)
  python3 scripts/check-mermaid.py --self-test  # extraction and exit codes with a stub renderer,
                                                # then a real known-good / known-bad render if mmdc
                                                # is on PATH (prints SKIP when it is not)
Options:
  --mmdc CMD   the renderer command (default: `mmdc`), split like a shell would; for `npx -p
               @mermaid-js/mermaid-cli mmdc` or a pinned local install.
  MMDC_PUPPETEER_CONFIG=FILE  passed to mmdc as -p; Linux CI running as root usually needs a file
               containing {"args": ["--no-sandbox"]}.

Other projects copy this file into their own scripts/ (it is stdlib-only) and run it as a
pre-commit hook over staged Markdown; the copy's header should name the library commit it came from.
Requires mermaid-cli (`npm install -g --allow-scripts=puppeteer @mermaid-js/mermaid-cli`; npm 11
skips the browser download without that flag).
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import tempfile

FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})\s*([^\s`]*)")
# One mmdc call (a headless browser start plus every block) measured about 2 s warm on
# 2026-12-17 (3 blocks); 120 s leaves room for a cold start on a slow CI machine.
TIMEOUT = 120
# What Mermaid itself says about a diagram it rejects. Any other failure is the renderer's own
# (no browser, a sandbox refusal) and must not be reported as a broken diagram.
PARSE_ERROR = re.compile(r"Parse error|Lexical error|Syntax error|UnknownDiagramError|"
                         r"No diagram type detected", re.I)
CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def safe(text: str) -> str:
    """Escape control and bidi characters: block text and paths are repository content (CWE-150)."""
    return CTRL.sub(lambda m: "\\u%04x" % ord(m.group()), text)


def blocks(text: str) -> list[tuple[int, str]]:
    """(line of the opening fence, block body) for every fenced block tagged mermaid."""
    out, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        m = FENCE.match(lines[i])
        if not m:
            i += 1
            continue
        fence, tag, start = m.group(2), m.group(3).lower(), i
        body, i = [], i + 1
        while i < len(lines):
            c = re.match(r"^ {0,3}(`{3,}|~{3,})\s*$", lines[i])
            if c and c.group(1)[0] == fence[0] and len(c.group(1)) >= len(fence):
                break
            body.append(lines[i])
            i += 1
        i += 1  # past the closing fence (or the end of the file: an unclosed fence runs to EOF)
        if tag == "mermaid":
            out.append((start + 1, "\n".join(body) + "\n"))
    return out


def error_lines(stderr: str) -> str:
    keep = [ln.strip() for ln in stderr.splitlines()
            if re.search(r"error|expecting|^-*\^", ln, re.I) and "    at " not in ln]
    return safe(" | ".join(keep[:3]) or (stderr.strip().splitlines() or ["(no output)"])[0])


def render(cmd: list[str], sources: list[str], workdir: str, tag: str) -> tuple[int, str]:
    """Render the given diagram sources in one call; (exit status, stderr)."""
    md = os.path.join(workdir, f"{tag}.md")
    with open(md, "w", encoding="utf-8") as f:
        for s in sources:
            f.write("```mermaid\n" + s + "```\n\n")
    argv = cmd + ["-q", "-i", md, "-o", os.path.join(workdir, f"{tag}.out.md"), "-e", "svg"]
    pcfg = os.environ.get("MMDC_PUPPETEER_CONFIG")
    if pcfg:
        argv += ["-p", pcfg]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=TIMEOUT)
    except FileNotFoundError:
        return 127, f"renderer not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"renderer timed out after {TIMEOUT}s"
    return r.returncode, r.stderr


def check(files: list[str], cmd: list[str]) -> int:
    found: list[tuple[str, int, str]] = []
    for path in files:
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError) as e:
            print(f"check-mermaid: cannot read {safe(path)}: {e}", file=sys.stderr)
            return 2
        found += [(path, line, body) for line, body in blocks(text)]
    nfiles = len({p for p, _, _ in found})
    scope = f"{len(found)} Mermaid block(s) in {nfiles} of {len(files)} file(s) read"
    if not found:
        print(f"check-mermaid: {scope}: nothing to render")
        return 0
    with tempfile.TemporaryDirectory(prefix="check-mermaid-") as work:
        rc, err = render(cmd, [b for _, _, b in found], work, "all")
        if rc == 0:
            print(f"check-mermaid: {scope}: all parse ({' '.join(cmd)})")
            return 0
        bad, broken_tool = [], None
        for n, (path, line, body) in enumerate(found):
            brc, berr = render(cmd, [body], work, f"b{n}")
            if brc in (124, 127):
                broken_tool = berr
                break
            if brc != 0:
                if not PARSE_ERROR.search(berr):
                    broken_tool = error_lines(berr)
                    break
                bad.append((path, line, error_lines(berr)))
        if broken_tool or not bad:
            # The batch failed but no single block does: the renderer itself is broken
            # (no browser, a sandbox refusal). That is not a pass.
            print(f"check-mermaid: {scope}: the renderer failed: "
                  f"{safe(broken_tool) if broken_tool else error_lines(err)}", file=sys.stderr)
            return 2
        for path, line, msg in bad:
            print(f"{safe(path)}:{line}: Mermaid block does not parse: {msg}")
        print(f"check-mermaid: {scope}: {len(bad)} do not parse. Quote labels that contain "
              f"( ) [ ] {{ }} | or a colon: -->|\"HTTP(S) only\"|", file=sys.stderr)
        return 1


def tracked_markdown() -> list[str]:
    r = subprocess.run(["git", "-c", "core.fsmonitor=false", "ls-files", "-z", "--",
                        "*.md", "*.markdown"], capture_output=True)
    if r.returncode != 0:
        print("check-mermaid: --all needs a git work tree", file=sys.stderr)
        return []
    return [p for p in r.stdout.decode("utf-8", "surrogateescape").split("\0") if p]


GOOD = 'flowchart LR\n    A["alert"] -->|"HTTP(S) only"| B["proxy"]\n'
BAD = "flowchart LR\n    A[alert] -->|HTTP(S) only| B[proxy]\n"


def self_test() -> int:
    failures, ran = [], 0

    def expect(name: str, got, want) -> None:
        nonlocal ran
        ran += 1
        if got != want:
            failures.append(f"{name}: got {got!r}, want {want!r}")

    doc = ("# t\n\n```mermaid\nflowchart LR\n  A --> B\n```\n\n```python\nx = 1\n```\n\n"
           "  ~~~ Mermaid\nflowchart LR\n  BROKEN\n  ~~~\n\n````\n```mermaid\nnot a block\n```\n````\n")
    got = blocks(doc)
    expect("extraction: block count", len(got), 2)
    expect("extraction: lines", [ln for ln, _ in got], [3, 12])
    expect("extraction: nested fence is not a block", any("not a block" in b for _, b in got), False)

    with tempfile.TemporaryDirectory(prefix="check-mermaid-st-") as d:
        stub = os.path.join(d, "stub.py")
        with open(stub, "w", encoding="utf-8") as f:
            f.write("import sys\nsrc=open(sys.argv[sys.argv.index('-i')+1]).read()\n"
                    "if 'BROKEN' in src:\n    sys.stderr.write('Error: Parse error on line 2:\\n')\n"
                    "    sys.exit(1)\n")
        dead = os.path.join(d, "dead.py")
        with open(dead, "w", encoding="utf-8") as f:
            f.write("import sys\nsys.stderr.write('Error: Failed to launch the browser\\n')\nsys.exit(1)\n")
        good, bad, none = (os.path.join(d, n) for n in ("good.md", "bad.md", "none.md"))
        with open(good, "w", encoding="utf-8") as f:
            f.write("```mermaid\nflowchart LR\n  A --> B\n```\n")
        with open(bad, "w", encoding="utf-8") as f:
            f.write(doc)
        with open(none, "w", encoding="utf-8") as f:
            f.write("# no diagrams\n")
        stubcmd = [sys.executable, stub]
        expect("stub: good file passes", check([good], stubcmd), 0)
        expect("stub: broken block fails", check([good, bad], stubcmd), 1)
        expect("stub: no blocks is not a failure", check([none], stubcmd), 0)
        expect("missing renderer fails closed", check([good], [os.path.join(d, "no-such-mmdc")]), 2)
        expect("renderer that cannot start fails closed", check([good], [sys.executable, dead]), 2)
        expect("unreadable file fails closed", check([os.path.join(d, "absent.md")], stubcmd), 2)

        real = subprocess.run(["sh", "-c", "command -v mmdc"], capture_output=True, text=True).stdout.strip()
        if real:
            rg, rb = os.path.join(d, "rgood.md"), os.path.join(d, "rbad.md")
            with open(rg, "w", encoding="utf-8") as f:
                f.write("```mermaid\n" + GOOD + "```\n")
            with open(rb, "w", encoding="utf-8") as f:
                f.write("```mermaid\n" + BAD + "```\n")
            expect("mmdc: quoted label parses", check([rg], ["mmdc"]), 0)
            expect("mmdc: unquoted HTTP(S) label fails", check([rb], ["mmdc"]), 1)
        else:
            print("check-mermaid self-test: SKIP the real render: mmdc is not on PATH")

    for f in failures:
        print(f"  FAILED {f}", file=sys.stderr)
    print(f"check-mermaid self-test: {ran - len(failures)}/{ran} passed")
    return 1 if failures else 0


def main(argv: list[str]) -> int:
    cmd, files, use_all = ["mmdc"], [], False
    it = iter(argv)
    for a in it:
        if a == "--self-test":
            return self_test()
        if a == "--all":
            use_all = True
        elif a == "--mmdc":
            cmd = shlex.split(next(it, ""))
            if not cmd:
                print("check-mermaid: --mmdc needs a command", file=sys.stderr)
                return 2
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        elif a.startswith("-"):
            print(f"check-mermaid: unknown option {safe(a)}", file=sys.stderr)
            return 2
        else:
            files.append(a)
    if use_all:
        files += tracked_markdown()
    if not files:
        print("check-mermaid: no files in scope (pass FILE... or --all)", file=sys.stderr)
        return 2
    return check(files, cmd)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
