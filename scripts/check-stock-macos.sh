#!/usr/bin/env bash
#
# check-stock-macos.sh — run what a user runs, with the interpreters a stock Mac ships.
#
# WHY. `#!/usr/bin/env bash` on a stock Mac is Apple's /bin/bash 3.2, and `python3` is Apple's
# /usr/bin/python3 3.9 (both measured on macOS 26.7.3 and 27.2.1). Every maintainer machine and CI
# had a newer bash and python first on PATH, so nothing ran our scripts as users do, and on
# 2026-12-02 a fresh Mac showed both: install.sh printed a bash 3.2 syntax error and raw code
# (`$(case … esac)`), and /sota-report's session-load audit needed 3.10 for `dataclass(slots=True)`
# alone. Neither shows in `bash -n` or in a newer python; only RUNNING under those binaries does.
#
#   1. install.sh --yes under /bin/bash in a throwaway HOME, PATH with /bin first so the scripts it
#      calls get 3.2 too; fails on a non-zero exit, any shell-error text, or no reachability PASS.
#   2. the session-load audit and the two modules it loads, under /usr/bin/python3: imported (fast,
#      catches a 3.10-only decorator or syntax at module level), or with --full their self-tests.
#
# Each check fails if its interpreter is no longer the old one, since it would then no longer test
# what a stock Mac runs: revisit this script rather than let it pass hollow.
#
# USAGE  scripts/check-stock-macos.sh          both checks, python import-only (pre-push, ~10 s)
#        scripts/check-stock-macos.sh --full   python self-tests too (CI's macOS leg, ~40 s)
# Not macOS: prints a skip and exits 0, unless --require-macos (CI), which makes that a failure.
# A Mac without the Command Line Tools: /usr/bin/python3 is a stub that opens an install dialog,
# so the python check skips with a reason rather than call it.
set -euo pipefail

full=0 require=0
for a in "$@"; do
  case "$a" in
    --full) full=1 ;;
    --require-macos) require=1 ;;
    -h|--help) sed -n '2,25p' "$0"; exit 0 ;;
    *) echo "check-stock-macos: unknown argument: $a" >&2; exit 2 ;;
  esac
done

cd "$(dirname "$0")/.."
err() { if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::error::$*"; else echo "FAIL: $*"; fi; }

if [ "$(uname -s)" != Darwin ]; then
  if [ "$require" -eq 1 ]; then err "not macOS ($(uname -s)), and --require-macos was given"; exit 1; fi
  echo "skip: not macOS — the stock-Mac interpreters exist only there"; exit 0
fi

# --- 1. install.sh under /bin/bash 3.2 ------------------------------------------------------
v="$(/bin/bash -c 'echo "${BASH_VERSINFO[0]}.${BASH_VERSINFO[1]}"')"
case "$v" in
  3.*) ;;
  *) err "/bin/bash is $v, not 3.x — this check no longer tests the bash a stock Mac runs; revisit it"; exit 1 ;;
esac
# The reach-only footer always STARTS with "PASS" ("PASS 0 · FAIL 1 · PARTIAL 0" included), so
# matching ^PASS accepted a failed install (external review A07, 2026-12-20). The verdict needs
# at least one pass and no failure; the separators are matched as any non-space run, so the
# check does not depend on the locale reading the middle dot as one character.
reach_ok() { grep -qE '^PASS [1-9][0-9]* [^ ]+ FAIL 0 [^ ]+ PARTIAL 0$' "$@"; }
for bad in 'PASS 0 · FAIL 1 · PARTIAL 0' 'PASS 42 · FAIL 1 · PARTIAL 0' 'PASS 42 · FAIL 0 · PARTIAL 2' 'PASS 0 · FAIL 0 · PARTIAL 0'; do
  if printf '%s\n' "$bad" | reach_ok; then err "the reachability predicate accepts '$bad' — fix reach_ok"; exit 1; fi
done
printf '%s\n' 'PASS 42 · FAIL 0 · PARTIAL 0' | reach_ok \
  || { err "the reachability predicate rejects a clean footer — fix reach_ok"; exit 1; }
home="$(mktemp -d)"
trap 'rm -rf "$home"' EXIT
rc=0
# install.sh ends with its own `verify-setup.sh --reach-only`, so this runs both under 3.2.
env -i HOME="$home" PATH="/usr/bin:/bin:/usr/sbin:/sbin:$PATH" TERM=dumb \
  /bin/bash scripts/install.sh --yes --no-color >"$home/out" 2>"$home/err" || rc=$?
fail=0
if [ "$rc" -ne 0 ]; then
  cat "$home/out" "$home/err"; err "install.sh exited $rc under /bin/bash $v"; fail=1
elif grep -nE 'syntax error|command substitution:|unbound variable|command not found|bad substitution' "$home/out" "$home/err"; then
  err "install.sh (or the verify-setup it runs) printed a shell error under /bin/bash $v (above)"; fail=1
elif ! reach_ok "$home/out"; then
  cat "$home/out" "$home/err"; err "no clean reachability footer (at least one PASS, FAIL 0, PARTIAL 0) — the install did not reach every skill"; fail=1
else
  echo "ok: install.sh (and its verify-setup --reach-only) ran clean under /bin/bash $v"
fi

# --- 2. the session-load audit under /usr/bin/python3 3.9 -----------------------------------
py=/usr/bin/python3
mods=(scripts/session-load-audit.py scripts/check-checklist-probes.py scripts/check-probe-fixtures.py)
if ! xcode-select -p >/dev/null 2>&1; then
  echo "skip: no Command Line Tools, so $py is the install-dialog stub; the python check needs them"
  exit "$fail"
fi
pv="$("$py" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
if ! "$py" -c 'import sys; sys.exit(0 if sys.version_info[:2] < (3, 10) else 1)'; then
  err "$py is $pv, not below 3.10 — this check no longer tests the 3.9 floor; revisit it"; exit 1
fi
for s in "${mods[@]}"; do
  if [ "$full" -eq 1 ]; then
    if "$py" "$s" --self-test >/dev/null; then echo "ok: $s --self-test under $py $pv"
    else err "$s --self-test failed under $py $pv"; fail=1; fi
  else
    # Importing runs every module-level statement: decorators, class bodies, annotations not
    # deferred. That is where `dataclass(slots=True)` failed; a 3.10-only call inside a function
    # body needs --full.
    if "$py" -c 'import importlib.util, sys
spec = importlib.util.spec_from_file_location("m", sys.argv[1]); m = importlib.util.module_from_spec(spec)
sys.modules["m"] = m  # a dataclass looks its module up here; unregistered, a GOOD file fails
spec.loader.exec_module(m)' "$s"; then echo "ok: $s imports under $py $pv"
    else err "$s does not import under $py $pv"; fail=1; fi
  fi
done
exit "$fail"
