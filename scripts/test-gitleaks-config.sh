#!/usr/bin/env bash
#
# test-gitleaks-config.sh — .gitleaks.toml still catches the key type this repository uses, and
# still leaves the disabled entropy rule off. The keys are random and made here: a committed one
# would fail the real scan.
#
# Usage: scripts/test-gitleaks-config.sh      Exit: 0 as expected; 1 not; 2 gitleaks is missing.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
command -v gitleaks >/dev/null 2>&1 || { echo "gitleaks not found" >&2; exit 2; }
W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
hex() { od -An -tx1 -N"$1" /dev/urandom | tr -d ' \n'; }

scan() {  # $1 name, $2 content -> prints the rule ids found; 3 = findings, anything else is an error
  mkdir "$W/$1"; printf '%s\n' "$2" >"$W/$1/sample.txt"
  local rc=0
  gitleaks dir "$W/$1" --config .gitleaks.toml --no-banner --redact --exit-code 3 \
    --report-format json --report-path "$W/$1.json" >"$W/$1.log" 2>&1 || rc=$?
  case "$rc" in 0|3) ;; *) cat "$W/$1.log" >&2; echo "gitleaks failed ($rc)" >&2; exit 1 ;; esac
  python3 -c 'import json,sys; print(" ".join(sorted({f["RuleID"] for f in json.load(open(sys.argv[1])) or []})))' "$W/$1.json"
}
fail=0
expect() {  # $1 what, $2 got, $3 want
  if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1: got '$2', want '$3'"; fail=1; fi
}
expect "an OpenRouter key is caught" "$(scan or "OPENROUTER_API_KEY=sk-or-v1-$(hex 32)")" openrouter-api-key
expect "a GitHub token is still caught (upstream rules load)" "$(scan gh "t = ghp_$(hex 18)")" github-pat
expect "a placeholder is not" "$(scan ph 'OPENROUTER_API_KEY=sk-or-v1-...')" ""
expect "the entropy rule stays off" "$(scan ge "api_key = \"$(hex 20)\"")" ""
exit "$fail"
