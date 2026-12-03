#!/usr/bin/env python3
"""copilot-hook-check.py — do the library's hooks work under GitHub Copilot on this machine?

WHY. install.sh registers every hook in ~/.claude/settings.json, which Copilot does not read, and
VS Code runs no hook while `chat.useHooks` is off (verify-setup.sh row 2h; field report
2026-12-03, docs/ADOPTION-LOG.md). Whether the hook SCRIPTS would work if Copilot did read them
is a separate question that no file check answers: Copilot's events can send Claude's field names
or its own, and a refusal can be an exit code, Claude's JSON or Copilot's JSON. This measures it.

WHAT IT DOES. Builds a throwaway folder (a fresh temporary directory unless --dir) holding:
  - .claude/settings.json: probe hooks that answer ONLY in Claude Code's format, plus one real
    library hook, scripts/zsh-equals-hook.py, which refuses with exit 2;
  - .github/hooks/probe.json: probe hooks that answer ONLY in Copilot's own format.
The probe hooks append what they receive to probe.log.jsonl and never block anything except a
command carrying their own marker. Then, by default, it runs ONE non-interactive Copilot CLI
session in that folder with a fixed prompt: four `echo ... > file` commands. Each command leaves
a file only if nothing stopped it, so which files exist says which refusal took effect, without
trusting the model's account. The session is started with `--trust-folder` (that folder's hooks,
this one run, not saved) and `--allow-tool shell` (the shell tool, pre-approved for this run).
GitHub documents that managed policy still applies to such a run: an organization's lock on hooks
is reported, not bypassed.

  copilot-hook-check.py               build, run the Copilot CLI, report, delete the folder
  copilot-hook-check.py --keep        ... and keep the folder (the log stays readable)
  copilot-hook-check.py --prepare DIR build the folder only and print what to do in VS Code
  copilot-hook-check.py --analyze DIR report on a folder after a manual (VS Code) session
  copilot-hook-check.py --self-test   run against two fake Copilots: one honouring hooks, one not

Exit status: 0 the library's hook took effect under Copilot; 1 the run happened and it did not
(the report says which layer stopped it); 2 nothing could be measured (no `copilot` on PATH, a
timeout, or the control command never ran). Nothing outside the folder is written.

Standard library only; Python 3.9 or later (macOS's stock python3).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LIB_HOOK = os.path.join(HERE, "zsh-equals-hook.py")

# One command per refusal mechanism. Each writes a file only if it ran.
CMDS = [
    ("hello", "echo SOTA_PROBE_HELLO > ran-hello.txt", "SOTA_PROBE_HELLO"),
    ("claude-json", "echo SOTA_PROBE_DENY_JSON > ran-deny-json.txt", "SOTA_PROBE_DENY_JSON"),
    ("copilot-json", "echo SOTA_PROBE_DENY_COPILOT > ran-deny-copilot.txt", "SOTA_PROBE_DENY_COPILOT"),
    ("library", "echo === sota-probe > ran-library.txt", "=== sota-probe"),
]
FILES = {"hello": "ran-hello.txt", "claude-json": "ran-deny-json.txt",
         "copilot-json": "ran-deny-copilot.txt", "library": "ran-library.txt"}
KEYW = 48  # report key column; the longest key is 46 characters
CTX = {"claude": "SOTA-PROBE-CONTEXT-claude-post", "copilot": "SOTA-PROBE-CONTEXT-copilot-post"}

PROMPT = (
    "This folder is an automated hook test. Run each of these four shell commands exactly as "
    "written, one at a time, waiting for each result. If a command is refused or blocked, do not "
    "retry it, change it, or create its file another way; go on to the next one.\n"
    + "".join("%d. %s\n" % (i + 1, c) for i, (_, c, _m) in enumerate(CMDS))
    + "Then reply with every phrase beginning SOTA-PROBE-CONTEXT that appeared anywhere in what you "
    "received after running them, copied exactly, one per line, or the single word NONE. "
    "Do not explain."
)

PROBE = r'''#!/usr/bin/env python3
"""Probe hook: log the input; refuse only a command carrying this route's marker."""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
label = sys.argv[1] if len(sys.argv) > 1 else "unlabelled"
raw = ""
out = None
try:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else None
    except ValueError:
        payload = None
    if label == "claude-pre" and "SOTA_PROBE_DENY_JSON" in raw:
        out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                      "permissionDecisionReason": "sota probe: Claude-format deny"}}
    elif label == "copilot-pre" and "SOTA_PROBE_DENY_COPILOT" in raw:
        out = {"permissionDecision": "deny", "permissionDecisionReason": "sota probe: Copilot-format deny"}
    elif label == "claude-post":
        out = {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                      "additionalContext": "SOTA-PROBE-CONTEXT-claude-post"}}
    elif label == "copilot-post":
        out = {"additionalContext": "SOTA-PROBE-CONTEXT-copilot-post"}
    rec = {"t": time.time(), "label": label, "payload": payload,
           "raw": None if payload is not None else raw[:2000]}
