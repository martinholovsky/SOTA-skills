#!/usr/bin/env bash
#
# uninstall.sh — undo what install.sh wrote. Without --yes it only lists what it would remove.
#
# Removes: links into this checkout and the commands written as skills; the marked blocks in each
# agent's instruction file; our hooks, status line and SOTA_FIELD_REPORTS in Claude Code's
# settings.json; our MCP server in the other agents' files. Each edited file keeps a copy beside
# it (NAME.before-uninstall). Everything else stays: your own skills and hooks, --copy snapshots,
# skillListingBudgetFraction (it serves your other skills too), field reports, and this checkout.
#
# Usage: scripts/uninstall.sh [--yes]      Exit: 0 done or listed; 1 something failed; 2 usage.
set -euo pipefail

APPLY=0
case "${1:-}" in
  '') ;;
  --yes) APPLY=1 ;;
  -h|--help) sed -n '3,12s/^# \{0,1\}//p' "$0"; exit 0 ;;
  *) echo "unknown argument: $1 (see --help)" >&2; exit 2 ;;
esac
REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"; readonly REPO
command -v jq >/dev/null 2>&1 || { echo "jq is needed to edit the JSON files" >&2; exit 1; }
COPILOT_DIR="${COPILOT_HOME:-$HOME/.copilot}"; CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
TMP="$(mktemp)"; trap 'rm -f -- "$TMP"' EXIT
n=0
say() { n=$((n + 1)); if [ "$APPLY" -eq 1 ]; then echo "removed: $1"; else echo "would remove: $1"; fi; }

replace() {  # $1 file, $2 what: put $TMP's content in place of $1 when it differs, keeping a copy
  cmp -s -- "$TMP" "$1" && return 0
  if [ "$APPLY" -eq 1 ]; then
    cp -p -- "$1" "$1.before-uninstall"
    cat -- "$TMP" >"$1"          # not mv: a symlinked dotfile stays a symlink
  fi
  say "$2 in $1"
}

for d in "$HOME/.claude/skills" "$HOME/.claude/commands" "$HOME/.claude/profiles" "$HOME/.agents/skills" \
         "$HOME/.gemini/config/skills" "$HOME/.gemini/antigravity/skills" "$HOME/.gemini/antigravity-cli/skills"; do
  [ -d "$d" ] || continue
  links=0
  for e in "$d"/*; do
    if [ -L "$e" ]; then
      case "$(readlink "$e")" in "$REPO"/*) ;; *) continue ;; esac
      if [ "$APPLY" -eq 1 ]; then rm -- "$e"; fi
      links=$((links + 1))
    elif [ -f "$e/.sota-command" ]; then
      if [ "$APPLY" -eq 1 ]; then rm -- "$e/.sota-command" "$e/SKILL.md"
        rmdir -- "$e" 2>/dev/null || echo "kept: $e (it holds files of yours)"; fi
      links=$((links + 1))
    elif [ -f "$e/.sota-skill" ]; then
      echo "kept: $e (a --copy snapshot; delete it yourself if you do not want it)"
    fi
  done
  if [ "$links" -gt 0 ]; then say "$links skill or command entries from $d"; fi
done

for f in "$HOME/.claude/CLAUDE.md" "$COPILOT_DIR/copilot-instructions.md" "$CODEX_DIR/AGENTS.md" \
         "$HOME/.gemini/GEMINI.md" "$CODEX_DIR/config.toml"; do
  [ -f "$f" ] || continue
  # A block with no end marker would delete the rest of the file: leave that file alone.
  if ! awk '/>>> sota-skills .*\(managed by install.sh\) >>>/ {skip=1; next}
            skip && /<<< sota-skills .*<<</ {skip=0; next}
            !skip {print}
            END {exit skip}' "$f" >"$TMP"; then
    echo "kept: $f (a sota-skills block in it has no end marker; edit it by hand)"; continue
  fi
  replace "$f" "the managed block"
done

edit_json() {  # $1 file, $2 what, $3 jq filter
  [ -f "$1" ] || return 0
  if ! jq --arg r "$REPO/" "$3" "$1" >"$TMP" 2>/dev/null || [ ! -s "$TMP" ]; then
    echo "kept: $1 (not plain JSON; edit it by hand)"; return 0
  fi
  # Compare parsed values, so a file we do not change is not reformatted either.
  if [ "$(jq -S . "$1")" = "$(jq -S . "$TMP")" ]; then return 0; fi
  replace "$1" "$2"
}
# shellcheck disable=SC2016  # jq programs: $r is jq's
edit_json "$HOME/.claude/settings.json" "our hooks, status line and field-report path" '
  def ours: (.command // "") | (contains($r) or contains("sota standing rules (every answer)"));
  if .hooks then .hooks |= (map_values(map(.hooks |= map(select(ours | not))) | map(select(.hooks != [])))
                            | with_entries(select(.value != []))) else . end
  | if (.statusLine.command? // "" | contains($r)) then del(.statusLine) else . end
  | if .env.SOTA_FIELD_REPORTS? then del(.env.SOTA_FIELD_REPORTS) else . end
  | if .env == {} then del(.env) else . end
  | if .hooks == {} then del(.hooks) else . end'
for f in "$COPILOT_DIR/mcp-config.json" "$HOME/.gemini/settings.json" \
         "$HOME/.gemini/config/mcp_config.json" "$HOME/.cursor/mcp.json"; do
  edit_json "$f" "the sota-skills MCP server" 'del(.mcpServers["sota-skills"]?)'
done

if [ "$n" -eq 0 ]; then echo "nothing from $REPO is installed"
elif [ "$APPLY" -eq 0 ]; then echo "nothing changed; run again with --yes to remove these"
else echo "done; restart your agent. The checkout itself is yours to delete: $REPO"; fi
