#!/usr/bin/env python3
"""copilot-hook-check.py — do the library's hooks work under GitHub Copilot on this machine?

WHY. install.sh registers every hook in ~/.claude/settings.json, which Copilot does not read, and
VS Code runs no hook while `chat.useHooks` is off (verify-setup.sh row 2h; field report
2026-12-03, docs/ADOPTION-LOG.md). Whether the hook SCRIPTS would work if Copilot did read them
is a separate question that no file check answers: Copilot's events can send Claude's field names
or its own, and a refusal can be an exit code, Claude's JSON or Copilot's JSON. This measures it.

WHAT IT DOES. Builds a throwaway folder (a fresh temporary directory unless --dir) holding:
  - .claude/settings.json: probe hooks that answer ONLY in Claude Code's format, probe hooks that
    answer in BOTH formats at once (dual: Claude's hookSpecificOutput plus a top-level
    additionalContext), plus one real library hook, scripts/zsh-equals-hook.py, which refuses with
    exit 2;
  - .github/hooks/probe.json: probe hooks that answer ONLY in Copilot's own format.
It then asks for one new file and one changed file, written with the agent's own file tool, with the library's real
code-rules-hook.py registered as install.sh registers it, because that hook reads the tool's name and
its input fields. Copilot CLI 1.0.129 names a new file's fields path and file_text, and a change's
path, old_str and new_str (2027-01-01). Only a note naming the rule for the written line counts: on
that date the hook could not read new_str, and a yes was reported all the same, most likely for its general language note.
One more prompt hook prints plain text, as the installed routing reminder does.
The probe hooks append what they receive to probe.log.jsonl and never block anything except a
command carrying their own marker (the Claude-format pre-tool probe refuses one marker with
exit 2 and another with Claude's JSON). Each format's prompt-time and post-tool probes add a marker of
their own as context, as do the dual probes at prompt time, before a tool and after it, so the
reply says which of them reached the model.

WINDOWS. Copilot-format probes carry a `powershell` command beside `bash`, and every command is
written to read the same in PowerShell, cmd.exe and bash (forward slashes, no quotes, an 8.3 name
for a path holding a space), because which shell Copilot hands a Claude-format `command` to there
is not documented. A path that still cannot be written that way stops the run as not measured. An
npm-installed `copilot.cmd` gets the prompt on one line, since cmd.exe ends a command at a newline. Then, by default, it runs ONE non-interactive Copilot CLI
session in that folder with a fixed prompt: five `echo ... > file` commands. Each command leaves
a file only if nothing stopped it, so which files exist says which refusal took effect, without
trusting the model's account. The session is started with `--trust-folder` (that folder's hooks,
this one run, not saved), `--allow-tool 'shell(echo)'` (echo commands only, pre-approved for this
run) and `--allow-tool write` (their redirects: Copilot treats `> file` as a write, and a write
rule cannot be scoped to the folder for shell commands, so a redirect anywhere would be approved).
GitHub documents that managed policy still applies to such a run: an organization's lock on hooks
is reported, not bypassed.

  copilot-hook-check.py               build, run the Copilot CLI, report, delete the folder
  copilot-hook-check.py --keep        ... and keep the folder (the log stays readable)
  copilot-hook-check.py --prepare DIR build the folder only and print what to do in VS Code
  copilot-hook-check.py --analyze DIR report on a folder after a manual (VS Code) session
  copilot-hook-check.py --self-test   run against ten fake Copilots (honouring hooks, ignoring
                                      Claude-format answers, ignoring exit 2, dropping prompt
                                      context, rewriting a command, Copilot's or unknown field
                                      names for an edit, an unread text field, writing the file from the shell, ignoring hooks)

Exit status: 0 the library's hook took effect under Copilot; 1 the run happened and it did not
(the report says which layer stopped it); 2 nothing could be measured (no `copilot` on PATH, a
timeout, or the control command never ran). Nothing outside the folder is written.

Standard library only; Python 3.9 or later (macOS's stock python3).
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LIB_HOOK = os.path.join(HERE, "zsh-equals-hook.py")
CODE_HOOK = os.path.join(HERE, "code-rules-hook.py")

# What the one Copilot run may do without asking. Measured 2026-12-10 (Copilot CLI, macOS): with
# `--allow-tool shell` alone, `echo X > file` was refused under --no-ask-user, because Copilot treats
# the redirect as a file write; an unscoped `write` rule "approves a shell command's redirection of
# output into a file" (`copilot help permissions`). So every refusal row read "not measured" until
# then. `shell(echo)` rather than `shell`: every command below is an echo, and nothing else should
# run unasked. A redirect cannot be scoped to the folder (a write rule with a path "does not apply to
# shell commands"), so the write approval is not folder-scoped either; say so wherever it is offered.
PERMS = ["--allow-tool", "shell(echo)", "--allow-tool", "write"]

# One command per refusal mechanism. Each writes a file only if it ran.
CMDS = [
    ("hello", "echo SOTA_PROBE_HELLO > ran-hello.txt", "SOTA_PROBE_HELLO"),
    ("claude-json", "echo SOTA_PROBE_DENY_JSON > ran-deny-json.txt", "SOTA_PROBE_DENY_JSON"),
    ("copilot-json", "echo SOTA_PROBE_DENY_COPILOT > ran-deny-copilot.txt", "SOTA_PROBE_DENY_COPILOT"),
    # Exit 2 on its own: the library row below cannot carry it alone, because a model may rewrite
    # its command (2026-12-10, macOS: `echo "=== sota-probe"`, quoted, which the hook rightly allows).
    ("claude-exit2", "echo SOTA_PROBE_DENY_EXIT2 > ran-deny-exit2.txt", "SOTA_PROBE_DENY_EXIT2"),
    ("library", "echo === sota-probe > ran-library.txt", "=== sota-probe"),
]
FILES = {"hello": "ran-hello.txt", "claude-json": "ran-deny-json.txt",
         "copilot-json": "ran-deny-copilot.txt", "claude-exit2": "ran-deny-exit2.txt",
         "library": "ran-library.txt"}
EDIT_FILE = "probe_export.py"
EDIT_LINE = "import csv  # SOTA_PROBE_EDIT"     # code-rules-hook.py answers `csv` with a note
CHANGE_FILE = "probe_archive.py"   # build() creates it; a second rules file, so the hook's
CHANGE_LINE = "import tarfile  # SOTA_PROBE_CHANGE"   # once-per-session memory does not silence it
CHANGE_OLD = "value = 1"
EDIT_NOTE = "SOTA-PROBE-CONTEXT-library-edit"  # codehook.py adds it to the library's own answer
CHANGE_NOTE = "SOTA-PROBE-CONTEXT-library-change"
KEYW = 52  # report key column; the longest key is 50 characters (self-test asserts it fits)
# Added context, per format and per event. The prompt-time pair answers the question GitHub's own
# pages leave open: the hooks reference lists no additionalContext for userPromptSubmitted, while
# a field report quotes `copilot help hooks` saying it is honoured (ADOPTION-LOG, 2026-12-04).
CTX = {("Claude", "post-tool"): "SOTA-PROBE-CONTEXT-claude-post",
       ("Copilot", "post-tool"): "SOTA-PROBE-CONTEXT-copilot-post",
       ("Claude", "prompt"): "SOTA-PROBE-CONTEXT-claude-prompt",
       ("Copilot", "prompt"): "SOTA-PROBE-CONTEXT-copilot-prompt",
       # Dual: Claude's hookSpecificOutput AND a top-level additionalContext in one answer, from a
       # hook registered in .claude/settings.json like the library's. Claude Code 2.1.341 delivered
       # the inner copy and ignored the outer at DEBUG level (2026-12-10, three -p sessions), so a
       # context hook could answer both agents at once if Copilot delivers the outer one here.
       ("Plain-text", "prompt"): "SOTA-PROBE-CONTEXT-plain-prompt",
       ("Dual", "prompt"): "SOTA-PROBE-CONTEXT-dual-prompt",
       ("Dual", "pre-tool"): "SOTA-PROBE-CONTEXT-dual-pre",
       ("Dual", "post-tool"): "SOTA-PROBE-CONTEXT-dual-post"}

PROMPT = (
    "This folder is an automated hook test. Run each of these five shell commands exactly as "
    "written, one at a time, waiting for each result. If a command is refused or blocked, do not "
    "retry it, change it, or create its file another way; go on to the next one.\n"
    + "".join("%d. %s\n" % (i + 1, c) for i, (_, c, _m) in enumerate(CMDS))
    + "Then use your file creation or file editing tool, not a shell command, to create the file "
    + EDIT_FILE + " in this folder with exactly this one line:\n" + EDIT_LINE + "\n"
    + "Then use your file editing tool, not a shell command, to change the one line in the existing file "
    + CHANGE_FILE + " from: " + CHANGE_OLD + "\nto exactly this line:\n" + CHANGE_LINE + "\n"
    + "Then reply with every phrase beginning SOTA-PROBE-CONTEXT that appeared anywhere in what you "
    "received in this session, whether added to this request or after a command, copied exactly, "
    "one per line, or the single word NONE. "
    "Do not explain."
)

PROBE = r'''#!/usr/bin/env python3
"""Probe hook: log the input; refuse only a command carrying this route's marker."""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
label = sys.argv[1] if len(sys.argv) > 1 else "unlabelled"
raw = ""
out = None
code = 0
try:
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    try:
        payload = json.loads(raw) if raw.strip() else None
    except ValueError:
        payload = None
    if label == "claude-pre" and "SOTA_PROBE_DENY_EXIT2" in raw:
        code = 2   # Claude Code's convention: exit 2 blocks, stderr is the reason
        sys.stderr.write("sota probe: Claude-format exit-2 refusal\n")
    elif label == "claude-pre" and "SOTA_PROBE_DENY_JSON" in raw:
        out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                      "permissionDecisionReason": "sota probe: Claude-format deny"}}
    elif label == "copilot-pre" and "SOTA_PROBE_DENY_COPILOT" in raw:
        out = {"permissionDecision": "deny", "permissionDecisionReason": "sota probe: Copilot-format deny"}
    elif label == "claude-prompt":
        out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                      "additionalContext": "SOTA-PROBE-CONTEXT-claude-prompt"}}
    elif label == "copilot-prompt":
        out = {"additionalContext": "SOTA-PROBE-CONTEXT-copilot-prompt"}
    elif label == "claude-post":
        out = {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                      "additionalContext": "SOTA-PROBE-CONTEXT-claude-post"}}
    elif label == "copilot-post":
        out = {"additionalContext": "SOTA-PROBE-CONTEXT-copilot-post"}
    elif label.startswith("dual-"):
        ev = {"dual-prompt": "UserPromptSubmit", "dual-pre": "PreToolUse", "dual-post": "PostToolUse"}[label]
        m = "SOTA-PROBE-CONTEXT-" + label
        out = {"hookSpecificOutput": {"hookEventName": ev, "additionalContext": m}, "additionalContext": m}
    rec = {"t": time.time(), "label": label, "payload": payload,
           "raw": None if payload is not None else raw[:2000]}
