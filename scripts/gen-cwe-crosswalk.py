#!/usr/bin/env python3
"""CWE x language crosswalk: does every language skill resolve each CWE Top 25 weakness?

WHY (ROADMAP 103, phase 1). The concept matrix (`gen-concept-matrix.py`) says which audit
CONCEPTS each language skill probes, in the library's own words. A reader, an auditor or a
compliance crosswalk asks in MITRE's words: "is CWE-787 covered for Go?". On 2026-11-26, 93 of
the 96 distinct CWE ids the library cited lived in `sota-code-security`, and most language skills
cited none, so that question had no answer short of reading every file. This joins the two: each
concept carries its CWE ids (`CONCEPT_CWE` in gen-concept-matrix.py), and a CWE resolves in a
language through a concept that language probes, a triaged verdict on that cell, or a CWE-level
delegation to a domain skill.

THE HONEST LIMIT, stated before the output is read. A "rule" cell means: a concept this CWE maps to
has at least one Audit-checklist item in that language's skill. It does NOT mean every CWE mapped
to that concept has its own probe there: `memory safety` lights CWE-121 and CWE-787 alike. It is a
pointer to where to look, and that weakness is a MANUAL CHECK.

A "probe" cell (phase 2) means more: scripts/cwe/probe-map.json names at least one checklist probe
whose bad/ fixture holds THIS weakness and whose good/ fixture does not, so the probe tells them
apart. check-probe-fixtures.py runs those fixtures in CI. It proves detection of the fixture's
shape, not of every form of the weakness. What no script can check is that the fixture shows the
CWE it is mapped to: read both trees before adding an id. Not evidence: a good/ tree that still
has the weakness, a neighbouring CWE (a TOCTOU race is not CWE-22), or a site locator.

WHAT IT GATES (CI, `--check --assert-top25`):
  * the committed docs/cwe-crosswalk.md is what this script generates (a stale file fails);
  * every 2025 Top 25 CWE resolves in every language (rule, triaged n/a or delegated, or a
    CWE-level delegation) -- an `open` triage verdict or nothing at all is a GAP and fails;
  * every probe in probe-map.json still exists in that language's skill and has a non-empty bad/
    and good/ fixture (an edited probe changes its id, so its CWE claim must be made again), its
    checklist item names that CWE id, so a finding can cite it, and
    the number of proven Top 25 cells may not fall below PROBE_CELLS_FLOOR;
  * a ratchet towards CWE-1003: the number of its 130 ids that resolve in EVERY language may
    not fall below CWE1003_FLOOR. Raise the floor when the number rises;
  * every id in CONCEPT_CWE / CWE_DELEGATED exists in MITRE's view 1000 (a typo is not a CWE).

Data: scripts/cwe/*.tsv, generated from MITRE's CSVs (each file records its URL, CWE list
version and fetch date). Refresh by re-fetching them, never by editing. scripts/cwe/probe-map.json
is written by hand: {skill: {CWE id: [probe id, ...]}}, ids as `check-probe-fixtures.py` prints them.
`--self-test` plants each probe-map fault and requires the check to name it.
"""

import argparse
import difflib
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "scripts" / "cwe"
OUT = ROOT / "docs" / "cwe-crosswalk.md"

_spec = importlib.util.spec_from_file_location("gen_concept_matrix", ROOT / "scripts" / "gen-concept-matrix.py")
gcm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gcm)
E = gcm.E
_spec = importlib.util.spec_from_file_location("check_probe_fixtures", ROOT / "scripts" / "check-probe-fixtures.py")
cpf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cpf)

# CWEs no language concept owns, because the control is not a language idiom. Each names the
# rules file that owns it (checked to exist on 2026-12-17) and applies to every language.
CWE_DELEGATED = {
    "352": ("sota-code-security rules/05 §3", "CSRF is a web-framework control, not a language idiom"),
    "434": ("sota-code-security rules/21", "file upload handling is owned once, library-wide"),
}

