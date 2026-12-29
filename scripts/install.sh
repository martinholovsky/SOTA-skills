#!/usr/bin/env bash
#
# install.sh — link the SOTA skills into Claude Code, and update them later.
#
# Installation is symlink-based, so this script is also the updater: re-run it
# after `git pull` and it links any newly-added skills and prunes links to
# skills that were removed/renamed. Existing skills update with no action at all
# (the symlinks already point at the live files).
#
# After linking, on a personal install it offers to set up "always-on routing"
# (a global CLAUDE.md directive + a prompt hook) so the skills apply without
# trigger words. It is dotfiles-aware: it detects existing/symlinked config and
# ASKS before touching anything, backing up first and using managed markers so
# re-runs are idempotent and your own content is preserved. When the directive or
# hook wording changes in a newer release, re-running (e.g. --update) offers to
# refresh the managed block in place — only the content between the markers, and
# only a hook it recognizes as its own; hand edits outside the block are kept.
#
# Without Claude Code (scripts/claude-code-present.sh finds no `claude`, no session store and
# no .claude.json) but with another agent present, a default install writes nothing under
# ~/.claude: it links the skills into ~/.agents/skills, writes the commands there as skills
# (/sota-init and the rest), mirrors the routing directive into each agent's instruction file,
# and prints one "skipped" line per Claude-only step. SOTA_CLAUDE_CODE=1, --target claude|all
# or --project write the Claude Code side anyway. Where Copilot CLI is installed it offers,
# once and default no, to measure whether the hooks take effect there (one Copilot request).
#
# Contributor hygiene: when run from a git checkout it also checks that the
# repo's pre-commit hook (gitleaks + invariants) is installed — offering to
# install it if the pre-commit tool is available, or printing a tip if not.
#
# Usage:
#   scripts/install.sh                 # link skills into ~/.claude/skills (all projects)
#   scripts/install.sh --project DIR   # link into DIR/.claude/skills (one project)
#   scripts/install.sh --update        # fetch, show what would change, ask first when hooks or
#                                      #   scripts change (--yes, or no terminal: just print),
#                                      #   fast-forward, then re-link; local edits to
#                                      #   tracked files are stashed and restored (pull_checkout)
#                                      #   (scripts/update.sh is an alias for it)
#   scripts/install.sh --version       # report which release is installed, and where
#   scripts/install.sh --print-routing-block  # print the managed CLAUDE.md block this
#                                      #   checkout writes, and change nothing (verify-setup
#                                      #   2e compares your installed block with it)
#   scripts/install.sh --check-tools   # list the tools the hooks and status line need, with
#                                      #   versions and install commands; exit 1 if one is missing
#   scripts/install.sh --target all    # ALSO link into ~/.agents/skills, the directory
#                                      #   Copilot CLI/VS Code, Codex, Cursor and Gemini
#                                      #   CLI read, and into Antigravity's own global
#                                      #   skills dirs where it is installed, plus the
#                                      #   commands as skills there (claude | agents | all;
#                                      #   default: Claude only, offering the rest when one
#                                      #   of those agents is detected; agents only when
#                                      #   Claude Code is not on the machine)
#   scripts/install.sh --copy          # copy instead of symlink (pin a snapshot)
#   scripts/install.sh --routing       # also set up always-on routing (force)
#   scripts/install.sh --no-routing    # skip the routing offer
#   scripts/install.sh --mcp           # also register the read-only MCP server for every
#                                      #   detected non-Claude agent (offered otherwise)
#   scripts/install.sh --no-mcp        # skip the MCP offer
#   scripts/install.sh --statusline    # also set the SOTA status line (it records the context
#                                      #   window the listing budget sizes against); offered
#                                      #   otherwise, and an existing statusLine is never replaced
#   scripts/install.sh --no-statusline # skip the status-line offer
#   scripts/install.sh --no-verify     # skip the reachability check that ends every run
#   scripts/install.sh --yes           # assume the recommended answer to prompts
#                                      #   (with no terminal and no --yes, the run ends with a
#                                      #   "Needs your decision" list: what was skipped, with
#                                      #   the command for each, and what changed unasked)
#   scripts/install.sh --field-reports DIR  # where /sota-report writes field reports (default
#                                      #   ~/.local/share/sota-skills/field-reports); recorded as
#                                      #   env SOTA_FIELD_REPORTS in ~/.claude/settings.json
#   scripts/install.sh --color=WHEN    # always | never | auto (default; --no-color = never)
#   scripts/install.sh --help
#
# Output: colour and emoji are decorative only — every line still says what it
# means in words. They turn themselves off when the stream is not a terminal, on
# a non-UTF-8 locale, on TERM=dumb, or when NO_COLOR is set; FORCE_COLOR (or
# CLICOLOR_FORCE) turns them back on, and --color/--no-color beats both.
#
set -euo pipefail

# Repo root = parent of this script's dir, so cwd does not matter. Physical (`pwd -P`), not the
# spelling the script was reached by: every hook, link and MCP entry is compared to $REPO as a
# string, so a checkout reached through a symlink (a synced folder has two paths: ~/OneDrive - Org
# and ~/Library/CloudStorage/OneDrive-Org) re-pointed all of them on each run made through the
# other spelling (field report 2026-12-10: five hooks re-pointed, the MCP entry offered as missing).
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"; readonly REPO
readonly SKILLS_SRC="$REPO/skills"

TARGET="$HOME/.claude/skills"
# The cross-agent skills directory, and the homes whose presence says an agent that
# does not document ~/.claude/skills is installed. Each honours its vendor's documented
# override (COPILOT_HOME, CODEX_HOME), so detection looks where the agent looks.
AGENTS_TARGET="$HOME/.agents/skills"
COPILOT_DIR="${COPILOT_HOME:-$HOME/.copilot}"
CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
GEMINI_DIR="$HOME/.gemini"
# Antigravity's own global skills live in ~/.gemini/config/skills (app, IDE and CLI; legacy
# ~/.gemini/antigravity/skills) and ~/.gemini/antigravity-cli/skills (CLI only). It now reads
# ~/.agents/skills too, last (antigravity.google/docs/skills, fetched 2026-12-26; the same page
# did not say so on 2026-10-06), so its own folders are still linked for older versions. A skill
# in several of them is listed once (docs/MULTI-AGENT.md). Its workspace path is .agents/skills,
# so --project already covers it.
AG_APP_HOME="$GEMINI_DIR/config"
AG_CLI_HOME="$GEMINI_DIR/antigravity-cli"
INSTALL_TARGET=auto   # auto | claude | agents | all  (--target)
DO_UPDATE=0
# Every run ends by asking the verifier whether the install actually took.
# "Linked 42 skills" is what this script DID; reachability is what the agent GETS,
# and the two diverged silently once already (a pull adds no symlink, so a release
# that adds a skill leaves a puller short with no symptom).
DO_VERIFY=1
DO_VERSION=0
DO_PRINT_BLOCK=0
DO_CHECK_TOOLS=0
USE_COPY=0
DO_ROUTING=-1   # -1 = ask/auto, 0 = skip, 1 = force
DO_MCP=-1       # -1 = offer, 0 = skip, 1 = force  (--mcp / --no-mcp)
DO_STATUSLINE=-1  # -1 = offer, 0 = skip, 1 = force  (--statusline / --no-statusline)
ASSUME_YES=0
FIELD_REPORTS=""     # --field-reports DIR: where /sota-report writes (env SOTA_FIELD_REPORTS)
COLOR_MODE=auto # auto | always | never  (--color=WHEN / --no-color)

INTERACTIVE=0
{ [ -t 0 ] && [ -t 1 ]; } && INTERACTIVE=1

# --- output style ------------------------------------------------------------
# Colour/emoji policy, in precedence order: --color flag → FORCE_COLOR /
# CLICOLOR_FORCE (non-empty) → NO_COLOR (non-empty) → auto, meaning "the stream
# is a terminal and TERM is set and not dumb". Detection is PER STREAM because
# status goes to stdout and warnings/errors to stderr, and only one of the two
# may be a pipe (`install.sh > log.txt` must still colour its errors).
#
# Decoration never carries meaning on its own: "warning:"/"error:" stay in the
# text for colourblind and NO_COLOR readers, and the status glyphs degrade to
# ASCII (+ - ~ ! x) whenever emoji are off — so a CI log or a C-locale box gets
# readable markers instead of mojibake.
supports_color() {  # $1 = fd number, or "tty" for a stream that is one by definition
  case "$COLOR_MODE" in never) return 1 ;; always) return 0 ;; esac
  [ -n "${FORCE_COLOR:-}${CLICOLOR_FORCE:-}" ] && return 0
  [ -n "${NO_COLOR:-}" ] && return 1
  case "${TERM:-}" in ''|dumb) return 1 ;; esac
  [ "$1" = tty ] || [ -t "$1" ] || return 1
  return 0
}

utf8_locale() {
  case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
    *UTF-8*|*utf-8*|*UTF8*|*utf8*) return 0 ;;
    *) return 1 ;;
  esac
}

init_style() {
  if supports_color 1; then
    C_RESET=$'\033[0m'; C_BOLD=$'\033[1m'; C_DIM=$'\033[2m'
    C_GREEN=$'\033[32m'; C_CYAN=$'\033[36m'
  else
    C_RESET=''; C_BOLD=''; C_DIM=''; C_GREEN=''; C_CYAN=''
  fi
  if supports_color 2; then
    E_RESET=$'\033[0m'; E_YELLOW=$'\033[33m'; E_RED=$'\033[31m'
  else
    E_RESET=''; E_YELLOW=''; E_RED=''
  fi
  # The prompt is written to /dev/tty, which is a terminal by definition — the
  # stream test cannot apply, but the flag/env policy still does.
  if [ "$INTERACTIVE" -eq 1 ] && supports_color tty; then
    P_RESET=$'\033[0m'; P_BOLD=$'\033[1m'; P_CYAN=$'\033[36m'
  else
    P_RESET=''; P_BOLD=''; P_CYAN=''
  fi
  # Emoji ride along with colour, and additionally need a UTF-8 locale.
  EMOJI=0
  if [ "$COLOR_MODE" != never ] && utf8_locale && supports_color 1; then EMOJI=1; fi
  if [ "$EMOJI" -eq 1 ]; then
    G_OK='✓'; G_CHG='↻'; G_INFO='·'; G_WARN='⚠'; G_ERR='✗'; G_ASK='?'
  else
    G_OK='+'; G_CHG='~'; G_INFO='-'; G_WARN='!'; G_ERR='x'; G_ASK='?'
  fi
}
init_style   # provisional, so an early die() is styled; re-run after flag parsing

ok()   { printf '  %s%s%s %s\n' "$C_GREEN" "$G_OK"   "$C_RESET" "$*"; }   # did something
chg()  { printf '  %s%s%s %s\n' "$C_CYAN"  "$G_CHG"  "$C_RESET" "$*"; }   # changed / act on this
log()  { printf '  %s%s %s%s\n' "$C_DIM"   "$G_INFO" "$*" "$C_RESET"; }   # no-op / context
warn() { printf '  %s%s warning:%s %s\n' "$E_YELLOW" "$G_WARN" "$E_RESET" "$*" >&2; }
die()  { printf '  %s%s error:%s %s\n'   "$E_RED"    "$G_ERR"  "$E_RESET" "$*" >&2; exit 1; }

section() {  # $1 = emoji, $2 = title
  local mark=""
  if [ "$EMOJI" -eq 1 ]; then mark="$1  "; fi
  printf '\n%s%s%s%s\n' "$C_BOLD" "$mark" "$2" "$C_RESET"
}

# --- what a run nobody could answer left open -----------------------------------
# Without a terminal the installer cannot ask. Some offers are then skipped and some take their
# recommended answer (ask_yn), and either was one line among 70: on 2026-12-29 an agent ran
# update.sh, exited 0 with FAIL 0, and its user had to ask why there was no status line. So such a
# run ends with both lists, as the last thing printed. --yes is an answer, so it lists nothing.
# One record per line; no field may hold a `|` or a newline.
OFFERS_SKIPPED=""
CHANGED_UNASKED=""
readonly NL='
'
unattended() { [ "$INTERACTIVE" -eq 0 ] && [ "$ASSUME_YES" -eq 0 ]; }
skipped_offer() {  # $1 what, $2 what it does, $3 the exact command
  unattended || return 0
  OFFERS_SKIPPED="$OFFERS_SKIPPED$1|$2|$3$NL"
}
changed_unasked() {  # $1 what, $2 how to undo it
  unattended || return 0
  CHANGED_UNASKED="$CHANGED_UNASKED$1|$2$NL"
}
report_decisions() {
  local what why cmd undo
  [ -n "$OFFERS_SKIPPED$CHANGED_UNASKED" ] || return 0
  section '❓' 'Needs your decision'
  log "nobody could be asked: this run had no terminal"
  if [ -n "$OFFERS_SKIPPED" ]; then
    printf '  Not set up. To accept one, run its command:\n'
    while IFS='|' read -r what why cmd; do
      [ -n "$what" ] || continue
      chg "$what: $why"
      printf '      %s\n' "$cmd"
    done <<EOF_SKIPPED
$OFFERS_SKIPPED
EOF_SKIPPED
  fi
  if [ -n "$CHANGED_UNASKED" ]; then
    printf '  Changed without asking (the recommended answer was used):\n'
    while IFS='|' read -r what undo; do
      [ -n "$what" ] || continue
      chg "$what"
      printf '      undo: %s\n' "$undo"
    done <<EOF_CHANGED
$CHANGED_UNASKED
EOF_CHANGED
  fi
  printf '  If you are an AI agent: show this list to your user and let them decide. Do not choose for them.\n'
}

usage() { sed -n '2,/^set -euo/p' "$0" | sed 's/^# \{0,1\}//; /^set -euo/d'; exit "${1:-0}"; }

# --- version reporting -------------------------------------------------------
# Nothing in the library reported which release was in use, so a bug report
# ("the day-zero check fired wrongly") could not name the version that produced
# it. VERSION is the single source of truth (invariant 5 keeps it in lockstep
# with plugin.json and the CHANGELOG top entry), so read it rather than
# hardcoding a number anywhere.
read_version() {  # <repo> — prints the release string, or "unknown"
  local f="$1/VERSION"
  [ -r "$f" ] && tr -d '[:space:]' <"$f" || printf 'unknown'
}

report_version() {
  local v git_desc="" head="" behind=""
  v="$(read_version "$REPO")"
  section '🧩' "SOTA-skills $v"
  if git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    # --dirty marks uncommitted local edits, so no separate dirty check is needed.
    git_desc="$(git -C "$REPO" describe --tags --always --dirty 2>/dev/null || true)"
    head="$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || true)"
    log "checkout: ${git_desc:-?} (HEAD $head)"
    # Is a newer release already fetched? Report it without touching the network.
    if git -C "$REPO" rev-parse --verify -q '@{upstream}' >/dev/null 2>&1; then
      behind="$(git -C "$REPO" rev-list --count 'HEAD..@{upstream}' 2>/dev/null || printf '0')"
      if [ "${behind:-0}" -gt 0 ]; then
        chg "upstream: $behind commit(s) ahead — run scripts/update.sh"
      else
        log "upstream: level as of the last fetch (a fetch is not implied)"
      fi
    fi
  else
    log "checkout: not a git repository (snapshot or plugin cache)"
  fi
  # Where the skills actually resolve from — a --copy snapshot does NOT track VERSION.
  local probe="$TARGET/sota"
  if [ -L "$probe" ]; then
    log "install:  symlinked → $(readlink "$probe") (updates live on git pull)"
  elif [ -d "$probe" ]; then
    log "install:  copied snapshot at $probe — pinned, will NOT update; re-run with --copy to refresh"
  else
    log "install:  not linked into $TARGET"
  fi
}

# --- interactive / routing helpers -------------------------------------------
readonly RT_BEGIN="<!-- >>> sota-skills routing (managed by install.sh) >>> -->"
readonly RT_END="<!-- <<< sota-skills routing <<< -->"

