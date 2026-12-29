#!/usr/bin/env bash
#
# verify-setup.sh — the DETERMINISTIC half of docs/VERIFY-SETUP.md.
#
# init-gates.sh and gen-agents-md.sh SET THINGS UP. This reports whether the
# result is real. "Configured" and "working" render identically: a
# .pre-commit-config.yaml with no installed hook is a file, not a control; a CI
# workflow whose every run is "skipped" is a gate on paper.
#
# READ-ONLY WITH RESPECT TO THE REPO AND YOUR CONFIGURATION. It creates, modifies and
# deletes nothing in either — run it on a repo you do not trust yet. The one exception
# is section F, which builds a throwaway fixture under $TMPDIR and removes it: a
# BEHAVIOURAL probe cannot be run against nothing. Every check reports what it
# OBSERVED; anything it could not actually run is UNVERIFIED with the reason, never a
# pass.
#
# WHAT STAYS IN THE PROMPT (docs/VERIFY-SETUP.md), because a script cannot do it:
#   - check 4's content judgement: does the agent file carry real build/test
#     commands, deviations and traps, or does it restate generic best practice?
#   - check 5b: are the agent file's factual CLAIMS still true? (Commands
#     existing is checkable; "pinned to 3.11" still being accurate is not.)
#   - check 11: the routing dry-run.
# This script does the rest — existence, resolution, installation state, and run
# history — which it does better than a prompt, and identically every time.
#
# Exit code: 1 if any check FAILed, else 0. UNVERIFIED does NOT fail the run —
# it means nobody watched the thing work, which is unknown, not broken. Do not
# read a 0 as "the setup is good" when the report carries UNVERIFIED rows.
#
# Portable to macOS bash 3.2 (no associative arrays, no mapfile).
set -euo pipefail

RUN_SAMPLE=60
# --reach-only: section A only. install.sh runs this after every install/update,
# where the repo-context and gate sections would report on whatever directory the
# installer happened to be invoked from — noise that trains people to ignore the
# whole report (docs/CONVENTIONS-LEDGER.md on gates that get disabled).
REACH_ONLY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --runs) RUN_SAMPLE="${2:?--runs needs a number}"; shift 2 ;;
    --reach-only) REACH_ONLY=1; shift ;;
    --no-color|--no-colour) VS_NO_COLOR=1; shift ;;
    -h|--help)
      echo "usage: verify-setup.sh [--runs N] [--reach-only]"
      echo "  --runs N       CI runs to sample for check 10 (default 60)"
      echo "  --reach-only   section A only: is the library actually reaching this machine?"
      echo
      echo "env: SOTA_SEARCHERS   space-separated searchers for section F"
      echo "                      (default: grep rg ugrep)"
      echo "     SOTA_VERIFY_OS     replaces \`uname -s\` for check 1i (testing: MINGW64_NT-10.0)"
      exit 0 ;;
    *) echo "unknown argument: $1 (try --help)" >&2; exit 2 ;;
  esac
done
case "$RUN_SAMPLE" in
  ''|*[!0-9]*) echo "--runs must be a positive integer, got: $RUN_SAMPLE" >&2; exit 2 ;;
esac

# This script's own checkout, resolved BEFORE the cd below: sections B-E audit whatever repo
# you run it from, and run from the library checkout itself they describe the library as a repo
# you contribute to (fresh Mac 2026-12-02: checks 9/9a FAILed for a user who only installed).
LIB_ROOT=$(cd "$(dirname "$0")/.." 2>/dev/null && pwd -P)
REPO_ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
cd "$REPO_ROOT"

CLAUDE_HOME="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"

# Is Claude Code on this machine? The rows that check only Claude Code's setup (its skills dir,
# listing budget, commands, hooks, CLAUDE.md) read N/A without it, rather than FAIL: on a
# machine running only Copilot CLI (2026-12-09) they reported the hooks missing, for an agent
# that was never there. One decision, shared with install.sh (scripts/claude-code-present.sh);
# a missing helper or an unexpected exit keeps every row live, so a broken helper cannot hide a
# FAIL. The rows each other agent reads (1d and 1e, which also read ~/.agents/skills, 1f, 1h,
# 2b, 2h, 3 and section B on) are never affected.
CLAUDE_CODE=1; CLAUDE_EVIDENCE="helper not found — Claude Code assumed"
if [ -n "$LIB_ROOT" ] && [ -x "$LIB_ROOT/scripts/claude-code-present.sh" ]; then
  _cc_rc=0
  CLAUDE_EVIDENCE="$("$LIB_ROOT/scripts/claude-code-present.sh" "$CLAUDE_HOME")" || _cc_rc=$?
  [ "$_cc_rc" -eq 1 ] && CLAUDE_CODE=0
fi

n_pass=0; n_fail=0; n_partial=0; n_unver=0; n_na=0; n_info=0

# --- Presentation -----------------------------------------------------------
# COLOUR AND SYMBOLS ARE TTY-ONLY, AND THAT IS LOAD-BEARING, NOT DECORATION.
# `check-negative-controls.sh` part B asserts on lines that START with the status
# word: `case "$line" in (FAIL*"$needle"*)`. Twelve probes depend on it. Because
# those probes capture output through `$( )`, stdout is not a TTY there, so the
# plain branch below runs and the bytes they match are unchanged. Decorating
# unconditionally would turn all twelve into FALSE PASS silently.
# sota-cli-ux rules/02 §2: pipe-safe by default, honour NO_COLOR and TERM=dumb.
USE_COLOR=0
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-}" != "dumb" ] && [ "${VS_NO_COLOR:-0}" != "1" ]; then
  USE_COLOR=1
fi

if [ "$USE_COLOR" = 1 ]; then
  C_RESET=$'\033[0m'; C_DIM=$'\033[2m'; C_BOLD=$'\033[1m'
  C_GREEN=$'\033[32m'; C_RED=$'\033[31m'; C_YELLOW=$'\033[33m'
  C_BLUE=$'\033[34m'; C_GREY=$'\033[90m'
else
  C_RESET=''; C_DIM=''; C_BOLD=''
  C_GREEN=''; C_RED=''; C_YELLOW=''; C_BLUE=''; C_GREY=''
fi

# <status> -> "<colour><symbol> STATUS<reset>", or the bare word when plain.
decorate() {
  [ "$USE_COLOR" = 1 ] || { printf '%s' "$1"; return; }
  case "$1" in
    PASS)       printf '%s' "${C_GREEN}✔ PASS${C_RESET}" ;;
    FAIL)       printf '%s' "${C_RED}${C_BOLD}✘ FAIL${C_RESET}" ;;
    PARTIAL)    printf '%s' "${C_YELLOW}▲ PART${C_RESET}" ;;
    UNVERIFIED) printf '%s' "${C_YELLOW}? UNVR${C_RESET}" ;;
    INFO)       printf '%s' "${C_BLUE}ℹ INFO${C_RESET}" ;;
    "N/A")      printf '%s' "${C_GREY}· N/A ${C_RESET}" ;;
    *)          printf '%s' "$1" ;;
  esac
}

row() {  # <status> <check> <evidence>
  # Claude Code's own rows, on a machine without it: N/A, with the reason in place of the
  # evidence. One choke point, so no check can forget it. The list is the rows that read only
  # $CLAUDE_HOME or Claude Code's hooks; 1d and 1e are not on it (both also read
  # ~/.agents/skills, which the other agents use).
  if [ "$CLAUDE_CODE" -eq 0 ]; then
    case "$2" in
      "1. "*|"1b. "*|"1c. "*|"1g. "*|"1i. "*|"1j. "*|"2. "*|"2c. "*|"2d. "*|"2e. "*|"2f. "*|"2g. "*)
        set -- "N/A" "$2" "Claude Code is not on this machine — ${CLAUDE_EVIDENCE#Claude Code not found: }; this row checks Claude Code only" ;;
    esac
  fi
  case "$1" in
    PASS)       n_pass=$((n_pass + 1)) ;;
    FAIL)       n_fail=$((n_fail + 1)) ;;
    PARTIAL)    n_partial=$((n_partial + 1)) ;;
    UNVERIFIED) n_unver=$((n_unver + 1)) ;;
    N/A)        n_na=$((n_na + 1)) ;;
    INFO)       n_info=$((n_info + 1)) ;;
  esac
  if [ "$USE_COLOR" = 1 ]; then
    # The status cell is a fixed 6 visible columns, so the label column still
    # aligns; %-11s cannot be used on a string carrying escapes.
    printf '%s  %-34s %s%s%s\n' "$(decorate "$1")" "$2" "$C_DIM" "$3" "$C_RESET"
  else
    printf '%-11s %-34s %s\n' "$1" "$2" "$3"
  fi
}

section() {
  if [ "$USE_COLOR" = 1 ]; then
    printf '\n%s== %s%s\n' "$C_BOLD" "$1" "$C_RESET"
  else
    printf '\n== %s\n' "$1"
  fi
}

echo "SOTA setup verification (read-only) — $REPO_ROOT"
if [ "$CLAUDE_CODE" -eq 1 ]; then echo "Claude Code: found ($CLAUDE_EVIDENCE)"
else echo "Claude Code: not found (${CLAUDE_EVIDENCE#Claude Code not found: }) — its rows read N/A; SOTA_CLAUDE_CODE=1 checks them anyway"; fi

# --- A. Is the library reaching this directory? ---------------------------
section "A. Library reach"

# Probe every install path, not one: personal, project, and plugin.
skill_dirs=""
for d in "$CLAUDE_HOME/skills" ".claude/skills" "$CLAUDE_HOME/plugins"; do
  [ -d "$d" ] && skill_dirs="$skill_dirs $d"
done
n_sota=0
router_seen=0
# Every installed skill NAME, newline-delimited with a leading newline so a lookup can
# match "\nNAME\n" exactly (bash 3.2 on macOS has no associative arrays).
seen_names=$'\n'
for d in $skill_dirs; do
  # -L: a symlinked skill dir is the recommended install, so follow links.
  while IFS= read -r s; do
    [ -n "$s" ] || continue
    # A skill is a dir holding SKILL.md. Plugin CONTAINER dirs match the name too --
    # plugins/cache/sota-skills, plugins/data/sota-skills-synced, plugins/synced/*/sota-skills --
    # and on 2026-10-07 five of them padded "48 found" past the 43 the checkout offers.
    [ -f "$s/SKILL.md" ] || continue
    n_sota=$((n_sota + 1))
    case "$(basename "$s")" in sota) router_seen=1 ;; esac
    seen_names="$seen_names$(basename "$s")"$'\n'
  done <<EOF
$(find -L "$d" -maxdepth 3 -type d -name 'sota' -o -maxdepth 3 -type d -name 'sota-*' 2>/dev/null || true)
EOF
done
# The denominator: what the checkout actually offers. Without it, "$n_sota
# skills" is a number with nothing to compare against.
#
# Resolve the library from THIS SCRIPT's own path, never from $REPO_ROOT. The
# first draft used $REPO_ROOT and was therefore inert in the place it matters
# most: run from a user's own project there is no ./skills, n_src stayed 0, the
# comparison silently did not happen and the row still said PASS. A check whose
# scope depends on the caller's cwd is the location-dependent silence in
# `sota-code-security` rules/11 — committed here by the fix for it.
LIB_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." 2>/dev/null && pwd) || LIB_ROOT=""
# A plugin install's skills sit at plugins/cache/<marketplace>/<plugin>/<version>/skills/<name>,
# six levels down, past the scan's -maxdepth 3, and walking deeper would count stale cache
# versions. Read the installed paths the way check 1b does (sibling sweep 2026-11-21: a
# plugin-only install, the README's primary one, read FAIL "contains no sota* skill").
if [ -n "$LIB_ROOT" ] && [ -f "$LIB_ROOT/scripts/skill-listing-sources.sh" ]; then
  while IFS=$'\t' read -r src _ f; do
    case "$src" in plugin:*) ;; *) continue ;; esac
    nm=$(basename "$(dirname "$f")")
    case "$nm" in sota|sota-*) ;; *) continue ;; esac
    case "$seen_names" in *$'\n'"$nm"$'\n'*) continue ;; esac
    n_sota=$((n_sota + 1))
    [ "$nm" = sota ] && router_seen=1
    seen_names="$seen_names$nm"$'\n'
  done <<EOF
