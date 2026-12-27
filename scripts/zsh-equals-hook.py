#!/usr/bin/env python3
r"""zsh-equals-hook.py — refuse a Bash command whose unquoted `=word` zsh would rewrite or abort on,
or whose `set -- $scalar` zsh would not split, and (2026-10-27) four more bash habits zsh breaks:
a variable named `path`/`status`, a spaced literal expanded unquoted as arguments, `PIPESTATUS`/
`BASH_REMATCH`, and a `git grep` regex escape the platform reads as a plain letter (since 2026-11-21
also `git log -G`, `git log -E --grep`, `git diff -G`, behind a precommand or inside a local `bash -c`;
measured: 5 new refusals over 43,731 recorded calls, all real), and (2026-11-22) an unbraced
`$name:` before a modifier letter (`$c:libs/x` lowercases `$c`).
A Claude Code PreToolUse hook on Bash, ON by default since 2026-10-21 (operator decision, ADOPTION-LOG):
the plugin registers it (hooks/hooks.json) and install.sh's routing setup offers it.

WHY. zsh's EQUALS option (on by default) expands an unquoted word starting with `=` to the path of
the command it names: `=ls` becomes `/bin/ls`, silently. A word that names no command aborts the
whole list at that point: `cat a; echo ===; grep x b` prints `a`, then `(eval):1: == not found`,
and the grep never runs. The part before the cut reads as a complete answer
(sota-shell-scripting rules/06 §1, the `EQUALS` row). The row did not stop the habit: a field report
(2026-10-21) records the row read at 07:30:02Z and broken at 07:31:02Z. A separator typed before
the next command is a reflex, and reading a rule does not change it, so this is the structural
control. MEASURED 2026-10-21 over one operator's local transcripts, 43,848 Bash calls in 1,836
files: 345 ended in `(eval):N: <word> not found`. The counts at the time of writing are in the
ADOPTION-LOG row; re-derive them rather than trusting this line.

WHAT IT FLAGS: a word that begins, unquoted, with `=` and is longer than `=` itself, outside
heredoc bodies, comments and arithmetic `(( ))`. Inside `[[ ]]` the operators `=`, `==` and `=~`
are exempt, because zsh parses them there. Bare `==` OUTSIDE `[[ ]]` is flagged: `[ a == a ]` aborts
with `= not found` (zsh 5.9, measured). The line-499 lint regex in rules/06 missed that shape.
A double-quoted `"$( … )"` is lexed as the command line it is. A cut inside `( )`, `$( )` or a
function body ends only that subshell or that call (measured), so it is flagged all the same: the
half that answers the question is still the half that never ran. NOT LEXED: backquotes inside
double quotes, and `case` patterns. A miss there costs what no hook costs today.

ALSO FLAGS (2026-10-25): `set -- $p` or `set -- ${p}` on a scalar, at the start of a simple
command (after `do`, `then`, `{` and the like). zsh does not word-split an unquoted scalar, so it
sets ONE positional parameter and `$2` is empty: a field report (2026-10-24) has `set -- $p; ssh
-p "$2"` end in `Bad port ''`. Exempt: `$@`, `$*`, `$argv`, `${=p}`, `${(s: :)p}`, `$(cmd)`,
quoted `"$p"`, and a name assigned as an array in the same command (`a=(x y)`). MEASURED over
66,195 local agent Bash calls: 13 matched, all intended splits; every zsh session whose outcome is
visible failed downstream (one argument), so the false-refusal count found there is 0.

ALSO FLAGS (2026-10-27, ROADMAP 85). MEASURED before shipping over 39,715 unique local agent Bash
calls (tool_use ids deduplicated, heredoc bodies and quoted text not lexed), each hit read against
its joined result; the ADOPTION-LOG 2026-10-27 rows carry the method and the examples.
  - `path` or `status` assigned: `for path in`, `read … path`, `local/export/typeset path`,
    `path=…`, `status=$?`. `path` is tied to $PATH (every later command `command not found`),
    `status` is read-only. Exempt: `path=(… $path)`, the zsh idiom. 2 hits, 2 real (rules/06 §1).
  - a name assigned a quoted literal holding a space earlier in the same command, then expanded
    unquoted as an argument or a `for … in` list (`C="--a x"; cmd $C`): zsh passes ONE word.
    Deliberately narrow (`cmd $file` is usually right): not `echo`/`print`/`[`/`test`/declarations,
    not `${=C}`, `"$C"`, or a name reassigned or assigned an array. 9 hits, 9 real (rules/06 §1).
    Since 2026-11-23 a double-quoted value counts when a space survives outside its expansions
    (`S="-o A=1 -i $HOME/k"; ssh $S`); before, any `$` exempted it. 3 more hits over 44,179 calls, 3 real.
  - `$PIPESTATUS`, `${PIPESTATUS[n]}`, `$BASH_REMATCH`, `${BASH_REMATCH[n]}`, unquoted or in double
    quotes: unset in zsh, so empty. Exempt: single quotes (`bash -c '…'`), `\$`, a `:-` fallback
    (`${pipestatus[1]:-$PIPESTATUS}`), and BASH_REMATCH after `setopt bash_rematch`. 8 hits, 8 real
    (the fallback exemption was added on that corpus, after 1 false refusal).
  - `git grep` with `\b \B \< \> \s \S \w \W \d \D` in an -E pattern on macOS, and `\d`/`\D` under -E
    or the default BRE elsewhere (rules/06 §2f). Measured 2026-10-27: macOS git 2.55.0 reads every
    one of them under -E as the plain letter (`a\b` matches `ab`) and honours them under BRE; Debian
    git 2.47.3 (glibc) honours all but `\d`/`\D`, under both. So the check reads sys.platform. 72
    hits; re-run in their repos as -E against -P, 25 had silently dropped matches, 21 gave the same
    count at today's HEAD, 23 could not be re-run, and 3 were deliberate reproductions of this trap.
  The git grep failure is not zsh's: bash on macOS has it too, but the hook acts only under zsh.

ALSO FLAGS (2026-12-22, macOS only): `\b`, `\<` or `\>` in the regex of a local `sed` (an address or
an `s` pattern; never a replacement, where `\<` is a literal `<`). Measured on macOS 26 and Debian 13:
BSD sed reads each as the plain character, with and without -E, so `s/\bfoo/X/` leaves `foo` alone,
edits `bfoo` and exits 0; GNU sed 4.9 honours them. A `sed` on PATH that is not /usr/bin/sed is
exempt. MEASURED over 39,519 unique local agent Bash calls in 466 transcripts, 13,342 naming sed: 4
hits, each read: 3 real (one was a rename that did not happen) and 1 a deliberate reproduction. `\s`,
`\w`, `\d` and `\B` fail the same way; a further 18 calls hold one,
were not read, and are not flagged.

ALSO FLAGS (2026-11-15): `for x in $v` or `${v}` where the same command assigned `v` from a command
substitution (`v=$(…)`, `v="$(…)"`, ``v=`…` ``, also after `local`/`export`/…). zsh loops ONCE over
the whole output; `${(f)v}`, `${=v}` and `for x in $(cmd)` are exempt, as are a name reassigned or
assigned an array. Only the `for` list: as a command operand the same shape was right 27 times in
a sample of 30 (one-word values: an id, a sha, `head -1`). MEASURED over 38,118 unique local agent
Bash calls in 434 transcripts (labels written first; data git-ignored): 20 `for` hits, every one
read against its result, 11 ran once over a joined list (`No such file` naming several paths, a
malformed URL, one row for 45 keys). Of the 18 whose list word is the bare variable, the other 7
ran right only because a list-producing command (`grep -rl … | head -3`, `find`) happened to
return one item; `${(f)v}` is correct for all 18. The operator accepted that rate (2026-11-15).

ALSO FLAGS (2026-11-15, NOMATCH): an unquoted glob word with an `=` before its first glob character,
`--include=*.rs` or `-o custom-columns=N:.x[0]`. zsh matches the WHOLE word against file names, none
is called `--include=…`, so NOMATCH aborts the command (`no matches found`) and the search never ran.
Exempt: quotes, `[[ ]]`, `case` patterns, assignments, words starting with `=` (the EQUALS check),
a `noglob` command, and a command that sets `nonomatch`/`nullglob`. MEASURED over 38,283 unique
local agent Bash calls (labels written first; data git-ignored): 159 such words, every one that
zsh reached aborted (123 of 123; the other 36 sat after an abort in the same command). A glob
OPERAND (`ls *.md`) was measured too and is NOT refused: only 187 of 4,632 aborted.

ALSO FLAGS (2026-11-22, a field report's F3): an unbraced `$name:` followed by a zsh modifier letter
(`a A c e h l P q Q r s t u`, measured over all 52 ASCII letters in zsh 5.9) and then another letter,
unquoted or in double quotes: `git show $c:libs/x` reads `$c:l` (lowercase) + `ibs/x`, `$SP:ro`
applies `:r`, `$rev:skills` is `:s` with `k` as delimiter (`bad substitution`), `$ref:container` is
`:c` (a PATH search). Exempt: `${c}:`, single quotes, `\$`, a digit or `$` after the colon (`$h:8080`,
`$a:$b`), and the deliberate idioms `$f:t`, `$f:t:r`, `$v:s/a/b/` (no second letter). MEASURED over
44,718 unique local agent Bash calls in 500 transcripts, each hit read against its result: 11 hits in
8 transcripts, 10 real (4 `bad substitution`, 4 a mangled revision git rejected, 1 silent zero, 1
dropped mount option) and 1 a deliberate reproduction of this trap.

ONLY UNDER zsh: it works out the shell Claude Code runs Bash commands in the way Claude Code does
(CLAUDE_CODE_SHELL, then $SHELL, then the first zsh or bash on PATH; see agent_shell) and acts only
when that is zsh. Under bash `echo ===` is harmless and the hook allows everything.
NOT THE `=word` CHECK UNDER CLAUDE CODE 2.1.328 OR LATER (2026-12-27). That release turned zsh's
EQUALS option off for its Bash tool ("Fixed Bash commands in zsh stopping with a "not found" error at
a word that starts with `=`", its CHANGELOG), so `echo ===` prints `===` there. The other checks still
hold: with 2.1.358, NOMATCH is still on and an unquoted scalar is still not split. The version is read from AI_AGENT
(`claude-code_2-1-358_harness` in a hook's environment, seen in 2.1.286 and 2.1.358); when it is
absent, unreadable or older, the check stays. On one machine 126 of the hook's 298 refusals since that release came from
this check. `--check` keeps it: a script may run in any zsh.
To reproduce one of these traps on purpose, run it inside `zsh -fc '…'`: quoted text is not lexed.
SOTA_ZSH_EQUALS_HOOK=off (or 0 / false / no) disables it, and =on forces every check whatever the
shell and the version.

ON A HIT it exits 2 with the reason on stderr. Claude Code blocks the call and shows Claude that
text as the tool's error (code.claude.com/docs/en/hooks, "Exit code 2", verified 2026-10-21). It
never rewrites the command: a silent rewrite would hide the habit on every host without the hook.
Every internal error allows and says so on stderr (fail-open, loudly: a broken guard must not brick
the shell).

Install without the plugin (user or project settings.json; install.sh --routing writes this):
  "hooks": {
    "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 /ABS/PATH/scripts/zsh-equals-hook.py"}]}]
  }
Lint a snippet or a checklist (the rules/06 audit item): python3 scripts/zsh-equals-hook.py --check
FILE… — each file is lexed as one zsh command line; exit 1 on any hit, 2 on an unreadable file, and
it prints the bytes it read beside the verdict, so a zero is not a lint that read nothing.
Self-test: python3 scripts/zsh-equals-hook.py --self-test   (add --require-zsh to fail when zsh is
absent rather than skip the half that checks each case against the real shell)
"""
import json
import os
import re
import sys

