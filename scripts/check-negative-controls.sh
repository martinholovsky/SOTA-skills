#!/usr/bin/env bash
#
# Negative controls — proof our own gates can still FAIL.
#
# Two subjects: scripts/check-invariants.sh (part A) and scripts/verify-setup.sh
# (part B). One script, one bar; CI splits its probes across shards (NC_SHARD) and one
# aggregator job under the required check's name gives the verdict (--aggregate).
#
# WHY THIS EXISTS. check-invariants.sh prints "ok" fifteen times on a clean tree.
# So does a check whose pathspec drifted, whose predicate stopped matching, or
# that was quietly disabled. Those states are typographically identical, and this
# repo's own library calls that an inert control: `sota-code-security` rules/12 §1
# mutation-probes every control. `sota-code-security` rules/15 `sota-code-security` rules/16 §2.2 requires that an
# instrument carry a known-bad it must reject and a known-good it must pass.
# `sota-devsecops` rules/09 §1, which
# says outright that no mainstream framework requires evidence a gate CAN fail.
# We required that of everyone else and did not do it here. This closes that.
#
# WHAT IT DOES. For each mutation below: apply a known-bad to a disposable copy of
# the tree, run the gate, and require BOTH
#   (a) a non-zero exit, and
#   (b) the EXPECTED check to be the one that complained.
# (b) is not pedantry. A harness that accepts any non-zero exit reports "18/18
# controls caught" while every run dies before the thing under test (rules/15
# `sota-code-security` rules/16 §2.1, "the instrument that cannot fail"). A mutation caught for the wrong reason
# is a FALSE PASS and is reported as one.
#
# POSITIVE CONTROL FIRST. The unmutated copy must exit 0. If it does not, the
# harness is measuring nothing and aborts rather than reporting results — a
# known-bad that "fails" in a tree that already fails proves nothing.
#
# ASSERT THE MUTATION TOOK. The copy is a git worktree at HEAD, so it would carry
# the COMMITTED gate, not the one being edited. The working-tree gate is copied in
# and byte-compared, because "the code you changed may not be the code that ran"
# is the trap rules/15 `sota-code-security` rules/16 §2.2 names explicitly.
#
# Scope: invariants 1, 2, 6, 10 and 15 — the five with a cheap, unambiguous
# known-bad. The others are diff-, history- or release-shaped and need a fixture
# with real commits; they are NOT covered, and this script says so rather than
# implying whole-gate coverage.
#
# Portable to macOS bash 3.2 (no associative arrays).
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
REPO=$(pwd)

# --- SHARDING (2026-10-28) -------------------------------------------------
# Every probe runs the FULL gate, about 7 s each, so 129 probes took 15.3 of CI's 18 minutes.
# NC_SHARD=i/n (0-based) runs only the probes whose ordinal falls in shard i; every shard
# still applies the same mutations in the same order, so ordinals agree across shards. Each
# shard writes NC_MANIFEST, and `--aggregate DIR` is the verdict: every shard present, one
# total, every ordinal run exactly once, zero failures, and the COVERED reconciliation over
# the union. A shard alone proves nothing about coverage, so it never prints PASS.
# Unset, the harness runs every probe exactly as before (sota-devsecops rules/16).
NC_I=""; NC_N=""
if [ "${1:-}" = "--aggregate" ]; then
  dir="${2:?--aggregate needs the directory holding the shard manifests}"
  shopt -s nullglob; files=("$dir"/*.manifest); shopt -u nullglob
  [ "${#files[@]}" -gt 0 ] || { echo "FAIL: no shard manifests in $dir — nothing ran."; exit 1; }
  n=$(sed -n 's/^shards=//p' "${files[0]}")
  [ "${#files[@]}" -eq "$n" ] || { printf 'FAIL: %d manifest(s) for %d shards — a shard did not report.\n' "${#files[@]}" "$n"; exit 1; }
  total=""; tested=0; caught=0; failed=0; ords=""; PROBED_IDS=""; SKIPPED_IDS=""; seen=" "
  for f in "${files[@]}"; do
    grep -qx 'complete=yes' "$f" || { echo "FAIL: $f has no completion marker — that shard aborted."; exit 1; }
    s=$(sed -n 's/^shard=//p' "$f"); case "$seen" in *" $s "*) echo "FAIL: shard $s reported twice."; exit 1 ;; esac; seen="$seen$s "
    tt=$(sed -n 's/^total=//p' "$f"); [ -z "$total" ] && total=$tt
    [ "$tt" = "$total" ] || { printf 'FAIL: shards disagree on the probe count (%s vs %s) — they did not run the same harness.\n' "$tt" "$total"; exit 1; }
    tested=$((tested + $(sed -n 's/^tested=//p' "$f"))); caught=$((caught + $(sed -n 's/^caught=//p' "$f")))
    failed=$((failed + $(sed -n 's/^failed=//p' "$f")))
    ords="$ords $(sed -n 's/^ords=//p' "$f")"; PROBED_IDS="$PROBED_IDS $(sed -n 's/^probed=//p' "$f")"
    SKIPPED_IDS="$SKIPPED_IDS $(sed -n 's/^skipped=//p' "$f")"
  done
  uniq_ords=$(tr ' ' '\n' <<<"$ords" | sed '/^$/d' | sort -n | uniq | { grep -c . || true; })
  all_ords=$(tr ' ' '\n' <<<"$ords" | sed '/^$/d' | { grep -c . || true; })
  [ "$all_ords" -eq "$uniq_ords" ] || { echo "FAIL: an ordinal ran in more than one shard."; exit 1; }
  [ "$uniq_ords" -eq "$total" ] || { printf 'FAIL: %d of %d probe ordinals ran — the shards left a gap.\n' "$uniq_ords" "$total"; exit 1; }
  [ "$tested" -eq "$total" ] || { printf 'FAIL: %d probes tested for %d ordinals.\n' "$tested" "$total"; exit 1; }
  printf 'Aggregated %d shard(s): %d probe ordinals, each run once.\n' "$n" "$total"
  NC_AGGREGATE=1
fi
if [ -n "${NC_SHARD:-}" ]; then
  NC_I=${NC_SHARD%/*}; NC_N=${NC_SHARD#*/}
  case "$NC_I$NC_N" in *[!0-9]*|'') echo "FAIL: NC_SHARD must be i/n, got '$NC_SHARD'"; exit 1 ;; esac
  if [ "$NC_N" -lt 1 ] || [ "$NC_I" -ge "$NC_N" ]; then echo "FAIL: NC_SHARD $NC_SHARD out of range"; exit 1; fi
  : "${NC_MANIFEST:?NC_SHARD needs NC_MANIFEST, the file --aggregate reads}"
fi
ORD=0; TAKEN_ORDS=""
shard_take() {  # true when this probe's ordinal belongs to this shard (always, unsharded)
  ORD=$((ORD + 1))
  [ -z "$NC_N" ] && return 0
  [ $(( (ORD - 1) % NC_N )) -eq "$NC_I" ] || return 1
  TAKEN_ORDS="$TAKEN_ORDS $ORD"
}
GATE=scripts/check-invariants.sh
if [ -z "${NC_AGGREGATE:-}" ]; then
[ -f "$GATE" ] || { echo "FAIL: $GATE not found"; exit 1; }

WT=$(mktemp -d)/wt
# REPORTED, NEVER GATED. This runs on EXIT, so a non-zero here would overwrite the
# harness's real exit code — and the whole point of this script is that a non-zero for
# any reason other than the intended check is a FALSE PASS. Same stance as
# `evals/_elapsed.py`: it reports, it never decides. Also `docs/CONVENTIONS-LEDGER.md` —
# a flaky gate gets disabled and leaves you worse off than no gate.
#
# The `|| true` here used to swallow the failure while `rm -rf` deleted the directory
# anyway, which orphans the worktree REGISTRATION: `git worktree list` then shows a
# `prunable` entry forever, and success and failure of this cleanup were
# indistinguishable — `sota-code-security` rules/10 `sota-code-security` rules/16 §2.4, in the one script whose job is
# proving that failures surface. Found 2026-09-03 with two orphans already registered
# (concurrent runs against one repo are the likely trigger). `git gc` does prune them,
# but only at `gc.worktreePruneExpire`, which defaults to 3 months — that grace is why
# this went unnoticed, not why it was fine.
cleanup() {
  git worktree remove --force "$WT" >/dev/null 2>&1 \
    || echo "  warn: could not remove worktree $WT — pruning its registration" >&2
  rm -rf "$(dirname "$WT")"
  git worktree prune                 # the rm above orphans the registration otherwise
}
trap cleanup EXIT

echo "Negative controls for $GATE"
echo "  disposable worktree: $WT"
git worktree add --detach "$WT" HEAD >/dev/null 2>&1 || {
  echo "FAIL: could not create a worktree (need a clean git repo)"; exit 1; }

# The worktree is at HEAD; test the gate we HAVE, not the gate we shipped.
cp "$REPO/$GATE" "$WT/$GATE"
cmp -s "$REPO/$GATE" "$WT/$GATE" || { echo "FAIL: gate copy did not take"; exit 1; }

# One gate run per probe: capture output AND status together. Running it twice
# doubles a ~10s check and invites the two runs to disagree.
GATE_OUT=""
GATE_RC=0
run_gate() {
  GATE_RC=0
  GATE_OUT=$( cd "$WT" && bash "./$GATE" 2>&1 ) || GATE_RC=$?
}

# --- positive control -----------------------------------------------------
printf '  [positive control] clean copy must PASS ... '
run_gate
if [ "$GATE_RC" -eq 0 ]; then
  echo "ok"
else
  echo "FAIL"
  echo
  echo "The unmutated copy does not pass. Every result below would be meaningless,"
  echo "so nothing was run. Fix the tree (or the gate) first:"
  printf '%s\n' "$GATE_OUT" | tail -20
  exit 1
fi

# --- mutations ------------------------------------------------------------
# Each entry: id | human name | mutate fn | expected substring in the gate output.
tested=0
caught=0
failed=0
PROBED_IDS=''   # invariants this run actually exercised; see the self-check at the end
SKIPPED_IDS=''  # invariants whose probe could not run HERE (branch shape), reconciled
                # against the COVERED declaration at the end -- never folded into
                # PROBED_IDS, which would claim they were exercised

# `git checkout -- .` + `git clean -fd` is NOT enough: git clean leaves files that
# have been `git add`-ed, so probe 10's staged file leaked into probe 15, which
# then failed on check 6 (file count 299) instead of check 15. The (b) assertion
# reported that as a FALSE PASS on the first run of this harness — which is the
# whole reason (b) is there. `git reset --hard` clears the index too; it also
# reverts the gate we deliberately copied in, so the copy is redone and re-verified.
restore() {
  # No `|| true`: a failed reset leaks the previous mutation into the next probe,
  # which would then measure the wrong thing (found 2026-08-16).
  ( cd "$WT" && git reset -q --hard HEAD && git clean -fdq ) >/dev/null 2>&1 \
    || { echo "FATAL: could not restore the probe worktree — later probes would be"; \
         echo "       contaminated by the previous mutation."; exit 1; }
  cp "$REPO/$GATE" "$WT/$GATE"
  cmp -s "$REPO/$GATE" "$WT/$GATE" || { echo "FAIL: gate copy did not survive restore"; exit 1; }
}

probe() {  # <id> <name> <expected substring>   — mutation already applied
  local id="$1" name="$2" want="$3"
  shard_take || { restore; return; }
  tested=$((tested + 1))
  PROBED_IDS="$PROBED_IDS ${id%%[a-z]*}"
  # ASSERT THE MUTATION TOOK (added 2026-08-16). Every mutation below is a hardcoded
  # literal — a count, a phrase, a path. When one goes stale the edit is a silent
  # no-op, the gate correctly passes, and this harness then reports "NOT CAUGHT:
  # INERT", accusing a healthy gate. A stale probe must fail as a PROBE, loudly.
  if git -C "$WT" diff --quiet && [ -z "$(git -C "$WT" status --porcelain)" ]; then
    echo "  [$id] $name — PROBE BROKEN: the mutation changed nothing (stale literal?)."
    echo "        This is a defect in the probe, not evidence about the gate."
    failed=$((failed + 1))
    restore
    return
  fi
  run_gate
  if [ "$GATE_RC" -eq 0 ]; then
    echo "  [$id] $name — NOT CAUGHT: the gate still passed. This check is INERT."
    failed=$((failed + 1))
  # NO PIPE. This was `printf ... | grep -qF -- "$want"`, and on 2026-09-06 it
  # reported probe 4 as a FALSE PASS while its own diagnostic line below printed the
  # expected string out of the SAME variable -- a self-contradiction that can only come
  # from the pipeline, not the content. It reproduced only on the CI runner (ubuntu,
  # bash 5, GNU grep); 29/29 passed on macOS bash 3.2 in the same commit, and a 400 KB
  # synthetic case would not reproduce it locally, so the precise signal is NOT
  # established. `grep -q` exits the moment it matches, which is the shape
  # check-invariants.sh's own header warns about ("never grep -m 1/head on a pipe in
  # here") and the likeliest cause under `pipefail`.
  #
  # The fix does not depend on knowing which: a bash glob match has no pipe, no
  # subprocess and no grep dialect, so the comparison can no longer fail for any reason
  # other than the content. AN INSTRUMENT THAT CAN ACCUSE A HEALTHY GATE IS WORSE THAN
  # NO INSTRUMENT -- this harness exists to find exactly that, in everything but itself.
  elif case "$GATE_OUT" in (*"$want"*) true ;; (*) false ;; esac; then
    echo "  [$id] $name — caught"
    caught=$((caught + 1))
  else
    echo "  [$id] $name — FALSE PASS: gate failed, but not for this reason."
    echo "        expected to see: $want"
    printf '%s\n' "$GATE_OUT" | grep -E '^ +[A-Z]' | head -3 | sed 's/^ */        got: /'
    failed=$((failed + 1))
  fi
  restore
}

# 1 — line budget: a rules file over the 500-line cap.
target="skills/sota-code-security/rules/12-verifying-the-verifier.md"
( cd "$WT" && awk 'BEGIN{for(i=0;i<600;i++) print "padding line to breach the cap"}' >> "$target" )
probe 1 "line budget (rules file over 500 lines)" "OVER 500"

# 2 — every rules file ends with an Audit checklist.
( cd "$WT" && perl -0pi -e 's/^## Audit checklist$/## Not A Checklist/m' "$target" )
probe 2 "audit checklist missing from a rules file" "MISSING/NOT-LAST '## Audit checklist'"

# 2b — a SECOND '## Audit checklist' in the same file. The last-heading test above
# passes on this, and five files shipped that way with six stranded bullets between
# them: the earlier block renders where a reader has already stopped. Same class as
# probe 22, and invisible to the line count for the same reason.
( cd "$WT" && perl -0777 -pi -e 's/## Audit checklist/## Audit checklist\n\n- [ ] stranded\n\n## Audit checklist/' \
    skills/sota-devsecops/rules/07-runtime-ops.md )
probe 2b "a rules file carries two '## Audit checklist' headings" "DUPLICATE '## Audit checklist'"

# 6 — count-bearing surfaces match the tree.
# The mutation is count-AGNOSTIC: it matches whatever numbers the README currently
# carries and rewrites only the file count. A hardcoded literal here went stale twice
# (298 -> 300 when rules/13 and rules/14 landed, 2026-08-20; 300 -> 301 when
# sota/rules/02 landed, 2026-08-26), each time costing a red CI run that said PROBE
# BROKEN. That assertion did its job both times — it never accused the healthy gate —
# but the staleness added no signal invariant 6 doesn't already give, since a changed
# count fails invariant 6 first. The regex still asserts it landed, so a change to the
# hero SENTENCE (not its numbers) is still reported as a broken probe.
( cd "$WT" && perl -0pi -e 's/\*\*(\d+) skills \(\d+ files/**$1 skills (999 files/' README.md )
probe 6 "README file count drifted from the tree" "README hero file count"

# 10 — a rules file its own SKILL.md never indexes.
( cd "$WT" && cp "$target" "skills/sota-code-security/rules/99-unindexed-probe.md" \
    && git add -A >/dev/null 2>&1 )
probe 10 "rules file not referenced by its own SKILL.md" "not referenced in"

# 15 — the library map omits a rules file that exists. The map moved out of the router
# into sota/rules/04 (2026-09-02); this probe moved with it, which is the point of a
# probe asserting its own mutation landed rather than trusting a hardcoded literal.
( cd "$WT" && perl -0pi -e 's/10 silent control failure, 11 dead-path diagnostics, /10 silent control failure, /' skills/sota/rules/04-library-map.md )
probe 15 "library map omits an existing rules file" "map missing:"

# 16 — README documents a hook install.sh does not write (the 2026-08-05 defect).
( cd "$WT" && perl -0pi -e 's/\(3\) ROUTE BEFORE YOU ACT/(3) route whenever/' docs/INSTALL.md )
probe 16 "the documented hook drifted from HOOK_CMD" "docs/INSTALL.md documents a hook install.sh does not write."

# --- Added 2026-08-16 -------------------------------------------------------
# These five invariants were previously unprobed AND (3, 4, 7) not even declared
# uncovered. All five are single-file edits, so the old rationale ("diff-, history-
# or release-shaped") never applied to them. Probe 3 deliberately uses a GENERIC
# phrase: the worktree is `git worktree add HEAD`, so the untracked .denylist.local
# is absent and only the built-in patterns are active locally.

# 3 — an internal-name leak (generic phrase, always in DENY).
# Build the phrase at runtime: writing it literally here would make THIS file trip
# check 3 (it did, on the first attempt — the gate caught its own probe).
deny_word=user
( cd "$WT" && printf '\nNote: the %s runs a private cluster.\n' "$deny_word" >> README.md )
probe 3 "internal-name leak in a tracked file" "Internal reference(s) found"

# 4 — a SKILL.md description pushed over the 1024-char cap.
( cd "$WT" && perl -0pi -e 's/(\nname: sota-golang\ndescription: )/$1PADDING. /' skills/sota-golang/SKILL.md   && perl -0pi -e 's/(\ndescription: PADDING\. )/$1 . ("filler text to breach the description cap. " x 25)/e' skills/sota-golang/SKILL.md )
probe 4 "SKILL.md description over the 1024-char cap" "OVER 1024"

# 7 — a skill missing from the router's routing table. The row's name is a relative link
# since ROADMAP 73 (n); the old literal `| `sota-golang` |` then matched nothing and the
# harness reported PROBE BROKEN, so match the name with or without its link.
( cd "$WT" && perl -ni -e 'print unless /^\| \[?`sota-golang`(\]\([^)]*\))? \|/' skills/sota/SKILL.md )
probe 7 "skill missing from the router routing table" "routing table missing:"

# 8 — a relative link to a *.md target that does not resolve.
( cd "$WT" && printf '\nSee [the missing page](docs/NO-SUCH-FILE-HERE.md).\n' >> README.md )
probe 8 "internal markdown link does not resolve" "BROKEN LINK"

# 13 — a scoreboard row with an empty Samples cell.
( cd "$WT" && perl -pi -e 's/\| 2 runs × 3, temp 0\.7 \|/|  |/ if /\*\*Completeness\*\* \(7 build tasks/' evals/results/RESULTS.md )  # prefix only: the row's wording grew on 2026-10-07 and broke a full-literal match
probe 13 "scoreboard row with no sample size" "NO SAMPLE SIZE:"

# 17 — a document that describes the checks, disagreeing with them. This is the
# shape that shipped twice: AGENTS.md kept its old count while the script grew.
# The mutation is DERIVED (decrement whatever count is there) rather than hardcoded.
# Every other probe pins a literal on purpose — but this one's literal is the
# invariant count, so it goes stale on every single check added: it did so twice on
# 2026-08-20 alone, and each time the landed-assertion caught it as PROBE BROKEN
# rather than as a defect. Deriving removes the recurring cost; the landed assertion
# still fires if the substitution matches nothing. The expected substring is likewise
# trimmed to the part that does not move.
( cd "$WT" && perl -pi -e 's/runs \*\*(\d+) checks\*\*/"runs **" . ($1 - 1) . " checks**"/e' AGENTS.md )
probe 17 "a doc's invariant count disagrees with the script" "but check-invariants.sh has"

# 17b — the same claim SPELLED OUT, in README.md. Both halves of this probe are the
# defect that actually shipped: README was not in the checked set at all, and its count
# was in words, so neither the file nor the form could be seen. It read "Twenty-five
# invariants" against a script with 29 for at least four releases.
( cd "$WT" && perl -pi -e 's/\*\*\d+ invariants\*\* enforce this/Twenty-five invariants enforce this/' README.md )
probe 17b "a spelled-out invariant count in README disagrees with the script" "(= 25) but check-invariants.sh has"

