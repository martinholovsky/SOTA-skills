#!/usr/bin/env python3
"""ci-minutes.py — what GitHub Actions runs consumed, per repository and runner OS.

  ci-minutes.py --repo OWNER/REPO [--since YYYY-MM-DD]   one repository
  ci-minutes.py --owner OWNER [--since YYYY-MM-DD]       every repository OWNER has
  ci-minutes.py --run OWNER/REPO RUN_ID                  one run
  ci-minutes.py --self-test
  add --json for one JSON document on stdout instead of the table

Exit: 0 a complete report; 1 a repository or run could not be read (the report still prints
what was read, and names what was not); 2 a usage error.

Minutes are each job's completed_at - started_at, rounded UP to a whole minute per job, as
GitHub bills them; grouped by the runner label (linux / macos / windows / self-hosted / larger).
It needs only `gh` logged in with repo access; no billing scope.

WHY. On 2026-12-09 an account's included minutes were reported gone nine days into the month
(the operator's report: the quota itself needs the token's `user` scope, which was not checked),
and nothing said which repository spent them. Two obvious instruments lie: `actions/runs/<id>/timing` returned
`billable.*.total_ms` = 0 for every one of 155 private-repository runs (run_duration_ms was
not 0), and GitHub's usage pages show minutes WITHOUT the macOS/Windows multiplier. The answer
came from job durations: one private repository's macOS jobs. sota-devsecops rules/16 §16.7.

Cost is an ESTIMATE at list price (RATES below, read from GitHub's pricing page 2026-12-09 —
verify before quoting): it ignores the plan's included usage and any discount. Public
repositories print minutes and cost 0, since standard hosted runners are free there; a larger
runner is flagged, because it is billed even on a public repository.
"""
import argparse
import datetime as dt
import json
import math
import re
import subprocess
import sys
from collections import defaultdict

RATES = {"linux": 0.006, "windows": 0.010, "macos": 0.062}  # USD/min, standard runners, 2026-12-09
# A standard runner's label: ubuntu-latest, ubuntu-24.04(-arm), macos-15(-intel), windows-2025.
# Anything else on a hosted runner (ubuntu-latest-8-cores, a custom label) is a larger runner,
# billed even on a public repository, so it must not fall into the free linux/macos/windows rows.
STANDARD = re.compile(r"^(ubuntu|macos|windows)-(latest|[0-9]+(\.[0-9]+)?)(-(arm|arm64|intel|large|xlarge))?$")
OS_OF = {"ubuntu": "linux", "macos": "macos", "windows": "windows"}
CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def clean(text):
    """Escape control, C1 and bidi characters from API text before it reaches a terminal (CWE-150)."""
    return CTRL.sub(lambda m: "\\x%02x" % ord(m.group()) if ord(m.group()) < 256 else "\\u%04x" % ord(m.group()), str(text))


def kind(labels):
    """Runner class from a job's labels: linux / macos / windows / self-hosted / larger / unknown."""
    ls = [str(x).lower() for x in labels or []]
    if "self-hosted" in ls:
        return "self-hosted"
    for x in ls:
        m = STANDARD.match(x)
        if m and not (m.group(4) or "").endswith("large"):
            return OS_OF[m.group(1)]
    return "larger" if ls else "unknown"


def minutes(job):
    s, e = job.get("started_at"), job.get("completed_at")
    if not s or not e:
        return None
    p = lambda t: dt.datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ")
    secs = (p(e) - p(s)).total_seconds()
    return max(0, math.ceil(secs / 60.0))