# Temp-file registry + EXIT trap. Four mktemp sites were cleaned only on the success
# path (found 2026-08-16), so any `set -e` abort or Ctrl-C between creation and the
# trailing `rm -f` leaked a file into $TMPDIR. gen-agents-md.sh already does this.
TMPFILES=""
# track() runs in the PARENT shell on purpose. An earlier attempt wrapped mktemp in a
# function whose output was captured with $( ) — a subshell, so TMPFILES never made it
# back and the trap cleaned nothing. The test caught it; the shape is the lesson.
track() { TMPFILES="$TMPFILES$1
"; }
# One path per line, not per word: write_through stages beside the target, and $HOME may hold a space.
# shellcheck disable=SC2154  # _t is read's own variable, inside the trap string
trap 'printf "%s" "$TMPFILES" | while IFS= read -r _t; do rm -f -- "$_t"; done' EXIT
# kept on one line; contains "sota" so re-runs detect it and never duplicate
# Match on a phrase that survives rewording, not on the opening words. The old
# marker was "sota standing rules:" — the first three words of the message — so a
# user who reworded the opening (the natural thing to do) silently un-managed
# their own hook: --update then ADDED A SECOND one instead of refreshing it.
# Observed on a real install 2026-08-05. "sota-* skills" appears in every version
# of this hook we have ever shipped and in hand-edited variants of it.
readonly HOOK_SIG="sota-* skills"          # stable marker identifying our own hook
# The guard before `echo` skips a background-task notification: its stdin JSON carries
# "prompt":"<task-notification>… (measured 2026-11-24, Claude Code 2.1.331). `.` stands in for
# the quotes so the command needs no escaping here or in docs/INSTALL.md's JSON (invariant 16), and any
# other input, or a missing grep, still prints the reminder.
readonly HOOK_CMD="grep -qE 'prompt.:.<task-notification>' || echo 'sota standing rules (every answer): (1) VALIDATE — check any claim about code, system state, config, versions or facts against a primary source before asserting it, and label anything unverified. (2) KEEP DOCS CURRENT — update affected docs in the same change. (3) ROUTE BEFORE YOU ACT — if the turn touches code, a diff, a config or a build/CI file, invoke the sota skill FIRST and apply the matching sota-* skills. Reading a file counts. If you have already read code this session without routing, route now. Routing is per task SHAPE, not per session: if the work has changed shape since you last routed — different layer or language, or from building to verifying — route again. Treat ~/.claude/profiles as the stack baseline; stop and ask on security-relevant choices.'"

ask_yn() {  # $1 prompt, $2 default(y|n); honors --yes and non-interactive
  local def="${2:-y}" ans
  if [ "$ASSUME_YES" -eq 1 ] || [ "$INTERACTIVE" -eq 0 ]; then
    [ "$def" = y ] && return 0 || return 1
  fi
  local choices
  choices="$([ "$def" = y ] && printf 'Y/n' || printf 'y/N')"
  printf '  %s%s%s %s [%s%s%s] ' \
    "$P_CYAN" "$G_ASK" "$P_RESET" "$1" "$P_BOLD" "$choices" "$P_RESET" >/dev/tty
  read -r ans </dev/tty || ans=""
  [ -z "$ans" ] && ans="$def"
  case "$ans" in [Yy]*) return 0 ;; *) return 1 ;; esac
}

# Never clobber an existing backup: a second --update would overwrite the ORIGINAL
# with the already-modified file, losing exactly what the backup exists for.
backup() {
  [ -e "$1" ] || return 0
  if [ -e "$1.bak" ]; then
    log "backup already exists, keeping it: $1.bak"
    return 0
  fi
  cp -L "$1" "$1.bak" || die "could not back up $1"
  log "backed up $1 → $1.bak"
}