# 18 — a `§` reference left dangling by a renumbered section. This is the split
# hazard the check was built for: rename one heading and every citation of it
# across every skill still reads as a valid pointer. The mutation targets a
# section cited from ANOTHER skill on purpose — a same-file rename would be
# caught by eye, a cross-skill one never is.
( cd "$WT" && perl -pi -e 's/^## 1b\. Where the probe lives/## 1z. Where the probe lives/' \
     skills/sota-code-security/rules/12-verifying-the-verifier.md )
probe 18 "a section reference dangles after a renumber" "resolves nowhere"

# 19 — silencing the coverage check by EXEMPTING a check instead of probing it.
# That is the one-line move invariant 19's pin exists to stop, so it is the half
# worth probing: the other half (a check with no known-bad at all) demonstrated
# itself on introduction, when 19 flagged 19.
( cd "$WT" && perl -pi -e 's/^(\s*echo "\s+)12(\s+— mtime-based)/${1}12, 18${2}/' \
     scripts/check-negative-controls.sh )
probe 19 "a check is exempted rather than probed" "GREW by"

# 20 — §AUDIT drifting away from the rules files that hold its procedure. The pin is
# the forcing function to re-read sota/rules/01 §5; mutate the section and the pin must
# be the thing that complains. Mutating a HEADING would also trip invariant 18, so the
# edit is inside a pass's prose where only the hash can see it.
( cd "$WT" && perl -pi -e 's/^1\. \*\*Recon\.\*\* Inventory/1. **Recon.** Enumerate/' \
     skills/sota/SKILL.md )
probe 20 "router §AUDIT changed without the pin being re-read" "AUDIT DRIFT"

# 21 — a CHANGELOG version that shipped and never got a tag. Inserted BELOW the top
# entry on purpose: the top one is legitimately untagged on a release PR, so a probe
# that mutated it would prove nothing. The worktree shares the repo's .git, so
# `git tag -l` sees the real tags there and the check does not skip.
# Insert before the SECOND '## [' — i.e. BELOW the top entry. A first draft inserted before
# the FIRST one, which made 9.9.9 the top entry; invariant 5 then complained about the top
# entry instead, and the harness correctly reported FALSE PASS rather than crediting the catch.
( cd "$WT" && perl -0pi -e 's/(\n## \[[0-9])/++$n==2 ? "\n## [9.9.9] - 2026-01-01\n\nA version that shipped without a tag.\n$1" : $1/ge' CHANGELOG.md )
probe 21 "a CHANGELOG version was never tagged" "NO TAG for CHANGELOG version"


# 22 — a checklist bullet stranded inside a code fence. The real defect (PR #226,
# found 2026-09-05) put two of them in THIS file's `sota-code-security` rules/16 §2.2 example output, where they
# rendered as gate output for three weeks. The mutation reproduces that exactly:
# one bullet inserted into the fenced sample, flush-left, where a diff reader's eye
# reads it as another line of the example.
( cd "$WT" && perl -pi -e "s{^(\[2/10\] Every skills/\*/rules/\*\.md ends with an .## Audit checklist.\n)}{\$1- [ ] a checklist bullet nobody will read\n}" \
     skills/sota-code-security/rules/11-dead-path-diagnostics.md )
probe 22 "checklist bullet stranded inside a code fence" "CHECKLIST BULLET INSIDE A CODE FENCE"

# 23 — a CHANGELOG version heading whose link ref was never added. This is the real
# defect verbatim: 1.31.2, 1.32.0, 1.32.1 and 1.32.2 all shipped this way and were
# found by hand at the v1.32.3 cut. Targets a version BELOW the top entry and touches
# only the reference block, so no heading moves and invariants 5, 9 and 21 stay quiet —
# the (b) assertion would report a FALSE PASS otherwise.
( cd "$WT" && perl -0pi -e 's/^\[1\.32\.0\]: .*\n//m' CHANGELOG.md )
probe 23 "a CHANGELOG version heading has no link ref" "NO LINK REF for CHANGELOG version"

# 23b — a CHANGELOG file with NO link refs at all. Probe 23 removes one ref, so `refs`
# stayed non-empty and the empty case was never reached: there, grep's no-match exit
# under -e/pipefail ended the whole script silently at check 23, with 24 onward unreached
# (ROADMAP 75, reproduced 2026-10-09). This probe read FALSE PASS before that fix.
( cd "$WT" && perl -0pi -e 's/^\[\d+\.\d+\.\d+\]: .*\n//mg' docs/CHANGELOG-archive-2.md )
probe 23b "a CHANGELOG file has no link refs at all" "NO LINK REF for CHANGELOG version"