# shutil, subprocess and tempfile are imported inside self_test(): this runs before every Bash
# call, and moving them here took a call from 137 to 85 ms median (bare python3: 69; 2026-10-21).

OPERATORS = set(";&|()<>`\n")
COND_OPERATORS = {"=", "==", "=~"}
# `set -- $p` in zsh: an unquoted scalar is NOT word-split (no SH_WORD_SPLIT), so it sets ONE
# positional parameter. `$@`, `$*`, `$argv`, `${=p}`, `${(s: :)p}` and `$(cmd)` do not match.
SCALAR_REF = re.compile(r"\$(?:([A-Za-z_][A-Za-z0-9_]*)|\{([A-Za-z_][A-Za-z0-9_]*)\})")
ARRAY_ASSIGN = re.compile(r"(?:^|[\s;&|(])(?:typeset -a |local -a |declare -a )?([A-Za-z_][A-Za-z0-9_]*)=\(")
RESERVED = {"do", "then", "else", "elif", "{", "!", "time", "if", "while", "until"}
ASSIGN = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\+?=(.*)", re.DOTALL)
# zsh special parameters a bash habit clobbers: `path` is tied to $PATH, `status` is read-only.
SPECIAL_NAMES = {"path", "status"}
DECLARE = {"local", "typeset", "declare", "export", "readonly", "integer", "float", "private"}
# `read` options that take the NEXT word as a value rather than a variable name
READ_VALUE_OPTS = set("dupitnNk")
# bash-only variables that zsh leaves unset: `${pipestatus[1]}` and `$match` are the zsh names
BASH_VARS = re.compile(r"\$\{?(PIPESTATUS|BASH_REMATCH)(?![A-Za-z0-9_])")
# An unbraced `$name:` before a letter zsh reads as a history-style MODIFIER (2026-11-22). Measured
# zsh 5.9: of the 52 ASCII letters, `a A c e h l P q Q r s t u` were consumed (`$v:lzz` printed `/a/b.czz`,
# `$v:szz` errored), every other letter stayed literal. Only a modifier letter FOLLOWED BY ANOTHER
# LETTER is flagged: `$c:libs` (`:l`), `$SP:ro` (`:r`), `$rev:skills` (`:s`), which is the shape of
# every corpus hit, while the deliberate idioms `$f:t`, `$f:t:r` and `$v:s/a/b/` stay allowed.
MODIFIER_REF = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*):([aAcehlPqQrstu][A-Za-z]+)")
# The expansions inside a double-quoted value (2026-11-23, a field report's F3): a value is SPACED when a
# space survives once these are removed. `"-o A=1 -i $HOME/k -p 22"` keeps its literal spaces and zsh
# passes it as ONE word all the same; before this, any `$` or backtick in the value exempted it.
# `"$(cmd a b)"`, `"$x"` and `"${x}"` stay exempt: their only spaces, if any, are inside an expansion,
# whose value this lexer cannot know. Replayed over 44,179 local Bash calls: 3 new hits, all real.
EXPANSION = re.compile(r"\\.|\$\{[^}]*\}|\$\((?:[^()]|\([^()]*\))*\)|`[^`]*`|\$[A-Za-z_][A-Za-z0-9_]*|\$[0-9#?@*$!-]")
# The escapes `git grep` patterns silently fail on, measured 2026-10-27 over a file holding
# `foo 53 bar`: on macOS (git 2.55.0, system regex) every one of these matches nothing under -E and
# matches under the default BRE; on Debian (git 2.47.3, glibc) only `\d`/`\D` fail, under -E and BRE.
GREP_ESCAPES_DARWIN_ERE = set("bB<>sSwWdD")
GREP_ESCAPES_ANY = set("dD")
SED_ESCAPES_DARWIN = set("b<>")


def _skip_quoted(s, i, quote, subs=None):
    """i is just past the opening quote; return the index just past the closing one. Inside
    double quotes a `$( … )` is a nested command line with quotes of its own: it is skipped as a
    unit (else its inner `"` ends the string early and the quoting desyncs) and, when `subs` is
    given, appended to it so the caller can lex it, since zsh expands `=word` in there too."""
    while i < len(s):
        c = s[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if c == quote:
            return i + 1
        if quote == '"' and s.startswith("$(", i) and not s.startswith("$((", i):
            end = _skip_cmdsub(s, i + 2)
            if subs is not None:
                subs.append(s[i + 2:end - 1])
            i = end
            continue
        i += 1
    return i


def _skip_cmdsub(s, i):
    """i is just past `$(`; return the index just past the matching `)`."""
    depth = 1
    while i < len(s) and depth:
        c = s[i]
        if c in "'\"":
            i = _skip_quoted(s, i + 1, c)
            continue
        if c == "\\":
            i += 2
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        i += 1
    return i


def _skip_arith(s, i):
    """i is just past `((`; return the index just past the matching `))`."""
    depth = 2
    while i < len(s) and depth:
        if s[i] == "(":
            depth += 1
        elif s[i] == ")":
            depth -= 1
        i += 1
    return i


def _read_heredoc_word(s, i):
    """i is just past `<<`; return (delimiter, strip_tabs, index after the delimiter word)."""
    strip = i < len(s) and s[i] == "-"
    if strip:
        i += 1
    while i < len(s) and s[i] in " \t":
        i += 1
    word = []
    while i < len(s) and s[i] not in " \t" and s[i] not in OPERATORS:
        if s[i] in "'\"":
            end = _skip_quoted(s, i + 1, s[i])
            word.append(s[i + 1:end - 1])
            i = end
        elif s[i] == "\\":
            word.append(s[i + 1:i + 2])
            i += 2
        else:
            word.append(s[i])
            i += 1
    return "".join(word), strip, i


def equals_words(cmd):
    """Return the unquoted `=word`s zsh's EQUALS would expand, in order."""
    return _lex(cmd)["equals"]


def split_words(cmd):
    """Return each unquoted `$name` in `set -- $name` that zsh will NOT word-split, in order."""
    return _lex(cmd)["split"]


def _dequote(w):
    """The value of one shell word after quote removal (no expansion): `'\\b'` -> `\\b`."""
    out, i, n = [], 0, len(w)
    while i < n:
        c = w[i]
        if c == "\\":
            out.append(w[i + 1:i + 2])
            i += 2
        elif c == "'":
            j = w.find("'", i + 1)
            j = n if j < 0 else j
            out.append(w[i + 1:j])
            i = j + 1
        elif c == '"':
            i += 1
            while i < n and w[i] != '"':
                if w[i] == "\\" and i + 1 < n and w[i + 1] in '$`"\\\n':
                    out.append(w[i + 1])
                    i += 2
                else:
                    out.append(w[i])
                    i += 1
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


NOMATCH_OFF = re.compile(r"(?:^|[\s;&|(])(?:setopt\s[^;\n]*\b(?:no_?nomatch|null_?glob|csh_?null_?glob)"
                         r"|unsetopt\s[^;\n]*\bnomatch)\b", re.IGNORECASE)
ASSIGN_LIKE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\[[^\]]*\])?\+?=")


def _nomatch_word(word):
    """True when zsh would glob `word` and an `=` comes before its first unquoted glob character
    (`--include=*.rs`, `custom-columns=N:.x[0]`): no file is named like that, so NOMATCH aborts.
    Quoted text, `\\x`, `${…}` and `$?`/`$*` carry no glob; an assignment and a word starting
    with `=` (the EQUALS check) are not this check's."""
    if word.startswith("=") or ASSIGN_LIKE.match(word):
        return False
    i, seen_eq = 0, False
    while i < len(word):
        c = word[i]
        if c == "\\":
            i += 2
            continue
        if c in "'\"":
            i = _skip_quoted(word, i + 1, c)
            continue
        if word.startswith("${", i):
            depth, i = 0, i + 1
            while i < len(word):
                depth += {"{": 1, "}": -1}.get(word[i], 0)
                i += 1
                if depth == 0:
                    break
            continue
        if c == "$":
            i += 2 if i + 1 < len(word) and word[i + 1] in "?*#@!$-" else 1
            continue
        if c == "=":
            seen_eq = True
        elif c in "*?[":
            return seen_eq
        i += 1
    return False


def _bash_vars(word):
    """`$PIPESTATUS` / `${BASH_REMATCH…}` references zsh would expand in this raw word: unquoted or
    inside double quotes, not escaped, not in single quotes (a `$( )` inside "" is lexed on its own)."""
    out, i, dq = [], 0, False
    while i < len(word):
        c = word[i]
        if c == "\\":
            i += 2
            continue
        if c == "'" and not dq:
            j = word.find("'", i + 1)
            i = len(word) if j < 0 else j + 1
            continue
        if c == '"':
            dq, i = not dq, i + 1
            continue
        if c == "$" and word.startswith("$(", i) and not word.startswith("$((", i):
            i = _skip_cmdsub(word, i + 2)
            continue
        if c == "$":
            m = BASH_VARS.match(word, i)
            # `${pipestatus[1]:-$PIPESTATUS}` names the bash form only as a fallback: exempt
            if m and not word.endswith((":-", ":="), 0, i):
                end = word.find("}", i) + 1 if m.group(0).startswith("${") else m.end()
                out.append(word[i:end or m.end()])
        i += 1
    return out