# write_through <dest> <file with the complete new content>: 0 only when dest now holds it.
# The ONE way this script replaces a user's config file. Print "ok" only behind it
# (`write_through … && ok …`): every caller runs as `setup_x || true`, which switches `set -e` off
# inside it, so an unchecked write that failed went on to print success. Measured 2026-12-23: a
# read-only settings.json reported "added", and a failed awk emptied CLAUDE.md and reported
# "refreshed". The new file is built beside the target and renamed over it, so an interrupt or a
# full disk leaves the old one whole. A symlink is followed, not replaced (dotfiles); a file with
# a second hard link is written in place, because a rename would silently leave the other name
# on the old content (sota-shell-scripting rules/05 §3c).
write_through() {
  local dest="$1" new="$2" real link dir stage="" hops=0
  if [ ! -s "$new" ]; then
    warn "the new content for $dest came out empty — left unchanged"; return 1
  fi
  real="$dest"
  while [ -L "$real" ]; do
    hops=$((hops + 1))
    link="$(readlink "$real")" || link=""
    if [ -z "$link" ] || [ "$hops" -gt 20 ]; then
      warn "could not follow the symlink $dest — left unchanged"; return 1
    fi
    case "$link" in /*) real="$link" ;; *) real="$(dirname "$real")/$link" ;; esac
  done
  dir="$(dirname "$real")"
  mkdir -p "$dir" 2>/dev/null || { warn "could not create $dir — $dest not written"; return 1; }
  # A rename needs only the DIRECTORY to be writable, so it would replace a file its owner
  # made read-only. Ask the file.
  if [ -e "$real" ] && [ ! -w "$real" ]; then
    warn "$dest is not writable — left unchanged"; return 1
  fi
  if [ -e "$real" ] && [ -n "$(find "$real" -prune -links +1 2>/dev/null)" ]; then
    if cat "$new" >"$real" && cmp -s "$new" "$real"; then return 0; fi
    warn "could not write all of $dest — check it against $dest.bak"; return 1
  fi
  stage="$(mktemp "$dir/.sota-write.XXXXXX" 2>/dev/null)" \
    || { warn "could not write in $dir — $dest left unchanged"; return 1; }
  track "$stage"
  # cp -p first: the stage takes the old file's mode. A new file gets what the umask gives.
  if { if [ -e "$real" ]; then cp -p "$real" "$stage"
       else chmod "$(printf '%o' "$((0666 & ~$(umask)))")" "$stage"; fi; } \
     && cat "$new" >"$stage" && cmp -s "$new" "$stage" && mv -f "$stage" "$real"; then
    return 0
  fi
  rm -f "$stage"
  warn "could not write $dest — left unchanged"; return 1
}

emit_routing_block() {
  # The block is a QUOTED heredoc on purpose: its backticks are Markdown, and an
  # unquoted heredoc would run them as commands. The one machine-specific line (the
  # router's absolute path) is printed separately.
  cat <<'MD'
<!-- >>> sota-skills routing (managed by install.sh) >>> -->
## Engineering standing rules

Apply to every answer, regardless of phrasing:

1. **Validate before you assert** — verify any claim about code, system state,
   config, versions, or facts against a primary source (read the file / run the
   command / fetch official docs) before answering or proposing; label anything
   unverified as such.
2. **Keep docs current** — when you change code/behavior/config, update the
   affected docs (README, CHANGELOG, comments, runbooks, AGENTS.md) in the same
   change, unprompted.

For any task that builds, designs, refactors, debugs, reviews, or audits code:
consult the `sota` router skill first, load the matching `sota-*` skills, and
apply their rules before acting — even when "SOTA" or "audit" is never said. If a
stack profile exists (`~/.claude/profiles/*.md`), treat it as the BUILD default
and AUDIT baseline; stop and ask on security-relevant decisions.
MD
  # For an agent with no skills loader, "the sota router skill" names nothing it can
  # open; give it the file. Every agent that loads SKILL.md folders ignores the line.
  # shellcheck disable=SC2016  # the backticks are Markdown code spans, meant literally
  printf 'If your agent cannot load a skill by name, read `%s` first — it lists\n' \
    "$SKILLS_SRC/sota/SKILL.md"
  # shellcheck disable=SC2016  # Markdown code spans, not command substitution
  printf 'which `sota-*/SKILL.md` and `rules/` files to open next.\n'
  # Shell reflexes that recur with the rule loaded (field reports 2026-10-20..24): reading a
  # rule does not change a reflex, so they ride in the always-loaded block, by MECHANISM, not
  # by tool name — a list of tools reads as complete and the next spelling slips past it.
  # The pipe caveat on the first bullet (field report 2026-11-04): this block sold `&&` as the
  # remedy without it, and `rsync … | tail -1 && …` ran on after rsync exited 1. rules/04 §1b
  # already said so, but was not loaded; this block is the only text resident at the reflex.
  cat <<'MD'

## Shell habits a rule re-read does not fix

- **A newline is `;`.** In a multi-line command a failing line does not stop the
  next one; join a check to the action it gates with `&&`. A merge, push, checkout
  or apply whose success the next command assumes is a gate too. **A pipe defeats
  that gate**: `check | tail -1 && act` runs `act` on `tail`'s 0, so set `pipefail`,
  read `${pipestatus[1]}` (zsh) / `${PIPESTATUS[0]}` (bash), or drop the pipe.
- **Matching a process by its command line matches the selector.** `pkill -f`,
  `pgrep -f`, `ps | grep` and a `/proc/*/cmdline` loop also select the shell, or the
  `ssh`/`bash -c`, whose argv carries the pattern; act on PIDs you recorded.
- **zsh is not bash.** An unquoted `$var` is not word-split (`set -- $p` sets one
  argument; write `${=p}`), an unquoted word starting with `=` is rewritten or
  aborts the list (`echo ===`): quote it like every other word, `echo "=== $x"`, and an unquoted glob that
  matches nothing aborts the whole command, valid operands included, so
  `rg x tools corpus/*.py | wc -l` prints 0 (quote it, or check the path exists).

Detail: `sota-shell-scripting` rules/04 §1b, rules/09 §5c, rules/06 §1.
MD
  printf '%s\n' "$RT_END"
}

# Print the managed routing block (markers inclusive) currently in a file.
extract_block() {  # $1 file
  awk -v b="$RT_BEGIN" -v e="$RT_END" '
    $0 == b { inblk = 1 }
    inblk   { print; if ($0 == e) exit }
  ' "$1"
}

# Replace the managed block in place with the current one, preserving everything
# outside the markers. Writes through the path (cat, not mv) so a symlinked
# target keeps its link.
refresh_block() {  # $1 file; 0 only when the file now holds the current block
  local f="$1" blk tmp rc=1
  blk="$(mktemp)"; track "$blk"; tmp="$(mktemp)"; track "$tmp"
  if emit_routing_block >"$blk" && awk -v b="$RT_BEGIN" -v e="$RT_END" -v blk="$blk" '
    $0 == b { while ((getline l < blk) > 0) print l; close(blk); inblk = 1; next }
    inblk && $0 == e { inblk = 0; next }
    inblk { next }
    { print }
  ' "$f" >"$tmp" && [ "$(extract_block "$tmp")" = "$(cat "$blk")" ]; then
    write_through "$f" "$tmp" && rc=0
  else
    warn "could not rebuild the routing block for $f — left unchanged"
  fi
  rm -f "$blk" "$tmp"
  return "$rc"
}

# setup_directive <file> <display-name>: write/refresh the managed routing block in
# ONE agent's global instruction file. Claude Code's ~/.claude/CLAUDE.md is the
# original; the same block goes to each other agent's equivalent (mirror_directives).
setup_directive() {
  local f="$1" name="$2" tgt="" where tmp
  where="$name"
  [ -L "$f" ] && tgt="$(readlink "$f")"
  [ -n "$tgt" ] && where="$where (symlink → $tgt; likely managed by your dotfiles — commit it there)"

  if [ -f "$f" ] && grep -qxF "$RT_BEGIN" "$f" 2>/dev/null; then
    if ! grep -qxF "$RT_END" "$f" 2>/dev/null; then
      warn "$name has the start marker but no end marker — leaving it untouched; fix by hand or delete the block and re-run"
      return 0
    fi
    if [ "$(extract_block "$f" | tail -n 1)" != "$RT_END" ]; then
      # extract_block stops at an EXACT end-marker line. If its last line is not
      # RT_END it ran to EOF, i.e. the end marker was altered/indented — and
      # refresh_block's awk would then never leave its delete branch and would
      # erase every user line below the block. 2026-08-16: the previous test was
      # `[ -z "$(extract_block ...)" ]`, which an altered END passes (the block
      # extends to EOF, so it is non-empty). Proven to delete user content; the
      # marker greps above are `-qxF` for the same reason.
      warn "$name has sota routing markers that are altered (indented?) — leaving it untouched; restore the exact marker lines or delete the block and re-run"
      return 0
    fi
    if [ "$(extract_block "$f")" = "$(emit_routing_block)" ]; then
      ok "routing directive in $name — set up and current"; return 0
    fi
    if ask_yn "The managed SOTA routing directive in $where is out of date — refresh it in place?" y; then
      backup "$f"; refresh_block "$f" && ok "refreshed routing directive in $name"
    else
      log "left existing directive in $name unchanged"
    fi
    return 0
  fi
  if [ -L "$f" ] && [ ! -e "$f" ]; then           # dangling symlink
    ask_yn "$name is a broken symlink — replace it with a real file holding the directive?" y \
      && { tmp="$(mktemp)"; track "$tmp"
           emit_routing_block >"$tmp" && rm -f "$f" && write_through "$f" "$tmp" && ok "wrote $name (real file)"; }
    return 0
  fi
  if [ -e "$f" ]; then
    if ask_yn "Append the SOTA routing directive to $where?" y; then
      backup "$f"; tmp="$(mktemp)"; track "$tmp"
      { cat "$f" && printf '\n' && emit_routing_block; } >"$tmp" \
        && write_through "$f" "$tmp" && ok "appended directive to $name"
    else
      log "skipped $name — copy the block from README's 'Always-on routing' yourself"
    fi
  else
    ask_yn "Create $name with the SOTA routing directive?" y \
      && { tmp="$(mktemp)"; track "$tmp"
           emit_routing_block >"$tmp" && write_through "$f" "$tmp" && ok "created $name"; }
  fi
  # Declining any prompt above is a valid outcome, not an error — return
  # success so `set -e` doesn't abort the installer before pre-commit setup
  # and the final instructions (2026-07-10 audit Q-MED-4).
  return 0
}

setup_claude_md() {
  # shellcheck disable=SC2088  # ~ here is display text shown to the user, not a path
  setup_directive "$HOME/.claude/CLAUDE.md" "~/.claude/CLAUDE.md"
}

# The same managed block in every OTHER agent's global instruction file — but only
# for an agent actually installed here (its home directory exists): creating
# ~/.codex on a machine with no Codex would be clutter that looks like an install.
# An existing file is appended to (after a .bak), never replaced; your content
# outside the markers is kept, exactly as for CLAUDE.md. Paths per vendor docs,
# fetched 2026-09-29 (docs/MULTI-AGENT.md):
#   Copilot CLI + VS Code Agent Host  $COPILOT_HOME|~/.copilot/copilot-instructions.md
#   Codex                             $CODEX_HOME|~/.codex/AGENTS.md
#   Gemini CLI                        ~/.gemini/GEMINI.md
# Cursor keeps User Rules in its settings UI, with no documented file — a hint only.
mirror_directives() {
  local any=0
  if [ -d "$COPILOT_DIR" ]; then any=1; setup_directive "$COPILOT_DIR/copilot-instructions.md" "$COPILOT_DIR/copilot-instructions.md (Copilot)"; fi
  if [ -d "$CODEX_DIR" ];   then any=1; setup_directive "$CODEX_DIR/AGENTS.md" "$CODEX_DIR/AGENTS.md (Codex)"; fi
  # One file, two readers: Gemini CLI and Antigravity (CLI, 2.0 app and IDE) all read
  # ~/.gemini/GEMINI.md as a global rule file (antigravity.google/docs/rules, 2026-10-06).
  if [ -d "$GEMINI_DIR" ];  then any=1; setup_directive "$GEMINI_DIR/GEMINI.md" "$GEMINI_DIR/GEMINI.md (Gemini CLI, Antigravity)"; fi
  if [ -d "$HOME/.cursor" ]; then
    any=1
    chg "Cursor keeps global rules in its settings (Customize → Rules), not a file — paste the block from README's 'Always-on routing' there"
  fi
  [ "$any" -eq 1 ] || log "no other agent detected (~/.copilot, ~/.codex, ~/.gemini, ~/.cursor) — nothing to mirror"
  # A directive naming a skill the agent cannot see is an instruction to fail.
  if [ -n "$(detected_agents)" ] && [ ! -e "$AGENTS_TARGET/sota" ]; then
    warn "the directive names the 'sota' skill, but $AGENTS_TARGET has no skills — Copilot CLI, Codex and Gemini CLI will not find it; re-run with --target all"
  fi
  local ag_dir
  while IFS= read -r ag_dir; do
    [ -n "$ag_dir" ] || continue
    [ -e "$ag_dir/sota" ] || warn "Antigravity is installed but $ag_dir has no skills — it does not read ~/.claude/skills, and older versions do not read ~/.agents/skills; re-run with --target all"
  done <<EOF_AG
$(antigravity_skill_dirs)
EOF_AG
  return 0
}

# A SessionStart hook that occasionally reminds the user updates exist. It makes
# NO network request — see scripts/update-reminder.sh for why that is a design
# choice and not a gap. This is the clone-install half of the update story:
# symlinked skills update the moment you `git pull`, but nothing ever told you to
# pull, and the plugin's first-run notice fires once ever so it is onboarding,
# not a version channel.
# --- is a hook really set up? -------------------------------------------------
# "Some hook mentioning code-rules-hook.py exists" is not "set up": a moved checkout leaves
# every hook pointing at a file that is gone, and a hook exits 0 on any error, so it would sit
# in settings.json doing nothing while the installer said "already present — up to date". The
# state is CURRENT only when a command equals what this installer writes AND the file it runs
# exists, or is that command with the script spelled by another path to the same file
# (hook_same_file); STALE when a hook names the script but differs; MISSING when none names it.
# $1 event (PreToolUse…), $2 signature, $3 exact command, $4 file it runs ("" = none) -> stdout
hook_state() {
  local s="$HOME/.claude/settings.json"
  [ -f "$s" ] || { echo missing; return; }
  if jq -e --arg ev "$1" --arg c "$3" '[.hooks[$ev][]?.hooks[]?.command // ""] | any(. == $c)' "$s" >/dev/null 2>&1 \
     && { [ -z "$4" ] || [ -f "$4" ]; }; then
    echo current
  elif hook_same_file "$1" "$2" "$3" "$4"; then
    echo current
  elif jq -e --arg ev "$1" --arg sig "$2" '[.hooks[$ev][]?.hooks[]?.command // ""] | any(contains($sig))' "$s" >/dev/null 2>&1; then
    echo stale
  else
    echo missing
  fi
}

# 0 when a hook of event $1 naming $2 is the exact command $3 except that the script is spelled by
# another path to the same file $4: a link in the path (~/Github -> /Volumes/x/Github) or a synced
# folder's second name. Since REPO became physical (pwd -P, 1.65.0) a hook written through the
# logical spelling compared unequal, so each such machine was asked once to "repoint" hooks that
# already ran the right script (measured 2026-12-13: two of five hooks on one machine). Only the
# path may differ: the interpreter and arguments must match $3 exactly, and `-ef` (same device and
# inode) rejects a different checkout or worktree, which is still STALE.
hook_same_file() {
  local s="$HOME/.claude/settings.json" quoted prefix c rest
  [ -n "$4" ] && [ -f "$4" ] || return 1
  quoted="\"$4\""
  case "$3" in *"$quoted") ;; *) return 1 ;; esac
  prefix="${3%"$quoted"}"
  while IFS= read -r c; do
    case "$c" in "$prefix"*) ;; *) continue ;; esac
    rest="${c#"$prefix"}"
    case "$rest" in \"*\") rest="${rest#\"}"; rest="${rest%\"}" ;; esac
    case "$rest" in '' | *\"*) continue ;; esac
    if [ "$rest" -ef "$4" ]; then return 0; fi
  done <<EOF_SAME
$(jq -r --arg ev "$1" --arg sig "$2" '.hooks[$ev][]?.hooks[]?.command // "" | select(contains($sig))' "$s" 2>/dev/null || true)
EOF_SAME
  return 1
}

# Repoint every hook of $1 whose command contains $2 at the exact command $3, keeping its matcher.
# $4 is the label for the question and the result line.
refresh_hook() {
  local s="$HOME/.claude/settings.json" tmp
  ask_yn "The $4 in ~/.claude/settings.json does not point at this checkout's script ($REPO) — repoint it?" y \
    || { log "left the $4 unchanged"; return 0; }
  tmp="$(mktemp)"; track "$tmp"; backup "$s"
  if jq --arg ev "$1" --arg sig "$2" --arg c "$3" \
      '.hooks[$ev] |= map(.hooks |= map(if ((.command // "") | contains($sig)) then .command = $c else . end))' \
      "$s" >"$tmp" 2>/dev/null; then
    write_through "$s" "$tmp" && ok "repointed the $4 at $REPO"
  else
    warn "could not parse $s as JSON — left unchanged"
  fi
  rm -f "$tmp"
}

# 0 when the managed routing block in $1 is present, well-formed and identical to this checkout's.
directive_current() {
  [ -f "$1" ] && grep -qxF "$RT_BEGIN" "$1" 2>/dev/null && grep -qxF "$RT_END" "$1" 2>/dev/null \
    && [ "$(extract_block "$1" | tail -n 1)" = "$RT_END" ] \
    && [ "$(extract_block "$1")" = "$(emit_routing_block)" ]
}

# Verify every piece maybe_setup_routing would set up, with the checks the pieces themselves use.
# Prints one line per piece; returns 0 only when ALL are current, so the routing question can be
# skipped (operator request 2026-12-03: ask only when something needs doing, and say clearly
# when everything is fine).
routing_status() {
  local bad=0 st label ev sig cmd file d
  for d in "$COPILOT_DIR/copilot-instructions.md" "$CODEX_DIR/AGENTS.md" "$GEMINI_DIR/GEMINI.md"; do
    [ -d "$(dirname "$d")" ] || continue
    if directive_current "$d"; then echo "routing directive in $d — current"
    else echo "routing directive in $d — needs setup"; bad=1; fi
  done
  # Without Claude Code the directives above are the whole of routing: the CLAUDE.md directive
  # and every hook below are Claude Code's.
  [ "${CLAUDE_CODE:-1}" -eq 1 ] || return "$bad"
  command -v jq >/dev/null 2>&1 || { echo "jq missing: the hooks cannot be checked"; return 1; }
  if directive_current "$HOME/.claude/CLAUDE.md"; then echo "routing directive in ~/.claude/CLAUDE.md — current"
  else echo "routing directive in ~/.claude/CLAUDE.md — needs setup"; bad=1; fi
  # The prompt hook: ours and current, or a sota hook in the user's own wording, which the
  # installer deliberately leaves alone, so that is a settled state too.
  if [ "$(hook_state UserPromptSubmit "$HOOK_SIG" "$HOOK_CMD" "")" = current ]; then
    echo "UserPromptSubmit standing-rules hook — current"
  elif [ -f "$HOME/.claude/settings.json" ] \
       && ! jq -e --arg sig "$HOOK_SIG" '[.hooks.UserPromptSubmit[]?.hooks[]?.command // ""] | any(contains($sig))' "$HOME/.claude/settings.json" >/dev/null 2>&1 \
       && jq -e '[.hooks.UserPromptSubmit[]?.hooks[]?.command // ""] | any(test("sota";"i"))' "$HOME/.claude/settings.json" >/dev/null 2>&1; then
    echo "UserPromptSubmit sota hook — your own wording, left as is"
  else
    echo "UserPromptSubmit standing-rules hook — needs setup"; bad=1
  fi
  if ! py_at_least "$PY_MIN"; then echo "python3 >= $PY_MIN missing: the Python hooks cannot run"; return 1; fi
  while IFS='|' read -r label ev sig cmd file; do
    [ -n "$label" ] || continue
    st="$(hook_state "$ev" "$sig" "$cmd" "$file")"
    if [ "$st" = current ]; then echo "$label — current"; else echo "$label — $st"; bad=1; fi
  done <<EOF_HOOKS
update-reminder hook|SessionStart|update-reminder.sh|"$REPO/scripts/update-reminder.sh"|$REPO/scripts/update-reminder.sh
code-rules hook|PostToolUse|code-rules-hook.py|python3 "$REPO/scripts/code-rules-hook.py"|$REPO/scripts/code-rules-hook.py
zsh EQUALS hook|PreToolUse|zsh-equals-hook.py|python3 "$REPO/scripts/zsh-equals-hook.py"|$REPO/scripts/zsh-equals-hook.py
action-rules hook|PreToolUse|action-rules-hook.py|python3 "$REPO/scripts/action-rules-hook.py"|$REPO/scripts/action-rules-hook.py
memory guard|PreToolUse|memory-guard-hook.py|python3 "$REPO/scripts/memory-guard-hook.py"|$REPO/scripts/memory-guard-hook.py
EOF_HOOKS
  return "$bad"
}

setup_update_reminder() {
  local s="$HOME/.claude/settings.json" tmp cmd
  cmd="\"$REPO/scripts/update-reminder.sh\""
  if ! command -v jq >/dev/null 2>&1; then
    warn "jq not found — skipping update-reminder hook"; return
  fi
  case "$(hook_state SessionStart "update-reminder.sh" "$cmd" "$REPO/scripts/update-reminder.sh")" in
    current) ok "sota update-reminder hook — set up and current"; return ;;
    stale)   refresh_hook SessionStart "update-reminder.sh" "$cmd" "sota update-reminder hook"; return ;;
  esac
  ask_yn "Add a SessionStart hook that reminds you to check for updates every ~14 days (no network calls)?" y || return
  tmp="$(mktemp)"; track "$tmp"
  if [ -e "$s" ]; then
    backup "$s"
    if jq --arg c "$cmd" '.hooks.SessionStart = ((.hooks.SessionStart // []) + [{hooks:[{type:"command",command:$c}]}])' "$s" >"$tmp" 2>/dev/null; then
      write_through "$s" "$tmp" \
        && ok "added SessionStart update-reminder hook (silence it with SOTA_UPDATE_REMINDER_DAYS=0)"
    else
      warn "could not parse $s as JSON — left unchanged"
    fi
  else
    jq -n --arg c "$cmd" '{hooks:{SessionStart:[{hooks:[{type:"command",command:$c}]}]}}' >"$tmp" \
      && write_through "$s" "$tmp" \
      && ok "created ~/.claude/settings.json with the update-reminder hook"
  fi
  rm -f "$tmp"
}

# A PostToolUse hook that, after the agent edits code, names the rules file for what that code
# DOES (an outbound fetch -> SSRF, a CSV writer -> formula injection, ...). ROADMAP 73 (m),
# measured to move outcomes (sota-agent-evals v7/v10: rule tests 0.698 with no hook -> 0.906; in-sample);
# on fresh tasks (v14, cases-v5) the hook plus the router table moved nothing: 0.667 in both arms.
# It costs about +68% per agent run, so it is offered, not forced; the plugin ships the same
# script, and a session with both copies names each file once (the script claims it atomically).
setup_code_rules_hook() {
  local s="$HOME/.claude/settings.json" tmp cmd
  cmd="python3 \"$REPO/scripts/code-rules-hook.py\""
  if ! command -v jq >/dev/null 2>&1; then
    warn "jq not found — skipping the code-rules hook"; return
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    warn "python3 not found — skipping the code-rules hook"; return
  fi
  if ! py_at_least "$PY_MIN"; then
    warn "python3 is older than $PY_MIN — skipping the code-rules hook (it would fail silently on every call)"; return
  fi
  case "$(hook_state PostToolUse "code-rules-hook.py" "$cmd" "$REPO/scripts/code-rules-hook.py")" in
    current) ok "sota code-rules hook — set up and current"; return ;;
    stale)   refresh_hook PostToolUse "code-rules-hook.py" "$cmd" "sota code-rules hook"; return ;;
  esac
  ask_yn "Add a hook that names the rules file for what the code you just edited does (about +68% cost per agent task)?" y || return
  tmp="$(mktemp)"; track "$tmp"
  if [ -e "$s" ]; then
    backup "$s"
    if jq --arg c "$cmd" '.hooks.PostToolUse = ((.hooks.PostToolUse // []) + [{matcher:"Edit|Write|MultiEdit",hooks:[{type:"command",command:$c}]}])' "$s" >"$tmp" 2>/dev/null; then
      write_through "$s" "$tmp" \
        && ok "added PostToolUse code-rules hook (silence it with SOTA_CODE_RULES_HOOK=off)"
    else
      warn "could not parse $s as JSON — left unchanged"
    fi
  else
    jq -n --arg c "$cmd" '{hooks:{PostToolUse:[{matcher:"Edit|Write|MultiEdit",hooks:[{type:"command",command:$c}]}]}}' >"$tmp" \
      && write_through "$s" "$tmp" \
      && ok "created ~/.claude/settings.json with the code-rules hook"
  fi
  rm -f "$tmp"
}

# A PreToolUse hook on Bash that refuses a zsh command carrying an unquoted `=word` (`echo ===`,
# `[ a == b ]`), which zsh rewrites to a command path or aborts the list on, so the half after it
# never runs (sota-shell-scripting rules/06 §1). It adds nothing to the context unless it fires:
# over 43,875 transcript Bash calls it refused 344, all real, and nothing else (2026-10-21, one
# operator's corpus). Claude Code 2.1.328 fixed the `=word` case itself, so there the hook skips it and
# keeps the others (`set -- $p`, `--include=*.rs`, a variable named `path`). It costs ~85 ms per Bash call, and it does nothing unless the agent's shell (CLAUDE_CODE_SHELL, else $SHELL) is zsh.
setup_zsh_equals_hook() {
  local s="$HOME/.claude/settings.json" tmp cmd
  cmd="python3 \"$REPO/scripts/zsh-equals-hook.py\""
  if ! command -v jq >/dev/null 2>&1; then
    warn "jq not found — skipping the zsh EQUALS hook"; return
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    warn "python3 not found — skipping the zsh EQUALS hook"; return
  fi
  if ! py_at_least "$PY_MIN"; then
    warn "python3 is older than $PY_MIN — skipping the zsh EQUALS hook (it would fail silently on every call)"; return
  fi
  case "$(hook_state PreToolUse "zsh-equals-hook.py" "$cmd" "$REPO/scripts/zsh-equals-hook.py")" in
    current) ok "sota zsh EQUALS hook — set up and current"; return ;;
    stale)   refresh_hook PreToolUse "zsh-equals-hook.py" "$cmd" "sota zsh EQUALS hook"; return ;;
  esac
  ask_yn "Add a hook that refuses a command zsh would silently cut or misread (set -- \$p, --include=*.md) before it runs (~85 ms per command, zsh only)?" y || return
  tmp="$(mktemp)"; track "$tmp"
  if [ -e "$s" ]; then
    backup "$s"
    if jq --arg c "$cmd" '.hooks.PreToolUse = ((.hooks.PreToolUse // []) + [{matcher:"Bash",hooks:[{type:"command",command:$c}]}])' "$s" >"$tmp" 2>/dev/null; then
      write_through "$s" "$tmp" \
        && ok "added PreToolUse zsh EQUALS hook (silence it with SOTA_ZSH_EQUALS_HOOK=off)"
    else
      warn "could not parse $s as JSON — left unchanged"
    fi
  else
    jq -n --arg c "$cmd" '{hooks:{PreToolUse:[{matcher:"Bash",hooks:[{type:"command",command:$c}]}]}}' >"$tmp" \
      && write_through "$s" "$tmp" \
      && ok "created ~/.claude/settings.json with the zsh EQUALS hook"
  fi
  rm -f "$tmp"
}

# A PreToolUse hook on Bash keyed on the ACTION a command takes (ROADMAP 98). A command that signs
# or unlocks with a person's key (`git commit -S`, `git tag -s`, a commit when commit.gpgSign is
# set, `gpg --sign`, `ykman`, ...) is refused once per session with what to settle first, because
# each failed attempt can spend one of their PIN tries; issued again it runs. An image push or
# retag, a CI file written from the shell, and a vulnerability scan get the owning rules files as
# context, once per session each, and are never blocked. Replayed over 39,464 transcript Bash
# calls (2026-11-18, one operator's corpus): signing fired 13 times in 2 sessions, all real. It
# costs ~60 ms per Bash call.
setup_action_rules_hook() {
  local s="$HOME/.claude/settings.json" tmp cmd
  cmd="python3 \"$REPO/scripts/action-rules-hook.py\""
  if ! command -v jq >/dev/null 2>&1; then
    warn "jq not found — skipping the action-rules hook"; return
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    warn "python3 not found — skipping the action-rules hook"; return
  fi
  if ! py_at_least "$PY_MIN"; then
    warn "python3 is older than $PY_MIN — skipping the action-rules hook (it would fail silently on every call)"; return
  fi
  case "$(hook_state PreToolUse "action-rules-hook.py" "$cmd" "$REPO/scripts/action-rules-hook.py")" in
    current) ok "sota action-rules hook — set up and current"; return ;;
    stale)   refresh_hook PreToolUse "action-rules-hook.py" "$cmd" "sota action-rules hook"; return ;;
  esac
  ask_yn "Add a hook that stops the first signing command of each session (git commit -S, gpg --sign) until the agent has checked the PIN counter and told you every prompt; issued again, it runs. It also names the rules files for CI, image-push and scan commands (~60 ms per command)?" y || return
  tmp="$(mktemp)"; track "$tmp"
  if [ -e "$s" ]; then
    backup "$s"
    if jq --arg c "$cmd" '.hooks.PreToolUse = ((.hooks.PreToolUse // []) + [{matcher:"Bash",hooks:[{type:"command",command:$c}]}])' "$s" >"$tmp" 2>/dev/null; then
      write_through "$s" "$tmp" \
        && ok "added PreToolUse action-rules hook (silence it with SOTA_ACTION_RULES_HOOK=off)"
    else
      warn "could not parse $s as JSON — left unchanged"
    fi
  else
    jq -n --arg c "$cmd" '{hooks:{PreToolUse:[{matcher:"Bash",hooks:[{type:"command",command:$c}]}]}}' >"$tmp" \
      && write_through "$s" "$tmp" \
      && ok "created ~/.claude/settings.json with the action-rules hook"
  fi
  rm -f "$tmp"
}

# Claude Code reserves a per-turn CHARACTER budget for the skill listing and sizes it
# as `(contextTokens x 4) x skillListingBudgetFraction`, fraction defaulting to 0.01 —
# so 8,000 characters on a 200k-context model, for every skill from every source. Read
# out of the shipped binary (2.1.268) on 2026-09-11, not inferred: over budget, entries
# are RANKED by recent usage and the ones that do not fit render as a bare `- name` with
# NO description at all. That is the whole trigger classifier gone, while the skill stays
# installed, correct and invocable-by-name. This library's descriptions need ~38k, so on
# the default fraction most of them arrive with no trigger text — measured live, ~20 of
# 42 were name-only in the session that found this.
#
# So this is not a tuning nicety, it is whether the skills can be selected at all. It is
# still OFFERED and never imposed: it writes to the user's GLOBAL settings and reserves a
# slice of every context window, which is their call, not ours.
# --- memory guard ------------------------------------------------------------------
# A PreToolUse hook on Bash that ASKS before rm, mv, rmdir, unlink or ln touches an agent memory
# folder: a `<config>/projects/*/memory` key, the real folder behind it, or a folder named by
# autoMemoryDirectory. Field-reported 2026-11-23: a memory "move" ran `mv` onto a path that was
# already a symlink, and the next `rm -r` deleted the only copy of a project's notes, with the
# warning already written down (sota-docs-workflow rules/06 §4). It never blocks; the person decides.
setup_memory_guard_hook() {
  local s="$HOME/.claude/settings.json" tmp cmd
  cmd="python3 \"$REPO/scripts/memory-guard-hook.py\""
  if ! command -v jq >/dev/null 2>&1; then
    warn "jq not found — skipping the memory guard"; return
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    warn "python3 not found — skipping the memory guard"; return
  fi
  if ! py_at_least "$PY_MIN"; then
    warn "python3 is older than $PY_MIN — skipping the memory guard (it would fail silently on every call)"; return
  fi
  case "$(hook_state PreToolUse "memory-guard-hook.py" "$cmd" "$REPO/scripts/memory-guard-hook.py")" in
    current) ok "sota memory guard — set up and current"; return ;;
    stale)   refresh_hook PreToolUse "memory-guard-hook.py" "$cmd" "sota memory guard"; return ;;
  esac
  ask_yn "Add a hook that asks you before any rm, mv, rmdir, unlink or ln touches an agent memory folder (it never blocks; ~60 ms per command)?" y || return
  tmp="$(mktemp)"; track "$tmp"
  if [ -e "$s" ]; then
    backup "$s"
    if jq --arg c "$cmd" '.hooks.PreToolUse = ((.hooks.PreToolUse // []) + [{matcher:"Bash",hooks:[{type:"command",command:$c}]}])' "$s" >"$tmp" 2>/dev/null; then
      write_through "$s" "$tmp" \
        && ok "added PreToolUse memory guard (silence it with SOTA_MEMORY_GUARD=off)"
    else
      warn "could not parse $s as JSON — left unchanged"
    fi
  else
    jq -n --arg c "$cmd" '{hooks:{PreToolUse:[{matcher:"Bash",hooks:[{type:"command",command:$c}]}]}}' >"$tmp" \
      && write_through "$s" "$tmp" \
      && ok "created ~/.claude/settings.json with the memory guard"
  fi
  rm -f "$tmp"
}

setup_listing_budget() {
  local s="$HOME/.claude/settings.json" tmp need frac cur dup
  command -v jq >/dev/null 2>&1 || { warn "jq not found — skipping skill-listing budget"; return; }
  [ -d "$TARGET" ] || return 0

  # Measure, never assume — and measure what the LISTING holds, not what this run linked.
  # skill-listing-sources.sh is shared with verify-setup.sh and the plugin hook. Until
  # 2026-09-29 this summed "$TARGET"/*/SKILL.md alone, so a plugin copy of the same library,
  # the synced claude.ai skills and every other plugin cost nothing here; field-reported
  # the day it was fixed, on a machine where the listing held the library twice.
  local lister="$REPO/scripts/skill-listing-sources.sh" sum n_sk window wsrc wnote budget cur_eff fracw
  [ -x "$lister" ] || return 0
  sum="$("$lister" 2>/dev/null || true)"
  need="$(printf '%s\n' "$sum" | sed -n 's/^total=//p' | head -1)"
  n_sk="$(printf '%s\n' "$sum" | sed -n 's/^skills=//p' | head -1)"
  [ -n "${need:-}" ] && [ "$need" -gt 0 ] 2>/dev/null || return 0
  need=$((need * 125 / 100))   # +25% for built-in skills, compiled in and not on disk
  dup="$(printf '%s\n' "$sum" | sed -n 's/^duplicate_library=//p' | head -1)"
  [ -z "$dup" ] || warn "the library is installed TWICE (the '$dup' plugin and these links) — every skill is listed twice; keep one: /plugin uninstall $dup@<marketplace>"

  # The budget is `contextTokens x 4 x fraction`, so it depends on the window — which only
  # a live session knows. The lister's evidence, in order: what our status line last
  # observed, CLAUDE_CODE_DISABLE_1M_CONTEXT, a `[1m]` model; else unknown -> 200K.
  window="$(printf '%s\n' "$sum" | sed -n 's/^window=//p' | head -1)"
  case "$window" in ''|*[!0-9]*) window=200000 ;; esac
  wsrc="$(printf '%s\n' "$sum" | sed -n 's/^window_source=//p' | head -1)"
  cur="$(jq -r '.skillListingBudgetFraction // empty' "$s" 2>/dev/null || true)"
  cur_eff="${cur:-0.01}"
  budget="$(jq -n --argjson f "$cur_eff" --argjson w "$window" '$w * 4 * $f | floor')"
  frac="$(jq -n --argjson n "$need" '($n / 800000 * 100 | ceil) / 100 | if . < 0.02 then 0.02 elif . > 0.10 then 0.10 else . end')"
  fracw="$(jq -n --argjson n "$need" --argjson w "$window" '($n / ($w * 4) * 100 | ceil) / 100 | if . < 0.01 then 0.01 elif . > 0.10 then 0.10 else . end')"

  # A plain `case` statement, never `$(case … in pat) … esac)`: macOS's /bin/bash 3.2 reads
  # the first pattern's `)` as the end of the substitution and prints a syntax error plus the
  # raw code (fresh-Mac install, 2026-12-02). `bash -n` does not catch it — 3.2 parses a
  # substitution only when it runs — so CI's macOS leg runs this script under /bin/bash.
  case "$wsrc" in
    observed) wnote='as your status line last observed it' ;;
    disabled) wnote='CLAUDE_CODE_DISABLE_1M_CONTEXT=1' ;;
    model) wnote='your model setting carries [1m]' ;;
    *) wnote='window unknown, so 200K is assumed; the SOTA status line records the real one' ;;
  esac
  printf '  %s%s %s%s\n' "$C_DIM" "$G_INFO" \
    "$(printf '%s skills need ~%s chars of listing; your budget is %s at a %s-token context (%s)' \
       "${n_sk:-?}" "$need" "$budget" "$window" "$wnote")" "$C_RESET"

  if [ "$need" -le "$budget" ]; then
    if [ "$wsrc" = unknown ]; then
      log "fits — skillListingBudgetFraction ${cur:-default 0.01} is enough"
    else
      log "fits at your ${window}-token context; a 200K-context session would need ~$frac — set it only if you switch models"
    fi
    return 0
  fi
  # Over budget. At a KNOWN window, size for it; at an unknown one, size for 200K, which
  # also fits any larger window because the budget scales with it.
  [ "$wsrc" = unknown ] || frac="$fracw"
  if [ -n "$cur" ] && jq -n --argjson a "$cur" --argjson b "$frac" -e '$a >= $b' >/dev/null 2>&1; then
    log "skillListingBudgetFraction already $cur (needs ~$frac) — leaving it alone"; return
  fi
  warn "over budget by $((need - budget)) chars — the least-used skills are listed with NO description, so they cannot be auto-selected"
  ask_yn "Set skillListingBudgetFraction=$frac so every skill keeps its description (reserves ~$frac of each context window, every turn)?" y || {
    log "left unset — expect skills beyond the first few to be listed name-only"; return; }

  tmp="$(mktemp)"; track "$tmp"
  if [ -e "$s" ]; then
    backup "$s"
    if jq --argjson f "$frac" '.skillListingBudgetFraction = $f' "$s" >"$tmp" 2>/dev/null; then
      write_through "$s" "$tmp" \
        && ok "set skillListingBudgetFraction=$frac in ~/.claude/settings.json" \
        && changed_unasked "skillListingBudgetFraction=$frac in ~/.claude/settings.json (reserves that share of each context window for skill descriptions)" \
             "$([ -n "$cur" ] && printf 'set it back to %s' "$cur" || printf 'remove that key')"
    else
      warn "could not parse $s as JSON — left unchanged"
    fi
  else
    jq -n --argjson f "$frac" '{skillListingBudgetFraction: $f}' >"$tmp" \
      && write_through "$s" "$tmp" \
      && ok "created ~/.claude/settings.json with skillListingBudgetFraction=$frac" \
      && changed_unasked "skillListingBudgetFraction=$frac in ~/.claude/settings.json (reserves that share of each context window for skill descriptions)" "remove that key"
  fi
  rm -f "$tmp"
}

# --- status line (offered since 2026-12-13) ---------------------------------------
# scripts/statusline.sh is the ONLY writer of ~/.claude/sota-skills-data/context-window, the
# window the listing-budget check above and verify-setup 1b size against; without it both assume
# 200K. Field report 2026-12-13: a machine that never wired it ran a budget fraction chosen on an
# assumed window, over budget at 200K and far over what 1M needs, with nothing to say which.
# Offered, not forced (it is an optional extra, ROADMAP "Maintenance mode"; the offer is the
# operator's 2026-12-13 exception), only where a person can answer or passed --yes/--statusline,
# and an existing statusLine is never replaced: it may belong to another tool.
setup_statusline() {
  local s="$HOME/.claude/settings.json" tmp file cmd cur cur_path
  file="$REPO/scripts/statusline.sh"; cmd="\"$file\""
  [ "$TARGET" = "$HOME/.claude/skills" ] || return 0   # personal install only, like routing
  [ "$DO_STATUSLINE" -ne 0 ] || { log "skipped (--no-statusline)"; return 0; }
  [ -x "$file" ] || return 0
  command -v jq >/dev/null 2>&1 || { warn "jq not found — skipping the status line (it needs jq to run)"; return 0; }
  cur=""
  [ -f "$s" ] && cur="$(jq -r '.statusLine.command // empty' "$s" 2>/dev/null || true)"
  if [ -n "$cur" ]; then
    cur_path="$cur"
    case "$cur_path" in \"*\") cur_path="${cur_path#\"}"; cur_path="${cur_path%\"}" ;; esac
    if [ "$cur_path" -ef "$file" ]; then
      ok "SOTA status line — set up and current"
    elif case "$cur_path" in *statusline.sh) [ ! -e "$cur_path" ] ;; *) false ;; esac; then
      warn "your statusLine runs $cur_path, which is gone (a moved or removed checkout?) — left as is; point it at $file to record the context window again"
    else
      log "you have your own status line ($cur) — left as is. The SOTA one also records the context window the listing budget uses; to keep yours, call $file from it (README, Status line)"
    fi
    return 0
  fi
  if [ "$DO_STATUSLINE" -eq -1 ] && [ "$INTERACTIVE" -eq 0 ] && [ "$ASSUME_YES" -eq 0 ]; then
    log "no status line set — not asking without a terminal (pass --statusline to set it)"
    skipped_offer "Status line" "shows which skills a session used and records the real context window" \
      "\"$REPO/scripts/install.sh\" --statusline"
    return 0
  fi
  if [ "$DO_STATUSLINE" -eq -1 ]; then
    ask_yn "Set the SOTA status line? It shows which skills this session used, and it is the only thing that records your real context window, which the skill-listing budget is sized against" y || {
      log "left unset — the listing budget will keep assuming a 200K window"; return 0; }
  fi
  tmp="$(mktemp)"; track "$tmp"
  if [ -e "$s" ]; then
    backup "$s"
    if jq --arg c "$cmd" '.statusLine = {type:"command", command:$c}' "$s" >"$tmp" 2>/dev/null; then
      write_through "$s" "$tmp" \
        && ok "set the SOTA status line in ~/.claude/settings.json (it takes effect in the next session)"
    else
      warn "could not parse $s as JSON — left unchanged"
    fi
  else
    jq -n --arg c "$cmd" '{statusLine:{type:"command", command:$c}}' >"$tmp" \
      && write_through "$s" "$tmp" \
      && ok "created ~/.claude/settings.json with the SOTA status line"
  fi
  rm -f "$tmp"
}

# --- field-report inbox ----------------------------------------------------------
# /sota-report writes every report and its extract to ONE folder per machine, outside every
# repository: ${SOTA_FIELD_REPORTS:-$HOME/.local/share/sota-skills/field-reports}. Recording the
# folder as an `env` entry in ~/.claude/settings.json makes every Claude Code session see the
# same value (measured 2026-11-25, Claude Code 2.1.332: a settings `env` entry reached the
# session's Bash tool, and its absence printed nothing). Before the folder was named, one
# machine held 21 reports in six kinds of improvised location. An existing setting is the
# user's choice and is never changed unless --field-reports asks; reports already written are
# never moved. Other agents have no such settings file: for them the command's default applies,
# or an exported SOTA_FIELD_REPORTS in the shell profile.
setup_field_reports() {
  local s="$HOME/.claude/settings.json" tmp cur want def
  def="$HOME/.local/share/sota-skills/field-reports"
  command -v jq >/dev/null 2>&1 || { warn "jq not found — skipping the field-report inbox (default: $def)"; return; }
  cur=""
  [ -e "$s" ] && cur="$(jq -r '.env.SOTA_FIELD_REPORTS // empty' "$s" 2>/dev/null || true)"
  want="${FIELD_REPORTS:-${cur:-$def}}"
  case "$want" in
    \~) want="$HOME" ;;      # a literal ~ the user typed in a quoted argument
    \~/*) want="$HOME/${want#\~/}" ;;
    /*) ;;
    *) want="$PWD/$want" ;;
  esac
  want="${want%/}"

  if [ -n "$cur" ] && [ "$cur" = "$want" ]; then
    (umask 077; mkdir -p -- "$want") || { warn "cannot create $want"; return; }
    log "field reports go to $want (SOTA_FIELD_REPORTS in ~/.claude/settings.json)"
    return 0
  fi
  if [ -n "$cur" ]; then
    log "SOTA_FIELD_REPORTS was $cur; reports already there are not moved"
  elif [ -z "$FIELD_REPORTS" ]; then   # --field-reports already said where: no question
    ask_yn "Record $want as the field-report inbox (SOTA_FIELD_REPORTS in ~/.claude/settings.json), so /sota-report writes every report to one place?" y || {
      log "left unset — /sota-report still defaults to $def"; return; }
  fi
  (umask 077; mkdir -p -- "$want") || { warn "cannot create $want — left unchanged"; return; }
  tmp="$(mktemp)"; track "$tmp"
  if [ -e "$s" ]; then
    backup "$s"
    if jq --arg d "$want" '.env = ((.env // {}) + {SOTA_FIELD_REPORTS: $d})' "$s" >"$tmp" 2>/dev/null; then
      write_through "$s" "$tmp" \
        && ok "field reports go to $want (SOTA_FIELD_REPORTS set in ~/.claude/settings.json; new sessions see it)" \
        && { [ -n "$FIELD_REPORTS" ] || changed_unasked "SOTA_FIELD_REPORTS in ~/.claude/settings.json (where /sota-report writes)" "remove that key under env"; }
    else
      warn "could not parse $s as JSON — left unchanged"
    fi
  else
    jq -n --arg d "$want" '{env: {SOTA_FIELD_REPORTS: $d}}' >"$tmp" \
      && write_through "$s" "$tmp" \
      && ok "created ~/.claude/settings.json with SOTA_FIELD_REPORTS=$want" \
      && { [ -n "$FIELD_REPORTS" ] || changed_unasked "SOTA_FIELD_REPORTS in ~/.claude/settings.json (where /sota-report writes)" "remove that key under env"; }
  fi
  rm -f "$tmp"
}

setup_hook() {
  local s="$HOME/.claude/settings.json" tmp
  if ! command -v jq >/dev/null 2>&1; then
    warn "jq not found — skipping hook setup (add the UserPromptSubmit hook manually, or install jq and re-run)"; return
  fi
  if [ -f "$s" ]; then
    # A hook we manage (identified by a stable signature) already present?
    if jq -e --arg sig "$HOOK_SIG" '[.hooks.UserPromptSubmit[]?.hooks[]?.command // ""] | any(contains($sig))' "$s" >/dev/null 2>&1; then
      if jq -e --arg c "$HOOK_CMD" '[.hooks.UserPromptSubmit[]?.hooks[]?.command // ""] | any(. == $c)' "$s" >/dev/null 2>&1; then
        ok "sota UserPromptSubmit hook — set up and current"; return
      fi
      ask_yn "The sota UserPromptSubmit reminder hook is out of date — refresh its wording?" y \
        || { log "left existing hook unchanged"; return; }
      tmp="$(mktemp)"; track "$tmp"; backup "$s"
      if jq --arg c "$HOOK_CMD" --arg sig "$HOOK_SIG" \
          '.hooks.UserPromptSubmit |= map(.hooks |= map(if ((.command // "") | contains($sig)) then .command = $c else . end))' \
          "$s" >"$tmp" 2>/dev/null; then
        write_through "$s" "$tmp" && ok "refreshed sota UserPromptSubmit hook to latest wording"
      else
        warn "could not parse $s as JSON — left unchanged"
      fi
      rm -f "$tmp"; return
    fi
    # An unrecognized sota-mentioning hook — could be user-authored; do not touch.
    if jq -e '[.hooks.UserPromptSubmit[]?.hooks[]?.command // ""] | any(test("sota";"i"))' "$s" >/dev/null 2>&1; then
      log "a sota UserPromptSubmit hook already exists (custom wording) — left unchanged"; return
    fi
  fi
  ask_yn "Add a UserPromptSubmit hook that re-injects the standing rules each prompt?" y || return
  tmp="$(mktemp)"; track "$tmp"
  if [ -e "$s" ]; then
    backup "$s"
    if jq --arg c "$HOOK_CMD" '.hooks.UserPromptSubmit = ((.hooks.UserPromptSubmit // []) + [{hooks:[{type:"command",command:$c}]}])' "$s" >"$tmp" 2>/dev/null; then
      write_through "$s" "$tmp" \
        && ok "added UserPromptSubmit hook to ~/.claude/settings.json"
    else
      warn "could not parse $s as JSON — left unchanged"
    fi
  else
    jq -n --arg c "$HOOK_CMD" '{hooks:{UserPromptSubmit:[{hooks:[{type:"command",command:$c}]}]}}' >"$tmp" \
      && write_through "$s" "$tmp" \
      && ok "created ~/.claude/settings.json with the hook"
  fi
  rm -f "$tmp"
}

# --- contributor hygiene: the repo's own pre-commit hook ---------------------
# Non-fatal in every branch: end users who never commit to this checkout just
# get a one-line tip at most; CI enforces the same checks regardless.
maybe_setup_precommit() {
  [ -f "$REPO/.pre-commit-config.yaml" ] || return 0
  git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 0
  section '🔒' 'Contributor hygiene'
  local hook
  hook="$(git -C "$REPO" rev-parse --git-path hooks/pre-commit 2>/dev/null || true)"
  case "$hook" in /*) ;; *) hook="$REPO/$hook" ;; esac
  if [ -n "$hook" ] && [ -f "$hook" ] && grep -q 'pre-commit' "$hook" 2>/dev/null; then
    # Installed — but "installed" is per HOOK TYPE, not per repo. An --update can
    # pull a config that declares a new type (pre-push, commit-msg), and
    # pre-commit only writes .git/hooks/<type> at install time: declaring a stage
    # does not create the hook (verified 2026-08-19, pre-commit 4.6.0). Before
    # this, --update returned here and the new gate silently never ran.
    # `pre-commit install` is idempotent and honours default_install_hook_types,
    # so re-running it on update is how the hooks converge with the config. A
    # first-time install has nothing to converge, so it keeps the cheap path.
    # Only reconverge a hook pre-commit itself generated. `pre-commit install`
    # preserves a foreign hook by renaming it to <type>.legacy — non-destructive,
    # but it is still us silently taking over a hook the user hand-wrote, and this
    # installer has form there (the 2026-08-16 Critical). The generated shim is
    # self-identifying on line 2; anything else keeps the old behaviour.
    if [ "$DO_UPDATE" -eq 1 ] && command -v pre-commit >/dev/null 2>&1 \
       && grep -q 'generated by pre-commit' "$hook" 2>/dev/null; then
      if (cd "$REPO" && pre-commit install >/dev/null 2>&1); then
        ok "pre-commit hooks re-synced with the config (any newly declared hook type is now installed)"
      else
        warn "'pre-commit install' failed — run it in $REPO so newly declared hook types take effect"
      fi
      return 0
    fi
    log "pre-commit hook in this checkout — already installed"
    return 0
  fi
  if ! command -v pre-commit >/dev/null 2>&1; then
    chg "contributor tip: 'pipx install pre-commit' (or 'brew install pre-commit'), then 'pre-commit install' — runs the gitleaks + invariants gate on each commit (CI enforces it regardless)"
    return 0
  fi
  ask_yn "Install the repo's pre-commit hook (gitleaks + invariants on every commit)?" y || return 0
  if (cd "$REPO" && pre-commit install >/dev/null); then
    ok "pre-commit hook installed in this checkout"
    changed_unasked "the pre-commit hooks of the checkout $REPO (they check commits made there, nothing else)" \
      "cd \"$REPO\" && pre-commit uninstall"
  else
    warn "pre-commit install failed — run 'pre-commit install' in $REPO manually"
  fi
}

# --- the MCP server, for agents that would rather call tools ----------------------
# scripts/sota-mcp-server.py serves the library read-only over MCP (stdio): list_skills,
# get_skill, get_rules_file, the commands as prompts. Every agent detected below also loads
# SKILL.md folders natively, so this is a SECOND path, offered and never imposed (operator
# decision 2026-10-07, ADOPTION-LOG). Claude Code is not offered it: it reads the skills.
# File formats per vendor docs fetched 2026-10-07 (docs/MULTI-AGENT.md):
#   Copilot CLI (+ VS Code's portable file)  $COPILOT_DIR/mcp-config.json  mcpServers, tools REQUIRED
#   Codex                                    $CODEX_DIR/config.toml        [mcp_servers.<name>]
#   Gemini CLI                               ~/.gemini/settings.json       mcpServers
#   Antigravity (app, IDE, CLI)              ~/.gemini/config/mcp_config.json  mcpServers
#   Cursor                                   ~/.cursor/mcp.json            mcpServers, type stdio
MCP_NAME="sota-skills"
MCP_SCRIPT="$REPO/scripts/sota-mcp-server.py"
# The same path as a TOML basic-string body: `\` and `"` escaped, or a checkout path holding
# either would end the string early and leave Codex an unparseable config.
MCP_SCRIPT_TOML="$(printf '%s' "$MCP_SCRIPT" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')"
MCP_BEGIN="# >>> sota-skills mcp (managed by install.sh) >>>"
MCP_END="# <<< sota-skills mcp <<<"