$(CLAUDE_CONFIG_DIR="$CLAUDE_HOME" bash "$LIB_ROOT/scripts/skill-listing-sources.sh" --list 2>/dev/null || true)
EOF
fi
n_src=0
missing_names=""
if [ -n "$LIB_ROOT" ] && [ -d "$LIB_ROOT/skills" ]; then
  for s in "$LIB_ROOT"/skills/*/; do
    [ -d "$s" ] || continue
    n_src=$((n_src + 1))
    nm="$(basename "$s")"
    # Look the name up in what the scan above FOUND, at any depth it reached. The
    # previous lookup tested only "$d/$nm", one level down, and so could not see a
    # plugin install's nested copy.
    case "$seen_names" in
      *$'\n'"$nm"$'\n'*) ;;
      *) missing_names="${missing_names:+$missing_names, }$nm" ;;
    esac
  done
fi

if [ -z "$skill_dirs" ]; then
  row "FAIL" "1. sota skills reachable" "no skills dir found (looked in $CLAUDE_HOME/skills, .claude/skills, $CLAUDE_HOME/plugins)"
elif [ "$n_sota" -eq 0 ]; then
  row "FAIL" "1. sota skills reachable" "skills dir(s) exist but contain no sota* skill:$skill_dirs"
elif [ "$router_seen" -eq 0 ]; then
  row "PARTIAL" "1. sota skills reachable" "$n_sota sota* skills, but the 'sota' ROUTER is not among them — routing is what loads the rest"
elif [ -n "$missing_names" ]; then
  # A count with nothing to compare it against is not a check (rules/11 §2.2).
  # This one printed "41 sota* skills" and PASSED while the tree held 42: a
  # `git pull` updates every EXISTING symlink and can create none, so a newly
  # added skill stays uninstalled and silent. A missing skill has no symptom —
  # it looks like the model simply not choosing it.
  #
  # NAMES, not counts (2026-10-07). The count comparison above it read "48 sota*
  # skills (source offers 43)" and PASSED while sota-swift was not installed:
  # five plugin copies under ~/.claude/plugins outnumbered the one missing link.
  # Any count over a union of directories can be padded by another directory, so the
  # verdict now rests on every checkout skill's name being found somewhere.
  row "PARTIAL" "1. sota skills reachable" \
    "$n_sota sota* skills installed but $n_src in $LIB_ROOT/skills — $missing_names missing; re-run scripts/install.sh (a git pull cannot create a link)"
else
  src_note=""
  [ "$n_src" -gt 0 ] && src_note=" (source offers $n_src)"
  row "PASS" "1. sota skills reachable" "$n_sota sota* skills incl. the router, in:$skill_dirs$src_note"
fi

# --- 1b. Do the descriptions actually REACH the classifier? ----------------
#
# Check 1 answers "is the skill installed". This answers the question one layer
# further in, which has a different answer: Claude Code reserves a per-turn
# CHARACTER budget for the skill listing, `(contextTokens x 4) x
# skillListingBudgetFraction` with the fraction defaulting to 0.01 — 8,000 chars
# on a 200k-context model, shared across every skill from every source. Read out
# of the shipped 2.1.268 binary on 2026-09-11: over budget, entries are RANKED by
# recent usage and the ones that do not fit render as a bare `- name` with NO
# description. The skill is installed, correct, invocable by name, and carries no
# trigger text at all — so check 1 says PASS and auto-selection is dead.
#
# Never fatal: the real budget depends on the model's context window at runtime, which this
# script cannot know, and the user may have set the fraction deliberately. It reports the
# arithmetic and lets the operator judge: INFO, except UNVERIFIED when the window is unknown
# and decides the verdict (over at 200K, within at 1M). Field report 2026-12-13: a machine with
# no status line ran a fraction sized on the 200K guess, and nothing said which window applied.
#
# WHAT is measured comes from skill-listing-sources.sh (shared with the plugin hook and
# install.sh): personal skills, the signed-in account's synced set, each ENABLED plugin's
# install path, and the project's own. This check used to walk $skill_dirs with
# `find -maxdepth 3`, which reaches no plugin skill at all, and on 2026-09-29 it printed
# "38,642 chars, within the 56,000-char budget — PASS" on a machine whose listing held the
# library twice (a clone plus the sota-skills plugin) and ran ~88k before built-ins.
# PASS now needs the +25% built-in allowance to fit too, as the hook requires: built-in
# skills are compiled into the binary, so the on-disk figure alone is always optimistic.
listing_need=0; listing_dup=""; listing_breakdown=""; listing_window=200000; listing_wsrc=unknown
lister="${LIB_ROOT:+$LIB_ROOT/scripts/skill-listing-sources.sh}"
if [ -n "$lister" ] && [ -x "$lister" ]; then
  listing_sum="$("$lister" 2>/dev/null || true)"
  listing_need="$(printf '%s\n' "$listing_sum" | sed -n 's/^total=//p' | head -1)"
  listing_dup="$(printf '%s\n' "$listing_sum" | sed -n 's/^duplicate_library=//p' | head -1)"
  w="$(printf '%s\n' "$listing_sum" | sed -n 's/^window=//p' | head -1)"
  case "$w" in ''|*[!0-9]*) ;; *) listing_window="$w" ;; esac
  listing_wsrc="$(printf '%s\n' "$listing_sum" | sed -n 's/^window_source=//p' | head -1)"
  listing_breakdown="$(printf '%s\n' "$listing_sum" | sed -n 's/^\([a-z-]*\)_chars=\(.*\)/\1 \2/p' | sort | tr '\n' ',' | sed 's/,$//; s/,/, /g')"
fi
listing_need="${listing_need:-0}"
cfg_frac="$(jq -r '.skillListingBudgetFraction // empty' "$CLAUDE_HOME/settings.json" 2>/dev/null || true)"
eff_frac="${cfg_frac:-0.01}"
# The budget scales with the context window, and only a live session knows that. The
# lister's best evidence, in order: the window our status line last observed,
# CLAUDE_CODE_DISABLE_1M_CONTEXT, a `[1m]` model; otherwise 200K, the smaller one.
listing_budget="$(awk -v f="$eff_frac" -v w="$listing_window" 'BEGIN { printf "%d", w * 4 * f }')"
case "$listing_wsrc" in
  observed) wnote="${listing_window}-token context, as your status line last observed it" ;;
  disabled) wnote="200K context: CLAUDE_CODE_DISABLE_1M_CONTEXT=1" ;;
  model)    wnote="1M context: your model setting carries [1m]" ;;
  *)        wnote="200K context ASSUMED — window unknown (a 1M model has 5x this budget; scripts/statusline.sh records the real one)" ;;
esac
listing_est=$((listing_need * 125 / 100))
if [ -z "$lister" ] || [ ! -x "$lister" ]; then
  row "INFO" "1b. listing budget" "scripts/skill-listing-sources.sh not found beside this script — cannot measure"
elif [ "$listing_need" -eq 0 ]; then
  row "INFO" "1b. listing budget" "no SKILL.md descriptions found to measure — nothing to report"
elif [ "$listing_est" -le "$listing_budget" ]; then
  # The budget is Claude Code's. Copilot sets its own and documents none: in VS Code it gave
  # descriptions for 30 of 43 skills (to sota-privacy-compliance, ~26,900 chars of ours) and names
  # only for the rest, the same cut in two sessions (field report 2026-12-03). So say so where
  # Copilot is installed, rather than let a PASS here stand for every agent.
  lb_other=""
  [ -d "${COPILOT_HOME:-$HOME/.copilot}" ] && lb_other=" This is Claude Code's budget only: Copilot in VS Code was measured listing 30 of 43 with descriptions (2026-12-03); ask a fresh Copilot session to list its skills to see yours."
  row "PASS" "1b. listing budget" \
    "~${listing_est} chars incl. a 25% built-in allowance (on disk ${listing_need}: ${listing_breakdown}), within Claude Code's ${listing_budget}-char budget (fraction ${eff_frac}; ${wnote}).${lb_other}"
elif [ "$listing_wsrc" = unknown ] \
     && [ "$listing_est" -le "$(awk -v f="$eff_frac" 'BEGIN { printf "%d", 1000000 * 4 * f }')" ]; then
  # Over at the assumed 200K, within the budget at 1M: only the window decides, and only a live
  # session knows it. The status line records it (scripts/statusline.sh, offered by install.sh).
  row "UNVERIFIED" "1b. listing budget" \
    "~${listing_est} chars incl. a 25% built-in allowance (on disk ${listing_need}: ${listing_breakdown}): over a ${listing_budget}-char budget at a 200K context, within $(awk -v f="$eff_frac" 'BEGIN { printf "%d", 1000000 * 4 * f }') at 1M (fraction ${eff_frac}). The window decides, and it is unknown here: set the SOTA status line (scripts/install.sh --statusline), start one session, and re-run"
else
  # WHICH skills go dark, not just that some do. Measured 2026-10-08 in a fresh session (no usage
  # history): the cut was ALPHABETICAL -- 16 of 42, from sota-observability on, were name-only,
  # including sota-python, sota-testing, sota-shell-scripting and sota-threat-modeling. A
  # proportional estimate computed here was tried the same day and rejected: it said 35 of 43,
  # against that measured 16 of 42. So the row states the measurement and how to check a live
  # session, and computes nothing.
  row "INFO" "1b. listing budget" \
    "~${listing_est} chars incl. a 25% built-in allowance (on disk ${listing_need}: ${listing_breakdown}) vs a ${listing_budget}-char budget (fraction ${eff_frac}; ${wnote}) — over by $((listing_est - listing_budget)); the lowest-USED skills will be listed name-only, with no trigger text. Raise skillListingBudgetFraction (scripts/install.sh offers this) or disable skills you do not use. In one fresh session measured 2026-10-08 the cut was alphabetical: 16 of 42 SOTA skills from sota-observability on (incl. sota-python, sota-testing) went name-only. To check yours, ask the agent which sota skills it sees with no description"
fi

# --- 1g. the library is installed ONCE ---------------------------------------
# A clone link AND the sota-skills plugin: every skill listed twice, the library's
# budget share doubled, and two versions that can disagree about one rule. The fix is
# to remove a copy, not to raise the budget — which is why it is its own row rather
# than a line inside 1b. Field-reported 2026-09-29 (plugin 1.44.3 beside a 1.45.0 clone).
if [ -n "$listing_dup" ]; then
  row "PARTIAL" "1g. library installed once" \
    "installed twice — the '$listing_dup' plugin AND personal/project links; keep one: '/plugin uninstall $listing_dup@<marketplace>' keeps the clone"
else
  row "PASS" "1g. library installed once" "no plugin copy beside a personal/project one"
fi

# Always-on routing is THREE layers; report which of them are actually present.
directive=0; hook=0
# --- 1c. the report command is reachable ------------------------------------
# The library has NO TELEMETRY: it learns nothing from use unless a session that
# used it reports back, and `/sota-report` is that ask. An install where the
# skills reach the machine but the command does not is a library that can still
# be wrong and can no longer be told so — which is invisible, because everything
# it does do keeps working.
#
# Presence AND target, not presence alone: a stale copy from an older --copy
# install is a real file with old text, and reads identically to a live link
# ("configured" vs "working", the whole point of this script).
cmd_file="$CLAUDE_HOME/commands/sota-report.md"
# -L IS TESTED FIRST, and the order is the whole check. `-e` FOLLOWS a symlink, so
# `[ ! -e ]` is true for a dangling one — the first draft put it first and the
# dangling branch was unreachable dead code, reporting "not installed" for a link
# that exists and points nowhere. Caught by feeding it a dangling link rather than
# by reading it (`sota-code-security` rules/15 §2.2: prove every branch reachable).
if [ -L "$cmd_file" ]; then
  cmd_tgt="$(readlink "$cmd_file")"
  if [ -e "$cmd_file" ]; then
    row "PASS" "1c. report command installed" "/sota-report -> ${cmd_tgt} (symlink; --update refreshes it)"
  else
    row "FAIL" "1c. report command installed" \
      "/sota-report is a DANGLING symlink -> ${cmd_tgt} — the repo moved; re-run scripts/install.sh"
  fi
elif [ ! -e "$cmd_file" ]; then
  row "FAIL" "1c. report command installed" \
    "no $cmd_file — run scripts/install.sh; without it the library cannot be told when it is wrong"
elif grep -q 'SOTA-skills field report' "$cmd_file" 2>/dev/null; then
  row "PARTIAL" "1c. report command installed" \
    "/sota-report is a real file, not a link — a --copy snapshot that will NOT update; re-run install.sh"
else
  row "PARTIAL" "1c. report command installed" \
    "$cmd_file exists but does not look like ours — hand-edited or another tool's; left alone"
fi

# --- 1d. every command the checkout ships is installed ----------------------
# 1c proves ONE command, the one whose absence costs the library its only feedback
# channel. This is check 1's denominator idea applied to commands/: compare what is
# installed against what the checkout OFFERS. `git pull` refreshes every existing
# symlink and creates none, so a command added upstream stays uninstalled and
# silent — the identical failure that made check 1 grow a denominator after it
# printed "41 skills" over a tree of 42. PARTIAL, not FAIL: a missing workflow
# command costs a workflow; a missing /sota-report is the row above.
#
# Two places, each checked only where it applies. Claude Code reads $CLAUDE_HOME/commands. Every
# other agent gets each command as a SKILL, written by install.sh into ~/.agents/skills
# (scripts/command-as-skill.sh), checked wherever the library's skills are there: a generated copy,
# so it is rendered again and compared, and a copy a plain `git pull` left behind reads "stale".
n_cmd_src=0; missing_cmds=""; stale_cmds=""; cmd_where=""
cmd_agents_dir="$HOME/.agents/skills"; cmd_agents=0
[ -e "$cmd_agents_dir/sota" ] && cmd_agents=1
cmd_gen="$LIB_ROOT/scripts/command-as-skill.sh"
[ "$CLAUDE_CODE" -eq 1 ] && cmd_where="$CLAUDE_HOME/commands"
[ "$cmd_agents" -eq 1 ] && cmd_where="${cmd_where:+$cmd_where and }$cmd_agents_dir (as skills)"
if [ -n "$LIB_ROOT" ] && [ -d "$LIB_ROOT/commands" ]; then
  for c in "$LIB_ROOT"/commands/*.md; do
    [ -e "$c" ] || continue
    n_cmd_src=$((n_cmd_src + 1))
    cnm="$(basename "$c")"
    # -e follows the link, so a DANGLING link counts as missing here. That is
    # deliberate and it is why 1c exists separately: only that row distinguishes
    # "absent" from "points nowhere", and only for the command worth the words.
    if [ "$CLAUDE_CODE" -eq 1 ] && [ ! -e "$CLAUDE_HOME/commands/$cnm" ]; then
      missing_cmds="${missing_cmds:+$missing_cmds, }/${cnm%.md}"
    fi
    if [ "$cmd_agents" -eq 1 ]; then
      cskill="$cmd_agents_dir/${cnm%.md}/SKILL.md"
      if [ ! -f "$cskill" ]; then
        missing_cmds="${missing_cmds:+$missing_cmds, }/${cnm%.md} (as a skill)"
      else
        # Captured, not compared through <( ): a generator that fails must read as stale, never
        # as a match. $( ) strips trailing newlines from both sides alike.
        cexp=""
        if [ -x "$cmd_gen" ]; then cexp="$("$cmd_gen" "$c" 2>/dev/null)" || cexp=""; fi
        if [ -z "$cexp" ] || [ "$cexp" != "$(cat "$cskill")" ]; then
          stale_cmds="${stale_cmds:+$stale_cmds, }/${cnm%.md}"
        fi
      fi
    fi
  done
fi
if [ "$n_cmd_src" -eq 0 ]; then
  # Fails closed on an empty scope: 0 offered, 0 missing, PASS is the signature of
  # a check that verified nothing.
  row "INFO" "1d. commands match the checkout" \
    "no commands/ found under ${LIB_ROOT:-<unresolved>} — nothing to compare against"
elif [ -z "$cmd_where" ]; then
  row "N/A" "1d. commands match the checkout" \
    "no Claude Code, and no library skills in $cmd_agents_dir — nowhere the commands would be installed"
elif [ -n "$missing_cmds$stale_cmds" ]; then
  row "PARTIAL" "1d. commands match the checkout" \
    "$n_cmd_src offered${missing_cmds:+, missing: $missing_cmds}${stale_cmds:+, stale (older than the checkout): $stale_cmds} — re-run scripts/install.sh (a git pull creates no link and rewrites no generated skill)"
else
  row "PASS" "1d. commands match the checkout" \
    "all $n_cmd_src installed in $cmd_where"
fi

# --- 1e. is the install LIVE, or a snapshot? --------------------------------
# A copied skill directory reads identically to a linked one everywhere above — it
# is present, it is counted, it loads. It just never changes again: `git pull`
# updates links, not copies. Git Bash's `ln -s` makes a deep copy and exits 0 when
# Windows will not grant a symlink (msys2.org/docs/symlinks), so a default install
# there became a snapshot with no warning — field-reported 2026-09-29. Plugin
# installs are excluded: the plugin cache is a copy by design and updates itself.
n_real=0; n_linked=0
for d in "$CLAUDE_HOME/skills" "$HOME/.agents/skills" ".claude/skills"; do
  [ -d "$d" ] || continue
  for s in "$d"/sota "$d"/sota-*; do
    # A command installed as a skill (/sota-init …) is a generated folder by design, marked
    # .sota-command; 1d checks it is current. Counting it here read 7 commands as 7 snapshots.
    [ -f "$s/.sota-command" ] && continue
    if [ -L "$s" ]; then n_linked=$((n_linked + 1))
    elif [ -d "$s" ]; then n_real=$((n_real + 1)); fi
  done
done
if [ $((n_real + n_linked)) -eq 0 ]; then
  row "N/A" "1e. install is live" "no personal/project sota skills to inspect (plugin installs update themselves)"
elif [ "$n_real" -gt 0 ]; then
  # install.sh stamps a copy with the release it came from (.sota-install); say how
  # far behind the checkout it is when the stamp exists, since "a copy" alone does not.
  stale_note=""
  cur_v=""; [ -n "$LIB_ROOT" ] && [ -r "$LIB_ROOT/VERSION" ] && cur_v=$(tr -d '[:space:]' < "$LIB_ROOT/VERSION")
  for d in "$CLAUDE_HOME/skills" "$HOME/.agents/skills" ".claude/skills"; do
    [ -r "$d/.sota-install" ] || continue
    st_v=$(sed -n 's/^version=//p' "$d/.sota-install" | head -n 1)
    if [ -n "$cur_v" ] && [ -n "$st_v" ] && [ "$st_v" != "$cur_v" ]; then
      stale_note="$stale_note $d is a copy of $st_v, checkout is $cur_v;"
    fi
  done
  row "PARTIAL" "1e. install is live" \
    "$n_real of $((n_real + n_linked)) sota skill dirs are COPIES, not links — they will not update on git pull.${stale_note:+ STALE:$stale_note} Deliberate --copy? fine. Otherwise (Windows: enable Developer Mode) re-run scripts/install.sh"
else
  row "PASS" "1e. install is live" "all $n_linked sota skill dirs are symlinks — git pull updates them"
fi

# --- 1f. do the OTHER agents on this machine reach the library? ------------
# Copilot CLI, Codex and Gemini CLI do not document ~/.claude/skills; the one personal
# path all of them (and Cursor, and Copilot in VS Code) document is ~/.agents/skills
# — vendor docs fetched 2026-09-29, table in docs/MULTI-AGENT.md. So an install that
# passes check 1 is invisible to them, which is what the field report found.
# Detection is by the agent's home directory, honouring the documented overrides.
# A skill counts only where its SKILL.md is readable: an empty folder of the right name passed
# until 2026-12-20 (external review A13), as check 1 already required for ~/.claude/skills.
# PARTIAL, never FAIL: this library is native to Claude Code, and another agent
# being installed is not evidence the user wants the skills in it.
oa_found=""
[ -d "${COPILOT_HOME:-$HOME/.copilot}" ] && oa_found="$oa_found Copilot"
[ -d "${CODEX_HOME:-$HOME/.codex}" ]     && oa_found="$oa_found Codex"
[ -d "$HOME/.gemini" ]                   && oa_found="$oa_found Gemini"
oa_found="${oa_found# }"
oa_dir="$HOME/.agents/skills"
# Antigravity does not read ~/.claude/skills. Its 2.0 app and IDE read ~/.gemini/config/skills
# (legacy ~/.gemini/antigravity/skills), its CLI also ~/.gemini/antigravity-cli/skills, and both
# now read ~/.agents/skills last (antigravity.google/docs/skills, fetched 2026-12-26; not on that
# page on 2026-10-06). An older version may not, and this check cannot see the version, so each
# surface whose home exists must still reach the router through its OWN path.
ag_have=""; ag_lack=""
if [ -d "$HOME/.gemini/config" ] || [ -d "$HOME/.gemini/antigravity" ]; then
  if [ -f "$HOME/.gemini/config/skills/sota/SKILL.md" ] || [ -f "$HOME/.gemini/antigravity/skills/sota/SKILL.md" ]; then
    ag_have="Antigravity app/IDE"
  else ag_lack="Antigravity app/IDE (~/.gemini/config/skills)"; fi
fi
if [ -d "$HOME/.gemini/antigravity-cli" ]; then
  if [ -f "$HOME/.gemini/antigravity-cli/skills/sota/SKILL.md" ]; then
    ag_have="${ag_have:+$ag_have, }Antigravity CLI"
  else ag_lack="${ag_lack:+$ag_lack, }Antigravity CLI (~/.gemini/antigravity-cli/skills)"; fi
fi
if [ -z "$oa_found" ]; then
  row "N/A" "1f. other agents reach skills" "no Copilot CLI / Codex / Gemini CLI / Antigravity home found (~/.copilot, ~/.codex, ~/.gemini)"
elif [ -n "$ag_lack" ]; then
  row "PARTIAL" "1f. other agents reach skills" \
    "no sota router where $ag_lack looks first — Antigravity does not read ~/.claude/skills, and older versions do not read ~/.agents/skills; run scripts/install.sh --target all"
else
  oa_n=0; oa_missing=""
  if [ -n "$LIB_ROOT" ] && [ -d "$LIB_ROOT/skills" ]; then
    for s in "$LIB_ROOT"/skills/*/; do
      [ -d "$s" ] || continue
      nm="$(basename "$s")"
      if [ -f "$oa_dir/$nm/SKILL.md" ]; then oa_n=$((oa_n + 1)); else oa_missing="${oa_missing:+$oa_missing, }$nm"; fi
    done
  fi
  if [ ! -f "$oa_dir/sota/SKILL.md" ]; then
    row "PARTIAL" "1f. other agents reach skills" \
      "found $oa_found, but $oa_dir has no sota router — the one skills path they all document is empty; run scripts/install.sh --target all"
  elif [ -n "$oa_missing" ]; then
    row "PARTIAL" "1f. other agents reach skills" \
      "found $oa_found; $oa_n of $n_src skills in $oa_dir — missing: $oa_missing; re-run scripts/install.sh --target all"
  else
    row "PASS" "1f. other agents reach skills" "found $oa_found; all $oa_n skills in $oa_dir${ag_have:+; router reachable for $ag_have}"
  fi
