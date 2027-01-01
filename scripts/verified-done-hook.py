#!/usr/bin/env python3
"""verified-done-hook.py — refuse "done" on a changed tree until a verification command has
passed on exactly that tree. A Claude Code hook (opt-in: it is NOT in hooks/hooks.json).

WHY. The library tells the model to "claim done only with evidence" (router principle 6), and
until now nothing could make it: the README said "no mechanism forces a model to run a skill"
and an analysis read that as "the library cannot enforce anything". The host can. Claude Code
runs this script on four hook events, and a Stop hook that returns {"decision": "block"} stops
the turn from ending (code.claude.com/docs/en/hooks, verified 2026-10-02). That moves one
non-negotiable from instruction to enforcement; the rest of the library stays advisory.

WHAT IT RECORDS (an evidence ledger under .git/, never in the worktree):
  SessionStart        the tree the session began on (the baseline)
  PostToolUse  Bash   a verification command that exited 0, and the tree it ran on
  PostToolUseFailure  the same command when it failed ("Exit code N" in `error`)
WHAT IT ENFORCES, at Stop:
  tree unchanged since the session began        -> allow (a question, a read, a review)
  latest verification on the CURRENT tree passed -> allow
  otherwise                                      -> block, saying which case it is
A "tree" is the id `git write-tree` gives the whole working tree (tracked + untracked, minus
ignored) through a throwaway index, so any edit after the passing run invalidates it.

WHAT COUNTS AS VERIFICATION: a command whose command WORD matches a test/gate runner (DEFAULT_VERIFY,
or the regexes in .sota/verify-commands, one per line; `echo pytest` is not one) that is NOT piped, chained with `;`/`||`, or
backgrounded — `pytest | tail` reports tail's status (sota-shell-scripting rules/01 §3), so it
is recorded as IGNORED and named in the block reason. `cd x && pytest` counts.

IT NEVER TRAPS A SESSION: background tasks pending -> allow (the session is paused, not done);
after MAX_BLOCKS consecutive blocks on one tree -> allow with a visible systemMessage that the
turn ended UNVERIFIED (Claude Code overrides a block after 8 anyway); not a git repo, git
missing, or SOTA_VERIFIED_DONE=off -> allow. Every internal error allows and says so on
stderr: a broken gate must not brick the editor (fail-open, loudly — this is a guard, not a
security boundary; a determined model can still run a fake command matching the pattern).

Install (user or project settings.json):
  "hooks": {
    "SessionStart":       [{"hooks": [{"type": "command", "command": "python3 /ABS/PATH/scripts/verified-done-hook.py"}]}],
    "PostToolUse":        [{"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 /ABS/PATH/scripts/verified-done-hook.py"}]}],
    "PostToolUseFailure": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 /ABS/PATH/scripts/verified-done-hook.py"}]}],
    "Stop":               [{"hooks": [{"type": "command", "command": "python3 /ABS/PATH/scripts/verified-done-hook.py"}]}]
  }
Self-test: python3 scripts/verified-done-hook.py --self-test
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

MAX_BLOCKS = int(os.environ.get("SOTA_VERIFIED_DONE_MAX_BLOCKS", "3"))
DEFAULT_VERIFY = [
    r"(^|/)check-invariants\.sh\b", r"\bpre-commit run\b",
    r"\bpytest\b", r"\bpython3? -m (pytest|unittest)\b", r"\b(tox|nox)\b",
    r"\b(npm|pnpm|yarn|bun)( run)? test\b", r"\bvitest\b", r"\bjest\b",
    r"\bcargo (test|nextest)\b", r"\bgo test\b", r"\bdotnet test\b",
    r"\bmake (test|check)\b", r"\bjust test\b", r"\bctest\b",
    r"\bmvn\b.*\b(test|verify)\b", r"\bgradlew?\b.*\b(test|check)\b",
    r"\b(rspec|phpunit|pest)\b", r"\bbundle exec (rspec|rake)\b",
]
# pipe, ;, ||, or a backgrounding & — not the & of a redirect (2>&1, &>), which keeps the
# verifier's own exit status
UNSAFE = re.compile(r"(?<![|])\|(?![|])|;|\|\||(?<![&>])&(?![&>])")


# `git add` starts programs the repository's own .git names: a file monitor, a hook run after the
# index is written, a filter, and a submodule's filter while git looks for edits inside it. A clone
# brings none of these, an unpacked archive can. core.fsmonitor alone was the planned fix and left
# three of the four running (2027-01-01). The other two: without_repo_filters(), submodules().
NO_REPO_PROGRAMS = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull)


def git(cwd, *args, env=None):
    return subprocess.run(["git", *NO_REPO_PROGRAMS, "-C", cwd, *args], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, env=env, timeout=60)


def without_repo_filters(cwd, env):
    """env, plus empty clean/process commands for each filter the REPOSITORY's config defines. The
    user's own filters (global or system, e.g. Git LFS) keep working. Passed as GIT_CONFIG_COUNT
    because a filter's name may hold `=`, which `-c` would split on (git 2.31 or later reads it)."""
    out = git(cwd, "config", "--show-scope", "--name-only", "-z", "--get-regexp", r"^filter\..*\.(clean|process)$").stdout
    parts = out.split("\0")
    names = {key.rpartition(".")[0] for scope, key in zip(parts[::2], parts[1::2]) if scope in ("local", "worktree")}
    env = dict(env)
    n = int(env.get("GIT_CONFIG_COUNT") or 0)
    for name in sorted(names):
        for var, value in (("clean", ""), ("process", ""), ("required", "false")):
            env["GIT_CONFIG_KEY_%d" % n], env["GIT_CONFIG_VALUE_%d" % n] = "%s.%s" % (name, var), value
            n += 1
    env["GIT_CONFIG_COUNT"] = str(n)
    return env