mcp_targets() {  # one "label|file|kind" per line, only for agents installed here
  [ -d "$COPILOT_DIR" ] && printf '%s\n' "Copilot|$COPILOT_DIR/mcp-config.json|copilot"
  [ -d "$CODEX_DIR" ] && printf '%s\n' "Codex|$CODEX_DIR/config.toml|codex"
  [ -d "$GEMINI_DIR" ] && printf '%s\n' "Gemini CLI|$GEMINI_DIR/settings.json|gemini"
  { [ -d "$AG_APP_HOME" ] || [ -d "$AG_CLI_HOME" ] || [ -d "$GEMINI_DIR/antigravity" ]; } \
    && printf '%s\n' "Antigravity|$AG_APP_HOME/mcp_config.json|antigravity"
  [ -d "$HOME/.cursor" ] && printf '%s\n' "Cursor|$HOME/.cursor/mcp.json|cursor"
  return 0
}

mcp_entry() {  # $1 kind -> the JSON value for mcpServers["sota-skills"]
  case "$1" in
    copilot) jq -n --arg s "$MCP_SCRIPT" '{type:"local",command:"python3",args:[$s],tools:["*"]}' ;;
    cursor)  jq -n --arg s "$MCP_SCRIPT" '{type:"stdio",command:"python3",args:[$s]}' ;;
    *)       jq -n --arg s "$MCP_SCRIPT" '{command:"python3",args:[$s]}' ;;
  esac
}