fi

# --- 1h. the optional MCP server, for agents that call tools ----------------
# scripts/sota-mcp-server.py serves the library read-only over MCP. Every agent detected
# here also loads SKILL.md folders natively, so a missing registration is INFO with the
# command that adds it — never a failure. A registration whose server file is GONE is
# PARTIAL: that agent starts a server that cannot run, which is broken, not optional.
# File locations per vendor docs fetched 2026-10-07 (docs/MULTI-AGENT.md).
mcp_have=""; mcp_lack=""; mcp_stale=""
mcp_probe() {  # <label> <home that marks the agent installed> <config file>
  local label="$1" home="$2" f="$3" path
  [ -d "$home" ] || return 0
  path=""
  # `|| path=""`: a config that EXISTS but does not register the server makes grep exit 1, and
  # under pipefail that failed substitution was the last command of an && list -- set -e then
  # killed the whole script after check 1f, silently, exit 1 (found 2026-10-08 on a real
  # machine; the probe below had only ever deleted the file, never left one without the server).
  if [ -f "$f" ]; then
    # Read the whole quoted string: a checkout in a synced cloud folder has spaces in its path,
    # and a match that stopped at whitespace reported a live server as gone (2026-12-09).
    path="$(grep -oE '"[^"]*/scripts/sota-mcp-server\.py"' "$f" 2>/dev/null | head -n 1 | tr -d '"')" || path=""
    [ -n "$path" ] || path="$(grep -oE '[^"[:space:]]*/scripts/sota-mcp-server\.py' "$f" 2>/dev/null | head -n 1)" || path=""
  fi
  if [ -z "$path" ]; then mcp_lack="${mcp_lack:+$mcp_lack, }$label"
  elif [ ! -f "$path" ]; then mcp_stale="${mcp_stale:+$mcp_stale, }$label ($path)"
  else mcp_have="${mcp_have:+$mcp_have, }$label"; fi
}
mcp_probe Copilot     "${COPILOT_HOME:-$HOME/.copilot}" "${COPILOT_HOME:-$HOME/.copilot}/mcp-config.json"
mcp_probe Codex       "${CODEX_HOME:-$HOME/.codex}"     "${CODEX_HOME:-$HOME/.codex}/config.toml"
mcp_probe "Gemini CLI" "$HOME/.gemini"                  "$HOME/.gemini/settings.json"
if [ -d "$HOME/.gemini/config" ] || [ -d "$HOME/.gemini/antigravity-cli" ] || [ -d "$HOME/.gemini/antigravity" ]; then
  mcp_probe Antigravity "$HOME/.gemini" "$HOME/.gemini/config/mcp_config.json"