# 24 — AGENTS.md over its own 200-line target. The real defect twice over: 201 on
# 2026-09-05 and 202 on 2026-09-06, each time from adding an invariant's table row,
# each time caught only by a hand-run `awk`. Appends to a file no other check reads
# for length, so nothing else can complain first.
#
# THIS PROBE WENT INERT ON 2026-09-13 AND THE HARNESS CAUGHT IT. It appended exactly
# ONE line, which breached the cap only while AGENTS.md sat at 199. Offloading the
# invariants table took the file to 169 and the same mutation stopped breaching
# anything -- the gate correctly passed, and the probe reported NOT CAUGHT. That is
# the decay rules/12 1d describes -- a probe whose strength IS the subject's slack, so
# improving the subject disarms it, with no red build at the moment of decay. The rule
# was added in this same change; a sweep with a positive control confirmed the library
# did not already cover it. Pad to the cap from wherever the file actually is, and clamp,
# so the probe's strength no longer depends on the file's slack.
( cd "$WT" && python3 -c "
import sys
n = sum(1 for _ in open('AGENTS.md'))
need = 200 - n + 1
sys.stderr.write('probe 24: AGENTS.md is %d lines; padding %d to breach 200\\n' % (n, need))
open('AGENTS.md','a').write('padding to breach the always-loaded cap\\n' * max(need, 1))
" )
probe 24 "AGENTS.md over its own 200-line target" "it must stay UNDER 200"

# 24b — the cap's PREMISE, not its arithmetic (rules/10 §1's proxy question). The
# 200 only matters because CLAUDE.md/GEMINI.md symlink here and the file therefore
# loads every session. Replace the symlink with a copy and the cap still passes while
# guarding something nobody loads. Uses python3 for the unlink+copy so the mutation is
# a single, assertable step.
( cd "$WT" && python3 -c "import os,shutil; os.remove('CLAUDE.md'); shutil.copy('AGENTS.md','CLAUDE.md')" \
    && git add CLAUDE.md >/dev/null 2>&1 )
probe 24b "CLAUDE.md is a copy, not a symlink to AGENTS.md" "not a symlink (120000)"

# 25 — a newly added eval flag that never reaches evals/README.md. This is
# --no-gate-arm's own defect, replayed: it shipped in v1.33.0 documented in the root
# README and in --help, and not in the harness's front door.
( cd "$WT" && perl -pi -e 's/^(    ap\.add_argument\("--out", default=None\))/    ap.add_argument("--brand-new-undocumented", action="store_true")\n$1/' evals/run-completeness.py )
probe 25 "a new eval flag is undocumented in evals/README.md" "undocumented eval flags rose to"

# 25b — ROADMAP 41's half: a whole new RUNNER that never reaches evals/README.md.
# The flag probe above cannot catch this and that is the point: the runner it replays
# (run-routing-recall.py) shipped six flags whose names were already in the file from
# other runners, so the undocumented count did not move by one. Named `.py` under
# evals/ because that is the scan's own denominator; the string is chosen so no
# substring of it appears in the README.
( cd "$WT" && printf '#!/usr/bin/env python3\n"""probe."""\n' > evals/run-zzz-probe-unnamed.py )
probe 25b "a whole new eval runner is not named in evals/README.md" "are not named in evals/README.md"
rm -f "$WT/evals/run-zzz-probe-unnamed.py"

# 26 — the drift that actually happened, three times in one session: the priorities
# table left pointing at an item its own ledger had closed. Mutate the TABLE, not the
# ledger, so the probe exercises the arm that failed in the field rather than the
# easiest one to break (an off-by-one in the header would also fire, on a different
# arm). Uses the highest ledger number + 1, which is guaranteed absent from the open
# list and from every row, so the probe cannot accidentally name a real open item.
( cd "$WT" && python3 - <<'MUT'
import re, pathlib
p = pathlib.Path("docs/ROADMAP.md"); t = p.read_text()
nums = [int(x) for x in re.findall(r'(?m)^\|\s*(\d+)\s*\|', t)]
ghost = max(nums) + 1
t = re.sub(r'(?m)^(\| \*\*1\*\* \| )\*\*', r'\g<1>**Item %d — ' % ghost, t, count=1)
p.write_text(t)
MUT
git add docs/ROADMAP.md >/dev/null 2>&1 )
probe 26 "priorities table cites an item that is not open" "priorities table points at item"

# 26b — the TOTALS arm, added 2026-09-21 with the assertion it exercises. The field
# instance was "Of 58 items, 55 are closed" against a 59-row ledger: a sentence in a
# different section from the gated header line, so it drifted on its own and no gate
# had the predicate. The mutation is DERIVED from the ledger (row count + 1) rather
# than hardcoded, so it cannot go stale the way the literals above can -- it is wrong
# by construction for any ledger size, which is the property a count probe needs.
( cd "$WT" && python3 - <<'MUT'
import re, pathlib
p = pathlib.Path("docs/ROADMAP.md"); t = p.read_text()
rows = len({int(x) for x in re.findall(r'(?m)^\|\s*(\d+)\s*\|\s*\*\*', t)})
t = re.sub(r'Of \d+ items, (\d+) (are|is) closed',
           lambda m: 'Of %d items, %s %s closed' % (rows + 1, m.group(1), m.group(2)),
           t, count=1)
p.write_text(t)
MUT
git add docs/ROADMAP.md >/dev/null 2>&1 )
probe 26b "roadmap total disagrees with the ledger row count" "but the ledger has"

# 27 — a deferral marker with no revisit condition. Mutates the whole CELL, not a
# prefix of it: a first attempt replaced only the opening words, the rest of the cell
# still carried "revisit", and the probe reported a catch that never happened. Asserts
# the cell actually changed before running, per rules/11 `sota-code-security` rules/16 §2.5.
( cd "$WT" && python3 - <<'MUT'
import re, pathlib
p = pathlib.Path("docs/ADOPTION-LOG.md"); lines = p.read_text().splitlines()
i = next(i for i, l in enumerate(lines)
         if re.search(r'(?:^|\|)\s*(?:-\s+)?\*\*DEFERRED\s+—', l) and '|' in l)
cells = lines[i].split('|')
j = next(j for j, c in enumerate(cells) if 'DEFERRED' in c)
assert 'revisit' in cells[j] or 'once' in cells[j], "fixture drift: cell had no trigger to remove"
cells[j] = " **DEFERRED — parked** "
lines[i] = '|'.join(cells)
p.write_text("\n".join(lines) + "\n")
MUT
git add docs/ADOPTION-LOG.md >/dev/null 2>&1 )
probe 27 "a deferral with no revisit trigger" "names no revisit trigger"

# 27b — the converse: a live deferral written WITHOUT the marker. "**deferred** — revisit
# trigger: …" is one of the five shapes found in the ledger on 2026-10-23, invisible to the
# marker check above and to /sota-resume. Asserts the appended row really carries no marker.
( cd "$WT" && python3 - <<'MUT'
import re, pathlib
p = pathlib.Path("docs/ADOPTION-LOG.md")
row = "| probe idea | **deferred** — revisit trigger: the next probe run | — |"
assert not re.search(r'(?:^|\|)\s*(?:-\s+)?\*\*DEFERRED\s+—', row), "fixture drift: the row carries the marker"
p.write_text(p.read_text().rstrip("\n") + "\n" + row + "\n")
MUT
git add docs/ADOPTION-LOG.md >/dev/null 2>&1 )
probe 27b "a live deferral without the marker" "without the **DEFERRED — marker"

# 27d — a bare "**deferred**" cell with NO trigger text at all: 27b's row says "revisit trigger",
# so it passes through the old converse; this row does not, and only the BARE pattern (ROADMAP 97,
# 2026-11-19) catches it. Eight such rows had stood unseen in the ledger since 2026-10-23.
( cd "$WT" && python3 - <<'MUT'
import re, pathlib
p = pathlib.Path("docs/ADOPTION-LOG.md")
row = "| CUDA-like probe | an incidental sentence | **deferred** |"
assert not re.search(r'(?:^|\|)\s*(?:-\s+)?\*\*DEFERRED\s+—', row), "fixture drift: the row carries the marker"
assert not re.search(r'revisit trigger', row, re.I), "fixture drift: the old converse would catch this row"
p.write_text(p.read_text().rstrip("\n") + "\n" + row + "\n")
MUT
git add docs/ADOPTION-LOG.md >/dev/null 2>&1 )
probe 27d "a bare **deferred** cell with no trigger and no marker" "without the **DEFERRED — marker"

# 28 — an eval case set that never says how its cases were chosen. This is
# prompt-independence.jsonl's own defect replayed: the rule lived in the results doc
# and not in the case file, in the set backing the +0.509 headline.
# The `if $. < 40` this used to carry pinned the mutation to the subject's SHAPE: the gate
# greps the WHOLE file, so one prose mention of the token below line 40 re-satisfied it and
# this probe reported INERT while the gate was fine. Observed 2026-09-14 when a case comment
# said "selection rule" in passing. Mutate every occurrence; let the gate's own scope decide.
( cd "$WT" && perl -pi -e 's/SELECTION RULE/how it was built/g' evals/cases/desc-routing-regressions.jsonl \
    && git add evals/cases/desc-routing-regressions.jsonl >/dev/null 2>&1 )
probe 28 "an eval case set declares no SELECTION RULE" "no 'SELECTION RULE' comment"

# --- probes for a DIFF-BASED check --------------------------------------------
# Checks 11, 14 and 29 read `git diff <merge-base>...HEAD`, so a mutation in the
# working tree is invisible to them: they see a clean HEAD and correctly report "not
# a release commit". 11 and 14 sat unprobed for that reason, declared as "needs state
# a worktree lacks" — and that reason was WRONG, which is why writing 29's probe had
# to close them too. A worktree does not lack a merge base; it lacks a COMMIT, and
# this harness can make one, on a detached HEAD that nothing references and `cleanup`
# throws away with the worktree. EXPECTED_UNPROBED drops 11 and 14 in the same change
# (invariant 19 fails on a pin that still exempts a check now probed).
#
# It needs its own probe function for two reasons, and neither is a relaxation:
#   - `probe`'s mutation-took assertion is `git status --porcelain` non-empty, which a
#     committed mutation clears. This asserts HEAD MOVED and that the commit touched
#     files — strictly more than a dirty tree.
#   - `restore`'s `git reset --hard HEAD` would preserve the probe commit, leaking it
#     into every later probe. This resets to the ORIGINAL sha, captured before any.
WT_ORIG=$(git -C "$WT" rev-parse HEAD)
wt_commit() {  # <message> — commit whatever the caller staged/changed
  # --no-verify is REQUIRED, not a shortcut: this repo installs check-invariants.sh as a
  # pre-commit hook, and every mutation below is deliberately invariant-breaking. Without
  # it the hook rejects the commit, wt_commit aborts, and all three diff-based probes
  # plus the whole of part B never run — which is exactly what happened on the first
  # draft, loudly, because the abort is FATAL rather than a warning.
  ( cd "$WT" && git add -A >/dev/null 2>&1 \
      && git -c user.email=probe@invalid -c user.name="negative control" \
             commit -q --no-verify -m "$1" ) \
    || { echo "FATAL: probe commit failed — the diff-based probes below would be inert."; exit 1; }
}
wt_rewind() {  # back to the original HEAD, with the gate under test re-copied
  ( cd "$WT" && git reset -q --hard "$WT_ORIG" && git clean -fdq ) >/dev/null 2>&1 \
    || { echo "FATAL: could not rewind the probe worktree to $WT_ORIG."; exit 1; }
  cp "$REPO/$GATE" "$WT/$GATE"
  cmp -s "$REPO/$GATE" "$WT/$GATE" || { echo "FAIL: gate copy did not survive rewind"; exit 1; }
}
probe_committed() {  # <id> <name> <expected substring>  — commit already made
  local id="$1" name="$2" want="$3"
  shard_take || { wt_rewind; return; }
  tested=$((tested + 1))
  PROBED_IDS="$PROBED_IDS ${id%%[a-z]*}"
  local head; head=$(git -C "$WT" rev-parse HEAD)
  if [ "$head" = "$WT_ORIG" ] || [ -z "$(git -C "$WT" diff --name-only "$WT_ORIG" "$head")" ]; then
    echo "  [$id] $name — PROBE BROKEN: no commit landed on top of the worktree HEAD."
    echo "        This is a defect in the probe, not evidence about the gate."
    failed=$((failed + 1))
  else
    run_gate
    if [ "$GATE_RC" -eq 0 ]; then
      echo "  [$id] $name — NOT CAUGHT: the gate still passed. This check is INERT."
      failed=$((failed + 1))
    elif case "$GATE_OUT" in (*"$want"*) true ;; (*) false ;; esac; then
      echo "  [$id] $name — caught"
      caught=$((caught + 1))
    else
      echo "  [$id] $name — FALSE PASS: gate failed, but not for this reason."
      echo "        expected to see: $want"
      printf '%s\n' "$GATE_OUT" | grep -E '^ +[A-Z]' | head -3 | sed 's/^ */        got: /'
      failed=$((failed + 1))
    fi
  fi
  wt_rewind
}

probe_committed_green() {  # <id> <name> <expected ok-substring> — commit already made
  shard_take || { wt_rewind; return; }
  # The inverse of probe_committed: for an EXEMPTION, the gate must stay green. A bare
  # "exit 0" is too weak — a check that SKIPPED is also green, so the pass would prove
  # nothing (probe 29b's lesson: an escape that can never fire is a checkbox). Assert
  # the exempting check's own ok-line, which only appears if it ran and exempted.
  local id="$1" name="$2" want="$3"
  tested=$((tested + 1))
  PROBED_IDS="$PROBED_IDS ${id%%[a-z]*}"
  local head; head=$(git -C "$WT" rev-parse HEAD)
  if [ "$head" = "$WT_ORIG" ] || [ -z "$(git -C "$WT" diff --name-only "$WT_ORIG" "$head")" ]; then
    echo "  [$id] $name — PROBE BROKEN: no commit landed on top of the worktree HEAD."
    failed=$((failed + 1))
  else
    run_gate
    if [ "$GATE_RC" -ne 0 ]; then
      echo "  [$id] $name — EXEMPTION DID NOT HOLD: the gate failed on a change it must allow."
      printf '%s\n' "$GATE_OUT" | grep -E '^ +[A-Z]' | head -3 | sed 's/^ */        got: /'
      failed=$((failed + 1))
    elif case "$GATE_OUT" in (*"$want"*) true ;; (*) false ;; esac; then
      echo "  [$id] $name — caught"
      caught=$((caught + 1))
    else
      echo "  [$id] $name — FALSE PASS: green, but the exempting check never said so."
      echo "        expected to see: $want"
      # SHOW WHAT IT ACTUALLY SAID. The first version printed only the expectation,
      # which makes a FALSE PASS undiagnosable -- the one state where you most need the
      # observed value. rules/11 2.2: report the denominator, not just the verdict.
      printf '%s\n' "$GATE_OUT" | grep -E '^\[3[01]/|^    ok \(' | tail -4 | sed 's/^ */        got: /'
      failed=$((failed + 1))
    fi
  fi
  wt_rewind
}

# 27c — the exemption side of 27: a valid deferral whose marker cell QUOTES a pipe. Markdown
# writes a literal pipe inside a table cell as `\|`, and a bare split('|') cut the cell at the
# backslash, so "revisit trigger" fell into the next fragment and a correct row failed
# (2026-10-25, a cell quoting `cmd || echo none`). Green, with 27's own ok-line, or it is not
# the escape being proven.
( cd "$WT" && python3 - <<'MUT'
import pathlib, re
p = pathlib.Path("docs/ADOPTION-LOG.md")
row = ("| probe idea | **DEFERRED — absence reporters of the form `cmd \\|\\| echo none`; "
       "revisit trigger: the next probe run** | — |")
cells = [c for c in row.split('|') if 'DEFERRED' in c]
assert cells and not re.search('revisit', cells[0]), "fixture drift: a bare split no longer cuts the cell"
p.write_text(p.read_text().rstrip("\n") + "\n" + row + "\n")
MUT
)
wt_commit "probe: a deferral whose marker cell quotes an escaped pipe"
probe_committed_green 27c "a marker cell quoting an escaped pipe still names its trigger" \
  "each naming a trigger"


# 29 — a release that edits a skill description and declares no routing check. This
# is v1.35.0's own defect replayed: sota-skill-security shipped a description carrying
# "instruction file" twice, took r1_token_count's traffic from sota-llm-engineering
# 3/3 → 0/3, and was live for a day with invariants 4, 7 and 15 all green.
#
# Bumping VERSION also trips the other release-time checks (5 on the manifests, 14 on
# the front door, 21/23 on the CHANGELOG). That is collateral, not a false pass: the
# assertion is check 29's own sentence, which appears only if check 29 fired. A probe
# whose mutation trips one gate and is asserted against another is the FALSE PASS this
# harness refuses, and this is not that.
( cd "$WT" && perl -pi -e 's/^(description: )/$1Probe rewrite of the routing surface. / if $. < 10' \
      skills/sota-golang/SKILL.md \
    && printf '99.0.0\n' > VERSION )
wt_commit "probe: a release that rewrites a skill description"
# The expected string is a SENTENCE THE CHECK PRINTS, not its [29/29] heading. The first
# draft asserted "declares no routing check", which is the heading's wording reversed and
# appears nowhere in the diagnostic — the probe read FALSE PASS while the gate was
# working perfectly. Assert on output, never on a label you wrote from memory.
probe_committed 29 "a release changes a description and declares no routing check" \
  "this release changes the routing surface"

# 29b — the escape hatch has to be TRUE, not merely present. Same release, this time
# WITH a **Routing checked:** line that resolves to a file which exists and has
# nothing to do with routing. Invariant 11's escapes are declarations-that-must-hold;
# so is this one, and a declaration nobody resolves is a checkbox.
( cd "$WT" && perl -pi -e 's/^(description: )/$1Probe rewrite of the routing surface. / if $. < 10' \
      skills/sota-golang/SKILL.md \
    && printf '99.0.0\n' > VERSION \
    && perl -0777 -pi -e 's/^## \[/## [99.0.0] - 2099-01-01\n\n**Routing checked:** VERSION\n\n## [/m' \
      CHANGELOG.md )
wt_commit "probe: a release declaring a routing check that resolves nowhere"
probe_committed 29b "a routing declaration that resolves to an unrelated file" \
  "never mentions desc-routing-regressions"

# 29c — THE THIRD WAY THE SAME HATCH FAILS: a declaration that resolves, mentions the
# regression set, and is STALE. Until 2026-09-20 check 29 stopped at existence, so a
# release could satisfy it by naming a months-old run: the classifier it measured was a
# different one, and nobody re-ran it. Reported-but-never-read, in gate form.
#
# The fixture points at a REAL past artifact rather than a synthetic one, which is what
# makes it strict: evals/results/2026-09-09/ROUTING-REGRESSION-RUN.md exists and mentions
# desc-routing-regressions twice, so it clears every predicate check 29 had BEFORE this
# one. The probe can therefore only score on the date comparison -- a catch for the wrong
# reason is impossible here by construction, rather than by assertion.
( cd "$WT" && perl -pi -e 's/^(description: )/$1Probe rewrite of the routing surface. / if $. < 10' \
      skills/sota-golang/SKILL.md \
    && printf '99.0.0\n' > VERSION \
    && perl -0777 -pi -e 's/^## \[/## [99.0.0] - 2099-01-01\n\n**Routing checked:** evals\/results\/2026-09-09\/ROUTING-REGRESSION-RUN.md\n\n## [/m' \
      CHANGELOG.md )
wt_commit "probe: a release declaring a routing check that predates the change"
probe_committed 29c "a routing declaration older than the description it covers" \
  "predates the change it claims to"

# 29d — THE HOLE 29/29b/29c COULD NOT SEE: every one of them edits a description INSIDE the
# release commit, the one place a merge-base comparison looks. Real description edits land in
# ordinary PRs, where 29 does not fire, so by the release they sit in the merge base and the
# old check reported "unchanged". v1.54.0 shipped exactly that way: sota-devsecops (#644) and
# sota-rust (#642) changed after v1.53.0, and the release PR's check read "43 descriptions
# unchanged since the merge base".
#
# REPLAYED ON REAL HISTORY, NOT A FAKE TAG. A synthetic tag or a moved origin/main would be
# written into the refs this worktree SHARES with the real repository. So the worktree is
# rewound to b92046f8 (#673, the last commit before the v1.54.0 release commit), which holds
# both edits, is an ancestor of main (so it becomes the merge base), and reaches v1.53.0 as
# its newest tag. The probe commit bumps VERSION and nothing else, as a release PR does.
# Every precondition is checked as a fact of history first: a missing tag or commit (a
# shallow clone, a fork without tags) is a PROBE BROKEN, never a skip, because CI fetches
# full history and tags and a silent skip would hide the probe going away.
P29D_AT=b92046f85a835c0e124a18fe3763f4c7d5673d36
P29D_PREV=v1.53.0
p29d_desc() {  # <rev> — sota-rust's frontmatter description block at that revision
  git show "$1:skills/sota-rust/SKILL.md" 2>/dev/null | awk '
    /^description:/ {f=1; print; next}
    f && /^[A-Za-z_-]+:/ {exit}
    f {print}'
}
p29d_pre=""
if ! git cat-file -e "${P29D_AT}^{commit}" 2>/dev/null; then
  p29d_pre="commit ${P29D_AT:0:12} is not in this clone"
elif ! git rev-parse -q --verify "refs/tags/$P29D_PREV" >/dev/null; then
  p29d_pre="tag $P29D_PREV is not in this clone"
elif ! git merge-base --is-ancestor "$P29D_PREV" "$P29D_AT"; then
  p29d_pre="$P29D_PREV is not an ancestor of ${P29D_AT:0:12}"
elif ! git merge-base --is-ancestor "$P29D_AT" origin/main 2>/dev/null; then
  p29d_pre="${P29D_AT:0:12} is not an ancestor of origin/main, so it cannot be the merge base"
else
  p29d_then=$(p29d_desc "$P29D_PREV"); p29d_now=$(p29d_desc "$P29D_AT")
  if [ -z "$p29d_then" ] || [ -z "$p29d_now" ]; then
    p29d_pre="could not read sota-rust's description at $P29D_PREV or ${P29D_AT:0:12}"
  elif [ "$p29d_then" = "$p29d_now" ]; then
    p29d_pre="sota-rust's description is the same at $P29D_PREV and ${P29D_AT:0:12}: nothing to miss"
  fi
fi
if [ -n "$p29d_pre" ]; then
  if shard_take; then
    tested=$((tested + 1)); failed=$((failed + 1)); PROBED_IDS="$PROBED_IDS 29"
    echo "  [29d] a release whose description edits were merged before it — PROBE BROKEN: $p29d_pre."
    echo "        This is a defect in the probe's environment, not evidence about the gate."
  fi
else
  ( cd "$WT" && git reset -q --hard "$P29D_AT" && git clean -fdq ) >/dev/null 2>&1 \
    || { echo "FATAL: could not rewind the probe worktree to ${P29D_AT:0:12}."; exit 1; }
  cp "$REPO/$GATE" "$WT/$GATE"
  ( cd "$WT" && printf '99.0.0\n' > VERSION )
  wt_commit "probe: a release that bumps VERSION over description edits merged before it"
  probe_committed 29d "a release whose description edits were merged before it" \
    "this release changes the routing surface"
fi

# --- probes 11/11b/11c need a NON-sweep branch ------------------------------------
# Invariant 11 deliberately EXEMPTS a sweep-shaped diff (>= SWEEP_MIN_SKILL_FILES skill
# files) because that is what a real re-verification looks like. On a branch that already
# carries such a diff the exemption covers the probe's mutation too, the gate correctly
# passes, and the probe reports "NOT CAUGHT: INERT" -- accusing a healthy gate.
#
# Measured 2026-09-23: the checklist-format unification touched ~42 skill files and turned
# all three of these red at once while invariant 11 worked exactly as designed. This is
# probe-assumption drift: the probe TEXT stayed correct, the branch stopped satisfying its
# stated premise ("the diff is one file, not sweep-shaped").
#
# So skip, loudly, with the count. A probe that blames a healthy gate for its own stale
# premise is worse than no probe -- this harness exists to catch exactly that.
_sweep_min=$(sed -n 's/^SWEEP_MIN_SKILL_FILES=\([0-9]*\).*/\1/p' scripts/check-invariants.sh | head -1)
_base=$(git merge-base HEAD origin/main 2>/dev/null || true)
if [ -n "${_base:-}" ]; then
  _nskill=$(git diff --name-only "$_base"..HEAD -- 'skills/*' | wc -l | tr -d ' ')
else
  _nskill=0
fi
if [ "${_nskill:-0}" -ge "${_sweep_min:-20}" ]; then
  echo "  [11/11b/11c] SKIPPED -- this branch's own diff is sweep-shaped (${_nskill} skill files"
  echo "        >= ${_sweep_min}), so invariant 11's sweep exemption applies to the probe's"
  echo "        mutation too. The gate is not inert; the probe's premise does not hold here."
  SKIPPED_IDS="$SKIPPED_IDS 11"
else

# 11 — LAST-VERIFIED moved by an ordinary edit. The stamp records a FULL
# re-verification of the library against primary sources; the 2026-07-08 sweep touched
# 100 skill files. Both escapes must be absent for this to fire: the diff is one file,
# not sweep-shaped, and the CHANGELOG says nothing about the stamp.
( cd "$WT" && printf '2099-12-31\n' > LAST-VERIFIED )
wt_commit "probe: move the freshness stamp with no sweep behind it"
probe_committed 11 "LAST-VERIFIED moved without a sweep" \
  "LAST-VERIFIED changed, but this diff touches only"

# 11b — THE ESCAPE, not the failure. Escape (b) was a bare substring match until
# 2026-09-14, so any added CHANGELOG line containing the token excused a stamp move —
# and, because the harness runs the gate against a diff, a line like this one made
# probe 11 above report the check INERT even in a PR that never moved the stamp. It
# happened twice. A gate with a declared escape needs a known-bad for THE ESCAPE
# (docs/CONVENTIONS-LEDGER.md: "an escape hatch matched by substring is wider than its
# intent"), which is what this is: the token is present, the declaration is not.
( cd "$WT" && printf '2099-12-31\n' > LAST-VERIFIED \
    && perl -0777 -pi -e 's/^(## \[[^\n]*\n)/$1\n- Nothing to re-verify: the LAST-VERIFIED sweep is not due yet.\n/m' \
      CHANGELOG.md )
wt_commit "probe: a CHANGELOG that mentions the stamp without declaring it"
probe_committed 11b "a CHANGELOG mention of LAST-VERIFIED that declares no date" \
  "the declaration must name BOTH"

# 11c — the other side of the same hatch: a REAL rolling-pass declaration must still be
# allowed through, or the tightening above has quietly collapsed escape (b) into escape
# (a) and removed the rolling path docs/MAINTENANCE.md allows. probe_committed_green
# asserts the exempting check's own ok-line, so a gate that passes for some unrelated
# reason cannot score here.
#
# The mutation must add its line INSIDE the existing top section, not as a new
# "## [Unreleased]" heading: a second one trips the duplicate-heading check, and a green
# probe needs the WHOLE gate green. The first draft did exactly that and read EXEMPTION
# DID NOT HOLD while check 11 was printing its ok-line — a probe defect wearing a gate
# defect's error message.
( cd "$WT" && printf '2099-12-31\n' > LAST-VERIFIED \
    && perl -0777 -pi -e 's/^(## \[[^\n]*\n)/$1\n- Rolling accuracy pass complete; LAST-VERIFIED moved to 2099-12-31.\n/m' \
      CHANGELOG.md )
wt_commit "probe: a rolling pass that declares its new stamp properly"
probe_committed_green 11c "a declaration naming the new stamp is accepted" \
  "LAST-VERIFIED moved and declared in the CHANGELOG"
fi

# 14 — a release that declares no front-door terms. Its own defect replayed: at the
# v1.19.7 cut, five capabilities had shipped across three releases with zero mentions
# anywhere a reader looks.
( cd "$WT" && printf '99.0.0\n' > VERSION )
wt_commit "probe: a release with no front-door declaration"
probe_committed 14 "a release declares no front-door check" \
  "declares no front-door check"

# 14b — THE DIRECTION PROBE 14 CANNOT SEE, and the regression that blocked v1.42.0.
# Probe 14 proves a MISSING declaration fails. Nothing proved a VALID one passes, and
# invariant 14 could reject a correct release from v1.19.7 until 2026-09-14: its
# per-term test was `printf | grep -v | grep -qiF`, and `grep -q` exits on its first
# match and closes the pipe, so the upstream `grep -v` dies of SIGPIPE (141) and
# `set -o pipefail` makes THAT the pipeline's status. It fires only when the term
# appears early enough that grep -q exits while grep -v is still writing — i.e. on a
# section larger than the pipe buffer. So this fixture must make the section BIG while
# leaving the declared term at the TOP: a small section passes either way and proves
# nothing, which is how this survived every release until one entry grew to 497 lines.
#
# IT MUST BUILD ITS OWN RELEASE. The first draft only padded the CHANGELOG, and passed
# locally on the release branch purely because VERSION already differed from the merge
# base there. On any other branch invariant 14 reports "not a release commit" and never
# runs — the probe then goes green on a check that SKIPPED, which is exactly the
# FALSE PASS probe_committed_green exists to refuse. CI caught it on the very next PR.
# `sota-code-security` rules/12 §1d: a probe's assumption drifts while its text stays
# correct, and a local green on a diff-based check is one tree at one moment.
#
# It RENAMES the top section rather than adding one: a new `## [99.0.0]` heading would
# push the real top version below it, and on a release branch that version is untagged
# until the merge, so invariant 21 would fail the gate for an unrelated reason.
( cd "$WT" && python3 - <<'MK14B'
import re, subprocess

ver = '99.0.0'

# AND IT MUST BUILD ITS OWN TAG STATE, not merely its own release heading. The
# claim-rewrite below is what stops invariant 34 firing on the cut's own "· v<current>"
# claims -- but on an ordinary PR that rewrite is INERT, because v<VERSION> is already
# tagged and 34 passes whether or not we rewrite. So the regression it guards (the blocked
# v1.43.0 cut) is invisible to every non-release CI run and would return unnoticed until
# the next real cut -- the same class as the header note above: a probe whose assumption
# holds only on the branch it was written on. Put the tree into the state a cut produces
# -- a current version with NO tag, and one claim about it -- before bumping to `ver`.
# Measured 2026-09-19 as a differential: without the rewrite below this fails invariant 34
# with "claims v1.97.0, which is not a tag and is not the current VERSION"; with it, green.
cut = '1.97.0'                     # untagged by construction, and inside 34's `v1.*` scope
assert subprocess.run(['git', 'rev-parse', '-q', '--verify', 'refs/tags/v' + cut],
                      capture_output=True).returncode != 0, \
    'v%s must not be a tag, or this fixture stops exercising the rewrite' % cut
# The REAL current version, read before VERSION is overwritten: the cut's own claims about it
# ("since v<current>") must be rewritten below as well. Reading VERSION only after writing `cut`
# rewrote claims about 1.97.0 alone, so the v1.56.1 cut's "since v1.56.1" failed this probe
# (2026-11-19); v1.56.0 escaped only because its README sentence began with a capital "Since".
real_release = open('VERSION').read().strip()
open('VERSION', 'w').write(cut + '\n')
with open('docs/MAINTENANCE.md', 'a', encoding='utf-8') as fh:
    fh.write('\nNegative-control fixture line, rewritten by probe 14b (\u00b7 v%s).\n' % cut)

# INVARIANT 34 MUST BE NEUTRALISED TOO -- the same lesson as the invariant-29 note below,
# found by the first release cut after 34 landed (v1.43.0). 34 exempts exactly one untagged
# version: the one in VERSION, because at cut time the tag does not exist yet. So the moment
# this fixture bumps VERSION, every legitimate "· v<current>" claim the cut just wrote into
# the tree becomes a claim about an untagged version, 34 fires CORRECTLY, and the gate rejects
# a change 14b must allow -- which the probe then reports against invariant 14. The fixture,
# not the invariant, is what is unrealistic. Rewriting those claims to the synthetic version
# removes them from 34's scope entirely (its pattern matches only `v1.*`).
old_release = open('VERSION').read().strip()
open('VERSION', 'w').write(ver + '\n')
claim = re.compile(r'((?:\bat|\bin|\bsince|\buntil|\bshipped in|·)\s+)v(?:' + re.escape(old_release)
                   + '|' + re.escape(real_release) + r')\b')
for f in subprocess.run(['git', 'ls-files', '*.md'],
                        capture_output=True, text=True).stdout.split():
    try:
        s = open(f, encoding='utf-8').read()
    except OSError:
        continue
    swapped = claim.sub(r'\1v' + ver, s)
    if swapped != s:
        open(f, 'w', encoding='utf-8').write(swapped)

# Invariant 5 wants VERSION == plugin.json == CHANGELOG top, or the gate fails on
# lockstep before invariant 14 is ever reached.
pj = open('.claude-plugin/plugin.json').read()
pj = re.sub(r'"version":\s*"[^"]*"', '"version": "%s"' % ver, pj, count=1)
open('.claude-plugin/plugin.json', 'w').write(pj)

lines = open('CHANGELOG.md').read().split('\n')
start = next(i for i, l in enumerate(lines) if l.startswith('## ['))
try:
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith('## ['))
except StopIteration:
    end = len(lines)
old_ver = lines[start].split('[', 1)[1].split(']', 1)[0]

# The whole top section is replaced, so a real declaration cannot survive and
# contribute extra terms. "Kubernetes" is a term that genuinely appears on the front
# door; it is placed FIRST in the body, which is the position that triggered the bug.
# A green probe must leave the WHOLE gate green, and this one builds a synthetic RELEASE on
# top of whatever branch is under test. On a branch that edits a skill description invariant
# 29 then fires — correctly — and the probe reports EXEMPTION DID NOT HOLD against invariant
# 14, which passed. Observed 2026-09-14 on the branch that added rules/07. Declaring the
# routing check here keeps 29 satisfied so 14 is the only thing this fixture tests.
# The artifact must carry a date in its path and post-date the last description edit
# (29's currency test, added 2026-09-20). The fixture declared the undated case file until
# 2026-09-25, which failed 29 the first time a branch edited a description after that
# date -- the probe's premise drifted while its text stayed correct. So it writes one.
import os
os.makedirs('evals/results/2099-12-31', exist_ok=True)
open('evals/results/2099-12-31/routing-fixture.md', 'w').write(
    'Negative-control fixture for probe 14b: stands in for a desc-routing-regressions run.\n')
body = ['## [%s] - 2099-12-31' % ver, '',
        '**Front door checked:** Kubernetes', '',
        '**Routing checked:** evals/results/2099-12-31/routing-fixture.md', '',
        'Kubernetes is named here, first, and on the front door.', '']
body += ['padding line with no heading link checkbox or number'] * 3000
body += ['']
lines[start:end] = body
text = '\n'.join(lines)

# Invariant 23: the heading needs its own link reference. Rename the old one if there
# was one (there is not, when the top entry was [Unreleased]) and append otherwise.
# The WHOLE ref line is rewritten, not just its label: invariant 23 checks the ref's
# TARGET too, and swapping only the `[1.42.0]: ` prefix left it pointing at
# /releases/tag/v1.42.0 — caught by invariant 23 on this fixture's first dry run.
newref = '[%s]: https://github.com/martinholovsky/SOTA-skills/releases/tag/v%s' % (ver, ver)
text, n = re.subn(r'^\[%s\]:.*$' % re.escape(old_ver), newref, text, count=1, flags=re.M)
if not n:                          # top entry was [Unreleased]: it had no ref
    text = text.rstrip('\n') + '\n' + newref + '\n'
open('CHANGELOG.md', 'w').write(text)
MK14B
)
wt_commit "probe: a valid front-door declaration in a section past the pipe buffer"
probe_committed_green 14b "a valid front-door declaration must PASS in a large entry" \
  "terms declared, all resolve"