mcp_configured() {  # $1 file, $2 kind -> 0 when it already registers THIS checkout's server
  local f="$1"
  [ -f "$f" ] || return 1
  if [ "$2" = codex ]; then
    grep -qxF "$MCP_BEGIN" "$f" && grep -qF "$MCP_SCRIPT_TOML" "$f"
  else
    jq -e --arg n "$MCP_NAME" --argjson v "$(mcp_entry "$2")" '.mcpServers[$n] == $v' "$f" >/dev/null 2>&1
  fi
}

mcp_write() {  # $1 label, $2 file, $3 kind
  local label="$1" f="$2" kind="$3" tmp
  if [ "$kind" = codex ]; then
    tmp="$(mktemp)"; track "$tmp"
    if [ -f "$f" ]; then
      # An unpaired marker: the strip below would skip from the start marker to the END OF
      # THE FILE, deleting every table after it (measured 2026-10-07: 8 lines -> 1). Every
      # other managed-block writer here refuses this case; so does this one.
      if grep -qxF "$MCP_BEGIN" "$f" && ! grep -qxF "$MCP_END" "$f"; then
        warn "$f has the sota-skills MCP start marker but no end marker — left unchanged; fix it by hand or delete the block and re-run"
        return 0
      fi
      if ! awk -v b="$MCP_BEGIN" -v e="$MCP_END" '$0==b{skip=1;next} skip&&$0==e{skip=0;next} !skip' "$f" >"$tmp"; then
        warn "could not read $f — left unchanged"; rm -f "$tmp"; return 0
      fi
      # The user's own table (`codex mcp add`, or by hand) outside our markers: appending ours
      # would declare it twice, which TOML forbids. Leave theirs alone.
      if grep -qE "^[[:space:]]*\\[mcp_servers\\.\"?${MCP_NAME}\"?\\][[:space:]]*(#.*)?\$" "$tmp"; then
        warn "$f already defines [mcp_servers.$MCP_NAME] outside install.sh's markers — left unchanged; remove it to let install.sh manage it"
        rm -f "$tmp"; return 0
      fi
      backup "$f"
    fi
    { printf '\n%s\n[mcp_servers.%s]\ncommand = "python3"\nargs = ["%s"]\n%s\n' \
        "$MCP_BEGIN" "$MCP_NAME" "$MCP_SCRIPT_TOML" "$MCP_END"; } >>"$tmp" \
      && write_through "$f" "$tmp" \
      && ok "registered the MCP server for $label ($f)"
    return 0
  fi
  tmp="$(mktemp)"; track "$tmp"
  if [ -e "$f" ]; then
    backup "$f"
    if jq --arg n "$MCP_NAME" --argjson v "$(mcp_entry "$kind")" '.mcpServers[$n] = $v' "$f" >"$tmp" 2>/dev/null; then
      write_through "$f" "$tmp" \
        && ok "registered the MCP server for $label ($f)"
    else
      warn "could not parse $f as JSON — left unchanged; add the entry by hand (docs/MULTI-AGENT.md)"
    fi
  else
    jq -n --arg n "$MCP_NAME" --argjson v "$(mcp_entry "$kind")" '{mcpServers:{($n):$v}}' >"$tmp" \
      && write_through "$f" "$tmp" \
      && ok "created $f with the MCP server for $label"
  fi
  rm -f "$tmp"
}

# --- do the hooks work under Copilot CLI? (an opt-in measurement) ------------------
# Every hook is registered in ~/.claude/settings.json, which Copilot does not read, and whether the
# hook SCRIPTS would act under Copilot's events is unmeasured: the deferred item in
# docs/ADOPTION-LOG.md waits on exactly this run. scripts/copilot-hook-check.py answers it, but it
# starts a real Copilot CLI session (`copilot -p … --trust-folder --allow-tool 'shell(echo)' --allow-tool
# write`): one Copilot request from the user's account, an agent pre-approved to run `echo` and to
# redirect its output into files; the redirect approval cannot be scoped to the throwaway folder.
# So it is offered, never run: asked once, default no, never under --yes or without a terminal, and
# the answer is kept in ~/.local/share/sota-skills/copilot-hook-check so it is not asked again.
maybe_check_copilot_hooks() {
  local chk="$REPO/scripts/copilot-hook-check.py" stamp="$HOME/.local/share/sota-skills/copilot-hook-check"
  local rc=0 res
  [ -d "$COPILOT_DIR" ] && [ -f "$chk" ] || return 0
  section '🪝' 'Hooks under Copilot CLI (optional measurement)'
  if ! command -v copilot >/dev/null 2>&1; then
    log "no copilot command on PATH — nothing to measure here (for VS Code: python3 \"$chk\" --prepare DIR)"
    return 0
  fi
  if [ -f "$stamp" ]; then
    log "$(cat "$stamp") — to measure again: python3 \"$chk\""
    return 0
  fi
  log "the library's hooks are written for Claude Code; whether Copilot CLI honours them is not measured on this machine"
  if [ "$INTERACTIVE" -eq 0 ] || [ "$ASSUME_YES" -eq 1 ]; then
    log "to measure it (one Copilot request): python3 \"$chk\""
    skipped_offer "Copilot hook check" "measures whether the hooks work under Copilot CLI; it uses one Copilot request" "python3 \"$chk\""
    return 0
  fi
  py_at_least "$PY_MIN" || { log "python3 older than $PY_MIN — cannot run the measurement"; return 0; }
  mkdir -p "$(dirname "$stamp")" 2>/dev/null || true
  if ! ask_yn "Measure it now? It runs ONE Copilot CLI request in a throwaway folder, pre-approved to run echo and redirect its output into files (Copilot cannot limit a redirect to that folder)" n; then
    printf '%s: declined, not measured\n' "$(date +%Y-%m-%d)" >"$stamp" 2>/dev/null || true
    log "not measured; you will not be asked again (delete $stamp to be asked) — run it any time: python3 \"$chk\""
    return 0
  fi
  python3 "$chk" || rc=$?
  case "$rc" in
    0) res="the library's hook took effect under Copilot CLI"; ok "$res" ;;
    1) res="the library's hook did NOT take effect under Copilot CLI (the report above says which layer stopped it)"; warn "$res" ;;
    *) log "not measured (exit $rc: no copilot, a timeout, or the control did not run) — you will be asked again next time"; return 0 ;;
  esac
  printf '%s: measured — %s\n' "$(date +%Y-%m-%d)" "$res" >"$stamp" 2>/dev/null || true
  return 0
}