fi
mcp_probe Cursor      "$HOME/.cursor"                   "$HOME/.cursor/mcp.json"
if [ -z "$mcp_have$mcp_lack$mcp_stale" ]; then
  row "N/A" "1h. MCP server (optional)" "no Copilot / Codex / Gemini CLI / Antigravity / Cursor home found — Claude Code reads the skills natively"
elif [ -n "$mcp_stale" ]; then
  row "PARTIAL" "1h. MCP server (optional)" \
    "registered but the server file is gone: $mcp_stale — re-run scripts/install.sh --mcp from your current checkout"
elif [ -n "$mcp_lack" ]; then
  row "INFO" "1h. MCP server (optional)" \
    "not registered for: $mcp_lack${mcp_have:+ (registered: $mcp_have)}. Optional — these agents load the skills directly. To add the read-only tool path: scripts/install.sh --mcp"
else
  row "PASS" "1h. MCP server (optional)" "registered for: $mcp_have"
fi

# --- 1j. status line (optional) ----------------------------------------------------------
# Optional, so a missing one is INFO with the command, and somebody's own is INFO too: install.sh
# never replaces it. Until 2026-12-29 nothing here named it, so an update run by an agent read
# FAIL 0 while its user wondered where the status line was. One whose script is gone is PARTIAL:
# it is set up and shows nothing.
sl_cmd="$(jq -r '.statusLine.command // empty' "$CLAUDE_HOME/settings.json" 2>/dev/null || true)"
sl_path="$sl_cmd"
case "$sl_path" in \"*\") sl_path="${sl_path#\"}"; sl_path="${sl_path%\"}" ;; esac
if ! command -v jq >/dev/null 2>&1; then
  row "INFO" "1j. status line (optional)" "jq not found, so settings.json cannot be read, and the SOTA status line needs jq to run"
elif [ -z "$sl_cmd" ]; then
  row "INFO" "1j. status line (optional)" \
    "not set. It shows which skills a session used and records the real context window. To set it: scripts/install.sh --statusline"
elif [ -n "$LIB_ROOT" ] && [ "$sl_path" -ef "$LIB_ROOT/scripts/statusline.sh" ]; then
  row "PASS" "1j. status line (optional)" "the SOTA status line is set"
elif case "$sl_path" in /*/statusline.sh) [ ! -e "$sl_path" ] ;; *) false ;; esac; then
  row "PARTIAL" "1j. status line (optional)" "statusLine runs $sl_path, which is gone, so nothing is shown — point it at this checkout's scripts/statusline.sh"
else
  row "INFO" "1j. status line (optional)" "you have your own; install.sh leaves it as is. It does not record the context window unless it calls scripts/statusline.sh"
fi

# --- 1i. Windows: what breaks the hooks there while every other row reads PASS -----------
# Runs only under Git Bash, MSYS2 or Cygwin (uname -s); SOTA_VERIFY_OS replaces uname for the
# part-B probes. Each item is a behaviour, not a file check:
#  - python3 must RUN. Every library hook starts as `#!/usr/bin/env python3` or `python3 …`.
#    Rows 2c/2d/2f/2g ask only `command -v python3`, which misses a Python installed solely as
#    `python` or `py` (no python3 at all) and, on Windows, finds an App Execution Alias in
#    …/WindowsApps that no installed Python backs (found, runs nothing; the alias's exact
#    output and exit code are not measured here). 3.9 is the floor the scripts are written for.
#  - the hook scripts' first line must not end in CR: the checkout's .gitattributes keeps
#    *.sh/*.py LF, but a copy that bypassed git (a zip download, an editor's save) can carry
#    CRLF, and `#!/usr/bin/env python3\r` names no program.
#  - tracked symlinks (CLAUDE.md, GEMINI.md -> AGENTS.md) checked out as text files mean
#    core.symlinks is off in the checkout. Contributors only: INFO, never PARTIAL.
win_os="${SOTA_VERIFY_OS:-$(uname -s 2>/dev/null || echo unknown)}"
case "$win_os" in
  MINGW*|MSYS*|CYGWIN*) win=1 ;;
  *) win=0 ;;
esac
if [ "$win" -eq 0 ]; then
  row "N/A" "1i. Windows" "not Windows ($win_os)"
else
  win_bad=""; win_info=""
  win_py=$(command -v python3 2>/dev/null || true)
  if [ -z "$win_py" ]; then
    win_bad="python3 is not on PATH, and every library hook starts through python3: a Python installed only as \`python\` or \`py\` cannot run them (install one that provides python3, or put a python3 on Git Bash's PATH)"
  elif ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 3)' >/dev/null 2>&1; then
    case "$win_py" in
      *WindowsApps*) win_why=" ($win_py is an App Execution Alias; with no Python installed behind it, it runs nothing)" ;;
      *) win_why=" ($win_py)" ;;
    esac
    win_bad="python3 on PATH does not run Python 3.9 or later$win_why, so the library's hooks cannot start"
  fi
  win_crlf=""
  for f in plugin-routing-hook.sh plugin-notice.sh plugin-budget-check.sh update-reminder.sh \
           code-rules-hook.py action-rules-hook.py memory-guard-hook.py zsh-equals-hook.py; do
    [ -f "$LIB_ROOT/scripts/$f" ] || continue
    win_first=""
    IFS= read -r win_first < "$LIB_ROOT/scripts/$f" || true
    case "$win_first" in *$'\r') win_crlf="${win_crlf:+$win_crlf, }$f" ;; esac
  done
  if [ -n "$win_crlf" ]; then
    win_bad="${win_bad:+$win_bad; }CRLF line endings in $win_crlf: the first line names a program ending in a carriage return, so the hook cannot start (re-clone with git, which applies the checkout's .gitattributes)"
  fi
  if [ -e "$LIB_ROOT/.git" ]; then
    for f in CLAUDE.md GEMINI.md; do
      case "$(git -C "$LIB_ROOT" ls-files -s -- "$f" 2>/dev/null || true)" in
        120000*) [ -L "$LIB_ROOT/$f" ] || win_info="${win_info:+$win_info, }$f" ;;
      esac
    done
  fi
  if [ -n "$win_info" ]; then
    win_info="tracked links checked out as text files in the library checkout ($win_info): git core.symlinks is off there, so editing one does not edit AGENTS.md. Matters only to contributors; see sota-docs-workflow rules/01 §10"
  fi
  if [ -n "$win_bad" ]; then
    row "PARTIAL" "1i. Windows" "$win_bad${win_info:+. Also: $win_info}"
  elif [ -n "$win_info" ]; then
    row "INFO" "1i. Windows" "python3 runs ($win_py), hook scripts are LF. $win_info"
  else
    row "PASS" "1i. Windows" "python3 runs ($win_py), hook scripts are LF"
  fi
fi

# The plugin's hooks are found by its hooks.json on disk, which stays there when the plugin is switched
# off in settings ("enabledPlugins": {"sota-skills@...": false}), and then none of them runs (external
# review of v1.68.2, F-10). An explicit false for every sota-skills@ key counts as off; a missing key
# is not read as off, since the settings a plugin install writes are not verified here.
plugin_dir="$CLAUDE_HOME/plugins"
if [ -f "$CLAUDE_HOME/settings.json" ] && command -v jq >/dev/null 2>&1 \
  && [ "$(jq -r '[(.enabledPlugins // {}) | to_entries[] | select(.key | startswith("sota-skills@")) | .value]
                 | if length > 0 and all(. == false) then "off" else "" end' "$CLAUDE_HOME/settings.json" 2>/dev/null)" = off ]; then
  plugin_dir="$CLAUDE_HOME/plugins/.sota-skills-switched-off"   # a path with no hooks.json under it
fi
[ -f "$CLAUDE_HOME/CLAUDE.md" ] && grep -qi 'sota' "$CLAUDE_HOME/CLAUDE.md" 2>/dev/null && directive=1
if [ -f "$CLAUDE_HOME/settings.json" ]; then
  # Substring test, not a JSON parse: the hook may be a shell one-liner, a script
  # path, or a wrapper, and any of those is a working injection.
  if grep -qi 'UserPromptSubmit' <<<"$(tr -d '\n' < "$CLAUDE_HOME/settings.json")" \
     && grep -qi 'sota' "$CLAUDE_HOME/settings.json"; then
    hook=1
  fi
fi
# The plugin ships the same reminder as its own UserPromptSubmit hook since 2026-10-08
# (scripts/plugin-routing-hook.sh), ON unless SOTA_ROUTING_HOOK=off. Found by the plugin's
# hooks.json naming that script, unless settings switch the plugin off ($plugin_dir, above).
if [ "$hook" -eq 0 ] && [ -d "$plugin_dir" ]; then
  case "${SOTA_ROUTING_HOOK:-on}" in
    off | OFF | 0 | false | FALSE | no) ;;
    *) if [ -n "$(find -L "$plugin_dir" -maxdepth 7 -path '*hooks/hooks.json' -exec grep -l 'plugin-routing-hook.sh' {} + 2>/dev/null)" ]; then
         hook=1
       fi ;;
  esac
fi
if [ "$directive" -eq 1 ] && [ "$hook" -eq 1 ]; then
  row "PASS" "2. always-on routing" "CLAUDE.md directive + UserPromptSubmit hook mentioning sota"
elif [ "$directive" -eq 1 ]; then
  row "PARTIAL" "2. always-on routing" "CLAUDE.md directive only — routing depends on the model reading it, not on per-prompt injection"
elif [ "$hook" -eq 1 ]; then
  row "PARTIAL" "2. always-on routing" "UserPromptSubmit hook only — no global directive in $CLAUDE_HOME/CLAUDE.md"
else
  row "FAIL" "2. always-on routing" "neither a sota directive in CLAUDE.md nor a UserPromptSubmit hook — routing depends on how each prompt is phrased"
fi

# --- 2c. the code-rules hook (ROADMAP 73 (m), on by default since 2026-10-12) ---
# A PostToolUse hook on Edit|Write|MultiEdit that names the rules file for what the code just
# written does. The plugin registers it; install.sh --routing offers it with "yes" preselected.
# Missing is PARTIAL, not INFO (changed 2026-10-12): it is the shipped default and the largest
# measured lever -- sota-agent-evals v10, rule tests 0.698 with no hook (v7 `installed`) -> 0.906
# with it, at about +68% cost per run (in-sample; on fresh tasks, v14 on cases-v5, the hook plus
# the router table moved nothing: 0.667 in both arms). INFO only when it is
# turned off on purpose (SOTA_CODE_RULES_HOOK=off). A registration whose script path is gone runs
# nothing on every edit, so that is PARTIAL too. A plugin copy too old to carry the hook is named,
# because a plugin updates only on a release.
cr_have=""; cr_stale=""
for s in "$CLAUDE_HOME/settings.json" "$CLAUDE_HOME/settings.local.json"; do
  [ -f "$s" ] || continue
  grep -q 'code-rules-hook\.py' "$s" 2>/dev/null || continue
  cr_have="${cr_have:+$cr_have, }$(basename "$s")"
  while IFS= read -r cr_p; do
    [ -n "$cr_p" ] && [ ! -f "$cr_p" ] && cr_stale="${cr_stale:+$cr_stale, }$cr_p"
  done <<EOF_CR
$(grep -o '/[^"]*code-rules-hook\.py' "$s" 2>/dev/null || true)
EOF_CR
done
cr_oldplugin=0
if [ -d "$plugin_dir" ]; then
  if [ -n "$(find -L "$plugin_dir" -maxdepth 7 -path '*hooks/hooks.json' \
       -exec grep -l 'code-rules-hook\.py' {} + 2>/dev/null)" ]; then
    cr_have="${cr_have:+$cr_have, }the plugin"
  elif [ -n "$(find -L "$plugin_dir" -maxdepth 7 -path '*sota-skills*/hooks/hooks.json' 2>/dev/null)" ]; then
    cr_oldplugin=1   # the sota-skills plugin is here, in a version from before the hook
  fi
fi
case "${SOTA_CODE_RULES_HOOK:-on}" in
  off | OFF | 0 | false | FALSE | no) cr_off=1 ;;
  *) cr_off=0 ;;
esac
if [ -n "$cr_stale" ]; then
  row "PARTIAL" "2c. code-rules hook" \
    "registered but the script is gone: $cr_stale — re-run scripts/install.sh --routing from your current checkout"
