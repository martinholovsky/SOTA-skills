#!/usr/bin/env bash
#
# Pre-push mirror of four CI steps that pass locally only if someone remembers them.
#
# WHY. Twice a branch passed every local gate and went red in CI on these steps: #608
# (2026-10-25, a stale docs/skill-map.*) and #644 (2026-10-28, the skill map again, and shellcheck
# run locally at a lower severity than CI's `-S style`). A third local-green PR the same week,
# #613, failed on the concept matrix; this mirror did not run that step until 2026-10-28 (a field
# report named the gap, and no recorded decision kept it out). A memory note naming the gap did
# not prevent the third occurrence, so the steps are mechanical now. The commands below are CI's
# own (ci.yml, "Skill map is current", "shellcheck scripts/ and tracked *.sh" and "Concept matrix
# executes, and coverage has not regressed"); keep them identical.
#
# LIMIT, stated so a green here is not over-read: a local shellcheck may be older than CI's, and
# CI's reported SC2015 where a local one did not (2026-10-28). This narrows the gap; CI decides.
#
# A missing shellcheck FAILS with the install command rather than skipping (router principle 6:
# a tool the check needs is a question, not a skip). To push without it on purpose:
# SKIP=ci-mirror git push   (pre-commit's documented per-hook skip), and CI still runs it.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
fail=0

# --- 1. skill map is current (ci.yml, "Skill map is current") -------------------------------
python3 scripts/gen-skill-map.py >/dev/null
if ! git diff --quiet -- docs/skill-map.drawio docs/skill-map.json; then
  echo "FAIL: docs/skill-map.* is stale. Run: python3 scripts/gen-skill-map.py && git add docs/skill-map.* && git commit"
  git diff --stat -- docs/skill-map.drawio docs/skill-map.json
  fail=1
else
  echo "ok: skill map is current"
fi

# --- 2. shellcheck at CI's severity (ci.yml, "shellcheck scripts/ and tracked *.sh") --------
if ! command -v shellcheck >/dev/null; then
  echo "FAIL: shellcheck is not installed; CI runs it at -S style. Install it (macOS: brew install shellcheck; Debian: apt-get install shellcheck), or push with SKIP=ci-mirror."
  exit 1
fi
files=$(git ls-files '*.sh' ':!scripts/probe-fixtures/')
[ -n "$files" ] || { echo "FAIL: no shell files matched — pathspec drift"; exit 1; }
n=$(printf '%s\n' "$files" | wc -l | tr -d ' ')
# shellcheck disable=SC2086  # word splitting is intended: a file list, as in ci.yml
if shellcheck -S style --enable=check-unassigned-uppercase $files; then
  echo "ok: shellcheck -S style over $n tracked shell files ($(shellcheck --version | sed -n 's/^version: //p'))"
else
  echo "FAIL: shellcheck -S style over $n tracked shell files"
  fail=1
fi

# --- 3. concept matrix (ci.yml, "Concept matrix executes, and coverage has not regressed") ----
if python3 scripts/gen-concept-matrix.py --min-coverage 0.65 --assert-universal --assert-format >/dev/null; then
  echo "ok: concept matrix (coverage floor, universal floor, triage ledger, format)"
else
  echo "FAIL: concept matrix. Run: python3 scripts/gen-concept-matrix.py --min-coverage 0.65 --assert-universal --assert-format"
  fail=1
fi

# --- 3b. CWE crosswalk (ci.yml, "CWE crosswalk is current, and every Top 25 CWE resolves ...") ----
if python3 scripts/gen-cwe-crosswalk.py --self-test >/dev/null && python3 scripts/gen-cwe-crosswalk.py --check --assert-top25 >/dev/null; then
  echo "ok: CWE crosswalk (current, Top 25 resolved in every language, CWE-1003 and probe-proven floors)"
else
  echo "FAIL: CWE crosswalk. Run: python3 scripts/gen-cwe-crosswalk.py --check --assert-top25 (regenerate with no flags)"
  fail=1
fi

# --- 4. stock-Mac interpreters (ci.yml, "install.sh and /sota-report's audit run under a stock
# Mac's bash 3.2 and python 3.9"). Without --full: python is import-checked, not self-tested
# (~5 s, not ~35 s); CI runs --full. Prints a skip and passes on anything but macOS.
if scripts/check-stock-macos.sh; then
  echo "ok: stock-Mac interpreters (bash 3.2 install, python 3.9 imports)"
else
  echo "FAIL: scripts/check-stock-macos.sh (above): something a stock Mac runs breaks under its bash 3.2 or python 3.9"
  fail=1
fi

exit "$fail"