# Measured 2026-12-17 when this gate was written: 71 of CWE-1003's 130 ids resolve in all ten
# languages. A ratchet: it may only rise.
CWE1003_FLOOR = 79

PROBE_MAP = DATA / "probe-map.json"
# A parent proven by its child: every CWE-78 (OS command) is a CWE-77 (command), MITRE view 1000
# ChildOf, read 2026-12-22. Listed here so the map does not repeat the same ids.
PROVEN_BY_CHILD = {"77": "78"}
# Measured 2026-12-22 (93 when phase 2 began, 126 after the Swift and Rust probes). A ratchet over Top 25 x languages: it may only rise.
PROBE_CELLS_FLOOR = 126


def load(name):
    rows = {}
    with open(DATA / name, encoding="utf-8") as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            cid, title = line.rstrip("\n").split("\t", 1)
            rows[cid] = title
    if not rows:
        sys.exit("FAIL: %s is empty: the CWE data did not load" % name)
    return rows


def resolve(cwe, lang, present, by_cwe):
    """(kind, detail) for one CWE in one language. kind: rule | n/a | delegated | GAP."""
    concepts = by_cwe.get(cwe, [])
    have = [c for c in concepts if lang in present.get(c, set())]
    if have:
        return "rule", have
    for c in concepts:
        verdict = gcm.TRIAGED.get((c, lang))
        if verdict and verdict[0] in ("n/a", "delegated"):
            return verdict[0], [c]
    if cwe in CWE_DELEGATED:
        return "delegated", [CWE_DELEGATED[cwe][0]]
    return "GAP", concepts


def has_files(path):
    return any(files for _, _, files in os.walk(path))


def checklist_items(text):
    """The Audit checklist's items: each `- ` line at column 0 with the indented lines under it."""
    i = text.find("\n## Audit checklist")
    items, cur = [], None
    for line in text[i:].split("\n") if i >= 0 else []:
        if line.startswith("- "):
            cur = [line]
            items.append(cur)
        elif line and not line[0].isspace():
            cur = None
        elif cur is not None:
            cur.append(line)
    return ["\n".join(c) for c in items]


def item_cwes(files):
    """{(skill, probe id): CWE ids its checklist item names}, over every item holding a probe."""
    out = {}
    for path in files:
        with open(path, encoding="utf-8") as f:
            items = checklist_items(f.read())
        for item in items:
            named = set(re.findall(r"CWE-(\d+)", item))
            for span in cpf.ccp.probes_in("\n## Audit checklist\n" + item):
                out.setdefault((path.split("/")[1], cpf.probe_id(path, span)), set()).update(named)
    return out


def check_probe_map(mapping, probes, skills, top25, fixture_ok, named):
    """Faults in probe-map.json. probes: {(skill, id)}; fixture_ok(skill, id, case) -> bool;
    named: {(skill, id): CWE ids in that probe's checklist item}."""
    errors = []
    for skill, cwes in mapping.items():
        if skill not in skills:
            errors.append("probe-map: %s is not a language skill" % skill)
            continue
        for cid, ids in cwes.items():
            where = "probe-map: %s CWE-%s" % (skill, cid)
            if cid not in top25:
                errors.append("%s: not in the 2025 Top 25, so no cell would show it" % where)
            if cid in PROVEN_BY_CHILD:
                errors.append("%s: proven through CWE-%s, list the probe there" % (where, PROVEN_BY_CHILD[cid]))
            if not ids:
                errors.append("%s: names no probe" % where)
            for pid in ids:
                if (skill, pid) not in probes:
                    errors.append("%s: no probe %s in this skill (edited or removed? read its new "
                                  "fixtures, then map the new id)" % (where, pid))
                    continue
                if cid not in named.get((skill, pid), ()):
                    errors.append("%s: the checklist item of probe %s does not name CWE-%s" % (where, pid, cid))
                for case in ("bad", "good"):
                    if not fixture_ok(skill, pid, case):
                        errors.append("%s: probe %s has no %s/ fixture" % (where, pid, case))
    return errors