def submodules(top, env):
    """(path, commit) of each checked-out submodule. `git add` looks for edits inside one, which runs
    that submodule's own filters, and no setting stops it (diff.ignoreSubmodules is not read). A tree
    holds only a submodule's commit, so the caller leaves these out of `git add` and records that."""
    out = []
    for entry in git(top, "ls-files", "-s", "-z", env=env).stdout.split("\0"):
        meta, _, path = entry.partition("\t")
        if meta.startswith("160000 ") and os.path.lexists(os.path.join(top, path, ".git")):
            head = git(os.path.join(top, path), "rev-parse", "--verify", "-q", "HEAD")
            out.append((path, head.stdout.strip() if head.returncode == 0 else meta.split()[1]))
    return sorted(set(out))


def seed_index(real, idx):
    """copy2, NOT copyfile: git trusts an entry's cached stat only when the file is older than
    the INDEX FILE's mtime ("racy git"). copyfile gives the copy a fresh mtime, so a same-size
    edit landing in the same second as the last index write was not rehashed and the OLD tree
    id came back — a false allow on an unverified edit. Found as a 5-in-12 flaky self-test
    (2026-10-02); the self-test now asserts this invariant directly, which a timing case could
    catch only 6-7 times in 20."""
    shutil.copy2(real, idx)


def tree_id(cwd):
    """The id of the whole working tree as git would commit it, via a throwaway index."""
    gd = git(cwd, "rev-parse", "--absolute-git-dir")
    if gd.returncode != 0:
        return None, None
    gitdir = gd.stdout.strip()
    top = git(cwd, "rev-parse", "--show-toplevel").stdout.rstrip("\n")
    if not top:                                  # inside .git, or a bare repository: no working tree
        return gitdir, None
    tmp = tempfile.mkdtemp(prefix="sota-vd-")
    try:
        idx = os.path.join(tmp, "index")
        real = os.path.join(gitdir, "index")
        if os.path.exists(real):
            seed_index(real, idx)
        env = without_repo_filters(cwd, dict(os.environ, GIT_INDEX_FILE=idx))
        subs = submodules(top, env)
        skip = [":(top,exclude,literal)" + path for path, _ in subs]
        if git(top, "add", "-A", "--", ":/", *skip, env=env).returncode != 0:
            return gitdir, None
        pins = [a for path, commit in subs for a in ("--cacheinfo", "160000,%s,%s" % (commit, path))]
        if pins and git(top, "update-index", *pins, env=env).returncode != 0:
            return gitdir, None
        wt = git(top, "write-tree", env=env)
        return gitdir, (wt.stdout.strip() if wt.returncode == 0 else None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def ledger_path(gitdir, session):
    key = hashlib.sha256((session or "no-session").encode()).hexdigest()[:16]
    d = os.path.join(gitdir, "sota-verified-done")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, key + ".json")


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)                       # atomic: a crashed write leaves the old ledger