def _modifier_refs(word):
    """Unbraced `$name:<modifier letter><letter>…` zsh would expand in this raw word: unquoted or
    inside double quotes, not escaped, not in single quotes (a `$( )` inside "" is lexed on its own)."""
    out, i, dq = [], 0, False
    while i < len(word):
        c = word[i]
        if c == "\\":
            i += 2
            continue
        if c == "'" and not dq:
            j = word.find("'", i + 1)
            i = len(word) if j < 0 else j + 1
            continue
        if c == '"':
            dq, i = not dq, i + 1
            continue
        if c == "$" and word.startswith("$(", i) and not word.startswith("$((", i):
            i = _skip_cmdsub(word, i + 2)
            continue
        if c == "$":
            m = MODIFIER_REF.match(word, i)
            if m:
                out.append(m.group(0))
                i = m.end()
                continue
        i += 1
    return out


def _bad_escapes(pattern, ptype, darwin):
    """The backslash escapes in a `git grep` pattern that match nothing for this pattern type here."""
    bad, i = [], 0
    while i < len(pattern) - 1:
        if pattern[i] == "\\":
            e = pattern[i + 1]
            if (ptype == "E" and darwin and e in GREP_ESCAPES_DARWIN_ERE) or \
                    (ptype in "EG" and not darwin and e in GREP_ESCAPES_ANY):
                bad.append("\\" + e)
            i += 2
            continue
        i += 1
    return bad


PARAM_DEFAULT_EQ = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*:?[-=+?](=[^}\s]*)\}")


def _param_default_equals(word):
    """`${x:-=zzz}` unquoted: zsh applies EQUALS to the default word, and `zzz not found` aborts
    (sibling sweep 2026-11-21). Inside double quotes it is left alone."""
    out, quote = [], None
    for k, ch in enumerate(word):
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif word.startswith("${", k):
            m = PARAM_DEFAULT_EQ.match(word, k)
            if m and len(m.group(1)) > 1:
                out.append(m.group(1))
    return out


GIT_WRAPPERS = {"env", "command", "nice", "nohup", "time", "exec", "sudo", "xargs", "timeout", "builtin"}
WRAPPER_VALUE = {"-n", "-u", "-g", "-s", "-k", "-I", "-P", "-L", "-d", "-C"}


def _unwrap(dw):
    """Drop precommands and their flags (`env X=1 git …`, `timeout 10 git …`, `xargs -0 git …`)."""
    while dw and (dw[0] in GIT_WRAPPERS or ASSIGN.fullmatch(dw[0])):
        w, dw = dw[0], dw[1:]
        while dw and dw[0].startswith("-") and len(dw) > 1:
            dw = dw[2:] if dw[0] in WRAPPER_VALUE else dw[1:]
        if w == "timeout" and dw and re.fullmatch(r"[0-9.]+[smhd]?", dw[0]):
            dw = dw[1:]
    return dw


def _git_log_regex(sub, args):
    """`git log -G<re>` / `git diff -G <re>` (an ERE, measured 2026-11-21: `\b` matched nothing on
    macOS git 2.55.0) and `--grep=<re>` under -E/-P."""
    pats, gtype = [], "G"
    j = 0
    while j < len(args):
        a = args[j]
        if a == "--":
            break
        if a in ("-E", "--extended-regexp"):
            gtype = "E"
        elif a in ("-P", "--perl-regexp"):
            gtype = "P"
        elif a.startswith("-G"):
            v = a[2:] or (args[j + 1] if j + 1 < len(args) else "")
            j += 0 if a[2:] else 1
            pats.append((v, "E"))
        elif a.startswith("--grep"):
            name, eq, v = a.partition("=")
            if not eq:
                v = args[j + 1] if j + 1 < len(args) else ""
                j += 1
            pats.append((v, None))
        j += 1
    return [(p, t or gtype) for p, t in pats]


