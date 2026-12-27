#!/usr/bin/env python3
"""Every Python hook, and the MCP server, speaks UTF-8 whatever encoding the machine is set to.

Claude Code sends the event as UTF-8 JSON. `sys.stdin` decodes with the locale's encoding, so on a
cp1252 machine one curly quote in a command raised UnicodeDecodeError and the hook allowed the
command unchecked (measured 2026-12-23 with PYTHONIOENCODING=cp1252). Each hook is given the same
event twice, under UTF-8 and under cp1252, and must answer the same. The event holds U+201D, whose
last UTF-8 byte (0x9D) cp1252 does not define.

The MCP server had both halves: it also WROTE with the machine's encoding, so serving a rules file
that holds an arrow raised UnicodeEncodeError. It is asked for one, with a curly quote in the request.

The hook list is globbed, so a new hook is covered, or fails here, without editing this file.
Exit: 0 all agree; 1 a hook differs, or crashed; an empty list also fails.
"""
import glob
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CURLY = "\u201cx\u201d"
# A command each PreToolUse hook reacts to; the other hooks get their own event.
REACTS = {
    "zsh-equals-hook.py": ("PreToolUse", "Bash", {"command": "echo =cat " + CURLY}),
    "action-rules-hook.py": ("PreToolUse", "Bash", {"command": "git commit -S -m " + CURLY}),
    "memory-guard-hook.py": ("PreToolUse", "Bash", {"command": "echo " + CURLY}),
    "code-rules-hook.py": ("PostToolUse", "Write", {
        "file_path": "/x/app.py",
        "content": "import requests\ndef f(url):\n    return requests.get(url)  # " + CURLY + "\n"}),
}
MUST_REACT = {"zsh-equals-hook.py", "action-rules-hook.py", "code-rules-hook.py"}
CRASH = ("internal error", "UnicodeDecodeError", "could not parse", "this time")


def run(hook, encoding, home):
    event, tool, tool_input = REACTS.get(os.path.basename(hook), ("Stop", "Bash", {"command": CURLY}))
    # The same session id in a separate state directory per run: some hooks speak once per session.
    payload = json.dumps({"session_id": "enc", "hook_event_name": event, "tool_name": tool, "cwd": home,
                          "tool_input": tool_input, "last_assistant_message": CURLY}, ensure_ascii=False)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SOTA_", "CLAUDE", "PYTHON", "AI_AGENT"))}
    env.update(HOME=home, TMPDIR=home, CLAUDE_CONFIG_DIR=home, SHELL="/bin/zsh",
               PYTHONIOENCODING=encoding, PYTHONUTF8="0")
    p = subprocess.run([sys.executable, hook], input=payload.encode("utf-8"), env=env, cwd=home,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    text = (p.stdout + p.stderr).decode("utf-8", "replace").replace(home, "HOME")
    return p.returncode, text


def mcp_problem():
    """Why the MCP server fails under cp1252, or "" when it serves a file with non-ASCII text."""
    calls = [{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": CURLY}},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
              "params": {"name": "get_skill", "arguments": {"name": "sota"}}}]
    data = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in calls).encode("utf-8")
    env = dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
    p = subprocess.run([sys.executable, os.path.join(HERE, "sota-mcp-server.py")], input=data, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    try:
        got = {m["id"]: json.dumps(m, ensure_ascii=False)
               for m in map(json.loads, p.stdout.decode("utf-8").splitlines())}
    except ValueError as e:
        return "its reply is not UTF-8 JSON: %s" % e
    if CURLY not in got.get(1, ""):
        return "the curly quote did not survive the round trip: %s" % got.get(1, "no reply")[:160]
    if "\u2192" not in got.get(2, ""):
        return "no arrow in the served file: %s" % (got.get(2) or p.stderr.decode("utf-8", "replace"))[-160:]
    return ""


def main():
    hooks = sorted(glob.glob(os.path.join(HERE, "*-hook.py")))
    if not hooks:
        print("no *-hook.py found beside this script")
        return 1
    bad = 0
    for hook in hooks:
        name, out = os.path.basename(hook), {}
        for encoding in ("utf-8", "cp1252"):
            with tempfile.TemporaryDirectory() as home:
                out[encoding] = run(hook, encoding, os.path.realpath(home))
        why = ""
        if any(c in out["cp1252"][1] for c in CRASH):
            why = "failed to read the event: " + out["cp1252"][1].strip()[:160]
        elif out["utf-8"][0] != out["cp1252"][0]:
            why = "exit %d under UTF-8, %d under cp1252" % (out["utf-8"][0], out["cp1252"][0])
        elif bool(out["utf-8"][1]) != bool(out["cp1252"][1]):
            why = "speaks under one encoding only"
        elif name in MUST_REACT and not out["utf-8"][1]:
            why = "said nothing under either: the event no longer exercises it"
        bad += bool(why)
        print("%-5s %s%s" % ("FAIL" if why else "ok", name, ": " + why if why else ""))
    why = mcp_problem()
    bad += bool(why)
    print("%-5s sota-mcp-server.py%s" % ("FAIL" if why else "ok", ": " + why if why else ""))
    print("%d of %d scripts speak UTF-8" % (len(hooks) + 1 - bad, len(hooks) + 1))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