maybe_setup_mcp() {
  # Personal installs only, and never a deliberate --copy snapshot (its server path would be
  # this checkout anyway). --mcp forces, --no-mcp skips; otherwise offered when interactive or
  # under --yes, on install AND on --update, until every detected agent has it.
  # Every path prints a line: the section heading is printed before this runs, and a bare
  # heading reads as a step that silently did nothing (fresh-Mac install, 2026-12-02).
  [ "$TARGET" = "$HOME/.claude/skills" ] || { log "project install — the MCP server is offered on a personal install only"; return 0; }
  [ "$DO_MCP" -eq 0 ] && { log "skipped (--no-mcp)"; return 0; }
  # The comment above promised this and no code enforced it (external review A15, 2026-12-20): a
  # --copy install is a snapshot, but the server reads this checkout live, so registering it would
  # serve rules the copied skills do not hold. Skipped unless --mcp asks for it, and then said.
  if [ "${USE_COPY:-0}" -eq 1 ]; then
    if [ "$DO_MCP" -ne 1 ]; then
      log "skipped for a --copy install: the MCP server would serve this checkout live, not the copied snapshot (--mcp registers it anyway)"
      return 0
    fi
    warn "--copy with --mcp: the MCP server reads $REPO live, so it will not match the copied skills after a git pull"
  fi
  local line label f kind todo="" n=0 seen=0
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    seen=$((seen + 1))
    IFS='|' read -r label f kind <<EOF_MCP
$line
EOF_MCP
    if mcp_configured "$f" "$kind"; then log "MCP server for $label — up to date"; else todo="$todo$line
"; n=$((n + 1))
      # Registered, but not as this checkout writes it: say what is there, so the question below is
      # not read as "missing" (field report 2026-12-10: a symlink spelling of this same checkout).
      if [ "$kind" != codex ] && [ -f "$f" ] && command -v jq >/dev/null 2>&1; then
        local had; had="$(jq -r --arg n "$MCP_NAME" '.mcpServers[$n].args[0]? // empty' "$f" 2>/dev/null)" || had=""
        [ -n "$had" ] && log "MCP server for $label is registered as $had, not this checkout's $MCP_SCRIPT"
      fi
    fi
  done <<EOF_T
$(mcp_targets)
EOF_T
  [ "$seen" -gt 0 ] || { log "no Copilot / Codex / Gemini CLI / Antigravity / Cursor home found — Claude Code reads the skills natively, nothing to register"; return 0; }
  [ "$n" -gt 0 ] || return 0
  if ! command -v jq >/dev/null 2>&1; then
    warn "jq not found — skipping MCP registration; docs/MULTI-AGENT.md has each agent's snippet"; return 0
  fi
  if [ "$DO_MCP" -ne 1 ]; then
    if [ "$INTERACTIVE" -eq 1 ] || [ "$ASSUME_YES" -eq 1 ]; then
      ask_yn "Register (or re-point) the read-only SOTA MCP server for $n agent(s) not set up for this checkout ($(printf '%s' "$todo" | cut -d'|' -f1 | paste -sd, - | sed 's/,/, /g'))? Optional: they already load the skills directly." n || return 0
    else
      chg "the read-only MCP server is not registered for $n agent(s) — re-run with --mcp to add it (optional)"
      skipped_offer "MCP server" "read-only access to the rules for $n other agent(s); optional, they already load the skills" \
        "\"$REPO/scripts/install.sh\" --mcp"
      return 0
    fi
  fi
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    IFS='|' read -r label f kind <<EOF_MCP
$line
EOF_MCP
    mcp_write "$label" "$f" "$kind" || true
  done <<EOF_T
$todo
EOF_T
  return 0
}

maybe_setup_routing() {
  # personal install only; never for --project or a deliberate --copy snapshot. A
  # copy forced by missing symlink support is still a personal install, so it keeps
  # the offer — the directive and hook are written as real files either way.
  [ "$TARGET" = "$HOME/.claude/skills" ] || return 0
  [ "$USE_COPY" -eq 0 ] || [ "$LINK_FALLBACK" -eq 1 ] || return 0
  local go=0
  case "$DO_ROUTING" in
    1) section '🧭' 'Always-on routing'; go=1 ;;
    0) return 0 ;;
    *) if [ "$INTERACTIVE" -eq 1 ] || [ "$ASSUME_YES" -eq 1 ]; then
         # Header first: the question and everything it prints belong under it.
         section '🧭' 'Always-on routing'
         # Ask only when something needs doing. routing_status verifies every piece with the
         # same checks the pieces use (exact command, file present), not mere presence.
         local status line n=0
         if status="$(routing_status)"; then
           while IFS= read -r line; do [ -n "$line" ] && { ok "$line"; n=$((n + 1)); }; done <<EOF_RS
$status
EOF_RS
           ok "always-on routing: all $n pieces verified — nothing to change"
           return 0
         fi
         if [ "$CLAUDE_CODE" -eq 1 ]; then
           ask_yn "Set up always-on routing (global directive + prompt hook) so skills apply without trigger words?" y && go=1
         else
           ask_yn "Set up always-on routing (the directive in each agent's global instruction file) so skills apply without trigger words?" y && go=1
         fi
       else
         # This was skipped without a word until 2026-12-29. Name the pieces: they include hooks.
         local missing
         if ! missing="$(routing_status)"; then
           missing="$(printf '%s\n' "$missing" | sed -n -e '/ — current$/d' -e '/ — your own wording/d' -e 's/ — .*//' -e 'p' | paste -sd, - | sed 's/,/, /g')"
           case "$missing" in *code-rules*) missing="$missing. The code-rules hook adds about 68% to the cost of an agent task" ;; esac
          skipped_offer "Always-on routing" "makes the skills apply without trigger words. It would set up: $missing" \
             "\"$REPO/scripts/install.sh\" --routing"
         fi
       fi ;;
  esac
  [ "$go" -eq 1 ] || return 0
  # Best-effort routing setup: declining a prompt inside either function is a
  # valid outcome, so never let it abort the installer before pre-commit setup
  # and the final instructions (2026-07-10 audit Q-MED-4).
  if [ "$CLAUDE_CODE" -eq 0 ]; then
    mirror_directives || true
    skip_claude "the ~/.claude/CLAUDE.md directive and the hooks in ~/.claude/settings.json (Copilot reads neither)"
    return 0
  fi
  setup_claude_md || true
  mirror_directives || true
  setup_hook || true
  setup_update_reminder || true
  setup_code_rules_hook || true
  setup_zsh_equals_hook || true
  setup_action_rules_hook || true
  setup_memory_guard_hook || true
  return 0
}

ORIG_ARGS=("$@")   # kept for the post-pull restart under --update (see the Update section)
while [ $# -gt 0 ]; do
  case "$1" in
    --update)     DO_UPDATE=1 ;;
    --version)    DO_VERSION=1 ;;
    --print-routing-block) DO_PRINT_BLOCK=1 ;;
    --check-tools) DO_CHECK_TOOLS=1 ;;
    --copy)       USE_COPY=1 ;;
    --project)    shift; [ $# -gt 0 ] || die "--project needs a directory"
                  TARGET="$1/.claude/skills"; AGENTS_TARGET="$1/.agents/skills" ;;
    --target)     shift; [ $# -gt 0 ] || die "--target needs claude|agents|all"; INSTALL_TARGET="$1" ;;
    --target=*)   INSTALL_TARGET="${1#*=}" ;;
    --routing)    DO_ROUTING=1 ;;
    --no-verify)  DO_VERIFY=0 ;;
    --no-routing) DO_ROUTING=0 ;;
    --mcp)        DO_MCP=1 ;;
    --no-mcp)     DO_MCP=0 ;;
    --statusline) DO_STATUSLINE=1 ;;
    --no-statusline) DO_STATUSLINE=0 ;;
    --yes|-y)     ASSUME_YES=1 ;;
    --field-reports) shift; [ $# -gt 0 ] || die "--field-reports needs a directory"; FIELD_REPORTS="$1" ;;
    --field-reports=*) FIELD_REPORTS="${1#*=}" ;;
    --color)      shift; [ $# -gt 0 ] || die "--color needs always|never|auto"; COLOR_MODE="$1" ;;
    --color=*)    COLOR_MODE="${1#*=}" ;;
    --no-color)   COLOR_MODE=never ;;
    -h|--help)    usage 0 ;;
    *)            die "unknown argument: $1 (try --help)" ;;
  esac
  shift
done

case "$INSTALL_TARGET" in
  auto|claude|agents|all) ;;
  *) die "--target takes claude|agents|all (got: $INSTALL_TARGET)" ;;
esac
case "$COLOR_MODE" in
  auto|always|never) ;;
  *) die "--color takes always|never|auto (got: $COLOR_MODE)" ;;
esac
init_style   # now with the flags applied

[ -d "$SKILLS_SRC" ] || die "no skills/ dir at $SKILLS_SRC — run from a SOTA-skills checkout"

# --version is a read-only report: print and exit before touching anything.
if [ "$DO_VERSION" -eq 1 ]; then
  report_version
  exit 0
fi
# So is --print-routing-block: the block a refresh would write, for verify-setup 2e to diff.
if [ "$DO_PRINT_BLOCK" -eq 1 ]; then
  emit_routing_block
  exit 0
fi

# --- required tools ----------------------------------------------------------
# Every tool the installed pieces call, checked once before anything changes (operator
# request 2026-11-21). Each installer below still checks its own tool and skips with a
# warning, but those warnings were scattered through a long run and read as noise; a
# missing python3 meant three hooks never installed, and an old one is worse.
# Python floor, measured 2026-11-21 in podman (python:3.8/3.9/3.10-slim): the hooks need
# 3.9 (`str.removeprefix`; on 3.8 the action-rules self-test errors and code-rules fails 8 of
# 160, and a hook catches every exception and exits 0, so it would install and do nothing).
# The session-load audit `/sota-report` runs needed 3.10 for `dataclass(slots=True)` alone, so
# a stock Mac (`/usr/bin/python3` is 3.9.6 on macOS 26 and 27) could not run it; it dropped
# `slots` on 2026-12-02 and now runs on 3.9 too. One floor; CI's macOS leg runs the audit's
# self-tests under /usr/bin/python3 so it stays there.
readonly PY_MIN=3.9

py_at_least() {  # $1 = "3.N" -> 0 when python3 is at least that
  python3 -c "import sys; sys.exit(0 if sys.version_info[:2] >= tuple(map(int, '$1'.split('.'))) else 1)" 2>/dev/null
}

pkg_hint() {  # $1 = brew formula, $2 = name elsewhere (defaults to $1)
  local other="${2:-$1}"
  if command -v brew >/dev/null 2>&1; then printf 'brew install %s' "$1"
  elif command -v apt-get >/dev/null 2>&1; then printf 'sudo apt-get install %s' "$other"
  elif command -v dnf >/dev/null 2>&1; then printf 'sudo dnf install %s' "$other"
  elif command -v pacman >/dev/null 2>&1; then printf 'sudo pacman -S %s' "$other"
  elif command -v apk >/dev/null 2>&1; then printf 'sudo apk add %s' "$other"
  else printf 'install %s with your package manager' "$other"; fi
}

TOOLS_MISSING=""
check_tool() {  # $1 tool, $2 required|optional, $3 what it enables, $4 install hint
  local path ver
  if path="$(command -v "$1" 2>/dev/null)"; then
    # the first line with a version number (shellcheck's first line is its banner)
    ver="$(grep -m 1 -E '[0-9]+[.][0-9]+' <<<"$("$1" --version 2>&1)" || true)"
    ok "$1 — ${ver:-version unknown} ($path): $3"
    return 0
  fi
  if [ "$2" = required ]; then
    warn "$1 NOT FOUND — $3 will be skipped. Install: $4"
    TOOLS_MISSING="${TOOLS_MISSING:+$TOOLS_MISSING, }$1"
  else
    log "$1 not found (optional) — $3. Install: $4"
  fi
}

check_tools() {
  section '🧰' 'Required tools'
  check_tool git required "--update, the version report, verify-setup" "$(pkg_hint git)"
  check_tool jq required "every hook installer and the status line" "$(pkg_hint jq)"
  check_tool python3 required "the code-rules, action-rules and zsh hooks, the session-load audit" \
    "$(pkg_hint python python3)"
  if command -v python3 >/dev/null 2>&1; then
    local pyv
    pyv="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)"
    if ! py_at_least "$PY_MIN"; then
      warn "python3 is ${pyv:-unknown}, below $PY_MIN — the hooks would fail on every call and, exiting 0" \
        "on any error, say nothing, so they will not be installed, and /sota-report's audit cannot run." \
        "Install a newer one: $(pkg_hint python python3)"
      TOOLS_MISSING="${TOOLS_MISSING:+$TOOLS_MISSING, }python3>=$PY_MIN"
    fi
  fi
  check_tool zsh optional "the zsh hook's checks apply only when the agent's shell is zsh" "$(pkg_hint zsh)"
  check_tool gh optional "verify-setup's CI history rows and the merge workflow" "$(pkg_hint gh)"
  if git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    check_tool pre-commit optional "this checkout's commit gates (contributors)" "pipx install pre-commit"
    check_tool shellcheck optional "the shell lint gate (contributors)" "$(pkg_hint shellcheck)"
    check_tool gitleaks optional "the secret-scan gate (contributors)" "$(pkg_hint gitleaks gitleaks)"
  fi
  if [ -n "$TOOLS_MISSING" ]; then
    warn "missing or too old: $TOOLS_MISSING — skills still link; the features named above will not work"
    return 1
  fi
  return 0
}

if [ "$DO_CHECK_TOOLS" -eq 1 ]; then
  check_tools && exit 0
  exit 1
fi
check_tools || true

# --- optional self-update ----------------------------------------------------
# preview_update REPO — fetch, say what the update would change, and ask first when it changes
# code that runs on this machine. Sets UPDATE_TO to the exact commit shown, and the caller moves to
# that commit: a `git pull` here would fetch again and could take one nobody was shown. Returns 1
# when the user declines. --yes and a run with no terminal print the same lines and carry on
# (ask_yn), so unattended updates keep working. Before 2026-12-27 the first word about a changed
# hook was a `git diff` command printed after the pull.
UPDATE_TO=""
preview_update() {
  local repo="$1" was now commits area n code run=()
  git -C "$repo" fetch -q || die "could not fetch the new version — the checkout is unchanged"
  UPDATE_TO="$(git -C "$repo" rev-parse -q --verify '@{upstream}^{commit}' 2>/dev/null)" \
    || die "the checkout at $repo follows no remote branch (pinned?), so there is nothing to update to — git -C \"$repo\" switch main, then re-run"
  if git -C "$repo" merge-base --is-ancestor "$UPDATE_TO" HEAD; then return 0; fi
  git -C "$repo" merge-base --is-ancestor HEAD "$UPDATE_TO" \
    || die "the checkout at $repo has commits of its own, so it cannot move forward to the new version — resolve manually, then re-run; nothing was changed"
  was="$(read_version "$repo")"
  now="$(git -C "$repo" show "$UPDATE_TO:VERSION" 2>/dev/null | tr -cd '[:alnum:].+-' || true)"
  commits="$(git -C "$repo" rev-list --count "HEAD..$UPDATE_TO")"
  log "incoming: $commits commit(s), version $was → ${now:-unknown}"
  for area in skills commands hooks scripts; do
    n="$(git -C "$repo" diff --name-only HEAD "$UPDATE_TO" -- "$area" | wc -l | tr -d '[:space:]')"
    if [ "$n" -gt 0 ]; then log "  $area: $n file(s) changed"; fi
  done
  log "read it:  git -C \"$repo\" diff HEAD ${UPDATE_TO:0:12} -- skills commands hooks scripts"
  code="$(git -C "$repo" diff --name-only HEAD "$UPDATE_TO" -- hooks scripts)"
  [ -n "$code" ] || return 0
  while IFS= read -r n; do run+=("$n"); done <<<"$code"
  warn "this update changes ${#run[@]} hook or script file(s), which run on this machine:"
  for n in "${run[@]}"; do log "  $n"; done
  ask_yn "Take this update?" y
}