def gh(path):
    """All pages of a list endpoint; returns the concatenated JSON objects."""
    r = subprocess.run(["gh", "api", "--paginate", path], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("gh api %s: %s" % (path, r.stderr.strip()[:200]))
    out, dec, txt, i = [], json.JSONDecoder(), r.stdout.strip(), 0
    while i < len(txt):
        obj, j = dec.raw_decode(txt, i)
        out.append(obj)
        i = j
        while i < len(txt) and txt[i].isspace():
            i += 1
    return out


def tally(jobs, public, acc):
    for job in jobs:
        m = minutes(job)
        if m is None:
            continue
        k = kind(job.get("labels"))
        acc[k]["jobs"] += 1
        acc[k]["min"] += m
        if not (public and k in RATES):
            acc[k]["usd"] += m * RATES.get(k, 0.0)


def report_json(rows, meta):
    out = {"meta": meta, "rates_usd_per_minute": RATES, "rows": []}
    for repo, public, acc in rows:
        for k in sorted(acc):
            a = acc[k]
            out["rows"].append({"repository": repo, "public": public, "runner": k, "jobs": a["jobs"],
                                "minutes": a["min"], "list_usd": None if (public and k in RATES) or k not in RATES
                                else round(a["usd"], 2), "free": bool(public and k in RATES)})
    print(json.dumps(out, indent=2))


def report(rows, denom):
    print("%-40s %-11s %6s %8s %9s" % ("repository", "runner", "jobs", "minutes", "list USD"))
    tot_usd, mac = 0.0, 0
    for repo, public, acc in rows:
        for k in sorted(acc):
            a = acc[k]
            usd = "free" if public and k in RATES else ("%.2f" % a["usd"] if k in RATES else "?")
            print("%-40s %-11s %6d %8d %9s" % (clean(repo) + (" (public)" if public else ""), clean(k), a["jobs"], a["min"], usd))
            tot_usd += a["usd"]
            if k == "macos" and not public:
                mac += a["min"]
    print("\n%s" % denom)
    print("private-repository estimate at list price: $%.2f; private macOS minutes %d (about %d Linux-equivalent)"
          % (tot_usd, mac, round(mac * RATES["macos"] / RATES["linux"])))
    if any(k in ("larger", "unknown") for _, _, acc in rows for k in acc):
        print("NOTE: 'larger'/'unknown' runners are billed even on public repositories; price them from GitHub's page.")
    print("Minutes are per job, rounded up. Not your bill: included usage and discounts are not applied.")


def run(args):
    since = args.since or dt.date.today().replace(day=1).isoformat()
    tty = sys.stderr.isatty()
    if args.run:
        repo, rid = args.run
        repos = [(repo, None)]
    elif args.repo:
        repos = [(args.repo, None)]
    else:
        repos = [(r["full_name"], r["private"]) for page in gh("users/%s/repos?per_page=100&type=owner" % args.owner)
                 for r in page]
    rows, n_runs, n_jobs, read, unread = [], 0, 0, 0, []
    for n, (repo, private) in enumerate(repos, 1):
        if tty:
            print("[%d/%d] %s" % (n, len(repos), clean(repo)), file=sys.stderr)
        try:
            if private is None:
                private = gh("repos/%s" % repo)[0].get("private", True)
            acc = defaultdict(lambda: {"jobs": 0, "min": 0, "usd": 0.0})
            ids = [rid] if args.run else [w["id"] for page in gh("repos/%s/actions/runs?per_page=100&created=>=%s" % (repo, since))
                                          for w in page.get("workflow_runs", [])]
            for i in ids:
                jobs = [j for page in gh("repos/%s/actions/runs/%s/jobs?per_page=100&filter=all" % (repo, i)) for j in page.get("jobs", [])]
                n_runs += 1
                n_jobs += len(jobs)
                tally(jobs, not private, acc)
        except RuntimeError as e:
            unread.append(repo)
            print("error: %s" % clean(e), file=sys.stderr)
            continue
        read += 1
        if acc:
            rows.append((repo, not private, acc))
    meta = {"repositories_read": read, "repositories_unreadable": unread, "runs": n_runs, "jobs": n_jobs,
            "since": None if args.run else since}
    if args.json:
        report_json(rows, meta)
    else:
        report(rows, "read: %d repositories, %d runs, %d jobs, since %s%s" % (
            read, n_runs, n_jobs, since if not args.run else "(one run)",
            "; UNREADABLE: %s" % ", ".join(clean(u) for u in unread) if unread else ""))
    return 1 if unread or read == 0 else 0


def self_test():
    fails = 0

    def ok(name, got, want):
        nonlocal fails
        good = got == want
        fails += 0 if good else 1
        print("  %-48s %s" % (name, "ok" if good else "FAIL: got %r want %r" % (got, want)))

    ok("kind ubuntu-latest", kind(["ubuntu-latest"]), "linux")
    ok("kind macos-15", kind(["macos-15"]), "macos")
    ok("kind windows-2025", kind(["windows-2025"]), "windows")
    ok("kind self-hosted", kind(["self-hosted", "linux"]), "self-hosted")
    ok("kind larger (ubuntu-latest-8-cores)", kind(["ubuntu-latest-8-cores"]), "larger")
    ok("kind custom label", kind(["gpu-box"]), "larger")
    j = lambda s, e, l: {"started_at": s, "completed_at": e, "labels": l}
    ok("14 s rounds up to 1", minutes(j("2026-12-09T19:17:05Z", "2026-12-09T19:17:19Z", [])), 1)
    ok("exactly 60 s is 1", minutes(j("2026-12-09T00:00:00Z", "2026-12-09T00:01:00Z", [])), 1)
    ok("61 s is 2", minutes(j("2026-12-09T00:00:00Z", "2026-12-09T00:01:01Z", [])), 2)
    ok("never started is skipped", minutes({"started_at": None, "completed_at": None}), None)
    acc = defaultdict(lambda: {"jobs": 0, "min": 0, "usd": 0.0})
    tally([j("2026-12-09T00:00:00Z", "2026-12-09T00:10:00Z", ["macos-latest"])] * 3, False, acc)
    ok("private macOS: 30 min", acc["macos"]["min"], 30)
    ok("private macOS: $1.86 at list", round(acc["macos"]["usd"], 2), 1.86)
    pub = defaultdict(lambda: {"jobs": 0, "min": 0, "usd": 0.0})
    tally([j("2026-12-09T00:00:00Z", "2026-12-09T00:10:00Z", ["macos-latest"])], True, pub)
    ok("public macOS: minutes counted", pub["macos"]["min"], 10)
    ok("public macOS: costs 0", pub["macos"]["usd"], 0.0)
    big = defaultdict(lambda: {"jobs": 0, "min": 0, "usd": 0.0})
    tally([j("2026-12-09T00:00:00Z", "2026-12-09T00:05:00Z", ["ubuntu-latest-16-cores"])], True, big)
    ok("public larger runner: still counted", big["larger"]["min"], 5)
    ok("kind ubuntu-24.04-arm", kind(["ubuntu-24.04-arm"]), "linux")
    ok("kind macos-15-xlarge is larger", kind(["macos-15-xlarge"]), "larger")
    ok("clean escapes ESC, C1 and bidi", clean("a\x1b[2Jb\x85c\u202ed"), "a\\x1b[2Jb\\x85c\\u202ed")
    print("self-test: %s (%d failed)" % ("PASS" if fails == 0 else "FAIL", fails))
    return 0 if fails == 0 else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--repo")
    g.add_argument("--owner")
    g.add_argument("--run", nargs=2, metavar=("OWNER/REPO", "RUN_ID"))
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--since", help="YYYY-MM-DD (default: the 1st of this month)")
    ap.add_argument("--json", action="store_true", help="one JSON document on stdout")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.since:
        try:
            dt.date.fromisoformat(args.since)
        except ValueError:
            ap.error("--since %r is not a date (YYYY-MM-DD)" % args.since)
    for v in [args.repo, args.run[0] if args.run else None]:
        if v and not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", v):
            ap.error("%r is not OWNER/REPO" % v)
    if args.run and not args.run[1].isdigit():
        ap.error("run id %r is not a number" % args.run[1])
    if args.owner and not re.match(r"^[A-Za-z0-9-]+$", args.owner):
        ap.error("%r is not a GitHub owner name" % args.owner)
    try:
        return run(args)
    except RuntimeError as e:
        print("error: %s" % clean(e), file=sys.stderr)
        return 1
    except BrokenPipeError:
        sys.stderr.close()
        return 141


if __name__ == "__main__":
    sys.exit(main())