# 30 — a declared count that disagrees with the list it counts. The real defect:
# README.md said "Eleven classes of defect" above a list of 26, correct when written
# and fifteen behind seventeen days later. The mutation edits the NUMBER, leaving the
# list alone, which is exactly how the defect arises in practice (someone adds a
# bullet and never touches the sentence above it). The pattern matches any spelled-out
# number: pinned to "Twenty-nine", it went INERT the day the list reached thirty (v1.49.1).
( cd "$WT" && perl -pi -e 's/^[A-Z][a-z]+(?:-[a-z]+)? classes of defect/Eleven classes of defect/' docs/PRACTICES.md )
probe 30 "a declared count disagrees with the list it counts" \
  "match(es) of"

# 30b — THE OTHER DIRECTION, and the one that actually happens: the list grows and
# the sentence is left behind. Mutating the number proves the comparison runs;
# mutating the LIST proves it is anchored to the list rather than to a literal.
# A probe that only ever edits one side cannot tell those apart.
( cd "$WT" && perl -0777 -pi -e 's/(\n- \*\*Controls that are inert\*\*)/\n- **A probe-injected extra class** that nothing counted.$1/' docs/PRACTICES.md )
probe 30b "the list grew and the count stayed behind" \
  "match(es) of"

# 30c — the gate must FAIL CLOSED when it finds no markers at all. Deleting every
# marker is the cheapest way to silence this check, so it must be the loudest
# failure, not a quiet ok over an empty scan (rules/11 2.2 aimed at ourselves).
#
# THE FILE LIST WAS HARDCODED AND WENT STALE THE SAME DAY. The first draft deleted
# markers from README.md and docs/ROADMAP.md; a third marker was then added to
# docs/CONVENTIONS-LEDGER.md, one survived, the scope was never empty, and the probe
# reported NOT CAUGHT against a healthy gate. Note that "assert the mutation took"
# passed throughout -- two files really were edited. Same family as 1d's decay: the
# probe's ASSUMPTION changed while its text stayed correct. Enumerate the population
# the way the gate does, so the probe cannot fall behind it.
# REGULAR FILES ONLY (mode 100644). `perl -pi` REPLACES a symlink with a regular
# file, and CLAUDE.md/GEMINI.md are symlinks to AGENTS.md — so a naive `git ls-files
# '*.md'` sweep converts them, which is the very defect invariant 24b exists to catch.
# The probe would then trip 24b as well as 30, and a catch for the wrong reason is the
# FALSE PASS this harness refuses. Verified while writing this: the same one-liner run
# by hand in the real checkout turned both symlinks into files
# (`sota-shell-scripting` rules/08 §3 — an ad-hoc command destroying what it inspects).
( cd "$WT" && git ls-files -s '*.md' | awk '$1=="100644"{print $4}' \
    | tr '\n' '\0' | xargs -0 perl -pi -e 's/^<!-- count-check:.*-->\n//' )
probe 30c "every count-check marker deleted — the gate must not report ok" \
  "SCOPE EMPTY"

# 31 — new rule text with no line in the intake ledger. The gap it closes was found
# by auditing this repo's own gates: all 30 other checks assert structure or a
# declaration, and none looks at whether a rule is TRUE. `rules/12` 1d was authored
# and adopted in one session, shipped on 30 green checks, and an adversarial read
# then returned eleven defects. This gates the record, not the judgement.
#
# THE MUTATION ALSO REVERTS THE LEDGER, and that is load-bearing. Check 31 asks a
# question about the WHOLE branch diff, so on any branch that legitimately touches
# docs/ADOPTION-LOG.md the probe's new section is correctly excused and this probe
# goes inert. That is not hypothetical: it passed locally at a commit before this
# branch's own ledger entry landed, then CI -- running after it landed -- reported
# NOT CAUGHT. Restoring the ledger to its merge-base content makes the probe's result
# independent of whatever else the surrounding branch happens to change. Third
# mechanism in the same family as probes 24 and 30c: the probe's ASSUMPTION drifted
# while its text stayed correct (rules/12 1d).
( cd "$WT" && perl -0pi -e 's/^## Audit checklist/## 99. A section that never went through intake\n\nPlaceholder guidance.\n\n## Audit checklist/m' \
      skills/sota-rust/rules/06-performance.md \
    && b=$(for r in origin/main main; do git merge-base HEAD "$r" 2>/dev/null && break; done) \
    && [ -n "$b" ] && git show "$b:docs/ADOPTION-LOG.md" > docs/ADOPTION-LOG.md )
wt_commit "probe: a new rule section with no ledger entry"
probe_committed 31 "a new rule section ships with no ADOPTION-LOG entry" \
  "no docs/ADOPTION-LOG.md entry in the same change"

# 31b — THE EXEMPTION HAS TO HOLD, not merely exist. This repo splits rules files
# regularly and a split re-adds every heading it carries; if a moved heading counted
# as new, the check would fire on every split, open red and be disabled. So: put a
# heading that ALREADY EXISTS in rules/ at the merge base into a different rules file,
# touch no ledger, and require the gate to stay green AND to say it exempted it.
# Copying rather than moving is deliberate — a real move renumbers sections and would
# trip check 18 on the references, making this a catch for the wrong reason.
# Baseline FIRST: the surrounding branch may already relocate headings (a rules-file
# split does exactly that), so the expected count is baseline+1, never a literal. This
# is the FIFTH instance of a probe pinned to the surrounding branch rather than to its
# own mutation -- the previous fix replaced "no new sections" with the literal "1
# relocated", which held only until a branch relocated something of its own.
run_gate
# [0-9][0-9]*, not [0-9]\+: BSD sed (macOS) has no \+ in a basic regex, so the count read as 0 there
# and the probe expected "1 relocated" on any branch that relocates headings of its own (found 2026-09-25).
relo_before=$(printf '%s\n' "$GATE_OUT" | sed -n 's/.*, \([0-9][0-9]*\) relocated.*/\1/p' | head -1)
[ -n "$relo_before" ] || relo_before=0