# pull_checkout REPO COMMIT — move forward to COMMIT (fetched and shown by preview_update) without
# ever handing the user a conflict to resolve.
# A library checkout carries no edits of its own: the one personal file, profiles/<you>.md,
# is git-ignored and never blocks a pull. Yet on a second machine (2026-12-09) the pull
# refused with 22 tracked files "modified" and told the user to resolve it by hand. So a dirty
# tracked tree is set aside with `git stash`, the pull runs, and then each set-aside file is
# compared with what was pulled: if it already matches, nothing was lost and the stash is dropped;
# if the edits still apply cleanly, they are put back; otherwise the checkout stays at the new
# version and the edits are kept in the stash, with the commands to see or restore them. None of
# these paths prompts, and none deletes an edit. Untracked files are left alone (a pull that would
# overwrite one still fails, and says so). Staged changes are refused before the stash (below):
# the restore brings back file contents, not what was staged.
pull_checkout() {
  local repo="$1" to="$2" before after tmp p n names
  local ident=() changed=() differ=()
  if git -C "$repo" diff --quiet HEAD --; then
    git -C "$repo" merge --ff-only "$to" || die "update failed — resolve manually, then re-run"
    return 0
  fi
  # Staged changes are refused before anything moves. The restore below re-applies the working
  # tree's diff and drops the stash, so the index layer (stash parent 2) was lost: a partly staged
  # file came back wholly unstaged, and a staged version the working tree had since changed was
  # gone (external review A03, reproduced 2026-12-20 in a disposable clone). A library checkout
  # with staged work is someone's work in progress, not drift to tidy away.
  if ! git -C "$repo" diff --cached --quiet --; then
    die "the checkout at $repo has staged changes — commit or unstage them (git -C \"$repo\" restore --staged .), then re-run; nothing was changed"
  fi
  # `git stash` writes a commit, and refuses with no identity configured (a fresh machine).
  git -C "$repo" config user.email >/dev/null 2>&1 \
    || ident=(-c user.name=sota-install -c user.email=sota-install@localhost)
  before="$(git -C "$repo" rev-parse -q --verify refs/stash 2>/dev/null || true)"
  git -C "$repo" ${ident[@]+"${ident[@]}"} stash push -q \
      -m "sota install --update: local edits set aside $(date -u +%Y-%m-%dT%H:%MZ)" \
    || die "could not set local edits aside (git stash) — the checkout is unchanged"
  after="$(git -C "$repo" rev-parse -q --verify refs/stash 2>/dev/null || true)"
  if [ -z "$after" ] || [ "$after" = "$before" ]; then
    # Nothing was stashed after all (a stat-only difference): an ordinary pull.
    git -C "$repo" merge --ff-only "$to" || die "update failed — resolve manually, then re-run"
    return 0
  fi
  chg "set aside local edits to tracked files (git stash) for the pull"
  if ! git -C "$repo" merge --ff-only "$to"; then
    # HEAD did not move, so popping onto it is clean: the user is left exactly as before.
    git -C "$repo" stash pop -q \
      || warn "your edits are still in the stash: git -C \"$repo\" stash pop"
    die "update failed — resolve manually, then re-run"
  fi
  # Captured, not `< <(…)`: a failed listing yields zero lines, which would read as "every file
  # matches" and drop the stash. Every failure below keeps the stash instead.
  local keep="your edits are kept in the stash — see them: git -C \"$repo\" stash show -p"
  names="$(git -C "$repo" diff --name-only "$after^1" "$after")" \
    || { warn "could not list the set-aside files; $keep"; return 0; }
  while IFS= read -r p; do
    [ -n "$p" ] && changed+=("$p")
  done <<<"$names"
  [ "${#changed[@]}" -gt 0 ] || { warn "the stash lists no files; $keep"; return 0; }
  for p in "${changed[@]}"; do
    # exit 1 = differs; any other non-zero is an error and counts as "differs" (keeps the stash).
    git -C "$repo" diff --quiet HEAD "$after" -- "$p" || differ+=("$p")
  done
  n=${#differ[@]}
  if [ "$n" -eq 0 ]; then
    git -C "$repo" stash drop -q
    ok "the ${#changed[@]} locally changed file(s) already match the new version — nothing to restore"
    return 0
  fi
  tmp="$(mktemp "${TMPDIR:-/tmp}/sota-update.XXXXXX")" \
    || { warn "could not create a temp file; $keep"; return 0; }
  # --check first: `git apply` is atomic, but a check that fails leaves no doubt the tree is untouched.
  if git -C "$repo" diff --binary "$after^1" "$after" -- "${differ[@]}" >"$tmp" \
     && git -C "$repo" apply --check "$tmp" 2>/dev/null && git -C "$repo" apply "$tmp"; then
    git -C "$repo" stash drop -q
    ok "re-applied your local edits to $n file(s) on top of the new version"
  else
    warn "$n file(s) you edited also changed upstream; the checkout now matches the new version."
    warn "  $keep"
    warn "  restore them over the new version: git -C \"$repo\" stash pop"
  fi
  rm -f -- "$tmp"
  return 0
}

if [ "$DO_UPDATE" -eq 1 ]; then
  section '📥' 'Update'
  if git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    was="$(read_version "$REPO")"
    head_was="$(git -C "$REPO" rev-parse HEAD)"
    chg "updating $(basename "$REPO") (fetch, then fast-forward)…"
    if ! preview_update "$REPO"; then
      ok "update declined — still at $was, nothing was changed"
      exit 0
    fi
    pull_checkout "$REPO" "$UPDATE_TO"
    now="$(read_version "$REPO")"
    head_now="$(git -C "$REPO" rev-parse HEAD)"
    # Report the delta explicitly: symlinked skills change under you on a pull,
    # so "nothing to do" and "you just moved three releases" looked identical.
    if [ "$was" != "$now" ]; then
      ok "version:  $was → $now — see CHANGELOG.md for what changed"
    else
      log "version:  $now (unchanged)"
    fi
    # These files instruct an agent and run as hooks, so say how to read what just arrived.
    if [ "$head_was" != "$head_now" ]; then
      log "review:   git -C \"$REPO\" diff ${head_was:0:12} ${head_now:0:12} -- skills commands hooks scripts"
    fi
    # THE RUNNING SCRIPT IS THE PRE-PULL COPY. git replaces a changed file with a new one, and
    # bash keeps reading the old file it opened, so without this every installer change (a new
    # hook, a new floor, a new hint) took effect only on the SECOND update (fresh Mac,
    # 2026-12-02: the pulled install.sh's Python floor and closing hint did not appear;
    # reproduced in a two-commit repo under /bin/bash 3.2). So restart with the pulled file,
    # without --update; the tools check runs again on purpose, since a pull can move a floor.
    # SOTA_INSTALL_RESTARTED stops a second restart.
    if [ "$head_was" != "$head_now" ] && [ -z "${SOTA_INSTALL_RESTARTED:-}" ] \
       && ! git -C "$REPO" diff --quiet "$head_was" "$head_now" -- scripts/install.sh; then
      chg "install.sh itself changed in this pull — restarting with the new version"
      rest=()
      for a in ${ORIG_ARGS[@]+"${ORIG_ARGS[@]}"}; do [ "$a" = --update ] || rest+=("$a"); done
      SOTA_INSTALL_RESTARTED=1 exec "$REPO/scripts/install.sh" ${rest[@]+"${rest[@]}"}
    fi
  else
    warn "$REPO is not a git checkout — skipping --update"
  fi
fi

# --- can this machine make a symlink at all? ---------------------------------
# Git Bash and MSYS2 do NOT fail `ln -s` when a real symlink is unavailable: their
# default makes a COPY and exits 0 (msys2.org/docs/symlinks: `winsymlinks:deepcopy`;
# gitforwindows.org/symbolic-links: "the ln -s command in Git Bash does not create
# symbolic links. Instead, it creates copies"). So on Windows without Developer Mode or Administrator the default install
# became a stale snapshot, `git pull` stopped reaching it, and nothing said so —
# field-reported 2026-09-29. Two fixes, both needed:
#   1. ask the runtime for a NATIVE link and to fail rather than copy
#      (`nativestrict`, documented by MSYS2; Git for Windows' own page says only that
#      Git Bash's `ln -s` "creates copies" by default). Measured 2026-10-22 on Windows 11
#      26100.9457, PortableGit 2.56.0.2 (`uname -s` MINGW64_NT), as an elevated
#      administrator: default `ln -s` copied at exit 0; `MSYS=winsymlinks:nativestrict`
#      made a real link that `-L` sees; this script linked 43 of 43 skills. A user
#      WITHOUT the symlink privilege was not measured, so what nativestrict does there
#      (fail, as documented, so step 2 copies) is still unverified.
#   2. probe once, and if no symlink results, say so loudly and copy on purpose,
#      instead of copying by accident. The probe asserts `-L` on the result rather
#      than trusting ln's exit status, which is exactly what deepcopy lies about.
case "$(uname -s 2>/dev/null || true)" in
  MINGW*|MSYS*) export MSYS="${MSYS:+$MSYS }winsymlinks:nativestrict" ;;
  CYGWIN*)      export CYGWIN="${CYGWIN:+$CYGWIN }winsymlinks:nativestrict" ;;
esac
can_symlink() {
  local d rc=1
  d="$(mktemp -d 2>/dev/null)" || return 1
  if mkdir "$d/t" && ln -s "$d/t" "$d/l" 2>/dev/null && [ -L "$d/l" ]; then rc=0; fi
  rm -rf "$d"
  return "$rc"
}
LINK_FALLBACK=0   # 1 = symlinks were wanted and are impossible here; copying instead
if [ "$USE_COPY" -eq 0 ] && ! can_symlink; then
  LINK_FALLBACK=1; USE_COPY=1
  warn "this machine cannot create symlinks — COPYING the skills instead. A copy is a snapshot: 'git pull' will NOT update it, so re-run install.sh after every pull. On Windows, enable Developer Mode (Settings → System → For developers) or run as Administrator, then re-run install.sh to switch to live links."
fi

# --- link (or copy) every skill, idempotently --------------------------------
# OWNERSHIP. A skills directory is shared: the user's own skills and other tools' live beside
# ours, and a name can collide (`sota`, `sota-testing`). Until 2026-12-20 this loop replaced
# whatever held the name: `rm -rf` in copy mode, and in link mode a "replace it?" question whose
# default was yes, which a non-interactive run or --yes takes without asking. A user's own
# `sota/` directory was deleted at exit 0 (external review A01, reproduced in a scratch HOME in
# both modes). Now the loop replaces only what is ours, and anything else needs an interactive
# yes, defaults to no, and is moved aside rather than deleted:
#   ours, a real directory: holds the .sota-skill marker this loop writes into every copy, or
#     (a copy made before the marker existed) sits in a directory stamped .sota-install and its
#     SKILL.md declares `name: <name>`;
#   ours, a link: points into this checkout, at nothing (dangling), or at a skill directory of
#     another checkout of this library (a moved or second clone: SKILL.md declares the name and
#     ../../scripts/install.sh exists beside it).
readonly SKILL_MARKER=".sota-skill"
SET_ASIDE_ROOT="$HOME/.local/share/sota-skills/replaced"  # beside the field-report inbox: never in a repo, never under ~/.claude

owned_copy() {  # $1 dest, $2 name: a real directory this installer wrote
  [ -d "$1" ] && [ ! -L "$1" ] || return 1
  [ -f "$1/$SKILL_MARKER" ] && return 0
  [ -f "$(dirname "$1")/.sota-install" ] && grep -qx "name: $2" "$1/SKILL.md" 2>/dev/null
}

owned_link() {  # $1 dest, $2 name: a link this installer (or another clone's) wrote
  local t
  [ -L "$1" ] || return 1
  t="$(readlink "$1")"
  case "$t" in "$SKILLS_SRC"/*) return 0 ;; esac
  [ -e "$1" ] || return 0
  grep -qx "name: $2" "$1/SKILL.md" 2>/dev/null && [ -f "$1/../../scripts/install.sh" ]
}

# set_aside <dest> <name>: move a foreign entry out of the skills directory (a copy left inside
# it would still load as a duplicate skill). Prints where it went; non-zero if it could not move.
set_aside() {
  local to
  to="$SET_ASIDE_ROOT/$(basename "$(dirname "$1")")-$2.$(date +%Y%m%d%H%M%S).$$"
  mkdir -p "$SET_ASIDE_ROOT" && mv "$1" "$to" && printf '%s' "$to"
}

# install_into <skills-dir>: one destination. Called once for Claude Code's own
# directory and, with --target agents|all (or a yes to the offer below), once more
# for the cross-agent one — the same links fanned out, never a second source.
install_into() {
  local dir="$1" src name dest tgt linked=0 relinked=0 created=0 pruned=0 kept=0 copy_note="" stage old to
  mkdir -p "$dir"
  # Leftovers of an interrupted copy (below): a staged or retired copy holds a SKILL.md, so it
  # would load as a duplicate skill if it stayed.
  for old in "$dir"/.sota-stage.* "$dir"/.sota-old.*; do
    [ -e "$old" ] && rm -rf "$old"
  done
  for src in "$SKILLS_SRC"/*/; do
    name="$(basename "$src")"
    dest="$dir/$name"
    [ -e "$dest" ] || [ -L "$dest" ] || created=$((created + 1))
    # 1. Anything already holding the name that is not ours: keep it unless the user says yes.
    if [ -L "$dest" ]; then
      if ! owned_link "$dest" "$name"; then
        if ask_yn "$dest is a link to $(readlink "$dest"), which is not this library — replace the link? (its target is not touched)" n; then
          rm -f "$dest"
        else
          warn "kept $dest (a link to $(readlink "$dest")): '$name' from this library is NOT installed there; remove or rename it and re-run to install it"
          kept=$((kept + 1)); continue
        fi
      fi
    elif [ -e "$dest" ] && ! owned_copy "$dest" "$name"; then
      if ask_yn "$dest exists and was not installed by this library — move it aside to $SET_ASIDE_ROOT/ and install '$name' there?" n; then
        if to="$(set_aside "$dest" "$name")"; then chg "moved $dest aside to $to"
        else warn "could not move $dest aside — left in place, '$name' not installed there"; kept=$((kept + 1)); continue; fi
      else
        warn "kept $dest: it was not installed by this library, so '$name' is NOT installed there; move it away and re-run to install it"
        kept=$((kept + 1)); continue
      fi
    fi
    # 2. Install. A copy is built beside the destination first and swapped in only once it is
    # complete, so a failed copy leaves the previous version in place rather than nothing.
    if [ "$USE_COPY" -eq 1 ]; then
      stage="$(mktemp -d "$dir/.sota-stage.XXXXXX")" || { warn "could not stage a copy in $dir — '$name' not refreshed"; continue; }
      if ! { cp -R "${src%/}/." "$stage/" && printf '%s\n' "$REPO" >"$stage/$SKILL_MARKER"; }; then
        rm -rf "$stage"; warn "copying '$name' failed — the previous version at $dest is unchanged"; continue
      fi
      old="$dir/.sota-old.$name.$$"
      if [ -e "$dest" ] || [ -L "$dest" ]; then
        mv "$dest" "$old" || { rm -rf "$stage"; warn "could not replace $dest — left unchanged"; continue; }
      fi
      if mv "$stage" "$dest"; then rm -rf "$old"
      else
        [ -e "$old" ] || [ -L "$old" ] && mv "$old" "$dest"
        rm -rf "$stage"; warn "could not install the copy of '$name' — previous version restored"; continue
      fi
    else
      if [ -e "$dest" ] && [ ! -L "$dest" ]; then
        # Our own earlier copy (the --copy → default-install switch). ln -sfn cannot replace a
        # real directory — it would nest the link INSIDE it and leave the stale copy in place
        # while we report success. Ask, then replace for real.
        if ask_yn "$name at $dest is a copy from an earlier --copy install — replace it with a symlink?" y; then
          rm -rf "$dest"; relinked=$((relinked + 1))
        else
          warn "kept $dest as-is — it is a snapshot and will NOT update; re-run with --copy to refresh it"
          continue
        fi
      fi
      ln -sfn "${src%/}" "$dest"
    fi
    linked=$((linked + 1))
  done

  if [ "$relinked" -gt 0 ]; then
    changed_unasked "$relinked skill(s) in $dir were pinned copies and are now links that follow this checkout" \
      "\"$REPO/scripts/install.sh\" --copy pins this checkout's version (not the older one)"
  fi

  # prune stale links: ours (point into this repo) but source now gone. Only OUR
  # links — ~/.agents/skills is shared by every agent on the machine.
  if [ "$USE_COPY" -eq 0 ] && [ -d "$dir" ]; then
    for dest in "$dir"/*; do
      [ -L "$dest" ] || continue
      tgt="$(readlink "$dest")"
      case "$tgt" in
        "$SKILLS_SRC"/*) [ -e "$tgt" ] || { rm -f "$dest"; pruned=$((pruned + 1)); chg "pruned stale link: $(basename "$dest")"; } ;;
      esac
    done
  fi

  [ "$USE_COPY" -eq 1 ] && copy_note=' [copied]'
  [ "$LINK_FALLBACK" -eq 1 ] && copy_note=' [COPIED — symlinks unavailable; re-run after each git pull]'
  # A copy cannot say which release it is: the checkout's VERSION moves on `git pull`
  # and the copy does not, so anything reading VERSION reports the NEW release over OLD
  # guidance. Stamp the copy with what it was copied from; update-reminder.sh compares
  # the stamp with the checkout at session start. A linked install needs no stamp —
  # it IS the checkout — so a switch back to links removes it.
  if [ "$USE_COPY" -eq 1 ]; then
    {
      printf 'version=%s\n' "$(read_version "$REPO")"
      printf 'commit=%s\n' "$(git -C "$REPO" rev-parse HEAD 2>/dev/null || printf unknown)"
      printf 'source=%s\n' "$REPO"
    } >"$dir/.sota-install"
  else
    rm -f "$dir/.sota-install"
  fi
  ok "linked $linked skill(s) into $dir ($created new, $pruned pruned)$copy_note"
  [ "$kept" -eq 0 ] || warn "$kept skill name(s) in $dir are held by something this library did not install — kept as they were (see the warnings above)"
}

# --- which agents are on this machine? --------------------------------------
# Only the path every non-Claude agent documents: ~/.agents/skills is listed as a
# personal skills directory by Copilot CLI, Copilot in VS Code, Codex, Cursor and
# Gemini CLI (vendor docs fetched 2026-09-29 — docs/MULTI-AGENT.md has the table and
# URLs). Deliberately NOT ~/.copilot/skills as well: VS Code reads ~/.copilot,
# ~/.claude AND ~/.agents, so a third copy of every skill buys nothing.
# Copilot CLI, Codex and Gemini CLI do not DOCUMENT ~/.claude/skills (Copilot CLI's
# personal list is ~/.copilot and ~/.agents only; Codex and Gemini never mention it —
# an absence in docs, not a measured behaviour), so they are the ones whose presence
# makes the offer; Cursor and VS Code document reading ~/.claude/skills.
detected_agents() {
  local out=""
  [ -d "$COPILOT_DIR" ] && out="$out Copilot"
  [ -d "$CODEX_DIR" ]   && out="$out Codex"
  [ -d "$GEMINI_DIR" ]  && out="$out Gemini"
  [ -n "$(antigravity_skill_dirs)" ] && out="$out Antigravity"
  printf '%s' "${out# }"
}

# Antigravity's global skills directories, one per line, for each surface whose home
# exists here — never created on a machine without it. The 2.0 app/IDE home is
# ~/.gemini/config (also the legacy ~/.gemini/antigravity); the CLI's is
# ~/.gemini/antigravity-cli. Detection by directory, the same rule as every agent above.
antigravity_skill_dirs() {
  if [ -d "$AG_APP_HOME" ] || [ -d "$GEMINI_DIR/antigravity" ]; then printf '%s\n' "$AG_APP_HOME/skills"; fi
  if [ -d "$AG_CLI_HOME" ]; then printf '%s\n' "$AG_CLI_HOME/skills"; fi
  return 0
}

# --- the commands, as skills, for agents that read skills but not commands -------
# Claude Code runs commands/*.md from ~/.claude/commands (setup_commands); no other agent reads
# that folder, so under Copilot CLI /sota-init did not exist (2026-12-09). Copilot CLI
# runs a skill as /skill-name, so each command is written as <dir>/<name>/SKILL.md, rendered by
# scripts/command-as-skill.sh (verify-setup.sh check 1d renders it again and compares). Generated
# files, not links: a skill needs a `name` the command's frontmatter lacks. A marker file,
# .sota-command, marks the folders this installer wrote: a folder of the same name without it is
# someone else's and is never touched, and only marked folders are pruned.
install_command_skills() {  # $1 = an agent's skills dir
  local dir="$1" src="$REPO/commands" gen="$REPO/scripts/command-as-skill.sh"
  local f name d tmp n=0 new=0 pruned=0 names=""
  [ -d "$src" ] && [ -x "$gen" ] || return 0
  mkdir -p "$dir" 2>/dev/null || { warn "could not create $dir — skipping commands as skills"; return 0; }
  for f in "$src"/*.md; do
    [ -e "$f" ] || continue
    name="$(basename "$f" .md)"; d="$dir/$name"
    if { [ -e "$d" ] || [ -L "$d" ]; } && [ ! -f "$d/.sota-command" ]; then
      warn "$d exists and was not written by this installer — left alone, so /$name is not installed there"
      continue
    fi
    if ! { mkdir -p "$d" && tmp="$(mktemp "$d/.SKILL.md.XXXXXX")"; }; then
      warn "could not write into $d — /$name not installed there"; continue
    fi
    if ! "$gen" "$f" >"$tmp"; then
      rm -f "$tmp"; warn "could not render $f as a skill — /$name not installed in $dir"; continue
    fi
    [ -f "$d/SKILL.md" ] || new=$((new + 1))
    if ! { chmod 644 "$tmp" && mv -f "$tmp" "$d/SKILL.md" && printf '%s\n' "$f" >"$d/.sota-command"; }; then
      rm -f "$tmp"; warn "could not write $d/SKILL.md"; continue
    fi
    n=$((n + 1)); names="$names /$name"
  done
  for d in "$dir"/*/; do
    d="${d%/}"
    [ -f "$d/.sota-command" ] || continue
    [ -e "$src/$(basename "$d").md" ] && continue
    rm -f "$d/SKILL.md" "$d/.sota-command" "$d"/.SKILL.md.*
    if rmdir "$d" 2>/dev/null; then pruned=$((pruned + 1)); chg "pruned the skill of a removed command: $(basename "$d")"
    else warn "$d held files besides the generated skill — left in place"; fi
  done
  [ "$n" -gt 0 ] && ok "commands as skills:$names — in $dir ($new new, $pruned pruned)"
  return 0
}

