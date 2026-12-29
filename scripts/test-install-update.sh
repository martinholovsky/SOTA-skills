#!/usr/bin/env bash
#
# test-install-update.sh — `install.sh --update` shows what an update changes, asks before it takes
# changed hooks or scripts, and moves to exactly the commit it showed. Nothing tested the update
# path before 2026-12-27.
#
# Each case is a clone of a throwaway origin, updated in a throwaway HOME, never the caller's.
#
# Usage: scripts/test-install-update.sh [--installer PATH]
#   --installer  the install.sh to test (default: the one beside this script). The rest of the
#                fixture comes from this script's checkout.
# Exit: 0 every case passed; 1 a case failed; 2 usage, or a tool the cases need is missing.
# Portable to macOS bash 3.2.
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
INSTALLER="$HERE/install.sh"
while [ $# -gt 0 ]; do
  case "$1" in
    --installer) [ $# -ge 2 ] || { echo "usage: $0 [--installer PATH]" >&2; exit 2; }; INSTALLER="$2"; shift 2 ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "usage: $0 [--installer PATH]" >&2; exit 2 ;;
  esac
done
[ -f "$INSTALLER" ] || { echo "no installer at $INSTALLER" >&2; exit 2; }
for t in git python3; do
  command -v "$t" >/dev/null 2>&1 || { echo "$t is needed" >&2; exit 2; }
done

WORK="$(mktemp -d)"
trap 'rm -rf -- "$WORK"' EXIT
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@localhost GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@localhost
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
pass=0 fail=0

# --- the origins: `code` changes a script, `text` only a skill ---------------------------------
seed="$WORK/seed"
mkdir -p "$seed/scripts" "$seed/skills/sota" "$seed/hooks"
cp "$HERE"/*.sh "$HERE"/*.py "$seed/scripts/"
cp "$INSTALLER" "$seed/scripts/install.sh"
cp "$HERE/../skills/sota/SKILL.md" "$seed/skills/sota/"
printf '1.0.0\n' >"$seed/VERSION"; printf 'one\n' >"$seed/notes.txt"; printf '#!/bin/sh\n' >"$seed/scripts/a-hook.sh"
git -C "$seed" init -q -b main
git -C "$seed" add -A
git -C "$seed" commit -q -m one
git clone -q --bare "$seed" "$WORK/text.git"
git clone -q --bare "$seed" "$WORK/code.git"

fixture() { git clone -q "$WORK/$2.git" "$WORK/$1"; mkdir -p "$WORK/$1.home/.claude"; }
for c in yes notty agent decline accept moved dirty ahead pinned; do fixture "$c" code; done
for c in quiet level; do fixture "$c" text; done
git -C "$WORK/pinned" checkout -q --detach
printf 'mine\n' >"$WORK/dirty/notes.txt"
git -C "$WORK/ahead" commit -q --allow-empty -m mine

publish() {  # $1 origin, $2 file to change, $3 version
  local w="$WORK/publish.$1"
  [ -d "$w" ] || git clone -q "$WORK/$1.git" "$w"
  printf '# %s\n' "$3" >>"$w/$2"; printf '%s\n' "$3" >"$w/VERSION"
  git -C "$w" commit -q -am "$3"
  git -C "$w" push -q origin main
}
START="$(git -C "$seed" rev-parse HEAD)"
publish code scripts/a-hook.sh 1.1.0
SHOWN="$(git -C "$WORK/code.git" rev-parse main)"
publish text skills/sota/SKILL.md 1.1.0
TEXT="$(git -C "$WORK/text.git" rev-parse main)"
git -C "$WORK/level" pull -q --ff-only

# `moved` has its own origin, which gains a commit the moment the installer's fetch is over.
cp -R "$WORK/code.git" "$WORK/race.git"
git -C "$WORK/moved" remote set-url origin "$WORK/race.git"
publish race scripts/a-hook.sh 1.2.0
NEWER="$(git -C "$WORK/race.git" rev-parse main)"
git -C "$WORK/race.git" update-ref refs/heads/main "$SHOWN"
real_git="$(command -v git)"; mkdir "$WORK/shim"
cat >"$WORK/shim/git" <<SHIM
#!/bin/sh
"$real_git" "\$@"; rc=\$?
case " \$* " in *" fetch "*) "$real_git" -C "$WORK/race.git" update-ref refs/heads/main "$NEWER" ;; esac
exit "\$rc"
SHIM
chmod +x "$WORK/shim/git"

FLAGS=(--update --target claude --no-routing --no-mcp --no-statusline --no-verify --no-color)
plain() {  # $1 case, $2 extra PATH directory or "", then more flags; no terminal
  local c="$1" extra="$2" rc=0; shift 2
  env PATH="${extra:+$extra:}$PATH" HOME="$WORK/$c.home" CLAUDE_CONFIG_DIR="$WORK/$c.home/.claude" \
    bash "$WORK/$c/scripts/install.sh" "${FLAGS[@]}" "$@" </dev/null >"$WORK/$c.log" 2>&1 || rc=$?
  printf '%s' "$rc" >"$WORK/$c.rc"
}
typed() {  # $1 case, $2 the answer to every question; on a real terminal (a pty)
  local c="$1"
  env HOME="$WORK/$c.home" CLAUDE_CONFIG_DIR="$WORK/$c.home/.claude" \
    python3 - "$WORK/$c.log" "$WORK/$c.rc" "$2" bash "$WORK/$c/scripts/install.sh" "${FLAGS[@]}" <<'PY'
import os, pty, select, signal, sys, time
log, rcfile, answer, *cmd = sys.argv[1:]
pid, fd = pty.fork()
if pid == 0:
    os.execvp(cmd[0], cmd)
out, answered, end, status = b"", 0, time.monotonic() + 90, None
while time.monotonic() < end:
    if select.select([fd], [], [], 0.5)[0]:
        try:
            data = os.read(fd, 65536)
        except OSError:      # Linux: the child closed the terminal
            data = b""
        if not data:
            status = os.waitpid(pid, 0)[1]
            break
        out += data
        while out.count(b"[Y/n] ") + out.count(b"[y/N] ") > answered:
            os.write(fd, answer.encode() + b"\n")
            answered += 1
if status is None:
    os.kill(pid, signal.SIGKILL)
    os.waitpid(pid, 0)
with open(log, "wb") as f:
    f.write(out)
with open(rcfile, "w", encoding="utf-8") as f:
    f.write("timeout" if status is None else str(os.waitstatus_to_exitcode(status)))
PY
}

by_agent() {  # $1 case; what an agent runs: update.sh, no terminal, no --yes, no --no-statusline
  local c="$1" rc=0
  env HOME="$WORK/$c.home" CLAUDE_CONFIG_DIR="$WORK/$c.home/.claude" SOTA_CLAUDE_CODE=1 \
    bash "$WORK/$c/scripts/update.sh" --no-color --no-mcp </dev/null >"$WORK/$c.log" 2>&1 || rc=$?
  printf '%s' "$rc" >"$WORK/$c.rc"
}

# The clones share only read-only origins, so the cases run at the same time.
plain yes "" --yes &
plain notty "" &
plain moved "$WORK/shim" --yes &
by_agent agent &
plain dirty "" --yes &
plain ahead "" --yes &
plain pinned "" --yes &
plain level "" --yes &
typed decline n &
typed accept y &
typed quiet n &
wait

check() {  # $1 description, then the assertion as a command
  local d="$1"; shift
  if "$@"; then pass=$((pass + 1)); printf 'ok    %s\n' "$d"
  else fail=$((fail + 1)); printf 'FAIL  %s\n' "$d"; fi
}
at() { [ "$(git -C "$WORK/$1" rev-parse HEAD)" = "$2" ]; }
said() { grep -qF -- "$2" "$WORK/$1.log"; }
not() { ! "$@"; }
rc() { [ "$(cat "$WORK/$1.rc")" = "$2" ]; }
before() {  # $1 case, $2 and $3 fixed strings: the first $2 comes before the first $3
  local a b
  a="$(grep -nF -m1 -- "$2" "$WORK/$1.log" | cut -d: -f1 || true)"
  b="$(grep -nF -m1 -- "$3" "$WORK/$1.log" | cut -d: -f1 || true)"
  [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ]
}

ASK="Take this update?"
RUNS="this update changes 1 hook or script file(s)"
check "--yes: takes the update"                                at yes "$SHOWN"
check "--yes: reports the changed script before moving"        before yes "$RUNS" "Fast-forward"
check "--yes: shows both versions"                             said yes "version 1.0.0 → 1.1.0"
check "--yes: asks nothing"                                    not said yes "$ASK"
check "no terminal: takes the update"                          at notty "$SHOWN"
check "no terminal: reports the changed script before moving"   before notty "$RUNS" "Fast-forward"
check "answer no: asked"                                       said decline "$ASK"
check "answer no: the checkout did not move"                   at decline "$START"
check "answer no: says so and exits 0"                         said decline "nothing was changed"
check "answer no: exit status"                                 rc decline 0
check "answer yes: asked"                                      said accept "$ASK"
check "answer yes: takes the update"                           at accept "$SHOWN"
check "only skill text changed: not asked"                     not said quiet "$ASK"
check "only skill text changed: takes the update"              at quiet "$TEXT"
check "only skill text changed: counts it"                     said quiet "skills: 1 file(s) changed"
check "a commit published after the fetch is not taken"        at moved "$SHOWN"
check "the control for the case above: it was published"       [ "$(git -C "$WORK/race.git" rev-parse main)" = "$NEWER" ]
check "local edit: takes the update"                           at dirty "$SHOWN"
check "local edit: is still there"                             [ "$(cat "$WORK/dirty/notes.txt")" = mine ]
check "own commits: refuses"                                   rc ahead 1
check "own commits: names no changes to approve"               not said ahead "incoming:"
check "pinned: refuses"                                        rc pinned 1
check "pinned: the checkout did not move"                      at pinned "$START"
check "nothing new: exits 0 and lists nothing"                 rc level 0
check "nothing new: lists nothing"                             not said level "incoming:"
# An agent's update ends with what it could not ask, so the agent can pass it on (2026-12-29).
if command -v jq >/dev/null 2>&1; then
  check "an agent runs update.sh: takes the update"              at agent "$SHOWN"
  check "an agent runs update.sh: exits 0"                       rc agent 0
  check "an agent runs update.sh: the status line and its command are named" said agent '/scripts/install.sh" --statusline'
  check "an agent runs update.sh: they come after the last check" before agent "Reachability" "Needs your decision"
fi

if [ "$fail" -gt 0 ]; then
  for c in yes notty agent decline accept quiet moved dirty ahead pinned level; do
    printf '\n--- %s (exit %s)\n' "$c" "$(cat "$WORK/$c.rc" 2>/dev/null || echo none)"; head -40 "$WORK/$c.log" 2>/dev/null || true
  done
fi
printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