( cd "$WT" && python3 -c "
import pathlib, re
src = pathlib.Path('skills/sota-rust/rules/06-performance.md')
dst = pathlib.Path('skills/sota-rust/rules/02-errors-and-panics.md')
head = re.search(r'(?m)^## (?!Audit checklist).+\$', src.read_text()).group(0)
d = dst.read_text()
dst.write_text(d.replace('## Audit checklist', head + chr(10)*2 + 'Relocated verbatim, not new guidance.' + chr(10)*2 + '## Audit checklist', 1))
" )
wt_commit "probe: a heading that already exists in rules/ appears in another file"
# Assert on the RELOCATED count, not "no new sections" — the latter only appears when the
# WHOLE branch adds no real section, so the probe went FALSE PASS the moment a surrounding
# commit added one while the exemption worked perfectly. Fourth instance this session of a
# probe pinned to the surrounding branch rather than its own mutation (rules/12 1d).
probe_committed_green 31b "a relocated heading is not new guidance — the gate must stay green" \
  "$((relo_before + 1)) relocated"

# 32 — the absence-reporting idiom. TWO probes, because this check must tell its own
# DOCUMENTATION from its input: sota-shell-scripting rules/06 2d demonstrates the broken
# form inside a console transcript, and a gate that fired on that would make the section
# unwritable. 32 asserts it CATCHES a prescriptive bash occurrence; 32b asserts it stays
# SILENT on the demonstrative console one. Without 32b the exemption is a checkbox that
# can never be shown to work (probe 29b's lesson).
# No literal backticks in this file: they are command substitution inside "..." and broke
# the parse once. The fence markers are built with chr(96).
( cd "$WT" && python3 -c "
import pathlib
fence = chr(96)*3 + 'bash'
p = pathlib.Path('skills/sota-golang/rules/07-tooling-ci.md')
t = p.read_text()
i = t.index(chr(10) + fence + chr(10))
j = t.index(chr(10), i + len(fence) + 1) + 1
bad = 'ls go.mod go.sum 2>/dev/null || echo ' + chr(34) + 'no module files' + chr(34)
p.write_text(t[:j] + bad + chr(10) + t[j:])
" )
probe 32 "an absence reported through a stderr-suppressed '|| echo'" \
  "2>/dev/null || echo"

# 32b — the SAME string inside a console transcript must NOT be flagged.
( cd "$WT" && python3 -c "
import pathlib
open_f = chr(96)*3 + 'console'
close_f = chr(96)*3
p = pathlib.Path('skills/sota-golang/rules/07-tooling-ci.md')
t = p.read_text()
demo = (chr(10) + open_f + chr(10) +
        chr(36) + ' ls a b 2>/dev/null || echo ' + chr(34) + 'missing' + chr(34) + chr(10) +
        close_f + chr(10))
i = t.index(chr(10) + '## ')
p.write_text(t[:i] + demo + t[i:])
" )
wt_commit "probe: the broken idiom shown inside a console transcript"
probe_committed_green 32b "the idiom inside a console transcript is documentation, not input" \
  "instruction files"

# 32c-32f — the 2026-09-23 widening, one probe per blind spot it closed, plus the escape.
# The checklist unification moved every probe out of ```bash fences into `- [ ]` bullets, which
# took them all out of 32's reach; a `\` continuation hid five sites for months; and the
# `| head || echo` form was never matched at all. Each probe appends ONE line to a checklist.
add_checklist_line() {  # <python expression building the line>
  ( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('skills/sota-golang/rules/07-tooling-ci.md')
t = p.read_text()
i = t.index(chr(10) + '## Audit checklist' + chr(10))
j = t.index(chr(10), i + 1) + 1
line = $1
p.write_text(t[:j] + chr(10) + line + chr(10) + t[j:])
" )
}
BQ='chr(96)'
add_checklist_line "'- [ ] **probe** ' + $BQ + 'grep -rn x ci/ 2>/dev/null || echo ' + chr(34) + 'absent' + chr(34) + $BQ"
probe 32c "the idiom inside a checklist bullet's inline code span" \
  "grep -rn x ci/ 2>/dev/null"
( cd "$WT" && python3 -c "
import pathlib
fence = chr(96)*3 + 'bash'
p = pathlib.Path('skills/sota-golang/rules/07-tooling-ci.md')
t = p.read_text()
i = t.index(chr(10) + fence + chr(10))
j = t.index(chr(10), i + len(fence) + 1) + 1
bad = 'grep -rn x ci/ 2>/dev/null ' + chr(92) + chr(10) + '  || echo ' + chr(34) + 'absent' + chr(34)
p.write_text(t[:j] + bad + chr(10) + t[j:])
" )
probe 32d "the idiom split across a backslash continuation inside a bash fence" \
  "grep -rn x ci/ 2>/dev/null"
add_checklist_line "'- [ ] **probe** ' + $BQ + 'grep -rni x . | head || echo ' + chr(34) + 'none' + chr(34) + $BQ"
probe 32e "a '| head || echo' fallback that can never fire" \
  "grep -rni x . | head"
add_checklist_line "'- [ ] **doc** (§4) ' + $BQ + 'cmd 2>/dev/null || echo ' + chr(34) + 'missing X' + chr(34) + $BQ + ' is the idiom, named'"
wt_commit "probe: the documented placeholder form of the idiom"
probe_committed_green 32f "the library's own cmd placeholder documents the idiom — stays green" \
  "instruction files"

# 33 — the coverage table has to be complete in BOTH directions, like check 15.
# 33 removes a declared area's row (a tracked area goes undeclared); 33b adds a row for
# an area that does not exist (the way a table rots into decoration once a directory is
# renamed). Mutating the TABLE rather than creating a directory is deliberate: a new
# empty directory is invisible to `git ls-files`, so that mutation would be inert.
( cd "$WT" && python3 -c "
import pathlib, re
p = pathlib.Path('docs/CONVENTIONS-LEDGER.md')
t = p.read_text()
t2 = re.sub(r'^\| .commands/. \|.*$' + chr(10), '', t, count=1, flags=re.M)
assert t2 != t, 'probe stale: no commands/ row to remove'
p.write_text(t2)
" )
probe 33 "a tracked area is absent from the coverage table" \
  "UNDECLARED AREA"

# 33b — the orphan direction.
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('docs/CONVENTIONS-LEDGER.md')
t = p.read_text()
anchor = '| ' + chr(96) + 'hooks/' + chr(96) + ' |'
assert anchor in t, 'probe stale: no hooks/ row to anchor on'
row = '| ' + chr(96) + 'no-such-area/' + chr(96) + ' | nothing | nothing | probe |' + chr(10)
p.write_text(t.replace(anchor, row + anchor, 1))
" )
probe 33b "the coverage table declares an area that does not exist" \
  "ORPHAN ROW"

# 34 — a version this repo claims for itself must exist. TWO probes, because the check's
# whole design is its SCOPE: it must catch a claim-shaped reference and stay silent on a
# placeholder image tag, which is what made "every vX.Y.Z must be a tag" unshippable.
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('skills/sota-golang/rules/07-tooling-ci.md')
t = p.read_text()
head = t.index(chr(10) + '## ')
p.write_text(t[:head] + chr(10) + chr(10) + 'Split out of rules/06 at v1.99.9.' + chr(10) + t[head:])
" )
probe 34 "prose claims a version of this library that was never tagged" \
  "which is not a tag"

# 34b — a placeholder image tag in the SAME namespace must NOT be flagged. Without this
# the scope is a checkbox: a gate that also fires on `app:v1.2.3` would be reverted, and
# the reason it is shippable is exactly that it does not (probe 29b's lesson).
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('skills/sota-golang/rules/07-tooling-ci.md')
t = p.read_text()
head = t.index(chr(10) + '## ')
demo = chr(10) + chr(10) + 'Pull the image ghcr.io/myorg/app:v1.98.7 and require foo v1.98.7.' + chr(10)
p.write_text(t[:head] + demo + t[head:])
" )
wt_commit "probe: a placeholder image tag in the v1.* namespace"
probe_committed_green 34b "a placeholder image tag is not a self-version claim" \
  "every self-claimed version resolves"

# 34c — the CHANGELOG half of "released" (added 2026-11-17, when 34 began accepting dated
# CHANGELOG headings so it works in a clone without tags). Only a dated `## [X.Y.Z] - date`
# heading may count: a version merely MENTIONED in a CHANGELOG body is the shape a loose
# `vX.Y.Z in CHANGELOG` match would accept, and it is exactly a pre-cut guess. Mention
# v1.99.8 in the body of the top CHANGELOG section (not a heading, so invariant 21 is untouched)
# and claim it in a rules file; 34 must still fire. The top section is [Unreleased] on a normal
# branch and the new version on a release commit, which has no [Unreleased] (fixed 2026-11-18,
# when this probe failed every shard of the v1.56.0 release PR).
( cd "$WT" && python3 -c "
import pathlib
c = pathlib.Path('CHANGELOG.md')
t = c.read_text(encoding='utf-8')
import re
m = re.search(r'^## \[[^]]+\][^\n]*\n', t, re.M)
assert m, 'probe stale: no CHANGELOG section heading'
c.write_text(t[:m.end()] + chr(10) + '- Probe fixture: planned for v1.99.8.' + chr(10) + t[m.end():], encoding='utf-8')
p = pathlib.Path('skills/sota-golang/rules/07-tooling-ci.md')
t = p.read_text(encoding='utf-8')
head = t.index(chr(10) + '## ')
p.write_text(t[:head] + chr(10) + chr(10) + 'Split out of rules/06 at v1.99.8.' + chr(10) + t[head:], encoding='utf-8')
" )
probe 34c "a version only mentioned in a CHANGELOG body is not a release" \
  "claims v1.99.8, which is not a tag"

# 35 — the template's concept list must equal UNIVERSAL_FLOOR. Delete one bullet, which is
# the original defect (the template sat 13 concepts behind the floor).
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('docs/SKILL-TEMPLATE.md')
t = p.read_text()
line = '- [ ] **numeric precision & money**'
i = t.index(line)
p.write_text(t[:i] + t[t.index(chr(10), i) + 1:])
" )
probe 35 "the template omits a concept the floor pins" \
  "TEMPLATE MISSING floor concept: numeric precision & money"

# 36 — every 'Any ... code' router row must be in LANGS. Drop one language from LANGS,
# which is what an unregistered new language skill looks like to the floor check.
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('scripts/gen-skill-map.py')
t = p.read_text()
# Remove the entry wherever it sits in the list: pinning it to the LAST position went
# stale the day sota-swift was registered after ruby (2026-10-07).
import re
m = re.search(r'(?ms)^LANGS = \\[.*?\\]', t)
assert m, 'probe stale: no LANGS list in gen-skill-map.py'
blk = re.sub(r'\\s*\"ruby\",?', '', m.group(0), count=1)
t2 = t[:m.start()] + blk + t[m.end():]
assert t2 != t and '\"ruby\"' not in blk, 'probe stale: ruby not found in LANGS'
p.write_text(t2)
" )
probe 36 "a routed language skill is missing from LANGS" \
  "NOT IN LANGS: sota-ruby"

# 37 — a grep probe that filters out the file it names. Append one to a checklist, in
# the exact shape three shipped probes had (--include='*.rb' beside config.ru).
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('skills/sota-shell-scripting/rules/09-listing-and-selection.md')
t = p.read_text()
p.write_text(t.rstrip('\\n') + '\\n- [ ] probe: \\x60grep -rn X --include=\\x27*.rb\\x27 config.ru\\x60\\n')
" )
probe 37 "a grep probe filters out the file it names" \
  "INCLUDE DROPS NAMED FILE: skills/sota-shell-scripting/rules/09-listing-and-selection.md"

# 37b — the escape hatch. '# BAD' exempts ITS OWN line only; a marker on the next line
# must not launder the command above it (a declared escape needs a known-bad too).
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('skills/sota-shell-scripting/rules/09-listing-and-selection.md')
t = p.read_text()
p.write_text(t.rstrip('\\n') + '\\n- [ ] probe: \\x60grep -rn X --include=\\x27*.rb\\x27 config.ru\\x60\\n  (# BAD on the next line)\\n')
" )
probe 37b "a '# BAD' marker on the next line exempts the command above it" \
  "INCLUDE DROPS NAMED FILE: skills/sota-shell-scripting/rules/09-listing-and-selection.md"

# 37c — a brace glob inside --include. grep never brace-expands it, so a quoted
# '*.{py,js}' matches no file at all; the shape two shipped probes had.
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('skills/sota-shell-scripting/rules/09-listing-and-selection.md')
t = p.read_text()
p.write_text(t.rstrip('\\n') + '\\n- [ ] probe: \\x60grep -rn X --include=\\x27*.{py,js}\\x27 .\\x60\\n')
" )
probe 37c "a brace glob inside --include matches no file" \
  "INCLUDE BRACE NEVER EXPANDS: skills/sota-shell-scripting/rules/09-listing-and-selection.md"

# 37d — a probe in a DOUBLE-backtick span (its pattern holds a backtick). A single-backtick
# extractor cuts the span at the inner backtick and never sees the --include beside the file.
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('skills/sota-shell-scripting/rules/09-listing-and-selection.md')
t = p.read_text()
p.write_text(t.rstrip('\\n') + '\\n- [ ] probe: \\x60\\x60grep -rn \\x60X\\x60 --include=\\x27*.rb\\x27 config.ru\\x60\\x60\\n')
" )
probe 37d "a double-backtick probe filters out the file it names" \
  "INCLUDE DROPS NAMED FILE: skills/sota-shell-scripting/rules/09-listing-and-selection.md"

# 38 — a claim about what is current that carries a version. Written in the shape the first
# detector missed: emphasis and a line wrap between the cue and the number.
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('skills/sota-shell-scripting/rules/09-listing-and-selection.md')
t = p.read_text()
p.write_text(t.rstrip('\\n') + '\\n- [ ] note: as of mid-2026 the current\\n      release is **v19** of the tool.\\n')
" )
probe 38 "a version pinned as current" \
  "PIN: skills/sota-shell-scripting/rules/09-listing-and-selection.md"

# 38b — the detector itself regresses. Make it find no provenance at all: the labelled corpus
# must catch it (dated lines become false pins), and the gate must blame the detector, not
# report the tree clean or dirty.
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('scripts/lib/check-version-pins.py')
t = p.read_text()
old = '\\n    return spans\\n'
assert t.count(old) == 1, 'probe stale: provenance_spans return not found'
p.write_text(t.replace(old, '\\n    return []\\n', 1))
" )
probe 38b "the pin detector regresses against its own corpus" \
  "the pin detector failed its own labelled corpus"

# 39 — a branch edits a rules file an ADOPTION-LOG deferral is waiting on, and leaves the
# row alone (#481 and #482 both did). The target is ASKED of the detector, never a literal:
# a literal row goes stale the day that deferral is resolved, and the probe would then
# accuse a healthy gate. The file is one the surrounding branch does not already touch, so
# the probe's result depends on its own mutation only (rules/12 §1d), and the ledger is
# restored to the merge base for the same reason probe 31 restores it.
pick39() {  # <restore|keep> — prints "<rules file><TAB><ledger line>" for a deferral the branch
  # leaves alone. 39 restores the ledger to the merge base; 39b must NOT, or a branch that
  # acknowledges fired triggers of its own would lose those acknowledgements and go red.
  ( cd "$WT" && b=$(for r in origin/main main; do git merge-base HEAD "$r" 2>/dev/null && break; done) \
      && [ -n "$b" ] \
      && { [ "$1" = keep ] || git show "$b:docs/ADOPTION-LOG.md" > docs/ADOPTION-LOG.md; } \
      && python3 scripts/lib/check-deferral-triggers.py --list docs/ADOPTION-LOG.md \
         | while IFS="$(printf '\t')" read -r f n; do
             git diff --quiet "$b" HEAD -- "$f" && { printf '%s\t%s\n' "$f" "$n"; break; }
           done )
}
t39=$(pick39 restore)
f39=${t39%%"$(printf '\t')"*}; n39=${t39##*"$(printf '\t')"}
if [ -z "$f39" ] || [ ! -f "$WT/$f39" ]; then
  echo "FATAL: probe 39 found no deferral-guarded file — the detector's --list is empty."; exit 1
fi
( cd "$WT" && perl -pi -e 's/$/ (probe 39)/ if $. == 1' "$f39" )
wt_commit "probe: edit a file a deferral waits on, leave the row untouched"
probe_committed 39 "a branch fires a deferral's edit trigger and ignores the row" \
  "the deferral at docs/ADOPTION-LOG.md:$n39 waits on it"

# 39b — THE ESCAPE HAS TO HOLD. Same edit, and this time the row is annotated. The gate must
# stay green AND report the acknowledgement — "ok" alone is also what a skipped check prints
# (probe 29b's lesson). Baseline first: the branch may fire and acknowledge rows of its own.
run_gate
ack_before=$(printf '%s\n' "$GATE_OUT" | sed -n 's/.*, \([0-9][0-9]*\) acknowledged in the ledger.*/\1/p' | head -1)
[ -n "$ack_before" ] || ack_before=0
t39=$(pick39 keep)
f39=${t39%%"$(printf '\t')"*}; n39=${t39##*"$(printf '\t')"}
if [ -z "$f39" ] || [ ! -f "$WT/$f39" ]; then
  echo "FATAL: probe 39b found no deferral-guarded file."; exit 1
fi
( cd "$WT" && perl -pi -e 's/$/ (probe 39b)/ if $. == 1' "$f39" \
    && N="$n39" perl -pi -e 's/$/ *Probe 39b: trigger fired, still due.*/ if $. == $ENV{N}' docs/ADOPTION-LOG.md \
    && grep -q 'Probe 39b: trigger fired' docs/ADOPTION-LOG.md ) \
  || { echo "FATAL: probe 39b could not annotate docs/ADOPTION-LOG.md:$n39."; exit 1; }
wt_commit "probe: edit a file a deferral waits on, and annotate the row"
probe_committed_green 39b "an annotated row acknowledges the fired trigger — the gate must stay green" \
  "$((ack_before + 1)) acknowledged in the ledger"

# 39c — the trigger detector regresses: it stops recognising any edit trigger, so every
# deferral reads as out of scope and the tree reads clean. Its labelled corpus must catch it.
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('scripts/lib/check-deferral-triggers.py')
t = p.read_text()
old = '    if not EDIT.search(trig):\\n        return None\\n'
assert t.count(old) == 1, 'probe stale: the EDIT test in resolve() not found'
p.write_text(t.replace(old, '    return None\\n', 1))
" )
probe 39c "the trigger detector regresses against its own corpus" \
  "the trigger detector failed its own labelled corpus"

# 39d — the path half of the resolver (2026-10-25): a deferral whose trigger names a tracked
# file by path (a script, the router), not a skill's rules file. Before that half existed,
# five deferrals were UNRESOLVED and an edit to their file passed silently. Same shape as 39:
# the target is ASKED of the detector, restricted to paths outside skills/*/rules/, so this
# probe exercises the literal-path route and not the skill route 39 already covers.
# Every path-guarded row is listed, each marked whether this branch already edits its file. A branch
# that edits ALL of them (2026-11-17: the router, code-rules-hook.py and check-invariants.sh in one
# intake) leaves no file the probe can fire fresh: its premise does not hold, so it skips with the
# reason, as 11 does on a sweep. A resolver that lists NO path-guarded row is the regression this
# probe exists for and stays FATAL. Invariant 39 is still probed by 39, 39b and 39c, so it is not
# added to SKIPPED_IDS (that would count it twice in the declaration check).
l39=$( cd "$WT" && b=$(for r in origin/main main; do git merge-base HEAD "$r" 2>/dev/null && break; done) \
      && [ -n "$b" ] && git show "$b:docs/ADOPTION-LOG.md" > docs/ADOPTION-LOG.md \
      && python3 scripts/lib/check-deferral-triggers.py --list docs/ADOPTION-LOG.md \
         | while IFS="$(printf '\t')" read -r f n; do
             case "$f" in skills/*/rules/*) continue ;; esac
             if git diff --quiet "$b" HEAD -- "$f"; then printf 'free\t%s\t%s\n' "$f" "$n"
             else printf 'taken\t%s\t%s\n' "$f" "$n"; fi
           done )
t39=$(printf '%s\n' "$l39" | awk -F '\t' '$1 == "free" { print $2 "\t" $3; exit }')
if [ -z "$l39" ]; then
  echo "FATAL: probe 39d found no path-guarded file — no deferral trigger names a tracked path."; exit 1
elif [ -z "$t39" ]; then
  echo "  [39d] SKIPPED -- this branch already edits every file a path-named deferral waits on"
  echo "        ($(printf '%s\n' "$l39" | cut -f2 | sort -u | tr '\n' ' ')), so no file is left to fire fresh."
  echo "        39, 39b and 39c still probe invariant 39."
else
f39=${t39%%"$(printf '\t')"*}; n39=${t39##*"$(printf '\t')"}
if [ ! -f "$WT/$f39" ]; then
  echo "FATAL: probe 39d's path-guarded file $f39 is not in the tree."; exit 1
fi
( cd "$WT" && perl -pi -e 's/$/ (probe 39d)/ if $. == 1' "$f39" )
wt_commit "probe: edit a file a path-triggered deferral waits on, leave the row untouched"
probe_committed 39d "a branch fires a path-named deferral trigger and ignores the row" \
  "the deferral at docs/ADOPTION-LOG.md:$n39 waits on it"
fi

# 40 — a command cites a skill's rules file and never says to load it. Remove /sota-resume's
# step-0 instruction: its six rules/06 citations are then pointers that load nothing.
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('commands/sota-resume.md')
t = p.read_text()
old = 'Invoke the \`sota-shell-scripting\` skill and read its'
assert t.count(old) == 1, 'probe stale: sota-resume step 0 not found'
p.write_text(t.replace(old, 'Keep in mind what the shell guidance says in', 1))
" )
probe 40 "a command cites a skill's rules file and never says to load it" \
  "commands/sota-resume.md cites \`sota-shell-scripting\` rules/NN but never says"

# 40b — the escape is per (command, skill), not per command: a NEW citation in a file that has
# a pinned escape must still fail.
# shellcheck disable=SC2016  # the backticks are literal Markdown, not a command substitution
( cd "$WT" && printf '\nSee also (`sota-devsecops` rules/09 §2a).\n' >> commands/sota-report.md )
probe 40b "a pinned escape does not waive another skill's citation" \
  "commands/sota-report.md cites \`sota-devsecops\` rules/NN but never says"

# 40c — the other side of the route-and-walk escape: /sota-audit passes BECAUSE of its routing
# step. Remove the router-routing-table sentence and its citations must fail.
( cd "$WT" && python3 -c "
import pathlib, re
p = pathlib.Path('commands/sota-audit.md')
t = p.read_text()
n = len(re.findall(r'router.{0,3}s\s+routing\s+table', t))
assert n >= 1, 'probe stale: no routing-table sentence in sota-audit'
p.write_text(re.sub(r'router(.{0,3})s(\s+)routing(\s+)table', r'router\1s\2skill\3list', t))
" )
probe 40c "a command whose routing step is removed must load what it cites" \
  "commands/sota-audit.md cites"

# 40d — a pinned escape the command no longer needs fails, so EXEMPT cannot become a waiver.
( cd "$WT" && python3 -c "
import pathlib
p = pathlib.Path('commands/sota-report.md')
t = p.read_text()
old = '(\`sota-secrets-management\` rules/04, verified on gitleaks 8.30.1)'
assert t.count(old) == 1, 'probe stale: the secrets-management citation not found'
p.write_text(t.replace(old, '(verified on gitleaks 8.30.1)', 1))
" )
probe 40d "a pinned escape the command no longer needs" \
  "stale escape: commands/sota-report.md"

# 41 — §BUILD drifting away from the eval's hand-compressed mirror. Like 20, the edit is
# inside a step's prose, not a heading, so invariant 18 stays quiet and only the hash sees it.
# Python with an assert rather than `perl -pi`, so a stale anchor aborts instead of probing
# an unmutated tree.
( cd "$WT" && python3 -I -c "
import pathlib
p = pathlib.Path('skills/sota/SKILL.md')
t = p.read_text(encoding='utf-8')
old = '1. Identify the domains the feature touches'
assert t.count(old) == 1, 'probe stale: the BUILD step-1 anchor not found'
p.write_text(t.replace(old, '1. Name the domains the feature touches', 1), encoding='utf-8')
" )
probe 41 "router §BUILD changed without the eval mirror's pin being re-read" "BUILD DRIFT"

# 42 — reachability graph (scripts/reachability-graph.py). One probe per property, each a
# python edit that asserts its anchor first, so a stale literal fails as a PROBE.
# 42: delete devsecops/rules/08's pointers beyond its index row -> C1 (index-only). Its other
# citers are rules/04 and kubernetes rules/07's digest-pinning hand-off. Removing only the first
# pointer left a path, C1 stayed silent and the harness reported a FALSE PASS (2026-10-26); and
# rules/04 gained two more pointers on 2026-10-30 (ROADMAP 89, §4.5 and its checklist), which
# made the old one-pointer mutation inert. So every rules/08 reference in rules/04 is removed,
# with its section number, and the absence of any 'rules/08' text there is asserted.
( cd "$WT" && python3 -I -c "
import pathlib, re
p = pathlib.Path('skills/sota-devsecops/rules/04-build-containers.md')
t = p.read_text(encoding='utf-8')
n = len(re.findall(r'\[rules/08\]\(08-registry-security\.md\)', t))
assert n >= 1, 'probe stale: no rules/04 -> rules/08 pointer found'
t = re.sub(r'(:? ?)\[rules/08\]\(08-registry-security\.md\)( §[0-9.]+)?', '', t)
assert 'rules/08' not in t and '08-registry-security' not in t, 'probe stale: a rules/08 reference survived in rules/04'
p.write_text(t, encoding='utf-8')
k = pathlib.Path('skills/sota-kubernetes/rules/07-supply-chain-audit.md')
u = k.read_text(encoding='utf-8')
v = re.sub(r' \(\[\`sota-devsecops\` rules/08\]\([^)]*\)[^)]*\)', '', u)
assert v != u and 'sota-devsecops/rules/08' not in v, 'probe stale: the kubernetes 07 -> devsecops 08 pointer not found'
k.write_text(v, encoding='utf-8')
" )
probe 42 "a rules file left with no path but its own index row" "C1 skills/sota-devsecops/rules/08"
# 42b: drop one skill's coverage line -> C2 (its AUDIT names none of its files).
( cd "$WT" && python3 -I -c "
import pathlib, re
p = pathlib.Path('skills/sota-golang/SKILL.md')
t = p.read_text(encoding='utf-8')
i = t.find('**Coverage:** every \`rules/\` file')
assert i >= 0, 'probe stale: the coverage line not found in sota-golang'
j = t.index('\n', i)
p.write_text(t[:i] + t[j + 1:], encoding='utf-8')
" )
probe 42b "an AUDIT section that neither names every rules file nor carries the coverage line" "C2 skills/sota-golang/SKILL.md"
# 42c: a BUILD step that loads a rules number the skill does not have -> C3.
( cd "$WT" && python3 -I -c "
import pathlib
p = pathlib.Path('skills/sota-rust/SKILL.md')
t = p.read_text(encoding='utf-8')
old = 'Spawning an external program? Load 08.'
assert t.count(old) == 1, 'probe stale: the rust BUILD step-1 anchor not found'
p.write_text(t.replace(old, 'Spawning an external program? Load 18.', 1), encoding='utf-8')
" )
probe 42c "a BUILD step that loads a rules file the skill does not have" "C3 skills/sota-rust/SKILL.md"
# 42d / 42e — C4, declared routing (scripts/skill-manifests/). 42d deletes rust rules/05's link to
# rules/09: the original 2026-10-24 incident, a security-critical parser task that never reaches the
# proof rules. 42e strips every "kani"/"proving" from rust's SKILL.md, so the prose no longer routes 09.
( cd "$WT" && python3 -I -c "
import pathlib, re
p = pathlib.Path('skills/sota-rust/rules/05-security-supply-chain.md')
t = p.read_text(encoding='utf-8')
u = re.sub(r'\[rules/09\]\(09-formal-verification\.md\)', 'rules nine', t)
assert u != t, 'probe stale: rust rules/05 no longer links rules/09'
p.write_text(u, encoding='utf-8')
" )
probe 42d "a declared routing hop whose link was deleted (rust 05 -> 09)" "C4 sota-rust.json: declared hop rules/05 -> rules/09"
( cd "$WT" && python3 -I -c "
import pathlib, re
p = pathlib.Path('skills/sota-rust/SKILL.md')
t = p.read_text(encoding='utf-8')
u = re.sub(r'(?i)kani|proving', 'X', t)
assert u != t, 'probe stale: no kani/proving in rust SKILL.md'
p.write_text(u, encoding='utf-8')
" )
probe 42e "prose that no longer routes a file its manifest declares (rust 09)" "C4 sota-rust.json: rules/09 is declared for 'proof'"
# 42f — a keyword that is part of the file's own PATH (2026-10-25). `routing_prose()` used to include the
# row's link, so `unsafe-discipline` (only in `03-unsafe-discipline.md`) satisfied rust 03 and could never
# fail; the prose is now stripped of link targets and paths. The keyword must occur only inside a path.
( cd "$WT" && python3 -I -c "
import json, pathlib, re
s = pathlib.Path('skills/sota-rust/SKILL.md').read_text(encoding='utf-8')
bare = re.sub(r'[\w./-]*unsafe-discipline[\w./-]*', '', s)
assert 'unsafe-discipline' in s and 'unsafe-discipline' not in bare, 'probe stale: the keyword is no longer path-only'
p = pathlib.Path('scripts/skill-manifests/sota-rust.json'); m = json.loads(p.read_text(encoding='utf-8'))
m['tags']['unsafe'] = ['unsafe-discipline']; m['tags']['ffi'] = ['unsafe-discipline']
p.write_text(json.dumps(m, indent=1) + '\n', encoding='utf-8')
" )
probe 42f "a declared keyword that matches only the file's own path (rust 03)" "C4 sota-rust.json: rules/03 is declared for 'unsafe'"
# 42h: an index row edited in SKILL.md behind its manifest's back -> C5 (2026-10-26). The manifest is
# where a row is written (`--write-index` renders it); a hand edit would let declared tags and prose drift.
( cd "$WT" && python3 -I -c "
import pathlib, re
p = pathlib.Path('skills/sota-rust/SKILL.md'); t = p.read_text(encoding='utf-8')
m = re.search(r'^\|\s*\[\`?rules/01[^\n]*$', t, re.M)
assert m, 'probe stale: no rules/01 index row in sota-rust'
p.write_text(t[:m.end()] + ' (hand edit)' + t[m.end():], encoding='utf-8')
" )
probe 42h "an index row edited in SKILL.md but not in its manifest" "C5 sota-rust.json: rules/01 index row"
# 42i/42j: a cross-cutting skill and a language skill stop pointing at each other -> C6 (2026-10-26).
# Both directions, each its own probe: the owner's per-language table loses a row (42i), and a
# language file loses its link back to the owner (42j).
( cd "$WT" && python3 -I -c "
import pathlib
p = pathlib.Path('skills/sota-testing/SKILL.md'); t = p.read_text(encoding='utf-8')
row = '| Rust | [\`sota-rust\` rules/07](../sota-rust/rules/07-tooling-ci.md) |\n'
assert t.count(row) == 1, 'probe stale: no Rust row in the sota-testing per-language table'
p.write_text(t.replace(row, ''), encoding='utf-8')
" )
probe 42i "a cross-cutting skill's per-language table loses a language" "C6 sota-testing.json: skills/sota-testing/SKILL.md does not link skills/sota-rust/rules/07"
( cd "$WT" && python3 -I -c "
import pathlib, re
p = pathlib.Path('skills/sota-swift/rules/03-concurrency.md'); t = p.read_text(encoding='utf-8')
u = re.sub(r'\[([^]]*)\]\(\.\./\.\./sota-async-concurrency/[^)]*\)', r'\1', t)  # by link TARGET: a new link text (2026-10-31) left the old text-matching form stale
assert u != t and '../../sota-async-concurrency/' not in u, 'probe stale: swift 03 has no link to sota-async-concurrency'
p.write_text(u, encoding='utf-8')
" )
probe 42j "a language file stops linking back to its cross-cutting skill" "C6 sota-async-concurrency.json: skills/sota-swift/rules/03-concurrency.md does not link back"
# 42g: C4 reads a BUILD list ITEM, not a physical line (2026-10-26). kubernetes BUILD step 6 wraps:
# "CVE-response runbook," sits on the line above its rules/01 link. A tag whose only keyword is that
# phrase is backed by the prose; the old per-line reading rejected it. Must stay GREEN, and say it ran.
( cd "$WT" && python3 -I -c "
import json, pathlib
sm = pathlib.Path('skills/sota-kubernetes/SKILL.md').read_text(encoding='utf-8')
line = next(l for l in sm.splitlines() if 'CVE-response runbook' in l)
assert 'rules/01' not in line, 'probe stale: the keyword now shares the link line'
p = pathlib.Path('scripts/skill-manifests/sota-kubernetes.json'); m = json.loads(p.read_text(encoding='utf-8'))
m['tags']['wrapped-step'] = ['CVE-response runbook']; m['files']['01']['build'].append('wrapped-step')
p.write_text(json.dumps(m, indent=1) + '\n', encoding='utf-8')
" ) || { echo "FATAL: probe 42g could not declare the wrapped-step tag."; exit 1; }
wt_commit "probe 42g: a tag backed only by the first line of a wrapped BUILD step"
probe_committed_green 42g "a keyword on a wrapped BUILD step's first line routes its file — the gate must stay green" \
  "declared manifests"

# 43 — section <-> probe ratchet (reachability-graph.py --sync). 43: a new numbered section no
# checklist item cites -> S1. 43b: a new checklist item citing nothing -> S2. 43c: an item that
# cites a baselined section, so the entry is stale and the baseline must shrink -> S4.
( cd "$WT" && python3 -I -c "
import pathlib
p = pathlib.Path('skills/sota-golang/rules/03-concurrency.md')
t = p.read_text(encoding='utf-8')
i = t.find('\n## Audit checklist')
assert i > 0, 'probe stale: no Audit checklist in golang rules/03'
p.write_text(t[:i] + '\n\n## 99. A brand-new rule\n\nDo the thing.\n' + t[i:], encoding='utf-8')
" )
probe 43 "a new numbered section that no checklist item cites" "S1 skills/sota-golang/rules/03-concurrency.md"
( cd "$WT" && python3 -I -c "
import pathlib
p = pathlib.Path('skills/sota-golang/rules/03-concurrency.md')
t = p.read_text(encoding='utf-8')
assert '\n## Audit checklist' in t, 'probe stale: no Audit checklist in golang rules/03'
p.write_text(t.rstrip('\n') + '\n- [ ] An item that cites no section — LOW\n', encoding='utf-8')
" )
probe 43b "a new checklist item that cites no section" "S2 skills/sota-golang/rules/03-concurrency.md"
( cd "$WT" && python3 -I -c "
import json, pathlib, re
# Self-contained since 2026-10-25: the paydown left no uncited section to cite, so the probe no longer
# FINDS a baselined one -- it adds a baseline entry for a section that IS cited, which is stale by
# construction, and S4 must report it. Picks the first numbered section of golang rules/03.
f = 'skills/sota-golang/rules/03-concurrency.md'
m = re.search(r'^## (?:§\\s?)?(\\d+[a-z]?(?:\\.\\d+[a-z]?)*)\\.?\\s+(.*)$', pathlib.Path(f).read_text(encoding='utf-8'), re.M)
assert m, 'probe stale: no numbered section in golang rules/03'
p = pathlib.Path('scripts/section-sync-baseline.json'); b = json.loads(p.read_text(encoding='utf-8'))
e = '%s :: %s' % (f, m.group(0)[3:].strip())
assert e not in b['uncited_sections'], 'probe stale: the section is genuinely uncited, so the entry would not be stale'
b['uncited_sections'].append(e)
p.write_text(json.dumps(b, indent=1, ensure_ascii=False) + '\\n', encoding='utf-8')
" )
probe 43c "a baselined section now cited, with the baseline not tightened" "S4 stale baseline entry, now fixed: skills/sota-golang/rules/03-concurrency.md"
# 43d: the baseline grows against the merge base -> S5. Needs a baseline AT the merge base, which
# the branch that introduces the file does not have; skip loudly there, as 11 does on a sweep.
if git show "$(git merge-base HEAD origin/main 2>/dev/null)":scripts/section-sync-baseline.json >/dev/null 2>&1; then
  ( cd "$WT" && python3 -I -c "
import json, pathlib
p = pathlib.Path('scripts/section-sync-baseline.json')
b = json.loads(p.read_text(encoding='utf-8'))
b['uncited_sections'].append('skills/sota-golang/rules/03-concurrency.md :: 98. A rule smuggled into the baseline')
p.write_text(json.dumps(b, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
" )
  wt_commit "probe 43d: grow the baseline"   # --no-verify: the pre-commit hook would reject it
  probe_committed 43d "the baseline grew against the merge base" "S5 the baseline GREW against the merge base"
else
  echo "  [43d] SKIPPED -- no section-sync baseline at the merge base (this branch introduces it), so"
  echo "        there is nothing for growth to be measured against. The probe runs on every later branch."
fi

# 43e/43f — the CONVERSION exemption of S5 (2026-10-25), probed on both sides. A file the merge base
# lists as unnumbered may move its debt to section level through --sync-convert (43e must stay GREEN),
# and the exemption must not let a bogus entry ride in under such a file's name (43f: S4 calls it stale).
# Targets are ASKED of the merge-base baseline, never literals: the unnumbered list shrinks as item 76
# numbers files, and a literal would go stale the day its file is numbered.
pick43() {  # prints one file unnumbered at the merge base and still unnumbered now
  ( cd "$WT" && b=$(git merge-base HEAD origin/main 2>/dev/null) && [ -n "$b" ] \
      && git show "$b:scripts/section-sync-baseline.json" 2>/dev/null \
      | python3 -I -c "
import json, sys, pathlib
m = json.load(sys.stdin)['unnumbered_files']
now = json.loads(pathlib.Path('scripts/section-sync-baseline.json').read_text(encoding='utf-8'))['unnumbered_files']
print(next((f for f in m if f in now), ''))" )
}
f43=$(pick43)
if [ -n "$f43" ] && [ -f "$WT/$f43" ]; then
  ( cd "$WT" && F="$f43" python3 -I -c "
import os, pathlib, re
p = pathlib.Path(os.environ['F']); t = p.read_text(encoding='utf-8')
m = re.search(r'^## (?!Audit checklist)(.+)$', t, re.M)
assert m, 'probe stale: no non-checklist heading in ' + str(p)
p.write_text(t[:m.start()] + '## 1. ' + m.group(1) + t[m.end():], encoding='utf-8')
" && python3 -I scripts/reachability-graph.py --sync-convert >/dev/null \
      && printf '\n<!-- probe 43e: numbering a file is new sections, which check 31 asks the ledger to record -->\n' \
         >> docs/ADOPTION-LOG.md ) \
    || { echo "FATAL: probe 43e could not number and convert $f43."; exit 1; }
  wt_commit "probe 43e: number a merge-base-unnumbered file and convert its debt"
  probe_committed_green 43e "a sanctioned conversion of an unnumbered file — the gate must stay green" \
    "numbered sections uncited"
  ( cd "$WT" && F="$f43" python3 -I -c "
import json, os, pathlib
p = pathlib.Path('scripts/section-sync-baseline.json'); b = json.loads(p.read_text(encoding='utf-8'))
b['uncited_sections'].append(os.environ['F'] + ' :: 97. A section that does not exist')
p.write_text(json.dumps(b, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
" )
  wt_commit "probe 43f: smuggle a bogus entry under an unnumbered file's name"
  probe_committed 43f "a bogus baseline entry riding the conversion exemption" \
    "S4 stale baseline entry, now fixed: $f43 :: 97. A section that does not exist"
else
  echo "  [43e] SKIPPED -- no file is unnumbered both at the merge base and now (item 76 numbered them"
  echo "        all, or there is no baseline at the merge base), so the conversion exemption is unused."
  echo "  [43f] SKIPPED -- same reason as 43e."
fi
# 43g/43h — the section PARSER, probed on both sides of its two 2026-10-26 fixes (ROADMAP 79, P1/P2).
# 43g: a `## N.` inside a fenced code block is a sample of another document (threat-modeling 05 carries
# a whole template), not a section of this one -- it must NOT be demanded a cite, so the gate stays
# GREEN. Committed with a ledger line because check 31 reads added headings from the diff, fences and all.
( cd "$WT" && python3 -I -c "
import pathlib
p = pathlib.Path('skills/sota-golang/rules/03-concurrency.md')
t = p.read_text(encoding='utf-8')
i = t.find('\n## Audit checklist')
assert i > 0, 'probe stale: no Audit checklist in golang rules/03'
p.write_text(t[:i] + '\n\n\`\`\`markdown\n## 97. A heading inside a template\n\`\`\`\n' + t[i:], encoding='utf-8')
" && printf '\n<!-- probe 43g: a fenced heading is a diff-added heading to check 31 -->\n' >> docs/ADOPTION-LOG.md ) \
  || { echo "FATAL: probe 43g could not add a fenced heading."; exit 1; }
wt_commit "probe 43g: a numbered heading inside a fenced code block"
probe_committed_green 43g "a numbered heading inside a fenced block is not a section — the gate must stay green" \
  "numbered sections uncited"
# 43h: a cite of ANOTHER file in shorthand -- `04` §99 -- is not a cite of this file's §99. Before the
# fix it credited the local section, so a new section passed with no item auditing it (false credit).
( cd "$WT" && python3 -I -c "
import pathlib
p = pathlib.Path('skills/sota-golang/rules/03-concurrency.md')
t = p.read_text(encoding='utf-8')
i = t.find('\n## Audit checklist')
assert i > 0, 'probe stale: no Audit checklist in golang rules/03'
t = t[:i] + '\n\n## 99. A brand-new rule\n\nDo the thing.\n' + t[i:]
p.write_text(t.rstrip('\n') + '\n- [ ] Checks another file, in shorthand (\`04\` §99).\n', encoding='utf-8')
" )
probe 43h "a section credited only by another file's shorthand cite" "S1 skills/sota-golang/rules/03-concurrency.md :: 99. A brand-new rule"
# 43i: an RFC's section is not this file's section either -- `RFC 9110 §99` credits nothing local.
( cd "$WT" && python3 -I -c "
import pathlib
p = pathlib.Path('skills/sota-golang/rules/03-concurrency.md')
t = p.read_text(encoding='utf-8')
i = t.find('\n## Audit checklist')
assert i > 0, 'probe stale: no Audit checklist in golang rules/03'
t = t[:i] + '\n\n## 99. A brand-new rule\n\nDo the thing.\n' + t[i:]
p.write_text(t.rstrip('\n') + '\n- [ ] Checks an RFC, not this file (RFC 9110 §99).\n', encoding='utf-8')
" )
probe 43i "a section credited only by an RFC's section number" "S1 skills/sota-golang/rules/03-concurrency.md :: 99. A brand-new rule"
# 18c: the other side of check 18's RFC exemption (2026-10-26). `RFC 9110 §97` names the RFC's
# section; resolving it against the citing file failed correct prose, or -- worse -- passed it by
# coincidence where the file had a §97. It must stay GREEN, and say it ran.
( cd "$WT" && python3 -I -c "
import pathlib
p = pathlib.Path('skills/sota-golang/rules/03-concurrency.md')
t = p.read_text(encoding='utf-8')
i = t.find('\n## Audit checklist')
assert i > 0, 'probe stale: no Audit checklist in golang rules/03'
p.write_text(t[:i] + '\nAn external reference: see RFC 9110 §97 for the status codes.\n' + t[i:], encoding='utf-8')
" )
wt_commit "probe 18c: an RFC section cited in prose"
probe_committed_green 18c "an RFC's own section number is not a local reference — the gate must stay green" \
  "section references resolved"
# 44 — a checklist probe must ship proven (invariant 44, 2026-10-26). 44: a new runnable grep probe
# with no fixtures and no baseline entry -> F1. 44b: a fixture directory whose probe no longer exists
# (the probe was edited, so its hash moved) -> F4.
( cd "$WT" && python3 -I -c "
import pathlib
p = pathlib.Path('skills/sota-golang/rules/03-concurrency.md')
t = p.read_text(encoding='utf-8')
assert '\n## Audit checklist' in t, 'probe stale: no Audit checklist in golang rules/03'
p.write_text(t.rstrip('\n') + '\n- [ ] A new unproven probe (§1): \`grep -rn \'probe-44-needle\' --include=\'*.go\' .\`\n', encoding='utf-8')
" )
probe 44 "a new checklist probe with no fixtures" "F1 03-concurrency#"
( cd "$WT" && mkdir -p scripts/probe-fixtures/sota-golang/03-concurrency/0000000000/bad scripts/probe-fixtures/sota-golang/03-concurrency/0000000000/good \
    && printf 'x\n' > scripts/probe-fixtures/sota-golang/03-concurrency/0000000000/bad/a.go \
    && printf 'y\n' > scripts/probe-fixtures/sota-golang/03-concurrency/0000000000/good/a.go \
    && git add -A ) || { echo "FATAL: probe 44b could not plant an orphaned fixture."; exit 1; }
probe 44b "a fixture for a probe that no longer exists (an edited probe)" "F4 03-concurrency#0000000000"
# 45 — the hand-written docs index misses a document (invariant 45, 2026-12-23). 45: a new file that
# is only MENTIONED in the index, not linked, so a check that searches for the bare name passes it.
# 45b: a new folder, which the per-file arm never looks at.
( cd "$WT" && printf '# Probe\n' > docs/PROBE-UNLISTED.md && printf '\nSee PROBE-UNLISTED.md.\n' >> docs/README.md \
    && git add -A ) || { echo "FATAL: probe 45 could not plant an unlisted document."; exit 1; }
probe 45 "a document in docs/ with no link in docs/README.md" "NOT IN THE DOCS INDEX: docs/PROBE-UNLISTED.md"
( cd "$WT" && mkdir -p docs/probe-folder && printf '# Probe\n' > docs/probe-folder/a.md \
    && git add -A ) || { echo "FATAL: probe 45b could not plant an unlisted folder."; exit 1; }
probe 45b "a folder in docs/ that docs/README.md does not name" "NOT IN THE DOCS INDEX: the folder docs/probe-folder/"

# =============================================================================
# Part B — negative controls for scripts/verify-setup.sh
# =============================================================================
# Same bar, different subject. verify-setup.sh reports whether a MACHINE + REPO
# are really set up, so its known-bad is a fixture, not a file edit: a fake
# CLAUDE_CONFIG_DIR (the script reads that env var, so HOME is never touched), a
# throwaway git repo, and a stub `gh` on PATH so check 10's run history is ours
# to decide.
#
# The inversion matters. Part A mutates a GOOD tree and expects a failure. Here
# the fixture starts good — every check passing — and each probe REMOVES one
# thing, then requires that specific check to report FAIL. A probe that fails
# some *other* check is a FALSE PASS, exactly as in part A: removing a gate
# config cascades into checks 8 and 9, so "something went red" proves nothing.

echo
echo "Negative controls for scripts/verify-setup.sh"
VS=$(mktemp -d)
cleanup_vs() { rm -rf "${VS:?}"; }
trap 'cleanup; cleanup_vs' EXIT   # part A's worktree AND this fixture

build_fixture() {  # a machine+repo where every check passes
  rm -rf "${VS:?}/home" "${VS:?}/repo" "${VS:?}/bin" "${VS:?}/uhome"
  mkdir -p "$VS/home/skills" "$VS/home/profiles" "$VS/bin" "$VS/repo/.github/workflows"
  # …and the SOURCE side, which is what makes the installed count a denominator
  # rather than a lone number (verify-setup check 1). verify-setup resolves the
  # library from ITS OWN path, not the cwd, so the fixture has to carry a copy of
  # the script for that resolution to land inside the fixture. Copy, then assert
  # the copy is identical — a stale fixture copy would test yesterday's script.
  mkdir -p "$VS/repo/skills/sota" "$VS/repo/skills/sota-testing" "$VS/repo/skills/sota-golang"
  # Real SKILL.md files, so check 1b measures something and PASSES in the known-good
  # fixture — a budget probe needs a PASS to break (an INFO "nothing to measure" baseline
  # would let a blind 1b pass every probe). ~100 chars of listing across the three.
  for _s in sota sota-testing sota-golang; do
    printf -- '---\nname: %s\ndescription: fixture skill %s\n---\n' "$_s" "$_s" > "$VS/repo/skills/$_s/SKILL.md"
  done
  # library reach: the router plus a couple of domain skills, LINKED as install.sh
  # links them — a real directory here is a snapshot, which check 1e reports.
  for _s in sota sota-testing sota-golang; do
    ln -sfn "$VS/repo/skills/$_s" "$VS/home/skills/$_s"
  done
  # $HOME for the run, so the machine's own ~/.copilot / ~/.codex / ~/.agents never
  # reach a probe (checks 1f and 2b read $HOME). One other agent, fully configured,
  # so the positive control exercises the PASS branch of both before a probe breaks it.
  mkdir -p "$VS/uhome/.codex" "$VS/uhome/.agents/skills"
  printf 'consult the sota router skill\n' > "$VS/uhome/.codex/AGENTS.md"
  for _s in sota sota-testing sota-golang; do
    ln -sfn "$VS/repo/skills/$_s" "$VS/uhome/.agents/skills/$_s"
  done
  # Antigravity CLI, fully configured: it does not read ~/.claude/skills, and older versions
  # do not read ~/.agents/skills, so 1f must find the router under its OWN path to pass.
  mkdir -p "$VS/uhome/.gemini/antigravity-cli/skills"
  ln -sfn "$VS/repo/skills/sota" "$VS/uhome/.gemini/antigravity-cli/skills/sota"
  printf 'consult the sota router skill\n' > "$VS/uhome/.gemini/GEMINI.md"
  mkdir -p "$VS/repo/scripts"
  # The optional MCP server, registered for every agent present (Codex, Gemini CLI,
  # Antigravity), so check 1h reads PASS and a probe has something to break. Without
  # this the fixture already reads INFO and an INFO probe would be caught by nothing.
  : > "$VS/repo/scripts/sota-mcp-server.py"
  printf '[mcp_servers.sota-skills]\ncommand = "python3"\nargs = ["%s"]\n' \
    "$VS/repo/scripts/sota-mcp-server.py" > "$VS/uhome/.codex/config.toml"
  # Gemini's copy lives under a folder whose name holds spaces, as a checkout in a synced cloud
  # folder does: 1h once cut such a path at the first space and read it as gone (2026-12-09).
  mkdir -p "$VS/cloud drive - org/scripts"; : > "$VS/cloud drive - org/scripts/sota-mcp-server.py"
  printf '{"mcpServers":{"sota-skills":{"command":"python3","args":["%s"]}}}\n' \
    "$VS/cloud drive - org/scripts/sota-mcp-server.py" > "$VS/uhome/.gemini/settings.json"
  mkdir -p "$VS/uhome/.gemini/config"
  cp "$VS/uhome/.gemini/settings.json" "$VS/uhome/.gemini/config/mcp_config.json"
  cp "$REPO/scripts/verify-setup.sh" "$VS/repo/scripts/verify-setup.sh"
  # check 1b/1g measure through the shared lister, resolved beside verify-setup.sh
  cp "$REPO/scripts/skill-listing-sources.sh" "$VS/repo/scripts/skill-listing-sources.sh"
  cmp -s "$REPO/scripts/skill-listing-sources.sh" "$VS/repo/scripts/skill-listing-sources.sh" \
    || { echo "fixture copy of skill-listing-sources.sh differs from the original — aborting"; exit 1; }
  cmp -s "$REPO/scripts/verify-setup.sh" "$VS/repo/scripts/verify-setup.sh" \
    || { echo "fixture copy of verify-setup.sh differs from the original — aborting"; exit 1; }
  # the report command (check 1c). A real file in the fixture would only reach the
  # PARTIAL branch, so link it — the fixture must PASS every check before any probe
  # breaks one, or the positive control is the thing that fails.
  mkdir -p "$VS/home/commands" "$VS/repo/commands"
  printf -- '---\ndescription: x\n---\nWrite a SOTA-skills field report for this session.\n' \
    > "$VS/repo/commands/sota-report.md"
  ln -sfn "$VS/repo/commands/sota-report.md" "$VS/home/commands/sota-report.md"
  # A SECOND command, so check 1d has a denominator greater than one: with a single
  # command offered, 1d and 1c would be broken by the same removal and 1d's probe
  # could never distinguish itself from 1c's.
  printf -- '---\ndescription: y\n---\nEnd-of-session closure pass.\n' \
    > "$VS/repo/commands/sota-close.md"
  ln -sfn "$VS/repo/commands/sota-close.md" "$VS/home/commands/sota-close.md"
  # Claude Code is ON this machine, by one signal it reads (a session store in CLAUDE_HOME), so
  # the Claude rows are live. Without it verify-setup reads them N/A and every probe of a Claude
  # row would exit 0 — INERT across the board, not a catch. The two helpers verify-setup resolves
  # beside itself are copied in, asserted identical, like the lister above.
  mkdir -p "$VS/home/projects"
  for _h in claude-code-present.sh command-as-skill.sh; do
    cp "$REPO/scripts/$_h" "$VS/repo/scripts/$_h"
    cmp -s "$REPO/scripts/$_h" "$VS/repo/scripts/$_h" \
      || { echo "fixture copy of $_h differs from the original — aborting"; exit 1; }
  done
  # The commands as skills in ~/.agents/skills, as install.sh writes them (check 1d's agents half
  # applies wherever the library's skills are there, and they are, above).
  for _c in sota-report sota-close; do
    mkdir -p "$VS/uhome/.agents/skills/$_c"
    bash "$VS/repo/scripts/command-as-skill.sh" "$VS/repo/commands/$_c.md" > "$VS/uhome/.agents/skills/$_c/SKILL.md"
    printf '%s\n' "$VS/repo/commands/$_c.md" > "$VS/uhome/.agents/skills/$_c/.sota-command"
  done
  # always-on routing: both layers. The directive is the block install.sh writes, from the
  # fixture's own copy of install.sh, so check 2e (is the managed block CURRENT) reads PASS and
  # its probes have a current block to age.
  cp "$REPO/scripts/install.sh" "$VS/repo/scripts/install.sh"
  cmp -s "$REPO/scripts/install.sh" "$VS/repo/scripts/install.sh" \
    || { echo "fixture copy of install.sh differs from the original — aborting"; exit 1; }
  { printf '# my own notes\n\n'; bash "$VS/repo/scripts/install.sh" --print-routing-block; } > "$VS/home/CLAUDE.md"
  # skillListingBudgetFraction 0.0002 = a 160-char budget at the 200K the fixture's
  # unknown window assumes: the three fixture skills (~130 with the built-in allowance)
  # fit, and ANY plugin skill counted on top of them does not. That margin is the probe.
  # …plus the code-rules hook as install.sh writes it (check 2c), pointing at a script that exists
  : > "$VS/repo/scripts/code-rules-hook.py"
  # …and the zsh EQUALS hook (check 2d), for an agent whose shell is zsh. The shells are stubs
  # OFF the PATH, named by CLAUDE_CODE_SHELL in run_vs, so the caller's own $SHELL (zsh on a Mac,
  # bash on a CI runner) cannot decide a probe.
  : > "$VS/repo/scripts/zsh-equals-hook.py"
  # …and the action-rules hook (check 2f), a second PreToolUse hook on Bash
  : > "$VS/repo/scripts/action-rules-hook.py"
  # …and the memory guard (check 2g), a third PreToolUse hook on Bash
  : > "$VS/repo/scripts/memory-guard-hook.py"
  mkdir -p "$VS/home/shells"
  for _sh in zsh bash; do printf '#!/bin/sh\nexit 0\n' > "$VS/home/shells/$_sh"; chmod +x "$VS/home/shells/$_sh"; done
  printf '{"skillListingBudgetFraction":0.0002,"hooks":{"UserPromptSubmit":[{"hooks":[{"command":"echo sota"}]}],"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"python3 \\"%s\\""},{"type":"command","command":"python3 \\"%s\\""},{"type":"command","command":"python3 \\"%s\\""}]}],"PostToolUse":[{"matcher":"Edit|Write|MultiEdit","hooks":[{"type":"command","command":"python3 \\"%s\\""}]}]}}\n' \
    "$VS/repo/scripts/zsh-equals-hook.py" "$VS/repo/scripts/action-rules-hook.py" "$VS/repo/scripts/memory-guard-hook.py" "$VS/repo/scripts/code-rules-hook.py" > "$VS/home/settings.json"
  printf 'stack\n' > "$VS/home/profiles/example.md"
  # repo context
  cd "$VS/repo"
  git init -q . && git config user.email t@e && git config user.name t
  printf 'MIT\n' > LICENSE; printf '*.log\n' > .gitignore
  printf '# readme\n' > README.md; printf '# agents\n' > AGENTS.md
  printf 'repos:\n  - repo: gitleaks/gitleaks\n' > .pre-commit-config.yaml
  printf 'name: CI\non: [push]\njobs: {a: {runs-on: ubuntu-latest, steps: []}}\n' > .github/workflows/ci.yml
  printf '#!/bin/sh\nexit 0\n' > .git/hooks/pre-commit; chmod +x .git/hooks/pre-commit
  git remote add origin https://example.invalid/x.git
  # stub gh: authenticated, and every sampled run concluded "success"
  cat > "$VS/bin/gh" <<'GH'
#!/bin/sh
case "$1 $2" in
  "auth status") exit 0 ;;
  "run list")    i=0; while [ $i -lt 60 ]; do echo "$((1000 + i)) success"; i=$((i+1)); done; exit 0 ;;
esac
exit 0
GH
  chmod +x "$VS/bin/gh"
  cd "$REPO"
}

run_vs() {  # sets VS_OUT / VS_RC
  VS_RC=0
  # Run the fixture's copy, so the script's self-relative library lookup resolves
  # inside the fixture rather than against this repo (which would make every probe
  # compare the fixture's 3 skills against the real tree's 42).
  # SOTA_SEARCHERS pinned to one searcher so section F is deterministic across
  # machines (whether rg or ugrep happens to be installed must not change a probe's
  # result), and so a probe can swap in a blind one.
  VS_OUT=$( cd "$VS/repo" && CLAUDE_CONFIG_DIR="$VS/home" HOME="$VS/uhome" PATH="$VS/bin:${VS_PATH:-$PATH}" \
            COPILOT_HOME='' CODEX_HOME='' SOTA_CLAUDE_CODE='' \
            SOTA_SEARCHERS="${VS_SEARCHERS:-grep}" SOTA_VERIFY_OS="${VS_OS:-}" \
            CLAUDE_CODE_SHELL="${VS_AGENT_SHELL:-$VS/home/shells/zsh}" SHELL="${VS_LOGIN_SHELL:-/bin/sh}" \
            bash "$VS/repo/scripts/verify-setup.sh" 2>&1 ) || VS_RC=$?
}

build_fixture
printf '  [positive control] fully-configured fixture must PASS ... '
run_vs
if [ "$VS_RC" -eq 0 ] && ! grep -q '^FAIL' <<<"$VS_OUT"; then
  echo "ok"
else
  echo "FAIL"
  echo "  The known-good fixture does not pass, so every probe below would be"
  echo "  meaningless. Nothing was run."
  printf '%s\n' "$VS_OUT" | grep -E '^(FAIL|PARTIAL)' | sed 's/^/    /'
  exit 1
fi
# The positive control refuses FAIL only, and 2d's probes assert PARTIAL or INFO rows: a fixture
# already at PARTIAL on 2d would let every one of them "catch" for free. Require its PASS row.
# Line-anchored, as vs_out_has_fail is: a glob over the whole buffer would accept any earlier PASS.
_eq_base=0
while IFS= read -r _l; do
  case "$_l" in PASS*"2d. zsh EQUALS hook"*) _eq_base=1 ;; esac
done <<VSEOF
$VS_OUT
VSEOF
if [ "$_eq_base" -ne 1 ]; then
  echo "  [positive control] the fixture's 2d row is not PASS, so the 2d probes would be vacuous:"
  printf '%s\n' "$VS_OUT" | grep -F '2d.' | sed 's/^/    /'
  exit 1
fi
# The same for 2e: its probes assert PARTIAL, so a fixture block that is already stale (or a
# fixture with no managed block, which reads N/A) would let them catch for free.
_mb_base=0
while IFS= read -r _l; do
  case "$_l" in PASS*"2e. managed block current"*) _mb_base=1 ;; esac
done <<VSEOF
$VS_OUT
VSEOF
if [ "$_mb_base" -ne 1 ]; then
  echo "  [positive control] the fixture's 2e row is not PASS, so the 2e probes would be vacuous:"
  printf '%s\n' "$VS_OUT" | grep -F '2e.' | sed 's/^/    /'
  exit 1
fi

vs_out_has_fail() {  # a FAIL line that ALSO contains $1 — same line, no pipe (see part A)
  local needle="$1" line
  while IFS= read -r line; do
    case "$line" in (FAIL*"$needle"*) return 0 ;; esac
  done <<VSEOF
$VS_OUT
VSEOF
  return 1
}

vs_probe() {  # <name> <expected check label>  — fixture already broken by caller
  local name="$1" want="$2"
  shard_take || { build_fixture; return; }
  tested=$((tested + 1))
  run_vs
  if [ "$VS_RC" -eq 0 ]; then
    echo "  [vs] $name — NOT CAUGHT: verify-setup still exited 0. This check is INERT."
    failed=$((failed + 1))
  # Same de-piping as part A, but this assertion is ANCHORED -- the want must appear on
  # a FAIL line, not merely somewhere after one. A flat glob over the whole buffer would
  # have accepted a match on a different line, which loosens the probe rather than fixing
  # it; iterating lines keeps `grep "^FAIL.*want"` semantics exactly, with no pipe.
  elif vs_out_has_fail "$want"; then
    echo "  [vs] $name — caught"
    caught=$((caught + 1))
  else
    echo "  [vs] $name — FALSE PASS: it failed, but not on '${want}'."
    printf '%s\n' "$VS_OUT" | grep '^FAIL' | head -2 | sed 's/^/        got: /'
    failed=$((failed + 1))
  fi
  build_fixture
}

vs_out_has_partial() {  # a PARTIAL line that ALSO contains $1 — same line, no pipe
  local want="$1" line
  while IFS= read -r line; do
    case "$line" in PARTIAL*) case "$line" in *"$want"*) return 0 ;; esac ;; esac
  done <<VSEOF
$VS_OUT
VSEOF
  return 1
}

vs_probe_partial() {  # <name> <expected check label> — for branches that report
  shard_take || { build_fixture; return; }
  # PARTIAL rather than FAIL. verify-setup exits on n_fail alone, so a PARTIAL run
  # exits 0 and vs_probe (which demands non-zero) would read it as INERT. Assert the
  # row instead of the exit code — and still refuse a catch for the wrong reason.
  local name="$1" want="$2"
  tested=$((tested + 1))
  run_vs
  if vs_out_has_partial "$want"; then
    echo "  [vs] $name — caught (PARTIAL)"
    caught=$((caught + 1))
  else
    echo "  [vs] $name — NOT CAUGHT: no PARTIAL row for '${want}'. This branch is INERT."
    printf '%s\n' "$VS_OUT" | grep -E '^(FAIL|PARTIAL)' | head -2 | sed 's/^/        got: /'
    failed=$((failed + 1))
  fi
  build_fixture
}

rm -rf "$VS/home/skills";                       vs_probe "no skills installed"            "1. sota skills reachable"
# A `git pull` updates every existing symlink and can create none, so a newly added
# skill stays uninstalled while the count still looks plausible. Observed on a real
# machine at 41 of 42.
rm -rf "$VS/home/skills/sota-golang";           vs_probe_partial "installed count below the source count" "1. sota skills reachable"
# The same missing skill, now HIDDEN by a count: three plugin CONTAINER dirs (the real
# shapes from 2026-10-07 -- cache/sota-skills, data/sota-skills-synced, synced/*/sota-skills)
# match `sota-*` and padded "48 found" past the checkout's 43 while sota-swift was not
# installed, so the count-based check PASSED. The want is the missing NAME, so a PARTIAL
# for any other reason is refused.
mkdir -p "$VS/home/plugins/cache/sota-skills/sota-skills" "$VS/home/plugins/data/sota-skills-synced" \
  "$VS/home/plugins/synced/a_b/sota-skills"
rm -rf "$VS/home/skills/sota-golang";           vs_probe_partial "a missing skill hidden by plugin container dirs" "sota-golang missing"
rm -f "$VS/home/commands/sota-report.md";       vs_probe "report command not installed"    "1c. report command installed"
# The dangling case is a SEPARATE branch: `-e` follows a symlink, so `[ ! -e ]` is true
# for a dangling link and the first draft's dangling branch was unreachable dead code.
ln -sfn /nonexistent/sota-report.md "$VS/home/commands/sota-report.md"
vs_probe "report command is a dangling symlink" "1c. report command installed"
# 1d is the denominator row: a command the checkout SHIPS that never reached the
# machine. Removing a command other than sota-report is what separates it from 1c —
# the same `git pull` creates no link for a new command, exactly as for a new skill.
rm -f "$VS/home/commands/sota-close.md"
vs_probe_partial "a shipped command is not installed" "1d. commands match the checkout"
# 1e: a skill that is a COPY, not a link — what Git Bash's deepcopy `ln -s` leaves
# behind on Windows without symlink privilege (field-reported 2026-09-29).
rm -f "$VS/home/skills/sota-golang"; mkdir -p "$VS/home/skills/sota-golang"
vs_probe_partial "a skill is a copied snapshot, not a link" "1e. install is live"
# 1f: another agent is installed but ~/.agents/skills is empty — check 1 still PASSES
# here, which is the whole report: the Claude install is invisible to Copilot CLI.
rm -rf "$VS/uhome/.agents"
vs_probe_partial "another agent present, ~/.agents/skills empty" "1f. other agents reach skills"
# 1f: every name is present in ~/.agents/skills but as an empty folder, no SKILL.md — what
# an interrupted copy or a hand-made placeholder leaves. Existence alone passed until 2026-12-20
# (external review A13); the row now requires a readable SKILL.md per skill.
for _s in sota sota-testing sota-golang; do
  rm -f "$VS/uhome/.agents/skills/$_s"; mkdir -p "$VS/uhome/.agents/skills/$_s"
done
vs_probe_partial "the shared agents skills dir holds empty folders named like the skills" "1f. other agents reach skills"
# 1f, Antigravity: ~/.agents/skills is complete, but Antigravity's own skills path is
# empty — the gap a ~/.agents-only installer leaves (the 2026-10-06 external review).
rm -rf "$VS/uhome/.gemini/antigravity-cli/skills"
vs_probe_partial "Antigravity present, its own skills path empty" "1f. other agents reach skills"
# 2b: skills reach it, but its global instruction file carries no directive.
rm -f "$VS/uhome/.codex/AGENTS.md"
vs_probe_partial "another agent present, no directive in its global file" "2b. other agents' directive"
# 1d, the other agents' half (2026-12-09): each command as a SKILL in ~/.agents/skills, which is
# how Copilot CLI gets /sota-init at all. The needles name the agents-half wording, so a PARTIAL
# from the Claude half cannot be counted as this catch.
rm -rf "$VS/uhome/.agents/skills/sota-close"
vs_probe_partial "a command missing as a skill in ~/.agents/skills" "/sota-close (as a skill)"
printf 'an older line\n' >> "$VS/uhome/.agents/skills/sota-close/SKILL.md"
vs_probe_partial "a command skill older than the checkout" "stale (older than the checkout): /sota-close"

# Claude Code detection (scripts/claude-code-present.sh). Without Claude Code its rows read N/A, so
# a detector that misses a real install would silence every Claude row: exit 0, nothing red. Each
# probe below leaves exactly ONE signal, breaks routing, and needs the FAIL to survive. The run's
# PATH drops every directory holding a `claude`, so a developer's own install cannot stand in for
# the signal under test (on a CI runner there is none and PATH is unchanged).
VS_NOCLAUDE_PATH=""
_ifs=$IFS; IFS=:
# shellcheck disable=SC2086  # deliberate: split PATH on ':' (IFS set above), one entry per word
for _p in $PATH; do [ -x "$_p/claude" ] || VS_NOCLAUDE_PATH="${VS_NOCLAUDE_PATH:+$VS_NOCLAUDE_PATH:}$_p"; done
IFS=$_ifs
rm -rf "$VS/home/projects"; printf '#!/bin/sh\nexit 0\n' > "$VS/bin/claude"; chmod +x "$VS/bin/claude"
rm -f "$VS/home/settings.json" "$VS/home/CLAUDE.md"
VS_PATH="$VS_NOCLAUDE_PATH"; vs_probe "Claude Code found only by claude on PATH, routing removed" "2. always-on routing"
rm -rf "$VS/home/projects"; : > "$VS/home/.claude.json"
rm -f "$VS/home/settings.json" "$VS/home/CLAUDE.md"
vs_probe "Claude Code found only by its .claude.json, routing removed" "2. always-on routing"
# …and the other direction, the 2026-12-09 report itself: on a machine with no Claude Code its rows
# must read N/A, not FAIL. Routing is removed as above; a FAIL on row 2 here is that bug.
# PATH also carries a `claude` that is not Claude Code: the cmux terminal puts a wrapper of that name
# in a per-session cmux-cli-shims/<id> directory whether or not Claude Code is installed (read on a
# real machine 2026-12-09), and the first detector cited it as evidence of Claude Code. (That Mac
# had Claude Code in ~/.local/bin too, found 2026-12-10, so only the evidence was wrong there.)
vs_probe_claude_absent() {
  local line na=0 fail=0 shim="$VS/cmuxterm/cmux-cli-shims/S1"
  shard_take || { build_fixture; return; }
  tested=$((tested + 1))
  rm -rf "$VS/home/projects"; rm -f "$VS/home/settings.json" "$VS/home/CLAUDE.md"
  mkdir -p "$shim"; printf '#!/bin/sh\nexit 127\n' > "$shim/claude"; chmod +x "$shim/claude"
  [ ! -e "$VS/home/projects" ] && [ ! -e "$VS/bin/claude" ] && [ ! -e "$VS/home/.claude.json" ] \
    && [ -x "$shim/claude" ] \
    || { echo "probe (Claude Code absent): mutation did not land — aborting"; exit 1; }
  VS_PATH="$shim:$VS_NOCLAUDE_PATH" run_vs
  while IFS= read -r line; do
    case "$line" in
      "N/A"*"2. always-on routing"*"Claude Code is not on this machine"*) na=1 ;;
      FAIL*"2. always-on routing"*) fail=1 ;;
    esac
  done <<VSEOF
$VS_OUT
VSEOF
  if [ "$na" -eq 1 ] && [ "$fail" -eq 0 ]; then
    echo "  [vs] Claude Code absent: its rows read N/A, not FAIL — caught"; caught=$((caught + 1))
  else
    echo "  [vs] Claude Code absent: its rows read N/A, not FAIL — NOT CAUGHT: row 2 did not read N/A with the reason."
    printf '%s\n' "$VS_OUT" | grep -F '2. always-on routing' | head -1 | sed 's/^/        got: /'
    failed=$((failed + 1))
  fi
  build_fixture
}
vs_probe_claude_absent
VS_PATH=""

# 1b/1g: what the skill LISTING holds, not what one directory holds. Field-reported
# 2026-09-29: 1b printed PASS while an enabled plugin's skills were never counted —
# `find -maxdepth 3` cannot reach <installPath>/skills/<name>/SKILL.md. A fixture plugin,
# registered the way Claude Code registers one (installed_plugins.json -> installPath).
vs_fixture_plugin() {  # <plugin name> <skill name> <description>
  local root="$VS/home/plugins/cache/fx/$1/1.0"
  mkdir -p "$root/.claude-plugin" "$root/skills/$2"
  printf '{"name":"%s"}' "$1" > "$root/.claude-plugin/plugin.json"
  printf -- '---\nname: %s\ndescription: %s\n---\n' "$2" "$3" > "$root/skills/$2/SKILL.md"
  printf '{"version":2,"plugins":{"%s@fx":[{"scope":"user","installPath":"%s"}]}}' "$1" "$root" \
    > "$VS/home/plugins/installed_plugins.json"
}
vs_probe_info() {  # <name> <label> <needle> [status] — a row that must turn INFO (1b never fails),
  # or the given status (UNVERIFIED: 1b when only the unknown context window decides the verdict)
  local name="$1" want="$2" needle="$3" st="${4:-INFO}" line hit=0
  shard_take || { build_fixture; return; }
  tested=$((tested + 1))
  run_vs
  while IFS= read -r line; do
    case "$line" in "$st"*"$want"*"$needle"*) hit=1 ;; esac
  done <<VSEOF
$VS_OUT
VSEOF
  if [ "$hit" -eq 1 ]; then
    echo "  [vs] $name — caught ($st)"; caught=$((caught + 1))
  else
    echo "  [vs] $name — NOT CAUGHT: no $st '${want}' row containing '${needle}'. This check is INERT."
    printf '%s\n' "$VS_OUT" | grep -F "$want" | head -1 | sed 's/^/        got: /'
    failed=$((failed + 1))
  fi
  build_fixture
}
# 1h: one agent's MCP registration removed — optional, so INFO with the enable command.
rm -f "$VS/uhome/.gemini/settings.json"
vs_probe_info "an agent without the MCP server" "1h. MCP server (optional)" "not registered for: Gemini CLI"
# 1h, the other half: the config file EXISTS but registers no server. Deleting it (above) never
# ran the grep that, under pipefail, killed the whole script after check 1f (2026-10-08). The
# needle is the 1h row itself, so a silent abort -- no 1h row at all -- cannot pass.
printf '{"theme":"dark"}\n' > "$VS/uhome/.gemini/settings.json"
vs_probe_info "an agent config that exists but registers no MCP server" "1h. MCP server (optional)" "not registered for: Gemini CLI"
# 1h: a registration pointing at a server file that is gone — broken, so PARTIAL.
printf '[mcp_servers.sota-skills]\ncommand = "python3"\nargs = ["/gone/scripts/sota-mcp-server.py"]\n' \
  > "$VS/uhome/.codex/config.toml"
vs_probe_partial "an MCP registration whose server file is gone" "1h. MCP server (optional)"
# 1j: the status line. Optional, so unset is INFO with the command; a script that is gone is PARTIAL.
# The fixture has none set, so the INFO probe first proves the row can read PASS (else it is inert).
: > "$VS/repo/scripts/statusline.sh"
_sl() { jq --arg c "$1" '.statusLine = {type:"command",command:$c}' "$VS/home/settings.json" > "$VS/sl.json" \
  && mv "$VS/sl.json" "$VS/home/settings.json"; }
_sl "\"$VS/repo/scripts/statusline.sh\""
vs_probe_info "the status line set (its row must read PASS)" "1j. status line (optional)" "is set" PASS
vs_probe_info "no status line" "1j. status line (optional)" "scripts/install.sh --statusline"
_sl "/gone/scripts/statusline.sh"
vs_probe_partial "a status line whose script is gone" "1j. status line (optional)"
# a DIFFERENT library's plugin: only the budget may move, never 1g
# The fixture budget is 160 chars at the assumed 200K window and 800 at 1M (fraction 0.0002). Over
# at BOTH windows stays INFO; over at 200K but within 1M, with the window unknown, is UNVERIFIED:
# only the window decides it (2026-12-13, field report: a machine sized its fraction on that guess).
_long_desc="an unrelated plugin skill whose description alone overruns the fixture budget at every window: $(printf 'x%.0s' $(seq 1 760))"
vs_fixture_plugin other-plugin other-skill "$_long_desc"
vs_probe_info "an enabled plugin's skills overrun the budget" "1b. listing budget" "over by"
vs_fixture_plugin other-plugin other-skill "an unrelated plugin skill whose description alone overruns the fixture budget"
vs_probe_info "over the budget at 200K, within it at 1M, window unknown" "1b. listing budget" "window decides" UNVERIFIED
# the SAME library as a plugin beside the personal links: the double install
vs_fixture_plugin sota-skills sota "fixture router"
vs_probe_partial "the library installed twice (plugin + links)" "1g. library installed once"
# 2c: the code-rules hook. It is the shipped default, so its absence is PARTIAL with what it
# costs; INFO only when turned off on purpose. A registration whose script is gone runs nothing
# on every edit, so that one is PARTIAL too.
printf '{"skillListingBudgetFraction":0.0002,"hooks":{"UserPromptSubmit":[{"hooks":[{"command":"echo sota"}]}]}}\n' > "$VS/home/settings.json"
vs_probe_partial "the code-rules hook not installed" "2c. code-rules hook"
printf '{"skillListingBudgetFraction":0.0002,"hooks":{"UserPromptSubmit":[{"hooks":[{"command":"echo sota"}]}]}}\n' > "$VS/home/settings.json"
export SOTA_CODE_RULES_HOOK=off
vs_probe_info "the code-rules hook absent and turned off on purpose" "2c. code-rules hook" "deliberate opt-out"
unset SOTA_CODE_RULES_HOOK
rm -f "$VS/repo/scripts/code-rules-hook.py"
vs_probe_partial "a code-rules hook registration whose script is gone" "2c. code-rules hook"
# 2d: the zsh EQUALS hook, the same shape as 2c, plus the branch 2c lacks: a non-zsh agent shell
# needs no hook, so its absence there is INFO. That escape is probed too, and so is the order
# (CLAUDE_CODE_SHELL decides before $SHELL): a check that read $SHELL alone would fail one of them.
_eq_nohook='{"skillListingBudgetFraction":0.0002,"hooks":{"UserPromptSubmit":[{"hooks":[{"command":"echo sota"}]}]}}'
printf '%s\n' "$_eq_nohook" > "$VS/home/settings.json"
vs_probe_partial "the zsh EQUALS hook not installed, agent shell zsh" "2d. zsh EQUALS hook"
printf '%s\n' "$_eq_nohook" > "$VS/home/settings.json"
export SOTA_ZSH_EQUALS_HOOK=off
vs_probe_info "the zsh EQUALS hook absent and turned off on purpose" "2d. zsh EQUALS hook" "deliberate opt-out"
unset SOTA_ZSH_EQUALS_HOOK
rm -f "$VS/repo/scripts/zsh-equals-hook.py"
vs_probe_partial "a zsh EQUALS hook registration whose script is gone" "2d. zsh EQUALS hook"
printf '%s\n' "$_eq_nohook" > "$VS/home/settings.json"
VS_AGENT_SHELL="$VS/home/shells/bash" VS_LOGIN_SHELL=/bin/zsh
vs_probe_info "no EQUALS hook, agent shell bash (login shell zsh)" "2d. zsh EQUALS hook" "not needed: the agent's shell is bash"
printf '%s\n' "$_eq_nohook" > "$VS/home/settings.json"
VS_AGENT_SHELL="$VS/home/shells/missing/zsh" VS_LOGIN_SHELL=/bin/bash
vs_probe_info "no EQUALS hook, CLAUDE_CODE_SHELL not executable, \$SHELL bash" "2d. zsh EQUALS hook" "not needed: the agent's shell is bash"
unset VS_AGENT_SHELL VS_LOGIN_SHELL
# 2f: the action-rules hook (ROADMAP 100), the shape of 2c: absent is PARTIAL, absent and turned
# off on purpose is INFO, and a registration whose script is gone is PARTIAL.
printf '%s\n' "$_eq_nohook" > "$VS/home/settings.json"
vs_probe_partial "the action-rules hook not installed" "2f. action-rules hook"
printf '%s\n' "$_eq_nohook" > "$VS/home/settings.json"
export SOTA_ACTION_RULES_HOOK=off
vs_probe_info "the action-rules hook absent and turned off on purpose" "2f. action-rules hook" "deliberate opt-out"
unset SOTA_ACTION_RULES_HOOK
printf '{"skillListingBudgetFraction":0.0002,"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"python3 \\"%s\\""}]}]}}\n' \
  "$VS/repo/scripts/gone/action-rules-hook.py" > "$VS/home/settings.json"
vs_probe_partial "an action-rules hook registration whose script is gone" "2f. action-rules hook"
# 2g: the memory guard, the shape of 2f: absent is PARTIAL, absent and turned off on purpose is
# INFO, and a registration whose script is gone is PARTIAL.
printf '%s\n' "$_eq_nohook" > "$VS/home/settings.json"
vs_probe_partial "the memory guard not installed" "2g. memory guard"
printf '%s\n' "$_eq_nohook" > "$VS/home/settings.json"
export SOTA_MEMORY_GUARD=off
vs_probe_info "the memory guard absent and turned off on purpose" "2g. memory guard" "deliberate opt-out"
unset SOTA_MEMORY_GUARD
printf '{"skillListingBudgetFraction":0.0002,"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"python3 \\"%s\\""}]}]}}\n' \
  "$VS/repo/scripts/gone/memory-guard-hook.py" > "$VS/home/settings.json"
vs_probe_partial "a memory guard registration whose script is gone" "2g. memory guard"
# 2h: Copilot Chat in VS Code. The fixture has no VS Code, so 2h reads N/A there and neither probe
# can catch for free; each asserts its own branch's wording, not just the row label. (1) the
# library's hooks registered only where Claude Code reads them; (2) chat.useHooks turned off.
mkdir -p "$VS/uhome/.vscode/extensions/github.copilot-chat-0.0.0"
vs_probe_partial "Copilot Chat in VS Code, library hooks registered only for Claude Code" "not registered where Copilot reads them"
mkdir -p "$VS/uhome/.vscode/extensions/github.copilot-chat-0.0.0" "$VS/uhome/Library/Application Support/Code/User"
printf '{\n  // "chat.useHooks": true,\n  "chat.useHooks": false\n}\n' > "$VS/uhome/Library/Application Support/Code/User/settings.json"
vs_probe_partial "chat.useHooks turned off in VS Code" "chat.useHooks is off in your VS Code settings"
# 1i: Windows. The fixture is not Windows, so 1i reads N/A there; VS_OS (SOTA_VERIFY_OS) stands in
# for uname. Positive control first, in every shard: told it is Windows, the healthy fixture must
# PASS 1i, or the probes below could catch for free. (1) a python3 on PATH that runs nothing, the
# shape of a WindowsApps alias with no Python behind it, which `command -v` alone calls present;
# (2) a hook script whose first line ends in CR; (3) no python3 on PATH at all, Python present only
# under another name: VS_PATH replaces the caller's PATH with one directory of links to every command
# on it except python3*, so the run keeps every tool it needs and loses only that one.
VS_OS=MINGW64_NT-10.0
run_vs
_win_base=0
while IFS= read -r _l; do
  case "$_l" in PASS*"1i. Windows"*) _win_base=1 ;; esac
done <<VSEOF
$VS_OUT
VSEOF
if [ "$_win_base" -ne 1 ]; then
  echo "  [positive control] the fixture's 1i row is not PASS under a Windows uname, so the 1i probes would be vacuous:"
  printf '%s\n' "$VS_OUT" | grep -F '1i.' | sed 's/^/    /'
  exit 1
fi
printf '#!/bin/sh\nexit 9009\n' > "$VS/bin/python3"; chmod +x "$VS/bin/python3"
vs_probe_partial "Windows: a python3 on PATH that runs nothing" "python3 on PATH does not run"
printf '#!/usr/bin/env python3\r\n' > "$VS/repo/scripts/zsh-equals-hook.py"
vs_probe_partial "Windows: a hook script with CRLF line endings" "CRLF line endings in zsh-equals-hook.py"
_np="$VS/nopy"
rm -rf "$_np"; mkdir -p "$_np"
_old_ifs=$IFS; IFS=:
# shellcheck disable=SC2086  # split on IFS=: on purpose: one word per PATH entry
for _d in $PATH; do
  [ -d "$_d" ] || continue
  for _e in "$_d"/*; do
    _n=${_e##*/}
    case "$_n" in python3*) continue ;; esac
    if [ -x "$_e" ] && [ ! -e "$_np/$_n" ] && [ ! -L "$_np/$_n" ]; then ln -s "$_e" "$_np/$_n"; fi
  done
done
IFS=$_old_ifs
PATH="$VS/bin:$_np" command -v python3 >/dev/null 2>&1 && { echo "probe 1i (no python3) mutation did not land: python3 still on the filtered PATH — aborting"; exit 1; }
PATH="$VS/bin:$_np" command -v git >/dev/null 2>&1 || { echo "probe 1i (no python3) fixture lost git — aborting"; exit 1; }
VS_PATH="$_np"
vs_probe_partial "Windows: no python3 on PATH (Python only as python or py)" "python3 is not on PATH, and every library hook"
VS_PATH=
rm -rf "$_np"
VS_OS=
# 2e: the managed block exists and still says `sota`, so checks 2 and 2b PASS; what aged is its
# content. A block written by an older release, with a paragraph the checkout has since added
# missing (the 2026-10-25 shell habits): what a `git pull` without install.sh --routing leaves.
sed '/^## Shell habits/,/^Detail:/d' "$VS/home/CLAUDE.md" > "$VS/home/CLAUDE.md.new"
mv "$VS/home/CLAUDE.md.new" "$VS/home/CLAUDE.md"
grep -q '^## Shell habits' "$VS/home/CLAUDE.md" && { echo "probe 2e mutation did not land — aborting"; exit 1; }
vs_probe_partial "a managed block written by an older release" "2e. managed block current"
# …the same staleness in a MIRRORED file (Codex), with CLAUDE.md current: the loop must reach it
bash "$VS/repo/scripts/install.sh" --print-routing-block | sed '/^## Shell habits/,/^Detail:/d' > "$VS/uhome/.codex/AGENTS.md"
grep -qxF '<!-- <<< sota-skills routing <<< -->' "$VS/uhome/.codex/AGENTS.md" || { echo "probe 2e (mirror) fixture has no end marker — aborting"; exit 1; }
vs_probe_partial "a stale managed block in another agent's file" "2e. managed block current"
# …and a current block naming a router path that no longer exists (a moved or deleted clone)
# shellcheck disable=SC2016  # the backticks are literal Markdown in the block
sed 's#read `[^`]*`#read `/gone/skills/sota/SKILL.md`#' "$VS/home/CLAUDE.md" > "$VS/home/CLAUDE.md.new"
mv "$VS/home/CLAUDE.md.new" "$VS/home/CLAUDE.md"
grep -qF '/gone/skills/sota/SKILL.md' "$VS/home/CLAUDE.md" || { echo "probe 2e (path) mutation did not land — aborting"; exit 1; }
vs_probe_partial "a managed block naming a router path that is gone" "2e. managed block current"
# Routing from the plugin's hook only, with the plugin switched off in settings: its hooks.json is still
# on disk and none of its hooks runs, so check 2 must not count it (external review of v1.68.2, F-10;
# until 2026-12-18 the file's presence alone read PASS).
mkdir -p "$VS/home/plugins/cache/sota-skills/sota-skills/9/hooks"
printf '{"hooks":{"UserPromptSubmit":[{"hooks":[{"command":"x/scripts/plugin-routing-hook.sh"}]}]}}\n' \
  > "$VS/home/plugins/cache/sota-skills/sota-skills/9/hooks/hooks.json"
printf '{"enabledPlugins":{"sota-skills@sota-skills":false}}\n' > "$VS/home/settings.json"
grep -q '"sota-skills@sota-skills":false' "$VS/home/settings.json" || { echo "probe 2 (plugin off) mutation did not land — aborting"; exit 1; }
vs_probe_partial "routing only from a plugin switched off in settings" "2. always-on routing"
rm -f "$VS/home/settings.json" "$VS/home/CLAUDE.md"; vs_probe "no routing directive or hook"  "2. always-on routing"
ln -sf /nonexistent/x.md "$VS/home/profiles/dangling.md"; vs_probe "dangling profile symlink" "3. stack profile"
rm -f "$VS/repo/AGENTS.md";                     vs_probe "no agent file"                  "4. agent file present"
rm -f "$VS/repo/LICENSE";                       vs_probe "no licence"                     "6a. licence"
rm -f "$VS/repo/.gitignore";                    vs_probe "no .gitignore"                  "6b. .gitignore"
rm -rf "$VS/repo/.pre-commit-config.yaml" "$VS/repo/.github"; vs_probe "no gate mechanism" "7. gate mechanisms found"
printf 'repos:\n  - repo: some/other-linter\n' > "$VS/repo/.pre-commit-config.yaml"
rm -rf "$VS/repo/.github";                      vs_probe "gates without secret scanning"  "8. secret scanning configured"
rm -f "$VS/repo/.git/hooks/pre-commit";         vs_probe "hook manager configured, not installed" "9. hooks installed"
# A stage declared in the config installs NO hook (pre-commit 4.6.0, verified
# 2026-08-19). Check 9 still passes here — the pre-commit hook file is present —
# which is exactly why 9a exists and why this probe names 9a, not 9.
printf 'repos:\n  - repo: gitleaks/gitleaks\n    hooks:\n      - id: gitleaks\n        stages: [pre-push]\n' \
  > "$VS/repo/.pre-commit-config.yaml"
vs_probe "stage declared in config, its hook never installed" "9a. declared stages installed"
cat > "$VS/bin/gh" <<'GH'
#!/bin/sh
case "$1 $2" in
  "auth status") exit 0 ;;
  "run list")    i=0; while [ $i -lt 60 ]; do echo "$((1000 + i)) skipped"; i=$((i+1)); done; exit 0 ;;
esac
exit 0
GH
chmod +x "$VS/bin/gh";                          vs_probe "CI history is all-skipped"      "10a. CI has executed"
# Every sampled run "failed", and every one ran ZERO steps: a platform refusal (billing) or a run
# that never got a runner. Before 2026-12-01 10a read that as "60 of 60 concluded" and 10b as
# "observed doing its job" (field report: 6 of the 7 failures behind such a PASS ran no step).
cat > "$VS/bin/gh" <<'GH'
#!/bin/sh
case "$1 $2" in
  "auth status") exit 0 ;;
  "run list")    i=0; while [ $i -lt 60 ]; do echo "$((1000 + i)) failure"; i=$((i+1)); done; exit 0 ;;
  "run view")    printf '0\t0\n'; exit 0 ;;