def load_probe_map(top25):
    """({skill: {cwe: [ids]}}, faults), checked against the probes and fixtures in the tree."""
    os.chdir(ROOT)  # cpf's paths are relative to the repository
    with open(PROBE_MAP, encoding="utf-8") as f:
        mapping = json.load(f)
    files = cpf.git_files("skills/*/rules/*.md")
    runnable = cpf.runnable_probes(files)
    skills = {"sota-" + l if not l.startswith("sota-") else l for l in E.LANGS}
    probes = {(path.split("/")[1], pid) for pid, (path, _) in runnable.items()}

    def fixture_ok(skill, pid, case):
        stem, h = pid.split("#")
        return has_files(os.path.join(cpf.FIX, skill, stem, h, case))

    return mapping, check_probe_map(mapping, probes, skills, top25, fixture_ok, item_cwes(files))


def self_test():
    """Plant each probe-map fault; the check must name it, and stay silent on a sound map."""
    probes = {("sota-a", "05-x#1"), ("sota-b", "05-x#2")}
    cases = [
        ("sound map", {"sota-a": {"89": ["05-x#1"]}}, None, None),
        ("probe gone", {"sota-a": {"89": ["05-x#9"]}}, None, "no probe 05-x#9"),
        ("probe of another skill", {"sota-a": {"89": ["05-x#2"]}}, None, "no probe 05-x#2"),
        ("no bad fixture", {"sota-a": {"89": ["05-x#1"]}}, "bad", "has no bad/"),
        ("no good fixture", {"sota-a": {"89": ["05-x#1"]}}, "good", "has no good/"),
        ("CWE outside the Top 25", {"sota-a": {"367": ["05-x#1"]}}, None, "not in the 2025 Top 25"),
        ("parent listed itself", {"sota-a": {"77": ["05-x#1"]}}, None, "proven through CWE-78"),
        ("unknown skill", {"sota-z": {"89": ["05-x#1"]}}, None, "not a language skill"),
        ("empty list", {"sota-a": {"89": []}}, None, "names no probe"),
        ("item without the CWE id", {"sota-a": {"78": ["05-x#1"]}}, None, "does not name CWE-78"),
    ]
    bad = 0
    # the item parser: an indented continuation belongs to its item, the next item does not
    text = "\n## Audit checklist\n\n- [ ] one (CWE-1):\n      `grep a b`\n- [ ] two\n      CWE-2\n\nprose CWE-3\n"
    got = [re.findall(r"CWE-\d+", i) for i in checklist_items(text)]
    ok = got == [["CWE-1"], ["CWE-2"]]
    bad += not ok
    print("  [%s] checklist items%s" % ("ok" if ok else "FAIL", "" if ok else ": %r" % got))
    for name, mapping, missing, want in cases:
        got = check_probe_map(mapping, probes, {"sota-a", "sota-b"}, {"89", "78", "77"},
                              lambda s, p, case, m=missing: case != m,
                              {("sota-a", "05-x#1"): {"89", "367", "77"}})
        ok = not got if want is None else len(got) == 1 and want in got[0]
        bad += not ok
        print("  [%s] %s%s" % ("ok" if ok else "FAIL", name, "" if ok else ": %r" % got))
    print("self-test: %d of %d planted cases behaved" % (len(cases) + 1 - bad, len(cases) + 1))
    return 1 if bad else 0