def _git_grep(dw, darwin):
    """dw: the dequoted words of one simple command. Return [(pattern, [escapes])] for a `git grep`
    whose pattern carries an escape the regex type cannot match on this platform."""
    dw = _unwrap(dw)
    if not dw or dw[0] != "git":
        return []
    i = 1
    while i < len(dw) and dw[i].startswith("-"):
        i += 2 if dw[i] in {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"} else 1
    if i < len(dw) and dw[i] in ("log", "diff", "show", "whatchanged"):
        return [(p, bad) for p, t in _git_log_regex(dw[i], dw[i + 1:]) for bad in [_bad_escapes(p, t, darwin)] if bad]
    if i >= len(dw) or dw[i] != "grep":
        return []
    ptype, pats, explicit, j = "G", [], False, i + 1
    types = {"--extended-regexp": "E", "--basic-regexp": "G", "--perl-regexp": "P", "--fixed-strings": "F"}
    long_value = {"--max-depth", "--threads", "--context", "--after-context", "--before-context",
                  "--max-count", "--file", "--regexp"}
    while j < len(dw):
        a = dw[j]
        if a == "--":
            break
        if a.startswith("--"):
            name, eq, val = a.partition("=")
            ptype = types.get(name, ptype)
            if name in long_value and not eq:
                val = dw[j + 1] if j + 1 < len(dw) else ""
                j += 1
            if name == "--regexp":
                pats.append(val)
                explicit = True
        elif a.startswith("-") and len(a) > 1:
            k = 1
            while k < len(a):
                ch = a[k]
                if ch in "EGPF":
                    ptype = ch
                elif ch in "ABCmef":
                    val = a[k + 1:]
                    if not val:
                        val = dw[j + 1] if j + 1 < len(dw) else ""
                        j += 1
                    if ch == "e":
                        pats.append(val)
                        explicit = True
                    break
                k += 1
        elif not explicit and not pats:
            pats.append(a)
        j += 1
    out = []
    for p in pats:
        bad = _bad_escapes(p, ptype, darwin)
        if bad:
            out.append((p, bad))
    return out


def _sed_regexes(script):
    """The regex parts of a sed script (addresses and `s` patterns) as (regex, delimiter). A
    replacement is not one: `\\<` there is a literal `<`."""
    out, i, n = [], 0, len(script)

    def read(i, delim, classes):
        start = i
        while i < n and script[i] != delim:
            if script[i] == "\\":
                i += 2
            elif classes and script[i] == "[":
                j = i + 1 + (script[i + 1:i + 2] == "^")
                j = script.find("]", j + 1)
                i = j + 1 if j > 0 else i + 1
            else:
                i += 1
        return script[start:i], i + 1

    while i < n:
        c = script[i]
        if c == "/" or (c == "\\" and i + 1 < n):
            delim = c if c == "/" else script[i + 1]
            rx, i = read(i + (1 if c == "/" else 2), delim, True)
            out.append((rx, delim))
        elif c in "sy" and i + 1 < n:
            delim = script[i + 1]
            rx, i = read(i + 2, delim, c == "s")
            _, i = read(i, delim, False)
            if c == "s":
                out.append((rx, delim))
            while i < n and script[i] not in ";}\n":       # flags, or `w file`
                i += 1
        elif c in "aicrRwW:btT#":                          # text, a file name or a label
            end = script.find("\n", i)
            semi = script.find(";", i) if c in "btT" else -1
            i = min(x for x in (end, semi, n) if x >= 0) + 1
        else:
            i += 1
    return out


def _sed(dw, darwin):
    """[(regex, [escapes])] for a local BSD `sed` whose regex holds `\\b`, `\\<` or `\\>`."""
    dw = _unwrap(dw)
    if not darwin or not dw or dw[0] not in ("sed", "/usr/bin/sed"):
        return []
    scripts, explicit, j = [], False, 1
    while j < len(dw):
        a = dw[j]
        if a.startswith("-") and len(a) > 1 and a != "--":
            k = 1
            while k < len(a):
                if a[k] in "ef":
                    val = a[k + 1:] or (dw[j + 1] if j + 1 < len(dw) else "")
                    j += 0 if a[k + 1:] else 1
                    explicit = True
                    if a[k] == "e":
                        scripts.append(val)
                    break
                if a[k] in "iI":                           # BSD: the suffix is required, attached or next
                    j += 0 if a[k + 1:] else 1
                    break
                k += 1
        elif a != "--" and not explicit and not scripts:
            scripts.append(a)
        j += 1
    out = []                                               # judged on PATH last: it stats directories
    for s in scripts:
        for rx, delim in _sed_regexes(s):
            bad = ["\\" + e for e in re.findall(r"\\(.)", rx, re.DOTALL) if e in SED_ESCAPES_DARWIN and e != delim]
            if bad:
                out.append((rx, bad))
    return out if out and not _other_sed(dw[0]) else []


def _other_sed(head):
    """True when this Mac's `sed` is not the BSD one (a GNU sed first on PATH honours the escapes)."""
    if sys.platform != "darwin" or head != "sed":
        return False
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if d and os.access(os.path.join(d, "sed"), os.X_OK):
            return os.path.realpath(os.path.join(d, "sed")) != "/usr/bin/sed"
    return False


def _special_names(w):
    """The `path`/`status` a simple command assigns: `for path in`, `read … path`, `local path=`,
    `status=$?`. A zsh array edit of `path` itself (`path=(… $path)`) is the zsh idiom and exempt."""
    out, k = [], 0
    while k < len(w):
        m = ASSIGN.fullmatch(w[k])
        if not m:
            break
        if m.group(1) in SPECIAL_NAMES and not (m.group(2).startswith("(") and m.group(1) == "path"):
            out.append(w[k])
        k += 1
    if k >= len(w):
        return out
    head, rest = w[k], w[k + 1:]
    if head in {"for", "select"}:
        for x in rest:
            if x in {"in", "("} or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", x):
                break
            if x in SPECIAL_NAMES:
                out.append(f"{head} {x}")
    elif head == "read":
        skip = False
        for x in rest:
            if skip:
                skip = False
            elif x.startswith("-"):
                skip = x[-1] in READ_VALUE_OPTS
            elif x.split("?", 1)[0] in SPECIAL_NAMES:
                out.append(f"read {x}")
    elif head in DECLARE:
        for x in rest:
            name = x.split("=", 1)[0].rstrip("+")
            if name in SPECIAL_NAMES and not (name == "path" and x[len(name):].lstrip("+=").startswith("(")):
                out.append(f"{head} {x}")
    return out


def _analyze(words, st, hits):
    """Run the per-simple-command checks over one command's raw words."""
    pending, st["nm_pending"] = st["nm_pending"], []
    while words and words[0] in RESERVED:
        words = words[1:]
    if pending and not (words and _dequote(words[0]) == "noglob"):
        hits["nomatch"].extend(pending)
    hits["split"].extend(_set_split(words, st["arrays"]))
    if not words:
        return
    dw = [_dequote(x) for x in words]
    hits["special"].extend(_special_names(words))
    k = 0
    assigns = []
    while k < len(words) and ASSIGN.fullmatch(words[k]):
        m = ASSIGN.fullmatch(words[k])
        assigns.append((m.group(1), m.group(2)))
        k += 1
    if k < len(words):
        head = dw[k]
        # The scalar AS the command (`G='git -c user.email=t@t'; $G commit`): zsh looks up one word,
        # "command not found: git -c user.email=t@t" (this session's own reproduction, 2026-11-21:
        # the plain control repo got no commit, and only the control showed it).
        m = SCALAR_REF.fullmatch(words[k])
        name = m and (m.group(1) or m.group(2))
        if name and name in st["spaced"] and name not in st["arrays"]:
            hits["argv"].append(("(as the command)", words[k]))
        if head == "for" and "in" in dw[k:]:
            args = words[k + dw[k:].index("in") + 1:]
        elif head in {"echo", "print", "[", "test", "[[", "set", "export", "local", "typeset",
                      "declare", "readonly", "unset"}:
            args = []
        else:
            args = words[k + 1:]
        for x in args:
            m = SCALAR_REF.fullmatch(x)
            name = m and (m.group(1) or m.group(2))
            if name and name in st["spaced"] and name not in st["arrays"]:
                hits["argv"].append((head, x))
            elif name and head == "for" and name in st["cmdsub"] and name not in st["arrays"]:
                hits["cmdsub"].append(x)
        for pat, bad in _git_grep(dw[k:], st["darwin"]):
            hits["gitgrep"].append((pat, bad))
        hits["sed"].extend(_sed(dw[k:], st["darwin"]))
        inner = _unwrap(dw[k:])
        if inner and inner[0].rsplit("/", 1)[-1] in ("bash", "sh", "zsh", "dash"):
            for n, a in enumerate(inner[1:-1], 1):
                if a.startswith("-") and not a.startswith("--") and "c" in a[1:]:
                    h = _lex(inner[n + 1], st["darwin"])
                    hits["gitgrep"].extend(h["gitgrep"])
                    hits["sed"].extend(h["sed"])
                    break
        if head in DECLARE:                     # `local v=$(…)`: the assignment follows the head
            for x in words[k + 1:]:             # (cmdsub only: argv was calibrated without these)
                m = ASSIGN.fullmatch(x)
                if m:
                    _track_cmdsub(st, m.group(1), m.group(2))
    for name, val in assigns:
        q = val[:1]
        if q in "'\"" and len(val) > 1 and val.endswith(q) and " " in val and \
                not (q == '"' and " " not in EXPANSION.sub("", val[1:-1])):
            st["spaced"].add(name)
        else:
            st["spaced"].discard(name)
        _track_cmdsub(st, name, val)


def _track_cmdsub(st, name, val):
    """Remember a name whose value came from a command substitution; forget it on any other value."""
    if val in ("$(", "`") or val.startswith(('"$(', '"`')):
        st["cmdsub"].add(name)
    else:
        st["cmdsub"].discard(name)


def _set_split(words, arrays):
    """The scalar `$name` arguments of a `set -- …` simple command (leading reserved words skipped)."""
    while words and words[0] in RESERVED:
        words = words[1:]
    if words[:2] != ["set", "--"]:
        return []
    out = []
    for w in words[2:]:
        m = SCALAR_REF.fullmatch(w)
        if m and (m.group(1) or m.group(2)) not in arrays | {"argv"}:
            out.append(w)
    return out


CHECKS = ("equals", "split", "special", "argv", "bashvar", "gitgrep", "cmdsub", "nomatch", "modifier", "sed")


def _lex(cmd, darwin=None):
    """Lex one zsh command line; return {check: [hits]} for every check in CHECKS."""
    if darwin is None:
        darwin = sys.platform == "darwin"
    hits = {k: [] for k in CHECKS}
    found = hits["equals"]
    s, i = cmd, 0
    at_start, cond, heredocs = True, 0, []
    words = []
    st = {"arrays": set(ARRAY_ASSIGN.findall(cmd)), "spaced": set(), "cmdsub": set(), "darwin": darwin,
          "nm_pending": [], "case": 0}
    nomatch_off = NOMATCH_OFF.search(cmd) is not None
    rematch_on = re.search(r"setopt\s[^;\n]*bash_?rematch", cmd, re.IGNORECASE) is not None

    def sub(inner):
        h = _lex(inner, darwin)
        for k in CHECKS:
            hits[k].extend(h[k])

    while i < len(s):
        c = s[i]
        if c == "\n":
            i += 1
            for delim, strip in heredocs:
                while i < len(s):
                    end = s.find("\n", i)
                    end = len(s) if end < 0 else end
                    line = s[i:end]
                    i = end + 1
                    if (line.lstrip("\t") if strip else line) == delim:
                        break
            heredocs, at_start = [], True
            _analyze(words, st, hits)
            words = []
            continue
        if c in " \t":
            i, at_start = i + 1, True
            continue
        if at_start and s.startswith("\\\n", i):   # a line continuation: the next line starts the word
            i += 2
            continue
        if s.startswith("<<<", i):              # a here-string; its operand is an ordinary word
            i, at_start = i + 3, True
            continue
        if s.startswith("<<", i):
            delim, strip, i = _read_heredoc_word(s, i + 2)
            heredocs.append((delim, strip))
            at_start = True
            continue
        if at_start and c == "#":
            end = s.find("\n", i)
            i = len(s) if end < 0 else end
            continue
        if s.startswith("$((", i) or (at_start and s.startswith("((", i)):
            i = _skip_arith(s, i + (3 if c == "$" else 2))
            at_start = False
            continue
        if c in OPERATORS:
            i, at_start = i + 1, True
            _analyze(words, st, hits)
            words = []
            continue
        if at_start:
            end, subs = i, []
            while end < len(s) and s[end] not in " \t" and s[end] not in OPERATORS:
                if s[end] == "\\":                 # an escaped character opens no quote: 'a'\\''b'
                    end = min(end + 2, len(s))
                else:
                    end = _skip_quoted(s, end + 1, s[end], subs) if s[end] in "'\"" else end + 1
            word = s[i:end]
            # `name=(…)`: the `(` is an operator to this lexer, so mark the assignment as an array one;
            # `name=$(…)` and ``name=`…` `` also end at an operator, so keep a marker for _analyze
            # (`name=$((…))` is arithmetic, not a command substitution)
            if word.endswith("=") and s.startswith("(", end):
                words.append(word + "(")
            elif word.endswith("=$") and s.startswith("(", end) and not s.startswith("((", end):
                words.append(word + "(")
            elif word.endswith("=") and s.startswith("`", end):
                words.append(word + "`")
            else:
                words.append(word)
            hits["bashvar"].extend(v for v in _bash_vars(word)
                                   if not (rematch_on and "BASH_REMATCH" in v))
            hits["modifier"].extend(_modifier_refs(word))
            for inner in subs:
                sub(inner)
            if word == "case":
                st["case"] += 1
            elif word == "esac" and st["case"]:
                st["case"] -= 1
            elif not cond and not st["case"] and not nomatch_off and _nomatch_word(word):
                st["nm_pending"].append(word)
            if word == "[[":
                cond += 1
            elif word == "]]" and cond:
                cond -= 1
            elif word.startswith("=") and word != "=" and not (cond and word in COND_OPERATORS):
                found.append(word)
            elif not cond:
                found.extend(_param_default_equals(word))
            i, at_start = end, False
            continue
        if c in "'\"":
            subs = []
            i = _skip_quoted(s, i + 1, c, subs)
            for inner in subs:
                sub(inner)
        elif c == "\\":
            i += 2
        else:
            i += 1
    _analyze(words, st, hits)
    return hits


def reason(words):
    shown = ", ".join(f"`{w}`" for w in words[:5])
    return (
        f"zsh EQUALS: unquoted {shown} begins with `=`. zsh rewrites `=cmd` to that command's path, "
        "and a word naming no command aborts the whole list right there: what ran before it "
        "prints, nothing after it runs. Quote it (`echo '==='`), separate with `echo ---`, and "
        "use `[[ a == b ]]` rather than `[ a == b ]`. Not run. "
        "(sota-shell-scripting rules/06 §1; this hook: scripts/zsh-equals-hook.py)"
    )


def split_reason(words):
    shown = ", ".join(f"`set -- {w}`" for w in words[:5])
    return (
        f"zsh word splitting: {shown} sets ONE positional parameter in zsh, which does not split an "
        "unquoted scalar the way bash does, so `$2` is empty (measured: `Bad port ''`). Split it "
        "explicitly: `set -- ${=p}` (zsh), or `read -r a b <<<\"$p\"` (both shells). If the name is "
        "an array, write `set -- \"${p[@]}\"`. Not run. "
        "(sota-shell-scripting rules/01 §3; this hook: scripts/zsh-equals-hook.py)"
    )


def special_reason(hits):
    shown = ", ".join(f"`{w}`" for w in hits[:5])
    return (
        f"zsh special parameter: {shown}. In zsh `path` is the array tied to $PATH, so assigning it "
        "empties the command search path and every later command fails `command not found`; "
        "`status` is read-only, so `status=$?` aborts the list. Rename it (`p`, `f`, `rc`). Not run. "
        "(sota-shell-scripting rules/06 §1, the `path`/`status` row; this hook: scripts/zsh-equals-hook.py)"
    )


def argv_reason(hits):
    shown = ", ".join(f"`{w}` {cmd}" if cmd.startswith("(") else f"`{cmd} {w}`" for cmd, w in hits[:5])
    return (
        f"zsh word splitting: {shown} passes the variable as ONE argument in zsh, which does not "
        "split an unquoted scalar, and this command assigned it a value with a space. bash would "
        "split it; zsh hands the callee one word, which it rejects or silently misreads (measured: an option list reported back as one `unrecognized arguments:` string). "
        "Write `${=T}` (zsh), or use an array: `T=(a b); cmd \"${T[@]}\"`. Not run. "
        "(sota-shell-scripting rules/06 §1, the unquoted `$var` row; this hook: scripts/zsh-equals-hook.py)"
    )


def bashvar_reason(hits):
    shown = ", ".join(f"`{w}`" for w in hits[:5])
    return (
        f"bash-only variable in zsh: {shown}. zsh leaves `PIPESTATUS` unset (its form is "
        "`${pipestatus[1]}`, 1-based) and `BASH_REMATCH` unset unless `setopt BASH_REMATCH` "
        "(captures are in `${match[1]}`), so it prints empty, and two empties compare equal. Use the "
        "zsh form, or run the snippet under `bash -c '…'`. Not run. "
        "(sota-shell-scripting rules/06 §1, the pipeline-status and BASH_REMATCH rows; "
        "this hook: scripts/zsh-equals-hook.py)"
    )


def gitgrep_reason(hits):
    shown = ", ".join(f"`{p}` ({' '.join(sorted(set(b)))})" for p, b in hits[:5])
    return (
        f"git grep escape: {shown}. On macOS git uses the system regex, which under -E reads `\\b`, "
        "`\\<`, `\\s`, `\\w`, `\\d` as plain letters (measured git 2.55.0: `a\\b` matches `ab`), and "
        "`\\d` matches nothing under -E or the default BRE on glibc either. The result is a zero, or "
        "fewer lines, that reads as a clean answer. Write `[[:space:]]`, `[[:alnum:]_]`, "
        "`[[:digit:]]`, drop the boundary and filter afterwards, or use -P. Not run. "
        "(sota-shell-scripting rules/06 §2f; this hook: scripts/zsh-equals-hook.py)"
    )


def cmdsub_reason(hits):
    shown = ", ".join(f"`for … in {w}`" for w in hits[:5])
    return (
        f"zsh word splitting: {shown} loops ONCE in zsh when the variable holds a list, because zsh "
        "does not split an unquoted scalar and this command assigned it from `$(…)`. Measured over "
        "local agent sessions: 11 of 18 such loops ran once over a joined list (`No such file` naming "
        "several paths); the rest only because the command happened to print one item. Write "
        "`${(f)v}` (one item per line) or `${=v}` (split on whitespace), or loop over the command "
        "itself: `for x in $(cmd)`, which zsh does split. Not run. "
        "(sota-shell-scripting rules/06 §1, the unquoted `$var` row; this hook: scripts/zsh-equals-hook.py)"
    )


def nomatch_reason(hits):
    shown = ", ".join(f"`{w}`" for w in hits[:5])
    return (
        f"zsh NOMATCH: {shown} is an unquoted glob, and zsh matches the whole word against file "
        "names; none is called that, so zsh aborts the command with `no matches found` and the "
        "tool never runs (measured over local agent sessions: 123 of 123 such words zsh reached "
        "aborted). Quote the pattern so the tool gets it: `--include='*.rs'`. Not run. "
        "(sota-shell-scripting rules/06 §1, the glob-in-a-flag-value row; this hook: scripts/zsh-equals-hook.py)"
    )


def modifier_reason(hits):
    shown = ", ".join(f"`{w}`" for w in hits[:5])
    return (
        f"zsh modifier: {shown}. In zsh an unbraced `$name:` followed by a letter is a modifier, "
        "even inside double quotes: `c=abc; echo $c:libs/x` prints `abcibs/x` (`:l`, lowercase), "
        "`$SP:ro` drops the colon (`:r`), `$rev:skills` is `:s` with `k` as its delimiter (`bad "
        "substitution`). The command then reads a path that does not exist, and a `2>/dev/null` "
        "turns that into a silent zero. Brace the name: `\"${c}:libs/x\"`. Not run. "
        "(sota-shell-scripting rules/06 §1, the unbraced `$var:` row; this hook: scripts/zsh-equals-hook.py)"
    )


def sed_reason(hits):
    shown = ", ".join(f"`{p}` ({' '.join(sorted(set(b)))})" for p, b in hits[:5])
    return (
        f"sed word boundary: {shown}. macOS sed has no `\\b`, `\\<` or `\\>`: it reads each as the plain "
        "character, with and without -E, so `s/\\bfoo/X/` leaves `foo` alone, edits `bfoo`, and exits 0. "
        "Write `[[:<:]]` and `[[:>:]]` (BSD only), or use `perl -pe`, which honours `\\b`. Not run. "
        "(sota-shell-scripting rules/06 §2f; this hook: scripts/zsh-equals-hook.py)"
    )


REASONS = {"equals": reason, "split": split_reason, "special": special_reason, "argv": argv_reason,
           "bashvar": bashvar_reason, "gitgrep": gitgrep_reason, "cmdsub": cmdsub_reason,
           "nomatch": nomatch_reason, "modifier": modifier_reason, "sed": sed_reason}


FORCED_ON = {"on", "1", "true", "yes"}


def active():
    mode = os.environ.get("SOTA_ZSH_EQUALS_HOOK", "").lower()
    if mode in {"off", "0", "false", "no"}:
        return False
    if mode in FORCED_ON:
        return True
    return agent_shell() == "zsh"


EQUALS_OFF_SINCE = (2, 1, 328)


def live_checks():
    """The checks that hold in this agent: `=word` is harmless under Claude Code 2.1.328 or later."""
    m = re.match(r"claude-code_(\d+)-(\d+)-(\d+)(?:_|$)", os.environ.get("AI_AGENT", ""))
    fixed = m is not None and tuple(map(int, m.groups())) >= EQUALS_OFF_SINCE
    if fixed and os.environ.get("SOTA_ZSH_EQUALS_HOOK", "").lower() not in FORCED_ON:
        return [k for k in CHECKS if k != "equals"]
    return list(CHECKS)


def agent_shell():
    """The shell Claude Code runs Bash commands in, in its own order: a working bash/zsh path in
    CLAUDE_CODE_SHELL, else $SHELL when it is bash or zsh, else the first zsh then bash on PATH
    (the CLAUDE_CODE_SHELL entry in code.claude.com/docs/en/env-vars, and the binary's own strings:
    "is not a valid bash/zsh path, falling back to detection", 2.1.306). Reading $SHELL alone
    refused `echo ===` for a user whose login shell is zsh and whose agent runs bash."""
    for var in ("CLAUDE_CODE_SHELL", "SHELL"):
        path = os.environ.get(var, "")
        name = os.path.basename(path)
        if name in {"bash", "zsh"} and (var == "SHELL" or os.access(path, os.X_OK)):
            return name
    for name in ("zsh", "bash"):
        for d in os.environ.get("PATH", "").split(os.pathsep):
            if d and os.access(os.path.join(d, name), os.X_OK):
                return name
    return ""


def main():
    try:
        if not active():
            return 0
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if event.get("tool_name") != "Bash":
            return 0
        cmd = (event.get("tool_input") or {}).get("command")
        if not isinstance(cmd, str):
            return 0
        h = _lex(cmd)
        msg = [REASONS[k](h[k]) for k in live_checks() if h[k]]
        if msg:
            print("\n".join(msg), file=sys.stderr)
            return 2
        return 0
    except Exception as e:  # noqa: BLE001 -- the hook's top-level boundary: fail open, loudly
        print(f"zsh-equals-hook: internal error, allowing: {e!r}", file=sys.stderr)
        return 0


# (command, expected flagged words). Every case with a zsh verdict is ALSO run in real zsh by the
# self-test, and the verdict must agree: True = zsh cut the list or rewrote the word.
CASES = [
    ("echo ===; echo AFTER", ["==="], True),
    ("cat <<< ===; echo AFTER", ["==="], False),   # cat is skipped, AFTER runs
    ("echo ${x:-=zzznosuchcmd}; echo AFTER", ["=zzznosuchcmd"], True),
    ("echo =====; echo AFTER", ["====="], True),
    ("echo a | head -1; echo ===; echo AFTER", ["==="], True),
    ("[ a == a ] && echo AFTER", ["=="], True),
    ("echo a ==; echo AFTER", ["=="], True),
    ("echo ==x; echo AFTER", ["==x"], True),
    ("echo =nosuchcmdxyz; echo AFTER", ["=nosuchcmdxyz"], True),
    ("echo =ls", ["=ls"], True),                       # silent: prints /bin/ls
    ("(echo ===; echo AFTER)", ["==="], True),        # cuts the subshell only
    ("x=$(echo ===; echo AFTER); echo $x", ["==="], True),
    ("echo ---; echo AFTER", [], False),
    ("echo '==='; echo AFTER", [], False),
    ('echo "==="; echo AFTER', [], False),
    ("echo 'a'\\''s b === c'; echo AFTER", [], False),
    ("bash -c 'true '\\''x == y'\\'' '; echo AFTER", [], False),
    ("\\\n# === note\necho AFTER", [], False),
    ("echo 'a'\\''s'; echo ===; echo AFTER", ["==="], True),
    ("echo \\\n===; echo AFTER", ["==="], True),
    ("echo \\===; echo AFTER", [], False),
    ("[[ a == a ]] && echo AFTER", [], False),
    ("[[ a = a ]] && [[ ab =~ b ]] && echo AFTER", [], False),
    ("x=1; [[ $x == 1 ]] && echo AFTER", [], False),
    ("[ a = a ] && echo AFTER", [], False),
    ("a=b cmd=c; echo AFTER", [], False),
    ("awk -F= 'BEGIN{print \"AFTER\"}'", [], False),
    ("echo --opt=val; echo AFTER", [], False),
    ("echo =; echo AFTER", [], False),
    ("(( 1 ==1 )) && echo AFTER", [], False),
    ("echo $(( 1 ==1 )); echo AFTER", [], False),
    ("echo x # ===\necho AFTER", [], False),
    ("cat <<'E'\n===\nE\necho AFTER", [], False),
    ("cat <<E\n=== $HOME\nE\necho AFTER", [], False),
    ("cat <<-E\n\t===\n\tE\necho AFTER", [], False),
    ("python3 -c 'x = 1' ; echo AFTER", [], False),
    ('grep -n "_decompress =" /dev/null; echo AFTER', [], False),
    ("cat <<<'==='; echo AFTER", [], False),
    ('echo "$(echo ===; echo AFTER)"', ["==="], True),
    ('G(){ echo a; echo ====; echo AFTER; }; G', ["===="], True),
    ('echo "n=$(grep -c "^a = \\"b\\"$" /dev/null)" && echo "=== x" && echo AFTER', [], False),
    ("echo \"$(jq -n '\"\\(1)=\\(2)\"')\"; echo AFTER", [], False),
]


# (command, expected flagged `set --` words, $# in real zsh). Each command is run in zsh by the
# self-test and must print N=<that count>: 1 for a flagged scalar is the defect the hook names.
SPLIT_CASES = [
    ('p="a b"; set -- $p; echo N=$#', ["$p"], 1),
    ('p="a b"; set -- ${p}; echo N=$#', ["${p}"], 1),
    ('for x in "a b"; do set -- $x; echo N=$#; done', ["$x"], 1),
    ('p="a b"; if true; then set -- $p; fi; echo N=$#', ["$p"], 1),
    ('p="a b"; echo "$(set -- $p; echo N=$#)"', ["$p"], 1),
    ('p="a b"; set -- ${=p}; echo N=$#', [], 2),
    ('p="a b"; set -- ${(s: :)p}; echo N=$#', [], 2),
    ('p="a b"; set -- "$p"; echo N=$#', [], 1),
    ('a=(p q); set -- $a; echo N=$#', [], 2),
    ('set -- $(echo a b); echo N=$#', [], 2),
    ('set -- a b; set -- $@; echo N=$#', [], 2),
    ('set -- a b; set -- $argv; echo N=$#', [], 2),
    ("p='a b'; echo set -- $p; echo N=$#", [], 0),
    ('p="a b"\n# set -- $p\necho N=$#', [], 0),
]


# (check, command, expected hits, a stdout line real zsh must print; "!LINE" = must NOT print it).
# Every command is run in `zsh -f`: a flagged case shows the defect, an exempt one shows it works.
N = "n(){ echo N=$#; }; "
TRAP_CASES = [
    ("special", "for path in a b; do :; done; ls / >/dev/null && echo AFTER", ["for path"], "!AFTER"),
    ("special", 'read -r x path <<<"1 2"; ls / >/dev/null && echo AFTER', ["read path"], "!AFTER"),
    ("special", "f(){ local path=/x; ls / >/dev/null && echo AFTER; }; f", ["local path=/x"], "!AFTER"),
    ("special", "status=$?; echo AFTER", ["status=$?"], "!AFTER"),
    ("special", "for status in a; do :; done; echo AFTER", ["for status"], "!AFTER"),
    ("special", "path=(/usr/bin /bin $path); ls / >/dev/null && echo AFTER", [], "AFTER"),
    ("special", "p=x; for f in a; do :; done; read -r q <<<1; ls / >/dev/null && echo AFTER", [], "AFTER"),
    ("special", "echo $status $path >/dev/null; ls / >/dev/null && echo AFTER", [], "AFTER"),
    ("special", "cat <<'E' >/dev/null\nfor path in x\nE\nls / >/dev/null && echo AFTER", [], "AFTER"),
    ("special", "bash -c 'for path in a; do :; done; ls / >/dev/null' && echo AFTER", [], "AFTER"),
    ("argv", N + 'T="a b"; n $T', [("n", "$T")], "N=1"),
    # 2026-11-23: a literal space beside an expansion is still a spaced value; a space only inside one is not
    ("argv", N + 'T="-o A=1 -i $HOME/k -p 22"; n $T', [("n", "$T")], "N=1"),
    ("argv", 'D=/tmp/x; Q="echo hi $D"; $Q', [("(as the command)", "$Q")], "!hi /tmp/x"),
    ("argv", N + 'T="$(echo a b)"; n $T', [], "N=1"),
    ("argv", N + 'a=x; T="$a"; n $T', [], "N=1"),
    ("argv", N + 'a=x; T="${a}"; n $T', [], "N=1"),
    ("argv", N + "T='-x -y'; n ${T}", [("n", "${T}")], "N=1"),
    ("argv", 'T="a b"; c=0; for x in $T; do c=$((c+1)); done; echo N=$c', [("for", "$T")], "N=1"),
    ("argv", N + 'T="a b"; n ${=T}', [], "N=2"),
    ("argv", "G='echo hi there'; $G; echo AFTER", [("(as the command)", "$G")], "!hi there"),
    ("argv", "G='echo hi there'; f(){ ls / >/dev/null && $G; }; f", [("(as the command)", "$G")], "!hi there"),
    ("argv", "G='echo hi there'; ${=G}", [], "hi there"),
    ("argv", "G=(echo hi there); $G", [], "hi there"),
    ("argv", N + 'T="a b"; n "$T"', [], "N=1"),
    ("argv", N + "T=(a b); n $T", [], "N=2"),
    ("argv", N + 'T="a b"; T=x; n $T', [], "N=1"),
    ("argv", 'T="a b"; echo $T', [], "a b"),
    ("bashvar", 'false | true; echo "p=${PIPESTATUS[0]}"', ["${PIPESTATUS[0]}"], "p="),
    ("bashvar", "false | true; echo p=$PIPESTATUS", ["$PIPESTATUS"], "p="),
    ("bashvar", '[[ ab =~ (a)(b) ]] && echo "m=${BASH_REMATCH[1]}"', ["${BASH_REMATCH[1]}"], "m="),
    ("bashvar", 'false | true; echo "p=${pipestatus[1]}"', [], "p=1"),
    ("bashvar", 'false | true; echo "p=${pipestatus[1]:-$PIPESTATUS}"', [], "p=1"),
    ("bashvar", "bash -c 'false | true; echo p=${PIPESTATUS[0]}'", [], "p=1"),
    ("bashvar", 'echo "p=\\${PIPESTATUS[0]}"', [], "p=${PIPESTATUS[0]}"),
    ("bashvar", "setopt bash_rematch; [[ ab =~ (a)(b) ]] && echo \"m=${BASH_REMATCH[2]}\"", [], "m=a"),
    # cmdsub (2026-11-15): flagged cases loop once in real zsh (N=1); exempt ones split (N=2) or
    # are deliberately one word
    ("cmdsub", 'v=$(printf "a\\nb"); c=0; for x in $v; do c=$((c+1)); done; echo N=$c', ["$v"], "N=1"),
    ("cmdsub", 'v="$(printf "a b")"; c=0; for x in ${v}; do c=$((c+1)); done; echo N=$c', ["${v}"], "N=1"),
    ("cmdsub", 'v=`printf "a b"`; c=0; for x in $v; do c=$((c+1)); done; echo N=$c', ["$v"], "N=1"),
    ("cmdsub", 'f(){ local v=$(printf "a b"); c=0; for x in $v; do c=$((c+1)); done; echo N=$c; }; f',
     ["$v"], "N=1"),
    ("cmdsub", 'v=$(printf "a\\nb"); c=0; for x in ${(f)v}; do c=$((c+1)); done; echo N=$c', [], "N=2"),
    ("cmdsub", 'v=$(printf "a b"); c=0; for x in ${=v}; do c=$((c+1)); done; echo N=$c', [], "N=2"),
    ("cmdsub", 'c=0; for x in $(printf "a b"); do c=$((c+1)); done; echo N=$c', [], "N=2"),
    ("cmdsub", 'v=$(printf "a b"); v=x; c=0; for x in $v; do c=$((c+1)); done; echo N=$c', [], "N=1"),
    ("cmdsub", 'v=$((1+2)); c=0; for x in $v; do c=$((c+1)); done; echo N=$c', [], "N=1"),
    ("cmdsub", 'v=$(printf "a b"); c=0; for x in "$v"; do c=$((c+1)); done; echo N=$c', [], "N=1"),
    ("cmdsub", 'v=$(printf "a b"); n(){ echo N=$#; }; n $v', [], "N=1"),
    ("cmdsub", "bash -c 'v=$(printf \"a b\"); c=0; for x in $v; do c=$((c+1)); done; echo N=$c'", [], "N=2"),
    # nomatch (2026-11-15): a flagged word aborts its command in real zsh, so its line never prints;
    # an exempt one prints it (cwd is / in the self-test, where no such file exists)
    ("nomatch", "printf '%s\\n' --include=*.zzqq; echo AFTER", ["--include=*.zzqq"], "!--include=*.zzqq"),
    ("nomatch", "printf '%s\\n' custom-columns=N:.x[0]", ["custom-columns=N:.x[0]"], "!custom-columns=N:.x[0]"),
    ("nomatch", "printf '%s\\n' --exclude-dir={a,b*}", ["--exclude-dir={a,b*}"], "!--exclude-dir=b*"),
    ("nomatch", "printf '%s\\n' '--include=*.zzqq'", [], "--include=*.zzqq"),
    ("nomatch", "printf '%s\\n' --include=\\*.zzqq", [], "--include=*.zzqq"),
    ("nomatch", "noglob printf '%s\\n' --include=*.zzqq", [], "--include=*.zzqq"),
    ("nomatch", "setopt nonomatch; printf '%s\\n' --include=*.zzqq", [], "--include=*.zzqq"),
    ("nomatch", "case --x=1 in --x=*) echo C;; esac", [], "C"),
    ("nomatch", "[[ --x=1 == --x=* ]] && echo M", [], "M"),
    # modifier (2026-11-22): a flagged word is rewritten (or aborts) in real zsh, so the literal
    # line never prints; an exempt one prints what bash would
    ("modifier", 'c=abc; echo "r=$c:libs/x"', ["$c:libs"], "!r=abc:libs/x"),
    ("modifier", "SP=/a/b; echo v=$SP:ro", ["$SP:ro"], "!v=/a/b:ro"),
    ("modifier", 'r=HEAD; echo "p=$r:scripts/x"', ["$r:scripts"], "!p=HEAD:scripts/x"),
    ("modifier", 'd=/tmp/b; echo "p=$d:home"', ["$d:home"], "!p=/tmp/b:home"),
    ("modifier", 'c=abc; echo "r=${c}:libs/x"', [], "r=abc:libs/x"),
    ("modifier", "h=host; echo u=$h:8080", [], "u=host:8080"),
    ("modifier", "a=x; b=y; echo u=$a:$b", [], "u=x:y"),
    ("modifier", "f=/a/b.c; echo t=$f:t", [], "t=b.c"),
    ("modifier", "f=/a/b.c; echo t=$f:t:r", [], "t=b"),
    ("modifier", "v=aXb; echo r=$v:s/X/-/", [], "r=a-b"),
    ("modifier", "c=abc; echo 'r=$c:libs'", [], "r=$c:libs"),
    ("modifier", 'c=abc; echo "r=\\$c:libs"', [], "r=$c:libs"),
    ("modifier", "bash -c 'c=abc; echo r=$c:libs'", [], "r=abc:libs"),
    ("modifier", "v=ab; echo r=$v:xyz", [], "r=ab:xyz"),
    ("nomatch", "a=--include=*.zzqq; echo OK", [], "OK"),
    ("nomatch", "printf '%s\\n' --rc=$?", [], "--rc=0"),
    ("nomatch", "ls /zz*qq-none 2>/dev/null; echo AFTER", [], "AFTER"),   # an operand: measured, not refused
]

# (command, hits on macOS, hits elsewhere). Run in zsh inside a scratch repo whose one file holds
# `foo 53 bar`; each pattern matches it when its escapes work, so a hit on THIS platform must come
# back empty from real git and an exempt case must print `f.txt:1`.
GITGREP_CASES = [
    ("git grep -cE '\\bfoo'", [("\\bfoo", ["\\b"])], []),
    ("git grep -cE 'foo\\s53'", [("foo\\s53", ["\\s"])], []),
    ("git grep -cE '\\<foo'", [("\\<foo", ["\\<"])], []),
    ("git grep -c -e 'fo\\w' -E", [("fo\\w", ["\\w"])], []),
    ('git grep -cE "\\\\bfoo"', [("\\bfoo", ["\\b"])], []),
    ("git -C . grep -c -E '5\\d'", [("5\\d", ["\\d"])], [("5\\d", ["\\d"])]),
    ("git grep -c '5\\d'", [], [("5\\d", ["\\d"])]),
    ("git grep -c '\\bfoo'", [], []),
    ("git grep -cP '\\bfoo'", [], []),
    ("git grep -cE '[[:space:]]53'", [], []),
    ("echo git grep -cE '\\bfoo' >/dev/null; git grep -c foo", [], []),
    # sibling sweep 2026-11-21: behind a precommand, inside a local `bash -c`
    ("env git grep -cE '\\bfoo'", [("\\bfoo", ["\\b"])], []),
    ("timeout 10 git grep -cE '\\bfoo'", [("\\bfoo", ["\\b"])], []),
    ("bash -c \"git grep -cE '\\bfoo'\"", [("\\bfoo", ["\\b"])], []),
]

# `git log`/`diff` regexes: lexer only (the git check above runs `git grep` output). Measured
# 2026-11-21, git 2.55.0 macOS, a commit "add foo 53 bar": `log -G '\bfoo'` and
# `log -E --grep='\bfoo'` printed nothing; `log -G foo` and `--grep=foo` printed the commit.
GITLOG_CASES = [
    ("git log -G '\\bfoo' --oneline", [("\\bfoo", ["\\b"])]),
    ("git log -E --grep='\\bfoo' --oneline", [("\\bfoo", ["\\b"])]),
    ("git diff -G 'foo\\s53' --stat", [("foo\\s53", ["\\s"])]),
    ("git log --grep='\\bfoo' --oneline", []),
    ("git log -P --grep='\\bfoo'", []),
    ("git log -G foo --oneline", []),
    ("ssh host \"git grep -cE '\\bfoo'\"", []),
]


# Lexer cases for sed; self_test then runs two scripts through the real BSD sed (the premise).
SED_CASES = [
    ("sed 's/\\bfoo/X/'", ["\\b"]),
    ("sed -E 's/\\<foo/X/'", ["\\<"]),
    ("sed -i '' 's/foo\\>/X/' f", ["\\>"]),
    ("sed -i.bak -e 's/a/b/' -e 's|\\bfoo|X|' f", ["\\b"]),
    ("sed -n '/\\bfoo/p' f", ["\\b"]),
    ("sed '1,3s/x/y/; s/\\bfoo/X/g' f", ["\\b"]),
    ('sed "s/\\\\bfoo/X/"', ["\\b"]),
    ("env LC_ALL=C sed 's/\\bfoo/X/'", ["\\b"]),
    ("git ls-files | xargs sed -i '' 's/\\bfoo/X/'", ["\\b"]),
    ("bash -c \"sed 's/\\bfoo/X/' f\"", ["\\b"]),
    ("sed 's/[[:<:]]foo/X/'", []),
    ("sed 's/foo/\\<b\\>/'", []),              # a replacement: a literal < and >
    ("sed 's/a\\\\bfoo/X/'", []),               # an escaped backslash, then b
    ("sed 's<a\\<foo<X<'", []),                 # \\< is the escaped delimiter
    ("sed -e 'y/ab/cd/' -e 's/foo/X/'", []),
    ("sed 's/[/]foo/\\<X/'", []),                # the / inside [] does not end the pattern
    ("sed 's/[/]\\bfoo/X/'", ["\\b"]),           # and the boundary after that class is still read
    ("sed 's|foo|;/\\<b/|'", []),               # a `;` and a `/…/` inside a replacement
    ("gsed 's/\\bfoo/X/'", []),
    ("perl -pe 's/\\bfoo/X/'", []),
    ("ssh host \"sed 's/\\bfoo/X/' f\"", []),
    ("echo sed 's/\\bfoo/X/'", []),
]


def self_test(require_zsh):
    import shutil
    import subprocess
    import tempfile

    fails = 0
    for cmd, want, _ in CASES:
        got = equals_words(cmd)
        if got != want:
            fails += 1
            print(f"FAIL lexer {cmd!r}: want {want} got {got}")
    print(f"lexer: {len(CASES) - fails}/{len(CASES)} cases")
    sfails = 0
    for cmd, want, _ in SPLIT_CASES:
        got = split_words(cmd)
        if got != want or equals_words(cmd):
            sfails += 1
            print(f"FAIL split lexer {cmd!r}: want {want} got {got}")
    fails += sfails
    print(f"split lexer: {len(SPLIT_CASES) - sfails}/{len(SPLIT_CASES)} cases")
    # each trap case flags only its own check, and no older case trips a newer check
    tfails, others = 0, [(c, None, "equals") for c, _, _ in CASES] + [(c, None, "split") for c, _, _ in SPLIT_CASES]
    for check, cmd, want, _ in TRAP_CASES:
        got = _lex(cmd)
        stray = [k for k in CHECKS if k != check and got[k]]
        if got[check] != want or stray:
            tfails += 1
            print(f"FAIL {check} lexer {cmd!r}: want {want} got {got[check]} stray {stray}")
    for cmd, mac, other in GITGREP_CASES:
        for darwin, want in ((True, mac), (False, other)):
            got = _lex(cmd, darwin)
            stray = [k for k in CHECKS if k != "gitgrep" and got[k]]
            if got["gitgrep"] != want or stray:
                tfails += 1
                print(f"FAIL gitgrep lexer (darwin={darwin}) {cmd!r}: want {want} got {got['gitgrep']} stray {stray}")
    path = os.environ.get("PATH", "")
    for cmd, want in SED_CASES:
        for darwin in (True, False):
            os.environ["PATH"] = "/usr/bin:/bin"           # so a GNU sed on this Mac's PATH cannot decide
            got = _lex(cmd, darwin)
            os.environ["PATH"] = path
            stray = [k for k in CHECKS if k != "sed" and got[k]]
            flat = [e for _, bad in got["sed"] for e in bad]
            if flat != (want if darwin else []) or stray:
                tfails += 1
                print(f"FAIL sed lexer (darwin={darwin}) {cmd!r}: want {want} got {got['sed']} stray {stray}")
    if sys.platform == "darwin":
        for script, want in (("s/\\bfoo/X/", "a foo Xo"), ("s/[[:<:]]foo/X/", "a X bfoo")):
            for flag in ([], ["-E"]):
                r = subprocess.run(["/usr/bin/sed", *flag, script], input="a foo bfoo\n" if want[2] == "X" else "a foo bfooo\n",
                                   check=False, capture_output=True, text=True, timeout=10)
                if r.stdout.strip() != want:
                    tfails += 1
                    print(f"FAIL real sed {flag} {script!r}: want {want!r} got {r.stdout.strip()!r}")
    for cmd, _, own in others:
        got = _lex(cmd)
        stray = [k for k in CHECKS if k != own and got[k]]
        if stray:
            tfails += 1
            print(f"FAIL {own} case trips {stray}: {cmd!r}")
    for cmd, want in GITLOG_CASES:
        got = _lex(cmd, True)
        stray = [k for k in CHECKS if k != "gitgrep" and got[k]]
        if got["gitgrep"] != want or stray:
            tfails += 1
            print(f"FAIL git log lexer {cmd!r}: want {want} got {got['gitgrep']} stray {stray}")
    fails += tfails
    ntrap = len(TRAP_CASES) + 2 * len(GITGREP_CASES) + len(GITLOG_CASES) + 2 * len(SED_CASES) + len(others)
    print(f"trap lexer: {ntrap - tfails}/{ntrap} cases (path/status, argv, bash vars, git grep, sed, cross-talk)")

    zsh = shutil.which("zsh")
    if zsh is None:
        if require_zsh:
            print("FAIL: zsh not found and --require-zsh given")
            return 1
        print("SKIP: zsh not found, so the cases were not checked against the real shell")
    else:
        bad = 0
        for cmd, _, cut in CASES:
            r = subprocess.run([zsh, "-fc", cmd], check=False, capture_output=True, text=True, timeout=10,
                               cwd="/", stdin=subprocess.DEVNULL)
            # True = zsh cut the list or rewrote a word: AFTER missing, or `=ls` became a path
            real = ("AFTER" not in r.stdout) if "AFTER" in cmd else ("/ls" in r.stdout)
            if real != cut:
                bad += 1
                print(f"FAIL zsh disagrees on {cmd!r}: expected cut={cut}, zsh cut={real} "
                      f"(stderr {r.stderr.strip()[:60]!r})")
        fails += bad
        print(f"zsh ({zsh}): {len(CASES) - bad}/{len(CASES)} verdicts agree")
        bad = 0
        for cmd, _, n in SPLIT_CASES:
            r = subprocess.run([zsh, "-fc", cmd], check=False, capture_output=True, text=True, timeout=10,
                               cwd="/", stdin=subprocess.DEVNULL)
            if f"N={n}" not in r.stdout.split():
                bad += 1
                print(f"FAIL zsh disagrees on {cmd!r}: expected N={n}, got {r.stdout.strip()!r}")
        fails += bad
        print(f"zsh ({zsh}): {len(SPLIT_CASES) - bad}/{len(SPLIT_CASES)} split counts agree")
        bad = 0
        for check, cmd, _, line in TRAP_CASES:
            r = subprocess.run([zsh, "-fc", cmd], check=False, capture_output=True, text=True, timeout=10,
                               cwd="/", stdin=subprocess.DEVNULL)
            lines = r.stdout.splitlines()
            ok = (line[1:] not in lines) if line.startswith("!") else (line in lines)
            if not ok:
                bad += 1
                print(f"FAIL zsh disagrees on {check} {cmd!r}: expected line {line!r}, got {r.stdout.strip()[:60]!r}")
        fails += bad
        print(f"zsh ({zsh}): {len(TRAP_CASES) - bad}/{len(TRAP_CASES)} trap verdicts agree")
        git = shutil.which("git")
        if git is None:
            print("SKIP: git not found, so the git grep cases were not checked against real git")
        else:
            bad = 0
            darwin = sys.platform == "darwin"
            with tempfile.TemporaryDirectory() as d:
                for argv in (["init", "-q", d], ["-C", d, "add", "f.txt"]):
                    if argv[0] == "-C":
                        with open(os.path.join(d, "f.txt"), "w", encoding="utf-8") as f:
                            f.write("foo 53 bar\n")
                    subprocess.run([git, *argv], check=True, capture_output=True, timeout=30)
                for cmd, mac, other in GITGREP_CASES:
                    flagged = bool(mac if darwin else other)
                    r = subprocess.run([zsh, "-fc", cmd], check=False, capture_output=True, text=True,
                                       timeout=10, cwd=d, stdin=subprocess.DEVNULL)
                    matched = "f.txt:1" in r.stdout.split()
                    if matched == flagged:
                        bad += 1
                        print(f"FAIL git disagrees on {cmd!r}: hook flags={flagged}, git matched={matched} "
                              f"(stderr {r.stderr.strip()[:60]!r})")
            fails += bad
            print(f"git ({sys.platform}): {len(GITGREP_CASES) - bad}/{len(GITGREP_CASES)} git grep verdicts agree")

    # the hook end to end: event in, exit code and stderr out
    real_bash = shutil.which("bash") or "/bin/bash"
    def run(cmd, env_extra, tool="Bash"):
        env = {k: v for k, v in os.environ.items()
               if k not in {"SOTA_ZSH_EQUALS_HOOK", "CLAUDE_CODE_SHELL", "AI_AGENT"}}
        env.update(env_extra)
        ev = json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool,
                         "tool_input": {"command": cmd}})
        r = subprocess.run([sys.executable, os.path.abspath(__file__)], input=ev,
                           check=False, capture_output=True, text=True, env=env, timeout=30)
        return r.returncode, r.stderr

    e2e = [
        ("deny under zsh", run("echo ===; ls", {"SHELL": "/bin/zsh"}), 2, "EQUALS"),
        ("allow clean under zsh", run("echo ---; ls", {"SHELL": "/bin/zsh"}), 0, ""),
        ("deny set -- $p under zsh", run('p="h 22"; set -- $p; ssh -p "$2" "$1"', {"SHELL": "/bin/zsh"}), 2, "word splitting"),
        ("allow set -- $p under bash", run('p="h 22"; set -- $p', {"SHELL": "/bin/bash"}), 0, ""),
        ("allow set -- ${=p} under zsh", run('p="h 22"; set -- ${=p}', {"SHELL": "/bin/zsh"}), 0, ""),
        ("allow under bash", run("echo ===; ls", {"SHELL": "/bin/bash"}), 0, ""),
        ("agent shell bash, login zsh", run("echo ===", {"SHELL": "/bin/zsh", "CLAUDE_CODE_SHELL": real_bash}), 0, ""),
        ("agent shell zsh, login bash", run("echo ===", {"SHELL": "/bin/bash", "CLAUDE_CODE_SHELL": zsh or real_bash}), 2 if zsh else 0, "EQUALS" if zsh else ""),
        ("invalid override falls back to $SHELL", run("echo ===", {"SHELL": "/bin/zsh", "CLAUDE_CODE_SHELL": "/nonexistent/bash"}), 2, "EQUALS"),
        ("forced on", run("echo ===", {"SHELL": "/bin/bash", "SOTA_ZSH_EQUALS_HOOK": "on"}), 2, "EQUALS"),
        ("opt-out", run("echo ===", {"SHELL": "/bin/zsh", "SOTA_ZSH_EQUALS_HOOK": "off"}), 0, ""),
        *[(f"=word, AI_AGENT={v!r}", run("echo ===; ls", {"SHELL": "/bin/zsh", "AI_AGENT": v}), rc, "EQUALS" if rc else "")
          for v, rc in (("claude-code_2-1-328_harness", 0), ("claude-code_2-1-358_agent", 0), ("claude-code_2-2-0_harness", 0),
                        ("claude-code_3-0-1", 0), ("claude-code_2-1-327_harness", 2), ("claude-code_2-0-400_harness", 2),
                        ("claude-code_harness", 2), ("other-agent_9-9-999", 2), ("", 2))],
        ("newer Claude Code, the other checks stay", run("echo ===; rg --glob=*.md x", {"SHELL": "/bin/zsh", "AI_AGENT": "claude-code_2-1-358_harness"}), 2, "no matches found"),
        ("newer Claude Code, forced on", run("echo ===", {"SHELL": "/bin/zsh", "AI_AGENT": "claude-code_2-1-358_harness", "SOTA_ZSH_EQUALS_HOOK": "on"}), 2, "EQUALS"),
        ("quote written as '\\'' under zsh", run("echo 'a'\\''s b === c'", {"SHELL": "/bin/zsh"}), 0, ""),
        ("other tool", run("echo ===", {"SHELL": "/bin/zsh"}, tool="Read"), 0, ""),
        ("deny path under zsh", run("for path in a; do ls; done", {"SHELL": "/bin/zsh"}), 2, "special parameter"),
        ("deny joined argv under zsh", run('C="--a x"; cmd $C', {"SHELL": "/bin/zsh"}), 2, "ONE argument"),
        ("deny PIPESTATUS under zsh", run('a | b; echo "${PIPESTATUS[0]}"', {"SHELL": "/bin/zsh"}), 2, "bash-only"),
        ("deny git grep -E \\d under zsh", run("git grep -E 'x\\d'", {"SHELL": "/bin/zsh"}), 2, "rules/06 §2f"),
        ("sed \\b under zsh, by platform", run("sed 's/\\bfoo/X/' f", {"SHELL": "/bin/zsh", "PATH": "/usr/bin:/bin"}),
         2 if sys.platform == "darwin" else 0, "word boundary" if sys.platform == "darwin" else ""),
        ("allow PIPESTATUS under bash", run('a | b; echo "${PIPESTATUS[0]}"', {"SHELL": "/bin/bash"}), 0, ""),
    ]
    for name, (rc, err), want_rc, want_err in e2e:
        if rc != want_rc or want_err not in err:
            fails += 1
            print(f"FAIL e2e {name}: rc={rc} (want {want_rc}) stderr={err.strip()[:80]!r}")
    r = subprocess.run([sys.executable, os.path.abspath(__file__)], input="not json",
                       check=False, capture_output=True, text=True, timeout=30,
                       env={**os.environ, "SOTA_ZSH_EQUALS_HOOK": "on"})
    if r.returncode != 0 or "internal error" not in r.stderr:
        fails += 1
        print(f"FAIL e2e fail-open: rc={r.returncode} stderr={r.stderr.strip()[:80]!r}")
    with tempfile.TemporaryDirectory() as d:
        bad, good = os.path.join(d, "bad.sh"), os.path.join(d, "good.sh")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("cat a\necho ===\ngrep x b\n")
        with open(good, "w", encoding="utf-8") as f:
            f.write("cat a\necho ---\n")
        split = os.path.join(d, "split.sh")
        with open(split, "w", encoding="utf-8") as f:
            f.write('p="h 22"\nset -- $p\n')
        traps = {}
        for name, text in (("path", "for path in a b; do :; done\nls\n"), ("status", "status=$?\n"),
                           ("argv", 'C="--a x"\ncmd $C\n'), ("pipestatus", 'a | b\necho "${PIPESTATUS[0]}"\n'),
                           ("gitgrep", "git grep -nE 'a\\d'\n")):
            traps[name] = os.path.join(d, name + ".sh")
            with open(traps[name], "w", encoding="utf-8") as f:
                f.write(text)
        me = [sys.executable, os.path.abspath(__file__), "--check"]
        for name, argv, want in [("check hit", [bad], 1), ("check clean", [good], 0),
                                 ("check split hit", [split], 1),
                                 *[(f"check {k} hit", [v], 1) for k, v in traps.items()],
                                 ("check unreadable", [os.path.join(d, "nope")], 2),
                                 ("check no files", [], 2)]:
            r = subprocess.run(me + argv, check=False, capture_output=True, text=True, timeout=30)
            if r.returncode != want:
                fails += 1
                print(f"FAIL {name}: rc={r.returncode} (want {want}) {r.stdout.strip()[:80]!r}")
    print(f"end to end: {len(e2e) + 6 + len(traps)} checks")
    print("ok" if not fails else f"FAILED: {fails}")
    return 1 if fails else 0