esac
exit 0
GH
chmod +x "$VS/bin/gh";                          vs_probe "every failure ran zero steps"  "10a. CI has executed"

# Section F's ONE failing branch: the positive control. Every other row there is INFO
# by design — `rg` skipping .gitignore'd files is a feature, not a defect — so the only
# thing that can be wrong is a searcher that finds nothing at all, which makes every
# absence it reports worthless (`sota-shell-scripting` rules/06 `sota-code-security` rules/16 §2). A stub that always
# exits 1 is exactly that instrument.
printf '#!/bin/sh\nexit 1\n' > "$VS/bin/blindgrep"; chmod +x "$VS/bin/blindgrep"
VS_SEARCHERS=blindgrep
vs_probe "a searcher that cannot even find the control" "13. searcher: blindgrep"
VS_SEARCHERS=""

fi  # end of the probing body; --aggregate starts here with the shards' totals
# --- result ---------------------------------------------------------------
echo
if [ "$tested" -eq 0 ]; then
  echo "FAIL: 0 mutations tested — an empty negative-control run proves nothing."
  exit 1
fi
if [ "$failed" -ne 0 ]; then
  printf 'FAIL: %d of %d mutations were not caught by the check they target.\n' "$failed" "$tested"
  exit 1
fi
if [ -n "$NC_N" ]; then
  # A shard's result is an input to --aggregate, never a verdict: coverage is a property of
  # the union, so this path prints no PASS. complete=yes is written last, so a shard that
  # died mid-run leaves a manifest the aggregator refuses.
  {
    echo "shards=$NC_N"; echo "shard=$NC_I"; echo "total=$ORD"
    echo "tested=$tested"; echo "caught=$caught"; echo "failed=$failed"
    echo "ords=$TAKEN_ORDS"; echo "probed=$PROBED_IDS"; echo "skipped=$SKIPPED_IDS"
    echo "complete=yes"
  } > "$NC_MANIFEST"
  printf 'SHARD %s/%s: %d/%d mutations caught (probe ordinals %d in all); --aggregate gives the verdict.\n' \
    "$NC_I" "$NC_N" "$caught" "$tested" "$ORD"
  exit 0