# --- is Claude Code on this machine? ------------------------------------------
# Every ~/.claude write below is for Claude Code alone: the skills links, ~/.claude/commands,
# the CLAUDE.md directive, the hooks and the settings in ~/.claude/settings.json. On a machine
# running only Copilot CLI (2026-12-09) all of them were written, reported as installed, and read
# by nothing. scripts/claude-code-present.sh decides, from evidence ~/.claude itself is not (this
# installer creates it). An explicit --target claude|all, or a --project install, still writes
# them; a missing or failing helper keeps the old behaviour, Claude Code assumed.
CLAUDE_CODE=1; CLAUDE_EVIDENCE=""
if { [ "$INSTALL_TARGET" = auto ] || [ "$INSTALL_TARGET" = agents ]; } && [ "$TARGET" = "$HOME/.claude/skills" ] \
   && [ -x "$REPO/scripts/claude-code-present.sh" ]; then
  cc_rc=0
  CLAUDE_EVIDENCE="$("$REPO/scripts/claude-code-present.sh" "$HOME/.claude" 2>/dev/null)" || cc_rc=$?
  # Not found, and no other agent either (a fresh machine, Claude Code probably next): keep
  # the old default rather than install for nobody.
  [ "$cc_rc" -eq 1 ] && [ -n "$(detected_agents)" ] && CLAUDE_CODE=0
fi
# One line for every step this skips, so the reason is printed where the step would have been.
CLAUDE_SKIP_SAID=0
skip_claude() {  # $1 = what is not written; the full reason once, then a pointer to it
  if [ "$CLAUDE_SKIP_SAID" -eq 0 ]; then
    CLAUDE_SKIP_SAID=1
    log "skipped: $1 — Claude Code is not on this machine (${CLAUDE_EVIDENCE#Claude Code not found: }); SOTA_CLAUDE_CODE=1 writes the Claude Code side anyway"
  else
    log "skipped: $1 — no Claude Code (see above)"
  fi
}

section '🔗' 'Skills'
case "$INSTALL_TARGET" in
  claude|all) install_into "$TARGET" ;;
esac
want_agents=0
case "$INSTALL_TARGET" in
  agents|all) want_agents=1 ;;
  auto)
    found="$(detected_agents)"
    if [ "$CLAUDE_CODE" -eq 0 ]; then
      # No Claude Code, another agent present: the agents' directory is the install.
      skip_claude "skills links in $TARGET"
      want_agents=1
    else
      install_into "$TARGET"
    fi
    if [ "$want_agents" -eq 0 ] && [ -n "$found" ] && [ "$TARGET" = "$HOME/.claude/skills" ]; then
      if [ "$INTERACTIVE" -eq 1 ] || [ "$ASSUME_YES" -eq 1 ]; then
        ask_yn "Found $found, which do not document reading ~/.claude/skills — also link the skills into $AGENTS_TARGET (read by Copilot CLI, VS Code, Codex, Cursor, Gemini CLI) and into Antigravity's own skills directory where it is installed?" y && want_agents=1
      else
        # shellcheck disable=SC2088  # ~ is display text in the hint, not a path
        chg "found $found, which do not document reading ~/.claude/skills — re-run with --target all to link $AGENTS_TARGET too"
        skipped_offer "Skills for other agents" "links the skills where $found can read them" "\"$REPO/scripts/install.sh\" --target all"
      fi
    fi ;;
esac
if [ "$want_agents" -eq 1 ]; then
  install_into "$AGENTS_TARGET"
  install_command_skills "$AGENTS_TARGET"
  # Antigravity does not read ~/.claude/skills, and older versions do not read
  # ~/.agents/skills, so its own folders are linked too. Personal installs only: a --project install lands in <dir>/.agents/skills, which Antigravity
  # already reads as its workspace path.
  if [ "$TARGET" = "$HOME/.claude/skills" ]; then
    while IFS= read -r ag_dir; do
      [ -n "$ag_dir" ] && { install_into "$ag_dir"; install_command_skills "$ag_dir"; }
    done <<EOF_AG
$(antigravity_skill_dirs)
EOF_AG
  fi
fi

# --- profile convenience (personal install only) -----------------------------
if [ "$TARGET" = "$HOME/.claude/skills" ] && [ "$USE_COPY" -eq 0 ]; then
  prof="$(find "$REPO/profiles" -maxdepth 1 -name '*.md' ! -name 'example.md.template' 2>/dev/null | head -n1 || true)"
  if [ -n "$prof" ]; then
    mkdir -p "$HOME/.claude/profiles"
    dst="$HOME/.claude/profiles/$(basename "$prof")"
    if [ -e "$dst" ] && [ ! -L "$dst" ]; then
      # A real file (not our symlink) already lives there — never clobber it
      # silently; back up + ask, matching setup_claude_md's contract
      # (2026-07-10 audit Q-MED-5). Non-interactive default is 'n' (keep it).
      if ask_yn "$dst is a real file — back it up and replace with a link to the repo profile?" n; then
        backup "$dst"; ln -sfn "$prof" "$dst"; ok "linked profile: ~/.claude/profiles/$(basename "$prof")"
      else
        log "left existing ~/.claude/profiles/$(basename "$prof") untouched"
      fi
    else
      ln -sfn "$prof" "$dst"
      ok "linked profile: ~/.claude/profiles/$(basename "$prof")"
    fi
  else
    chg "no profile yet — cp profiles/example.md.template profiles/<you>.md, then re-run"
  fi
fi

# --- slash commands -----------------------------------------------------------
# Every file in commands/ is installed, not just one: the set brackets a working session
# (/sota-resume opens, /sota-close and /sota-report close it), /sota-init, which sets a repo up once, plus /sota-audit and its
# escalation /sota-deep-audit, /sota-deep-review, which judges the project instead of its defects, and /sota-auto, which runs the open items unattended. `/sota-report` is the load-bearing one for the library
# itself — it learns nothing from use unless a session that used it reports back (README,
# "Found a gap?"), which is why verify-setup checks it by name (1c) and the rest by
# denominator (1d). All of them ship where they are reachable from ANY project rather than
# only from this repo: a prompt you have to go and find is a prompt nobody runs at the end
# of a long session.
#
# User-level (~/.claude/commands) on purpose, never project-level: the report is written
# in the OTHER project, about work done there. Symlinked like the skills, so `--update`
# refreshes the text; `--copy` snapshots it for the same reason it snapshots skills.
setup_commands() {
  # $HOME/.claude, matching every other config write in this script. NOT derived from
  # $TARGET: --project moves the SKILLS to a repo, and a report command belongs to the
  # person, not the checkout. (CLAUDE_HOME does not exist here — using it wrote to
  # /commands, caught before it shipped.)
  local src="$REPO/commands" cmd_dir="$HOME/.claude/commands" n=0
  [ -d "$src" ] || return 0
  mkdir -p "$cmd_dir" 2>/dev/null || { warn "could not create $cmd_dir — skipping commands"; return 0; }
  for f in "$src"/*.md; do
    [ -e "$f" ] || continue
    local dest
    dest="$cmd_dir/$(basename "$f")"
    # A real file here is either a hand-edit or an older --copy install. Back it up
    # rather than clobbering: it is in the user's config dir, not ours.
    if [ -e "$dest" ] && [ ! -L "$dest" ]; then
      if [ "$USE_COPY" -eq 1 ]; then backup "$dest"; else
        backup "$dest"; rm -f "$dest"
      fi
    fi
    if if [ "$USE_COPY" -eq 1 ]; then cp -f "$f" "$dest"; else ln -sfn "$f" "$dest"; fi; then n=$((n + 1))
    else warn "could not write $dest — /$(basename "$f" .md) not installed"; fi
  done
  [ "$n" -gt 0 ] && ok "slash command(s) installed: $(cd "$src" && printf '/%s ' *.md | sed 's/\.md//g')— in $cmd_dir"
  return 0
}
section '💬' 'Slash commands'
if [ "$CLAUDE_CODE" -eq 1 ]; then setup_commands || true
else
  skip_claude "the commands in ~/.claude/commands"
  [ "$want_agents" -eq 1 ] && log "the commands are installed as skills in $AGENTS_TARGET (see Skills above): type /sota-init and so on"
fi

maybe_setup_routing
section '🔌' 'MCP server (optional)'
maybe_setup_mcp || true
maybe_check_copilot_hooks || true
# Independent of the routing opt-in on purpose: the listing budget matters MORE when
# always-on routing is declined, because that is exactly when per-skill auto-selection
# is the only path and a name-only entry has nothing to match on.
# Before the budget: the status line is what records the window the budget is sized against.
section '📟' 'Status line'
if [ "$CLAUDE_CODE" -eq 1 ]; then setup_statusline || true
else skip_claude "the status line in ~/.claude/settings.json"; fi
section '📏' 'Skill listing budget'
if [ "$CLAUDE_CODE" -eq 1 ]; then setup_listing_budget || true
else skip_claude "the skill-listing budget in ~/.claude/settings.json"; fi
section '📮' 'Field-report inbox'
if [ "$CLAUDE_CODE" -eq 1 ]; then setup_field_reports || true
else skip_claude "SOTA_FIELD_REPORTS in ~/.claude/settings.json (reports go to the command's default folder)"; fi
maybe_setup_precommit

section '✅' 'Done'
# The summary must not read clean while a feature was skipped for a missing tool
# (sota-shell-scripting rules/02 §6): the preflight's list, again, where it is read.
if [ -n "$TOOLS_MISSING" ]; then
  warn "done WITHOUT: $TOOLS_MISSING — see Required tools above; re-run after installing"
fi
printf '  %sTo update later:%s\n' "$C_DIM" "$C_RESET"
printf '    git -C "%s" pull   %s# existing skills update live (symlinks); then…%s\n' \
  "$REPO" "$C_DIM" "$C_RESET"
printf '    "%s/scripts/install.sh"   %s# …re-link to pick up any new skills%s\n' \
  "$REPO" "$C_DIM" "$C_RESET"
printf '  %sOr in one step:%s  %s"%s/scripts/update.sh"%s\n' \
  "$C_DIM" "$C_RESET" "$C_CYAN" "$REPO" "$C_RESET"
# Nothing here runs the verifier, and a pull that adds a skill creates no link —
# so "installed" and "complete" look identical until something compares the two.
# verify-setup's sections B-E audit the repo it is run FROM; run here, they audit this checkout's
# contributor gates, which a user who only installed has no reason to have (fresh Mac, 2026-12-02).
printf '  %sFull check of a project (repo context, gates, CI) — run it from inside the project:%s\n' \
  "$C_DIM" "$C_RESET"
printf '    %scd <your project> && "%s/scripts/verify-setup.sh"%s\n' \
  "$C_CYAN" "$REPO" "$C_RESET"

# --- did it actually take? ---------------------------------------------------
# Read-only, section A only, and NEVER fatal: this reports on the install, it does
# not gate it. A non-zero verifier must not abort a successful link run, and
# `set -e` would do exactly that without the guard.
if [ "$DO_VERIFY" -eq 1 ] && [ -x "$REPO/scripts/verify-setup.sh" ]; then
  section '🔎' 'Reachability'
  vrc=0
  "$REPO/scripts/verify-setup.sh" --reach-only || vrc=$?
  if [ "$vrc" -ne 0 ]; then
    warn "verify-setup reported a problem above — the link step succeeded, the reach did not"
  fi
fi

# Last on purpose: whoever reads only the end of the output, an agent above all, must meet it.
report_decisions
