#!/usr/bin/env python3
"""Labelled failure-type tags for docs/ADOPTION-LOG.md rows, kept in a sidecar file.

WHY. On 2026-12-12 the operator asked whether field reports keep finding the same types of issue.
Answering it meant reading 379 finding rows by hand, and the answer could not show a trend. Tags
make recurrence a count per month. They live beside the ledger, not in it: rewriting 2,400+ rows
in many table shapes would churn every invariant that parses the ledger (27, 31, 39).

KEY. A row is keyed by sha256(section heading + NUL + claim cell)[:12], so a tag survives every
line shift. Editing a row's claim cell or its section heading changes the key: --check then
reports a stale tag and an untagged row, which is the signal to re-tag it.

SCOPE. Every row is parsed and counted, but the denominator --check enforces is the field-report
FINDING rows: a row under a "field report" heading whose claim opens with a finding id (`F1`,
`(F2)`, `(EDR-B F1)`), minus proposal, appendix and "considered" rows. Other rows may be tagged;
they are not required to be.

  python3 scripts/ledger-tags.py                  # coverage, then counts per tag per month
  python3 scripts/ledger-tags.py --untagged       # required rows with no tag: key, line, claim
  python3 scripts/ledger-tags.py --check          # exit 1 on untagged required, stale or unknown
  python3 scripts/ledger-tags.py --self-test
  --json: the report as one JSON document; with --untagged, one JSON object per line.

EXIT: 0 clean (or a report printed), 1 --check found violations or an input file could not be read,
2 usage error (argparse).
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "docs" / "ADOPTION-LOG.md"
TAGS = ROOT / "docs" / "adoption-log-tags.tsv"

# The taxonomy, from the 2026-12-12 cross-intake read. A row may carry several, primary first.
TAXONOMY = {
    "silent-zero": "a check returned a false absence, zero, empty or pass (the agent's own command, a tool's default, a probe)",
    "routing-miss": "the owning skill or rules file never loaded for the work, or a routing reminder had no effect",
    "in-context-broken": "a rule was in context and broken anyway (report category 2)",
    "unverified-claim": "a number, status, cause or summary went into an answer or a durable artifact without a check",
    "hook-false-trigger": "a library hook fired on text that was not the thing it guards",
    "hook-blind-spot": "a library hook did not see a shape, a write path or a platform it should cover",
    "status-lost": "an exit status was lost or a gate did not gate (pipe, newline, process substitution, chain)",
    "shared-state": "an action hit state beyond the session (another session, a VM, a remote, a transcript, memory)",
    "instrument-defect": "a library script, command or gate that measures or checks mis-measured or missed",
    "library-wrong": "library text was wrong or contradicted another rule (report category 1 or 5)",
    "coverage-gap": "real surface with no rule in the library",
    "worked": "a control or rule caught something (report category 6)",
    "other": "none of the above",
}

HEADER_FIRST = {"claim / proposal", "claim", "idea", "item", "source", "finding", "claim / proposal / finding"}
HEADER_VERDICT = {"verdict", "outcome", "decision"}
FINDING = re.compile(r"^\(?(?:[A-Za-z. -]{0,25}\s)?F\d+[a-z]?(?:[,)–\- ]|:)", re.I)
NOT_FINDING = re.compile(r"proposal|considered|not proposed|appendix|walk|stamp|header|\bE2\b|\bE3\b", re.I)
FIELD_HEADING = re.compile(r"field report|field-report|field brief", re.I)
DATE = re.compile(r"^(\d{4}-\d{2})-\d{2}")


_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _safe(text: str) -> str:
    """Escape C0 (but tab), DEL, C1 and ESC before ledger text reaches a terminal (CWE-150)."""
    return _CTRL.sub(lambda m: "\\x%02x" % ord(m.group(0)), text)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def parse(text: str) -> list[dict]:
    """Every table row under a `## ` heading: key, line, section, month, claim, required."""
    rows: list[dict] = []
    section, month, seen = "(preamble)", "", collections.Counter()
    for i, line in enumerate(text.split("\n"), 1):
        if line.startswith("## "):
            section = line[3:].strip()
            m = DATE.match(section)
            month = m.group(1) if m else ""
            continue
        if not line.startswith("| ") or re.match(r"^\|\s*:?-{3}", line):
            continue
        c = _cells(line)
        if len(c) < 2 or c[0].lower() in HEADER_FIRST or c[1].lower() in HEADER_VERDICT:
            continue
        base = hashlib.sha256((section + "\0" + c[0]).encode("utf-8")).hexdigest()[:12]
        seen[base] += 1
        key = base if seen[base] == 1 else f"{base}-{seen[base]}"
        required = bool(FIELD_HEADING.search(section) and FINDING.match(c[0]) and not NOT_FINDING.search(c[0][:60]))
        rows.append({"key": key, "line": i, "section": section, "month": month, "claim": c[0], "required": required})
    return rows


def load_tags(text: str) -> tuple[dict[str, list[str]], list[str]]:
    """key -> tags; plus the problems found reading the file (unknown tag, duplicate key, bad line)."""
    tags: dict[str, list[str]] = {}
    problems: list[str] = []
    for n, line in enumerate(text.split("\n"), 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            problems.append(f"tags line {n}: want key<TAB>tags<TAB>excerpt, got {line[:60]!r}")
            continue
        key, names = parts[0].strip(), [t.strip() for t in parts[1].split(",") if t.strip()]
        bad = [t for t in names if t not in TAXONOMY]
        if bad or not names:
            problems.append(f"tags line {n}: unknown or empty tag(s) {bad or names} for {key}")
        if key in tags:
            problems.append(f"tags line {n}: duplicate key {key}")
        tags[key] = names
    return tags, problems


def analyse(rows: list[dict], tags: dict[str, list[str]]) -> dict:
    keys = {r["key"] for r in rows}
    req = [r for r in rows if r["required"]]
    return {
        "rows": len(rows), "required": len(req),
        "tagged_required": sum(1 for r in req if r["key"] in tags),
        "tagged_other": sum(1 for r in rows if not r["required"] and r["key"] in tags),
        "untagged": [r for r in req if r["key"] not in tags],
        "stale": sorted(k for k in tags if k not in keys),
    }


def by_month(rows: list[dict], tags: dict[str, list[str]], primary_only: bool = False) -> dict[str, collections.Counter]:
    out: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for r in rows:
        names = tags.get(r["key"], [])
        for t in names[:1] if primary_only else names:
            out[r["month"] or "(undated)"][t] += 1
    return out


def report(rows: list[dict], tags: dict[str, list[str]], problems: list[str], primary_only: bool) -> str:
    a = analyse(rows, tags)
    L = [f"ledger rows: {a['rows']}; required (field-report finding rows): {a['required']}, "
         f"tagged {a['tagged_required']}; other rows tagged: {a['tagged_other']}; "
         f"stale tags: {len(a['stale'])}; tag-file problems: {len(problems)}", ""]
    bm = by_month(rows, tags, primary_only)
    months = sorted(bm)
    total = collections.Counter()
    for m in months:
        total.update(bm[m])
    L.append(("primary tag only" if primary_only else "all tags (a row counts once per tag)") +
             f"; rows tagged: {a['tagged_required'] + a['tagged_other']}")
    L.append("| tag | " + " | ".join(months) + " | total |")
    L.append("|---|" + "---|" * (len(months) + 1))
    for t in sorted(TAXONOMY, key=lambda t: -total[t]):
        if total[t]:
            L.append(f"| {t} | " + " | ".join(str(bm[m][t]) for m in months) + f" | {total[t]} |")
    L.append("")
    L.append("Counts are of ledger rows, and one report can give several rows to one finding: read a "
             "month's change as a lead, not a rate.")
    return "\n".join(L) + "\n"


def check(rows: list[dict], tags: dict[str, list[str]], problems: list[str]) -> list[str]:
    a = analyse(rows, tags)
    out = list(problems)
    out += [f"untagged finding row: line {r['line']} {r['key']} {_safe(r['claim'][:90])}" for r in a["untagged"]]
    out += [f"stale tag (no ledger row has this key; was its claim or heading edited?): {k}" for k in a["stale"]]
    if a["required"] == 0:
        out.append("0 required rows parsed: the ledger format changed or the path is wrong; refusing to pass")
    return out


def self_test() -> int:
    fails: list[str] = []

    def ok(cond: bool, msg: str) -> None:
        if not cond:
            fails.append(msg)

    ledger = ("# Log\n\n## 2026-10-01 — field report: two things\n\n| Claim / proposal | Verdict | Landed in |\n"
              "|---|---|---|\n| F1: a zero from a glob | **verified** | x |\n| F1 proposal: quote it | **adopted** | y |\n"
              "| (EDR-B F2) a hook fired on prose | **verified** | — |\n| Considered and not proposed: z | **agree** | — |\n\n"
              "## 2026-11-02 — external proposal\n\n| Idea | Verdict | Landed in |\n|---|---|---|\n"
              "| F1 not a field row | **rejected** | — |\n\n## 2026-11-05 — field report: one more\n\n"
              "| Claim / proposal | Verdict | Landed in |\n|---|---|---|\n| F1: a number from recall | **verified** | — |\n")
    rows = parse(ledger)
    req = [r for r in rows if r["required"]]
    ok(len(rows) == 6, f"every non-header row parsed: {len(rows)}")
    ok([r["claim"][:5] for r in req] == ["F1: a", "(EDR-", "F1: a"], f"finding rows only, field sections only: {[r['claim'] for r in req]}")
    ok(len({r["key"] for r in rows}) == len(rows), "keys are unique")
    # the key survives a line shift: insert a paragraph above everything
    shifted = parse(ledger.replace("# Log\n", "# Log\n\nA new paragraph.\nAnother.\n"))
    ok([r["key"] for r in shifted] == [r["key"] for r in rows] and shifted[0]["line"] == rows[0]["line"] + 3,
       "keys are stable under a line shift")
    # editing a claim cell changes its key (the signal to re-tag)
    edited = parse(ledger.replace("F1: a zero from a glob", "F1: a zero from a glob, corrected"))
    ok(edited[0]["key"] != rows[0]["key"], "an edited claim gets a new key")
    k1, k2, k3 = (r["key"] for r in req)
    good = f"# c\n{k1}\tsilent-zero,in-context-broken\tF1\n{k2}\thook-false-trigger\t(EDR-B F2)\n{k3}\tunverified-claim\tF1\n"
    tags, probs = load_tags(good)
    ok(not probs and not check(rows, tags, probs), f"a fully tagged ledger passes: {check(rows, tags, probs)}")
    bm = by_month(rows, tags)
    ok(bm["2026-10"]["silent-zero"] == 1 and bm["2026-10"]["in-context-broken"] == 1 and bm["2026-11"]["unverified-claim"] == 1,
       f"counts per month: {dict(bm)}")
    ok(by_month(rows, tags, True)["2026-10"]["in-context-broken"] == 0, "primary-only counts the first tag")
    # known-bad: an untagged finding row, a stale key, an unknown tag, a duplicate key, an empty ledger
    t2, p2 = load_tags(f"{k1}\tsilent-zero\tF1\n{k2}\thook-false-trigger\t.\n")
    ok(any("untagged finding row" in m for m in check(rows, t2, p2)), "an untagged finding row fails")
    t3, p3 = load_tags(good + "deadbeef0000\tother\tgone\n")
    ok(any("stale tag" in m and "deadbeef0000" in m for m in check(rows, t3, p3)), "a stale key fails")
    t4, p4 = load_tags(good.replace("unverified-claim", "unverified-clam"))
    ok(any("unknown" in m for m in check(rows, t4, p4)), "an unknown tag name fails")
    t5, p5 = load_tags(good + f"{k1}\tother\tdup\n")
    ok(any("duplicate key" in m for m in check(rows, t5, p5)), "a duplicate key fails")
    ok(any("0 required rows" in m for m in check(parse("# empty\n"), {}, [])), "an empty scope fails closed")
    ok(_safe("a\x1b[2Jb\x85c\td") == "a\\x1b[2Jb\\x85c\td", f"control characters escaped: {_safe(chr(27))!r}")
    ok(main(["--ledger", "/nonexistent/ledger.md", "--check", "--quiet"]) == 1, "an unreadable ledger exits 1, no traceback")
    # the real files parse, and a run over them through main() works end to end
    if LEDGER.is_file() and TAGS.is_file():
        real = parse(LEDGER.read_text(encoding="utf-8"))
        ok(sum(r["required"] for r in real) > 300, f"the real ledger has its finding rows: {sum(r['required'] for r in real)}")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.tsv"
            p.write_text(good, encoding="utf-8")
            ok(main(["--ledger", str(LEDGER), "--tags", str(p), "--check", "--quiet"]) == 1,
               "--check over the real ledger with a near-empty tag file exits 1")
    print(("FAIL self-test: %d\n  " % len(fails) + "\n  ".join(fails)) if fails else
          "ok self-test: ledger-tags (parse, stable keys, scope, counts, five known-bad cases)")
    return 1 if fails else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ledger", type=Path, default=LEDGER)
    ap.add_argument("--tags", type=Path, default=TAGS)
    ap.add_argument("--check", action="store_true", help="exit 1 on an untagged finding row, stale key or bad tag")
    ap.add_argument("--untagged", action="store_true", help="list required rows with no tag")
    ap.add_argument("--primary", action="store_true", help="count only each row's first tag")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    try:
        rows = parse(a.ledger.read_text(encoding="utf-8"))
        tags, problems = load_tags(a.tags.read_text(encoding="utf-8")) if a.tags.is_file() else ({}, [f"no tag file at {a.tags}"])
    except OSError as e:
        print(f"error: cannot read {e.filename}: {e.strerror}\nhint: pass --ledger/--tags, or run from a checkout", file=sys.stderr)
        return 1
    if a.untagged:
        for r in analyse(rows, tags)["untagged"]:
            print(json.dumps({k: r[k] for k in ("key", "line", "month", "claim")}) if a.json else
                  f"{r['key']}\t{r['line']}\t{_safe(r['claim'][:150])}")
        return 0
    if a.check:
        msgs = check(rows, tags, problems)
        if not a.quiet:
            print("\n".join(msgs) if msgs else f"ok: every field-report finding row is tagged "
                  f"({analyse(rows, tags)['required']} rows), no stale key, no unknown tag")
        return 1 if msgs else 0
    if a.json:
        an = analyse(rows, tags)
        print(json.dumps({"rows": an["rows"], "required": an["required"], "tagged_required": an["tagged_required"],
                          "tagged_other": an["tagged_other"], "stale": an["stale"], "problems": problems,
                          "primary_only": a.primary, "by_month": {m: dict(c) for m, c in sorted(by_month(rows, tags, a.primary).items())}},
                         indent=2))
        return 0
    sys.stdout.write(report(rows, tags, problems, a.primary))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:            # `ledger-tags.py --untagged | head`: no traceback after head exits
        sys.stderr.close()
        sys.exit(141)