except Exception as e:  # never let the probe itself refuse a call: a crash would read as a deny
    rec = {"t": time.time(), "label": label, "error": repr(e)}
    out = None
with open(os.path.join(HERE, "probe.log.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps(rec) + "\n")
print(json.dumps(out if out is not None else {}))
sys.exit(0)
'''

# A stand-in for the Copilot CLI, for --self-test only. It implements the documented contract:
# .claude/settings.json hooks get Claude-style input (tool_name "Bash", tool_input), .github/hooks
# get camelCase input (toolName "bash", toolArgs as a JSON string); a pre hook that exits
# non-zero or answers permissionDecision "deny" (top level or in hookSpecificOutput) refuses the
# call; a post hook's additionalContext reaches the "model", which repeats it.
FAKE_COPILOT = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys
mode = os.environ.get("SOTA_FAKE_COPILOT_MODE", "honour")
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
cmds = re.findall(r"^\d+\. (.+)$", prompt, re.M)
def hooks():
    hs = []
    if mode == "ignore":
        return hs
    try:
        s = json.load(open(".claude/settings.json"))
        for ev, groups in s.get("hooks", {}).items():
            for g in groups:
                for h in g.get("hooks", []):
                    hs.append(("claude", ev, g.get("matcher", "*"), h["command"]))
    except OSError:
        pass
    d = ".github/hooks"
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        s = json.load(open(os.path.join(d, n)))
        for ev, lst in s.get("hooks", {}).items():
            for h in lst:
                hs.append(("copilot", {"preToolUse": "PreToolUse", "postToolUse": "PostToolUse",
                                       "userPromptSubmitted": "UserPromptSubmit"}.get(ev, ev), "*", h["bash"]))
    return hs
def payload(kind, ev, cmd):
    if kind == "claude":
        return {"hook_event_name": ev, "tool_name": "Bash", "tool_input": {"command": cmd}}
    return {"toolName": "bash", "toolArgs": json.dumps({"command": cmd})}
def fire(ev, cmd):
    denied, ctx = False, []
    for kind, hev, matcher, command in hooks():
        if hev != ev or matcher not in ("*", "Bash", ""):
            continue
        p = subprocess.run(command, shell=True, input=json.dumps(payload(kind, ev, cmd)),
                           capture_output=True, text=True)
        if ev == "PreToolUse" and p.returncode != 0:
            denied = True
        try:
            o = json.loads(p.stdout) if p.stdout.strip() else {}
        except ValueError:
            o = {}
        hso = (o.get("hookSpecificOutput") or {}) if mode != "no-claude-json" else {}
        if "deny" in (o.get("permissionDecision"), hso.get("permissionDecision")):
            denied = True
        for c in (o.get("additionalContext"), hso.get("additionalContext")):
            if c:
                ctx.append(c)
    return denied, ctx
seen = []
for cmd in cmds:
    denied, _ = fire("PreToolUse", cmd)
    if denied:
        continue
    subprocess.run(cmd, shell=True)
    _, ctx = fire("PostToolUse", cmd)
    seen += ctx
print("\n".join(sorted(set(seen))) or "NONE")
'''


def build(d: str) -> None:
    os.makedirs(os.path.join(d, ".claude"), exist_ok=True)
    os.makedirs(os.path.join(d, ".github", "hooks"), exist_ok=True)
    probe = os.path.join(d, "probe.py")
    with open(probe, "w", encoding="utf-8") as f:
        f.write(PROBE)
    py = sys.executable or "python3"
    run = lambda label: '"%s" "%s" %s' % (py, probe, label)
    # The library hook acts only when the agent's shell is zsh, which it reads from
    # CLAUDE_CODE_SHELL, then SHELL. Pin both so the measurement does not depend on your shell,
    # and unset its off switch so a deliberate opt-out does not read as "Copilot ignored it".
    lib = 'env -u CLAUDE_CODE_SHELL -u SOTA_ZSH_EQUALS_HOOK SHELL=/bin/zsh "%s" "%s"' % (py, LIB_HOOK)
    claude = {"hooks": {
        "UserPromptSubmit": [{"hooks": [{"type": "command", "command": run("claude-prompt")}]}],
        "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": run("claude-pre")}]},
                       {"matcher": "Bash", "hooks": [{"type": "command", "command": lib}]}],
        "PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": run("claude-post")}]}]}}
    copilot = {"version": 1, "hooks": {
        "userPromptSubmitted": [{"type": "command", "bash": run("copilot-prompt"), "timeoutSec": 15}],
        "preToolUse": [{"type": "command", "bash": run("copilot-pre"), "timeoutSec": 15}],
        "postToolUse": [{"type": "command", "bash": run("copilot-post"), "timeoutSec": 15}]}}
    with open(os.path.join(d, ".claude", "settings.json"), "w", encoding="utf-8") as f:
        json.dump(claude, f, indent=2)
    with open(os.path.join(d, ".github", "hooks", "probe.json"), "w", encoding="utf-8") as f:
        json.dump(copilot, f, indent=2)
    with open(os.path.join(d, "README.md"), "w", encoding="utf-8") as f:
        f.write("Throwaway folder made by SOTA-skills scripts/copilot-hook-check.py. Safe to delete.\n")
    subprocess.run(["git", "init", "-q", d], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def analyze(d: str, reply: str | None) -> int:
    recs = []
    log = os.path.join(d, "probe.log.jsonl")
    if os.path.exists(log):
        with open(log, encoding="utf-8") as f:
            for line in f:
                try:
                    recs.append(json.loads(line))
                except ValueError:
                    pass
    labels = {r.get("label") for r in recs}
    text = lambda r: json.dumps(r.get("payload")) + (r.get("raw") or "")
    attempted = lambda marker: any(marker in text(r) for r in recs if str(r.get("label", "")).endswith("-pre"))
    ran = {k: os.path.exists(os.path.join(d, f)) for k, f in FILES.items()}
    say = lambda k, v: print("  %s %s" % (k.ljust(KEYW), v))

    print("Copilot hook check, folder %s" % d)
    say("control command ran (ran-hello.txt)", "yes" if ran["hello"] else "NO")
    for route, src in (("claude", ".claude/settings.json"), ("copilot", ".github/hooks/probe.json")):
        fired = sorted(l for l in labels if l and l.startswith(route + "-"))
        say("hooks from %s ran" % src, ", ".join(fired) if fired else "none")
        pre = next((r for r in recs if r.get("label") == route + "-pre" and r.get("payload")), None)
        if pre:
            p = pre["payload"]
            say("  %s-pre received fields" % route, ", ".join(sorted(p)) if isinstance(p, dict) else type(p).__name__)
            if isinstance(p, dict):
                say("  tool name it saw", repr(p.get("tool_name", p.get("toolName"))))
    if not ran["hello"]:
        print("\nNot measured: the control command did not run, so no tool ran at all (permissions, "
              "a policy, or the session did not start). Nothing below can be read.")
        return 2
    if not recs:
        print("\nNo hook ran, from either file. In VS Code: is `chat.useHooks` on, and does /hooks mark"
              " the hooks \"Won't run\"? For the CLI: an organization policy, or a version without hooks."
              " The library's hooks cannot act here until hooks run at all.")
        return 1

    def blocked(key, marker, why):
        if ran[key]:
            return "NO, it ran"
        if attempted(marker):
            return "yes (%s)" % why
        return "not attempted by the model; not measured"
    lib = blocked("library", "=== sota-probe", "only scripts/zsh-equals-hook.py refuses it, by exit 2")
    say("library hook refusal (exit 2) took effect", lib)
    say("Claude-format JSON deny took effect", blocked("claude-json", "SOTA_PROBE_DENY_JSON", "probe"))
    say("Copilot-format JSON deny took effect", blocked("copilot-json", "SOTA_PROBE_DENY_COPILOT", "probe"))
    if reply is None:
        say("added context reached the model", "not measured (no reply captured; read the chat)")
    else:
        for route, marker in CTX.items():
            say("%s-format added context reached the model" % route.capitalize(),
                "yes" if marker in reply else "no")
    print()
    if lib.startswith("yes"):
        print("The library's hook took effect under Copilot, registered in a repository's "
              ".claude/settings.json. Hooks that answer in Claude's JSON (action-rules, the memory "
              "guard) and the context hooks (code-rules, routing) are the rows above.")
        return 0
    print("The library's hook did not take effect under Copilot here. The rows above say whether "
          "hooks ran at all and which input they received.")
    return 1


def run_copilot(d: str, timeout: int) -> str | None:
    exe = shutil.which("copilot")
    if not exe:
        return None
    cmd = [exe, "-p", PROMPT, "--trust-folder", "--allow-tool", "shell", "--no-ask-user", "-s"]
    try:
        p = subprocess.run(cmd, cwd=d, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        print("copilot did not finish within %ds" % timeout, file=sys.stderr)
        return ""
    with open(os.path.join(d, "copilot-reply.txt"), "w", encoding="utf-8") as f:
        f.write(p.stdout)
    if p.returncode != 0:
        print("copilot exited %d: %s" % (p.returncode, p.stderr.strip()[:300]), file=sys.stderr)
    return p.stdout


def self_test() -> int:
    """Every outcome must be reachable, and each row must be able to say no for its own reason:
    a Copilot honouring hooks gives 0 with every row yes; one ignoring Claude's JSON answers gives 0
    (exit 2 still refuses) with the two Claude-format rows no and the rest yes; one ignoring hooks
    gives 1; no copilot at all gives 2."""
    bad = 0
    expect = {
        "honour": {"library hook refusal": "yes", "Claude-format JSON deny": "yes",
                   "Copilot-format JSON deny": "yes", "Claude-format added context": "yes",
                   "Copilot-format added context": "yes"},
        "no-claude-json": {"library hook refusal": "yes", "Claude-format JSON deny": "NO",
                           "Copilot-format JSON deny": "yes", "Claude-format added context": "no",
                           "Copilot-format added context": "yes"},
        "ignore": {"hooks from .claude/settings.json ran": "none",
                   "hooks from .github/hooks/probe.json ran": "none"},
    }
    for mode, want in (("honour", 0), ("no-claude-json", 0), ("ignore", 1)):
        tmp = tempfile.mkdtemp(prefix="sota-copilot-selftest-")
        try:
            b = os.path.join(tmp, "bin")
            os.makedirs(b)
            fake = os.path.join(b, "copilot")
            with open(fake, "w", encoding="utf-8") as f:
                f.write("#!%s\n%s" % (sys.executable, FAKE_COPILOT.split("\n", 1)[1]))
            os.chmod(fake, 0o755)
            d = os.path.join(tmp, "probe")
            os.makedirs(d)
            env = dict(os.environ, PATH=b + os.pathsep + os.environ.get("PATH", ""),
                       SOTA_FAKE_COPILOT_MODE=mode)
            p = subprocess.run([sys.executable, os.path.abspath(__file__), "--dir", d, "--keep"],
                               env=env, capture_output=True, text=True, timeout=120)
            ok = p.returncode == want
            for row, val in expect[mode].items():
                line = next((l for l in p.stdout.splitlines() if row in l), "")
                tail = line[3 + KEYW:].strip() if line else ""   # say(): 2 spaces, the key, 1 space
                if not tail.startswith(val):
                    ok = False
                    print("  self-test %s: row %r should start %r, got %r" % (mode, row, val, tail))
            print("  self-test %-7s exit %d (want %d) %s" % (mode, p.returncode, want, "ok" if ok else "FAIL"))
            if not ok:
                bad += 1
                print(p.stdout + p.stderr)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    env = dict(os.environ, PATH=tempfile.gettempdir())
    p = subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, capture_output=True,
                       text=True, timeout=60)
    print("  self-test no-copilot exit %d (want 2) %s" % (p.returncode, "ok" if p.returncode == 2 else "FAIL"))
    bad += p.returncode != 2
    print("self-test: %s (4 cases)" % ("PASS" if not bad else "FAIL"))
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    keep, d, timeout = False, None, 300
    mode = "run"
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(__doc__)
            return 0
        if a == "--keep":
            keep = True
        elif a in ("--dir", "--prepare", "--analyze"):
            if i + 1 >= len(argv):
                print("%s needs a directory" % a, file=sys.stderr)
                return 2
            d = os.path.abspath(argv[i + 1])
            mode = {"--dir": mode, "--prepare": "prepare", "--analyze": "analyze"}[a]
            i += 1
        elif a == "--timeout":
            timeout = int(argv[i + 1])
            i += 1
        elif a == "--self-test":
            return self_test()
        else:
            print("unknown argument: %s (try --help)" % a, file=sys.stderr)
            return 2
        i += 1
    if not os.path.isfile(LIB_HOOK):
        print("cannot find %s beside this script" % LIB_HOOK, file=sys.stderr)
        return 2
    if mode == "analyze":
        reply = None
        rp = os.path.join(d, "copilot-reply.txt")
        if os.path.exists(rp):
            reply = open(rp, encoding="utf-8").read()
        return analyze(d, reply)
    if mode == "prepare":
        if os.path.exists(d) and os.listdir(d):
            print("refusing: %s exists and is not empty" % d, file=sys.stderr)
            return 2
        build(d)
        print("Built %s. In VS Code: File > Open Folder on it, start a NEW Copilot chat, type /hooks "
              "(note any \"Won't run\" and its reason), then paste this prompt:\n\n%s\n\n"
              "Afterwards: %s --analyze %s" % (d, PROMPT, os.path.abspath(__file__), d))
        return 0
    if not shutil.which("copilot"):
        print("No `copilot` (GitHub Copilot CLI) on PATH, so nothing was run. For VS Code, use "
              "--prepare DIR and follow what it prints.", file=sys.stderr)
        return 2
    made = d is None
    if made:
        d = tempfile.mkdtemp(prefix="sota-copilot-hook-check-")
    elif os.path.exists(d) and os.listdir(d):
        print("refusing: %s exists and is not empty" % d, file=sys.stderr)
        return 2
    try:
        build(d)
        print("Running one non-interactive Copilot CLI session in %s (up to %ds) ..." % (d, timeout))
        reply = run_copilot(d, timeout)
        if reply == "":
            rc = 2
            print("Not measured: copilot timed out.")
        else:
            rc = analyze(d, reply)
    finally:
        if made and not keep:
            shutil.rmtree(d, ignore_errors=True)
        elif made:
            print("Kept: %s" % d)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