def check(paths):
    if not paths:
        print("zsh-equals-hook --check: no files given", file=sys.stderr)
        return 2
    total, rc = 0, 0
    for path in paths:
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            print(f"{path}: unreadable: {e}", file=sys.stderr)
            return 2
        total += len(text.encode())
        h = _lex(text)
        for w in h["equals"]:
            print(f"{path}: unquoted {w}")
        for w in h["split"]:
            print(f"{path}: set -- {w} (zsh does not word-split it)")
        for w in h["special"]:
            print(f"{path}: {w} (a zsh special parameter: path is $PATH, status is read-only)")
        for cmd, w in h["argv"]:
            print(f"{path}: {cmd} {w} (zsh passes one word)")
        for w in h["bashvar"]:
            print(f"{path}: {w} (unset in zsh)")
        for pat, bad in h["gitgrep"]:
            print(f"{path}: git grep '{pat}' ({' '.join(sorted(set(bad)))} not honoured here)")
        for w in h["cmdsub"]:
            print(f"{path}: for … in {w} (assigned from $(…); zsh loops once)")
        for w in h["nomatch"]:
            print(f"{path}: {w} (unquoted glob in a flag value; zsh aborts: no matches found)")
        for w in h["modifier"]:
            print(f"{path}: {w} (zsh reads `:<letter>` as a modifier; brace the name)")
        for pat, bad in h["sed"]:
            print(f"{path}: sed '{pat}' ({' '.join(sorted(set(bad)))} read as a plain character by macOS sed)")
        if any(h.values()):
            rc = 1
    print(f"checked {len(paths)} file(s), {total} bytes: {'HITS' if rc else 'clean'}")
    return rc


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check(sys.argv[sys.argv.index("--check") + 1:]))
    if "--self-test" in sys.argv:
        sys.exit(self_test("--require-zsh" in sys.argv))
    sys.exit(main())