elif [ -n "$cr_have" ] && [ "$cr_off" -eq 1 ]; then
  row "INFO" "2c. code-rules hook" "registered ($cr_have) but turned off by SOTA_CODE_RULES_HOOK=${SOTA_CODE_RULES_HOOK}"
elif [ -n "$cr_have" ] && ! command -v python3 >/dev/null 2>&1; then
  row "PARTIAL" "2c. code-rules hook" "registered ($cr_have) but python3 is not on PATH — it cannot run"
elif [ -n "$cr_have" ]; then
  row "PASS" "2c. code-rules hook" "registered by: $cr_have"
elif [ "$cr_off" -eq 1 ]; then
  row "INFO" "2c. code-rules hook" "not installed, and turned off by SOTA_CODE_RULES_HOOK=${SOTA_CODE_RULES_HOOK} — a deliberate opt-out"
else
  cr_fix="scripts/install.sh --routing"
  [ "$cr_oldplugin" -eq 1 ] && cr_fix="$cr_fix, or update the plugin (your copy predates the hook): /plugin update sota-skills@sota-skills"
  row "PARTIAL" "2c. code-rules hook" \
    "not installed — below the default setup. What it costs: in measured agent runs without it, agents applied the security rules a task needed in 0.698 of rule tests, against 0.906 with it; the misses cluster in SSRF checks, CSV formula guards, login throttling, rate limits and session lifetimes (sota-agent-evals v7/v10; clusters from its cases-v4 calibration; in-sample; on fresh tasks, v14, it plus the router table moved nothing). Having it costs about +68% per agent run. Add it: $cr_fix"
fi

# --- 2f. the action-rules hook (ROADMAP 98, on by default since v1.56.0) ---
# A PreToolUse hook on Bash keyed on what a command does: it refuses a signing command once per
# session, so the person's PIN attempts are planned, and names the owning rules for a CI file
# written from the shell, an image push and a vulnerability scan. The plugin registers it;
# install.sh --routing offers it, and a `git pull` on a clone install registers nothing, so a
# missing registration is PARTIAL (ROADMAP 100). INFO only when turned off on purpose
# (SOTA_ACTION_RULES_HOOK=off). A registration whose script is gone runs nothing, so PARTIAL too.
ar_have=""; ar_stale=""
for s in "$CLAUDE_HOME/settings.json" "$CLAUDE_HOME/settings.local.json"; do
  [ -f "$s" ] || continue
  grep -q 'action-rules-hook\.py' "$s" 2>/dev/null || continue
  ar_have="${ar_have:+$ar_have, }$(basename "$s")"
  while IFS= read -r ar_p; do
    [ -n "$ar_p" ] && [ ! -f "$ar_p" ] && ar_stale="${ar_stale:+$ar_stale, }$ar_p"
  done <<EOF_AR
$(grep -o '/[^"]*action-rules-hook\.py' "$s" 2>/dev/null || true)
EOF_AR
done
ar_oldplugin=0
if [ -d "$plugin_dir" ]; then
  if [ -n "$(find -L "$plugin_dir" -maxdepth 7 -path '*hooks/hooks.json' \
       -exec grep -l 'action-rules-hook\.py' {} + 2>/dev/null)" ]; then
    ar_have="${ar_have:+$ar_have, }the plugin"
  elif [ -n "$(find -L "$plugin_dir" -maxdepth 7 -path '*sota-skills*/hooks/hooks.json' 2>/dev/null)" ]; then
    ar_oldplugin=1   # the sota-skills plugin is here, in a version from before the hook (< v1.56.0)
  fi
fi
case "${SOTA_ACTION_RULES_HOOK:-on}" in
  off | OFF | 0 | false | FALSE | no) ar_off=1 ;;
  *) ar_off=0 ;;
esac
if [ -n "$ar_stale" ]; then
  row "PARTIAL" "2f. action-rules hook" \
    "registered but the script is gone: $ar_stale — re-run scripts/install.sh --routing from your current checkout"
elif [ -n "$ar_have" ] && [ "$ar_off" -eq 1 ]; then
  row "INFO" "2f. action-rules hook" "registered ($ar_have) but turned off by SOTA_ACTION_RULES_HOOK=${SOTA_ACTION_RULES_HOOK}"
elif [ -n "$ar_have" ] && ! command -v python3 >/dev/null 2>&1; then
  row "PARTIAL" "2f. action-rules hook" "registered ($ar_have) but python3 is not on PATH — it cannot run"
elif [ -n "$ar_have" ]; then
  row "PASS" "2f. action-rules hook" "registered by: $ar_have"
elif [ "$ar_off" -eq 1 ]; then
  row "INFO" "2f. action-rules hook" "not installed, and turned off by SOTA_ACTION_RULES_HOOK=${SOTA_ACTION_RULES_HOOK} — a deliberate opt-out"
else
  ar_fix="scripts/install.sh --routing"
  [ "$ar_oldplugin" -eq 1 ] && ar_fix="$ar_fix, or update the plugin (your copy predates the hook): /plugin update sota-skills@sota-skills"
  row "PARTIAL" "2f. action-rules hook" \
    "not installed — below the default setup. Without it a signing command (git commit -S, git tag -s, gpg --sign) runs before anyone has read the PIN counter or named the prompts, so a failed or timed-out attempt spends one of the person's tries, and a CI file written from the shell or an image push gets no pointer to its rules. Add it: $ar_fix"
fi

# --- 2g. the memory guard (on by default since 2026-11-25) ---
# A PreToolUse hook on Bash that asks before rm, mv, rmdir, unlink or ln touches an agent memory
# folder (sota-docs-workflow rules/06 §4: a memory "move" deleted the only copy of a project's notes
# with the warning already written down). The plugin registers it; install.sh --routing offers it.
# Same shape as 2f: absent is PARTIAL, absent and turned off on purpose (SOTA_MEMORY_GUARD=off) is
# INFO, and a registration whose script is gone is PARTIAL. `grep . >/dev/null` reads the whole
# stream, never `grep -q`, which can end a producer early and read as "no match" under pipefail.
mg_have=""; mg_stale=""
for s in "$CLAUDE_HOME/settings.json" "$CLAUDE_HOME/settings.local.json"; do
  [ -f "$s" ] || continue
  grep 'memory-guard-hook\.py' "$s" >/dev/null 2>&1 || continue
  mg_have="${mg_have:+$mg_have, }$(basename "$s")"
  while IFS= read -r mg_p; do
    [ -n "$mg_p" ] && [ ! -f "$mg_p" ] && mg_stale="${mg_stale:+$mg_stale, }$mg_p"
  done <<EOF_MG
$(grep -o '/[^"]*memory-guard-hook\.py' "$s" 2>/dev/null || true)
EOF_MG
done
mg_oldplugin=0
if [ -d "$plugin_dir" ]; then
  if find -L "$plugin_dir" -maxdepth 7 -path '*hooks/hooks.json' \
       -exec grep -l 'memory-guard-hook\.py' {} + 2>/dev/null | grep . >/dev/null; then
    mg_have="${mg_have:+$mg_have, }the plugin"
  elif find -L "$plugin_dir" -maxdepth 7 -path '*sota-skills*/hooks/hooks.json' 2>/dev/null | grep . >/dev/null; then
    mg_oldplugin=1   # the sota-skills plugin is here, in a version from before the guard
  fi
fi
case "${SOTA_MEMORY_GUARD:-on}" in
  off | OFF | 0 | false | FALSE | no) mg_off=1 ;;
  *) mg_off=0 ;;
esac
if [ -n "$mg_stale" ]; then
  row "PARTIAL" "2g. memory guard" \
    "registered but the script is gone: $mg_stale — re-run scripts/install.sh --routing from your current checkout"
elif [ -n "$mg_have" ] && [ "$mg_off" -eq 1 ]; then
  row "INFO" "2g. memory guard" "registered ($mg_have) but turned off by SOTA_MEMORY_GUARD=${SOTA_MEMORY_GUARD}"
elif [ -n "$mg_have" ] && ! command -v python3 >/dev/null 2>&1; then
  row "PARTIAL" "2g. memory guard" "registered ($mg_have) but python3 is not on PATH — it cannot run"
elif [ -n "$mg_have" ]; then
  row "PASS" "2g. memory guard" "registered by: $mg_have"
elif [ "$mg_off" -eq 1 ]; then
  row "INFO" "2g. memory guard" "not installed, and turned off by SOTA_MEMORY_GUARD=${SOTA_MEMORY_GUARD} — a deliberate opt-out"
else
  mg_fix="scripts/install.sh --routing"
  [ "$mg_oldplugin" -eq 1 ] && mg_fix="$mg_fix, or update the plugin (your copy predates the guard): /plugin update sota-skills@sota-skills"
  row "PARTIAL" "2g. memory guard" \
    "not installed — below the default setup. Without it nothing asks before rm, mv or ln changes an agent memory folder, and a move onto a path that is already a symlink deletes the real store. Add it: $mg_fix"
fi

# --- 2d. the zsh EQUALS hook (on by default since 2026-10-21) ---
# A PreToolUse hook on Bash that refuses a command zsh would cut short: an unquoted `=word`
# expands to a command path or aborts the whole list (`echo =====` -> "==== not found", and
# nothing after it runs). Only meaningful when the agent's shell is zsh, found in the hook's own
# order (scripts/zsh-equals-hook.py agent_shell): CLAUDE_CODE_SHELL when it is an executable
# bash/zsh, else $SHELL when it is bash or zsh, else the first zsh then bash on PATH. Missing on a
# zsh agent is PARTIAL: a `git pull` on a symlink install brings the script and registers nothing
# (field-reported 2026-10-22: the cut recurred with the rule loaded and the hook unwired). The
# plugin registers it; install.sh --routing offers it.
eq_shell=""
eq_name=${CLAUDE_CODE_SHELL:-}; eq_name=${eq_name##*/}
case "$eq_name" in
  bash | zsh) [ -x "$CLAUDE_CODE_SHELL" ] && eq_shell=$eq_name ;;
esac
if [ -z "$eq_shell" ]; then
  eq_name=${SHELL:-}; eq_name=${eq_name##*/}
  case "$eq_name" in bash | zsh) eq_shell=$eq_name ;; esac
fi
if [ -z "$eq_shell" ]; then
  if command -v zsh >/dev/null 2>&1; then eq_shell=zsh
  elif command -v bash >/dev/null 2>&1; then eq_shell=bash; fi
fi
eq_have=""; eq_stale=""
for s in "$CLAUDE_HOME/settings.json" "$CLAUDE_HOME/settings.local.json"; do
  [ -f "$s" ] || continue
  grep -q 'zsh-equals-hook\.py' "$s" 2>/dev/null || continue
  eq_have="${eq_have:+$eq_have, }$(basename "$s")"
  while IFS= read -r eq_p; do
    [ -n "$eq_p" ] && [ ! -f "$eq_p" ] && eq_stale="${eq_stale:+$eq_stale, }$eq_p"
  done <<EOF_EQ
$(grep -o '/[^"]*zsh-equals-hook\.py' "$s" 2>/dev/null || true)
EOF_EQ
done
if [ -d "$plugin_dir" ] && [ -n "$(find -L "$plugin_dir" -maxdepth 7 -path '*hooks/hooks.json' \
     -exec grep -l 'zsh-equals-hook\.py' {} + 2>/dev/null)" ]; then
  eq_have="${eq_have:+$eq_have, }the plugin"
fi
case "${SOTA_ZSH_EQUALS_HOOK:-}" in
  off | OFF | 0 | false | FALSE | no) eq_off=1 ;;
  *) eq_off=0 ;;
esac
if [ -n "$eq_stale" ]; then
  row "PARTIAL" "2d. zsh EQUALS hook" \
    "registered but the script is gone: $eq_stale — re-run scripts/install.sh --routing from your current checkout"
elif [ "$eq_shell" != zsh ]; then
  row "INFO" "2d. zsh EQUALS hook" "not needed: the agent's shell is ${eq_shell:-unknown}, not zsh${eq_have:+ (registered by: $eq_have; it stays silent)}"
elif [ -n "$eq_have" ] && [ "$eq_off" -eq 1 ]; then
  row "INFO" "2d. zsh EQUALS hook" "registered ($eq_have) but turned off by SOTA_ZSH_EQUALS_HOOK=${SOTA_ZSH_EQUALS_HOOK}"
elif [ -n "$eq_have" ] && ! command -v python3 >/dev/null 2>&1; then
  row "PARTIAL" "2d. zsh EQUALS hook" "registered ($eq_have) but python3 is not on PATH — it cannot run"
elif [ -n "$eq_have" ]; then
  row "PASS" "2d. zsh EQUALS hook" "registered by: $eq_have"
