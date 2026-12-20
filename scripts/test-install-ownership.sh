#!/usr/bin/env bash
#
# test-install-ownership.sh — install.sh never deletes or replaces a skill-named entry it did not
# install, and still refreshes what it did. Each case runs the installer non-interactively in a
# throwaway HOME (never the caller's), which is the mode that destroyed a user's own `sota/`
# directory at exit 0 until 2026-12-20 (external review A01: `rm -rf` in copy mode, a default-yes
# "replace it?" in link mode that a non-interactive run takes without asking).
#
# The interactive "yes, move it aside" path needs a terminal; it was driven with expect when the
# fix landed (see docs/ADOPTION-LOG.md, 2026-12-20) and is not repeated here.
#
# Usage: scripts/test-install-ownership.sh [--installer PATH]
#   --installer  the install.sh to test (default: the one beside this script). It must sit in a
#                checkout's scripts/ directory, because install.sh finds the skills from its own path.
# Exit: 0 every case passed; 1 a case failed; 2 usage.
# Portable to macOS bash 3.2 (CI runs it under the stock-Mac job's interpreter too).
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
INSTALLER="$HERE/install.sh"
while [ $# -gt 0 ]; do
  case "$1" in
    --installer) [ $# -ge 2 ] || { echo "usage: $0 [--installer PATH]" >&2; exit 2; }; INSTALLER="$2"; shift 2 ;;
    -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
    *) echo "usage: $0 [--installer PATH]" >&2; exit 2 ;;
  esac
done
[ -f "$INSTALLER" ] || { echo "no installer at $INSTALLER" >&2; exit 2; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
pass=0 fail=0 n=0

run() {  # $1 home, then installer flags; non-interactive: stdin is /dev/null, no tty
  local h="$1"; shift
  env -i PATH="$PATH" HOME="$h" bash "$INSTALLER" --target claude --no-routing --no-mcp \
    --no-statusline --no-verify "$@" </dev/null >"$h.log" 2>&1
}
check() {  # $1 description, $2 command string evaluated as the assertion
  n=$((n + 1))
  if eval "$2"; then pass=$((pass + 1)); printf 'ok    %s\n' "$1"
  else fail=$((fail + 1)); printf 'FAIL  %s\n' "$1"; fi
}
home() { local h; h="$(mktemp -d "$WORK/h.XXXXXX")"; mkdir -p "$h/.claude/skills"; printf '%s' "$h"; }

# 1-2. A user's own real directory named like a skill survives, in both modes.
for mode in copy link; do
  h="$(home)"; mkdir "$h/.claude/skills/sota"; echo mine >"$h/.claude/skills/sota/keep"
  if [ "$mode" = copy ]; then run "$h" --copy || true; else run "$h" || true; fi
  check "$mode mode keeps a foreign directory named 'sota'" "[ -f '$h/.claude/skills/sota/keep' ]"
done

# 3. --yes takes defaults, and the default for someone else's directory is to keep it.
h="$(home)"; mkdir "$h/.claude/skills/sota"; echo mine >"$h/.claude/skills/sota/keep"
run "$h" --yes || true
check "--yes keeps a foreign directory" "[ -f '$h/.claude/skills/sota/keep' ]"

# 4. A link to the user's own directory is kept, pointing where it pointed.
h="$(home)"; mkdir "$h/mine"; ln -s "$h/mine" "$h/.claude/skills/sota"
run "$h" || true
check "a foreign link is kept" "[ \"\$(readlink '$h/.claude/skills/sota')\" = '$h/mine' ]"

# 5-6. What IS ours is still refreshed: a dangling link, and our own copy switching to a link.
h="$(home)"; ln -s /nonexistent/sota "$h/.claude/skills/sota"
run "$h" || true
check "a dangling link is replaced" "[ -e '$h/.claude/skills/sota/SKILL.md' ]"
h="$(home)"; run "$h" --copy || true; run "$h" || true
check "our own copy is replaced by a link" "[ -L '$h/.claude/skills/sota' ]"

# 7. A copy made before the marker existed (stamped directory, matching name) is still ours.
h="$(home)"; cp -R "$(dirname "$INSTALLER")/../skills/sota" "$h/.claude/skills/sota"
rm -f "$h/.claude/skills/sota/.sota-skill"; printf 'version=old\n' >"$h/.claude/skills/.sota-install"
run "$h" || true
check "an unmarked copy in a stamped directory is replaced by a link" "[ -L '$h/.claude/skills/sota' ]"

# 8. Refreshing a copy leaves no staged or retired copy behind (either would load as a duplicate).
h="$(home)"; run "$h" --copy || true; run "$h" --copy || true
check "a copy refresh leaves no .sota-stage/.sota-old entry" \
  "! ls -a '$h/.claude/skills' | grep -qE '^\\.sota-(stage|old)'"

printf '%s of %s cases passed\n' "$pass" "$n"
[ "$n" -gt 0 ] && [ "$fail" -eq 0 ]