fi
# --- the declaration must match what just ran ------------------------------
# The COVERED line below stays a literal on purpose: invariant 17 parses it out of this
# file, and invariant 19 reads the per-id reasons underneath it. What was missing is
# anything comparing that declaration to reality. So it drifted -- 32, 33 and 34 had
# probes while it still read "28 of 31" -- invariant 17 mirrored the stale value into
# AGENTS.md and CONTRIBUTING.md, and it then REJECTED the correct update.
#
# A STATIC count cannot close this: grepping the call sites under-reads, measured 27
# against a true 31, because the diff-based probes are nested inside functions. Only a
# run knows, and this is the moment it knows. A control that asserts its own coverage
# rather than counting it is sota-code-security rules/14 §1.
# `grep -c` prints 0 AND exits 1 on an empty input, and under `set -euo pipefail` that
# aborts the whole harness SILENTLY at this assignment -- no FAIL line, just exit 1. It hit
# main on 2026-09-23: SKIPPED_IDS is empty on every non-sweep branch, and the PR that added
# this line was sweep-shaped, so its own CI never took the empty path. `|| true` keeps the
# printed 0; the declaration check below still fails loudly on a wrong number.
derived=$(printf '%s' "$PROBED_IDS" | tr ' ' '\n' | sort -un | { grep -c . || true; })
# A DYNAMICALLY skipped invariant still counts toward the declaration -- it has a probe, it
# simply could not run on this branch (see the 11/11b/11c guard). Padding PROBED_IDS instead
# would claim it was exercised, which is the lie this harness exists to prevent.
skipped=$(printf '%s' "$SKIPPED_IDS" | tr ' ' '\n' | sort -un | { grep -c . || true; })
if [ "$skipped" -gt 0 ]; then
  printf 'NOTE: %d invariant(s) had their probes skipped on this branch:%s\n' \
    "$skipped" "$(printf '%s' "$SKIPPED_IDS" | tr ' ' '\n' | sort -un | tr '\n' ' ' | sed 's/^/ /')"
  derived=$((derived + skipped))