elif [ "$eq_off" -eq 1 ]; then
  row "INFO" "2d. zsh EQUALS hook" "not installed, and turned off by SOTA_ZSH_EQUALS_HOOK=${SOTA_ZSH_EQUALS_HOOK} — a deliberate opt-out"
else
  row "PARTIAL" "2d. zsh EQUALS hook" \
    "not installed, and the agent's shell is zsh. Without it a command zsh cuts or misreads (set -- \$p, --include=*.md, and echo ===== on Claude Code before 2.1.328) still runs, and the output reads as a short, plausible result. Add it: scripts/install.sh --routing"
fi

# --- 2b. the same directive in the other agents' global instruction files ---
# Claude Code's hook has no equivalent written here, so for another agent the
# directive IS the always-on layer. Per vendor docs (docs/MULTI-AGENT.md):
# Copilot CLI + VS Code Agent Host read $COPILOT_HOME|~/.copilot/copilot-instructions.md,
# Codex reads $CODEX_HOME|~/.codex/AGENTS.md (AGENTS.override.md first, when present),
# Gemini CLI ~/.gemini/GEMINI.md. Only agents whose home exists are checked.
oa_have=""; oa_lack=""
oa_check() {  # <label> <home> <file...> — the first existing file wins, as the agents read it
  local label="$1" home="$2" f hit=""; shift 2
  [ -d "$home" ] || return 0
  for f in "$@"; do
    [ -f "$home/$f" ] || continue
    grep -qi 'sota' "$home/$f" 2>/dev/null && hit="$f"
    break
  done
  if [ -n "$hit" ]; then oa_have="${oa_have:+$oa_have, }$label ($hit)"
  else oa_lack="${oa_lack:+$oa_lack, }$label"; fi
}
oa_check Copilot "${COPILOT_HOME:-$HOME/.copilot}" copilot-instructions.md
oa_check Codex   "${CODEX_HOME:-$HOME/.codex}"     AGENTS.override.md AGENTS.md
oa_check Gemini  "$HOME/.gemini"                  GEMINI.md
if [ -z "$oa_have$oa_lack" ]; then
  row "N/A" "2b. other agents' directive" "no Copilot CLI / Codex / Gemini CLI home found"
elif [ -n "$oa_lack" ]; then
  row "PARTIAL" "2b. other agents' directive" \
    "no sota directive for: $oa_lack${oa_have:+ (present: $oa_have)} — scripts/install.sh --routing mirrors it"
else
  row "PASS" "2b. other agents' directive" "sota directive in: $oa_have"
fi

# --- 2e. is the install.sh-managed block CURRENT? ---------------------------
# Check 2 and 2b grep for `sota`, which a block written by ANY past release passes. A `git pull`
# updates the skills and leaves the block as it was written, so guidance added to the block (the
# shell habits, 2026-10-25) never reaches a machine until install.sh --routing runs again. The
# expected text is `install.sh --print-routing-block` from THIS checkout (read-only), with the
# one machine-specific line, the router's absolute path, left out of the comparison and checked
# on its own: a block written from another clone is current if only that line differs.
MB_BEGIN="<!-- >>> sota-skills routing (managed by install.sh) >>> -->"
MB_END="<!-- <<< sota-skills routing <<< -->"
# shellcheck disable=SC2016  # the backtick is literal Markdown in the line being matched
MB_PATHLINE='^If your agent cannot load a skill by name, read `'
mb_extract() { awk -v b="$MB_BEGIN" -v e="$MB_END" '$0 == b { on = 1 } on { print } on && $0 == e { exit }' "$1"; }
mb_want=""
if [ -n "$LIB_ROOT" ] && [ -f "$LIB_ROOT/scripts/install.sh" ]; then
  mb_want=$(bash "$LIB_ROOT/scripts/install.sh" --print-routing-block 2>/dev/null | grep -v "$MB_PATHLINE") || mb_want=""
fi
mb_ok=""; mb_stale=""; mb_badpath=""; mb_seen=0
for mb_f in "$CLAUDE_HOME/CLAUDE.md" "${COPILOT_HOME:-$HOME/.copilot}/copilot-instructions.md" \
            "${CODEX_HOME:-$HOME/.codex}/AGENTS.md" "$HOME/.gemini/GEMINI.md"; do
  [ -f "$mb_f" ] || continue
  grep -qxF "$MB_BEGIN" "$mb_f" 2>/dev/null || continue
  mb_seen=$((mb_seen + 1))
  mb_got=$(mb_extract "$mb_f")
  # shellcheck disable=SC2016  # the backticks are literal Markdown, matched by sed
  mb_router=$(printf '%s\n' "$mb_got" | sed -n 's/^If your agent cannot load a skill by name, read `\([^`]*\)`.*/\1/p')
  [ -n "$mb_router" ] && [ ! -f "$mb_router" ] && mb_badpath="${mb_badpath:+$mb_badpath, }$mb_router"
  if [ "$(printf '%s\n' "$mb_got" | grep -v "$MB_PATHLINE" || true)" = "$mb_want" ]; then
    mb_ok="${mb_ok:+$mb_ok, }$mb_f"
  else
    mb_stale="${mb_stale:+$mb_stale, }$mb_f"
  fi
done
if [ "$mb_seen" -eq 0 ]; then
  row "N/A" "2e. managed block current" "no install.sh-managed routing block found (a hand-written directive is check 2's row)"
elif [ -z "$mb_want" ]; then
  row "UNVERIFIED" "2e. managed block current" "could not run install.sh --print-routing-block from ${LIB_ROOT:-an unresolved library}, so there is nothing to compare against"
elif [ -n "$mb_stale" ]; then
  row "PARTIAL" "2e. managed block current" \
    "out of date in: $mb_stale — guidance added since it was written is not loaded. Run scripts/install.sh --routing (it rewrites only between the markers)"
elif [ -n "$mb_badpath" ]; then
  row "PARTIAL" "2e. managed block current" "the router path it names does not exist: $mb_badpath — re-run scripts/install.sh --routing from your current checkout"
else
  row "PASS" "2e. managed block current" "matches this checkout's block in: $mb_ok"
fi

# --- 2h. do the library's hooks reach Copilot in VS Code? --------------------
# Rows 2c, 2d, 2f and 2g read ~/.claude/settings.json, which is where install.sh registers the
# hooks, and Copilot does not read it. GitHub's hooks reference lists ~/.copilot/hooks/*.json,
# the `hooks` key of ~/.copilot/settings.json, and a REPOSITORY's .github/hooks/*.json and
# .claude/settings*.json, and no user-level ~/.claude/settings.json; VS Code's /hooks view on a
# machine with the library installed showed 0 user hooks (field report 2026-12-03). On top of
# that, VS Code runs no hook at all while `chat.useHooks` is off, and an organization can lock it
# off. So under Copilot the rules guide and nothing is enforced: a known gap (docs/ROADMAP.md),
# reported as PARTIAL so it stays visible. Read-only: it reads the user settings files and never
# offers to change them, because turning hooks on lets every repository you open run its own.
# Not visible here: a lock set by an organization (so the row points at /hooks), and a Copilot
# Chat that ships inside VS Code rather than as an extension (detection assumes the extension
# directory; unverified for builds that bundle it).
vc_ext=""; vc_settings=""
for d in "$HOME/.vscode/extensions" "$HOME/.vscode-insiders/extensions"; do
  for e in "$d"/github.copilot-chat-*; do
    [ -d "$e" ] && { vc_ext="$d"; break 2; }
  done
done
for f in "$HOME/Library/Application Support/Code/User/settings.json" \
         "$HOME/Library/Application Support/Code - Insiders/User/settings.json" \
         "${XDG_CONFIG_HOME:-$HOME/.config}/Code/User/settings.json" \
         "${XDG_CONFIG_HOME:-$HOME/.config}/Code - Insiders/User/settings.json" \
         "${APPDATA:-/nonexistent}/Code/User/settings.json"; do
  [ -f "$f" ] && vc_settings="${vc_settings:+$vc_settings|}$f"
done
if [ -z "$vc_ext" ]; then
  row "N/A" "2h. hooks under VS Code Copilot" "no Copilot Chat extension found (~/.vscode/extensions/github.copilot-chat-*)"
else
  # chat.useHooks: the last uncommented value in each settings file (JSONC: a // line is a comment)
  vc_uh=""
  vc_old_ifs=$IFS; IFS='|'
  for f in $vc_settings; do
    v=$(grep -v '^[[:space:]]*//' "$f" 2>/dev/null \
        | grep -oE '"chat\.useHooks"[[:space:]]*:[[:space:]]*(true|false)' | tail -n 1 \
        | sed 's/.*:[[:space:]]*//' || true)
    vc_uh="${vc_uh:+$vc_uh; }${v:-not set} in $(basename "$(dirname "$(dirname "$f")")")"
  done
  IFS=$vc_old_ifs
  [ -n "$vc_uh" ] || vc_uh="no VS Code user settings file found"
  # library hooks registered where Copilot reads user-level hooks
  vc_reg=""
  vc_home="${COPILOT_HOME:-$HOME/.copilot}"
  for f in "$vc_home"/hooks/*.json "$vc_home/settings.json"; do
    [ -f "$f" ] || continue
    grep -qE '(code-rules|action-rules|memory-guard|zsh-equals)-hook\.py|plugin-routing-hook\.sh' "$f" 2>/dev/null \
      && vc_reg="${vc_reg:+$vc_reg, }$f"
  done
  case "$vc_uh" in *false*) vc_off=1 ;; *) vc_off=0 ;; esac
  vc_check="In Copilot Chat type /hooks: a hook marked \"Won't run\" says why, including a setting locked by your organization. To measure whether the hooks work under Copilot: python3 ${LIB_ROOT:-<library>}/scripts/copilot-hook-check.py (Copilot CLI; --prepare DIR for VS Code)."
  vc_gap="the library's hooks are not registered where Copilot reads them (install.sh writes ~/.claude/settings.json, which Copilot does not read), so in Copilot the rules guide and nothing is enforced; known gap, no installer fix yet."
  vc_how="Settings, chat.useHooks; it lets every repository you open run its own hooks, and if your organization manages it, ask its administrator."
  if [ "$vc_off" -eq 1 ] && [ -z "$vc_reg" ]; then
    row "PARTIAL" "2h. hooks under VS Code Copilot" \
      "chat.useHooks is off in your VS Code settings ($vc_uh), so Copilot runs no hook, and $vc_gap Turning the setting on alone would not change that. $vc_check See docs/MULTI-AGENT.md."
  elif [ "$vc_off" -eq 1 ]; then
    row "PARTIAL" "2h. hooks under VS Code Copilot" \
      "chat.useHooks is off in your VS Code settings ($vc_uh), so the library hooks registered for Copilot in $vc_reg do not run. To turn it on: $vc_how $vc_check"
  elif [ -z "$vc_reg" ]; then
    row "PARTIAL" "2h. hooks under VS Code Copilot" "${vc_gap} chat.useHooks: $vc_uh. $vc_check See docs/MULTI-AGENT.md."
  else
    row "UNVERIFIED" "2h. hooks under VS Code Copilot" \
      "library hooks registered for Copilot in $vc_reg (chat.useHooks: $vc_uh), but whether the scripts read Copilot's payload correctly is untested. $vc_check"
  fi
fi

# Profile: report the FILENAME only. Its contents are the user's stack.
prof_found=0; prof_dangling=""
for p in "$CLAUDE_HOME"/profiles/*.md; do
  [ -e "$p" ] || [ -L "$p" ] || continue
  if [ -e "$p" ]; then prof_found=$((prof_found + 1)); else prof_dangling="$prof_dangling $(basename "$p")"; fi
done
if [ -n "$prof_dangling" ]; then
  row "FAIL" "3. stack profile" "dangling symlink(s):$prof_dangling"
elif [ "$prof_found" -gt 0 ]; then
  row "PASS" "3. stack profile" "$prof_found profile(s) resolve in $CLAUDE_HOME/profiles (names not read)"
else
  row "N/A" "3. stack profile" "none present — optional; the skills' own defaults apply"
fi

# --- B. Is this repo's own context in place? ------------------------------
if [ "$REACH_ONLY" -eq 1 ]; then
  printf '\n%s\n' "PASS $n_pass · FAIL $n_fail · PARTIAL $n_partial"
  echo "Library reach only. Full check of a project (repo context, gates, CI): run from inside it:"
  echo "  cd <your project> && \"$LIB_ROOT/scripts/verify-setup.sh\""
  rc=0; [ "$n_fail" -eq 0 ] || rc=1
  exit "$rc"
fi

section "B. Repo context"
# A note, not a row: the counts and part B's FAIL-line matching stay as they are.
if [ -n "$LIB_ROOT" ] && [ "$(pwd -P)" = "$LIB_ROOT" ]; then
  echo "  note: this is the SOTA-skills checkout itself, so B-E describe it as a repo you contribute"
  echo "        to (9/9a want its pre-commit hooks). To check your own project, run this from inside it."
fi

agent_file=""
for f in AGENTS.md CLAUDE.md GEMINI.md; do
  [ -e "$f" ] && { agent_file="$f"; break; }
done
if [ -z "$agent_file" ]; then
  row "FAIL" "4. agent file present" "no AGENTS.md / CLAUDE.md / GEMINI.md"
else
  link_note=""
  for f in AGENTS.md CLAUDE.md GEMINI.md; do
    if [ -L "$f" ]; then
      if [ -e "$f" ]; then link_note="$link_note $f->$(readlink "$f")"
      else row "FAIL" "4. agent file present" "$f is a DANGLING symlink"; link_note=" DANGLING"; fi
    fi
  done
  case "$link_note" in
    *DANGLING*) : ;;
    *) row "PASS" "4. agent file present" "$agent_file$link_note — CONTENT not judged here, see docs/VERIFY-SETUP.md checks 4-5" ;;
  esac
fi

# 5a: the commands an agent file names should exist. Only the presence of a task
# runner is mechanical; whether a NAMED command resolves is check 5a in the
# prompt, and whether its CLAIMS are true is 5b, which no script can do.
row "N/A" "5. agent file is TRUE" "judgement check — run the prompt in docs/VERIFY-SETUP.md (5a commands resolve, 5b claims still accurate)"

# Capabilities, not one implementation's filename.
# First match wins; a glob loop, not `ls` — this repo's own rules/01 says never
# parse ls, and A && B || C (SC2015) prints BOTH rows if the first `row` ever fails.
lic=""
for c in LICENSE* COPYING* COPYRIGHT*; do [ -e "$c" ] && { lic="$c"; break; }; done
if [ -n "$lic" ]; then
  row "PASS" "6a. licence" "$lic"
else
  row "FAIL" "6a. licence" "no LICENSE*/COPYING*/COPYRIGHT* — nobody may legally reuse this"