def verify_patterns(cwd):
    extra = os.path.join(cwd, ".sota", "verify-commands")
    out = [re.compile(p) for p in DEFAULT_VERIFY]
    if os.path.exists(extra):
        with open(extra, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                try:
                    out.append(re.compile(line))
                except re.error as e:   # one bad line must not drop the defaults with it
                    sys.stderr.write("verified-done-hook: %s line %d is not a regex, skipped: %s\n" % (extra, n, e))
    return out


# Words that run the next word as the command: `uv run pytest`, `FOO=1 pytest`, `time make test`.
LEAD = re.compile(r"\s*(?:(?:[A-Za-z_][A-Za-z0-9_]*=\S*|env|time|command|exec|nice|sudo|npx|bunx"
                  r"|(?:uv|poetry|pipenv|hatch|pdm|rye|bundle|pnpm|yarn)\s+(?:run|exec))\s+)*")


def runs_verifier(segment, pats):
    """True when a verifier pattern matches in the segment's command word, not in an argument of
    some other command. Until 2026-12-18 a match anywhere counted, so `echo pytest`,
    `git log --grep pytest` and `true # pytest` each recorded a passing run (external review of
    v1.68.2, F-10, reproduced)."""
    start = LEAD.match(segment).end()
    rest = segment[start:]
    word = len(rest.split(None, 1)[0]) if rest.strip() else 0
    for p in pats:
        m = p.search(rest)
        if m and m.start() < word:
            return True
    return False


def classify(cmd, cwd):
    """'verify' | 'ignored' (a verifier, but its exit status is not its own) | None."""
    pats = verify_patterns(cwd)
    if not any(runs_verifier(seg, pats) for seg in re.split(r"&&|\|\||;|\||\n|&", cmd)):
        return None
    return "ignored" if UNSAFE.search(cmd) else "verify"


def emit(obj):
    if obj:
        sys.stdout.write(json.dumps(obj))


def handle(ev):
    if os.environ.get("SOTA_VERIFIED_DONE", "").lower() == "off":
        return None
    cwd = ev.get("cwd") or os.getcwd()
    name = ev.get("hook_event_name", "")
    gitdir, tree = tree_id(cwd)
    if not gitdir or not tree:
        return None                              # not a repo / git missing: nothing to judge
    path = ledger_path(gitdir, ev.get("session_id"))
    led = load(path)
    led.setdefault("baseline", tree)             # lazy baseline if SessionStart was missed

    if name == "SessionStart":
        led["baseline"] = tree
    elif name in ("PostToolUse", "PostToolUseFailure") and ev.get("tool_name") == "Bash":
        cmd = (ev.get("tool_input") or {}).get("command", "")
        kind = classify(cmd, cwd)
        if kind:
            ok = name == "PostToolUse"
            led["last"] = {"tree": tree, "ok": ok, "kind": kind, "cmd": cmd[:200]}
            if kind == "verify":
                led.setdefault("runs", []).append({"tree": tree, "ok": ok, "cmd": cmd[:200]})
                led["runs"] = led["runs"][-50:]
    elif name == "Stop":
        save(path, led)
        return stop_verdict(ev, led, tree, path)
    save(path, led)
    return None


def stop_verdict(ev, led, tree, path):
    if ev.get("background_tasks"):
        return None                              # paused waiting on work, not done
    if tree == led.get("baseline"):
        led["blocks"] = 0; save(path, led)
        return None
    runs = [r for r in led.get("runs", []) if r["tree"] == tree]
    if runs and runs[-1]["ok"]:
        led["blocks"] = 0; save(path, led)
        return None
    blocks = led.get("blocks", 0) + 1 if led.get("blocked_tree") == tree else 1
    led["blocks"], led["blocked_tree"] = blocks, tree
    save(path, led)
    if blocks > MAX_BLOCKS:
        return {"systemMessage": "verified-done: ending UNVERIFIED after %d blocks — the tree "
                "changed and no verification command passed on it." % MAX_BLOCKS}
    if runs:
        why = "the last verification on this tree FAILED (%s)" % runs[-1]["cmd"]
    elif led.get("last", {}).get("kind") == "ignored" and led["last"]["tree"] == tree:
        why = ("`%s` was not counted: it is piped, chained with ; or ||, or backgrounded, so its "
               "exit status is not the verifier's. Run it alone" % led["last"]["cmd"])
    elif led.get("runs"):
        why = "files changed after the last passing verification"
    else:
        why = "the tree changed this session and no verification command has run"
    return {"decision": "block",
            "reason": "verified-done: %s. Run the project's tests or gates on the current tree "
                      "(unpiped) and report the result, or say plainly that it is unverified and "
                      "why. (%d/%d)" % (why, blocks, MAX_BLOCKS)}


def main():
    if sys.argv[1:] == ["--self-test"]:
        return self_test()
    try:
        ev = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        emit(handle(ev))
    except Exception as e:                       # fail open, loudly: never brick the session
        sys.stderr.write("verified-done-hook: internal error, allowing: %r\n" % (e,))
    return 0


def repo_programs_case():
    """A repository's own .git may name programs that `git add` starts (an unpacked archive carries
    .git; a clone does not). Plants all four kinds, proves plain git runs each, then that the hook
    runs none. Without the plain-git control, a plant that never fires would pass."""
    top = tempfile.mkdtemp(prefix="sota-vd-prog-")
    try:
        repo, sub = os.path.join(top, "r"), os.path.join(top, "r", "sm")
        def run(cwd, *a, **env):
            subprocess.run(["git", "-C", cwd, "-c", "protocol.file.allow=always", "-c", "user.name=t",
                            "-c", "user.email=t@t", *a], capture_output=True, check=True,
                           stdin=subprocess.DEVNULL, env=dict(os.environ, **env))
        def write(path, text):
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        def plant(name):
            path = os.path.join(top, name + ".sh")
            write(path, '#!/bin/sh\n: > "%s"\ncat\n' % os.path.join(top, name + ".ran"))
            os.chmod(path, 0o700)
            return path
        def ran():
            got = {n for n in names if os.path.exists(os.path.join(top, n + ".ran"))}
            for n in got:
                os.remove(os.path.join(top, n + ".ran"))
            return got
        names = {"fsmonitor", "filter", "hook", "subfilter"}
        origin = os.path.join(top, "origin")
        for d, attrs in ((origin, "*.txt filter=sub\n"), (repo, "*.txt filter=a=b\n*.md filter=mine\n")):
            os.mkdir(d)
            run(d, "init", "-q")
            write(os.path.join(d, ".gitattributes"), attrs)
            write(os.path.join(d, "f.txt"), "1\n"); write(os.path.join(d, "g.md"), "1\n")
            run(d, "add", "-A"); run(d, "commit", "-qm", "init")
        run(repo, "submodule", "add", "-q", origin, "sm"); run(repo, "commit", "-qm", "sub")
        run(repo, "config", "core.fsmonitor", plant("fsmonitor"))
        for d, name, n in ((repo, "a=b", "filter"), (sub, "sub", "subfilter")):
            run(d, "config", "filter.%s.clean" % name, plant(n)); run(d, "config", "filter.%s.required" % name, "true")
        shutil.copy(plant("hook"), os.path.join(repo, ".git", "hooks", "post-index-change"))
        def edit(text):
            write(os.path.join(repo, "f.txt"), text)
            write(os.path.join(sub, "f.txt"), "2\n")   # same size: git must read it, so its filter runs
        os.mkdir(os.path.join(repo, "d"))
        edit("22\n"); ran()
        idx = os.path.join(top, "index")
        seed_index(os.path.join(repo, ".git", "index"), idx)
        run(repo, "add", "-A", GIT_INDEX_FILE=idx)
        control = ran()
        first = tree_id(repo)[1]
        got = ran()                              # before the commit below, which starts the plant itself
        run(sub, "commit", "-q", "--allow-empty", "-m", "moved")
        ran()
        moved = tree_id(repo)[1]
        edit("333\n")
        second = tree_id(os.path.join(repo, "d"))[1]    # from a subfolder: the whole tree counts
        got |= ran()
        # the user's own filter, as Git LFS installs it: global scope, and it must still run
        write(os.path.join(top, "global"), '[filter "mine"]\n\tclean = "%s"\n' % plant("mine"))
        write(os.path.join(repo, "g.md"), "22\n")
        before = os.environ.get("GIT_CONFIG_GLOBAL")
        os.environ["GIT_CONFIG_GLOBAL"] = os.path.join(top, "global")
        try:
            tree_id(repo)
        finally:
            if before is None:
                del os.environ["GIT_CONFIG_GLOBAL"]
            else:
                os.environ["GIT_CONFIG_GLOBAL"] = before
        bad = 0
        for label, ok in (("control: plain `git add` starts every planted program %s" % sorted(control), control == names),
                          ("the hook starts none of them %s" % sorted(got), not got),
                          ("and it still sees an edit to the filtered file", moved and second and moved != second),
                          ("and a submodule moved to another commit", moved and moved != first),
                          ("the user's own global filter still runs", os.path.exists(os.path.join(top, "mine.ran")))):
            bad += not ok
            print("  [%s] %s" % ("ok" if ok else "FAIL", label))
        return bad
    finally:
        shutil.rmtree(top, ignore_errors=True)


def self_test():
    """Each case is a known-good or known-bad session; a gate that never blocks fails here."""
    tmp = tempfile.mkdtemp(prefix="sota-vd-test-")
    fails = 0
    try:
        sh = lambda *a: subprocess.run(a, cwd=tmp, capture_output=True, check=True)
        sh("git", "init", "-q"); sh("git", "config", "user.email", "t@t"); sh("git", "config", "user.name", "t")
        open(os.path.join(tmp, "a.txt"), "w").write("1\n")
        sh("git", "add", "-A"); sh("git", "commit", "-qm", "init")
        def ev(name, **kw):
            return dict({"hook_event_name": name, "cwd": tmp, "session_id": "self-test"}, **kw)
        def bash(cmd, ok=True):
            return ev("PostToolUse" if ok else "PostToolUseFailure", tool_name="Bash",
                      tool_input={"command": cmd})
        def edit(text):
            open(os.path.join(tmp, "a.txt"), "w").write(text)
        def check(label, got, want):
            nonlocal fails
            v = "block" if got and got.get("decision") == "block" else \
                ("unverified" if got and "systemMessage" in got else "allow")
            ok = v == want
            fails += not ok
            print("  [%s] %s: %s%s" % ("ok" if ok else "FAIL", label, v, "" if ok else " (want %s)" % want))
        handle(ev("SessionStart"))
        check("no change -> allow", handle(ev("Stop")), "allow")
        edit("2\n")
        check("changed, nothing run -> block", handle(ev("Stop")), "block")
        handle(bash("pytest -q | tail -3"))
        r = handle(ev("Stop"))
        check("piped verifier is not evidence -> block", r, "block")
        check("  ...and the reason names the pipe", {"decision": "block"} if r and "piped" in r["reason"] else None, "block")
        handle(bash("pytest -q", ok=False))
        check("failing verifier -> block", handle(ev("Stop")), "block")
        handle(bash("cd sub && pytest -q 2>&1"))
        check("passing verifier on this tree (2>&1 keeps its status) -> allow", handle(ev("Stop")), "allow")
        edit("3\n")
        check("edit after the passing run -> block", handle(ev("Stop")), "block")
        handle(bash("ls -la"))
        check("non-verifier command is not evidence -> block", handle(ev("Stop")), "block")
        # Racy git: a same-size edit in the same second must still change the tree id. Ten
        # pass-then-edit cycles make a regression to an mtime-losing index copy fail instead of
        # flaking (old shutil.copyfile: 5 of 12 before this case; see the measurement below).
        missed = 0
        for i in range(10):
            handle(bash("pytest -q"))
            # the real trigger: something (here `git status`) rewrites the index, caching this
            # second's stat, and a same-size edit lands in that same second
            subprocess.run(["git", "status", "--porcelain"], cwd=tmp, capture_output=True)
            edit("%s\n" % "abcdefghij"[i])         # 2 bytes, same size; never the baseline "1\n"
            missed += handle(ev("Stop")) is None
        check("same-size edit after a passing run, x10 -> every one blocks",
              {"decision": "block"} if missed == 0 else None, "block")
        seeded = os.path.join(tempfile.mkdtemp(prefix="sota-vd-idx-"), "index")
        real = os.path.join(tmp, ".git", "index")
        seed_index(real, seeded)
        same = os.stat(seeded).st_mtime_ns == os.stat(real).st_mtime_ns
        check("seeded index keeps the real index's mtime (git's racy-clean guard)",
              {"decision": "block"} if same else None, "block")
        shutil.rmtree(os.path.dirname(seeded), ignore_errors=True)
        check("background task pending -> allow", handle(ev("Stop", background_tasks=[{"id": "x"}])), "allow")
        for _ in range(MAX_BLOCKS):
            handle(ev("Stop"))
        check("after MAX_BLOCKS -> ends with a visible UNVERIFIED message", handle(ev("Stop")), "unverified")
        os.environ["SOTA_VERIFIED_DONE"] = "off"
        check("SOTA_VERIFIED_DONE=off -> allow", handle(ev("Stop")), "allow")
        del os.environ["SOTA_VERIFIED_DONE"]
        nongit = tempfile.mkdtemp(prefix="sota-vd-nongit-")
        check("not a git repo -> allow", handle({"hook_event_name": "Stop", "cwd": nongit}), "allow")
        shutil.rmtree(nongit, ignore_errors=True)
        dirty = git(tmp, "status", "--porcelain").stdout
        check("ledger lives outside the worktree", None if "sota" not in dirty else {"decision": "block"}, "allow")
        fails += repo_programs_case()
        # F-10 (external review of v1.68.2): a verifier named as an argument is not a verification run.
        for cmd, want in (("echo pytest", None), ("git log --grep pytest", None), ("true # pytest", None),
                          ("cat pytest.ini", None), ("pytest -q", "verify"), ("cd sub && pytest", "verify"),
                          ("uv run pytest -x", "verify"), ("FOO=1 python3 -m pytest", "verify"),
                          ("./scripts/check-invariants.sh", "verify"), ("pytest | tail -1", "ignored")):
            got = classify(cmd, tmp)
            fails += got != want
            print("  [%s] classify %r: %s%s" % ("ok" if got == want else "FAIL", cmd, got,
                                                "" if got == want else " (want %s)" % want))
        os.makedirs(os.path.join(tmp, ".sota"), exist_ok=True)
        with open(os.path.join(tmp, ".sota", "verify-commands"), "w", encoding="utf-8") as f:
            f.write("([unclosed\n\\bmycheck\\b\n")
        got = (classify("pytest", tmp), classify("mycheck --all", tmp))
        fails += got != ("verify", "verify")
        print("  [%s] a bad .sota/verify-commands line keeps the defaults and the good lines: %s"
              % ("ok" if got == ("verify", "verify") else "FAIL", got))
        os.remove(os.path.join(tmp, ".sota", "verify-commands"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("SELF-TEST %s (%d failure(s))" % ("PASS" if not fails else "FAIL", fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