def generate():
    top25, v1003, v1000 = load("top25-2025.tsv"), load("view-1003.tsv"), load("view-1000.tsv")
    errors = []
    names = {c for c, _, _ in gcm.CONCEPTS}
    by_cwe = {}
    for concept, ids in gcm.CONCEPT_CWE.items():
        if concept not in names:
            errors.append("CONCEPT_CWE names no concept: %r" % concept)
        for cid in ids:
            if cid not in v1000:
                errors.append("CONCEPT_CWE[%r]: CWE-%s is not in MITRE view 1000" % (concept, cid))
            by_cwe.setdefault(cid, []).append(concept)
    for cid in CWE_DELEGATED:
        if cid not in v1000:
            errors.append("CWE_DELEGATED: CWE-%s is not in MITRE view 1000" % cid)
    mapping, map_errors = load_probe_map(top25)
    errors += map_errors

    def proven(cid, lang):
        skill = lang if lang.startswith("sota-") else "sota-" + lang
        return mapping.get(skill, {}).get(PROVEN_BY_CHILD.get(cid, cid), [])

    present, _, _ = gcm.build(E.LANGS)
    langs = list(E.LANGS)
    labels = [E.label(l) for l in langs]

    out = []
    w = out.append
    w("# CWE × language crosswalk")
    w("")
    w("<!-- GENERATED by scripts/gen-cwe-crosswalk.py from scripts/cwe/*.tsv and the concept matrix. "
      "Do not edit: CI regenerates it and fails on any difference. -->")
    w("")
    w("Which of MITRE's weaknesses each language skill resolves, and how. Sources: the 2025 CWE Top 25 "
      "(view 1435), CWE-1003 (the 130 weaknesses NVD maps vulnerabilities to) and view 1000, from "
      "cwe.mitre.org, CWE List Version 5.1, fetched 2026-12-17.")
    w("")
    w("**What a cell means.** `probe`: a checklist probe in that language's skill has a known-bad fixture "
      "holding this weakness and a known-good one without it, and CI runs both, so the probe tells them "
      "apart (for the shape in the fixture, not for every form of the weakness). `rule`: a concept this CWE maps to has at least one Audit-checklist item "
      "in that language's skill (the concept matrix, `scripts/gen-concept-matrix.py`). It is a pointer to "
      "where to look, and this weakness is a **manual check** there: one concept can carry several "
      "CWEs. `n/a` and `delegated`: a triaged verdict on the concept, or a CWE that a domain skill owns "
      "for every language. `GAP`: nothing resolves it, and CI fails.")
    w("")
    w("## The 2025 CWE Top 25")
    w("")
    w("| CWE | Weakness | " + " | ".join(labels) + " | Resolved through |")
    w("|---|---|" + "---|" * len(langs) + "---|")
    gaps = []
    manual = {l: [] for l in langs}
    for cid, title in top25.items():
        cells, via = [], set()
        for l in langs:
            kind, detail = resolve(cid, l, present, by_cwe)
            if proven(cid, l):
                cells.append("**probe**")
            else:
                cells.append("**GAP**" if kind == "GAP" else kind)
                if kind == "rule":
                    manual[l].append(cid)
            via.update(detail)
            if kind == "GAP":
                gaps.append((cid, E.label(l)))
        w("| CWE-%s | %s | %s | %s |" % (cid, title, " | ".join(cells), "; ".join(sorted(via)) or "nothing"))
    n_proven = {l: sum(bool(proven(c, l)) for c in top25) for l in langs}
    w("")
    w("**%d of %d** Top 25 cells are proven by a probe (floor %d: CI fails below it)."
      % (sum(n_proven.values()), len(top25) * len(langs), PROBE_CELLS_FLOOR))
    w("")
    w("### Manual checks")
    w("")
    w("Weaknesses with a rule but no probe proven to tell them apart. When auditing, read for these; a "
      "clean probe run says nothing about them.")
    w("")
    w("| Language | Proven | Manual check |")
    w("|---|---|---|")
    for l, lab in zip(langs, labels):
        w("| %s | %d | %s |" % (lab, n_proven[l], ", ".join("CWE-%s" % c for c in manual[l]) or "none"))
    w("")
    w("### The proving probes")
    w("")
    w("Ids as `scripts/check-probe-fixtures.py` prints them: rules file, then a hash of the probe's text. "
      "The fixtures are in `scripts/probe-fixtures/<skill>/<rules file>/<hash>/`.%s"
      % "".join(" CWE-%s is proven through its child CWE-%s." % kv for kv in PROVEN_BY_CHILD.items()))
    w("")
    w("| Skill | CWE | Probes |")
    w("|---|---|---|")
    for skill, cwes in mapping.items():
        for cid, ids in cwes.items():
            w("| %s | CWE-%s | %s |" % (skill, cid, ", ".join("`%s`" % i for i in ids)))
    w("")
    w("## CWE-1003: the ratchet")
    w("")
    full, partial, none = [], [], []
    per_lang = {l: 0 for l in langs}
    for cid in v1003:
        kinds = [resolve(cid, l, present, by_cwe)[0] for l in langs]
        ok = [k != "GAP" for k in kinds]
        for l, good in zip(langs, ok):
            per_lang[l] += good
        (full if all(ok) else partial if any(ok) else none).append(cid)
    w("**%d of %d** CWE-1003 weaknesses resolve in every language (floor %d: CI fails below it); "
      "%d in some; %d in none." % (len(full), len(v1003), CWE1003_FLOOR, len(partial), len(none)))
    w("")
    w("| " + " | ".join(labels) + " |")
    w("|" + "---|" * len(langs))
    w("| " + " | ".join(str(per_lang[l]) for l in langs) + " |")
    w("")
    if partial:
        w("Resolved in some languages only: " + ", ".join("CWE-%s" % c for c in partial) + ".")
        w("")
    w("Not yet mapped to any concept (%d), listed so an absence is visible rather than silent:" % len(none))
    w("")
    for cid in none:
        w("- CWE-%s %s" % (cid, v1003[cid]))
    w("")
    w("## Concept → CWE ids")
    w("")
    w("| Concept | CWE ids |")
    w("|---|---|")
    for concept, _, _ in gcm.CONCEPTS:
        ids = gcm.CONCEPT_CWE.get(concept, [])
        w("| %s | %s |" % (concept, ", ".join("CWE-%s" % i for i in ids) if ids else "—"))
    w("")
    w("CWE-level delegations (every language):")
    w("")
    for cid, (target, why) in CWE_DELEGATED.items():
        w("- CWE-%s %s → %s: %s" % (cid, v1000.get(cid, "?"), target, why))
    return "\n".join(out) + "\n", errors, gaps, len(full), sum(n_proven.values())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if docs/cwe-crosswalk.md is not what this generates")
    ap.add_argument("--assert-top25", action="store_true",
                    help="exit 1 on any Top 25 GAP, or coverage below CWE1003_FLOOR or PROBE_CELLS_FLOOR")
    ap.add_argument("--self-test", action="store_true", help="plant each probe-map fault and require it named")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    text, errors, gaps, n_full, n_probe = generate()
    rc = 0
    for e in errors:
        print("FAIL: " + e)
        rc = 1
    if args.check:
        old = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if old != text:
            print("FAIL: docs/cwe-crosswalk.md is stale. Run: python3 scripts/gen-cwe-crosswalk.py")
            sys.stdout.writelines(list(difflib.unified_diff(old.splitlines(True), text.splitlines(True),
                                                            "committed", "generated", n=0))[:40])
            rc = 1
    else:
        OUT.write_text(text, encoding="utf-8")
    if args.assert_top25:
        for cid, lang in gaps:
            print("FAIL: CWE-%s resolves nowhere in %s (Top 25)" % (cid, lang))
            rc = 1
        if n_full < CWE1003_FLOOR:
            print("FAIL: %d CWE-1003 ids resolve in every language, below the floor of %d" % (n_full, CWE1003_FLOOR))
            rc = 1
        if n_probe < PROBE_CELLS_FLOOR:
            print("FAIL: %d Top 25 cells are proven by a probe, below the floor of %d" % (n_probe, PROBE_CELLS_FLOOR))
            rc = 1
    n_top = len(load("top25-2025.tsv"))
    print("cwe-crosswalk: Top 25 %d ids x %d languages, %d gap(s), %d cells probe-proven (floor %d); CWE-1003 %d of %d in every language (floor %d)"
          % (n_top, len(E.LANGS), len(gaps), n_probe, PROBE_CELLS_FLOOR, n_full, len(load("view-1003.tsv")), CWE1003_FLOOR))
    return rc


if __name__ == "__main__":
    sys.exit(main())
