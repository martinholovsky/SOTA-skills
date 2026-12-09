#!/usr/bin/env bash
#
# claude-code-present.sh [CONFIG_DIR] — is Claude Code installed on this machine?
#
# Exit 0 and print the evidence when it is; exit 1 and print what was looked for when it
# is not. One implementation for install.sh (which skips the Claude-only steps when it is
# not) and verify-setup.sh (which then reports the Claude-only rows as N/A, not FAIL).
#
# WHY. Both scripts wrote and checked ~/.claude unconditionally. On a machine running only
# Copilot CLI (2026-12-09) the installer created ~/.claude/commands, ~/.claude/settings.json
# hooks and a ~/.claude/CLAUDE.md that nothing reads, reported each as installed, and
# verify-setup then reported the hooks missing. ~/.claude itself is NOT evidence: the
# installer creates it, so a second run would read its own output as Claude Code.
#
# Evidence, any one of which counts:
#   - `claude` on PATH, or at a native installer's location ($HOME/.local/bin/claude,
#     $HOME/.claude/local/claude)
#   - CONFIG_DIR/projects — the session store every Claude Code surface (CLI, IDE
#     extension, desktop) writes on its first session
#   - Claude Code's own config file: CONFIG_DIR/.claude.json, or $HOME/.claude.json
#     (where it lives when CLAUDE_CONFIG_DIR is unset)
# CONFIG_DIR defaults to ${CLAUDE_CONFIG_DIR:-$HOME/.claude}.
#
# Override: SOTA_CLAUDE_CODE=1 (or yes/true) says present, =0 (or no/false) says absent,
# for a machine where Claude Code is about to be installed, or one the heuristics misread.
set -euo pipefail

cfg="${1:-${CLAUDE_CONFIG_DIR:-$HOME/.claude}}"

case "${SOTA_CLAUDE_CODE:-}" in
  1|yes|true)  echo "SOTA_CLAUDE_CODE=${SOTA_CLAUDE_CODE} (set by you)"; exit 0 ;;
  0|no|false)  echo "SOTA_CLAUDE_CODE=${SOTA_CLAUDE_CODE} (set by you)"; exit 1 ;;
  "") ;;
  *) echo "SOTA_CLAUDE_CODE=${SOTA_CLAUDE_CODE} is not 1 or 0 — ignored" >&2 ;;
esac

if p="$(command -v claude 2>/dev/null)" && [ -n "$p" ]; then echo "claude on PATH ($p)"; exit 0; fi
for p in "$HOME/.local/bin/claude" "$HOME/.claude/local/claude"; do
  if [ -x "$p" ]; then echo "claude at $p"; exit 0; fi
done
if [ -d "$cfg/projects" ]; then echo "Claude Code sessions in $cfg/projects"; exit 0; fi
for p in "$cfg/.claude.json" "$HOME/.claude.json"; do
  if [ -f "$p" ]; then echo "Claude Code config $p"; exit 0; fi
done
echo "Claude Code not found: no claude on PATH or in ~/.local/bin, no $cfg/projects, no .claude.json"
exit 1
