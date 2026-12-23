#!/usr/bin/env python3
"""session-load-audit.py — what a Claude Code session actually loaded from this library, read from
its transcript: skills invoked, rules files read or searched (and by which tool), whether each
file's Audit checklist was read and re-read after the last edit, and which of its runnable probes
were executed.

  python3 scripts/session-load-audit.py TRANSCRIPT.jsonl [MORE.jsonl ...]  # one session; subagents
                                                                         # beside it are found
  python3 scripts/session-load-audit.py --cwd /path/to/project            # newest session for that dir
  python3 scripts/session-load-audit.py --cwd DIR --diff BASE [--repo R]  # + probes over the built code
  python3 scripts/session-load-audit.py --diff BASE --show-hits           # PRIVATE: where each new hit is
  python3 scripts/session-load-audit.py --json ...                        # machine-readable
  python3 scripts/session-load-audit.py --self-test

WHY. /sota-report check E asks "was it loaded?" with the transcript as evidence, in both
directions, and the intake cannot see the session (docs/FIELD-REPORT-PROMPT.md). Done by hand it
went wrong twice: a "never opened" file had been read 22 hours later to write the report, and an
appendix was retyped. This makes the answer a re-runnable artifact.

WHAT IT CAN AND CANNOT SAY. The transcript half proves PROCESS: a file was read, its checklist
lines were inside the range read, a probe ran as published. A re-read is not compliance. The
--diff half looks at the ARTIFACT: every runnable checklist probe over the files changed since
BASE, hits counted on added lines only, joined with the transcript into loaded x new-hit. A hit is
a lead (first real run: 4 of 9 sampled were real; untracked files count whole, and since 2026-12-12 a
hit in one older than the transcript is tabled pre-existing, by mtime), no hit is not compliance (only the items with a
runnable probe can hit; the count is printed), and the per-item "was it followed" is the bounded
verdict walk /sota-report check E2 asks for.

HOOKS (2026-11-18). A "Hooks that acted" section counts what each library hook (scripts/*-hook.py)
did: refusals (a tool result carrying "hook error:"), context notes and Stop blocks (an attachment
whose stdout holds the hook's JSON), and errors. For a note that names rules files it says whether
each was read after the note, only before it, or never, and `late` (2026-12-12) when the read came
only after a later write to a file the noted call wrote; for a signing refusal by the action-rules
hook, whether the PIN counter or signing config was read, or the person asked, before the retry.
Claude Code records a hook run only when the hook printed something, so a silent hook leaves no
trace: a row of zeros cannot tell "never triggered" from "not registered".

THREE INSTRUMENT TRAPS IT HANDLES (each would otherwise lie):
  1. A tool call is written more than once (subagent and resumed-session copies; measured
     2026-10-22 over 1,840 transcripts, ~2x). Everything is keyed by unique tool_use id.
  2. Library files are often read with `cat`/`sed`/`grep` through Bash, not the Read tool. Counting
     only Skill/Read calls reports a loaded file as unloaded. Bash commands are parsed too; a
     mention it cannot resolve (a path built from a variable) is COUNTED, never dropped.
  3. Checklist line positions come from THIS checkout, which may differ from the text the session
     loaded. The library commit is printed so the reader can tell.

ENVIRONMENT. --cwd looks under $CLAUDE_CONFIG_DIR/projects (default ~/.claude/projects).

PRIVACY (default, deliberate). Output carries library-relative paths, tool names, tool_use ids,
timestamps, counts and the EXTENSIONS of edited non-library files. Never command text, project
paths, file contents or the transcript's directory. It is meant to be pasted into a field report.

Exit: 0 report written, 2 usage error or unreadable transcript.
"""
# FLOOR: python3 3.9, the /usr/bin/python3 a stock Mac ships (3.9.6 on macOS 26 and 27), and so
# the two modules this loads. No dataclass(slots=/kw_only=), `match`, zip(strict=) or other 3.10+
# feature: `slots=True` alone kept /sota-report from running on every stock Mac until 2026-12-02.
# `X | None` annotations are fine only because of the __future__ import below. CI's macOS leg
# runs the self-tests under /usr/bin/python3.
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    if spec is None or spec.loader is None:
        raise SystemExit(f"session-load-audit: cannot load scripts/{file}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ccp = _load("ccp", "check-checklist-probes.py")          # probe extraction, same as the gates
cpf = _load("cpf", "check-probe-fixtures.py")            # probe ids, same as the fixture tree
arh = _load("arh", "action-rules-hook.py")               # the signing classifier, same as the hook

LIB_PATH = re.compile(r"skills/sota[\w-]*(?:/[\w.*-]+)*/?")
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
READERS = {"cat", "sed", "head", "tail", "less", "more", "bat", "nl", "awk", "view"}
SEARCHERS = {"grep", "rg", "ugrep", "egrep", "fgrep", "ag", "ack", "git"}
SEGMENT_OPS = {"|", "||", "&&", ";", "&", "|&", "\n"}
# The router's language rule (cross-cutting rule 1), as an extension heuristic only.
EXT_SKILL = {
    ".py": "sota-python", ".go": "sota-golang", ".rs": "sota-rust", ".java": "sota-jvm",
    ".kt": "sota-jvm", ".kts": "sota-jvm", ".cs": "sota-dotnet", ".php": "sota-php",
    ".rb": "sota-ruby", ".swift": "sota-swift", ".c": "sota-c-cpp", ".h": "sota-c-cpp",
    ".cc": "sota-c-cpp", ".cpp": "sota-c-cpp", ".hpp": "sota-c-cpp", ".js": "sota-javascript-typescript",
    ".mjs": "sota-javascript-typescript", ".cjs": "sota-javascript-typescript",
    ".ts": "sota-javascript-typescript", ".tsx": "sota-javascript-typescript",
    ".jsx": "sota-javascript-typescript", ".sh": "sota-shell-scripting", ".bash": "sota-shell-scripting",
    ".ps1": "sota-shell-scripting",
}


@dataclass
class Call:
    """One unique tool_use, validated at the boundary: only the fields this script reads."""
    id: str
    name: str
    ts: str
    turn: int
    file_path: str = ""
    offset: int | None = None
    limit: int | None = None
    command: str = ""
    skill: str = ""
    is_error: bool | None = None


@dataclass(frozen=True)
class Access:
    call_id: str
    ts: str
    turn: int
    tool: str          # Skill | Read | Bash:<verb> | Edit
    kind: str          # invoke | read | search | count | edit | other
    lines: tuple[int, int] | None = None   # 1-based inclusive range read, None = unknown
    whole: bool = False


@dataclass(frozen=True)
class HookEvent:
    """One act of a library hook, read from the transcript (attachments and tool results)."""
    ts: str
    hook: str          # script name, e.g. action-rules-hook.py
    kind: str          # ran | refused | context | block | error
    tool_use_id: str
    text: str          # what the hook said (refusal reason or context); never printed in full


@dataclass
class Session:
    calls: list[Call] = field(default_factory=list)
    hooks: list[HookEvent] = field(default_factory=list)
    prompts: int = 0
    raw_tool_use_blocks: int = 0
    files: list[str] = field(default_factory=list)
    sha256: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ parsing

def _is_prompt(entry: dict) -> bool:
    if entry.get("type") != "user" or entry.get("isMeta"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return bool(content.strip())
    if isinstance(content, list):
        kinds = {c.get("type") for c in content if isinstance(c, dict)}
        return "text" in kinds and "tool_result" not in kinds
    return False


def _int(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


# The library's own hooks: every scripts/*-hook.py. A hook's run is an attachment that carries its
# command; a refusal by exit 2 carries "[<command>]" in the tool result, and a refusal by JSON
# decision carries only its reason, which for the action-rules hook starts "sota action-rules:".
LIB_HOOKS = sorted(p.name for p in (ROOT / "scripts").glob("*-hook.py"))
HOOK_IN = re.compile(r"([\w-]+-hook\.py)")
# Claude Code records a hook_success only when the hook printed something (measured 2026-11-18:
# all 966 hook_success records in a session had stdout, and a hook that ran on every Bash call
# silently left none), so a silent run is invisible: acts and errors are countable, runs are not.
HOOK_ATTACH = {"hook_success": "ran", "hook_non_blocking_error": "error", "hook_cancelled": "error",
               "hook_blocking_error": "refused"}


def _hook_name(text: str) -> str:
    m = HOOK_IN.search(text or "")
    if m and m.group(1) in LIB_HOOKS:
        return m.group(1)
    return "action-rules-hook.py" if "sota action-rules:" in (text or "") else ""


def _hook_attachment(e: dict, ts: str) -> list[HookEvent]:
    a = e.get("attachment")
    if not isinstance(a, dict) or a.get("type") not in HOOK_ATTACH:
        return []
    hook = _hook_name(str(a.get("command") or ""))
    if not hook:
        return []
    tid = str(a.get("toolUseID") or "")
    kind = HOOK_ATTACH[a["type"]]
    out = [] if kind == "ran" else [HookEvent(ts, hook, kind, tid, "")]
    try:
        o = json.loads(a.get("stdout") or "")
    except (TypeError, ValueError):
        o = None
    if isinstance(o, dict):
        hso = o.get("hookSpecificOutput") if isinstance(o.get("hookSpecificOutput"), dict) else {}
        if hso.get("permissionDecision") == "deny":
            out.append(HookEvent(ts, hook, "refused", tid, str(hso.get("permissionDecisionReason") or "")))
        # An "ask" hands the decision to the permission layer: the transcript records the hook's answer
        # but not how it was resolved (a prompt the person answered, or a mode that resolved it). A guard
        # whose only verb is ask (memory-guard-hook.py) read as zero acts before 2026-12-01.
        if hso.get("permissionDecision") == "ask":
            out.append(HookEvent(ts, hook, "asked", tid, str(hso.get("permissionDecisionReason") or "")))
        if isinstance(hso.get("additionalContext"), str) and hso["additionalContext"].strip():
            out.append(HookEvent(ts, hook, "context", tid, hso["additionalContext"]))
        if o.get("decision") == "block":
            out.append(HookEvent(ts, hook, "block", tid, str(o.get("reason") or "")))
    return out


def parse(paths: Sequence[Path]) -> Session:
    s = Session()
    hook_seen: dict[tuple[str, str, str, str], HookEvent] = {}
    seen: dict[str, Call] = {}
    errors: dict[str, bool] = {}
    prompt_ts: set[str] = set()
    pending: list[tuple[str, dict]] = []
    for p in paths:
        data = p.read_bytes()
        s.files.append(p.name)
        s.sha256.append(hashlib.sha256(data).hexdigest()[:16])
        # Lenient on purpose (code-security rules/01 §1 asks for strict decoding of untrusted input):
        # a transcript is local, harness-written JSONL, and one bad byte must cost one record, not
        # the whole audit. A replaced character cannot create a library path that was not there.
        for raw in data.decode("utf-8", "replace").splitlines():
            try:
                e = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(e, dict):
                continue
            ts = e.get("timestamp") if isinstance(e.get("timestamp"), str) else ""
            if _is_prompt(e) and ts:
                prompt_ts.add(ts)
            for ev in _hook_attachment(e, ts):
                # a refusal is keyed like the tool result that also records it, so it counts once
                key = (ev.hook, ev.kind, ev.tool_use_id or ts,
                       "" if ev.kind == "refused" else str(e.get("attachment", {}).get("hookName")))
                if key not in hook_seen or (ts and (not hook_seen[key].ts or ts < hook_seen[key].ts)):
                    hook_seen[key] = ev
            content = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
            if not isinstance(content, list):
                continue
            for c in content:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "tool_use" and isinstance(c.get("id"), str):
                    s.raw_tool_use_blocks += 1
                    pending.append((ts, c))
                elif c.get("type") == "tool_result" and isinstance(c.get("tool_use_id"), str):
                    if isinstance(c.get("is_error"), bool):
                        errors[c["tool_use_id"]] = c["is_error"]
                    body = c.get("content")
                    text = body if isinstance(body, str) else json.dumps(body)
                    if "hook error:" in text[:200]:
                        hook = _hook_name(text[:400])
                        if hook:
                            key = (hook, "refused", c["tool_use_id"], "")
                            if key not in hook_seen or (ts and (not hook_seen[key].ts or ts < hook_seen[key].ts)):
                                hook_seen[key] = HookEvent(ts, hook, "refused", c["tool_use_id"], text[:4000])
    prompts = sorted(prompt_ts)
    s.prompts = len(prompts)
    for ts, c in pending:
        cid, inp = c["id"], c.get("input") if isinstance(c.get("input"), dict) else {}
        prev = seen.get(cid)
        if prev is not None:
            if ts and (not prev.ts or ts < prev.ts):   # a re-stamped copy: keep the earliest
                prev.ts = ts
            continue
        seen[cid] = Call(
            id=cid, name=str(c.get("name") or ""), ts=ts, turn=0,
            file_path=str(inp.get("file_path") or inp.get("notebook_path") or ""),
            offset=_int(inp.get("offset")), limit=_int(inp.get("limit")),
            command=str(inp.get("command") or ""), skill=str(inp.get("skill") or ""))
    for call in seen.values():
        call.turn = sum(1 for t in prompts if t <= call.ts) if call.ts else 0
        call.is_error = errors.get(call.id)
    s.calls = sorted(seen.values(), key=lambda c: (c.ts, c.id))
    s.hooks = sorted(hook_seen.values(), key=lambda h: (h.ts, h.hook, h.kind))
    return s


# ------------------------------------------------------------------ classification

def lib_rel(token: str) -> str | None:
    m = LIB_PATH.search(token)
    return m.group(0).rstrip("/") if m else None


def _lib_cwd(seg: Sequence[str]) -> str | None:
    """The library directory a `cd` segment enters, as a `skills/...` prefix, else None.
    `cd ~/.claude/skills` carries no `skills/` token, so before 2026-11-15 every read made
    relative to it (`cd ~/.claude/skills && awk … sota-rust/rules/03-….md`) was neither listed
    nor counted as unresolved (field report 2026-11-15, F2)."""
    args = list(seg[seg.index("cd") + 1:]) if "cd" in seg else []
    args = [a for a in args if not a.startswith("-")]
    if not args:
        return None
    arg = args[0].rstrip("/")
    if re.search(r"(^|/)skills$", arg):
        return "skills"
    return lib_rel(arg + "/")


# A path assigned to a variable and read through it (`F=<rules file>; sed -n 1,80p "$F"`, `S=<dir>; sed
# $S/09-x.md`) was a mention without a reader before 2026-11-21: two field reports that day read rules
# files this way, and the audit listed one as `Bash:?` while its hooks table said "never read".
_ASSIGN_WORD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_VAR_REF = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")


def _script_reads(text: str, path: str) -> bool:
    """A script reads PATH: `open('<path>')` without a write mode, `Path('<path>').read_text()`,
    `readFileSync('<path>')`."""
    q = re.escape(path)        # matched as the END of the quoted argument (`'/home/u/.claude/skills/…'`)
    return re.search(r"(?:open|Path|readFileSync)\(\s*[rbf]?['\"][^'\"\n]*%s['\"]\s*(?:\)|,\s*['\"]r)" % q, text) is not None


def _lib_candidate(tok: str, cwd: str | None) -> str | None:
    """A token naming a library path: as written when it carries `skills/`, or relative to a
    library directory entered with `cd` earlier in the same command."""
    if "skills/" in tok:
        return tok
    if not cwd or tok.startswith(("/", "~", "$", "-")) or "/" not in tok and not tok.endswith(".md"):
        return None
    cand = cwd + "/" + (tok[2:] if tok.startswith("./") else tok)
    return cand if lib_rel(cand) else None


_HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")


def _unquoted_at(line: str, pos: int) -> bool:
    quote = None
    for ch in line[:pos]:
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"":
            quote = ch
    return quote is None


def _split_heredocs(cmd: str) -> tuple[str, list[str]]:
    """(the command without its heredoc bodies, the bodies). A path inside a body is text fed to a
    command (a report being written, a script's source), not a read by the word that starts the
    body's line: before 2026-11-14 a report written through `cat > r.md <<'EOF'` listed every rules
    file it named as an access by `Bash:<its first word>`. `<<<` here-strings are not heredocs."""
    out: list[str] = []
    bodies: list[str] = []
    pending: list[tuple[bool, str]] = []
    cur: list[str] = []
    for ln in cmd.split("\n"):
        if pending:
            dash, delim = pending[0]
            if (ln.lstrip("\t") if dash else ln) == delim:
                bodies.append("\n".join(cur))
                cur = []
                pending.pop(0)
            else:
                cur.append(ln)
            continue
        out.append(ln)
        # only an unquoted `<<WORD` opens a heredoc: `grep -n '<<EOF' a.sh` does not (sibling sweep
        # 2026-11-21: every later line, real reads included, was taken as a body)
        pending += [(m.group(1) == "-", m.group(3)) for m in _HEREDOC.finditer(ln) if _unquoted_at(ln, m.start())]
    if cur:
        bodies.append("\n".join(cur))
    return "\n".join(out), bodies


def _segments(cmd: str) -> list[tuple[list[str], str]]:
    """Each simple command with the operator that follows it ('|' means its output is filtered)."""
    lex = shlex.shlex(cmd.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    try:
        toks = list(lex)
    except ValueError:
        toks = cmd.split()
    segs: list[tuple[list[str], str]] = []
    cur: list[str] = []
    for t in toks:
        if t in SEGMENT_OPS:
            if cur:
                segs.append((cur, t))
            cur = []
        else:
            cur.append(t)
    if cur:
        segs.append((cur, ""))
    return segs


def _downstream(seg: Sequence[str], rng: tuple[int, int] | None, whole: bool, nlines: int
                ) -> tuple[str, tuple[int, int] | None, bool]:
    """A reader piped into another command: `| head -n N` bounds it, `| grep` makes it a search,
    anything else makes the range unknown. `cat f | head -400` is NOT a whole-file read."""
    verb = _verb(seg)
    if verb in {"head", "tail"} and rng is not None:
        sub, _ = _range(verb, seg, rng[1] - rng[0] + 1)
        if sub is None:
            return "read", None, False
        lo = rng[0] + sub[0] - 1
        hi = rng[0] + sub[1] - 1
        return "read", (lo, hi), lo <= 1 and hi >= nlines
    if verb in SEARCHERS:
        return "search", None, False
    return "read", None, False


def _verb(seg: Sequence[str]) -> str:
    words = [w for w in seg if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w)]
    while words and words[0] in {"command", "env", "sudo", "time", "nice", "xargs", "do", "then",
                                 "else", "elif", "if", "while", "until", "!", "(", "{", "$("}:
        words = words[1:]
    return os.path.basename(words[0]) if words else ""


def _range(verb: str, seg: Sequence[str], nlines: int) -> tuple[tuple[int, int] | None, bool]:
    """Line range a reader printed, as far as it can be known statically."""
    text = " ".join(seg)
    if verb in {"cat", "less", "more", "bat", "nl", "view"}:
        return (1, nlines), True
    if verb == "sed" and not re.search(r"\s-i", text):
        m = re.search(r"(\d+)\s*,\s*(\d+)\s*p", text)
        if m:
            return (int(m.group(1)), int(m.group(2))), False
        m = re.search(r"(\d+)\s*,\s*\$\s*p", text)
        if m:
            return (int(m.group(1)), nlines), False
        return None, False
    if verb == "head":
        m = re.search(r"-n\s*(\d+)|-(\d+)\b", text)
        n = int(next(g for g in m.groups() if g)) if m else 10
        return (1, min(n, nlines)), n >= nlines
    if verb == "tail":
        m = re.search(r"-n\s*\+(\d+)|\+(\d+)\b", text)
        if m:
            start = int(next(g for g in m.groups() if g))
            return (start, nlines), start <= 1
        m = re.search(r"-n\s*(\d+)|-(\d+)\b", text)
        n = int(next(g for g in m.groups() if g)) if m else 10
        return (max(1, nlines - n + 1), nlines), n >= nlines
    return None, False


def _nlines(rel: str, lib: Path) -> int:
    try:
        return (lib / rel).read_text(encoding="utf-8").count("\n")
    except OSError:
        return 0


def accesses(s: Session, lib: Path) -> tuple[dict[str, list[Access]], dict[str, int], list[Call], list[Call]]:
    by_file: dict[str, list[Access]] = {}
    other: dict[str, int] = {"unresolved library mentions": 0, "directory or glob searches": 0,
                             "non-library skills invoked": 0}
    edits: list[Call] = []
    bash: list[Call] = []
    for c in s.calls:
        if c.name == "Skill":
            name = c.skill.split(":", 1)[-1]
            if name.startswith("sota"):
                by_file.setdefault(f"skills/{name}/SKILL.md", []).append(
                    Access(c.id, c.ts, c.turn, "Skill", "invoke"))
            else:
                other["non-library skills invoked"] += 1
        elif c.name in {"Read", "Grep", "Glob"} or c.name in EDIT_TOOLS:
            rel = lib_rel(c.file_path)
            if c.name in EDIT_TOOLS:
                edits.append(c)
            if not rel or not rel.endswith(".md"):
                continue
            if c.name in EDIT_TOOLS:
                by_file.setdefault(rel, []).append(Access(c.id, c.ts, c.turn, c.name, "edit"))
            elif c.name == "Read":
                n = _nlines(rel, lib)
                start = c.offset or 1
                end = min(n, start + (c.limit or 2000) - 1) if n else start + (c.limit or 2000) - 1
                by_file.setdefault(rel, []).append(
                    Access(c.id, c.ts, c.turn, "Read", "read", (start, end), start <= 1 and end >= n > 0))
        elif c.name == "Bash":
            bash.append(c)
            if "skills" not in c.command:
                continue
            outside, bodies = _split_heredocs(c.command)
            for body in bodies:
                for tok in sorted(set(re.findall(r"\S*skills/\S+", body))):
                    rel = lib_rel(tok.strip("`'\"()[]{},;:."))
                    if rel and rel.endswith(".md") and "*" not in rel and (lib / rel).is_file():
                        # a script that opens the file reads it whole (sibling sweep 2026-11-21: a
                        # `python3 - <<EOF … open(<rules file>).read()` counted as "not loaded")
                        read = _script_reads(body, rel)
                        by_file.setdefault(rel, []).append(
                            Access(c.id, c.ts, c.turn, "Bash:heredoc", "read" if read else "other",
                                   (1, _nlines(rel, lib)) if read else None, read))
            segs = _segments(outside)
            cwd: str | None = None              # a `cd` into the library earlier in this command
            loops: dict[str, list[str]] = {}    # `for VAR in <library paths>` -> those paths
            used: set[str] = set()
            entered = resolved = False
            env: dict[str, str] = {}            # `F=<path>` earlier in this command -> `$F`, `${F}`
            for i, (seg, op) in enumerate(segs):
                seg = [_VAR_REF.sub(lambda m, env=env: env.get(m.group(1) or m.group(2), m.group(0)), t) for t in seg]
                if seg and all(_ASSIGN_WORD.match(t) for t in seg):
                    env.update(t.split("=", 1) for t in seg)
                verb = _verb(seg)
                if verb in ("cd", "pushd"):
                    cwd = _lib_cwd([("cd" if w == "pushd" else w) for w in seg])
                    entered = entered or cwd is not None
                    continue
                if verb == "for" and len(seg) >= 3 and seg[seg.index("for") + 2:seg.index("for") + 3] == ["in"]:
                    k = seg.index("for")
                    loops[seg[k + 1]] = [p for p in (_lib_candidate(t, cwd) for t in seg[k + 3:]) if p]
                    continue
                toks = [p for p in (_lib_candidate(t, cwd) for t in seg) if p]
                if verb == "git" and "-C" in seg and seg.index("-C") + 1 < len(seg):
                    gcwd = _lib_cwd(["cd", seg[seg.index("-C") + 1]])     # `git -C <lib> show HEAD:<file>`
                    if gcwd:
                        entered = True
                        toks += [gcwd + "/" + t.split(":", 1)[1] for t in seg if re.match(r"^[^:/\s-][^:\s]*:[^\s]+\.md$", t)]
                for var, paths in loops.items():
                    if any(t in (f"${var}", f"${{{var}}}") for t in seg):
                        toks += paths
                        used.add(var)
                for tok in toks:
                    rel = lib_rel(tok)
                    if rel and (lib / rel).is_file():
                        resolved = True
                    if not rel:
                        other["unresolved library mentions"] += 1
                        continue
                    if not rel.endswith(".md") or "*" in rel:
                        other["directory or glob searches"] += 1
                        continue
                    if not (lib / rel).is_file():
                        other["unresolved library mentions"] += 1
                        continue
                    inplace = verb in {"sed", "perl"} and re.search(r"\s-p?i\b|\s-i", " ".join(seg))
                    if inplace:
                        kind, rng, whole = "edit", None, False
                    elif verb in READERS:
                        kind = "read"
                        n = _nlines(rel, lib)
                        rng, whole = _range(verb, seg, n)
                        if op in {"|", "|&"} and i + 1 < len(segs):
                            kind, rng, whole = _downstream(segs[i + 1][0], rng, whole, n)
                    elif verb == "git" and ("show" in seg or "cat-file" in seg):
                        kind, rng, whole = "read", (1, _nlines(rel, lib)), True    # `git show REV:<file>`
                    elif verb in SEARCHERS:
                        kind, rng, whole = "search", None, False
                    elif verb.startswith("python") and _script_reads(" ".join(seg), rel):
                        kind, rng, whole = "read", (1, _nlines(rel, lib)), True    # `python3 -c "open(<file>)…"`
                    elif op == "|" and i + 1 < len(segs) and segs[i + 1][0][:1] == ["xargs"] \
                            and _verb(segs[i + 1][0]) in READERS:
                        n = _nlines(rel, lib)                                       # `echo <file> | xargs cat`
                        kind, rng, whole = "read", *_range(_verb(segs[i + 1][0]), segs[i + 1][0], n)
                    elif verb == "wc":
                        kind, rng, whole = "count", None, False
                    else:
                        kind, rng, whole = "other", None, False
                    by_file.setdefault(rel, []).append(
                        Access(c.id, c.ts, c.turn, f"Bash:{verb or '?'}", kind, rng, whole))
            for var, paths in loops.items():           # a loop whose body named no reader of $VAR
                if var in used:
                    continue
                for p in paths:
                    rel = lib_rel(p)
                    if rel and rel.endswith(".md") and "*" not in rel and (lib / rel).is_file():
                        resolved = True
                        by_file.setdefault(rel, []).append(
                            Access(c.id, c.ts, c.turn, "Bash:for", "other", None, False))
            if entered and not resolved:               # went into the library, named nothing we resolve
                other["unresolved library mentions"] += 1
    return by_file, other, edits, bash


def checklist_start(rel: str, lib: Path) -> int | None:
    try:
        for i, line in enumerate((lib / rel).read_text(encoding="utf-8").split("\n"), 1):
            if line.startswith("## Audit checklist"):
                return i
    except OSError:
        return None
    return None


def covers_checklist(a: Access, start: int | None) -> str:
    if start is None or a.kind != "read":
        return "no"
    if a.whole:
        return "yes"
    if a.lines is None:
        return "unknown"
    lo, hi = a.lines
    if lo <= start <= hi:
        return "yes"
    if hi > start:            # began inside the checklist: part of it was read
        return "partial"
    return "no"


_SCOPE = re.compile(r"\s\.(?=\s*(?:\||;|&&|$))")


def _probe_body(span: str) -> str:
    """The probe as published, minus its `.` search scope (often replaced by a directory),
    whitespace removed. Matching only the PATTERN over-counts: measured on a real transcript,
    `'math/rand'` matched a survey `rg` of the library that never ran the probe."""
    return re.sub(r"\s+", "", _SCOPE.sub(" ", span))


def probe_runs(rel: str, lib: Path, bash: Sequence[Call]) -> list[tuple[str, list[str]]]:
    try:
        text = (lib / rel).read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    squashed = [(c.id, re.sub(r"\s+", "", c.command)) for c in bash]
    for span in ccp.probes_in(text):
        if ccp.skip_reason(span) is not None:
            continue
        body = _probe_body(span)
        ran = [cid for cid, cmd in squashed if body and body in cmd]
        out.append((cpf.probe_id(rel, span), ran))
    return out


# ------------------------------------------------------------------ diff mode: probes over the built code

MAX_FILES, MAX_BYTES_EACH = 500, 1_000_000
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_HIT = re.compile(r"^(?:\./)?(.+?):(\d+):")
_INCLUDE = re.compile(r"--include=(?:'([^']+)'|\"([^\"]+)\"|(\S+))")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)


def diff_scope(repo: Path, base: str) -> tuple[dict[str, set[int]], str]:
    """{path: added line numbers} for the working tree against BASE, untracked files whole.
    The base is resolved and GUARDED first: an empty comparand silently answers 'clean'."""
    r = _git(repo, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    if r.returncode != 0 or not r.stdout.strip():
        why = _git(repo, "rev-parse", "--verify", f"{base}^{{commit}}").stderr.strip()
        return {}, f"base {base!r} does not resolve to a commit in {repo}: {why or 'no output'}"
    sha = r.stdout.strip()
    d = _git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", sha, "--")
    if d.returncode != 0:
        return {}, f"git diff failed: {d.stderr.strip()}"
    added: dict[str, set[int]] = {}
    cur = None
    for line in d.stdout.split("\n"):
        if line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else None
        elif cur and (m := _HUNK.match(line)):
            start, count = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            if count:
                added.setdefault(cur, set()).update(range(start, start + count))
    u = _git(repo, "ls-files", "--others", "--exclude-standard", "-z")
    for path in filter(None, u.stdout.split("\0")):
        try:
            n = (repo / path).read_bytes().count(b"\n") + 1
        except OSError:
            continue
        added[path] = set(range(1, n + 1))
    return added, ""


def _stage(repo: Path, added: dict[str, set[int]], into: Path) -> tuple[list[str], int]:
    """Copy each changed REGULAR file (no symlink followed) under a size cap. Returns staged, skipped."""
    staged, skipped = [], 0
    for rel in sorted(added):
        src = repo / rel
        if src.is_symlink() or not src.is_file() or src.stat().st_size > MAX_BYTES_EACH:
            skipped += 1
            continue
        dst = into / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        staged.append(rel)
    return staged, skipped


def _applies(span: str, names: Sequence[str]) -> bool:
    globs = [next(g for g in m.groups() if g) for m in _INCLUDE.finditer(span)]
    return not globs or any(fnmatch.fnmatch(os.path.basename(n), g) for n in names for g in globs)


def probe_coverage(lib: Path) -> tuple[int, int]:
    """(checklist items, items carrying >= 1 runnable probe), counted live: the bound on what a
    mechanical pass can say. Measured 2026-11-11: 1,296 of 4,304."""
    items = runnable = 0
    for p in (lib / "skills").glob("*/rules/*.md"):
        t = p.read_text(encoding="utf-8")
        i = t.find("\n## Audit checklist")
        if i < 0:
            continue
        for it in re.split(r"\n(?=- \[ \])", t[i:])[1:]:
            items += 1
            runnable += any(ccp.skip_reason(s) is None for s in ccp.probes_in("\n## Audit checklist\n" + it))
    return items, runnable


def diff_probes(repo: Path, base: str, lib: Path) -> tuple[dict, str]:
    added, err = diff_scope(repo, base)
    if err:
        return {}, err
    if len(added) > MAX_FILES:
        # Untracked files are counted whole (they are what an uncommitted session added), so a repo
        # holding scan output or caches outgrows the cap with no base near enough to help: a field
        # report (2026-11-21) had 78,778 untracked against a 127-file committed diff, and `--diff HEAD`
        # was refused too. Say which part dominates, and the way round it that keeps committed work.
        untracked = len(_git(repo, "ls-files", "--others", "--exclude-standard", "-z").stdout.split("\0")) - 1
        hint = "pass a nearer --diff base"
        if untracked * 2 > len(added):
            hint = (f"{untracked} of them are untracked files, which no base excludes: commit what the session "
                    f"wrote, then run from a clean worktree (git worktree add --detach <dir> HEAD; it sees "
                    f"committed work only; the edit cutoff still matches through the repository's worktree list), or "
                    f"ignore the generated files. Untracked files kept on purpose are not generated: the worktree "
                    f"is the route for them")
        return {}, f"{len(added)} changed files exceeds {MAX_FILES}: {hint}"
    out = {"base": base, "changed_files": len(added), "added_lines": sum(map(len, added.values())),
           "staged_files": 0, "skipped_files": 0, "probes_total": 0, "probes_not_applicable": 0,
           "probes_missing_path": 0, "probes_run": 0, "probes_broken": [], "hits": []}
    out["checklist_items"], out["checklist_items_with_probe"] = probe_coverage(lib)
    # 2026-12-12 field report: 5 of 15 changed files were untracked files older than the session, and
    # their hits read as "not loaded + new hit: routing gap". Count them always; keep each untracked
    # file's mtime (no path) so mark_pre_existing_untracked can table them once the transcript is read.
    mtimes: dict[str, float] = {}
    for path in filter(None, _git(repo, "ls-files", "--others", "--exclude-standard", "-z").stdout.split("\0")):
        try:
            mtimes[path] = (repo / path).stat().st_mtime
        except OSError:
            continue
    out["untracked_files"] = len(mtimes)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "diff"
        stage.mkdir()
        staged, out["skipped_files"] = _stage(repo, added, stage)
        out["staged_files"] = len(staged)
        if not staged:
            return out, ""
        for rel in sorted(str(p.relative_to(lib)) for p in (lib / "skills").glob("*/rules/*.md")):
            text = (lib / rel).read_text(encoding="utf-8")
            for span in ccp.probes_in(text):
                if ccp.skip_reason(span) is not None:
                    continue
                out["probes_total"] += 1
                if not _applies(span, staged):
                    out["probes_not_applicable"] += 1
                    continue
                rc, stdout, stderr = cpf.run_case(span, str(stage))
                pid = cpf.probe_id(rel, span)
                errs = [ln for ln in stderr.splitlines() if ln.strip()]
                only_missing = rc in (2, 123) and errs and all(ccp.MISSING.search(ln) for ln in errs)
                if only_missing and not stdout.strip():
                    # the probe names a path (a workflow dir, package.json) this diff does not touch
                    out["probes_missing_path"] += 1
                    continue
                out["probes_run"] += 1
                if rc not in (0, 1, 123) and not only_missing:
                    out["probes_broken"].append(pid)
                    continue
                new, pre, unattributed, where, umt = 0, 0, 0, [], []
                for line in stdout.splitlines():
                    m = _HIT.match(line)
                    if not m:
                        unattributed += bool(line.strip())
                    elif int(m.group(2)) in added.get(m.group(1), set()):
                        new += 1
                        where.append(f"{m.group(1)}:{m.group(2)}")
                        if m.group(1) in mtimes:
                            umt.append(mtimes[m.group(1)])
                    else:
                        pre += 1
                if new or pre or unattributed:
                    out["hits"].append({"probe": pid, "rules_file": rel, "new": new, "pre_existing": pre,
                                        "unattributed": unattributed, "where": where, "untracked_mtimes": umt})
    return out, ""


# ------------------------------------------------------------------ report

NOTE_CLASS = (("sign", "signs or unlocks with a person's key"), ("registry", "pushes, copies or retags an image"),
              ("ci_edit", "writes a CI pipeline definition"), ("scan", "runs a vulnerability scan"),
              ("gate_chain", "is followed by a command that moves the checkout"),
              ("cmdline_kill", "signals processes selected by their command line"),
              ("secret_read", "reads a secret-looking file"),
              ("prune", "prunes a container store without a label filter"),
              ("release", "publishes a release"))
SIGN_CHECK = re.compile(r"card-status|fido2-token\s+-I|gpgsign", re.I)


def _named_rules(text: str) -> list[str]:
    out: list[str] = []
    for tok in LIB_PATH.findall(text or ""):
        rel = lib_rel(tok.rstrip(".,;:)"))
        # a rules file, or a skill's SKILL.md (the code-rules hook's language note, ROADMAP 99)
        if rel and rel.endswith(".md") and ("/rules/" in rel or rel.endswith("/SKILL.md")) and rel not in out:
            out.append(rel)
    return out


def _same_path(a: str, b: str) -> bool:
    return a == b or a.endswith("/" + b) or b.endswith("/" + a)


def _written_paths(c: "Call | None") -> list[str]:
    """What a call writes: an Edit/Write/NotebookEdit's file, or the source files a Bash command writes
    (the action-rules hook's own src_paths, so the two agree on what a shell write is)."""
    if c is None:
        return []
    if c.name in ("Edit", "Write", "MultiEdit", "NotebookEdit") and c.file_path:
        return [c.file_path]
    if c.name == "Bash" and c.command:
        return arh.src_paths(c.command)
    return []


def hook_report(s: Session, by_file: dict[str, list[Access]], edits: list[Call], bash: list[Call]) -> dict:
    """What each library hook did, and whether the session acted on it.

    A note that names rules files is FOLLOWED when every named file is read (a read, not a search)
    after the note and before the next write to a path the noted call wrote (else LATE); a signing refusal is FOLLOWED when, before the command is issued again, the
    session read the PIN counter or the signing config, or asked the person (AskUserQuestion).
    Follow-through is process, as everything here: a file read is not a rule applied.
    """
    per: dict[str, dict] = {h: {"refused": 0, "asked": 0, "context": 0, "block": 0, "error": 0} for h in LIB_HOOKS}
    acts: list[dict] = []
    calls = {c.id: c for c in s.calls}
    for ev in s.hooks:
        per.setdefault(ev.hook, {"refused": 0, "asked": 0, "context": 0, "block": 0, "error": 0})[ev.kind] += 1
        if ev.kind not in {"refused", "asked", "context", "block"}:
            continue
        act: dict = {"ts": ev.ts, "hook": ev.hook, "kind": ev.kind, "tool_use_id": ev.tool_use_id}
        if ev.hook == "action-rules-hook.py":
            act["classes"] = [k for k, phrase in NOTE_CLASS if phrase in ev.text]
        named = _named_rules(ev.text)
        if named and ev.kind == "context":
            read = [rel for rel in named if any(a.kind in {"read", "invoke"} and a.ts > ev.ts
                                                for a in by_file.get(rel, []))]
            before = [rel for rel in named if rel not in read and any(
                a.kind in {"read", "invoke"} and a.ts <= ev.ts for a in by_file.get(rel, []))]
            act["named"] = named
            act["read_after"] = read
            act["read_before_only"] = before
            # named, never read, but the transcript does touch it (a search, a mention, a reader we
            # cannot parse): "never read" beside a file-table row for it reads as a contradiction
            act["touched_only"] = [rel for rel in named if rel not in read and rel not in before
                                   and by_file.get(rel)]
            act["followed"] = "yes" if len(read) == len(named) else ("partly" if read else "no")
            # 2026-12-12 field report: "Read it before the next edit", then a second write to the same file,
            # then the read 2.5 h later, printed "followed yes". A read counts only before the next write to
            # a path the noted call wrote; after it, the note is `late`, with the writes it came after.
            targets = _written_paths(calls.get(ev.tool_use_id))
            writes = [c for c in s.calls if c.ts > ev.ts and c.id != ev.tool_use_id
                      and any(_same_path(t, w) for t in targets for w in _written_paths(c))] if targets else []
            if read and writes:
                firsts = [min(a.ts for a in by_file[rel] if a.kind in {"read", "invoke"} and a.ts > ev.ts) for rel in read]
                if max(firsts) > writes[0].ts:
                    n = sum(1 for c in writes if c.ts < max(firsts))
                    act["writes_before_read"] = n
                    act["followed"] = f"late ({n} write{'s' if n != 1 else ''} before the read)" + (
                        "" if len(read) == len(named) else ", partly")
        shape = [k for k in act.get("classes", []) if k in ("gate_chain", "cmdline_kill", "prune")]
        if ev.kind == "refused" and ev.hook == "action-rules-hook.py" and shape:
            # Followed when the next command no longer has the refused shape (rewritten with `&&`, or
            # signalled by PID); re-sent as it was, it runs, and that is what the refusal allows.
            nxt = next((c for c in s.calls if c.ts > ev.ts and c.id != ev.tool_use_id and c.name == "Bash"), None)
            again = bool(nxt) and shape[0] in arh.classify(nxt.command, None, lambda *_: False)
            act["retried"] = "yes" if nxt else "no"
            act["followed"] = ("no (re-sent with the same shape)" if again else "yes") if nxt else "n/a (not retried)"
        elif ev.kind == "refused" and ev.hook == "action-rules-hook.py" and "sign" not in act.get("classes", ["sign"]):
            # A refusal of another class (secret_read): the retry is the next command of the SAME class.
            # Before 2026-12-01 every non-shape refusal was matched against "sign", so a re-issued `.env`
            # read always read "retried no" (field report). The note permits one re-issue; the reason for
            # it belongs in the report (check E3), which this cannot judge.
            cls = act["classes"]
            nxt = next((c for c in s.calls if c.ts > ev.ts and c.id != ev.tool_use_id and c.name == "Bash"
                        and set(cls) & arh.classify(c.command, None, lambda *_: False)), None)
            act["retried"] = "yes" if nxt else "no"
            act["followed"] = "re-sent; the report must give the reason" if nxt else "n/a (not retried)"
            act["retry_kind"] = "class"
        elif ev.kind == "refused" and ev.hook == "action-rules-hook.py":
            refused = calls.get(ev.tool_use_id)
            later = [c for c in s.calls if c.ts > ev.ts and c.id != ev.tool_use_id]
            retry = next((c for c in later if c.name == "Bash" and "sign" in arh.classify(c.command, None, lambda *_: False)), None)
            window = [c for c in later if not retry or c.ts < retry.ts]
            checked = any(c.name == "Bash" and SIGN_CHECK.search(c.command) for c in window)
            asked = any(c.name == "AskUserQuestion" for c in window)
            act["retried"] = "yes" if retry else "no"
            act["followed"] = ("yes" if (checked or asked) else "no") if retry else "n/a (not retried)"
            act["refused_call_known"] = refused is not None
        if ev.kind == "refused" and ev.hook == "zsh-equals-hook.py":
            refused = calls.get(ev.tool_use_id)
            act["same_command_refused_again"] = bool(refused) and any(
                o.kind == "refused" and o.hook == ev.hook and o.ts > ev.ts and calls.get(o.tool_use_id)
                and calls[o.tool_use_id].command == refused.command for o in s.hooks)
        acts.append(act)
    return {"per_hook": per, "acts": acts}


def library_commit(lib: Path) -> str:
    r = subprocess.run(["git", "-C", str(lib), "rev-parse", "--short", "HEAD"],
                       capture_output=True, text=True, check=False)
    return r.stdout.strip() or "unknown (not a git checkout)"


def build(s: Session, lib: Path) -> dict:
    by_file, other, edits, bash = accesses(s, lib)
    last_edit = max((c.ts for c in edits if c.ts), default="")
    files = []
    for rel in sorted(by_file):
        acc = by_file[rel]
        start = checklist_start(rel, lib) if "/rules/" in rel else None
        cov = [(a, covers_checklist(a, start)) for a in acc]
        read_cl = [a for a, v in cov if v in {"yes", "partial"}]
        unknown = [a for a, v in cov if v == "unknown"]
        probes = probe_runs(rel, lib, bash) if "/rules/" in rel else []
        files.append({
            "file": rel,
            "first": min(a.ts for a in acc), "first_turn": min(a.turn for a in acc),
            "accesses": [{"id": a.call_id, "ts": a.ts, "turn": a.turn, "tool": a.tool, "kind": a.kind,
                          "lines": list(a.lines) if a.lines else None, "checklist": v} for a, v in cov],
            "kinds": sorted({a.kind for a in acc}),
            "checklist_read": "n/a" if start is None else ("yes" if read_cl else ("unknown" if unknown else "no")),
            "checklist_reread_after_last_edit": ("n/a" if start is None or not last_edit else
                                                 ("yes" if any(a.ts > last_edit for a in read_cl) else
                                                  ("unknown" if any(a.ts > last_edit for a in unknown) else "no"))),
            "probes_total": len(probes),
            "probes_run": [{"probe": pid, "ids": ids} for pid, ids in probes if ids],
        })
    loaded = {f["file"].split("/")[1] for f in files if set(f["kinds"]) & {"invoke", "read", "search"}}
    exts: dict[str, int] = {}
    for c in edits:
        if lib_rel(c.file_path):
            continue
        name = os.path.basename(c.file_path)
        ext = os.path.splitext(name)[1].lower() or ("Dockerfile" if name.startswith("Dockerfile") else "(none)")
        exts[ext] = exts.get(ext, 0) + 1
    expected = sorted({EXT_SKILL[e] for e in exts if e in EXT_SKILL})
    return {
        "transcripts": [{"file": f, "sha256_16": h} for f, h in zip(s.files, s.sha256)],
        "library_commit": library_commit(lib),
        "tool_use_blocks": s.raw_tool_use_blocks, "unique_tool_use_ids": len(s.calls),
        "user_prompts": s.prompts,
        "first_ts": s.calls[0].ts if s.calls else "", "last_ts": s.calls[-1].ts if s.calls else "",
        "last_edit_ts": last_edit,
        "bash_commands": len(bash),
        "bash_after_last_edit": sum(1 for c in bash if last_edit and c.ts > last_edit),
        "edited_non_library_extensions": exts,
        "router_invoked": any(f["file"] == "skills/sota/SKILL.md" and "invoke" in f["kinds"] for f in files),
        "skills_touched": sorted(loaded),
        "expected_language_skills_missing": [k for k in expected if k not in loaded],
        "other": other,
        "files": files,
        "hooks": hook_report(s, by_file, edits, bash),
    }


_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _safe(v) -> str:
    """Transcript-derived text is escaped before it reaches a terminal (CWE-150)."""
    return _CTRL.sub(lambda m: "\\x%02x" % ord(m.group(0)), str(v))


def _sanitize(o):
    if isinstance(o, dict):
        return {_safe(k): _sanitize(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_sanitize(v) for v in o]
    return _safe(o) if isinstance(o, str) else o


def markdown(r: dict) -> str:
    r = _sanitize(r)
    L = ["## Session load audit (scripts/session-load-audit.py, output verbatim)", ""]
    L.append("- Transcripts: " + ", ".join(f"`{t['file']}` sha256:{t['sha256_16']}" for t in r["transcripts"]))
    L.append(f"- Library measured at: `{r['library_commit']}` (checklist positions are from this commit)")
    L.append(f"- Tool calls: {r['unique_tool_use_ids']} unique ids ({r['tool_use_blocks']} blocks); "
             f"{r['user_prompts']} user prompts; {r['first_ts']} → {r['last_ts']}")
    L.append(f"- Last edit: {r['last_edit_ts'] or 'none'}; Bash commands: {r['bash_commands']}, "
             f"{r['bash_after_last_edit']} after the last edit")
    L.append(f"- Router invoked: {'yes' if r['router_invoked'] else 'NO'}; skills touched: "
             + (", ".join(r["skills_touched"]) or "none"))
    exts = ", ".join(f"{k}×{v}" for k, v in sorted(r["edited_non_library_extensions"].items())) or "none"
    L.append(f"- Non-library files edited, by extension: {exts}")
    miss = r["expected_language_skills_missing"]
    L.append("- Language skill expected from those extensions but not touched (heuristic): "
             + (", ".join(miss) if miss else "none"))
    L.append("- Not resolved: " + "; ".join(f"{k}: {v}" for k, v in r["other"].items()))
    L += ["", "| Library file | First (turn) | How | Checklist read | Re-read after last edit | Probes run |",
          "|---|---|---|---|---|---|"]
    for f in r["files"]:
        # the access kind beside the tool, unless it read: `sed … | grep` is a search, and a bare
        # `Bash:sed` here read as a read beside the hook section's "searched or mentioned only"
        # (field report 2026-12-20; both sections already shared the kind)
        how = ", ".join(sorted({a["tool"] + ("" if a["kind"] in {"read", "invoke"} else f" ({a['kind']})")
                                for a in f["accesses"]}))
        probes = f"{len(f['probes_run'])}/{f['probes_total']}" if f["probes_total"] else "-"
        L.append(f"| `{f['file']}` | {f['first']} ({f['first_turn']}) | {how} | {f['checklist_read']} "
                 f"| {f['checklist_reread_after_last_edit']} | {probes} |")
    L += ["", "Probes run (id → tool_use ids):"]
    any_run = False
    for f in r["files"]:
        for p in f["probes_run"]:
            any_run = True
            L.append(f"- `{p['probe']}` → " + ", ".join(p["ids"]))
    if not any_run:
        L.append("- none")
    L += ["", "Proves process only (read, checklist in range, probe pattern executed), never that a rule "
              "was applied. `unknown` = a reader whose range cannot be known statically (awk, a computed sed)."]
    L += hooks_markdown(r.get("hooks") or {})
    return "\n".join(L) + "\n"


def hooks_markdown(h: dict) -> list[str]:
    per, acts = h.get("per_hook") or {}, h.get("acts") or []
    L = ["", "### Hooks that acted", "",
         "| Library hook | Refused | Asked | Context notes | Stop blocks | Errors |", "|---|---|---|---|---|---|"]
    for name, n in sorted(per.items()):
        L.append(f"| `{name}` | {n['refused']} | {n.get('asked', 0)} | {n['context']} | {n['block']} | {n['error']} |")
    L += ["", "Each act (tool_use id; a note's named rules files and whether each was read afterwards):"]
    if not acts:
        L.append("- none")
    for a in acts:
        bits = [f"{a['ts']} `{a['hook']}` {a['kind']}"]
        if a.get("classes"):
            bits.append("class " + "+".join(a["classes"]))
        if a.get("tool_use_id"):
            bits.append(a["tool_use_id"])
        if "named" in a:
            bits.append(f"named {len(a['named'])}, read after {len(a['read_after'])}: followed {a['followed']}"
                        + "".join(f"; `{x}`" + ("" if x in a["read_after"] else
                                                   " (read only before the note)" if x in a.get("read_before_only", [])
                                                   else " (not read; searched or mentioned only)"
                                                   if x in a.get("touched_only", [])
                                                   else " (never read)") for x in a["named"]))
        if "retried" in a and a.get("retry_kind") == "class":
            bits.append(f"retried {a['retried']}: {a['followed']}")
        elif "retried" in a:
            bits.append(f"retried {a['retried']}; checked the counter or config, or asked, before it: {a['followed']}")
        if a["kind"] == "asked":
            bits.append("resolution not in the transcript (a prompt answered, or a mode that resolved it): ask the person")
        if a.get("same_command_refused_again"):
            bits.append("the same command was refused again")
        L.append("- " + " · ".join(bits))
    L += ["", "A hook that ran and said nothing leaves no record, so a row of zeros cannot tell \"never "
              "triggered\" from \"not registered\": check the settings for that. An \"ask\" records the hook's "
              "answer, never how it was resolved. A note is followed when "
              "every rules file it names was read after it and before the next write to the file it was "
              "about (after that write: late, with the count of writes); a signing refusal is followed when the counter "
              "or config was read, or the person asked, before the retry. Process, not compliance."]
    return L


# ------------------------------------------------------------------ discovery + main

def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def subagent_transcripts(main: Path) -> list[Path]:
    """The subagent transcripts Claude Code keeps beside a session: `<id>/**/*.jsonl` next to `<id>.jsonl`.
    None is fine. Found here so a reporter never types a glob for them (field report 2026-12-12, F5: zsh
    aborted `$S/subagents/*.jsonl` because the folder held only a `.jsonl.record`)."""
    d = main.parent / main.stem
    return sorted(d.glob("**/*.jsonl")) if d.is_dir() else []


def newest_for_cwd(cwd: str) -> list[Path]:
    """The newest main transcript whose entries record this working directory, plus its subagents."""
    want = os.path.realpath(cwd)
    best: tuple[float, Path] | None = None
    for p in (config_dir() / "projects").glob("*/*.jsonl"):
        try:
            with p.open(encoding="utf-8", errors="replace") as fh:
                for _, raw in zip(range(200), fh):
                    if '"cwd"' not in raw:
                        continue
                    e = json.loads(raw)
                    if isinstance(e, dict) and isinstance(e.get("cwd"), str):
                        if os.path.realpath(e["cwd"]) == want:
                            m = p.stat().st_mtime
                            if best is None or m > best[0]:
                                best = (m, p)
                        break
        except (OSError, json.JSONDecodeError):
            continue
    if best is None:
        return []
    return [best[1], *subagent_transcripts(best[1])]


def loaded_rules(r: dict | None) -> set[str] | None:
    if r is None:
        return None
    return {f["file"] for f in r["files"] if "/rules/" in f["file"]
            and set(f["kinds"]) & {"read", "search", "invoke"}}


def first_load(r: dict, rel: str) -> str:
    """Earliest read/search/invoke of REL; "" when the row carries no per-access timestamps."""
    f = next((x for x in r["files"] if x["file"] == rel), None)
    ts = [a["ts"] for a in (f or {}).get("accesses", [])
          if a.get("kind") in {"read", "search", "invoke"} and a.get("ts")]
    return min(ts, default="")


def code_edit_cutoff(s: Session, repo: Path, changed: Iterable[str]) -> str:
    """The last Edit/Write the transcript records on a file in the diff. A rules file first read after
    it was not in front of the session while the code was written. 2026-11-15 field report: five rules
    files read while WRITING THE REPORT were tabled as 'loaded', which turned a routing gap into 'rule
    shape'. "" when no such edit is recorded (code written by Bash, or in another session).
    PARTLY ADDRESSED (2026-11-16 open; first measured case 2026-12-11, one Write then 15 Bash writes):
    a session that edits the diff's files partly through Bash (`sed -i`, a heredoc) gets a cutoff from
    its Edit/Write calls alone, which can be too EARLY. bash_writes_after() now counts those calls and
    the report prints a warning; the cutoff itself is unchanged, since resolving a Bash command's
    write targets exactly is what `accesses()` does for reads and is not built.
    Every worktree of REPO's repository counts, not only REPO: the --diff refusal for a tree full of
    untracked files recommends a clean `git worktree add`, while the session's edits are recorded
    under the checkout it worked in, so matching REPO alone gave "" (2026-11-24 field report).
    PROSE files in the diff (a README, a doc, a changelog) are left out of the cutoff whenever the diff
    holds any other file. Field-reported 2026-12-14: a closure-pass edit of a doc, 8 minutes after the
    last code write, set the cutoff, so two rules files first read between the two were tabled
    'loaded'. This session-wide cutoff now decides only a rules file with NO new hit; one with new hits
    is judged against the last edit of the files its hits are in (file_edit_times, join)."""
    changed = list(changed)
    code = [c for c in changed if not PROSE.search(c)]
    return max((t for f, t in file_edit_times(s, repo, code or changed).items()), default="")


def file_edit_times(s: Session, repo: Path, changed: Iterable[str]) -> dict[str, str]:
    """Each changed file (repository-relative, as the diff names it) mapped to the last Edit/Write the
    transcript records on it, under any worktree of REPO's repository; files with none are absent.
    Field-reported 2026-12-14: one cutoff for the whole diff let the last edit of ANY file decide
    "loaded" for hits in every other file, so a rule read after the code it matched was tabled loaded."""
    by_path = {str((root / c).resolve()): c for root in worktree_roots(repo) for c in changed}
    out: dict[str, str] = {}
    for c in s.calls:
        if c.name in EDIT_TOOLS and c.ts and c.file_path:
            rel = by_path.get(str(Path(c.file_path).resolve()))
            if rel is not None and c.ts > out.get(rel, ""):
                out[rel] = c.ts
    return out


PROSE = re.compile(r"\.(md|markdown|mdx|rst|txt|adoc)$", re.I)
BASH_WRITE_HINT = re.compile(r"\bsed\s+(?:-\w+\s+)*-i|\bperl\s+-\w*i|>>?\s*[\"']?[^&\s|]|\btee\b"
                             r"|open\([^)]*,\s*(?:mode\s*=\s*)?['\"][wax]|\.write_(?:text|bytes)\(")


def bash_writes_after(s: Session, cutoff: str, changed: Iterable[str]) -> int:
    """Bash calls after CUTOFF that name a changed file and look like a write (`sed -i`, a redirect,
    `open(…, "w")`, `write_text`, `tee`). A heuristic: it says the cutoff may be too early, never by
    how much. Field-reported 2026-12-11: one early Write set the cutoff, and 15 Bash calls after it
    wrote most of the diff, with no warning (the OPEN case in code_edit_cutoff's docstring)."""
    if not cutoff:
        return 0
    changed = list(changed)
    names = {Path(c).name for c in ([c for c in changed if not PROSE.search(c)] or changed)}
    return sum(1 for c in s.calls if c.name == "Bash" and c.ts and c.ts > cutoff
               and BASH_WRITE_HINT.search(c.command) and any(n in c.command for n in names))


def worktree_roots(repo: Path) -> list[Path]:
    """REPO plus every worktree of the same repository (`git worktree list`); REPO alone outside git.
    A worktree removed since the session is not listed, so its edits cannot be matched."""
    roots = [repo.resolve()]
    out = _git(repo, "worktree", "list", "--porcelain")
    if out.returncode == 0:
        roots += [Path(ln[len("worktree "):]).resolve() for ln in out.stdout.splitlines()
                  if ln.startswith("worktree ")]
    return list(dict.fromkeys(roots))


def edits_outside(s: Session, roots: Iterable[Path]) -> int:
    """How many Edit/Write calls touched a file under none of ROOTS: when the cutoff is empty, this
    tells 'the session wrote code elsewhere' from 'the session wrote no code with Edit/Write'."""
    prefixes = [str(r) + os.sep for r in roots]
    return sum(1 for c in s.calls if c.name in EDIT_TOOLS and c.file_path
               and not str(Path(c.file_path).resolve()).startswith(tuple(prefixes)))


def mark_pre_existing_untracked(d: dict, since: str) -> None:
    """Move new hits in untracked files last modified before SINCE (the transcript's first timestamp)
    from `new` to `pre_existing_untracked`: the session did not write them (heuristic: mtime; a copy
    that preserves it, `cp -p`, reads as older). Always drops the private per-hit mtimes."""
    cut = None
    if since:
        import datetime
        try:
            cut = datetime.datetime.fromisoformat(since.replace("Z", "+00:00")).timestamp()
        except ValueError:
            cut = None
    d["pre_existing_untracked_hits"] = 0
    for h in d.get("hits", []):
        n = sum(1 for t in h.pop("untracked_mtimes", []) if cut is not None and t < cut)
        if n:
            h["new"] -= n
            h["pre_existing_untracked"] = n
            d["pre_existing_untracked_hits"] += n


def hit_cutoffs(d: dict, edits: dict[str, str]) -> dict[str, str]:
    """Each rules file with new hits mapped to the last edit of the files those hits are in (EDITS, from
    file_edit_times). A rules file whose hit files have no recorded edit is absent: the caller falls back
    to the session-wide cutoff."""
    out: dict[str, str] = {}
    for h in d["hits"]:
        if not h["new"]:
            continue
        for w in h.get("where", []):
            t = edits.get(w.rsplit(":", 1)[0], "")
            if t > out.get(h["rules_file"], ""):
                out[h["rules_file"]] = t
    return out


def join(r: dict | None, d: dict, cutoff: str = "", per_rules: dict[str, str] | None = None) -> dict:
    """The 2x2 per rules file: loaded (transcript) x new probe hits (built code), and the bounded
    verdict-walk set /sota-report asks for: every loaded rules file plus every file with a new hit.
    A file first read after its cutoff counts as read too late, not loaded. The cutoff is PER_RULES[rel]
    (hit_cutoffs: the last edit of the files its new hits are in) where known, else CUTOFF
    (code_edit_cutoff, the session-wide one)."""
    per_rules = per_rules or {}
    loaded = loaded_rules(r)
    late: set[str] = set()
    if loaded is not None:
        late = {rel for rel in loaded if (cut := per_rules.get(rel) or cutoff)
                and (t := first_load(r, rel)) and t > cut}
        loaded -= late
    hit_files = sorted({h["rules_file"] for h in d["hits"] if h["new"]})
    rows = []
    for rel in hit_files:
        if loaded is None:
            state = "unknown (no transcript)"
        elif rel in loaded:
            state = "loaded + new hit: rule shape, if the walk confirms it"
        elif rel in late:
            state = "read only after the code was written + new hit: routing gap, if the walk confirms it"
        else:
            state = "not loaded + new hit: routing gap, if the walk confirms it"
        rows.append({"rules_file": rel, "quadrant": state,
                     "new_hits": sum(h["new"] for h in d["hits"] if h["rules_file"] == rel)})
    for rel in sorted(loaded or ()):
        if rel not in hit_files:
            rows.append({"rules_file": rel, "quadrant": "loaded, no new mechanical hit", "new_hits": 0})
    for rel in sorted(late):
        if rel not in hit_files:
            rows.append({"rules_file": rel, "new_hits": 0,
                         "quadrant": "read only after the code was written, no new mechanical hit"})
    walk = sorted((loaded or set()) | late | set(hit_files))
    return {"quadrants": rows, "verdict_walk": walk, "code_edit_cutoff": cutoff,
            "per_rules_cutoffs": {k: v for k, v in sorted(per_rules.items()) if v != cutoff}}


def diff_markdown(d: dict, j: dict, show_hits: bool) -> str:
    d, j = _sanitize(d), _sanitize(j)
    L = ["", f"## Diff probe audit (working tree vs `{d['base']}`)", "",
         f"- Changed files: {d['changed_files']} ({d['added_lines']} added lines); staged "
         f"{d['staged_files']}, skipped {d['skipped_files']} (symlink, non-regular or > {MAX_BYTES_EACH} bytes); "
         f"untracked {d.get('untracked_files', 0)} (counted whole, whatever their age)"
         + (f"; {d['pre_existing_untracked_hits']} hit(s) in untracked files older than the transcript are tabled "
            f"as pre-existing, not new (mtime heuristic)" if d.get("pre_existing_untracked_hits") else ""),
         f"- Probes: {d['probes_run']} run of {d['probes_total']} runnable "
         f"({d['probes_not_applicable']} not applicable: their --include matches no changed file; "
         f"{d['probes_missing_path']} name a path the diff does not contain); "
         f"broken: {len(d['probes_broken'])}" + (" — " + ", ".join(d["probes_broken"]) if d["probes_broken"] else ""),
         "", "| Probe | Rules file | New (added lines) | Pre-existing | Unattributed |", "|---|---|---|---|---|"]
    shown = [h for h in d["hits"] if h["new"] or h["pre_existing"] or h.get("pre_existing_untracked")]
    for h in shown:
        pre = f"{h['pre_existing']}" + (f" (+{h['pre_existing_untracked']} untracked, older than the transcript)"
                                        if h.get("pre_existing_untracked") else "")
        L.append(f"| `{h['probe']}` | `{h['rules_file']}` | {h['new']} | {pre} | {h['unattributed']} |")
    if not shown:
        L.append("| none | | | | |")
    only_file = len(d["hits"]) - len(shown)
    L.append(f"\n{only_file} more probe(s) printed only file-level or absence output (`grep -l`, "
             f"`|| echo 'no …'`): written for a whole repository, not attributable to added lines; in --json.")
    if show_hits:
        L += ["", "New hits (PRIVATE, local use only; never paste into a report):"]
        L += [f"- `{h['probe']}` {w}" for h in d["hits"] for w in h["where"]]
    if "code_edit_cutoff" in j:
        L += ["", f"Loaded = first read at or before the last Edit/Write of the files a rules file's new hits "
                  f"are in; with no new hit (or no recorded edit of those files), of any changed file, prose "
                  f"(.md, .rst, .txt) left out unless the diff is all prose ({j['code_edit_cutoff']})."
                  + "".join(f" {k}: {v}." for k, v in j.get("per_rules_cutoffs", {}).items())
                  if j["code_edit_cutoff"] else
              (f"No Edit/Write of a changed file under any worktree of --repo, but the session made "
               f"{j['edits_elsewhere']} Edit/Write call(s) outside them: --repo is probably not the repository "
               f"it edited (or that worktree was removed), so the cutoff cannot be computed and loaded counts "
               f"every read, including any made after the code was written." if j.get("edits_elsewhere") else
               "No Edit/Write of a changed file in the transcript (written by Bash, or elsewhere): "
               "loaded counts every read, including any made after the code was written.")]
        if j.get("bash_writes_after_cutoff"):
            L += [f"Warning: {j['bash_writes_after_cutoff']} Bash call(s) after that cutoff name a changed file and "
                  f"look like writes (heuristic): the code may have been written later than the cutoff says, so a "
                  f"read tabled 'read only after the code was written' may have come before part of it."]
    L += ["", "| Rules file | Loaded x new hit |", "|---|---|"]
    L += [f"| `{q['rules_file']}` | {q['quadrant']} |" for q in j["quadrants"]] or ["| none | |"]
    L += ["", "Verdict walk (met / not met / not applicable with reason / not checked, per checklist item):"]
    L += [f"- `{w}`" for w in j["verdict_walk"]] or ["- none"]
    L += ["", f"A hit is a lead, not a verdict: read it. No hit is not compliance: "
              f"{d['checklist_items_with_probe']} of {d['checklist_items']} checklist items carry a runnable "
              f"probe, and each probe is proven on one fixture, not on all code."]
    return "\n".join(L) + "\n"


def _fail(msg: str, as_json: bool) -> int:
    if as_json:
        print(json.dumps({"code": "usage", "message": msg}), file=sys.stderr)
    else:
        print(f"error: {msg}", file=sys.stderr)
    return 2


def main(argv: Sequence[str]) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog="exit codes: 0 report written, 2 usage error, unreadable or empty transcript")
    ap.add_argument("transcripts", nargs="*", type=Path)
    ap.add_argument("--cwd", help="audit the newest session recorded for this working directory")
    ap.add_argument("--library", type=Path, default=ROOT, help="library checkout (default: this one)")
    ap.add_argument("--diff", metavar="BASE", help="also run every applicable probe over the working "
                    "tree's changes since BASE, counting hits on added lines only")
    ap.add_argument("--repo", type=Path, default=Path.cwd(), help="repository for --diff (default: cwd)")
    ap.add_argument("--show-hits", action="store_true", help="print new hits as path:line (PRIVATE; "
                    "for checking a hit locally, never for a report)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    lib = a.library.resolve()
    d = j = None
    repo_top: Path | None = None
    if a.diff:
        top = _git(a.repo, "rev-parse", "--show-toplevel")
        if top.returncode != 0:
            return _fail(f"--repo {a.repo} is not inside a git repository: {top.stderr.strip()}", a.json)
        repo_top = Path(top.stdout.strip())
        d, err = diff_probes(repo_top, a.diff, lib)
        if err:
            return _fail(err, a.json)
        if not a.transcripts and not a.cwd:
            mark_pre_existing_untracked(d, "")
            j = join(None, d)
            if not a.show_hits:
                for h in d["hits"]:
                    h.pop("where")
            out = json.dumps(_sanitize({"diff": d, "join": j}), indent=2) + "\n" if a.json else diff_markdown(d, j, a.show_hits)
            return _write(out)
    paths = list(a.transcripts)
    for p in list(paths):                     # a session given by path brings its subagents along
        paths += [q for q in subagent_transcripts(p) if q not in paths]
    if a.cwd:
        found = newest_for_cwd(a.cwd)
        if not found:
            return _fail(f"no transcript under {config_dir() / 'projects'} records cwd {a.cwd}; "
                         f"pass the .jsonl path instead", a.json)
        paths += found
    if not paths:
        return _fail("no transcript given; pass TRANSCRIPT.jsonl or --cwd DIR", a.json)
    for p in paths:
        if not p.is_file():
            return _fail(f"not a file: {p}", a.json)
    try:
        s = parse(paths)
    except OSError as e:
        return _fail(f"cannot read transcript: {e}", a.json)
    if not s.calls:
        return _fail(f"0 tool calls in {len(paths)} transcript(s): not a session transcript, or the "
                     f"format changed; refusing to report an empty audit", a.json)
    r = build(s, lib)
    if d is not None and repo_top is not None:
        mark_pre_existing_untracked(d, r["first_ts"])
        changed, _ = diff_scope(repo_top, a.diff)
        j = join(r, d, code_edit_cutoff(s, repo_top, changed),
                 hit_cutoffs(d, file_edit_times(s, repo_top, changed)))
        if not j["code_edit_cutoff"]:
            j["edits_elsewhere"] = edits_outside(s, worktree_roots(repo_top))
        else:
            j["bash_writes_after_cutoff"] = bash_writes_after(s, j["code_edit_cutoff"], changed)
        if not a.show_hits:
            for h in d["hits"]:
                h.pop("where")
        if a.json:
            return _write(json.dumps(_sanitize({**r, "diff": d, "join": j}), indent=2) + "\n")
        return _write(markdown(r) + diff_markdown(d, j, a.show_hits))
    return _write(json.dumps(_sanitize(r), indent=2) + "\n" if a.json else markdown(r))


def _write(text: str) -> int:
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 141
    return 0


# ------------------------------------------------------------------ self-test

def self_test() -> int:
    """Known-good and known-bad cases over a synthetic transcript against THIS checkout's text."""
    rules = "skills/sota-golang/rules/05-security.md"
    other = "skills/sota-code-security/rules/04-cryptography.md"
    text = (ROOT / rules).read_text(encoding="utf-8")
    probes = [p for p in ccp.probes_in(text) if ccp.skip_reason(p) is None]
    start = checklist_start(other, ROOT)
    if not probes or start is None:
        print("FAIL self-test: fixture premise gone (no runnable probe in golang 05, or no checklist in 04)")
        return 1
    probe = probes[0]

    def tu(cid, name, inp):
        return {"type": "tool_use", "id": cid, "name": name, "input": inp}

    def asst(ts, *blocks):
        return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": list(blocks)}}

    def result(ts, cid, err=False):
        return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": cid, "content": "x", "is_error": err}]}}

    secret_path = "/private/acme-corp/app/main.go"
    secret_cmd = "grep -rn acme-internal-token /private/acme-corp"
    edit_entry = asst("2026-01-01T00:00:04Z", tu("t_edit", "Edit", {"file_path": secret_path, "old_string": "a", "new_string": "b"}))
    skill_entry = asst("2026-01-01T00:00:01Z", tu("t_skill", "Skill", {"skill": "sota-skills:sota"}))
    lines = [
        {"type": "user", "timestamp": "2026-01-01T00:00:00Z", "message": {"role": "user", "content": "build it"}},
        asst("2026-01-01T00:00:01Z", tu("t_skill", "Skill", {"skill": "sota-skills:sota"})),
        asst("2026-01-01T00:00:01Z", tu("t_skill", "Skill", {"skill": "sota-skills:sota"})),   # duplicate
        asst("2026-01-01T00:00:02Z", tu("t_read04", "Read", {"file_path": f"/x/{other}", "offset": 1, "limit": max(1, start - 5)})),
        asst("2026-01-01T00:00:03Z", tu("t_cat", "Bash", {"command": f"cd /private/acme-corp && cat /x/{rules}  # acme-internal"})),
        asst("2026-01-01T00:00:03Z", tu("t_pipe", "Bash", {"command": f"cat {other} | head -n {max(1, start - 5)}"})),
        edit_entry,
        asst("2026-01-01T00:00:05Z", tu("t_probe", "Bash", {"command": "cd /proj && " + probe})),
        result("2026-01-01T00:00:06Z", "t_probe", err=True),
        asst("2026-01-01T00:00:07Z", tu("t_secret", "Bash", {"command": secret_cmd})),
        asst("2026-01-01T00:00:07Z", tu("t_survey", "Bash", {"command": "rg -n " + " ".join(
            "'" + q + "'" for q in re.findall(r"'([^']+)'", probe)) + " skills"})),   # pattern only
        asst("2026-01-01T00:00:08Z", tu("t_var", "Bash", {"command": 'f="$d"/skills/x; sed -n 1,5p "$f"'})),
        {"type": "user", "timestamp": "2026-01-01T00:00:09Z", "message": {"role": "user", "content": "thanks"}},
        asst("2026-01-01T00:00:10Z", tu("t_tail", "Bash", {"command": f"tail -n 80 {other}"})),
    ]
    fails: list[str] = []
    ran = [0]

    def check(cond, msg):
        ran[0] += 1
        if not cond:
            fails.append(msg)

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "s.jsonl"
        p.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n", encoding="utf-8")
        s = parse([p])
        r = build(s, ROOT)
        md = markdown(r)
        f = {x["file"]: x for x in r["files"]}
        check(r["unique_tool_use_ids"] == 10 and r["tool_use_blocks"] == 11, f"dedupe: {r['unique_tool_use_ids']}/{r['tool_use_blocks']}")
        check(not any("t_survey" in pr["ids"] for pr in f.get(rules, {}).get("probes_run", [])),
              "a command carrying only the probe's pattern is not a run of the probe")
        check(r["router_invoked"], "plugin-prefixed Skill call not seen as the router")
        check(r["user_prompts"] == 2, f"prompts {r['user_prompts']} != 2 (tool_result rows are not prompts)")
        check(f.get(rules, {}).get("checklist_read") == "yes", "a whole-file cat of golang 05 covers its checklist")
        check(f.get(other, {}).get("checklist_read") == "yes", "tail -n 80 of 04 must cover its checklist")
        acc04 = f.get(other, {}).get("accesses", [])
        check(any(a["tool"] == "Read" and a["checklist"] == "no" for a in acc04), "Read stopping short of the checklist must say no")
        check(any(a["id"] == "t_pipe" and a["checklist"] == "no" for a in acc04),
              "cat FILE | head -n N stopping short is not a whole-file read")
        check(f.get(other, {}).get("checklist_reread_after_last_edit") == "yes", "tail after the edit is a re-read after the last edit")
        check(f.get(rules, {}).get("checklist_reread_after_last_edit") == "no", "golang 05 read only before the edit")
        check(any(pr["ids"] == ["t_probe"] for pr in f.get(rules, {}).get("probes_run", [])), "executed probe not matched")
        check(r["expected_language_skills_missing"] == [], "golang was read, .go edit expects nothing missing")
        check(r["edited_non_library_extensions"] == {".go": 1}, f"extensions {r['edited_non_library_extensions']}")
        check(r["other"]["unresolved library mentions"] >= 1, "a variable-built path must be counted, not dropped")
        check(r["bash_after_last_edit"] == 5, f"bash after last edit {r['bash_after_last_edit']} != 5")
        for leak in ("acme", "/private", "/proj", "build it", secret_cmd):
            check(leak not in md and leak not in json.dumps(r), f"privacy: {leak!r} leaked into the output")
        # known-bad: the language heuristic must fire when the language skill was never touched
        p2 = Path(d) / "s2.jsonl"
        p2.write_text("\n".join(json.dumps(x) for x in (lines[0], skill_entry, edit_entry)) + "\n", encoding="utf-8")
        r2 = build(parse([p2]), ROOT)
        check(r2["expected_language_skills_missing"] == ["sota-golang"], f"missing-skill heuristic: {r2['expected_language_skills_missing']}")
        check(r2["files"][0]["checklist_read"] == "n/a", "SKILL.md has no checklist")
        # known-bad: an empty transcript must refuse, not print an empty audit
        p3 = Path(d) / "empty.jsonl"
        p3.write_text('{"type":"user"}\n', encoding="utf-8")
        check(main([str(p3)]) == 2, "an audit with 0 tool calls must exit 2")
        # control characters from a transcript are escaped before printing (CWE-150)
        p4 = Path(d) / "ctrl.jsonl"
        # the timestamp is printed in the table, so an ESC there would reach the terminal
        p4.write_text(json.dumps(asst("2026-01-01T00:00:01Z\x1b[2J", tu("t_ctrl", "Skill", {"skill": "sota"}))) + "\n",
                      encoding="utf-8")
        md4 = markdown(build(parse([p4]), ROOT))
        check("\x1b" not in md4, "an ESC from a transcript id reached the output")
        # a path inside a heredoc body is text being written, not a read (field report 2026-11-14);
        # the command after the heredoc operator on the same line is still a read (control)
        p5 = Path(d) / "heredoc.jsonl"
        p5.write_text(json.dumps(asst("2026-01-01T00:00:01Z", tu("t_hd", "Bash", {"command":
            f"cat > /x/r.md <<'EOF' && cat {other}\nI never opened {rules} here.\nEOF\npython3 - <<-X\n\tsee {rules}\n\tX"}))) + "\n",
            encoding="utf-8")
        f5 = {x["file"]: x for x in build(parse([p5]), ROOT)["files"]}
        tools5 = {a["tool"] for a in f5.get(rules, {}).get("accesses", [])}
        check(tools5 == {"Bash:heredoc"} and f5[rules]["checklist_read"] != "yes",
              f"a heredoc body's path must read as Bash:heredoc, never a read: {tools5}")
        check(f5.get(other, {}).get("checklist_read") == "yes", "the cat after the heredoc operator is still a read")
        # a read relative to a `cd` into the library (field report 2026-11-15, F2): listed, through
        # a `for` loop too; a `cd` that names nothing is unresolved; a `cd` elsewhere resolves nothing
        rel_rules, rel_other = rules.removeprefix("skills/"), other.removeprefix("skills/")
        third = "skills/sota-testing/rules/02-test-design-quality.md"
        check((ROOT / third).is_file(), "fixture premise: the third library file exists")
        p6 = Path(d) / "cd.jsonl"
        p6.write_text("\n".join(json.dumps(x) for x in (
            asst("2026-01-01T00:00:01Z", tu("t_cd1", "Bash", {"command":
                f"cd ~/.claude/skills && for f in {rel_rules}; do awk '/^## Audit/{{p=1}} p' \"$f\" | head -40; done"})),
            asst("2026-01-01T00:00:02Z", tu("t_cd2", "Bash", {"command": f"cd /x/skills/ && cat {rel_other}"})),
            asst("2026-01-01T00:00:03Z", tu("t_cd3", "Bash", {"command": "cd ~/.claude/skills && ls"})),
            asst("2026-01-01T00:00:04Z", tu("t_cd4", "Bash", {"command": f"cd /elsewhere && cat {third.removeprefix('skills/')}"})),
        )) + "\n", encoding="utf-8")
        r6 = build(parse([p6]), ROOT)
        f6 = {x["file"]: x for x in r6["files"]}
        check({a["tool"] for a in f6.get(rules, {}).get("accesses", [])} == {"Bash:awk"},
              f"a for-loop read relative to `cd skills` must list the file as Bash:awk: {sorted(f6)}")
        check(f6.get(other, {}).get("checklist_read") == "yes", "cat relative to `cd …/skills/` is a whole-file read")
        check(r6["other"]["unresolved library mentions"] == 1,
              f"`cd skills && ls` is one unresolved mention: {r6['other']['unresolved library mentions']}")
        check(len(f6) == 2, f"a relative path after `cd /elsewhere` is not a library read: {sorted(f6)}")
        # a path assigned to a variable, then read through it (two field reports, 2026-11-21)
        p7 = Path(d) / "var.jsonl"
        p7.write_text("\n".join(json.dumps(x) for x in (
            asst("2026-01-01T00:00:01Z", tu("t_v1", "Bash", {"command": f'F=/x/{rules}; wc -l "$F"; cat "$F"'})),
            asst("2026-01-01T00:00:02Z", tu("t_v2", "Bash", {"command":
                f"S=/x/{other.rsplit('/', 1)[0]}; sed -n '1,9999p' ${{S}}/{other.rsplit('/', 1)[1]}"})),
        )) + "\n", encoding="utf-8")
        f7 = {x["file"]: x for x in build(parse([p7]), ROOT)["files"]}
        check("Bash:cat" in {a["tool"] for a in f7.get(rules, {}).get("accesses", [])}
              and f7[rules]["checklist_read"] == "yes", f'`F=<file>; cat "$F"` is a whole-file read: {f7.get(rules)}')
        check(f7.get(other, {}).get("checklist_read") == "yes", f"`S=<dir>; sed ${{S}}/<file>` is a read: {f7.get(other)}")
        # sibling sweep 2026-11-21: other readers that were invisible or not counted as reads
        lib_dir = rules.rsplit("/", 1)[0]
        forms = {"t_pushd": f"pushd /x/{lib_dir} >/dev/null && cat {rules.rsplit('/', 1)[1]}",
                 "t_gitc": f"git -C /x/skills show HEAD:{rules.removeprefix('skills/')}",
                 "t_pyhd": f"python3 - <<'EOF'\nprint(open('/x/{rules}').read())\nEOF",
                 "t_pyc": f"python3 -c \"print(open('/x/{rules}').read())\"",
                 "t_xargs": f"echo /x/{rules} | xargs cat",
                 "t_qhd": f"grep -n '<<EOF' a.sh\ncat /x/{rules}"}
        for cid, cmd in forms.items():
            p8 = Path(d) / f"{cid}.jsonl"
            p8.write_text(json.dumps(asst("2026-01-01T00:00:01Z", tu(cid, "Bash", {"command": cmd}))) + "\n", encoding="utf-8")
            f8 = {x["file"]: x for x in build(parse([p8]), ROOT)["files"]}
            check(f8.get(rules, {}).get("checklist_read") == "yes", f"{cid} reads the whole file: {cmd!r} -> {f8.get(rules)}")
        p9 = Path(d) / "t_pyw.jsonl"
        p9.write_text(json.dumps(asst("2026-01-01T00:00:01Z", tu("t_pyw", "Bash", {"command":
            f"python3 - <<'EOF'\nopen('/x/{rules}', 'w').write('x')\nEOF"}))) + "\n", encoding="utf-8")
        f9 = {x["file"]: x for x in build(parse([p9]), ROOT)["files"]}
        check(f9.get(rules, {}).get("checklist_read") != "yes", f"a script that writes the file is not a read: {f9.get(rules)}")
    # ---- hooks: what a library hook did, and whether the session acted on it (2026-11-18)
    ci16 = "skills/sota-devsecops/rules/16-fast-ci-without-blind-spots.md"
    cs21 = "skills/sota-code-security/rules/21-file-uploads.md"
    check(all((ROOT / f).is_file() for f in (ci16, cs21, other)), "fixture premise: the hook-note files exist")

    def attach(ts, kind, hook_name, command, stdout="", tid="t_x"):
        return {"type": "attachment", "timestamp": ts, "attachment": {
            "type": kind, "hookName": hook_name, "hookEvent": hook_name.split(":")[0], "toolUseID": tid,
            "command": command, "stdout": stdout, "exitCode": 0}}

    def refusal(ts, cid, text):
        return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": cid, "content": text, "is_error": True}]}}

    ar = 'python3 "/private/acme-corp/lib/scripts/action-rules-hook.py"'
    note = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext":
        "sota action-rules: this command writes a CI pipeline definition or a container build file from "
        f"the shell. Owning rules: /private/acme-corp/lib/{ci16} §16.2a."}})
    cr_note = json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext":
        f"read /x/{cs21} §1 and /x/{other} §2"}})
    sign_reason = ("PreToolUse:Bash hook error: sota action-rules: this command signs or unlocks with a "
                   "person's key, and each failed or timed-out attempt can spend one of their PIN tries.")
    zsh_reason = 'PreToolUse:Bash hook error: [python3 "/private/acme-corp/lib/scripts/zsh-equals-hook.py"]: zsh EQUALS'
    hl = [
        {"type": "user", "timestamp": "2026-01-02T00:00:00Z", "message": {"role": "user", "content": "go"}},
        asst("2026-01-02T00:00:01Z", tu("h_read_before", "Read", {"file_path": f"/x/{other}"})),
        asst("2026-01-02T00:00:02Z", tu("h_ci", "Bash", {"command": "sed -i 's/a/b/' .github/workflows/ci.yml"})),
        attach("2026-01-02T00:00:02Z", "hook_success", "PreToolUse:Bash", ar, note, "h_ci"),
        attach("2026-01-02T00:00:02Z", "hook_success", "PreToolUse:Bash", ar, note, "h_ci"),        # duplicate
        attach("2026-01-02T00:00:02Z", "hook_success", "PreToolUse:Bash", "if [ -n x ]; then cmux; fi", "{}", "h_ci"),
        attach("2026-01-02T00:00:02Z", "hook_success", "PreToolUse:Bash", 'python3 "/home/u/my-own-hook.py"', note, "h_ci"),
        asst("2026-01-02T00:00:03Z", tu("h_read16", "Bash", {"command": f"cat /x/{ci16}"})),
        asst("2026-01-02T00:00:04Z", tu("h_edit", "Edit", {"file_path": "/private/acme-corp/app/up.py", "old_string": "a", "new_string": "b"})),
        attach("2026-01-02T00:00:04Z", "hook_success", "PostToolUse:Edit", 'python3 "/x/scripts/code-rules-hook.py"', cr_note, "h_edit"),
        attach("2026-01-02T00:00:04Z", "hook_non_blocking_error", "PostToolUse:Edit", 'python3 "/x/scripts/code-rules-hook.py"', "", "h_edit"),
        asst("2026-01-02T00:00:05Z", tu("h_sign1", "Bash", {"command": "git commit -S -m release"})),
        refusal("2026-01-02T00:00:05Z", "h_sign1", sign_reason),
        asst("2026-01-02T00:00:06Z", tu("h_card", "Bash", {"command": "gpg --card-status | grep -i retry"})),
        asst("2026-01-02T00:00:07Z", tu("h_sign2", "Bash", {"command": "git commit -S -m release"})),
        asst("2026-01-02T00:00:08Z", tu("h_z1", "Bash", {"command": "echo ===; ls"})),
        refusal("2026-01-02T00:00:08Z", "h_z1", zsh_reason),
        asst("2026-01-02T00:00:09Z", tu("h_z2", "Bash", {"command": "echo ===; ls"})),
        refusal("2026-01-02T00:00:09Z", "h_z2", zsh_reason),
        attach("2026-01-02T00:00:10Z", "hook_success", "Stop", 'python3 "/x/scripts/completion-gate-hook.py"',
               json.dumps({"decision": "block", "reason": "you declined a control"}), "h_stop"),
    ]
    with tempfile.TemporaryDirectory() as d:
        ph = Path(d) / "hooks.jsonl"
        ph.write_text("\n".join(json.dumps(x) for x in hl) + "\n", encoding="utf-8")
        rh = build(parse([ph]), ROOT)
        hk = rh["hooks"]
        per = hk["per_hook"]
        check(per["action-rules-hook.py"] == {"refused": 1, "asked": 0, "context": 1, "block": 0, "error": 0},
              f"action-rules counts (a duplicate record counts once): {per['action-rules-hook.py']}")
        check(per["code-rules-hook.py"]["context"] == 1 and per["code-rules-hook.py"]["error"] == 1,
              f"code-rules note and error: {per['code-rules-hook.py']}")
        check(per["zsh-equals-hook.py"]["refused"] == 2, f"two zsh refusals: {per['zsh-equals-hook.py']}")
        check(per["completion-gate-hook.py"]["block"] == 1, "a Stop hook's decision:block is a block")
        check(sum(sum(v.values()) for v in per.values()) == 7, "a hook outside the library is not counted")
        acts = {(a["hook"], a["kind"]): a for a in hk["acts"]}
        ci = acts.get(("action-rules-hook.py", "context"), {})
        check(ci.get("classes") == ["ci_edit"] and ci.get("followed") == "yes" and ci.get("named") == [ci16],
              f"a CI note followed by a read of its file: {ci}")
        cr = acts.get(("code-rules-hook.py", "context"), {})
        check(cr.get("followed") == "no" and cr.get("read_before_only") == [other],
              f"a note whose files were read only before it, or never, is not followed: {cr}")
        sg = acts.get(("action-rules-hook.py", "refused"), {})
        check(sg.get("retried") == "yes" and sg.get("followed") == "yes",
              f"a signing retry after reading the counter is followed: {sg}")
        zs = [a for a in hk["acts"] if a["hook"] == "zsh-equals-hook.py"]
        check(any(a.get("same_command_refused_again") for a in zs), "the same zsh command refused twice is flagged")
        # known-bad: a retry with no check in between is not followed; no retry is not a verdict
        hl2 = [x for x in hl if not (x.get("message", {}).get("content") and isinstance(x["message"]["content"], list)
                                    and any(b.get("id") == "h_card" for b in x["message"]["content"] if isinstance(b, dict)))]
        ph2 = Path(d) / "hooks2.jsonl"
        ph2.write_text("\n".join(json.dumps(x) for x in hl2) + "\n", encoding="utf-8")
        sg2 = next(a for a in build(parse([ph2]), ROOT)["hooks"]["acts"] if a["kind"] == "refused" and a["hook"] == "action-rules-hook.py")
        check(sg2.get("followed") == "no", f"a signing retry with no check before it is not followed: {sg2}")
        hl3 = [x for x in hl if not (x.get("message", {}).get("content") and isinstance(x["message"]["content"], list)
                                    and any(b.get("id") == "h_sign2" for b in x["message"]["content"] if isinstance(b, dict)))]
        ph3 = Path(d) / "hooks3.jsonl"
        ph3.write_text("\n".join(json.dumps(x) for x in hl3) + "\n", encoding="utf-8")
        sg3 = next(a for a in build(parse([ph3]), ROOT)["hooks"]["acts"] if a["kind"] == "refused" and a["hook"] == "action-rules-hook.py")
        check(sg3.get("retried") == "no" and sg3.get("followed", "").startswith("n/a"), f"no retry is not a verdict: {sg3}")
        # 2026-12-01 field report: a guard whose verb is "ask" counted zero acts, and a re-issued
        # secret_read refusal read "retried no" because every non-shape refusal was matched as signing.
        ask_out = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                     "permissionDecisionReason": "This command changes an agent memory folder."}})
        env_reason = ("PreToolUse:Bash hook error: [python3 /x/scripts/action-rules-hook.py]: sota action-rules: "
                      "this command reads a secret-looking file (a `.env`, a key) with a tool that prints it.")
        hl5 = hl[:1] + [
            asst("2026-01-04T00:00:01Z", tu("m_rm", "Bash", {"command": "rmdir -- /h/.claude/projects/k/memory/x"})),
            attach("2026-01-04T00:00:01Z", "hook_success", "PreToolUse:Bash", 'python3 "/x/scripts/memory-guard-hook.py"', ask_out, "m_rm"),
            asst("2026-01-04T00:00:02Z", tu("e_1", "Bash", {"command": "cat .env"})),
            refusal("2026-01-04T00:00:02Z", "e_1", env_reason),
            asst("2026-01-04T00:00:03Z", tu("e_2", "Bash", {"command": "cat .env"})),
        ]
        ph5 = Path(d) / "hooks5.jsonl"
        ph5.write_text("\n".join(json.dumps(x) for x in hl5) + "\n", encoding="utf-8")
        h5 = build(parse([ph5]), ROOT)["hooks"]
        check(h5["per_hook"]["memory-guard-hook.py"]["asked"] == 1, f"an ask is counted: {h5['per_hook']['memory-guard-hook.py']}")
        check(any(a["kind"] == "asked" and a["hook"] == "memory-guard-hook.py" for a in h5["acts"]), "an ask is listed as an act")
        er = next((a for a in h5["acts"] if a["kind"] == "refused" and a["hook"] == "action-rules-hook.py"), {})
        check(er.get("classes") == ["secret_read"] and er.get("retried") == "yes",
              f"a re-issued secret_read refusal is a retry of its own class: {er}")
        check("Asked" in "\n".join(hooks_markdown(h5)), "the hooks table has an Asked column")
        # known-bad: no re-issue of the same class is "not retried", whatever comes after
        ph6 = Path(d) / "hooks6.jsonl"
        ph6.write_text("\n".join(json.dumps(x) for x in hl5[:-1] + [asst("2026-01-04T00:00:03Z", tu("e_3", "Bash", {"command": "ls -l .env"}))]) + "\n", encoding="utf-8")
        er6 = next((a for a in build(parse([ph6]), ROOT)["hooks"]["acts"] if a["kind"] == "refused" and a["hook"] == "action-rules-hook.py"), {})
        check(er6.get("retried") == "no", f"metadata instead of the read is not a retry: {er6}")
        # ROADMAP 99: a language note names a SKILL.md; a later Skill call for it is the follow-through
        lang_note = json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext":
            "SOTA: this session writes python code (/x/a.py). Its index is /x/skills/sota-python/SKILL.md."}})
        hl4 = hl[:1] + [
            asst("2026-01-03T00:00:01Z", tu("L_edit", "Edit", {"file_path": "/w/a.py", "old_string": "a", "new_string": "b"})),
            attach("2026-01-03T00:00:01Z", "hook_success", "PostToolUse:Edit", 'python3 "/x/scripts/code-rules-hook.py"', lang_note, "L_edit"),
            asst("2026-01-03T00:00:02Z", tu("L_skill", "Skill", {"skill": "sota-skills:sota-python"}))]
        ph4 = Path(d) / "hooks4.jsonl"
        ph4.write_text("\n".join(json.dumps(x) for x in hl4) + "\n", encoding="utf-8")
        ln = next((a for a in build(parse([ph4]), ROOT)["hooks"]["acts"] if a["hook"] == "code-rules-hook.py"), {})
        check(ln.get("named") == ["skills/sota-python/SKILL.md"] and ln.get("followed") == "yes",
              f"a language note naming SKILL.md is followed by a later Skill call: {ln}")
        # 2026-12-12 field report: note -> write to the same file -> read -> write printed "followed yes".
        # Known-bad: a second Edit of /w/a.py before the Skill call is late by one write; a write to
        # ANOTHER file in the same place (the control) leaves it followed.
        for label, path, want in (("same file", "/w/a.py", "late (1 write before the read)"),
                                  ("another file", "/w/b.py", "yes")):
            # whole seconds: timestamps compare as strings, and "01.5Z" sorts before "01Z"
            hl4b = hl4[:3] + [
                asst("2026-01-03T00:00:02Z", tu("L_edit2", "Edit", {"file_path": path, "old_string": "b", "new_string": "c"})),
                asst("2026-01-03T00:00:03Z", tu("L_skill", "Skill", {"skill": "sota-skills:sota-python"})),
                asst("2026-01-03T00:00:04Z", tu("L_edit3", "Edit", {"file_path": "/w/a.py", "old_string": "c", "new_string": "d"}))]
            ph4b = Path(d) / "hooks4b.jsonl"
            ph4b.write_text("\n".join(json.dumps(x) for x in hl4b) + "\n", encoding="utf-8")
            lb = next((a for a in build(parse([ph4b]), ROOT)["hooks"]["acts"] if a["hook"] == "code-rules-hook.py"), {})
            check(lb.get("followed") == want, f"a note with a write to {label} before its read is followed={want!r}: {lb}")
        # 2026-11-21: the refusing shapes (gate_chain, cmdline_kill) are followed when the next command
        # no longer has the shape; each class phrase must be in the hook's live note, or no act is classed
        for k, phrase in NOTE_CLASS:
            check(phrase in " ".join(arh.NOTES.get(k, "").split()), f"NOTE_CLASS phrase for {k} is in the hook's note")
        gc_reason = "PreToolUse:Bash hook error: " + arh.NOTES["gate_chain"]
        for label, nxt, want in (("rewritten with &&", "gh pr merge 9 --rebase && git switch -q main", "yes"),
                                 ("re-sent unchanged", "gh pr merge 9 --rebase | tail -1; git switch -q main",
                                  "no (re-sent with the same shape)")):
            hl5 = hl[:1] + [
                asst("2026-01-04T00:00:01Z", tu("g1", "Bash", {"command": "gh pr merge 9 --rebase | tail -1; git switch -q main"})),
                refusal("2026-01-04T00:00:01Z", "g1", gc_reason),
                asst("2026-01-04T00:00:02Z", tu("g2", "Bash", {"command": nxt}))]
            ph5 = Path(d) / "hooks5.jsonl"
            ph5.write_text("\n".join(json.dumps(x) for x in hl5) + "\n", encoding="utf-8")
            gc = next((a for a in build(parse([ph5]), ROOT)["hooks"]["acts"] if a["kind"] == "refused"), {})
            check(gc.get("classes") == ["gate_chain"] and gc.get("followed") == want,
                  f"a gate_chain refusal {label} is followed={want}: {gc}")
        # 2026-12-09: prune is a shape too: followed once the next command is scoped or names its IDs
        pr_reason = "PreToolUse:Bash hook error: " + arh.NOTES["prune"]
        for label, nxt, want in (("scoped by label", "podman image prune -f --filter label=owner=me", "yes"),
                                 ("re-sent unchanged", "podman image prune -f", "no (re-sent with the same shape)")):
            hl7 = hl[:1] + [
                asst("2026-01-04T00:00:01Z", tu("p1", "Bash", {"command": "podman image prune -f >/dev/null"})),
                refusal("2026-01-04T00:00:01Z", "p1", pr_reason),
                asst("2026-01-04T00:00:02Z", tu("p2", "Bash", {"command": nxt}))]
            ph7 = Path(d) / "hooks7.jsonl"
            ph7.write_text("\n".join(json.dumps(x) for x in hl7) + "\n", encoding="utf-8")
            pr = next((a for a in build(parse([ph7]), ROOT)["hooks"]["acts"] if a["kind"] == "refused"), {})
            check(pr.get("classes") == ["prune"] and pr.get("followed") == want,
                  f"a prune refusal {label} is followed={want}: {pr}")
        # a named file the session only searched is "searched or mentioned only", not "never read"
        hl6 = hl + [asst("2026-01-02T00:00:11Z", tu("h_grep21", "Bash", {"command": f"grep -n upload /x/{cs21}"}))]
        ph6 = Path(d) / "hooks6.jsonl"
        ph6.write_text("\n".join(json.dumps(x) for x in hl6) + "\n", encoding="utf-8")
        r6h = build(parse([ph6]), ROOT)
        crn = next((a for a in r6h["hooks"]["acts"] if a["hook"] == "code-rules-hook.py" and a["kind"] == "context"), {})
        check(crn.get("touched_only") == [cs21] and f"`{cs21}` (not read; searched or mentioned only)" in markdown(r6h),
              f"a named file only searched is labelled so: {crn}")
        check(f"| `{cs21}` |" in markdown(r6h) and "| Bash:grep (search) |" in markdown(r6h),
              "the file table names a search as one, matching the hook section")
        hl6b = hl + [asst("2026-01-02T00:00:11Z", tu("h_sedgrep", "Bash",
                                                    {"command": f"sed -n '1,200p' /x/{cs21} | grep -n upload"}))]
        ph6b = Path(d) / "hooks6b.jsonl"
        ph6b.write_text("\n".join(json.dumps(x) for x in hl6b) + "\n", encoding="utf-8")
        md6b = markdown(build(parse([ph6b]), ROOT))
        check("| Bash:sed (search) |" in md6b and "(not read; searched or mentioned only)" in md6b,
              "a reader piped into grep is a search in both sections")
        check(f"`{cs21}` (never read)" in markdown(rh), "a named file the session never touched still reads never read")
        mdh = markdown(rh)
        check("### Hooks that acted" in mdh and "followed yes" in mdh, "the hooks section is printed")
        for leak in ("acme", "/private", "git commit -S -m release", "you declined a control"):
            check(leak not in mdh and leak not in json.dumps({k: v for k, v in rh.items() if k != "hooks"} | {
                "hooks": {"per_hook": hk["per_hook"], "acts": hk["acts"]}}), f"privacy: {leak!r} leaked into the hooks output")
    # ---- diff mode, in a throwaway repo: one pre-existing hit, two new ones (modified + untracked)
    crypto = "skills/sota-golang/rules/05-security.md"
    seed_probe = [s for s in ccp.probes_in((ROOT / crypto).read_text(encoding="utf-8"))
                  if ccp.skip_reason(s) is None and s == "grep -rn 'math/rand' --include='*.go' ."]
    check(len(seed_probe) == 1, "fixture premise: the math/rand probe in golang rules/05")
    if seed_probe:
        pid = cpf.probe_id(crypto, seed_probe[0])
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d) / "r"
            (repo / "app").mkdir(parents=True)
            g = ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
                 "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
            subprocess.run(g + ["init", "-q"], check=True)
            (repo / "app/old.go").write_text("package app\nimport \"math/rand\"\n", encoding="utf-8")
            subprocess.run(g + ["add", "-A"], check=True)
            subprocess.run(g + ["commit", "-q", "-m", "base"], check=True)
            (repo / "app/old.go").write_text("package app\nimport \"math/rand\"\nvar _ = \"math/rand\"\n", encoding="utf-8")
            (repo / "app/new.go").write_text("package app\nimport \"math/rand\"\n", encoding="utf-8")
            (repo / "app/link.go").symlink_to("/etc/hosts")
            dp, err = diff_probes(repo, "HEAD", ROOT)
            check(not err, f"diff mode errored: {err}")
            h = next((x for x in dp.get("hits", []) if x["probe"] == pid), None)
            check(h is not None and h["new"] == 2 and h["pre_existing"] == 1,
                  f"math/rand probe: want new=2 pre=1, got {h and (h['new'], h['pre_existing'])}")
            check(dp.get("skipped_files", 0) >= 1, "an untracked symlink must be skipped, not followed")
            check(dp.get("probes_not_applicable", 0) > 0, "a --include='*.py' probe applies to no .go change")
            check(not dp.get("probes_broken"), f"probes broke on the staged tree: {dp.get('probes_broken')}")
            check(dp.get("probes_missing_path", 0) > 0,
                  "a probe naming a path the diff lacks (a workflow dir) is counted as such, not as run")
            _, bad = diff_probes(repo, "no-such-ref", ROOT)
            check("does not resolve" in bad, "an unresolvable base must be refused, never read as clean")
            # 2026-12-12 field report: an untracked file older than the session is not the session's new
            # code. new.go (untracked, one hit) is dated 2026-01-01; a transcript starting later tables its
            # hit as pre-existing untracked; the control, a transcript starting earlier, keeps it new.
            import copy
            os.utime(repo / "app/new.go", (1767225600, 1767225600))          # 2026-01-01T00:00:00Z
            du = diff_probes(repo, "HEAD", ROOT)[0]
            check(du.get("untracked_files") == 2, f"untracked files counted (new.go, link.go): {du.get('untracked_files')}")
            for since, want_new, want_pre in (("2026-06-01T00:00:00.000Z", 1, 1), ("2025-06-01T00:00:00.000Z", 2, 0)):
                dc = copy.deepcopy(du)
                mark_pre_existing_untracked(dc, since)
                hc = next((x for x in dc["hits"] if x["probe"] == pid), {})
                check(hc.get("new") == want_new and hc.get("pre_existing_untracked", 0) == want_pre
                      and "untracked_mtimes" not in hc,
                      f"transcript from {since}: want new={want_new} pre_untracked={want_pre}, got {hc}")
            check("untracked 2" in diff_markdown(dc, join(None, dc), False), "the untracked count is printed")
            j_none = join(None, dp)
            check(any(q["quadrant"].startswith("unknown") for q in j_none["quadrants"]), "no transcript -> unknown")
            fake = {"files": [{"file": crypto, "kinds": ["read"]}]}
            j_in = join(fake, dp)
            check(any(q["rules_file"] == crypto and q["quadrant"].startswith("loaded + new hit")
                      for q in j_in["quadrants"]), "loaded + new hit -> rule shape")
            check(crypto in j_in["verdict_walk"], "a loaded file is in the verdict walk")
            j_out = join({"files": []}, dp)
            check(any(q["rules_file"] == crypto and "routing gap" in q["quadrant"] for q in j_out["quadrants"]),
                  "not loaded + new hit -> routing gap")
            # a read made only after the code was written (e.g. while writing the report) is not "loaded"
            timed = {"files": [{"file": crypto, "kinds": ["read"],
                                "accesses": [{"ts": "2026-11-15T21:38:00Z", "kind": "read"}]}]}
            j_late = join(timed, dp, "2026-11-15T19:35:00Z")
            check(any(q["rules_file"] == crypto and q["quadrant"].startswith("read only after")
                      and "routing gap" in q["quadrant"] for q in j_late["quadrants"]),
                  "read after the last code edit + new hit -> routing gap, not rule shape")
            check(crypto in j_late["verdict_walk"], "a file read too late stays in the verdict walk")
            j_early = join(timed, dp, "2026-11-15T22:00:00Z")
            check(any(q["rules_file"] == crypto and q["quadrant"].startswith("loaded + new hit")
                      for q in j_early["quadrants"]), "read before the last code edit -> loaded")
            # per-rules-file cutoff (2026-12-14 field report): the hit's own file was written at 19:35, an
            # unrelated file at 22:00; a read at 21:38 came after the code it matched, so it is not "loaded"
            hf = next(w.rsplit(":", 1)[0] for x in dp["hits"] if x["rules_file"] == crypto and x["new"]
                      for w in x["where"])
            per = hit_cutoffs(dp, {hf: "2026-11-15T19:35:00Z", "app/unrelated.go": "2026-11-15T22:00:00Z"})
            check(per.get(crypto) == "2026-11-15T19:35:00Z",
                  f"a rules file's cutoff is the last edit of the file its hit is in, not of any file: {per}")
            j_per = join(timed, dp, "2026-11-15T22:00:00Z", per)
            check(any(q["rules_file"] == crypto and q["quadrant"].startswith("read only after")
                      for q in j_per["quadrants"]),
                  "read after the hit's own file was written, before an unrelated later edit -> read too late")
            check(j_per["per_rules_cutoffs"].get(crypto) == "2026-11-15T19:35:00Z",
                  "a per-rules cutoff that differs from the session-wide one is reported")
            check(hit_cutoffs(dp, {}) == {}, "no recorded edit of the hit's file -> no per-rules cutoff (fallback)")
            sess = Session(calls=[Call("e1", "Edit", "2026-11-15T19:35:00Z", 1, file_path=str(repo / "app/new.go")),
                                  Call("e2", "Edit", "2026-11-15T21:40:00Z", 2, file_path=str(repo / "REPORT.md"))])
            check(code_edit_cutoff(sess, repo, ["app/new.go", "app/old.go"]) == "2026-11-15T19:35:00Z",
                  "cutoff is the last edit of a CHANGED file; a later edit to the report is ignored")
            check(code_edit_cutoff(sess, repo, ["app/new.go", "REPORT.md"]) == "2026-11-15T19:35:00Z",
                  "a later edit to a changed DOC does not move the cutoff past the code (2026-12-14 field report)")
            check(code_edit_cutoff(sess, repo, ["REPORT.md"]) == "2026-11-15T21:40:00Z",
                  "a docs-only diff still gets a cutoff, from the docs")
            check(file_edit_times(sess, repo, ["app/new.go", "REPORT.md", "app/old.go"])
                  == {"app/new.go": "2026-11-15T19:35:00Z", "REPORT.md": "2026-11-15T21:40:00Z"},
                  "file_edit_times maps each edited changed file to its last edit; an unedited one is absent")
            # --repo pointed at a clean worktree (what the --diff refusal recommends) while the session
            # edited the main checkout: the cutoff must still be found (2026-11-24 field report)
            wt = Path(d) / "wt"
            subprocess.run(g + ["worktree", "add", "-q", "--detach", str(wt), "HEAD"], check=True)
            check(code_edit_cutoff(sess, wt, ["app/new.go", "app/old.go"]) == "2026-11-15T19:35:00Z",
                  "a linked worktree as --repo still matches edits recorded under the main checkout")
            late = Session(calls=sess.calls + [
                Call("b1", "Bash", "2026-11-15T20:00:00Z", 3, command="sed -i '' 's/a/b/' app/old.go"),
                Call("b2", "Bash", "2026-11-15T20:05:00Z", 4, command="grep -n x app/old.go"),
                Call("b3", "Bash", "2026-11-15T19:00:00Z", 0, command="cat > app/new.go <<'EOF'\nEOF")])
            check(bash_writes_after(late, "2026-11-15T19:35:00Z", ["app/new.go", "app/old.go"]) == 1,
                  "a Bash write to a changed file after the cutoff is counted; a read, or a write before it, is not")
            other = Path(d) / "elsewhere"
            other.mkdir()
            check(code_edit_cutoff(sess, other, ["app/new.go"]) == ""
                  and edits_outside(sess, worktree_roots(other)) == 2,
                  "a directory outside the repository finds no cutoff and counts both edits as elsewhere")
            for x in dp["hits"]:
                x.pop("where", None)
            md5 = diff_markdown(dp, j_in, False)
            check("app/" not in md5 and "old.go" not in md5, "privacy: a hit path leaked without --show-hits")
    # ---- a session given by path finds its subagent transcripts, recursively; a non-.jsonl is not one
    with tempfile.TemporaryDirectory() as d:
        top = Path(d) / "s1.jsonl"
        top.write_text("", encoding="utf-8")
        check(subagent_transcripts(top) == [], "a session with no subagent folder has none")
        (Path(d) / "s1" / "subagents" / "deep").mkdir(parents=True)
        (Path(d) / "s1" / "subagents" / "a.jsonl").write_text("", encoding="utf-8")
        (Path(d) / "s1" / "subagents" / "deep" / "b.jsonl").write_text("", encoding="utf-8")
        (Path(d) / "s1" / "subagents" / "calls.jsonl.record").write_text("", encoding="utf-8")
        got = [q.name for q in subagent_transcripts(top)]
        check(got == ["a.jsonl", "b.jsonl"], f"subagent discovery: want a.jsonl, b.jsonl; got {got}")
    if fails:
        print(f"FAIL self-test: {len(fails)} of {ran[0]} checks\n  " + "\n  ".join(fails))
        return 1
    print(f"ok self-test: {ran[0]} checks over synthetic transcripts (dedupe, Bash readers and pipes, "
          "checklist range, re-read ordering, probe match, language heuristic, privacy, control chars, "
          "empty refusal, heredoc bodies, hook acts and follow-through, subagent discovery)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
