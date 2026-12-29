#!/usr/bin/env bash
#
# test-install-config.sh — install.sh keeps what is already in a user's config files, and says "OK"
# only for a write that happened. Until 2026-12-23 a read-only settings.json reported "added", and a
# failed awk emptied CLAUDE.md and reported "refreshed": every setup step runs as `setup_x || true`,
# which switches `set -e` off inside it, and nothing tested what the installer wrote.
#
# Each case runs the whole installer in a throwaway HOME, never the caller's: with --yes, and in case
# 10 with no terminal and no --yes, where it must end with what it skipped and what it changed.
#
# Usage: scripts/test-install-config.sh [--installer PATH]
#   --installer  the install.sh to test (default: the one beside this script). It must sit in a
#                checkout's scripts/ directory, because install.sh finds the skills from its own path.
# Exit: 0 every case passed; 1 a case failed; 2 usage, or a tool the cases need is missing.
# Portable to macOS bash 3.2.
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
INSTALLER="$HERE/install.sh"
while [ $# -gt 0 ]; do
  case "$1" in
    --installer) [ $# -ge 2 ] || { echo "usage: $0 [--installer PATH]" >&2; exit 2; }; INSTALLER="$2"; shift 2 ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "usage: $0 [--installer PATH]" >&2; exit 2 ;;
  esac
done
[ -f "$INSTALLER" ] || { echo "no installer at $INSTALLER" >&2; exit 2; }
command -v jq >/dev/null 2>&1 || { echo "jq is needed: without it install.sh writes no settings" >&2; exit 2; }
[ "$(id -u)" -ne 0 ] || { echo "run as a normal user: root can write a read-only file" >&2; exit 2; }

WORK="$(mktemp -d)"
trap 'chmod -R u+w "$WORK" 2>/dev/null; rm -rf "$WORK"' EXIT
pass=0 fail=0 n=0

run() {  # $1 home, $2 extra PATH directory or "", then installer flags
  local h="$1" extra="$2"; shift 2
  env -i PATH="${extra:+$extra:}$PATH" HOME="$h" TMPDIR="$WORK" bash "$INSTALLER" --target claude --yes \
    --routing --no-verify "$@" </dev/null >"$h.log" 2>&1 || true
}
check() {  # $1 description, then the assertion as a command
  local d="$1"; shift
  n=$((n + 1))
  if "$@"; then pass=$((pass + 1)); printf 'ok    %s\n' "$d"
  else fail=$((fail + 1)); printf 'FAIL  %s\n' "$d"; fi
}
said() { grep -qE -- "$2" "$1.log"; }          # $1 home, $2 pattern
not() { ! "$@"; }
home() { local h; h="$(mktemp -d "$WORK/h.XXXXXX")"; mkdir -p "$h/.claude"; printf '%s' "$h"; }
mode_of() { python3 -c 'import os,sys; print(oct(os.stat(sys.argv[1]).st_mode & 0o777))' "$1"; }
no_stage() { [ -z "$(find "$1/.claude" -maxdepth 1 -name '.sota-write.*')" ]; }
MINE='{"permissions":{"deny":["Bash(rm *)"]},"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"mine.sh"}]}]},"env":{"A":"b"}}'
mine_kept() { jq -e '.permissions.deny == ["Bash(rm *)"] and .env.A == "b"
  and ([.hooks.PreToolUse[].hooks[].command] | index("mine.sh") != null)' "$1" >/dev/null; }

ADDED='added (SessionStart|PostToolUse|PreToolUse|UserPromptSubmit)'

# --- fixtures: one home per case ------------------------------------------------------------
h1="$(home)"; s1="$h1/.claude/settings.json"; m1="$h1/.claude/CLAUDE.md"
printf '%s\n' "$MINE" >"$s1"; chmod 600 "$s1"; printf 'my notes\n' >"$m1"
h3="$(home)"; mv "$h3" "$h3 x"; h3="$h3 x"; mkdir "$h3/dots"; printf '%s\n' "$MINE" >"$h3/dots/s.json"
ln -s ../dots/s.json "$h3/.claude/settings.json"
h4="$(home)"; printf '%s\n' "$MINE" >"$h4/twin.json"; ln "$h4/twin.json" "$h4/.claude/settings.json"
h5="$(home)"; s5="$h5/.claude/settings.json"; printf '%s\n' "$MINE" >"$s5"; cp "$s5" "$WORK/ro"; chmod 444 "$s5"
h6="$(home)"; s6="$h6/.claude/settings.json"; printf '{ not json\n' >"$s6"; cp "$s6" "$WORK/bad"
h7="$(home)"; m7="$h7/.claude/CLAUDE.md"; printf 'my notes\n' >"$m7"
h8="$(home)"; s8="$h8/.claude/settings.json"; printf '%s\n' "$MINE" >"$s8"; cp "$s8" "$WORK/whole"
# An awk that fails only for the step that rebuilds the CLAUDE.md block, and an mv that always does.
real_awk="$(command -v awk)"; mkdir "$WORK/badawk" "$WORK/badmv"
cat >"$WORK/badawk/awk" <<SHIM
#!/bin/sh
case "\$*" in *getline*) exit 2 ;; esac
exec "$real_awk" "\$@"
SHIM
printf '#!/bin/sh\nexit 1\n' >"$WORK/badmv/mv"; chmod +x "$WORK/badawk/awk" "$WORK/badmv/mv"

# The homes share nothing, so their installs run at the same time (~5 s each).
for h in "$h1" "$h3" "$h4" "$h5" "$h6" "$h7"; do run "$h" "" & done
run "$h8" "$WORK/badmv" &
wait

# 1. Existing settings and notes survive, ours are added, and a private mode stays private.
check "existing settings keys and hooks survive" mine_kept "$s1"
check "our hooks were added (the case above was not a no-op)" grep -q zsh-equals-hook.py "$s1"
check "settings.json keeps mode 600" [ "$(mode_of "$s1")" = 0o600 ]
check "CLAUDE.md keeps the user's text above our block" [ "$(head -1 "$m1")" = "my notes" ]
check "no staged file is left behind" no_stage "$h1"

# 3. A symlinked file (dotfiles) stays a link and its target gets the content. The home has a space.
check "a symlinked settings.json stays a symlink" [ -L "$h3/.claude/settings.json" ]
check "the link's target keeps its content" mine_kept "$h3/dots/s.json"
check "the link's target got our hooks" grep -q zsh-equals-hook.py "$h3/dots/s.json"

# 4. A hard-linked file keeps both names on the same content.
check "a hard-linked settings.json keeps its twin in step" cmp -s "$h4/twin.json" "$h4/.claude/settings.json"
check "the twin got our hooks" grep -q zsh-equals-hook.py "$h4/twin.json"

# 5. A read-only file is left alone and nothing claims otherwise.
check "a read-only settings.json is untouched" cmp -s "$WORK/ro" "$s5"
check "it is reported as not written" said "$h5" 'settings.json is not writable'
check "no hook is reported as added to it" not said "$h5" "$ADDED"

# 6. Settings that are not JSON are left alone.
check "a malformed settings.json is untouched" cmp -s "$WORK/bad" "$s6"
check "no hook is reported as added to it" not said "$h6" "$ADDED"

# 8. The final rename fails (full disk, interrupt): the old file is whole, nothing claims success.
check "a failed replace leaves settings.json whole" cmp -s "$WORK/whole" "$s8"
check "a failed replace is not reported as added" not said "$h8" "$ADDED"
check "a failed replace leaves no staged file" no_stage "$h8"

# 2 and 7, second installs. 2: nothing changes. 7: the block is stale and its rebuild fails.
cp "$s1" "$WORK/s1"; cp "$m1" "$WORK/m1"
sed 's/^## Engineering standing rules.*/## An old heading/' "$m7" >"$WORK/stale"
check "the fixture is a stale block (else case 7 tests nothing)" not cmp -s "$WORK/stale" "$m7"
cat "$WORK/stale" >"$m7"
run "$h1" "" & run "$h7" "$WORK/badawk" & wait
check "a second run leaves settings.json identical" cmp -s "$WORK/s1" "$s1"
check "a second run leaves CLAUDE.md identical" cmp -s "$WORK/m1" "$m1"
check "a failed rebuild leaves CLAUDE.md untouched" cmp -s "$WORK/stale" "$m7"
check "a failed rebuild is not reported as refreshed" not said "$h7" 'refreshed routing directive'
run "$h7" ""
check "with a working awk the same file is refreshed" said "$h7" 'refreshed routing directive'
check "and keeps the user's text" [ "$(head -1 "$m7")" = "my notes" ]

# 9. uninstall.sh: a preview changes nothing; --yes takes out our parts and leaves the user's.
U="$(dirname -- "$INSTALLER")/uninstall.sh"
h9="$(home)"; mkdir -p "$h9/.codex" "$h9/.cursor" "$h9/.gemini/config" "$h9/.claude/skills/mine"
printf '%s\n' "$MINE" >"$h9/.claude/settings.json"; printf 'my notes\n' >"$h9/.claude/CLAUDE.md"
printf 'model = "y"\n' >"$h9/.codex/config.toml"; printf 'codex notes\n' >"$h9/.codex/AGENTS.md"
printf '{"mcpServers":{"other":{"command":"x"}}}\n' >"$h9/.cursor/mcp.json"
env -i PATH="$PATH" HOME="$h9" TMPDIR="$WORK" SOTA_CLAUDE_CODE=1 bash "$INSTALLER" --target all --yes --routing \
  --mcp --statusline --no-verify </dev/null >"$h9.log" 2>&1 || true
state() { (cd "$1" && find . \( -type f -o -type l \) ! -name '*.bak' ! -name '*.before-uninstall' | LC_ALL=C sort \
  && find . -type f ! -name '*.bak' ! -name '*.before-uninstall' | LC_ALL=C sort | xargs cksum); }
un() { env -i PATH="$PATH" HOME="$h9" TMPDIR="$WORK" bash "$U" "$@" >"$h9.log" 2>&1; }
ours() { grep -rlE 'sota-skills|SOTA_FIELD|scripts/[a-z-]*(hook|statusline|reminder)' "$h9" 2>/dev/null \
  | grep -vE '\.(bak|before-uninstall)$'; }
check "the fixture has our parts installed (else case 9 tests nothing)" [ "$(ours | wc -l)" -ge 5 ]
state "$h9" >"$WORK/u1"; un; state "$h9" >"$WORK/u2"
check "an uninstall preview changes nothing" cmp -s "$WORK/u1" "$WORK/u2"
check "the preview lists what it would remove" said "$h9" '^would remove: [0-9]+ skill'
check "uninstall --yes succeeds" un --yes
check "none of our parts are left" [ -z "$(ours; find "$h9" -type l; find "$h9" -name .sota-command)" ]
check "the user's settings are kept" mine_kept "$h9/.claude/settings.json"
check "the user's instructions are kept" [ "$(head -1 "$h9/.claude/CLAUDE.md")$(head -1 "$h9/.codex/AGENTS.md")" = "my notescodex notes" ]
check "the user's own skill and MCP server are kept" [ "$(jq -r '.mcpServers|keys[]' "$h9/.cursor/mcp.json")" = other -a -d "$h9/.claude/skills/mine" ]
un --yes
check "a second uninstall finds nothing" said "$h9" '^nothing from '

# 10. No terminal and no --yes, as when an agent runs it: nobody can answer, so the run must END with
#     what it skipped, each with its command, and what it changed unasked. On 2026-12-29 the missing
#     status line was line 23 of 72 and the skipped routing was not named at all.
unasked() {  # $1 home, then installer flags; no --yes, no terminal
  local h="$1"; shift
  env -i PATH="$PATH" HOME="$h" TMPDIR="$WORK" SOTA_CLAUDE_CODE=1 bash "$INSTALLER" "$@" </dev/null >"$h.log" 2>&1 \
    && echo 0 >"$h.rc" || echo "$?" >"$h.rc"
}
block() { sed -n '/^Needs your decision$/,$p' "$1.log"; }
in_block() { block "$1" | grep -F -- "$2" >/dev/null; }
sl_of() { jq -r '.statusLine.command // "none"' "$1/.claude/settings.json"; }
REPO_DIR="$(cd -- "$(dirname -- "$INSTALLER")/.." && pwd -P)"
a1="$(home)"; a2="$(home)"; a3="$(home)"; a4="$(home)"; a5="$(home)"
mkdir "$a1/.codex"; printf '%s\n' "$MINE" >"$a1/.claude/settings.json"; cp "$a1/.claude/settings.json" "$WORK/a1"
printf '%s\n' "$MINE" >"$a2/.claude/settings.json"
printf '{"statusLine":{"type":"command","command":"mine.sh"}}\n' | tee "$a4/.claude/settings.json" >"$a5/.claude/settings.json"
unasked "$a1" & unasked "$a2" --no-verify --statusline & unasked "$a3" --no-verify --no-statusline --no-routing --no-mcp &
unasked "$a4" --no-verify --statusline & unasked "$a5" --no-verify & wait
check "no terminal: the run still exits 0" [ "$(cat "$a1.rc")" = 0 ]
check "no terminal: the status line is not set" [ "$(sl_of "$a1")" = none ]
check "no terminal: the block names it with its exact command" in_block "$a1" "\"$REPO_DIR/scripts/install.sh\" --statusline"
check "no terminal: routing is named with its command" in_block "$a1" "\"$REPO_DIR/scripts/install.sh\" --routing"
check "no terminal: routing says which hooks it would add" in_block "$a1" "code-rules hook"
check "no terminal: MCP and the other agents are named" [ "$(block "$a1" | grep -cE -- '" --(mcp|target all)$')" = 2 ]
check "no terminal: the settings it wrote are listed with an undo" [ "$(block "$a1" | grep -cE 'skillListingBudgetFraction=|SOTA_FIELD_REPORTS|undo: remove that key')" = 4 ]
check "no terminal: an agent is told to ask its user" in_block "$a1" "show this list to your user"
check "no terminal: the block comes last" [ "$(tail -1 "$a1.log" | grep -c 'AI agent')" = 1 ]
check "no terminal: the user's settings survive, with a backup of the original" mine_kept "$a1/.claude/settings.json"
check "the backup is the original" cmp -s "$WORK/a1" "$a1/.claude/settings.json.bak"
check "--statusline sets it without a terminal" [ "$(sl_of "$a2")" = "\"$REPO_DIR/scripts/statusline.sh\"" ]
check "--statusline keeps the user's settings" mine_kept "$a2/.claude/settings.json"
check "--statusline: the block does not offer it again" not in_block "$a2" "--statusline"
check "--no-statusline leaves it unset" [ "$(sl_of "$a3")" = none ]
check "the --no-... flags are answers: none of the three is offered" not grep -qE -- '" --(statusline|routing|mcp)$' "$a3.log"
check "a custom status line survives --statusline" [ "$(sl_of "$a4")" = mine.sh ]
check "a custom status line survives a plain run and is not offered ours" [ "$(sl_of "$a5")" = mine.sh -a -z "$(block "$a5" | grep -- '--statusline')" ]
check "--yes is an answer: no block" not said "$h1" 'Needs your decision'

printf '%s of %s cases passed\n' "$pass" "$n"
[ "$n" -gt 0 ] && [ "$fail" -eq 0 ]