fi
declared=$(sed -n 's/.*COVERED:.*(\([0-9][0-9]*\) of [0-9][0-9]*).*/\1/p' "$0" | head -1)
if [ -z "$declared" ]; then
  echo "FAIL: cannot find this harness's own COVERED declaration to check against."
  exit 1
fi
if [ "$derived" -ne "$declared" ]; then
  printf 'FAIL: probes ran for %d invariants, but the COVERED line declares %d.\n' \
    "$derived" "$declared"
  echo "      Invariant 17 mirrors that line into AGENTS.md and CONTRIBUTING.md, so a"
  echo "      stale declaration reaches both front doors. Update COVERED in $0."
  exit 1
fi
printf 'PASS: %d/%d mutations caught by the intended check.\n' "$caught" "$tested"
echo "      check-invariants.sh COVERED: 1, 2, 3, 4, 6, 7, 8, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45 (42 of 45)."
echo "      NOT COVERED, and why — every remaining one needs state a worktree lacks:"
echo "        5, 9        — a version/CHANGELOG-shaped fixture (VERSION vs tag vs top entry)."
echo "        12          — mtime-based: needs a rendered asset older than its source."
echo "      verify-setup.sh: checks 1, 1b, 1c, 1d, 1e, 1f, 1g, 1h, 1i, 1j, 2, 2b, 2c, 2d, 2e, 2f, 2g, 2h, 3, 4, 6a, 6b, 7, 8, 9, 9a, 10a, 13. Checks 5"
echo "      and 11 are judgement (N/A by design) and 10b/12 need a different fixture."