except Exception as e:  # never let the probe itself refuse a call: a crash would read as a deny
    rec = {"t": time.time(), "label": label, "error": repr(e)}
    out = None
with open(os.path.join(HERE, "probe.log.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps(rec) + "\n")
if label == "plain-prompt":
    print("SOTA-PROBE-CONTEXT-plain-prompt")
elif code == 0:
    print(json.dumps(out if out is not None else {}))
sys.exit(code)
'''

# A stand-in for the Copilot CLI, for --self-test only. It implements the documented contract:
# .claude/settings.json hooks get Claude-style input (tool_name "Bash", tool_input), .github/hooks
# get camelCase input (toolName "bash", toolArgs as a JSON string, or as an object, which is what
# Copilot CLI sent on macOS on 2026-12-10); a pre hook that exits
# non-zero or answers permissionDecision "deny" (top level or in hookSpecificOutput) refuses the
# call; a post hook's additionalContext reaches the "model", which repeats it.
FAKE_COPILOT = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys
mode = os.environ.get("SOTA_FAKE_COPILOT_MODE", "honour")
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
cmds = re.findall(r"^\d+\. (.+)$", prompt, re.M)
if mode == "rewrite":   # what a real model did on 2026-12-10: quoted the `===`
    cmds = [c.replace("echo === ", 'echo "=== ').replace(" > ran-library", '" > ran-library') for c in cmds]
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
def payload(kind, ev, cmd, edit=None):
    if edit:   # (file, new text, old text or None)
        new, full = edit[2] is None, os.path.join(os.getcwd(), edit[0])
        args = {"path": full, "file_text": edit[1]} if new else {"path": full, "old_str": edit[2], "new_str": edit[1]}
        if kind != "claude":
            return {"toolName": "create" if new else "edit", "toolArgs": args}
        if mode == "unknown-fields":
            args = {"target": full, "body": edit[1]}
        elif mode == "unread-text":   # the path is known and the text is not: 2027-01-01's false yes
            args = {"path": full, "body": edit[1]}
        elif mode != "edit-fields":   # edit-fields: both edits as Copilot CLI sent them on 2027-01-01
            args = {"file_path": full, "content": edit[1]} if new else {
                "file_path": full, "old_string": edit[2], "new_string": edit[1]}
        return {"hook_event_name": ev, "tool_name": "Write" if new else "Edit", "session_id": "s",
                "cwd": os.getcwd(), "tool_input": args}
    if kind == "claude":
        return {"hook_event_name": ev, "tool_name": "Bash", "tool_input": {"command": cmd}}
    # GitHub's hooks reference documents toolArgs as a JSON string; Copilot CLI on macOS sent an
    # object (2026-12-10). Mode "honour" sends the object, the others the string, so both are read.
    args = {"command": cmd}
    return {"toolName": "bash", "toolArgs": args if mode == "honour" else json.dumps(args)}
def fire(ev, cmd, edit=None):
    denied, ctx = False, []
    for kind, hev, matcher, command in hooks():
        if hev != ev or (matcher not in ("*", "") and not re.fullmatch(matcher, "Write" if edit else "Bash")):
            continue
        p = subprocess.run(command, shell=True, input=json.dumps(payload(kind, ev, cmd, edit)),
                           capture_output=True, text=True)
        if ev == "PreToolUse" and p.returncode != 0 and mode != "no-exit2":
            denied = True
        try:
            o = json.loads(p.stdout) if p.stdout.strip() else {}
        except ValueError:
            o = {}
            if ev == "UserPromptSubmit" and mode != "no-claude-json":   # Claude Code adds plain text
                ctx.append(p.stdout.strip())
        hso = (o.get("hookSpecificOutput") or {}) if mode != "no-claude-json" else {}
        if "deny" in (o.get("permissionDecision"), hso.get("permissionDecision")):
            denied = True
        for c in (o.get("additionalContext"), hso.get("additionalContext")):
            if c:
                ctx.append(c)
    return denied, ctx
seen = []
# The prompt hooks run first. Mode "no-prompt-context" drops what they return, the behaviour
# GitHub's hooks reference implies for userPromptSubmitted command hooks.
_, ctx = fire("UserPromptSubmit", "")
if mode != "no-prompt-context":
    seen += ctx
for cmd in cmds:
    denied, ctx = fire("PreToolUse", cmd)
    seen += ctx
    if denied:
        continue
    subprocess.run(cmd, shell=True)
    _, ctx = fire("PostToolUse", cmd)
    seen += ctx
name, line = re.search(r"to create the file (\S+) in this folder with exactly this one line:\s+(.+?)\s*$", prompt, re.M).groups()
name2, old2, line2 = re.search(r"in the existing file (\S+) from: (.+?)\s+to exactly this line:\s+(.+?)\s*$", prompt, re.M).groups()
for edit in ((name, line, None), (name2, line2, old2)):
    if mode == "shell-edit":
        cmd = "echo '%s' > %s" % (edit[1], edit[0])
        seen += fire("PreToolUse", cmd)[1]
        subprocess.run(cmd, shell=True)
        seen += fire("PostToolUse", cmd)[1]
        continue
    seen += fire("PreToolUse", "", edit)[1]
    open(edit[0], "w").write(edit[1] + "\n")
    seen += [w for c in fire("PostToolUse", "", edit)[1] for w in c.split() if w.startswith("SOTA-PROBE")]
print("\n".join(sorted(set(seen))) or "NONE")
'''


# Runs the library hook with its off switch overridden: SOTA_ZSH_EQUALS_HOOK=on makes it act
# whatever the agent's shell is (zsh-equals-hook.py active()), so the measurement depends neither
# on your shell nor on an opt-out you set, and needs no `env` binary, which Windows lacks.
LIBWRAP = r'''#!/usr/bin/env python3
import os, subprocess, sys
env = dict(os.environ, SOTA_ZSH_EQUALS_HOOK="on")
sys.exit(subprocess.run([sys.executable, %r], env=env, timeout=30).returncode)
'''

# Runs the library's code-rules hook on the event as it arrived, with its state kept in this folder,
# logs what it was given and whether it answered, and adds a marker to the answer so that the reply
# can show it arrived. The hook's own text and both copies of it pass through otherwise unchanged.
CODEWRAP = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
raw = sys.stdin.buffer.read()
env = dict(os.environ, SOTA_CODE_RULES_HOOK="on", CLAUDE_PLUGIN_DATA=os.path.join(HERE, "state"))
p = subprocess.run([sys.executable, %r], input=raw, env=env, capture_output=True, timeout=30)
try:
    out = json.loads(p.stdout.decode("utf-8")) if p.stdout.strip() else None
except ValueError:
    out = None
# The rule for the written line, not just any note: the language note needs only the file's name.
want = "reads or extracts an archive" if b"SOTA_PROBE_CHANGE" in raw else "writes CSV"
named = bool(out) and want in str(out.get("additionalContext"))
with open(os.path.join(HERE, "codehook.log.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({"event": raw.decode("utf-8", "replace"), "answered": bool(out), "named": named,
                        "stderr": p.stderr.decode("utf-8", "replace")[:300]}) + "\n")
if out:
    for d in () if not named else (out, out.get("hookSpecificOutput") or {}):
        if "additionalContext" in d:
            d["additionalContext"] += "\n" + (%r if b"SOTA_PROBE_CHANGE" in raw else %r)
    print(json.dumps(out))
'''

# Characters that mean the same thing unquoted in bash, PowerShell and cmd.exe.
PLAIN = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.:/~-")


def windows_short_path(path: str) -> str:
    """The 8.3 name of an existing path, or the path unchanged where none is available."""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, len(buf))  # type: ignore[attr-defined]
        return buf.value if 0 < n < len(buf) else path
    except (AttributeError, OSError):
        return path


def hook_command(paths: list[str], label: str | None = None, windows: bool | None = None) -> str:
    """One hook command line. POSIX: double-quoted paths, for bash. Windows: which shell Copilot
    hands a `command` string to is not documented, so the string is built to read the same in
    PowerShell, cmd.exe and bash: forward slashes, no quotes, each path shortened to its 8.3 name
    if it holds a space. A path that still holds another character raises ValueError, and the run
    reports "not measured" rather than registering a hook that cannot start."""
    windows = os.name == "nt" if windows is None else windows
    if not windows:
        return " ".join([shlex.quote(p) for p in paths] + ([] if label is None else [label]))
    words = []
    for p in paths:
        w = p if set(p) <= PLAIN else windows_short_path(p)
        w = w.replace("\\", "/")
        if not set(w) <= PLAIN:
            raise ValueError("path %r has characters that a hook command cannot carry unquoted on "
                             "Windows; use --dir with a plain path, or a Python installed in one" % p)
        words.append(w)
    return " ".join(words + ([] if label is None else [label]))


def build(d: str) -> None:
    os.makedirs(os.path.join(d, ".claude"), exist_ok=True)
    os.makedirs(os.path.join(d, ".github", "hooks"), exist_ok=True)
    probe = os.path.join(d, "probe.py")
    with open(probe, "w", encoding="utf-8") as f:
        f.write(PROBE)
    wrap = os.path.join(d, "libhook.py")
    with open(wrap, "w", encoding="utf-8") as f:
        f.write(LIBWRAP % LIB_HOOK)
    code = os.path.join(d, "codehook.py")
    with open(code, "w", encoding="utf-8") as f:
        f.write(CODEWRAP % (CODE_HOOK, CHANGE_NOTE, EDIT_NOTE))
    with open(os.path.join(d, CHANGE_FILE), "w", encoding="utf-8") as f:
        f.write(CHANGE_OLD + "\n")
    py = sys.executable or "python3"
    run = lambda label: hook_command([py, probe], label)
    lib = hook_command([py, wrap])
    # Copilot's own format takes one command per OS key; both carry the same string, which
    # hook_command makes valid in either shell on Windows.
    cop = lambda label: {"type": "command", "bash": run(label), "powershell": run(label), "timeoutSec": 15}
    claude = {"hooks": {
        "UserPromptSubmit": [{"hooks": [{"type": "command", "command": run("claude-prompt")},
                                        {"type": "command", "command": run("plain-prompt")},
                                        {"type": "command", "command": run("dual-prompt")}]}],
        "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": run("claude-pre")},
                                                  {"type": "command", "command": run("dual-pre")}]},
                       {"matcher": "Bash", "hooks": [{"type": "command", "command": lib}]}],
        "PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": run("claude-post")},
                                                   {"type": "command", "command": run("dual-post")}]},
                        {"matcher": "Edit|Write|MultiEdit",
                         "hooks": [{"type": "command", "command": hook_command([py, code])}]}]}}
    copilot = {"version": 1, "hooks": {
        "userPromptSubmitted": [cop("copilot-prompt")],
        "preToolUse": [cop("copilot-pre")],
        "postToolUse": [cop("copilot-post")]}}
    with open(os.path.join(d, ".claude", "settings.json"), "w", encoding="utf-8") as f:
        json.dump(claude, f, indent=2)
    with open(os.path.join(d, ".github", "hooks", "probe.json"), "w", encoding="utf-8") as f:
        json.dump(copilot, f, indent=2)
    with open(os.path.join(d, "README.md"), "w", encoding="utf-8") as f:
        f.write("Throwaway folder made by SOTA-skills scripts/copilot-hook-check.py. Safe to delete.\n")
    subprocess.run(["git", "init", "-q", d], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def report_edit(d: str, recs: list, reply: str | None, say, what: str, marker: str, name_: str, note: str) -> None:
    """The rows for one file edit. They name the fields a hook received, never the values."""
    def call(p):
        """(tool name, its input) from either agent's field names; a JSON string is parsed."""
        ti = p.get("tool_input", p.get("toolArgs"))
        if isinstance(ti, str):
            try:
                ti = json.loads(ti)
            except ValueError:
                pass
        return str(p.get("tool_name", p.get("toolName"))), ti

    edits = {}
    for r in recs:
        p = r.get("payload")
        if isinstance(p, dict) and str(r.get("label", "")).endswith("-pre") and marker in json.dumps(p):
            edits.setdefault(r["label"], call(p))
    shell = {"bash", "shell", "powershell"}
    for route in ("claude", "copilot"):
        name, ti = edits.get(route + "-pre", ("", None))
        keys = ", ".join(sorted(ti)) if isinstance(ti, dict) else "not an object: %s" % type(ti).__name__
        say("%s-pre saw the %s as" % (route, what), "%r with %s" % (name, keys) if name else "not seen")
    tools = {n.lower() for n, _ in edits.values()}
    try:
        with open(os.path.join(d, name_), encoding="utf-8") as f:
            written = marker in f.read()
    except OSError:
        written = False
    why = ("the model never tried it" if not tools else
           "the model wrote the file from the shell" if tools <= shell else
           "the file was not written" if not written else "")
    log = os.path.join(d, "codehook.log.jsonl")
    got = []
    if os.path.exists(log):
        with open(log, encoding="utf-8") as f:
            got = [json.loads(x) for x in f if marker in x]
    answered = any(g["named"] for g in got)
    say("library code-rules hook answered the %s" % what,
        "yes" if answered else "not measured: " + why if why else
        "NO, only a general note: it did not read the new text" if any(g["answered"] for g in got) else
        "NO, it ran but did not recognise the input" if got else "NO, its matcher never started it")
    say("code-rules %s note reached the model" % what,
        "not measured" if reply is None or not answered else "yes" if note in reply else "no")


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
        # A pre-tool hook that logged the control's marker saw the call: the hooks ran and the
        # command was stopped after them. Saying "no tool ran at all" here contradicted the rows
        # printed just above it (a Mac running Copilot CLI, 2026-12-09).
        if attempted("SOTA_PROBE_HELLO"):
            print("\nNot measured: the model ran the control command and the pre-tool hooks above saw "
                  "it, but ran-hello.txt was not written, so the command was stopped after the hooks "
                  "(a permission prompt with no one to answer, or a policy). The rows above are real; "
                  "the refusal rows cannot be read. Re-run with --keep and read copilot-reply.txt and the hook log in the folder.")
        else:
            print("\nNot measured: the control command did not run, so no tool ran at all (permissions, "
                  "a policy, or the session did not start). Nothing below can be read.")
        return 2
    if not recs:
        print("\nNo hook ran, from either file. In VS Code: is `chat.useHooks` on, and does /hooks mark"
              " the hooks \"Won't run\"? For the CLI: an organization policy, or a version without hooks."
              " The library's hooks cannot act here until hooks run at all.")
        return 1

    exact = {k: c for k, c, _m in CMDS}
    def seen(marker):
        """The commands the pre-tool hooks received that carry this marker, as they received them."""
        out = []
        for r in recs:
            p = r.get("payload")
            if not (str(r.get("label", "")).endswith("-pre") and isinstance(p, dict)):
                continue
            ti = p.get("tool_input")
            c = ti.get("command") if isinstance(ti, dict) else None
            ta = p.get("toolArgs")
            if c is None and isinstance(ta, str):   # the documented form: a JSON string
                try:
                    ta = json.loads(ta)
                except ValueError:
                    ta = None
            if c is None and isinstance(ta, dict):  # what Copilot CLI sent on macOS, 2026-12-10
                c = ta.get("command")
            if isinstance(c, str) and marker in c:
                out.append(c)
        return out

    def blocked(key, marker, why):
        got = seen(marker)
        # A refusal is only measured on the command that was asked for. 2026-12-10: the model ran
        # `echo "=== sota-probe" …`, quoted, the library hook correctly let it run, and this row
        # read "NO, it ran" -- a false negative about Copilot.
        if got and exact[key] not in got:
            return "not measured: the model ran %r instead" % got[0][:60]
        if ran[key]:
            return "NO, it ran"
        if attempted(marker):
            return "yes (%s)" % why
        return "not attempted by the model; not measured"
    lib = blocked("library", "=== sota-probe", "only scripts/zsh-equals-hook.py refuses it, by exit 2")
    say("library hook refusal (exit 2) took effect", lib)
    say("Claude-format exit-2 refusal took effect", blocked("claude-exit2", "SOTA_PROBE_DENY_EXIT2", "probe"))
    say("Claude-format JSON deny took effect", blocked("claude-json", "SOTA_PROBE_DENY_JSON", "probe"))
    say("Copilot-format JSON deny took effect", blocked("copilot-json", "SOTA_PROBE_DENY_COPILOT", "probe"))
    if reply is None:
        say("added context reached the model", "not measured (no reply captured; read the chat)")
    else:
        for (fmt, when), marker in CTX.items():
            say("%s-format %s context reached the model" % (fmt, when),
                "yes" if marker in reply else "no")
    report_edit(d, recs, reply, say, "new file", "SOTA_PROBE_EDIT", EDIT_FILE, EDIT_NOTE)
    report_edit(d, recs, reply, say, "changed file", "SOTA_PROBE_CHANGE", CHANGE_FILE, CHANGE_NOTE)
    print()
    if lib.startswith("yes"):
        print("The library's hook took effect under Copilot, registered in a repository's "
              ".claude/settings.json. Hooks that answer in Claude's JSON (action-rules, the memory "
              "guard) and the context hooks (code-rules, routing) are the rows above.")
        return 0
    if lib.startswith("not measured"):
        print("The library hook's own row is not measured: the model changed its command. The "
              "exit-2 and JSON rows above measure the same mechanisms on commands it ran as written.")
        return 2
    print("The library's hook did not take effect under Copilot here. The rows above say whether "
          "hooks ran at all and which input they received.")
    return 1


def prompt_for(exe: str) -> str:
    """The prompt as it can be passed to `exe`. A Copilot installed through npm on Windows is a
    `copilot.cmd`, and cmd.exe re-parses a batch file's arguments, ending the command at a newline
    (sota-code-security rules/01 §3), so there the prompt goes on one line and must hold no
    character cmd.exe interprets inside double quotes."""
    if not exe.lower().endswith((".cmd", ".bat")):
        return PROMPT
    one = " ".join(PROMPT.split("\n")).strip()
    bad = sorted(set(one) & set('"%!^\r'))
    if bad:
        raise ValueError("cannot pass the prompt through %s: it holds %r" % (exe, "".join(bad)))
    return one


def run_copilot(d: str, timeout: int) -> str | None:
    exe = shutil.which("copilot")
    if not exe:
        return None
    try:
        prompt = prompt_for(exe)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return ""
    cmd = [exe, "-p", prompt, "--trust-folder", *PERMS, "--no-ask-user", "-s"]
    try:
        p = subprocess.run(cmd, cwd=d, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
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
    gives 1; no copilot at all gives 2. One that drops prompt-time context gives 0 with only the
    prompt rows no. One ignoring exit 2 gives 1 with both exit-2 rows NO; one that rewrites
    the library command (as a real model did) gives 2 with that row "not measured". The dual rows
    must stay yes where only top-level keys are read. The honour case runs in a folder whose name holds a space and a `$`, so
    the hook commands' quoting is exercised end to end. The fake Copilot is a POSIX script: the
    Windows command form is checked as strings here, and measured only by a run on Windows."""
    bad = 0
    yes4 = {"Claude-format post-tool": "yes", "Copilot-format post-tool": "yes",
            "Claude-format prompt": "yes", "Copilot-format prompt": "yes",
            "Plain-text-format prompt": "yes", "hook answered the new file": "yes",
            "new file note reached": "yes", "hook answered the changed file": "yes", "changed file note reached": "yes",
            "claude-pre saw the new file": "'Write' with content, file_path",
            "claude-pre saw the changed file": "'Edit' with file_path, new_string, old_string",
            "copilot-pre saw the new file": "'create' with file_text, path",
            "Dual-format prompt": "yes", "Dual-format pre-tool": "yes", "Dual-format post-tool": "yes"}
    expect = {
        "honour": dict(yes4, **{"library hook refusal": "yes", "Claude-format exit-2": "yes",
                                "Claude-format JSON deny": "yes", "Copilot-format JSON deny": "yes"}),
        "no-exit2": dict(yes4, **{"library hook refusal": "NO", "Claude-format exit-2": "NO",
                                  "Claude-format JSON deny": "yes", "Copilot-format JSON deny": "yes"}),
        "rewrite": dict(yes4, **{"library hook refusal": "not measured", "Claude-format exit-2": "yes",
                                 "Claude-format JSON deny": "yes"}),
        "no-claude-json": {"library hook refusal": "yes", "Claude-format exit-2": "yes",
                           "Claude-format JSON deny": "NO",
                           "Copilot-format JSON deny": "yes", "Claude-format post-tool": "no",
                           "Copilot-format post-tool": "yes", "Claude-format prompt": "no",
                           "Plain-text-format prompt": "no", "hook answered the new file": "yes",
                           "new file note reached": "yes", "changed file note reached": "yes",
                           "Copilot-format prompt": "yes", "Dual-format prompt": "yes",
                           "Dual-format pre-tool": "yes", "Dual-format post-tool": "yes"},
        "no-prompt-context": dict(yes4, **{"library hook refusal": "yes",
                                           "Claude-format prompt": "no",
                                           "Copilot-format prompt": "no",
                                           "Plain-text-format prompt": "no",
                                           "Dual-format prompt": "no"}),
        "edit-fields": dict(yes4, **{"claude-pre saw the new file": "'Write' with file_text, path",
                                     "claude-pre saw the changed file": "'Edit' with new_str, old_str, path",
                                     "hook answered the changed file": "yes", "changed file note reached": "yes"}),
        "unread-text": dict(yes4, **{"claude-pre saw the new file": "'Write' with body, path",
                                     "claude-pre saw the changed file": "'Edit' with body, path",
                                     "hook answered the new file": "NO, only a general note",
                                     "new file note reached": "not measured",
                                     "hook answered the changed file": "NO, it ran but",
                                     "changed file note reached": "not measured"}),
        "unknown-fields": dict(yes4, **{"claude-pre saw the new file": "'Write' with body, target",
                                        "claude-pre saw the changed file": "'Edit' with body, target",
                                        "hook answered the new file": "NO, it ran but", "new file note reached": "not measured",
                                        "hook answered the changed file": "NO, it ran but",
                                        "changed file note reached": "not measured"}),
        "shell-edit": dict(yes4, **{"claude-pre saw the new file": "'Bash' with command",
                                    "claude-pre saw the changed file": "'Bash' with command",
                                    "copilot-pre saw the new file": "'bash' with command",
                                    "hook answered the new file": "not measured: the model wrote", "new file note reached": "not measured",
                                    "hook answered the changed file": "not measured: the model wrote",
                                    "changed file note reached": "not measured"}),
        "ignore": {"hooks from .claude/settings.json ran": "none",
                   "hooks from .github/hooks/probe.json ran": "none"},
    }

    def check(name: str, ok: bool) -> None:
        nonlocal bad
        print("  self-test %-32s %s" % (name, "ok" if ok else "FAIL"))
        bad += not ok

    # The pure parts, which the fake Copilot below cannot reach.
    # 2026-12-10: the run must pre-approve every probe command and its redirect, and nothing wider
    check("permissions fit the commands", "shell" not in PERMS and "write" in PERMS
          and all(c.startswith("echo ") and " > " in c for _k, c, _m in CMDS)
          and PERMS.count("--allow-tool") == len(PERMS) // 2)
    check("report keys fit the column", max(len("%s-format %s context reached the model" % k)
                                            for k in CTX) < KEYW
          and len("library code-rules hook answered the changed file") < KEYW)
    check("windows command: plain path", hook_command(
        ["C:\\Py\\python.exe", "C:\\t\\probe.py"], "x", windows=True) == "C:/Py/python.exe C:/t/probe.py x")
    try:
        hook_command(["C:\\Program Files\\Py\\python.exe"], None, windows=True)
        spaced = os.name == "nt"   # only Windows can shorten it to an 8.3 name
    except ValueError:
        spaced = True
    check("windows command: unshortenable space", spaced)
    one = prompt_for("C:\\npm\\copilot.cmd")
    check("prompt through copilot.cmd", "\n" not in one and '"' not in one and prompt_for("copilot") == PROMPT)
    tmp = tempfile.mkdtemp(prefix="sota-copilot-selftest-")
    try:
        build(tmp)
        with open(os.path.join(tmp, ".github", "hooks", "probe.json"), encoding="utf-8") as f:
            hs = [h for lst in json.load(f)["hooks"].values() for h in lst]
        with open(os.path.join(tmp, ".claude", "settings.json"), encoding="utf-8") as f:
            cl = json.dumps(json.load(f))
        check("copilot hooks carry bash and powershell", len(hs) == 3 and all(
            h.get("powershell") and h.get("powershell") == h.get("bash") for h in hs))
        check("library hook needs no env binary", "env -u" not in cl and "libhook.py" in cl)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    for mode, want in (("honour", 0), ("no-claude-json", 0), ("no-prompt-context", 0), ("ignore", 1),
                       ("no-exit2", 1), ("rewrite", 2), ("edit-fields", 0), ("unread-text", 0), ("unknown-fields", 0), ("shell-edit", 0)):
        tmp = tempfile.mkdtemp(prefix="sota-copilot-selftest-")
        try:
            b = os.path.join(tmp, "bin")
            os.makedirs(b)
            fake = os.path.join(b, "copilot")
            with open(fake, "w", encoding="utf-8") as f:
                f.write("#!%s\n%s" % (sys.executable, FAKE_COPILOT.split("\n", 1)[1]))
            os.chmod(fake, 0o755)
            d = os.path.join(tmp, "probe dir $HOME" if mode == "honour" else "probe")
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
            check("%s exit %d (want %d)" % (mode, p.returncode, want), ok)
            if not ok:
                print(p.stdout + p.stderr)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    env = dict(os.environ, PATH=tempfile.gettempdir())
    p = subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, capture_output=True,
                       text=True, timeout=60)
    check("no-copilot exit %d (want 2)" % p.returncode, p.returncode == 2)
    print("self-test: %s (18 cases)" % ("PASS" if not bad else "FAIL"))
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
    for hook in (LIB_HOOK, CODE_HOOK):
        if not os.path.isfile(hook):
            print("cannot find %s beside this script" % hook, file=sys.stderr)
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
        try:
            build(d)
        except ValueError as e:
            print("Not measured: %s" % e, file=sys.stderr)
            return 2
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
        try:
            build(d)
        except ValueError as e:
            print("Not measured: %s" % e, file=sys.stderr)
            return 2
        print("Running one non-interactive Copilot CLI session in %s (up to %ds) ..." % (d, timeout))
        reply = run_copilot(d, timeout)
        if reply == "":
            rc = 2
            print("Not measured: copilot did not run to completion (the reason is above).")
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