fi
if [ -f .gitignore ]; then
  row "PASS" "6b. .gitignore" "present"
else
  row "FAIL" "6b. .gitignore" "absent"
fi
rdm=""
for c in README*; do [ -e "$c" ] && { rdm="$c"; break; }; done
if [ -n "$rdm" ]; then
  row "PASS" "6c. README" "$rdm"
else
  row "FAIL" "6c. README" "absent"
fi

# --- C. Are the gates real, or just configured? ---------------------------
section "C. Gates"

gates=""
[ -f .pre-commit-config.yaml ] && gates="$gates pre-commit"
[ -d .husky ] && gates="$gates husky"
{ [ -f lefthook.yml ] || [ -f lefthook.yaml ] || [ -f .lefthook.yml ]; } && gates="$gates lefthook"
n_wf=0
if [ -d .github/workflows ]; then
  n_wf=$(find .github/workflows -maxdepth 1 -name '*.yml' -o -maxdepth 1 -name '*.yaml' 2>/dev/null | wc -l | tr -d ' ')
  [ "$n_wf" -gt 0 ] && gates="$gates ci(${n_wf}-workflow)"
fi
if [ -n "$gates" ]; then
  row "PASS" "7. gate mechanisms found" "${gates# }"
else
  row "FAIL" "7. gate mechanisms found" "no pre-commit / husky / lefthook / CI workflows — nothing gates this repo"
fi

# Secret scanning: search the gate configs, do not infer from a filename.
# Plain grep, NOT `git grep`: git grep reads only TRACKED files, and the primary
# use case for this script is a repo you just scaffolded, whose configs are still
# untracked. Measured 2026-08-02 — an untracked .pre-commit-config.yaml
# configuring gitleaks was reported as "no secret scanning", a false FAIL on
# exactly the repo the check exists for.
#
# Checks 8 and 9 must agree on where the gates are, so both ask git (field report 2026-12-01: gitleaks
# in a tracked .githooks/pre-commit read FAIL here and PASS in check 9). The resolved hooks directory
# is scanned too, and so is each repository script a hook file names (one level: a hook that runs
# `scripts/gates.sh` is a gate whose scanner lives in that script).
# Ask git where hooks live: in a linked worktree `.git` is a file, and core.hooksPath may be relative.
# `find -L` counts a hook that is a symlink (sibling sweep 2026-11-21: `ln -s ../../tools/pre-commit`
# read as "no hook installed"; 2026-10-21 field report: find skips a link it meets while traversing).
hookdir=$(git rev-parse --git-path hooks 2>/dev/null || true)
hookspath=$(git config --get core.hooksPath 2>/dev/null || true)
[ -n "$hookspath" ] && hookdir="$hookspath"
hookdir="${hookdir:-.git/hooks}"
scan_paths=""
for p in .pre-commit-config.yaml .github .husky lefthook.yml lefthook.yaml .lefthook.yml "$hookdir"; do
  [ -e "$p" ] && scan_paths="$scan_paths $p"
done
if [ -d "$hookdir" ]; then
  for called in $(find -L "$hookdir/" -maxdepth 1 -type f ! -name '*.sample' -exec grep -h -o -E '[A-Za-z0-9_./-]+[.](sh|bash|py)' {} + 2>/dev/null | sort -u); do
    called="${called#./}"
    [ -f "$called" ] && scan_paths="$scan_paths $called"
  done
fi
scan_hits=""
if [ -n "$scan_paths" ]; then
  for pat in gitleaks trufflehog detect-secrets ggshield gitguardian; do
    # find -L so a hook that is a symlink is read, not skipped (grep -r does not follow one).
    # shellcheck disable=SC2086  # word splitting is how the path list is passed
    # Captured, not piped into `grep -q`: under pipefail an early-exiting reader can fail the pipe.
    pat_files=$(find -L $scan_paths -type f -exec grep -l -i -- "$pat" {} + 2>/dev/null || true)
    if [ -n "$pat_files" ]; then
      scan_hits="$scan_hits $pat"
    fi
  done
fi
if [ -n "$scan_hits" ]; then
  row "PASS" "8. secret scanning configured" "${scan_hits# } referenced in a gate config"
else
  row "FAIL" "8. secret scanning configured" "no gitleaks/trufflehog/detect-secrets/ggshield in any gate config"
fi

# INSTALLED vs merely configured — three distinct states, not two.
# (hookdir is resolved above, before check 8, which scans it too.)
installed=0
if [ -d "$hookdir" ]; then
  installed=$(find -L "$hookdir/" -maxdepth 1 -type f ! -name '*.sample' 2>/dev/null | wc -l | tr -d ' ')
fi
if [ "$installed" -gt 0 ]; then
  row "PASS" "9. hooks installed" "$installed non-sample hook(s) in $hookdir"
elif [ -n "$gates" ] && grep -q 'pre-commit\|husky\|lefthook' <<<"$gates"; then
  row "FAIL" "9. hooks installed" "a hook manager is CONFIGURED but $hookdir holds no non-sample hook — that is a file, not a control (run its install step)"
else
  row "N/A" "9. hooks installed" "no local hook manager configured"
fi

# 9a. A stage DECLARED in the config but never installed is a gate on paper.
# pre-commit writes .git/hooks/<type> only when `pre-commit install --hook-type
# <type>` runs, or when `default_install_hook_types` names it. Adding
# `stages: [pre-push]` to the config does NOT create the hook — verified
# 2026-08-19 on pre-commit 4.6.0: the config gained a pre-push hook, the commit
# still ran the pre-commit ones, and .git/hooks/pre-push was never created. So a
# gate can arrive in a config (via a pull, or a generator re-run) and never run,
# while check 9 above reports "hooks installed" on the strength of a different
# hook entirely. Same class as rules/10 §2.13, inside the script written for it.
if [ -f .pre-commit-config.yaml ]; then
  # Exact tokens, never a substring test: "commit-msg" is a substring of
  # "prepare-commit-msg", and a substring match would report the wrong stage.
  # `|| true`: under `set -euo pipefail` a grep that matches nothing exits 1 and
  # aborts the whole script mid-run — which is how the first cut of this check
  # silently truncated the report after check 9 and still exited 0. Watched it
  # happen 2026-08-19 before this guard existed.
  stage_tokens=$(grep -hE '^[[:space:]]*(stages|default_install_hook_types)[[:space:]]*:' \
                   .pre-commit-config.yaml 2>/dev/null \
                 | sed 's/^[^:]*://' | tr -d '[]",' | tr ' ' '\n' \
                 | grep -E '^[a-z][a-z-]*$' | sort -u || true)
  declared=""; missing=""
  for ht in $stage_tokens; do
    case "$ht" in
      # pre-commit itself is check 9's job; "manual" installs no hook at all.
      pre-commit|manual|always) continue ;;
      pre-push|commit-msg|prepare-commit-msg|pre-merge-commit) ;;
      post-checkout|post-commit|post-merge|post-rewrite) ;;
      *) continue ;;   # not a hook type we can check for
    esac
    declared="$declared $ht"
    [ -f "$hookdir/$ht" ] || missing="$missing $ht"
  done
  if [ -z "$declared" ]; then
    row "N/A" "9a. declared stages installed" "config declares no stage beyond pre-commit"
  elif [ -n "$missing" ]; then
    fixcmd="pre-commit install"
    for ht in $missing; do fixcmd="$fixcmd --hook-type $ht"; done
    row "FAIL" "9a. declared stages installed" \
        "config declares${declared}, but $hookdir has no${missing} hook — declaring a stage does not install it; run: $fixcmd"
  else
    row "PASS" "9a. declared stages installed" "every declared stage has a hook file:${declared}"
  fi
else
  row "N/A" "9a. declared stages installed" "no .pre-commit-config.yaml"
fi

# Has each workflow ever EXECUTED, and ever REJECTED anything?
if [ "$n_wf" -eq 0 ]; then
  row "N/A" "10. CI run history" "no workflows to have a history"
elif ! command -v gh >/dev/null 2>&1; then
  row "UNVERIFIED" "10. CI run history" "gh not installed — cannot read real run conclusions; a green badge is not evidence"
elif ! gh auth status >/dev/null 2>&1; then
  row "UNVERIFIED" "10. CI run history" "gh not authenticated — run 'gh auth login'"
else
  # gh's own jq (-q), not a hand-rolled grep over the JSON: a miscounting parser
  # is the failure this repo keeps finding in its own instruments.
  # One line per run, "<id> <conclusion>". A `failure` is NOT evidence that anything ran: a run the
  # platform refused (billing, spending limit) or that never got a runner concludes `failure` with
  # zero steps (sota-devsecops rules/01 §1.11). So each sampled failure's steps are read: one that
  # ran a step executed; one with a FAILED step is a rejection (field report 2026-12-01: 6 of the 7
  # failures behind a "rejected" PASS had run zero steps).
  runs=$(gh run list --limit "$RUN_SAMPLE" --json databaseId,conclusion -q '.[] | "\(.databaseId) \(.conclusion)"' 2>/dev/null || true)
  if [ -z "$runs" ]; then
    row "UNVERIFIED" "10. CI run history" "gh returned no runs (none yet, or no access); sample size 0"
  else
    n_runs=$(printf '%s\n' "$runs" | grep -c . || true)
    n_succ=$(printf '%s\n' "$runs" | grep -c ' success$' || true)
    fail_ids=$(printf '%s\n' "$runs" | awk '$2 == "failure" { print $1 }')
    n_cifail=$(printf '%s\n' "$fail_ids" | grep -c . || true)
    fail_cap=30     # each failure costs one API call; the denominator below says how many were read
    n_read=0; n_fail_exec=0; n_rej=0; n_zero=0; n_unread=0; n_over_cap=0
    for id in $fail_ids; do
      if [ "$n_read" -ge "$fail_cap" ]; then n_over_cap=$((n_over_cap + 1)); continue; fi
      n_read=$((n_read + 1))
      steps=$(gh run view "$id" --json jobs -q '[([.jobs[].steps[]? | select(.conclusion == "success" or .conclusion == "failure")] | length), ([.jobs[].steps[]? | select(.conclusion == "failure")] | length)] | @tsv' 2>/dev/null || true)
      ran=$(printf '%s\n' "$steps" | awk 'NR == 1 { print $1 + 0 }')
      bad=$(printf '%s\n' "$steps" | awk 'NR == 1 { print $2 + 0 }')
      if [ -z "$steps" ]; then n_unread=$((n_unread + 1))
      elif [ "${ran:-0}" -eq 0 ]; then n_zero=$((n_zero + 1))
      else
        n_fail_exec=$((n_fail_exec + 1))
        [ "${bad:-0}" -gt 0 ] && n_rej=$((n_rej + 1))
      fi
    done
    n_exec=$((n_succ + n_fail_exec))
    fail_note="$n_cifail failure(s): $n_rej with a failing step, $n_zero ran zero steps (refused or never started)"
    [ "$n_unread" -gt 0 ] && fail_note="$fail_note, $n_unread whose steps could not be read"
    [ "$n_over_cap" -gt 0 ] && fail_note="$fail_note, $n_over_cap beyond the read cap of $fail_cap"
    if [ "$n_exec" -eq 0 ] && [ "$n_unread" -eq 0 ]; then
      row "FAIL" "10a. CI has executed" "$n_runs run(s) sampled, NONE executed a step ($n_succ succeeded; $fail_note) — an all-skipped or all-refused history is a control on paper (rules/10 §2.13)"
    elif [ "$n_exec" -eq 0 ]; then
      row "UNVERIFIED" "10a. CI has executed" "$n_runs run(s) sampled, none shown to execute a step; $fail_note. Widen with --runs N"
    else
      row "PASS" "10a. CI has executed" "$n_exec of $n_runs sampled run(s) executed a step ($n_succ succeeded; $fail_note)"
    fi
    if [ "$n_rej" -gt 0 ]; then
      row "PASS" "10b. CI has rejected" "$n_rej of $n_cifail failure(s) in $n_runs sampled had a failing step — observed doing its job ($n_zero ran zero steps)"
    elif [ "$n_cifail" -gt 0 ]; then
      row "UNVERIFIED" "10b. CI has rejected" "$fail_note — a refused or never-started run is not a rejection. Widen with --runs N"
    else
      # No hardcoded sample here. This script runs against ANY repo, and a number
      # measured on one is both wrong for the reader and rot-prone: the note used
      # to read "this repo: 0 failures in 60, 1 in 200" and was false three days
      # later once CI volume pushed that failure out of the window (rules/10 §2.10
      # — a literal in reporting output instead of a derived value).
      row "UNVERIFIED" "10b. CI has rejected" "no failures in $n_runs sampled run(s) — that is not 'never'. Widen with --runs N"
    fi
  fi
fi

# --- E. Can the findings be acted on? -------------------------------------
section "E. Actionability"

if git rev-parse --git-dir >/dev/null 2>&1; then
  origin=$(git remote get-url origin 2>/dev/null || true)
  if [ -n "$origin" ]; then
    row "PASS" "12. remote" "origin: $origin (fork-vs-upstream: check push access before promising a fix)"
  else
    row "PARTIAL" "12. remote" "a git repo with no 'origin' — fixes cannot be pushed anywhere"
  fi
else
  row "N/A" "12. remote" "not a git repository"
fi

# --- F. What does this machine's searcher silently exclude? ----------------
# ROADMAP 45. Every conclusion an agent reaches by searching a tree rests on the
# searcher's defaults, and every searcher excludes something QUIETLY. Measured on one
# 4-match fixture: `rg` at its defaults found 1, this environment's `grep` found 3,
# explicit flags found 4 — and that `grep` was a shell FUNCTION wrapping ugrep, except
# for `-z`/`-Z`, which it routed to BSD grep instead. The failure mode is the worst
# available: a clean absence, which is exactly the answer you were hoping to prove.
#
# THE PROPOSAL WAS "CHECK WHETHER ugrep IS INSTALLED" AND THAT IS THE WRONG SHAPE. The
# library requires no particular searcher, so a presence check is N/A for a non-problem
# — the kind of row people learn to skip, which docs/CONVENTIONS-LEDGER.md argues is
# worse than no row. What is worth reporting is BEHAVIOUR: given a tree with a match in
# each of the four places a default commonly skips, which ones does your searcher see?
#
# IS THE OPERATOR'S TOOLBOX IN THIS SCRIPT'S REMIT? Yes, decided 2026-09-09. Section A
# already reads $CLAUDE_HOME — this script's subject was never only the repo, it is
# "will this setup actually work here". A verification tool that reports a false
# absence is a setup defect, and it is the one defect on this list that corrupts every
# other answer an agent gives afterwards.
#
# INFO, NOT A GRADE. There is no correct answer: `rg` skipping .gitignore'd files is a
# feature. So the exclusions are named and nothing fails for them. Exactly one thing
# CAN fail — the POSITIVE CONTROL. A searcher that cannot find the plain file is not
# excluding anything, it is broken, and per `sota-shell-scripting` rules/06 §2 an
# absence from a broken instrument is not evidence. That is also the seam the negative
# control uses: SOTA_SEARCHERS names the commands to probe.
#
# WHAT THIS UNDER-REPORTS, stated so the green is not read as more than it is. This
# script runs under bash, so `grep` here resolves to the BINARY. An interactive shell
# can have `grep` as a FUNCTION or alias over something else entirely — that is not
# hypothetical, it is how the 4-match measurement above was produced — and this probe
# cannot see it. A row saying `grep` sees all four means the binary does. If your shell
# wraps it, run this section's fixture from that shell too.
section "F. Searcher behaviour (what an absence from this machine is worth)"

sf_dir=""
# `return 0` is load-bearing. As `{ [ -n "$sf_dir" ] && rm -rf "$sf_dir"; }` this returns
# 1 whenever sf_dir is empty — which it deliberately is once the fixture has been removed
# — and **a bash EXIT trap's status becomes the script's exit status**. So a machine with
# every check passing exited 1. It went unnoticed for one run because the checks were read
# through `| grep`, and `$?` after a pipeline is the last stage's (`sota-shell-scripting`
# rules/01 §3). The negative-control harness caught it on the very next run, as a
# known-good fixture that stopped passing.
sf_cleanup() { [ -n "$sf_dir" ] && rm -rf "$sf_dir"; return 0; }
trap sf_cleanup EXIT INT TERM

if ! sf_dir=$(mktemp -d 2>/dev/null); then
  row "UNVERIFIED" "13. searcher exclusions" "could not create a fixture under \$TMPDIR"
else
  # The needle is a nonsense string so it cannot collide with anything real, and it is
  # BUILT rather than written literally: a searcher that indexes this script must not
  # be able to match the file it is about to be tested with.
  sf_needle="zq$(printf 'x')7needle$(printf 'x')kv"
  # THE SYMLINK TARGET MUST LIVE OUTSIDE THE SEARCHED ROOT. The first draft put it in
  # $sf_dir/real and symlinked $sf_dir/linked -> real, inside the same root — so every
  # searcher found it by walking `real/` directly and the symlink row PASSED for tools
  # that skip symlinks entirely. A vacuous assertion (`sota-testing` rules/06 §6.3):
  # true, and not evidence. Caught by measuring the row by hand against
  # `sota-shell-scripting` rules/06 §2 an hour after this check shipped green.
  mkdir -p "$sf_dir/outside" "$sf_dir/scan/gitignored" "$sf_dir/scan/.hidden"
  printf '%s\n' "$sf_needle" > "$sf_dir/outside/behind-a-symlink.txt"
  printf '%s\n' "$sf_needle" > "$sf_dir/scan/plain.txt"
  printf '%s\n' "$sf_needle" > "$sf_dir/scan/gitignored/ignored.txt"
  printf '%s\n' "$sf_needle" > "$sf_dir/scan/.hidden/hidden.txt"
  ln -s ../outside "$sf_dir/scan/linked" 2>/dev/null || true
  printf 'gitignored/\n' > "$sf_dir/scan/.gitignore"
  # A real repo, because rg's ignore handling only engages inside one.
  ( cd "$sf_dir/scan" && git init -q . >/dev/null 2>&1 ) || true

  # Assert the fixture is what the report will claim it is. A fixture that silently
  # failed to build (no symlink support, no git) would make every searcher look
  # equally blind and the row would blame the tool.
  sf_broken=""
  [ -L "$sf_dir/scan/linked" ] || sf_broken="$sf_broken symlink"
  [ -d "$sf_dir/scan/.git" ]   || sf_broken="$sf_broken git-repo"
  # And the target must be reachable ONLY through the link, or the row is vacuous.
  if [ -e "$sf_dir/scan/outside" ]; then sf_broken="$sf_broken target-also-inside-root"; fi

  sf_searchers="${SOTA_SEARCHERS:-grep rg ugrep}"
  sf_any=0
  for sf_cmd in $sf_searchers; do
    command -v "$sf_cmd" >/dev/null 2>&1 || continue
    sf_any=1
    # Defaults only — the whole question is what the command you would actually type
    # excludes. -r for grep because a bare grep does not recurse; rg/ugrep recurse
    # already. No other flags: adding -R or --hidden would measure the fix, not the
    # default.
    case "$sf_cmd" in
      grep) sf_hits=$( ( cd "$sf_dir/scan" && "$sf_cmd" -rl "$sf_needle" . 2>/dev/null ) || true ) ;;
      *)    sf_hits=$( ( cd "$sf_dir/scan" && "$sf_cmd" -l "$sf_needle" . 2>/dev/null ) || true ) ;;
    esac
    sf_missed=""
    for sf_want in plain.txt behind-a-symlink.txt ignored.txt hidden.txt; do
      case "$sf_hits" in
        (*"$sf_want"*) ;;
        (*) sf_missed="$sf_missed $sf_want" ;;
      esac
    done
    sf_label="13. searcher: $sf_cmd"
    case "$sf_missed" in
      (*plain.txt*)
        # The positive control. Nothing else in this section can fail.
        row "FAIL" "$sf_label" "found NOTHING in the plain file — this searcher's absences are not evidence" ;;
      ("")
        row "PASS" "$sf_label" "sees all four: plain, symlinked dir, gitignored, hidden" ;;
      (*)
        # The REMEDY for each exclusion is printed once below the block, not on every
        # row: repeating a 90-character parenthetical per searcher pushed the thing
        # that differs between them (WHICH exclusions) off the right of the terminal.
        sf_names=$(printf '%s' "$sf_missed" \
          | sed 's/ behind-a-symlink.txt/ a symlinked dir/; s/ ignored.txt/ .gitignore'"'"'d files/; s/ hidden.txt/ dot-directories/')
        sf_saw_exclusions=1
        row "INFO" "$sf_label" "silently skips:${sf_names}" ;;
    esac
  done
  if [ "${sf_saw_exclusions:-0}" -eq 1 ]; then
    printf '%s            an absence from a searcher above is not evidence — reach past each\n' "$C_DIM"
    printf '            exclusion with: a symlinked dir → ugrep -R, rg --follow, find -L (BSD\n'
    printf '            grep follows neither) · .gitignore → rg --no-ignore · dotfiles → --hidden%s\n' "$C_RESET"
  fi
  if [ "$sf_any" -eq 0 ]; then
    row "UNVERIFIED" "13. searcher exclusions" "none of '$sf_searchers' is on PATH"
  elif [ -n "$sf_broken" ]; then
    row "UNVERIFIED" "13. fixture completeness" "could not build:$sf_broken — rows above under-report exclusions"
  fi
  sf_cleanup; sf_dir=""
fi

# --- Result ---------------------------------------------------------------
if [ "$USE_COLOR" = 1 ]; then
  # Zero counts are dimmed so the eye lands on what actually happened; FAIL is red
  # only when it is non-zero, so a clean run has no red in it at all.
  _c() { if [ "$2" -gt 0 ]; then printf '%s%s %s%s' "$1" "$3" "$2" "$C_RESET"; else printf '%s%s %s%s' "$C_GREY" "$3" "$2" "$C_RESET"; fi; }
  printf '\n%s · %s · %s · %s · %s · %s\n' \
    "$(_c "$C_GREEN" "$n_pass" PASS)" "$(_c "$C_RED" "$n_fail" FAIL)" \
    "$(_c "$C_YELLOW" "$n_partial" PARTIAL)" "$(_c "$C_YELLOW" "$n_unver" UNVERIFIED)" \
    "$(_c "$C_BLUE" "$n_info" INFO)" "$(_c "$C_GREY" "$n_na" 'N/A')"
else
  printf '\n%s\n' "PASS $n_pass · FAIL $n_fail · PARTIAL $n_partial · UNVERIFIED $n_unver · INFO $n_info · N/A $n_na"
fi
if [ "$n_unver" -gt 0 ]; then
  echo "UNVERIFIED is not a soft PASS: nobody watched those work. Treat them as unknown."
fi
cat <<'EOF'
Not covered here (a script cannot): whether the agent file's content is
meaningful, and whether its factual claims are still true. Run the prompt in
docs/VERIFY-SETUP.md for those, plus the one check nothing read-only can do —
whether the secret gate actually REJECTS a commit.
EOF
[ "$n_fail" -eq 0 ]
